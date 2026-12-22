"""Who may call each community-book endpoint, checked through the real views.

The views run with get_service() swapped for a service over in-memory fakes, so
every case also asserts that a refused request wrote nothing."""

import json
from types import SimpleNamespace
from unittest import mock

import pytest
from django.contrib.auth.models import AnonymousUser
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory

from api import community_books as views
from sefaria.community_books.service import CommunityBookService
from sefaria.community_books.statuses import CommunityBookStatus
from sefaria.community_books.tests.service_test import (
    MODERATOR,
    STRANGER,
    SUBMITTER,
    FakeClock,
    FakeLedger,
    FakeRepository,
    FakeStorage,
    _book,
    _docx_bytes,
    _parse_result,
    _upload,
)

TITLE = "A Book"
ENDPOINTS = {
    "upload": (views.upload, "POST", "/api/community-books/upload", ()),
    "confirm": (views.confirm, "POST", "/api/community-books/confirm", ()),
    "list_books": (views.list_books, "GET", "/api/community-books/", ()),
    "bulk_books": (views.bulk_books, "GET", "/api/community-books/bulk/", ()),
    "approve": (views.approve, "POST", f"/api/community-books/{TITLE}/approve", (TITLE,)),
    "reject": (views.reject, "POST", f"/api/community-books/{TITLE}/reject", (TITLE,)),
    "withdraw": (views.withdraw, "POST", f"/api/community-books/{TITLE}/withdraw", (TITLE,)),
}
POST_ENDPOINTS = ["upload", "confirm", "approve", "reject", "withdraw"]


@pytest.fixture
def repo():
    repository = FakeRepository()
    repository.add(_book(TITLE, submitted_by=SUBMITTER.id))
    return repository


@pytest.fixture
def service(repo):
    return CommunityBookService(
        repository=repo,
        storage=FakeStorage(),
        clock=FakeClock(),
        ledger=FakeLedger(),
        settings=SimpleNamespace(COMMUNITY_BOOK_ADMIN_IDS=[MODERATOR.id]),
        notifier=lambda *args: None,
        parser=lambda file_obj, fmt, depth: _parse_result(),
    )


@pytest.fixture(autouse=True)
def _use_fake_service(service):
    with mock.patch.object(views, "get_service", return_value=service):
        yield


def _call(name, user, method=None, body=None, query=None):
    view, default_method, path, args = ENDPOINTS[name]
    factory = RequestFactory()
    if (method or default_method) == "GET":
        request = factory.get(path, query or {})
    else:
        request = factory.generic(method or default_method, path, json.dumps(body or {}), "application/json")
    request.user = user
    response = view(request, *args)
    return response.status_code, json.loads(response.content)


def _stored_status(repo):
    return repo.stored(TITLE).communityBook["status"]


@pytest.mark.parametrize("name", POST_ENDPOINTS)
def test_anonymous_is_refused_with_401(repo, name):
    status, body = _call(name, AnonymousUser(), body={"reason": "Off topic", "upload_token": "x"})
    assert (status, body) == (401, {"error": "Authentication required"})
    assert (_stored_status(repo), repo.saves) == (CommunityBookStatus.SUBMITTED, 0)


def test_anonymous_listing_own_books_is_refused_with_401():
    status, body = _call("list_books", AnonymousUser(), query={"mine": "true"})
    assert status == 401
    assert body == {"error": "Authentication required to view your books"}


def test_anonymous_listing_public_books_is_allowed():
    status, body = _call("list_books", AnonymousUser())
    assert (status, body) == (200, {"books": [], "next_cursor": None})


@pytest.mark.parametrize("name", POST_ENDPOINTS)
def test_wrong_method_is_refused_with_405(repo, name):
    status, body = _call(name, SUBMITTER, method="GET")
    assert (status, body) == (405, {"error": "POST required"})
    assert repo.saves == 0


def test_wrong_method_on_list_is_refused_with_405():
    status, body = _call("list_books", SUBMITTER, method="POST")
    assert (status, body) == (405, {"error": "GET required"})


def test_non_owner_withdraw_transition_is_404(repo):
    status, body = _call("withdraw", STRANGER)
    assert (status, body) == (404, {"error": "Book not found"})
    assert (_stored_status(repo), repo.saves) == (CommunityBookStatus.SUBMITTED, 0)


def test_non_owner_confirm_is_404(repo, service):
    token = _upload(service, user=SUBMITTER, title="Other Book")["upload_token"]
    status, body = _call("confirm", STRANGER, body={"upload_token": token})
    assert (status, body) == (404, {"error": "Upload not found"})
    assert list(repo.books) == [TITLE]


@pytest.mark.parametrize(("name", "user"), [("approve", STRANGER), ("reject", STRANGER), ("approve", SUBMITTER)])
def test_non_admin_moderation_transition_is_403(repo, name, user):
    status, body = _call(name, user, body={"reason": "Off topic"})
    assert (status, body) == (403, {"error": "Forbidden"})
    assert (_stored_status(repo), repo.saves) == (CommunityBookStatus.SUBMITTED, 0)


def test_admin_approve_transition_is_200(repo):
    status, body = _call("approve", MODERATOR)
    assert (status, body) == (200, {"status": CommunityBookStatus.APPROVED})
    assert _stored_status(repo) == CommunityBookStatus.APPROVED


def test_owner_withdraw_transition_is_200(repo):
    status, body = _call("withdraw", SUBMITTER)
    assert (status, body) == (200, {"status": CommunityBookStatus.WITHDRAWN})
    assert _stored_status(repo) == CommunityBookStatus.WITHDRAWN


def test_invalid_transition_is_409_and_writes_nothing(repo):
    repo.add(_book(TITLE, status=CommunityBookStatus.REJECTED))
    status, body = _call("approve", MODERATOR)
    assert status == 409
    assert body == {"error": "Cannot approve a book that is rejected"}
    assert (_stored_status(repo), repo.saves) == (CommunityBookStatus.REJECTED, 0)


def test_idempotent_confirm_through_the_view_returns_201_then_200(service, repo):
    token = _upload(service, user=SUBMITTER, title="Fresh Book")["upload_token"]
    first = _call("confirm", SUBMITTER, body={"upload_token": token})
    second = _call("confirm", SUBMITTER, body={"upload_token": token})
    expected = {"status": CommunityBookStatus.SUBMITTED, "index_title": "Fresh Book"}
    assert (first, second) == ((201, expected), (200, expected))
    assert sorted(repo.books) == [TITLE, "Fresh Book"]


def test_storage_error_text_is_not_returned(service, repo):
    service.storage.save = mock.Mock(side_effect=RuntimeError("gs://private-bucket/credentials"))
    upload_file = SimpleUploadedFile("book.docx", _docx_bytes(), content_type="application/octet-stream")
    request = RequestFactory().post(ENDPOINTS["upload"][2], {"file": upload_file, "title_en": "Stored Book"})
    request.user = SUBMITTER
    response = views.upload(request)
    assert (response.status_code, json.loads(response.content)) == (
        500,
        {"error": "File upload failed. Please try again."},
    )
    assert list(repo.books) == [TITLE]


def test_bulk_route_is_registered_ahead_of_the_title_routes():
    from django.urls import resolve

    match = resolve("/api/community-books/bulk/", urlconf="sefaria.urls_library")
    assert match.func is views.bulk_books


def test_bulk_serves_approved_books_keyed_by_title_to_anyone(repo):
    repo.add(_book("Approved One", status=CommunityBookStatus.APPROVED, submitted_by=SUBMITTER.id))
    status, body = _call("bulk_books", AnonymousUser(), query={"titles": "Approved One,Nope"})
    assert status == 200
    assert body == {
        "Approved One": {
            "sheet_id": "Approved One",
            "sheet_title": "Approved One",
            "sheet_summary": "",
            "publisher_name": f"user{SUBMITTER.id}",
            "publisher_id": SUBMITTER.id,
            "is_community_book": True,
            "url": "/Approved_One",
        }
    }


@pytest.mark.parametrize("user", [AnonymousUser(), SUBMITTER, MODERATOR], ids=["anonymous", "submitter", "moderator"])
def test_bulk_never_returns_a_book_that_is_not_approved(user):
    status, body = _call("bulk_books", user, query={"titles": TITLE})
    assert (status, body) == (200, {})


def test_bulk_caps_the_number_of_titles():
    status, body = _call("bulk_books", AnonymousUser(), query={"titles": ",".join(f"T{i}" for i in range(101))})
    assert status == 400
    assert "At most" in body["error"]
