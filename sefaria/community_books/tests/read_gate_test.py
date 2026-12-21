"""Every read path keeps a community book that is not approved out of sight.

Varnish strips cookies on the cached API paths and keys them on the URL alone,
so there the uploader is no different from an anonymous visitor: those paths
must 404 for both. The HTML reader page is not cached, so the uploader (and
only the uploader) may open it. An approved book is the control on every
path: it must come back, so a 404 means the gate and not a broken fixture."""

import json
from datetime import datetime
from types import SimpleNamespace

import pytest
from django.contrib.auth.models import AnonymousUser
from django.http import Http404, HttpResponse
from django.test import RequestFactory
from django.urls import resolve
from django_user_agents.utils import get_user_agent

from reader import views as reader_views
from sefaria.community_books.parser import build_schema
from sefaria.community_books.service import IndexRepository
from sefaria.community_books.statuses import CommunityBookStatus
from sefaria.community_books.tasks import refresh_listing
from sefaria.constants.model import LIBRARY_MODULE
from sefaria.model import Index, library
from sefaria.system.database import db

UPLOADER = SimpleNamespace(id=9101, is_authenticated=True, is_staff=False, username="uploader", first_name="Up")
PENDING = "Read Gate Pending Book"
APPROVED = "Read Gate Approved Book"
TITLES = (PENDING, APPROVED)

# Cached on the URL alone (helm-chart/sefaria/templates/configmap/varnish-config.yaml).
CACHED_PATHS = [
    "/api/texts/{u}.1",
    "/api/index/{u}",
    "/api/v2/index/{u}",
    "/api/preview/{u}",
    "/api/counts/{u}",
    "/api/shape/{u}",
    "/api/links/{u}.1",
    "/api/related/{u}.1",
]
# Also cached. Not in the approved control: the raw index of any community book fails to
# serialize communityBook.submittedAt (a datetime), so it answers 500 whatever the gate does.
RAW_INDEX_PATH = "/api/v2/raw/index/{u}"
# Served from api/views.py and sefaria/views.py.
V3_TEXTS_PATH = "/api/v3/texts/{u}.1"
# Answers 200 for any batch of refs, with {"error": 1} for each one it cannot serve, exactly as for a ref that does not exist.
BULKTEXT_PATH = "/api/bulktext/{u}.1:1"
UNGATED_CACHED_PATHS = [V3_TEXTS_PATH, BULKTEXT_PATH]
# Not cached, but they answer for any visitor, so they must not tell an unapproved book apart either.
UNCACHED_PATHS = [
    "/api/texts/versions/{u}.1",
]


def _index_fields(title: str, user_id: int) -> dict:
    return {
        "title": title,
        "schema": build_schema(2, title, f"{title} he"),
        "communityBook": {
            "status": CommunityBookStatus.SUBMITTED,
            "submittedBy": user_id,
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
    "versionTitle": "Author Submission - Up",
    "versionSource": "memory://gate",
    "chapter": [["First secret segment", "Second secret segment"], ["Third secret segment"]],
    "actualLanguage": "en",
    "isSource": True,
    "isPrimary": True,
    "direction": "ltr",
}


def _purge(title: str) -> None:
    if title in library._index_map:
        library.remove_index_record_from_cache(library._index_map[title])
    db.index.delete_many({"title": title})
    db.texts.delete_many({"title": title})
    db.vstate.delete_many({"title": title})
    db.history.delete_many({"ref": {"$regex": f"^{title}"}})
    db.index_queue.delete_many({"ref": {"$regex": f"^{title}"}})


@pytest.fixture(scope="module")
def books():
    for title in TITLES:
        _purge(title)
    repo = IndexRepository(publisher=refresh_listing)
    for title in TITLES:
        repo.save_submission(_index_fields(title, UPLOADER.id), VERSION_ATTRS)
    approved = Index().load({"title": APPROVED})
    approved.communityBook["status"] = CommunityBookStatus.APPROVED
    approved.communityBook["reviewedBy"] = 1
    approved.hidden = False
    repo.save(approved)
    yield
    for title in TITLES:
        _purge(title)
    library.rebuild_toc()


def _get(path: str, user):
    request = RequestFactory().get(path)
    request.user = user
    request.interfaceLang = "english"
    request.contentLang = "bilingual"
    request.user_agent = get_user_agent(request)
    request.active_module = LIBRARY_MODULE
    match = resolve(path.split("?")[0], urlconf="sefaria.urls_library")
    try:
        return match.func(request, *match.args, **match.kwargs).status_code
    except Http404:
        return 404


def _url(title: str, template: str) -> str:
    return template.format(u=title.replace(" ", "_"))


@pytest.mark.parametrize("template", [*CACHED_PATHS, RAW_INDEX_PATH, *UNCACHED_PATHS])
@pytest.mark.parametrize("user", [AnonymousUser(), UPLOADER], ids=["anonymous", "uploader"])
def test_gate_hides_pending_book_on_api_path(books, template, user):
    assert _get(_url(PENDING, template), user) == 404


@pytest.mark.parametrize("template", CACHED_PATHS + UNGATED_CACHED_PATHS + UNCACHED_PATHS)
def test_gate_serves_approved_book_on_api_path(books, template):
    assert _get(_url(APPROVED, template), AnonymousUser()) == 200


@pytest.mark.parametrize("user", [AnonymousUser(), UPLOADER], ids=["anonymous", "uploader"])
def test_gate_hides_pending_book_on_v3_texts(books, user):
    assert _get(_url(PENDING, V3_TEXTS_PATH), user) == 404


def _get_json(path: str, user) -> dict:
    request = RequestFactory().get(path)
    request.user = user
    request.interfaceLang = "english"
    request.contentLang = "bilingual"
    match = resolve(path.split("?")[0], urlconf="sefaria.urls_library")
    return json.loads(match.func(request, *match.args, **match.kwargs).content)


@pytest.mark.parametrize("user", [AnonymousUser(), UPLOADER], ids=["anonymous", "uploader"])
def test_gate_bulktext_answers_for_pending_book_as_for_unknown_ref(books, user):
    path = _url(PENDING, BULKTEXT_PATH)
    body = _get_json(path, user)
    assert body == {f"{PENDING.replace(' ', '_')}.1:1": {"error": 1}}
    assert "secret" not in json.dumps(body)


def test_gate_bulktext_still_serves_approved_book_beside_pending_one(books):
    path = f"/api/bulktext/{_url(PENDING, '{u}.1:1')}|{_url(APPROVED, '{u}.1:1')}"
    body = _get_json(path, AnonymousUser())
    assert body[_url(PENDING, "{u}.1:1")] == {"error": 1}
    assert "First secret segment" in body[_url(APPROVED, "{u}.1:1")]["en"]


class FakeCompleter:
    """The real autocompleter needs an aggregation mongomock lacks; it lists both titles, as the library does."""

    def _objects(self):
        return [{"title": t, "key": t, "type": "ref", "is_primary": True, "order": 1} for t in TITLES]

    def complete(self, name, limit, **kwargs):
        return list(TITLES), self._objects()

    def get_object(self, name):
        return next((o for o in self._objects() if o["title"] == name), None)


@pytest.fixture
def fake_completer(monkeypatch):
    monkeypatch.setattr(library, "full_auto_completer", lambda lang: FakeCompleter())


@pytest.mark.parametrize("user", [AnonymousUser(), UPLOADER], ids=["anonymous", "uploader"])
def test_gate_name_api_does_not_resolve_or_complete_pending_book(books, fake_completer, user):
    for name in ("Read Gate", PENDING):
        body = _get_json(f"/api/name/{name.replace(' ', '%20')}", user)
        assert PENDING not in json.dumps(body)
        assert APPROVED in body["completions"]
    assert _get_json(f"/api/name/{PENDING}.1", user)["is_ref"] is False


def test_gate_name_api_still_resolves_approved_book(books, fake_completer):
    body = _get_json(f"/api/name/{APPROVED}.1", AnonymousUser())
    assert (body["is_ref"], body["index"]) == (True, APPROVED)


def test_approved_index_details_carry_the_status_the_book_page_banner_reads(books):
    # static/js/BookPage.jsx reads communityBook from the index details, not from the TOC's Index.
    body = _get_json(_url(APPROVED, "/api/v2/index/{u}"), AnonymousUser())
    assert (body["communityBook"]["status"], body["communityBook"]["submittedBy"]) == (
        CommunityBookStatus.APPROVED,
        UPLOADER.id,
    )


def test_gate_hides_pending_book_page_from_anonymous(books):
    assert _get(_url(PENDING, "/{u}.1"), AnonymousUser()) == 404


def test_gate_shows_pending_book_page_to_uploader(books, monkeypatch):
    # The full page render needs a webpack build; the gate decision is made before it.
    monkeypatch.setattr(reader_views, "text_panels", lambda *args, **kwargs: HttpResponse("rendered"))
    assert _get(_url(PENDING, "/{u}.1"), UPLOADER) == 200


def _toc_titles(nodes) -> set:
    titles = set()
    for node in nodes:
        titles |= {node["title"]} if "title" in node and "contents" not in node else set()
        titles |= _toc_titles(node.get("contents", []))
    return titles


def test_gate_omits_pending_book_from_toc(books):
    titles = _toc_titles(library.get_toc())
    assert (PENDING in titles, APPROVED in titles) == (False, True)


def test_gate_omits_pending_book_from_title_list(books):
    request = RequestFactory().get("/api/index/titles")
    request.user = AnonymousUser()
    match = resolve("/api/index/titles", urlconf="sefaria.urls_library")
    books_listed = set(json.loads(match.func(request).content)["books"])
    assert (PENDING in books_listed, APPROVED in books_listed) == (False, True)
