"""GET /api/community-books/<title>/preview: the uploader and moderators read an
unapproved book; everyone else gets the one 404 a missing title gets.

The first part runs the real view over in-memory fakes, so it also shows that a
refused request read nothing. The second part saves real books and resolves the
route, to show the index and text come back in the /api/v2/index and
/api/v3/texts shapes."""

import json
from datetime import datetime
from types import SimpleNamespace
from unittest import mock

import pytest
from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory
from django.urls import resolve

from api import community_books as views
from sefaria.community_books.parser import build_schema
from sefaria.community_books.preview import CommunityBookPreview
from sefaria.community_books.service import IndexRepository
from sefaria.community_books.statuses import CommunityBookStatus
from sefaria.community_books.tasks import refresh_listing
from sefaria.community_books.tests.service_test import MODERATOR, STRANGER, SUBMITTER, FakeRepository, _book
from sefaria.model import Index, library
from sefaria.system.database import db
from sefaria.system.exceptions import InputError

PENDING = "Preview Pending Book"
APPROVED = "Preview Approved Book"
STAFF = SimpleNamespace(id=77, is_authenticated=True, is_staff=True)
NOT_FOUND = (404, {"error": "Book not found"}, "private, no-store")


class Reads:
    """Fake readers that record what they were asked for."""

    def __init__(self):
        self.calls = []

    def read_index(self, idx):
        self.calls.append(("index", idx.title))
        return {"title": idx.title, "communityBook": {"status": idx.communityBook["status"]}}

    def resolve_ref(self, tref):
        if tref == "garbage":
            raise InputError("Could not parse")
        book, _, section = tref.rpartition(" ")
        return SimpleNamespace(index=SimpleNamespace(title=book), normal=lambda: tref, section=section)

    def read_text(self, oref, request):
        self.calls.append(("text", oref.normal(), request.versions))
        return {"ref": oref.normal(), "versions": [{"text": ["segment"], "versionTitle": "Author Submission"}]}


@pytest.fixture
def repo():
    repository = FakeRepository()
    repository.add(_book(PENDING, submitted_by=SUBMITTER.id))
    repository.add(_book("Rejected Book", status=CommunityBookStatus.REJECTED, submitted_by=SUBMITTER.id))
    repository.add(_book("Withdrawn Book", status=CommunityBookStatus.WITHDRAWN, submitted_by=SUBMITTER.id))
    repository.add(_book(APPROVED, status=CommunityBookStatus.APPROVED, submitted_by=SUBMITTER.id))
    repository.add(SimpleNamespace(title="Genesis", communityBook=None, is_community_book=False))
    return repository


@pytest.fixture
def reads():
    return Reads()


@pytest.fixture
def fake_preview(repo, reads):
    preview = CommunityBookPreview(
        repository=repo,
        settings=SimpleNamespace(COMMUNITY_BOOK_ADMIN_IDS=[MODERATOR.id]),
        read_index=reads.read_index,
        resolve_ref=reads.resolve_ref,
        read_text=reads.read_text,
    )
    with mock.patch.object(views, "get_preview", return_value=preview):
        yield preview


def _call(user, title, query=None, method="GET"):
    request = RequestFactory().generic(method, f"/api/community-books/{title}/preview", "", QUERY_STRING=query or "")
    request.user = user
    response = views.preview(request, title)
    return response.status_code, json.loads(response.content), response["Cache-Control"]


def test_owner_reads_index_and_section_text(fake_preview, reads):
    status, body, cache = _call(SUBMITTER, PENDING, f"ref={PENDING} 1")
    assert (status, cache) == (200, "private, no-store")
    assert body == {
        "index": {"title": PENDING, "communityBook": {"status": CommunityBookStatus.SUBMITTED}},
        "text": {
            "ref": f"{PENDING} 1",
            "versions": [{"text": ["segment"], "versionTitle": "Author Submission"}],
        },
    }


@pytest.mark.parametrize("title", ["Rejected Book", "Withdrawn Book"])
def test_owner_reads_rejected_or_withdrawn_book(fake_preview, title):
    status, body, _ = _call(SUBMITTER, title)
    assert (status, body["index"]["title"], body["text"]) == (200, title, None)


def test_owner_passes_version_params_to_the_text_reader(fake_preview, reads):
    _call(SUBMITTER, PENDING, f"ref={PENDING} 2&version=english|Author Submission&version=source")
    assert reads.calls[-1] == ("text", f"{PENDING} 2", ("english|Author Submission", "source"))


@pytest.mark.parametrize("user", [MODERATOR, STAFF], ids=["moderator_admin_id", "moderator_staff"])
def test_moderator_reads_pending_book(fake_preview, user):
    status, body, _ = _call(user, PENDING, f"ref={PENDING} 1")
    assert (status, body["index"]["title"], body["text"]["ref"]) == (200, PENDING, f"{PENDING} 1")


@pytest.mark.parametrize(
    ("user", "title"),
    [
        (AnonymousUser(), PENDING),
        (STRANGER, PENDING),
        (SUBMITTER, "No Such Book"),
        (SUBMITTER, APPROVED),
        (MODERATOR, APPROVED),
        (MODERATOR, "Genesis"),
        (SUBMITTER, "x" * 501),
    ],
    ids=[
        "anonymous",
        "other_user",
        "missing",
        "approved_owner",
        "approved_moderator",
        "missing_community",
        "missing_long",
    ],
)
def test_same_404_reads_nothing(fake_preview, reads, user, title):
    status, body, cache = _call(user, title, f"ref={title} 1")
    assert (status, body, cache) == NOT_FOUND
    assert reads.calls == []


def test_same_404_carries_the_same_headers_for_a_hidden_and_a_missing_title(fake_preview):
    def response_headers(title):
        request = RequestFactory().get(f"/api/community-books/{title}/preview")
        request.user = STRANGER
        response = views.preview(request, title)
        return response.status_code, response.content, sorted(response.items())

    assert response_headers(PENDING) == response_headers("No Such Book")


def test_owner_ref_outside_the_book_is_400(fake_preview, reads):
    status, body, cache = _call(SUBMITTER, PENDING, f"ref={APPROVED} 1")
    assert (status, body, cache) == (400, {"error": "The ref is not in this book"}, "private, no-store")
    assert [c[0] for c in reads.calls] == ["index"]


def test_owner_unparseable_ref_is_400(fake_preview):
    status, body, _ = _call(SUBMITTER, PENDING, "ref=garbage")
    assert (status, body) == (400, {"error": "Invalid ref"})


@pytest.mark.parametrize(
    ("user", "method", "query", "expected_status"),
    [
        (SUBMITTER, "GET", f"ref={PENDING} 1", 200),
        (AnonymousUser(), "GET", "", 404),
        (SUBMITTER, "GET", "ref=garbage", 400),
        (SUBMITTER, "POST", "", 405),
    ],
    ids=["ok", "not_found", "bad_ref", "wrong_method"],
)
def test_no_store_on_every_response(fake_preview, user, method, query, expected_status):
    status, _, cache = _call(user, PENDING, query, method=method)
    assert (status, cache) == (expected_status, "private, no-store")


# --- Real books through the route ---

SECRET = [["First preview segment", "Second preview segment"], ["Third preview segment"]]


def _purge(title: str) -> None:
    if title in library._index_map:
        library.remove_index_record_from_cache(library._index_map[title])
    db.index.delete_many({"title": title})
    db.texts.delete_many({"title": title})
    db.vstate.delete_many({"title": title})
    db.history.delete_many({"ref": {"$regex": f"^{title}"}})
    db.index_queue.delete_many({"ref": {"$regex": f"^{title}"}})


def _index_fields(title: str) -> dict:
    return {
        "title": title,
        "schema": build_schema(2, title, f"{title} he"),
        "communityBook": {
            "status": CommunityBookStatus.SUBMITTED,
            "submittedBy": SUBMITTER.id,
            "submittedAt": datetime(2026, 12, 1),
            "reviewedBy": None,
            "rejectionReason": None,
            "topics": [],
        },
        "enDesc": "",
        "heDesc": "",
    }


VERSION_ATTRS = {
    "language": "en",
    "versionTitle": "Author Submission - Reader",
    "versionSource": "memory://preview",
    "chapter": SECRET,
    "actualLanguage": "en",
    "isSource": True,
    "isPrimary": True,
    "direction": "ltr",
}


@pytest.fixture(scope="module")
def real_books():
    for title in (PENDING, APPROVED):
        _purge(title)
    repository = IndexRepository(publisher=refresh_listing)
    for title in (PENDING, APPROVED):
        repository.save_submission(_index_fields(title), VERSION_ATTRS)
    approved = Index().load({"title": APPROVED})
    approved.communityBook["status"] = CommunityBookStatus.APPROVED
    approved.communityBook["reviewedBy"] = MODERATOR.id
    approved.hidden = False
    repository.save(approved)
    yield
    for title in (PENDING, APPROVED):
        _purge(title)
    library.rebuild_toc()


def _route(user, title, query=""):
    path = f"/api/community-books/{title}/preview"
    request = RequestFactory().get(path, QUERY_STRING=query)
    request.user = user
    match = resolve(path, urlconf="sefaria.urls_library")
    response = match.func(request, *match.args, **match.kwargs)
    return response.status_code, json.loads(response.content), response["Cache-Control"]


def test_owner_reads_real_pending_book_in_index_and_v3_shapes(real_books):
    with mock.patch.object(views, "settings", SimpleNamespace(COMMUNITY_BOOK_ADMIN_IDS=[])):
        status, body, cache = _route(SUBMITTER, PENDING, "ref=Preview_Pending_Book.1")
    assert (status, cache) == (200, "private, no-store")
    assert (body["index"]["title"], body["index"]["communityBook"]["submittedAt"]) == (PENDING, "2026-12-01T00:00:00")
    assert body["text"]["ref"] == f"{PENDING} 1"
    assert [(v["versionTitle"], v["text"]) for v in body["text"]["versions"]] == [
        ("Author Submission - Reader", SECRET[0])
    ]


def test_moderator_reads_real_pending_book(real_books):
    with mock.patch.object(views, "settings", SimpleNamespace(COMMUNITY_BOOK_ADMIN_IDS=[MODERATOR.id])):
        status, body, _ = _route(MODERATOR, PENDING, "ref=Preview_Pending_Book.2")
    assert (status, body["text"]["versions"][0]["text"]) == (200, SECRET[1])


@pytest.mark.parametrize(
    ("user", "title"),
    [(AnonymousUser(), PENDING), (STRANGER, PENDING), (SUBMITTER, APPROVED), (SUBMITTER, "Preview Missing Book")],
    ids=["anonymous", "other_user", "approved", "missing"],
)
def test_same_404_on_real_route(real_books, user, title):
    with mock.patch.object(views, "settings", SimpleNamespace(COMMUNITY_BOOK_ADMIN_IDS=[])):
        assert _route(user, title, f"ref={title.replace(' ', '_')}.1") == NOT_FOUND
