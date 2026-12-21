import copy
import threading
from datetime import datetime, timedelta
from io import BytesIO
from types import SimpleNamespace

import pytest
from django.core import signing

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
from sefaria.community_books.parser import Chapter, ParseResult
from sefaria.community_books.service import (
    MAX_DAILY_SUBMISSIONS,
    MAX_PENDING_SUBMISSIONS,
    TOKEN_MAX_AGE,
    TOKEN_SALT,
    Action,
    CommunityBookService,
    ListQuery,
    UploadForm,
)
from sefaria.community_books.statuses import CommunityBookStatus
from sefaria.community_books.storage import StoredFile

START = datetime(2026, 12, 1, 12, 0, 0)


class FakeClock:
    def __init__(self, now=START):
        self.current = now

    def now(self):
        return self.current

    def advance(self, delta):
        self.current += delta


class FakeBook:
    def __init__(self, title, community_book, hidden=True, **attrs):
        self.title = title
        self.communityBook = community_book
        self.hidden = hidden
        self.__dict__.update(attrs)

    @property
    def is_community_book(self):
        return self.communityBook is not None


class FakeRepository:
    """In-memory books; load() hands out copies so only save() changes what is stored."""

    def __init__(self):
        self.books = {}
        self.saves = 0
        self.fail_saves = False

    def add(self, book):
        self.books[book.title] = copy.deepcopy(book)

    def stored(self, title):
        return self.books[title]

    def load(self, title):
        book = self.books.get(title)
        return copy.deepcopy(book) if book else None

    def count_submitted_since(self, user_id, since):
        return sum(
            1
            for b in self.books.values()
            if b.communityBook["submittedBy"] == user_id and b.communityBook["submittedAt"] > since
        )

    def count_pending(self, user_id):
        return sum(
            1
            for b in self.books.values()
            if b.communityBook["submittedBy"] == user_id and b.communityBook["status"] == CommunityBookStatus.SUBMITTED
        )

    def save(self, idx):
        if self.fail_saves:
            raise PersistenceError
        self.saves += 1
        self.books[idx.title] = copy.deepcopy(idx)

    def list_page(self, query, after, limit):
        """Applies the two filters the service builds, then the same newest-first key order as Mongo."""
        books = [
            b
            for b in self.books.values()
            if b.communityBook["submittedBy"] == query.get("communityBook.submittedBy", b.communityBook["submittedBy"])
            and b.communityBook["status"] == query.get("communityBook.status", b.communityBook["status"])
        ]
        books.sort(key=lambda b: (b.communityBook["submittedAt"], b.title), reverse=True)
        if after:
            books = [b for b in books if (b.communityBook["submittedAt"], b.title) < after]
        return [copy.deepcopy(b) for b in books[:limit]]

    def submitter_names(self, user_ids):
        return {uid: f"user{uid}" for uid in user_ids}

    def languages_by_title(self, titles):
        return dict.fromkeys(titles, "en")

    def save_submission(self, index_fields, version_attrs, alt_structs=None):
        book = FakeBook(
            index_fields["title"],
            index_fields["communityBook"],
            enDesc=index_fields["enDesc"],
            heDesc=index_fields["heDesc"],
            version=version_attrs,
            alt_structs=alt_structs,
        )
        self.save(book)
        return book


class FakeLedger:
    """Same contract as ConfirmationLedger, with a lock standing in for the unique _id."""

    def __init__(self):
        self.records = {}
        self.lock = threading.Lock()

    def claim(self, upload_id, user_id, now):
        with self.lock:
            if upload_id in self.records:
                return dict(self.records[upload_id])
            self.records[upload_id] = {"state": "pending", "userId": user_id, "claimedAt": now}
            return None

    def complete(self, upload_id, title):
        self.records[upload_id] = {**self.records[upload_id], "state": "done", "title": title}

    def release(self, upload_id):
        with self.lock:
            if self.records.get(upload_id, {}).get("state") == "pending":
                del self.records[upload_id]


class FakeStorage:
    def __init__(self):
        self.files = {}

    def save(self, file_obj, path):
        file_obj.seek(0)
        self.files[path] = file_obj.read()
        return StoredFile(path=path, url=f"memory://{path}")

    def open(self, path):
        return BytesIO(self.files[path])


class FakeUploadedFile(BytesIO):
    def __init__(self, data, name="book.docx"):
        super().__init__(data)
        self.name = name
        self.size = len(data)


def _docx_bytes():
    import zipfile

    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", "<w:document/>")
    return buf.getvalue()


def _parse_result():
    chapter = Chapter(title="Chapter One", sections=[], content=["Some body text."], word_count=3)
    return ParseResult(chapters=[chapter], total_words=3, structure_depth=1)


def _user(uid, staff=False, name="Reader"):
    return SimpleNamespace(id=uid, is_authenticated=True, is_staff=staff, first_name=name, username=f"user{uid}")


ANONYMOUS = SimpleNamespace(id=None, is_authenticated=False, is_staff=False)
SUBMITTER = _user(1)
MODERATOR = _user(2)
STRANGER = _user(3)


def _book(title="A Book", status=CommunityBookStatus.SUBMITTED, submitted_by=SUBMITTER.id, submitted_at=START):
    return FakeBook(
        title,
        {
            "status": status,
            "submittedBy": submitted_by,
            "submittedAt": submitted_at,
            "reviewedBy": None,
            "rejectionReason": None,
            "topics": [],
        },
        hidden=status != CommunityBookStatus.APPROVED,
    )


@pytest.fixture
def repo():
    return FakeRepository()


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def notifications():
    return []


@pytest.fixture
def ledger():
    return FakeLedger()


@pytest.fixture
def service(repo, clock, notifications, ledger):
    settings = SimpleNamespace(COMMUNITY_BOOK_ADMIN_IDS=[MODERATOR.id])
    return CommunityBookService(
        repository=repo,
        storage=FakeStorage(),
        clock=clock,
        ledger=ledger,
        settings=settings,
        notifier=lambda uid, kind, content, date: notifications.append((uid, kind, content["title"], date)),
        parser=lambda file_obj, fmt, depth: _parse_result(),
    )


def _upload(service, user=SUBMITTER, title="My Book"):
    form = UploadForm(title_en=title, title_he=f"{title} he", description_en="desc")
    return service.upload(user, FakeUploadedFile(_docx_bytes()), form)


class TestTransitions:
    @pytest.mark.parametrize(
        ("action", "start", "user", "expected"),
        [
            (Action.APPROVE, CommunityBookStatus.SUBMITTED, MODERATOR, CommunityBookStatus.APPROVED),
            (Action.REJECT, CommunityBookStatus.SUBMITTED, MODERATOR, CommunityBookStatus.REJECTED),
            (Action.WITHDRAW, CommunityBookStatus.SUBMITTED, SUBMITTER, CommunityBookStatus.WITHDRAWN),
            (Action.WITHDRAW, CommunityBookStatus.APPROVED, SUBMITTER, CommunityBookStatus.WITHDRAWN),
        ],
    )
    def test_allowed_transition_stores_new_status(self, service, repo, action, start, user, expected):
        repo.add(_book(status=start))
        assert service.transition(user, "A Book", action, reason="Off topic") == expected
        assert repo.stored("A Book").communityBook["status"] == expected

    @pytest.mark.parametrize(
        ("action", "start", "user"),
        [
            (Action.APPROVE, CommunityBookStatus.APPROVED, MODERATOR),
            (Action.APPROVE, CommunityBookStatus.REJECTED, MODERATOR),
            (Action.APPROVE, CommunityBookStatus.WITHDRAWN, MODERATOR),
            (Action.REJECT, CommunityBookStatus.APPROVED, MODERATOR),
            (Action.REJECT, CommunityBookStatus.WITHDRAWN, MODERATOR),
            (Action.WITHDRAW, CommunityBookStatus.REJECTED, SUBMITTER),
            (Action.WITHDRAW, CommunityBookStatus.WITHDRAWN, SUBMITTER),
        ],
    )
    def test_disallowed_transition_raises_and_writes_nothing(self, service, repo, notifications, action, start, user):
        repo.add(_book(status=start))
        with pytest.raises(InvalidTransition):
            service.transition(user, "A Book", action, reason="Off topic")
        assert repo.stored("A Book").communityBook["status"] == start
        assert repo.saves == 0
        assert notifications == []

    def test_approve_unhides_records_reviewer_and_notifies_submitter(self, service, repo, notifications, clock):
        repo.add(_book())
        service.transition(MODERATOR, "A Book", Action.APPROVE)
        stored = repo.stored("A Book")
        assert (stored.hidden, stored.communityBook["reviewedBy"]) == (False, MODERATOR.id)
        assert notifications == [(SUBMITTER.id, "community_book_approved", "A Book", clock.now())]

    def test_reject_stores_reason_and_hides(self, service, repo):
        repo.add(_book())
        service.transition(MODERATOR, "A Book", Action.REJECT, reason="Off topic")
        stored = repo.stored("A Book")
        assert (stored.hidden, stored.communityBook["rejectionReason"]) == (True, "Off topic")

    def test_reject_without_reason_writes_nothing(self, service, repo):
        repo.add(_book())
        with pytest.raises(InvalidRequest, match="reason"):
            service.transition(MODERATOR, "A Book", Action.REJECT, reason="")
        assert repo.saves == 0

    def test_withdraw_does_not_record_a_reviewer(self, service, repo, notifications):
        repo.add(_book())
        service.transition(SUBMITTER, "A Book", Action.WITHDRAW)
        assert repo.stored("A Book").communityBook["reviewedBy"] is None
        assert notifications == []

    def test_moderator_cannot_review_own_submission(self, service, repo):
        repo.add(_book(submitted_by=MODERATOR.id))
        with pytest.raises(Forbidden):
            service.transition(MODERATOR, "A Book", Action.APPROVE)
        assert repo.stored("A Book").communityBook["status"] == CommunityBookStatus.SUBMITTED

    def test_non_moderator_cannot_approve(self, service, repo):
        repo.add(_book())
        with pytest.raises(Forbidden):
            service.transition(STRANGER, "A Book", Action.APPROVE)
        assert repo.saves == 0

    def test_non_owner_withdraw_is_not_found(self, service, repo):
        repo.add(_book())
        with pytest.raises(BookNotFound):
            service.transition(STRANGER, "A Book", Action.WITHDRAW)
        assert repo.stored("A Book").communityBook["status"] == CommunityBookStatus.SUBMITTED

    def test_anonymous_transition_requires_authentication(self, service, repo):
        repo.add(_book())
        with pytest.raises(NotAuthenticated):
            service.transition(ANONYMOUS, "A Book", Action.WITHDRAW)

    def test_missing_book_is_not_found(self, service):
        with pytest.raises(BookNotFound):
            service.transition(MODERATOR, "No Such Book", Action.APPROVE)

    def test_failed_save_sends_no_notification(self, service, repo, notifications):
        repo.add(_book())
        repo.fail_saves = True
        with pytest.raises(PersistenceError):
            service.transition(MODERATOR, "A Book", Action.APPROVE)
        assert repo.stored("A Book").communityBook["status"] == CommunityBookStatus.SUBMITTED
        assert notifications == []

    def test_staff_can_approve_without_being_listed(self, service, repo):
        staff = _user(4, staff=True)
        repo.add(_book())
        assert service.transition(staff, "A Book", Action.APPROVE) == CommunityBookStatus.APPROVED
        assert repo.stored("A Book").communityBook["reviewedBy"] == staff.id

    def test_listed_moderator_can_filter_the_list_by_status(self, service, repo):
        repo.add(_book(title="Pending"))
        repo.add(_book(title="Approved", status=CommunityBookStatus.APPROVED))
        result = service.list_books(MODERATOR, ListQuery(status=CommunityBookStatus.SUBMITTED))
        assert [b["title"] for b in result["books"]] == ["Pending"]

    def test_admin_ids_are_read_at_call_time(self, service, repo):
        repo.add(_book())
        service.settings.COMMUNITY_BOOK_ADMIN_IDS = [STRANGER.id]
        service.transition(STRANGER, "A Book", Action.APPROVE)
        assert repo.stored("A Book").communityBook["reviewedBy"] == STRANGER.id


class TestUploadAndConfirm:
    def test_upload_then_confirm_creates_a_submitted_book(self, service, repo, clock, notifications):
        token = _upload(service)["upload_token"]
        result = service.confirm(SUBMITTER, token)
        stored = repo.stored("My Book")
        assert (result.title, result.created) == ("My Book", True)
        assert stored.communityBook["status"] == CommunityBookStatus.SUBMITTED
        assert stored.communityBook["submittedAt"] == clock.now()
        assert stored.version["chapter"] == ["Some body text."]
        assert notifications[0] == (SUBMITTER.id, "community_book_submitted", "My Book", clock.now())

    def test_upload_preview_describes_the_parse(self, service):
        preview = _upload(service)["preview"]
        assert preview == {
            "chapters": [{"title": "Chapter One", "section_count": 0, "word_count": 3}],
            "total_chapters": 1,
            "total_words": 3,
            "depth": 1,
        }

    def test_token_expires_by_the_injected_clock(self, service, repo, clock):
        token = _upload(service)["upload_token"]
        clock.advance(TOKEN_MAX_AGE + timedelta(seconds=1))
        with pytest.raises(InvalidRequest, match="expired"):
            service.confirm(SUBMITTER, token)
        assert repo.books == {}

    def test_tampered_token_is_rejected(self, service, repo):
        token = _upload(service)["upload_token"]
        with pytest.raises(InvalidRequest):
            service.confirm(SUBMITTER, token[:-2] + "xx")
        assert repo.books == {}

    def test_token_of_another_user_is_not_found(self, service, repo):
        token = _upload(service)["upload_token"]
        with pytest.raises(BookNotFound):
            service.confirm(STRANGER, token)
        assert repo.books == {}

    def test_confirm_rechecks_title_conflict(self, service, repo):
        token = _upload(service)["upload_token"]
        repo.add(_book(title="My Book", submitted_by=STRANGER.id))
        with pytest.raises(TitleConflict):
            service.confirm(SUBMITTER, token)
        assert repo.stored("My Book").communityBook["submittedBy"] == STRANGER.id

    def test_upload_requires_english_title(self, service):
        with pytest.raises(InvalidRequest, match="English title"):
            _upload(service, title="")

    @pytest.mark.parametrize(
        "title", ["My-Book", "Foo/Bar", "Back\\Slash", "A. Book", "Hello: World", "One, Two", "Caf\u00e9"]
    )
    def test_upload_rejects_a_title_index_would_refuse(self, service, repo, title):
        with pytest.raises(InvalidRequest, match="English title"):
            _upload(service, title=title)
        assert (repo.books, service.storage.files) == ({}, {})

    def test_confirm_maps_a_bad_title_in_the_token_to_a_client_error(self, service, repo):
        payload = signing.loads(_upload(service)["upload_token"], salt=TOKEN_SALT)
        payload["form"]["title_en"] = "Foo/Bar"
        token = signing.dumps(payload, salt=TOKEN_SALT)
        with pytest.raises(InvalidRequest, match="cannot contain '/'") as raised:
            service.confirm(SUBMITTER, token)
        assert (raised.value.status, repo.books) == (400, {})

    @pytest.mark.parametrize("language", ["other", "xx", ""])
    def test_upload_rejects_an_unsupported_language(self, service, repo, language):
        form = UploadForm(title_en="My Book", language=language)
        with pytest.raises(InvalidRequest, match="language"):
            service.upload(SUBMITTER, FakeUploadedFile(_docx_bytes()), form)
        assert (repo.books, service.storage.files) == ({}, {})

    def test_confirm_rejects_an_unsupported_language_in_the_token(self, service, repo):
        payload = signing.loads(_upload(service)["upload_token"], salt=TOKEN_SALT)
        payload["form"]["language"] = "other"
        with pytest.raises(InvalidRequest, match="language") as raised:
            service.confirm(SUBMITTER, signing.dumps(payload, salt=TOKEN_SALT))
        assert (raised.value.status, repo.books) == (400, {})

    @pytest.mark.parametrize("language", ["en", "he", "heb", "hebrew"])
    def test_supported_languages_are_accepted(self, service, language):
        form = UploadForm(title_en="My Book", language=language)
        assert service.upload(SUBMITTER, FakeUploadedFile(_docx_bytes()), form)["upload_token"]

    def test_upload_rejects_non_docx(self, service):
        with pytest.raises(InvalidRequest, match=r"\.docx"):
            service.upload(SUBMITTER, FakeUploadedFile(b"plain", name="book.txt"), UploadForm(title_en="X"))

    def test_token_payload_is_signed_with_the_upload_salt(self, service):
        token = _upload(service)["upload_token"]
        assert signing.loads(token, salt=TOKEN_SALT)["form"]["title_en"] == "My Book"


class TestIdempotentConfirm:
    def test_idempotent_repeat_confirm_returns_the_same_book(self, service, repo, notifications):
        token = _upload(service)["upload_token"]
        first = service.confirm(SUBMITTER, token)
        second = service.confirm(SUBMITTER, token)
        assert (first.title, first.created) == ("My Book", True)
        assert (second.title, second.created) == ("My Book", False)
        assert (repo.saves, len(repo.books)) == (1, 1)
        assert [n[1] for n in notifications] == ["community_book_submitted", "community_book_submitted"]

    def test_idempotent_repeat_skips_rate_limits(self, service, repo):
        token = _upload(service)["upload_token"]
        service.confirm(SUBMITTER, token)
        for i in range(MAX_DAILY_SUBMISSIONS):
            repo.add(_book(title=f"Book {i}"))
        assert service.confirm(SUBMITTER, token).title == "My Book"

    def test_idempotent_failed_confirm_releases_the_claim(self, service, repo, ledger):
        token = _upload(service)["upload_token"]
        repo.fail_saves = True
        with pytest.raises(PersistenceError):
            service.confirm(SUBMITTER, token)
        assert (ledger.records, repo.books) == ({}, {})
        repo.fail_saves = False
        assert service.confirm(SUBMITTER, token).created is True

    def test_concurrent_confirms_of_one_token_create_one_book(self, service, repo):
        token = _upload(service)["upload_token"]
        entered, release = threading.Event(), threading.Event()
        original = repo.save_submission

        def slow_save_submission(index_fields, version_attrs, alt_structs=None):
            entered.set()
            release.wait(timeout=5)
            return original(index_fields, version_attrs, alt_structs)

        repo.save_submission = slow_save_submission
        outcomes = []
        first = threading.Thread(target=lambda: outcomes.append(service.confirm(SUBMITTER, token)))
        first.start()
        entered.wait(timeout=5)
        with pytest.raises(ConfirmInProgress):
            service.confirm(SUBMITTER, token)
        release.set()
        first.join(timeout=5)
        assert [(o.title, o.created) for o in outcomes] == [("My Book", True)]
        assert (repo.saves, list(repo.books)) == (1, ["My Book"])

    def test_tokens_from_two_uploads_are_confirmed_independently(self, service, repo):
        first = _upload(service, title="Book One")["upload_token"]
        second = _upload(service, title="Book Two")["upload_token"]
        service.confirm(SUBMITTER, first)
        service.confirm(SUBMITTER, second)
        assert sorted(repo.books) == ["Book One", "Book Two"]


class TestCursorPaging:
    def _titles(self, result):
        return [b["title"] for b in result["books"]]

    def test_pages_walk_every_book_once_newest_first(self, service, repo):
        for i in range(5):
            repo.add(_book(title=f"Book {i}", status=CommunityBookStatus.APPROVED, submitted_at=START + timedelta(i)))
        seen, cursor = [], None
        for _ in range(3):
            result = service.list_books(ANONYMOUS, ListQuery(cursor=cursor, limit=2))
            seen.append(self._titles(result))
            cursor = result["next_cursor"]
        assert seen == [["Book 4", "Book 3"], ["Book 2", "Book 1"], ["Book 0"]]
        assert cursor is None

    def test_books_submitted_at_the_same_time_are_not_skipped(self, service, repo):
        for title in ("Alpha", "Beta", "Gamma"):
            repo.add(_book(title=title, status=CommunityBookStatus.APPROVED))
        first = service.list_books(ANONYMOUS, ListQuery(limit=2))
        second = service.list_books(ANONYMOUS, ListQuery(cursor=first["next_cursor"], limit=2))
        assert (self._titles(first), self._titles(second)) == (["Gamma", "Beta"], ["Alpha"])

    def test_book_added_between_pages_does_not_shift_the_next_page(self, service, repo):
        for i in range(3):
            repo.add(_book(title=f"Book {i}", status=CommunityBookStatus.APPROVED, submitted_at=START + timedelta(i)))
        first = service.list_books(ANONYMOUS, ListQuery(limit=2))
        repo.add(_book(title="Newest", status=CommunityBookStatus.APPROVED, submitted_at=START + timedelta(9)))
        second = service.list_books(ANONYMOUS, ListQuery(cursor=first["next_cursor"], limit=2))
        assert self._titles(second) == ["Book 0"]

    def test_tampered_cursor_is_rejected(self, service, repo):
        for i in range(3):
            repo.add(_book(title=f"Book {i}", status=CommunityBookStatus.APPROVED))
        cursor = service.list_books(ANONYMOUS, ListQuery(limit=1))["next_cursor"]
        with pytest.raises(InvalidRequest, match="cursor"):
            service.list_books(ANONYMOUS, ListQuery(cursor=cursor[:-2] + "xx", limit=1))

    @pytest.mark.parametrize("limit", [0, 101])
    def test_limit_out_of_range_is_rejected(self, service, limit):
        with pytest.raises(InvalidRequest, match="limit"):
            service.list_books(ANONYMOUS, ListQuery(limit=limit))

    def test_anonymous_list_shows_only_approved_books(self, service, repo):
        repo.add(_book(title="Approved", status=CommunityBookStatus.APPROVED))
        repo.add(_book(title="Pending", status=CommunityBookStatus.SUBMITTED))
        assert self._titles(service.list_books(ANONYMOUS, ListQuery())) == ["Approved"]

    def test_mine_lists_own_books_in_every_status(self, service, repo):
        repo.add(_book(title="Mine Pending", submitted_at=START + timedelta(1)))
        repo.add(_book(title="Mine Rejected", status=CommunityBookStatus.REJECTED))
        repo.add(_book(title="Theirs", submitted_by=STRANGER.id))
        assert self._titles(service.list_books(SUBMITTER, ListQuery(mine=True))) == ["Mine Pending", "Mine Rejected"]

    def test_mine_requires_authentication(self, service):
        with pytest.raises(NotAuthenticated):
            service.list_books(ANONYMOUS, ListQuery(mine=True))

    def test_book_fields_are_serialized(self, service, repo):
        repo.add(_book(title="Approved", status=CommunityBookStatus.APPROVED))
        book = service.list_books(ANONYMOUS, ListQuery())["books"][0]
        assert (book["submitter"], book["status"], book["submittedAt"]) == (
            f"user{SUBMITTER.id}",
            CommunityBookStatus.APPROVED,
            START.isoformat(),
        )


class TestRateLimits:
    def test_daily_cap_blocks_upload(self, service, repo):
        for i in range(MAX_DAILY_SUBMISSIONS):
            repo.add(_book(title=f"Book {i}", status=CommunityBookStatus.APPROVED))
        with pytest.raises(RateLimited, match="per day"):
            _upload(service)

    def test_daily_cap_window_follows_the_clock(self, service, repo, clock):
        for i in range(MAX_DAILY_SUBMISSIONS):
            repo.add(_book(title=f"Book {i}", status=CommunityBookStatus.APPROVED))
        clock.advance(timedelta(days=1, seconds=1))
        token = _upload(service)["upload_token"]
        assert signing.loads(token, salt=TOKEN_SALT)["user_id"] == SUBMITTER.id

    def test_pending_cap_blocks_upload(self, service, repo):
        for i in range(MAX_PENDING_SUBMISSIONS):
            repo.add(_book(title=f"Book {i}", submitted_at=START - timedelta(days=2)))
        with pytest.raises(RateLimited, match="pending"):
            _upload(service)

    def _fill_daily_cap(self, repo):
        for i in range(MAX_DAILY_SUBMISSIONS):
            repo.add(_book(title=f"Book {i}", status=CommunityBookStatus.APPROVED))

    def test_exempt_user_is_not_held_to_the_daily_cap(self, service, repo):
        self._fill_daily_cap(repo)
        service.settings.COMMUNITY_BOOK_RATE_LIMIT_EXEMPT_IDS = [SUBMITTER.id]
        token = _upload(service)["upload_token"]
        assert service.confirm(SUBMITTER, token).title == "My Book"

    def test_exempt_user_is_still_held_to_the_pending_cap(self, service, repo):
        for i in range(MAX_PENDING_SUBMISSIONS):
            repo.add(_book(title=f"Book {i}"))
        service.settings.COMMUNITY_BOOK_RATE_LIMIT_EXEMPT_IDS = [SUBMITTER.id]
        with pytest.raises(RateLimited, match="pending"):
            _upload(service)

    def test_exemption_of_another_user_does_not_apply(self, service, repo):
        self._fill_daily_cap(repo)
        service.settings.COMMUNITY_BOOK_RATE_LIMIT_EXEMPT_IDS = [STRANGER.id]
        with pytest.raises(RateLimited, match="per day"):
            _upload(service)

    @pytest.mark.parametrize(
        "exempt_setting",
        [{}, {"COMMUNITY_BOOK_RATE_LIMIT_EXEMPT_IDS": None}, {"COMMUNITY_BOOK_RATE_LIMIT_EXEMPT_IDS": []}],
    )
    def test_exemption_fails_closed_when_unset(self, service, repo, exempt_setting):
        self._fill_daily_cap(repo)
        service.settings = SimpleNamespace(COMMUNITY_BOOK_ADMIN_IDS=[MODERATOR.id], **exempt_setting)
        with pytest.raises(RateLimited, match="per day"):
            _upload(service)

    def test_confirm_rechecks_the_daily_cap(self, service, repo):
        token = _upload(service)["upload_token"]
        for i in range(MAX_DAILY_SUBMISSIONS):
            repo.add(_book(title=f"Book {i}", status=CommunityBookStatus.APPROVED))
        with pytest.raises(RateLimited):
            service.confirm(SUBMITTER, token)
        assert "My Book" not in repo.books
