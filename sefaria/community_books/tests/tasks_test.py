"""Persistence through sefaria.tracker, the Community category, and the listing task.

These run the real model layer on the mocked Mongo; each test removes the
book it created."""

import re
from datetime import datetime
from pathlib import Path

import pytest

from sefaria import tracker
from sefaria.celery_setup.app import TASK_PACKAGES
from sefaria.celery_setup.config import CeleryQueue
from sefaria.community_books import tasks
from sefaria.community_books.errors import InvalidRequest, PersistenceError
from sefaria.community_books.parser import build_schema
from sefaria.community_books.service import (
    COMMUNITY_CATEGORY,
    IndexRepository,
    cached_url_patterns,
    ensure_community_category,
    is_community_book_publicly_readable,
)
from sefaria.community_books.statuses import CommunityBookStatus
from sefaria.model import Category, Index, library
from sefaria.system.database import db
from sefaria.system.exceptions import DuplicateRecordError

TITLE = "Tasks Test Community Book"
SUBMITTER_ID = 9201
CHAPTER = [["One one", "One two"], ["Two one"]]
SEGMENT_REFS = [f"{TITLE} 1:1", f"{TITLE} 1:2", f"{TITLE} 2:1"]


def _index_fields(title=TITLE) -> dict:
    return {
        "title": title,
        "schema": build_schema(2, title, f"{title} he"),
        "communityBook": {
            "status": CommunityBookStatus.SUBMITTED,
            "submittedBy": SUBMITTER_ID,
            "submittedAt": datetime(2026, 12, 1),
            "reviewedBy": None,
            "rejectionReason": None,
            "topics": [],
        },
        "enDesc": "",
        "heDesc": "",
    }


def _version_attrs() -> dict:
    return {
        "language": "en",
        "versionTitle": "Author Submission - Tester",
        "versionSource": "memory://tasks",
        "chapter": CHAPTER,
        "actualLanguage": "en",
        "isSource": True,
        "isPrimary": True,
        "direction": "ltr",
    }


def _purge(title=TITLE) -> None:
    if title in library._index_map:
        library.remove_index_record_from_cache(library._index_map[title])
    db.index.delete_many({"title": title})
    db.texts.delete_many({"title": title})
    db.vstate.delete_many({"title": title})
    db.history.delete_many({"ref": {"$regex": f"^{title}"}})
    db.index_queue.delete_many({"ref": {"$regex": f"^{title}"}})


@pytest.fixture
def clean_book():
    _purge()
    yield
    _purge()
    library.rebuild_toc()


@pytest.fixture
def search_on(monkeypatch, settings):
    """Search indexing on, with Elasticsearch replaced by a list of the book documents it would get."""
    monkeypatch.setattr("sefaria.settings.SEARCH_INDEX_ON_SAVE", True)
    settings.SEARCH_INDEX_ON_SAVE = True
    indexed_books = []
    monkeypatch.setattr("sefaria.search.index_book_doc", lambda idx: indexed_books.append(idx.title))
    return indexed_books


def _queued_refs() -> list:
    return sorted(doc["ref"] for doc in db.index_queue.find({"ref": {"$regex": f"^{TITLE}"}}))


def _toc_titles(nodes) -> set:
    titles = set()
    for node in nodes:
        titles |= {node["title"]} if "title" in node and "contents" not in node else set()
        titles |= _toc_titles(node.get("contents", []))
    return titles


# --- Version through the tracker ---


def test_submission_writes_text_with_a_history_entry_per_segment(clean_book):
    IndexRepository(publisher=lambda title: None).save_submission(_index_fields(), _version_attrs())

    history = sorted(
        (doc["ref"], doc["rev_type"], doc["user"]) for doc in db.history.find({"ref": {"$regex": f"^{TITLE} "}})
    )
    stored = db.texts.find_one({"title": TITLE})
    assert (history, stored["chapter"]) == ([(ref, "add text", SUBMITTER_ID) for ref in SEGMENT_REFS], CHAPTER)


def test_submission_history_keeps_unapproved_text_out_of_the_search_queue(clean_book, search_on):
    IndexRepository(publisher=lambda title: None).save_submission(_index_fields(), _version_attrs())

    assert _queued_refs() == []


def test_failed_text_write_leaves_no_book_and_no_version(clean_book, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("segment write failed")

    monkeypatch.setattr(tracker, "modify_bulk_text", fail)

    with pytest.raises(PersistenceError):
        IndexRepository(publisher=lambda title: None).save_submission(_index_fields(), _version_attrs())
    assert (db.index.count_documents({"title": TITLE}), db.texts.count_documents({"title": TITLE})) == (0, 0)


def _hyphenated_fields() -> dict:
    """What an upload of "Bad-Title" would reach Index with if the form check were skipped."""
    fields = _index_fields()
    fields["title"] = "Bad-Title"
    fields["schema"]["key"] = "Bad-Title"
    fields["schema"]["titles"][0]["text"] = "Bad-Title"
    return fields


def test_index_refusing_a_title_is_a_client_error_not_a_server_one(clean_book):
    with pytest.raises(InvalidRequest, match="hyphens") as raised:
        IndexRepository(publisher=lambda title: None).save_submission(_hyphenated_fields(), _version_attrs())
    assert (raised.value.status, db.index.count_documents({"title": "Bad-Title"})) == (400, 0)


def test_refused_resubmission_keeps_the_old_text_and_state(clean_book):
    repo = IndexRepository(publisher=lambda title: None)
    repo.save_submission(_index_fields(), _version_attrs())
    idx = Index().load({"title": TITLE})
    idx.communityBook["status"] = CommunityBookStatus.REJECTED
    idx.communityBook["rejectionReason"] = "No"
    repo.save(idx)
    refused = _index_fields()
    refused["communityBook"]["status"] = "not-a-status"

    with pytest.raises(InvalidRequest):
        repo.save_submission(refused, _version_attrs())

    kept = Index().load({"title": TITLE})
    assert (kept.communityBook["status"], db.texts.find_one({"title": TITLE})["chapter"]) == (
        CommunityBookStatus.REJECTED,
        CHAPTER,
    )


# --- Community category ---


class FakeCategory:
    """Category's load/save contract over a shared in-memory store."""

    store: list = []
    fail_with = None

    def load(self, query):
        return next((c for c in self.store if c.path == query["path"]), None)

    def add_primary_titles(self, en, he):
        self.titles = (en, he)

    def save(self, override_dependencies=False):
        if self.fail_with:
            raise self.fail_with
        self.store.append(self)
        return self


@pytest.fixture
def fake_category():
    FakeCategory.store = []
    FakeCategory.fail_with = None
    return FakeCategory


def test_category_is_created_on_first_confirm_and_reused_after(fake_category):
    created = [ensure_community_category(fake_category), ensure_community_category(fake_category)]

    stored = [(c.path, c.lastPath, c.depth, c.titles) for c in fake_category.store]
    assert (created, stored) == ([True, False], [([COMMUNITY_CATEGORY], COMMUNITY_CATEGORY, 1, ("Community", "קהילה"))])


def test_category_created_by_a_concurrent_confirm_is_not_an_error(fake_category):
    fake_category.fail_with = DuplicateRecordError("Category with path ['Community'] already exists")

    assert (ensure_community_category(fake_category), fake_category.store) == (False, [])


def test_creating_the_category_does_not_rebuild_the_library(monkeypatch):
    """The Category "save" observers rebuild the whole library and TOC: on the full library that
    copies about 450 MB into the worker and OOM-killed a 3Gi web container on the first confirm."""
    original = db.category.find_one({"path": [COMMUNITY_CATEGORY]})
    db.category.delete_many({"path": [COMMUNITY_CATEGORY]})
    rebuilds = []
    monkeypatch.setattr(library, "rebuild", lambda *args, **kwargs: rebuilds.append("rebuild"))
    monkeypatch.setattr(library, "rebuild_toc", lambda *args, **kwargs: rebuilds.append("rebuild_toc"))
    try:
        created = ensure_community_category()
        stored = db.category.count_documents({"path": [COMMUNITY_CATEGORY]})
    finally:
        db.category.delete_many({"path": [COMMUNITY_CATEGORY]})
        if original:
            db.category.insert_one(original)

    assert (created, stored, rebuilds) == (True, 1, [])


def test_category_that_exists_is_left_as_it_is():
    before = Category().load({"path": [COMMUNITY_CATEGORY]})

    created = ensure_community_category()

    after = Category().load({"path": [COMMUNITY_CATEGORY]})
    assert (created, after._id, db.category.count_documents({"path": [COMMUNITY_CATEGORY]})) == (False, before._id, 1)


# --- Listing task on approve ---


class RecordingTask:
    def __init__(self):
        self.queued = []
        self.ran = []

    def apply_async(self, args, queue):
        self.queued.append((args, queue))

    def __call__(self, title):
        self.ran.append(title)


def test_celery_on_queues_the_listing_task_on_the_tasks_queue():
    task = RecordingTask()

    tasks.queue_refresh_listing(TITLE, celery_enabled=True, task=task)

    assert (task.queued, task.ran) == ([([TITLE], CeleryQueue.TASKS.value)], [])


def test_failed_resubmission_write_restores_the_old_index_and_text(clean_book, monkeypatch):
    repo = IndexRepository(publisher=lambda title: None)
    repo.save_submission(_index_fields(), _version_attrs())
    idx = Index().load({"title": TITLE})
    idx.communityBook["status"] = CommunityBookStatus.REJECTED
    idx.communityBook["rejectionReason"] = "No"
    repo.save(idx)
    resubmission = _index_fields()
    resubmission["enDesc"] = "new description"

    def fail(*args, **kwargs):
        raise RuntimeError("segment write failed")

    monkeypatch.setattr(tracker, "modify_bulk_text", fail)
    with pytest.raises(PersistenceError):
        repo.save_submission(resubmission, _version_attrs())

    kept = Index().load({"title": TITLE})
    assert (
        kept.communityBook["status"],
        kept.communityBook["rejectionReason"],
        kept.enDesc,
        [v["chapter"] for v in db.texts.find({"title": TITLE})],
    ) == (CommunityBookStatus.REJECTED, "No", "", [CHAPTER])


def test_celery_off_runs_the_listing_task_in_process_sync():
    task = RecordingTask()

    tasks.queue_refresh_listing(TITLE, celery_enabled=False, task=task)

    assert (task.queued, task.ran) == ([], [TITLE])


def test_moderation_save_hands_the_title_to_the_publisher_sync(clean_book):
    published = []
    repo = IndexRepository(publisher=published.append)
    repo.save_submission(_index_fields(), _version_attrs())
    idx = Index().load({"title": TITLE})
    idx.communityBook["status"] = CommunityBookStatus.APPROVED
    idx.hidden = False

    repo.save(idx)

    assert (published, library.get_index(TITLE).communityBook["status"]) == ([TITLE], CommunityBookStatus.APPROVED)


@pytest.fixture
def bans(monkeypatch):
    """The Varnish bans a save sends, with Varnish on."""
    sent = []
    monkeypatch.setattr("sefaria.settings.USE_VARNISH", True)
    monkeypatch.setattr("sefaria.system.varnish.common.ban_url", sent.append)
    return sent


# Every form a client sends a book's cached URL in: Varnish bans on the URL exactly as sent.
SLUG = TITLE.replace(" ", "_")
ENCODED = TITLE.replace(" ", "%20")
CACHED_URLS = [
    f"/api/texts/{ENCODED}%201?context=0",
    f"/api/texts/{SLUG}.1",
    f"/api/v3/texts/{SLUG}.1?version=primary&return_format=wrap_all_entities",
    f"/api/links/{ENCODED}.1",
    f"/api/related/{TITLE.replace(' ', '+')}.1",
    f"/api/index/{ENCODED}",
    f"/api/v2/index/{SLUG}?with_content_counts=1",
    f"/api/v2/raw/index/{SLUG}",
    f"/api/bulktext/Genesis.1|{ENCODED}.1:1",
]
OTHER_BOOKS_URLS = ["/api/texts/Genesis.1", f"/api/texts/{SLUG}let.1", f"/api/texts/Other_{SLUG}.1"]


def _unbanned(urls, bans) -> list:
    return [url for url in urls if not any(re.search(ban, url) for ban in bans)]


@pytest.mark.parametrize("status", [CommunityBookStatus.APPROVED, CommunityBookStatus.WITHDRAWN])
def test_moderation_save_bans_the_books_cached_urls_in_every_encoding(clean_book, bans, status):
    repo = IndexRepository(publisher=lambda title: None)
    repo.save_submission(_index_fields(), _version_attrs())
    idx = Index().load({"title": TITLE})
    idx.communityBook["status"] = status

    repo.save(idx)

    assert (_unbanned(CACHED_URLS, bans), _unbanned(OTHER_BOOKS_URLS, bans)) == ([], OTHER_BOOKS_URLS)


def test_ban_patterns_match_a_title_with_punctuation_encoded_or_not():
    title = "Rabbi's Book, Part-2 (Notes)"
    urls = [
        "/api/texts/Rabbi%27s%20Book%2C%20Part-2%20(Notes)%201?context=0",
        "/api/texts/Rabbi's_Book,_Part-2_(Notes).1",
        "/api/v3/texts/rabbi%27s%20book%2c%20part-2%20%28notes%29.1",
    ]

    patterns = cached_url_patterns(title)

    assert (_unbanned(urls, patterns), [p for p in patterns if "\\" in p or " " in p]) == ([], [])


def test_listing_task_bans_the_books_cached_urls_again_after_the_refresh(clean_book, bans):
    repo = IndexRepository(publisher=lambda title: None)
    repo.save_submission(_index_fields(), _version_attrs())
    idx = Index().load({"title": TITLE})
    idx.communityBook["status"] = CommunityBookStatus.APPROVED
    idx.hidden = False
    repo.save(idx)
    bans.clear()

    tasks.refresh_listing(TITLE)

    assert _unbanned(CACHED_URLS, bans) == []


@pytest.mark.parametrize(
    ("before", "after", "readable"),
    [
        (CommunityBookStatus.SUBMITTED, CommunityBookStatus.APPROVED, True),
        (CommunityBookStatus.APPROVED, CommunityBookStatus.WITHDRAWN, False),
    ],
)
def test_read_gate_follows_a_moderation_change_made_after_its_index_was_cached(clean_book, before, after, readable):
    """A Ref cached before the change still holds the old Index; the gate must answer from the current one."""
    repo = IndexRepository(publisher=lambda title: None)
    repo.save_submission(_index_fields(), _version_attrs())
    idx = Index().load({"title": TITLE})
    idx.communityBook["status"] = before
    repo.save(idx)
    held_by_a_cached_ref = library.get_index(TITLE)

    idx.communityBook["status"] = after
    repo.save(idx)

    assert (
        held_by_a_cached_ref.communityBook["status"],
        is_community_book_publicly_readable(held_by_a_cached_ref),
    ) == (
        before,
        readable,
    )


def _task_packages_in_source() -> set:
    """The package of every module that defines a Celery task, as autodiscover_tasks names it."""
    root = Path(__file__).resolve().parents[3]
    skip = {"venv", "node_modules", "static", "e2e-tests", ".claude", ".git"}
    packages = set()
    for path in root.rglob("*.py"):
        relative = path.relative_to(root)
        if skip & set(relative.parts) or "tests" in relative.parts:
            continue
        if "@app.task" not in path.read_text(encoding="utf-8", errors="ignore"):
            continue
        module = ".".join(relative.with_suffix("").parts)
        packages.add(module.split(".tasks")[0])
    return packages


def test_the_worker_discovers_every_package_that_defines_a_task():
    assert _task_packages_in_source() - set(TASK_PACKAGES) == set()


def test_moderation_save_sends_no_bans_when_varnish_is_off(clean_book, monkeypatch):
    sent = []
    monkeypatch.setattr("sefaria.system.varnish.common.ban_url", sent.append)
    monkeypatch.setattr("sefaria.settings.USE_VARNISH", False)
    repo = IndexRepository(publisher=lambda title: None)
    repo.save_submission(_index_fields(), _version_attrs())

    repo.save(Index().load({"title": TITLE}))

    assert sent == []


def test_sync_listing_task_lists_an_approved_book_and_queues_its_text_for_search(clean_book, search_on):
    repo = IndexRepository(publisher=tasks.refresh_listing)
    repo.save_submission(_index_fields(), _version_attrs())
    idx = Index().load({"title": TITLE})
    idx.communityBook["status"] = CommunityBookStatus.APPROVED
    idx.hidden = False

    repo.save(idx)

    assert (TITLE in _toc_titles(library.get_toc()), search_on, _queued_refs()) == (True, [TITLE], SEGMENT_REFS)


def test_sync_listing_task_takes_a_withdrawn_book_out_of_the_toc(clean_book, search_on):
    repo = IndexRepository(publisher=tasks.refresh_listing)
    repo.save_submission(_index_fields(), _version_attrs())
    idx = Index().load({"title": TITLE})
    idx.communityBook["status"] = CommunityBookStatus.APPROVED
    idx.hidden = False
    repo.save(idx)
    db.index_queue.delete_many({"ref": {"$regex": f"^{TITLE}"}})

    idx.communityBook["status"] = CommunityBookStatus.WITHDRAWN
    idx.hidden = True
    repo.save(idx)

    assert (TITLE in _toc_titles(library.get_toc()), search_on, _queued_refs()) == (False, [TITLE], [])


@pytest.fixture
def search_deletes(search_on, monkeypatch):
    """Elasticsearch deletes the task would send, as ("book", title) and ("version", title, versionTitle, lang)."""
    deletes = []
    monkeypatch.setattr("sefaria.search.delete_book_doc", lambda title: deletes.append(("book", title)))
    monkeypatch.setattr(
        "sefaria.search.delete_version",
        lambda index, vtitle, lang, old_title=None: deletes.append(("version", index.title, vtitle, lang)),
    )
    return deletes


def _approve_then(repo, status, **cb_fields):
    idx = Index().load({"title": TITLE})
    idx.communityBook["status"] = CommunityBookStatus.APPROVED
    idx.hidden = False
    repo.save(idx)
    idx.communityBook.update(status=status, **cb_fields)
    idx.hidden = True
    repo.save(idx)


@pytest.mark.parametrize(
    ("status", "fields"),
    [(CommunityBookStatus.WITHDRAWN, {}), (CommunityBookStatus.REJECTED, {"rejectionReason": "Off topic"})],
)
def test_listing_task_deletes_a_book_that_leaves_approved_from_search(clean_book, search_deletes, status, fields):
    repo = IndexRepository(publisher=tasks.refresh_listing)
    repo.save_submission(_index_fields(), _version_attrs())
    _approve_then(repo, status, **fields)

    assert search_deletes[-2:] == [("book", TITLE), ("version", TITLE, "Author Submission - Tester", "en")]


def test_listing_task_deletes_nothing_from_search_while_a_book_is_approved(clean_book, search_deletes):
    repo = IndexRepository(publisher=tasks.refresh_listing)
    repo.save_submission(_index_fields(), _version_attrs())
    idx = Index().load({"title": TITLE})
    idx.communityBook["status"] = CommunityBookStatus.APPROVED
    idx.hidden = False
    repo.save(idx)

    assert search_deletes == []
