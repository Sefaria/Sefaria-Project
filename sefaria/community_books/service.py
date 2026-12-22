"""The community-book workflow: upload, confirm, list and moderation.

CommunityBookService owns every rule; api/community_books.py only parses
requests and calls it. Persistence, file storage, notifications and the clock
are injected, so the rules can be tested without Mongo, GCS or real time."""

import copy
import re
import uuid
import zipfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum

import structlog
from django.core import signing
from docx.opc.exceptions import PackageNotFoundError
from pymongo.errors import DuplicateKeyError

from sefaria import tracker
from sefaria.community_books.clock import Clock
from sefaria.community_books.errors import (
    BookNotFound,
    ConfirmInProgress,
    Forbidden,
    InvalidRequest,
    InvalidTransition,
    NotAuthenticated,
    PersistenceError,
    RateLimited,
    TitleConflict,
)
from sefaria.community_books.parser import (
    ALT_STRUCT_NAME,
    ParseError,
    build_alt_structs,
    build_jagged_array,
    build_schema,
    parse_document,
    validate_title_en,
)
from sefaria.community_books.statuses import ALL_STATUSES, CommunityBookStatus
from sefaria.community_books.storage import CommunityBookStorage, generate_path
from sefaria.community_books.tasks import queue_refresh_listing
from sefaria.community_books.validation import INVALID_DOCX_MESSAGE, UploadValidationError, validate_docx_upload
from sefaria.model import Index, IndexSet, Version, VersionSet, library
from sefaria.model.category import Category
from sefaria.model.notification import Notification
from sefaria.model.text import process_index_change_in_core_cache
from sefaria.model.version_state import create_version_state_on_index_creation
from sefaria.system.exceptions import BookNameError, DuplicateRecordError, InputError

logger = structlog.get_logger(__name__)

MAX_DAILY_SUBMISSIONS = 3
MAX_PENDING_SUBMISSIONS = 10
TOKEN_MAX_AGE = timedelta(hours=1)
TOKEN_SALT = "community-book-upload"
CURSOR_SALT = "community-book-list-cursor"
LIST_SORT = [("communityBook.submittedAt", -1), ("title", -1)]
MAX_TITLE_LENGTH = 500
DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100
COMMUNITY_CATEGORY = "Community"
COMMUNITY_CATEGORY_HE = "קהילה"
HEBREW_LANGUAGE_CODES = ("he", "heb", "hebrew")
SUPPORTED_LANGUAGE_CODES = ("en", *HEBREW_LANGUAGE_CODES)
MALFORMED_ARCHIVE_ERRORS = (PackageNotFoundError, zipfile.BadZipFile, KeyError)
CONFIRM_PENDING = "pending"
CONFIRM_DONE = "done"
RESUBMITTABLE_STATUSES = (CommunityBookStatus.REJECTED, CommunityBookStatus.WITHDRAWN)


# --- Access rules ---


def community_book_admin_ids(settings=None) -> list:
    """COMMUNITY_BOOK_ADMIN_IDS, read when called so a settings change applies at once."""
    if settings is None:
        from django.conf import settings
    return list(getattr(settings, "COMMUNITY_BOOK_ADMIN_IDS", []) or [])


def is_rate_limit_exempt(user_id: int, settings=None) -> bool:
    """COMMUNITY_BOOK_RATE_LIMIT_EXEMPT_IDS, read when called; unset or empty exempts no one."""
    if settings is None:
        from django.conf import settings
    return user_id in (getattr(settings, "COMMUNITY_BOOK_RATE_LIMIT_EXEMPT_IDS", None) or [])


def is_moderator(user, settings=None) -> bool:
    """Staff, or a user listed in COMMUNITY_BOOK_ADMIN_IDS, may review community books."""
    if not user.is_authenticated:
        return False
    return bool(getattr(user, "is_staff", False)) or user.id in community_book_admin_ids(settings)


def is_community_book_publicly_readable(idx) -> bool:
    """
    Strict, user-agnostic read gate for API endpoints that Varnish caches
    keyed on the URL alone. See helm-chart/sefaria/templates/configmap/
    varnish-config.yaml: for paths like ^/api/texts, ^/api/index, and
    ^/api/v2/index, Varnish does `unset req.http.Cookie` and hashes only on
    `req.url` -- Django never sees which user is asking (it always sees
    AnonymousUser), and any 200 response gets cached and replayed to every
    subsequent anonymous visitor of that URL. A per-user branch here (e.g.
    "let the submitter through") would therefore let an unapproved book's
    full text leak to the public the moment Varnish caches that submitter's
    own request. So on these paths a non-approved community book is denied
    to EVERYONE, submitter included -- do not add a submittedBy/admin
    exception to this function. Use can_view_community_book() below instead
    for the uncached HTML reader path, where per-user access is safe.
    """
    if not idx.is_community_book:
        return True
    return _current_index(idx).communityBook.get("status") == CommunityBookStatus.APPROVED


def _current_index(idx):
    """The library's current copy of idx, which a moderation change elsewhere may have replaced.

    Callers hand in oref.index, and Ref() serves a cached Ref without asking GenCache whether
    the index maps changed: in a process that did not make the moderation save, that Index keeps
    the old status until something else refreshes the maps. library.get_index() checks the
    "index_map" generation first (at most every GENCACHE_CHECK_INTERVAL_SECONDS), so a status
    change reaches every worker and server within seconds."""
    try:
        current = library.get_index(getattr(idx, "title", None))
    except BookNameError:
        return idx
    return current if current.is_community_book else idx


def can_view_community_book(idx, user, settings=None) -> bool:
    """
    Per-user read gate for the UNCACHED HTML reader path only (catchall() in
    reader/views.py, which is not one of the Varnish cookie-stripped/cached
    API paths -- see is_community_book_publicly_readable() above for those).
    A community book that has not been approved is visible only to its
    submitter or a community-book moderator. Callers return a 404 (not 403)
    on failure so a non-approved book's existence is not disclosed.
    """
    if is_community_book_publicly_readable(idx):
        return True
    if user.is_authenticated and idx.communityBook.get("submittedBy") == user.id:
        return True
    return is_moderator(user, settings)


def can_preview_community_book(idx, user, settings=None) -> bool:
    """
    Gate for the uncached preview route (sefaria/community_books/preview.py):
    a community book that is not approved, read by its submitter or a
    moderator. False for an approved book (read it through the public APIs)
    and for anything that is not a community book.
    """
    if not idx.is_community_book or is_community_book_publicly_readable(idx):
        return False
    if user.is_authenticated and idx.communityBook.get("submittedBy") == user.id:
        return True
    return is_moderator(user, settings)


# --- Moderation state machine ---


class Action(StrEnum):
    APPROVE = "approve"
    REJECT = "reject"
    WITHDRAW = "withdraw"


class Actor(StrEnum):
    MODERATOR = "moderator"
    SUBMITTER = "submitter"


@dataclass(frozen=True)
class Transition:
    sources: frozenset
    target: CommunityBookStatus
    actor: Actor
    hidden: bool
    notification: str | None = None
    requires_reason: bool = False


TRANSITIONS = {
    Action.APPROVE: Transition(
        sources=frozenset({CommunityBookStatus.SUBMITTED}),
        target=CommunityBookStatus.APPROVED,
        actor=Actor.MODERATOR,
        hidden=False,
        notification="community_book_approved",
    ),
    Action.REJECT: Transition(
        sources=frozenset({CommunityBookStatus.SUBMITTED}),
        target=CommunityBookStatus.REJECTED,
        actor=Actor.MODERATOR,
        hidden=True,
        notification="community_book_rejected",
        requires_reason=True,
    ),
    Action.WITHDRAW: Transition(
        sources=frozenset({CommunityBookStatus.SUBMITTED, CommunityBookStatus.APPROVED}),
        target=CommunityBookStatus.WITHDRAWN,
        actor=Actor.SUBMITTER,
        hidden=True,
    ),
}


def _notification_content(kind: str, title: str, reason: str | None = None) -> dict:
    messages = {
        "community_book_submitted": (
            f"Your book '{title}' has been submitted for review.",
            f"הספר שלך '{title}' הוגש לבדיקה.",
        ),
        "community_book_approved": (
            f"Your book '{title}' has been approved and is now publicly visible.",
            f"הספר שלך '{title}' אושר וכעת גלוי לציבור.",
        ),
        "community_book_rejected": (
            f"Your book '{title}' was not approved. Reason: {reason}",
            f"הספר שלך '{title}' לא אושר. סיבה: {reason}",
        ),
    }
    en, he = messages[kind]
    content = {"title": title, "en": en, "he": he}
    if reason:
        content["reason"] = reason
    return content


# --- Request values ---


@dataclass(frozen=True)
class UploadForm:
    title_en: str
    title_he: str = ""
    language: str = "en"
    description_en: str = ""
    description_he: str = ""
    license: str = ""
    topics: list = field(default_factory=list)
    depth: int = 1


@dataclass(frozen=True)
class ConfirmResult:
    title: str
    created: bool


@dataclass(frozen=True)
class ListQuery:
    mine: bool = False
    status: str | None = None
    cursor: str | None = None
    limit: int = DEFAULT_PAGE_SIZE


# --- Persistence ---


def ensure_community_category(category_class=Category) -> bool:
    """Create the Community category unless it exists; True if created.

    The save skips the Category "save" observers (sefaria/model/dependencies.py), which rebuild the
    whole library and TOC in the request: on the full library that copies about 450 MB into the
    worker and OOM-killed the web container. An Index only needs the Category record to validate,
    and the TOC learns the category when an approved book is listed: library.update_index_in_toc
    rebuilds the tree from Mongo when the tree lacks the book's category, in the listing task.

    Two first confirms can race: the loser's save finds the winner's record and is not an error."""
    path = [COMMUNITY_CATEGORY]
    if category_class().load({"path": path}):
        return False
    category = category_class()
    category.path = path
    category.lastPath = COMMUNITY_CATEGORY
    category.depth = 1
    category.add_primary_titles(COMMUNITY_CATEGORY, COMMUNITY_CATEGORY_HE)
    try:
        category.save(override_dependencies=True)
    except DuplicateRecordError:
        return False
    return True


# URL prefixes Varnish caches on the URL alone (helm-chart/sefaria/templates/configmap/varnish-config.yaml)
# that answer for a single book, followed by its slug.
CACHED_BOOK_API_PREFIXES = (
    "/api/texts/",
    "/api/v3/texts/",
    "/api/links/",
    "/api/related/",
    "/api/preview/",
    "/api/counts/",
    "/api/shape/",
    "/api/index/",
    "/api/v2/index/",
    "/api/v2/raw/index/",
)


def purge_cached_urls(title: str) -> None:
    """Ban every cached API URL of a book, so a status change shows at once.

    A moderation save skips the Index "save" observers, which include the Varnish ones, so a book
    that stops being approved would otherwise stay readable from the cache, and one that becomes
    approved would stay a cached 404."""
    from sefaria.settings import USE_VARNISH

    if not USE_VARNISH:
        return
    from sefaria.system.varnish import common

    for pattern in cached_url_patterns(title):
        common.ban_url(pattern)


def cached_url_patterns(title: str) -> list[str]:
    """The Varnish ban regexes that match every cached API URL of a book.

    Varnish bans on obj.http.url, which is the request URL exactly as the client sent it
    (helm-chart/sefaria/templates/configmap/varnish-config.yaml sets it from bereq.url and
    never normalizes it). Clients write the same book as "Some_Book.1", "Some%20Book%201" or
    "Some+Book", so each character of the title matches its percent-encoded form too, a space
    also matches "_" and "+", and the title may be followed by any separator. A pattern that
    also catches another book starting with this title costs that book one cache miss."""
    title_re = "(?i:" + "".join(_url_char_pattern(char) for char in title) + ")"
    end = "([^A-Za-z0-9].*)?$"
    patterns = [f"^{prefix}{title_re}{end}" for prefix in CACHED_BOOK_API_PREFIXES]
    patterns.append(f"^/api/bulktext/.*{title_re}")
    return patterns


# Characters a regex character class cannot hold without a backslash, which the varnishadm
# command line would read as an escape: these match only in percent-encoded form.
_UNSAFE_IN_CHAR_CLASS = set('\\]^"')


def _url_char_pattern(char: str) -> str:
    """A regex, free of backslashes and spaces, for one title character as a URL may carry it."""
    if char.isascii() and char.isalnum():
        return char
    encoded = "".join(f"%{byte:02X}" for byte in char.encode("utf-8"))
    forms = ["_", "%20", "[+]"] if char == " " else [encoded]
    if char != " " and char not in _UNSAFE_IN_CHAR_CLASS:
        forms.insert(0, f"[{char}]")
    return f"({'|'.join(forms)})"


class IndexRepository:
    """Index/Version persistence through the model layer and sefaria.tracker.

    publisher receives a title after a moderation save; by default it runs the
    TOC and search work as a Celery task (see tasks.refresh_listing)."""

    def __init__(self, publisher: Callable[[str], None] = queue_refresh_listing):
        self.publisher = publisher

    def load(self, title: str):
        return Index().load({"title": title})

    def count_submitted_since(self, user_id: int, since: datetime) -> int:
        return IndexSet({"communityBook.submittedBy": user_id, "communityBook.submittedAt": {"$gt": since}}).count()

    def count_pending(self, user_id: int) -> int:
        return IndexSet(
            {"communityBook.submittedBy": user_id, "communityBook.status": CommunityBookStatus.SUBMITTED}
        ).count()

    def save(self, idx) -> None:
        """Save a moderation change; the TOC rebuild and search indexing follow in publisher."""
        try:
            idx.save(override_dependencies=True)
        except InputError as e:
            logger.error("Community book save failed", error=str(e), title=idx.title)
            raise PersistenceError from e
        _register_index_for_reads(idx, is_new=False)
        purge_cached_urls(idx.title)
        self.publisher(idx.title)

    def save_submission(self, index_fields: dict, version_attrs: dict, alt_structs: dict | None = None):
        """Create the hidden Index (or reuse a rejected/withdrawn one) and write its Version through the tracker.

        alt_structs (the author's titled chapters) is saved on the Index once the Version exists, so its
        refs resolve. A failure in either write removes the partly written Version; a new book loses its
        new Index too, and a resubmitted one gets its previous Index fields, alt structure and Version
        back, so nothing is left half-made."""
        ensure_community_category()
        existing = self.load(index_fields["title"])
        previous = _snapshot(existing) if existing else None
        idx = self._resubmit(existing, index_fields) if existing else self._create(index_fields)
        try:
            _write_version(index_fields["communityBook"]["submittedBy"], idx.title, version_attrs)
            if alt_structs:
                _save_alt_structs(idx, alt_structs)
        except Exception as e:
            VersionSet({"title": idx.title}).delete()
            if not existing:
                idx.delete()
            else:
                self._restore(idx, previous)
            logger.error("Version save failed", error=str(e), title=idx.title, resubmission=bool(existing))
            raise PersistenceError from e
        return idx

    def _restore(self, idx, previous: dict) -> None:
        """Put a resubmitted book back as it was before the failed attempt, text included."""
        fields = previous["fields"]
        for name, value in fields.items():
            setattr(idx, name, copy.deepcopy(value))
        _set_alt_structs(idx, copy.deepcopy(fields.get("alt_structs")))
        idx.save(override_dependencies=True)
        _register_index_for_reads(idx, is_new=False)
        for attrs in previous["versions"]:
            Version(copy.deepcopy(attrs)).save()

    def _create(self, index_fields: dict):
        idx = Index({**index_fields, "categories": [COMMUNITY_CATEGORY], "hidden": True})
        try:
            idx.save(override_dependencies=True)
        except InputError as e:
            # Index refuses a title or schema the caller supplied: theirs to fix, not a server fault.
            logger.warning("Index creation refused", error=str(e), title=index_fields["title"])
            raise InvalidRequest(str(e)) from e
        _register_index_for_reads(idx, is_new=True)
        return idx

    def _resubmit(self, idx, index_fields: dict):
        original_cb = copy.deepcopy(idx.communityBook)
        original_schema = copy.deepcopy(getattr(idx, "schema", None))
        original_alt_structs = copy.deepcopy(getattr(idx, "alt_structs", None))
        idx.schema = index_fields["schema"]
        idx.enDesc = index_fields["enDesc"]
        idx.heDesc = index_fields["heDesc"]
        idx.communityBook = index_fields["communityBook"]
        idx.hidden = True
        # The old titled chapters may point past the new text; the new ones are saved after it is written.
        _set_alt_structs(idx, None)
        try:
            idx.save(override_dependencies=True)
        except InputError as e:
            idx.communityBook = original_cb
            idx.schema = original_schema
            _set_alt_structs(idx, original_alt_structs)
            idx.save(override_dependencies=True)
            logger.warning("Index update refused, restored original state", error=str(e), title=idx.title)
            raise InvalidRequest(str(e)) from e
        # Only now that the new Index is saved are the old versions dropped, so a refused
        # resubmission leaves the book as it was, text included.
        VersionSet({"title": idx.title}).delete()
        _register_index_for_reads(idx, is_new=False)
        return idx

    def list_page(self, query: dict, after: tuple | None, limit: int) -> list:
        """Up to limit books matching query, newest first, starting after the (submittedAt, title) key."""
        if after:
            submitted_at, title = after
            query = {
                "$and": [
                    query,
                    {
                        "$or": [
                            {"communityBook.submittedAt": {"$lt": submitted_at}},
                            {"communityBook.submittedAt": submitted_at, "title": {"$lt": title}},
                        ]
                    },
                ]
            }
        return list(IndexSet(query, sort=LIST_SORT, limit=limit))

    def languages_by_title(self, titles: Iterable[str]) -> dict:
        titles = list(titles)
        if not titles:
            return {}
        versions = VersionSet({"title": {"$in": titles}}, proj={"title": 1, "actualLanguage": 1})
        return {v.title: getattr(v, "actualLanguage", "en") for v in versions}

    def submitter_names(self, user_ids: Iterable[int]) -> dict:
        from django.contrib.auth.models import User

        ids = {uid for uid in user_ids if uid is not None}
        if not ids:
            return {}
        return {u.id: (u.first_name or u.username) for u in User.objects.filter(id__in=ids)}


SNAPSHOT_FIELDS = ("schema", "alt_structs", "default_struct", "enDesc", "heDesc", "communityBook", "hidden")


def _snapshot(idx) -> dict:
    """The Index fields a resubmission overwrites, and its Versions' contents, to restore on failure."""
    return {
        "fields": {name: copy.deepcopy(getattr(idx, name)) for name in SNAPSHOT_FIELDS if hasattr(idx, name)},
        "versions": [v.contents() for v in VersionSet({"title": idx.title})],
    }


def _topic_page_entry(record, names: dict) -> dict:
    submitter = record.communityBook.get("submittedBy")
    description = getattr(record, "enDesc", "") or getattr(record, "heDesc", "")
    return {
        "sheet_id": record.title,
        "sheet_title": record.title,
        "sheet_summary": description,
        "publisher_name": names.get(submitter, "Unknown"),
        "publisher_id": submitter,
        "is_community_book": True,
        "url": "/" + record.title.replace(" ", "_"),
    }


def _set_alt_structs(idx, alt_structs: dict | None) -> None:
    """Replace the Index's alt structures (None removes them); Index saves them from struct_objs.

    The reader shows an alt structure as the book's table of contents only when default_struct names it,
    so the two are set and removed together."""
    if alt_structs:
        idx.alt_structs = alt_structs
        idx.default_struct = ALT_STRUCT_NAME
    else:
        if hasattr(idx, "alt_structs"):
            del idx.alt_structs
        if hasattr(idx, "default_struct"):
            del idx.default_struct
    idx._set_struct_objs()


def _save_alt_structs(idx, alt_structs: dict) -> None:
    """Store the titled chapters on the Index and register the new titles for reads."""
    _set_alt_structs(idx, copy.deepcopy(alt_structs))
    idx.save(override_dependencies=True)
    _register_index_for_reads(idx, is_new=False)


def _write_version(user_id: int, title: str, version_attrs: dict) -> None:
    """Create the Version empty, then fill it segment by segment through sefaria.tracker.

    modify_bulk_text logs a history entry per segment, purges Varnish and queues
    search (which skips books that are not approved, see is_unreleased_version).
    skip_toc_refresh keeps the global TOC rebuild out of the confirm request."""
    chapter = version_attrs["chapter"]
    version = tracker.add(user_id, Version, {**version_attrs, "title": title, "chapter": []})
    errors = tracker.modify_bulk_text(
        user_id, version, _segment_texts(title, chapter), type="add", skip_links=True, skip_toc_refresh=True
    )
    if errors:
        raise PersistenceError(f"Could not write {len(errors)} segments")


def _segment_texts(title: str, chapter: list, address: tuple = ()) -> dict:
    """{"Title 1:2": text} for every segment of a jagged array."""
    texts = {}
    for i, item in enumerate(chapter, start=1):
        if isinstance(item, list):
            texts.update(_segment_texts(title, item, (*address, i)))
        else:
            texts[f"{title} {':'.join(str(n) for n in (*address, i))}"] = item
    return texts


def _register_index_for_reads(idx, is_new):
    """
    The Index is saved with override_dependencies=True to skip the "save"
    observers subscribed in sefaria/model/dependencies.py -- in particular
    text.process_index_change_in_toc, which rebuilds the TOC and is expensive
    enough to make confirm() blow through the gateway's ~15s timeout. A
    community book is hidden and not yet approved at this point, so it must not
    appear in the public TOC anyway; the TOC gets built for real when the book
    is approved, by the tasks.refresh_listing task that IndexRepository.save queues.
    The other two "save" observers still have to run so the book is reachable:
    registering the title in the in-memory library cache (without this, Ref()
    raises InputError and the book 404s) and ensuring its VersionState exists.
    """
    process_index_change_in_core_cache(idx, is_new=is_new)
    create_version_state_on_index_creation(idx)


class ConfirmationLedger:
    """Which upload tokens have been confirmed, in the community_book_confirmations collection.

    claim() inserts a pending record keyed by the upload id. The unique _id makes
    the insert atomic: of two concurrent confirms only one inserts, and the other
    gets back the record that is already there."""

    collection_name = "community_book_confirmations"

    def _collection(self):
        from sefaria.system.database import db

        return db[self.collection_name]

    def claim(self, upload_id: str, user_id: int, now: datetime) -> dict | None:
        try:
            self._collection().insert_one(
                {"_id": upload_id, "userId": user_id, "state": CONFIRM_PENDING, "claimedAt": now}
            )
        except DuplicateKeyError:
            return self._collection().find_one({"_id": upload_id}) or {"state": CONFIRM_PENDING}
        return None

    def complete(self, upload_id: str, title: str) -> None:
        self._collection().update_one({"_id": upload_id}, {"$set": {"state": CONFIRM_DONE, "title": title}})

    def release(self, upload_id: str) -> None:
        self._collection().delete_one({"_id": upload_id, "state": CONFIRM_PENDING})


def _previous_confirmation(record: dict) -> "ConfirmResult":
    if record.get("state") == CONFIRM_DONE:
        return ConfirmResult(title=record["title"], created=False)
    raise ConfirmInProgress


def notify_user(user_id: int, kind: str, content: dict, date: datetime) -> None:
    Notification(
        {"type": kind, "uid": user_id, "date": date, "content": content, "read": False, "is_global": False}
    ).save()


# --- Service ---


class CommunityBookService:
    def __init__(
        self,
        repository,
        storage: CommunityBookStorage,
        clock: Clock,
        ledger,
        settings=None,
        notifier: Callable = notify_user,
        parser: Callable | None = None,
        id_factory: Callable[[], str] = lambda: uuid.uuid4().hex,
    ):
        self.repository = repository
        self.ledger = ledger
        self.id_factory = id_factory
        self.storage = storage
        self.clock = clock
        self.settings = settings
        self.notifier = notifier
        self.parser = parser

    # Upload and confirm

    def upload(self, user, uploaded_file, form: UploadForm) -> dict:
        _require_user(user)
        self._check_rate_limits(user.id)
        try:
            validate_docx_upload(uploaded_file)
        except UploadValidationError as e:
            raise InvalidRequest(e.args[0]) from e
        self._check_form(form)
        self._check_titles_available(form, user.id)
        result = self._parse(uploaded_file, form.depth)
        uploaded_file.seek(0)
        stored = self._store(uploaded_file, user.id)
        token = signing.dumps(self._token_payload(user.id, stored, form), salt=TOKEN_SALT)
        return {"preview": _preview(result, form.depth), "upload_token": token}

    def confirm(self, user, token: str) -> ConfirmResult:
        """Create the book a token describes, once.

        The token's upload id is claimed atomically in the ledger before any
        write, so a repeated or concurrent confirm cannot create a second book:
        a repeat after success returns the same book, and a repeat while the
        first is still running is refused. A failed confirm releases its claim."""
        _require_user(user)
        payload = self._read_token(token, user)
        upload_id = payload["upload_id"]
        previous = self.ledger.claim(upload_id, user.id, self.clock.now())
        if previous is not None:
            return _previous_confirmation(previous)
        try:
            idx = self._submit(user, payload)
        except BaseException:
            self.ledger.release(upload_id)
            raise
        self.ledger.complete(upload_id, idx.title)
        self._notify_submitted(user, idx.title)
        return ConfirmResult(title=idx.title, created=True)

    def _submit(self, user, payload: dict):
        form = UploadForm(**payload["form"])
        self._check_rate_limits(user.id)
        self._check_titles_available(form, user.id)
        self._check_form(form)
        result = self._parse(self._open_stored(payload["file_path"]), form.depth)
        try:
            schema = build_schema(form.depth, form.title_en, form.title_he or form.title_en)
        except ParseError as e:
            raise InvalidRequest(e.args[0]) from e
        index_fields = {
            "title": form.title_en,
            "schema": schema,
            "communityBook": self._new_community_book(user.id, form.topics),
            "enDesc": form.description_en,
            "heDesc": form.description_he,
        }
        alt_structs = build_alt_structs(result, form.title_en, form.language in HEBREW_LANGUAGE_CODES)
        return self.repository.save_submission(index_fields, _version_attrs(form, payload, result, user), alt_structs)

    def _token_payload(self, user_id: int, stored, form: UploadForm) -> dict:
        return {
            "user_id": user_id,
            "upload_id": self.id_factory(),
            "issued_at": self.clock.now().isoformat(),
            "file_url": stored.url,
            "file_path": stored.path,
            "form": form.__dict__,
        }

    def _read_token(self, token: str, user) -> dict:
        if not token:
            raise InvalidRequest("upload_token is required")
        try:
            payload = signing.loads(token, salt=TOKEN_SALT)
            issued_at = datetime.fromisoformat(payload["issued_at"])
        except (signing.BadSignature, KeyError, TypeError, ValueError) as e:
            raise InvalidRequest("Invalid or expired upload token") from e
        if not payload.get("upload_id") or self.clock.now() - issued_at > TOKEN_MAX_AGE:
            raise InvalidRequest("Invalid or expired upload token")
        if payload.get("user_id") != user.id:
            raise BookNotFound("Upload not found")
        return payload

    def _check_form(self, form: UploadForm) -> None:
        if not form.title_en:
            raise InvalidRequest("English title is required")
        try:
            validate_title_en(form.title_en)
        except ParseError as e:
            raise InvalidRequest(e.args[0]) from e
        if form.depth not in (1, 2):
            raise InvalidRequest("depth must be 1 or 2")
        if form.language not in SUPPORTED_LANGUAGE_CODES:
            raise InvalidRequest("language must be English or Hebrew")

    def _check_rate_limits(self, user_id: int) -> None:
        """The daily cap (lifted for exempt users) and the pending cap (never lifted)."""
        since = self.clock.now() - timedelta(days=1)
        daily_capped = not is_rate_limit_exempt(user_id, self.settings)
        if daily_capped and self.repository.count_submitted_since(user_id, since) >= MAX_DAILY_SUBMISSIONS:
            raise RateLimited(f"Maximum {MAX_DAILY_SUBMISSIONS} submissions per day")
        if self.repository.count_pending(user_id) >= MAX_PENDING_SUBMISSIONS:
            raise RateLimited(f"Maximum {MAX_PENDING_SUBMISSIONS} pending submissions")

    def _check_titles_available(self, form: UploadForm, user_id: int) -> None:
        for title in (form.title_en, form.title_he):
            if not title:
                continue
            existing = self.repository.load(title)
            if existing and not _resubmittable_by(existing, user_id):
                raise TitleConflict(f'A text with the title "{title}" already exists.')

    def _parse(self, file_obj, depth: int):
        parser = self.parser or parse_document
        try:
            return parser(file_obj, "docx", depth)
        except ParseError as e:
            raise InvalidRequest(e.args[0] if e.args else INVALID_DOCX_MESSAGE) from e
        except MALFORMED_ARCHIVE_ERRORS as e:
            raise InvalidRequest(INVALID_DOCX_MESSAGE) from e

    def _store(self, uploaded_file, user_id: int):
        try:
            return self.storage.save(uploaded_file, generate_path(user_id))
        except Exception as e:
            logger.error("Community book file upload failed", error=str(e))
            raise PersistenceError("File upload failed. Please try again.") from e

    def _open_stored(self, path: str):
        try:
            return self.storage.open(path)
        except Exception as e:
            logger.error("Community book file download failed", error=str(e))
            raise PersistenceError("Failed to retrieve uploaded file. Please try again.") from e

    def _new_community_book(self, user_id: int, topics: list) -> dict:
        return {
            "status": CommunityBookStatus.SUBMITTED,
            "submittedBy": user_id,
            "submittedAt": self.clock.now(),
            "reviewedBy": None,
            "rejectionReason": None,
            "topics": topics or [],
        }

    def _notify_submitted(self, user, title: str) -> None:
        now = self.clock.now()
        self.notifier(
            user.id, "community_book_submitted", _notification_content("community_book_submitted", title), now
        )
        username = user.first_name or user.username
        admin_content = {
            "title": title,
            "submitter": username,
            "submitter_id": user.id,
            "en": f"New community book submission: '{title}' by {username}",
            "he": f"הגשת ספר קהילתי חדש: '{title}' מאת {username}",
        }
        for admin_id in community_book_admin_ids(self.settings):
            self.notifier(admin_id, "community_book_submitted", admin_content, now)

    # Listing

    def list_books(self, user, query: ListQuery) -> dict:
        """One page of books, newest first. next_cursor is passed back to get the page after it."""
        if query.limit < 1 or query.limit > MAX_PAGE_SIZE:
            raise InvalidRequest(f"limit must be between 1 and {MAX_PAGE_SIZE}")
        after = _decode_cursor(query.cursor) if query.cursor else None
        records = self.repository.list_page(self._list_filter(user, query), after, query.limit + 1)
        page = records[: query.limit]
        next_cursor = _encode_cursor(page[-1]) if len(records) > query.limit else None
        return {"books": self._serialize(page), "next_cursor": next_cursor}

    def _list_filter(self, user, query: ListQuery) -> dict:
        mongo_query = {"communityBook": {"$exists": True}}
        if query.mine:
            _require_user(user, "Authentication required to view your books")
            mongo_query["communityBook.submittedBy"] = user.id
        elif is_moderator(user, self.settings):
            if query.status:
                if query.status not in ALL_STATUSES:
                    raise InvalidRequest("Invalid status filter")
                mongo_query["communityBook.status"] = query.status
        else:
            mongo_query["communityBook.status"] = CommunityBookStatus.APPROVED
        return mongo_query

    def _serialize(self, records: list) -> list:
        names = self.repository.submitter_names(r.communityBook.get("submittedBy") for r in records)
        languages = self.repository.languages_by_title(r.title for r in records)
        books = []
        for record in records:
            cb = record.communityBook
            submitted_at = cb.get("submittedAt")
            books.append(
                {
                    "title": record.title,
                    "submitter": names.get(cb.get("submittedBy"), "Unknown"),
                    "description": {"en": getattr(record, "enDesc", ""), "he": getattr(record, "heDesc", "")},
                    "language": languages.get(record.title, "en"),
                    "status": cb.get("status"),
                    "submittedAt": submitted_at.isoformat() if submitted_at else None,
                    "categories": getattr(record, "categories", []),
                }
            )
        return books

    def bulk_books(self, titles: list[str]) -> dict:
        """The approved books among titles, keyed by title, in the shape the topic page's tab reads.

        Never answers for a book that is not approved, whoever asks: the route is cached on its URL."""
        if len(titles) > MAX_PAGE_SIZE:
            raise InvalidRequest(f"At most {MAX_PAGE_SIZE} titles may be requested at once")
        records = []
        for title in dict.fromkeys(titles):
            record = self.repository.load(title) if title and len(title) <= MAX_TITLE_LENGTH else None
            if record and is_community_book_publicly_readable(record) and record.is_community_book:
                records.append(record)
        names = self.repository.submitter_names(r.communityBook.get("submittedBy") for r in records)
        return {r.title: _topic_page_entry(r, names) for r in records}

    # Moderation

    def transition(self, user, title: str, action: Action, reason: str = "") -> CommunityBookStatus:
        """Move a book along TRANSITIONS[action]; the stored book is unchanged on any error."""
        rule = TRANSITIONS[action]
        _require_user(user)
        if rule.actor == Actor.MODERATOR and not is_moderator(user, self.settings):
            raise Forbidden
        if rule.requires_reason and not reason:
            raise InvalidRequest("Rejection reason is required")
        idx = self._load_book(title)
        cb = idx.communityBook
        self._check_actor(user, cb, rule.actor)
        if cb.get("status") not in rule.sources:
            raise InvalidTransition(f"Cannot {action} a book that is {cb.get('status')}")
        cb["status"] = rule.target
        if rule.actor == Actor.MODERATOR:
            cb["reviewedBy"] = user.id
        if reason:
            cb["rejectionReason"] = reason
        idx.hidden = rule.hidden
        self.repository.save(idx)
        if rule.notification and cb.get("submittedBy"):
            content = _notification_content(rule.notification, idx.title, reason or None)
            self.notifier(cb["submittedBy"], rule.notification, content, self.clock.now())
        return rule.target

    def _load_book(self, title: str):
        if len(title) > MAX_TITLE_LENGTH:
            raise InvalidRequest("Invalid title")
        idx = self.repository.load(title)
        if not idx or not idx.is_community_book:
            raise BookNotFound
        return idx

    @staticmethod
    def _check_actor(user, cb: dict, actor: Actor) -> None:
        is_submitter = cb.get("submittedBy") == user.id
        if actor == Actor.SUBMITTER and not is_submitter:
            raise BookNotFound
        if actor == Actor.MODERATOR and is_submitter:
            raise Forbidden("You cannot review your own submission")


def _require_user(user, message: str | None = None) -> None:
    if not user.is_authenticated:
        raise NotAuthenticated(message)


def _resubmittable_by(idx, user_id: int) -> bool:
    return (
        idx.is_community_book
        and idx.communityBook.get("submittedBy") == user_id
        and idx.communityBook.get("status") in RESUBMITTABLE_STATUSES
    )


def _encode_cursor(record) -> str:
    return signing.dumps([record.communityBook["submittedAt"].isoformat(), record.title], salt=CURSOR_SALT)


def _decode_cursor(cursor: str) -> tuple:
    try:
        submitted_at, title = signing.loads(cursor, salt=CURSOR_SALT)
        return datetime.fromisoformat(submitted_at), str(title)
    except (signing.BadSignature, TypeError, ValueError) as e:
        raise InvalidRequest("Invalid cursor") from e


def _version_attrs(form: UploadForm, payload: dict, result, user) -> dict:
    is_hebrew = form.language in HEBREW_LANGUAGE_CODES
    attrs = {
        "language": "he" if is_hebrew else "en",
        "versionTitle": f"Author Submission - {user.first_name or user.username}",
        "versionSource": payload["file_url"],
        "chapter": build_jagged_array(result),
        "actualLanguage": "he" if is_hebrew else "en",
        "isSource": True,
        "isPrimary": True,
        "direction": "rtl" if is_hebrew else "ltr",
    }
    if form.license:
        attrs["license"] = form.license
    return attrs


def _preview(result, depth: int) -> dict:
    return {
        "chapters": [
            {"title": ch.title, "section_count": len(ch.sections), "word_count": ch.word_count}
            for ch in result.chapters
        ],
        "total_chapters": len(result.chapters),
        "total_words": result.total_words,
        "depth": depth,
    }
