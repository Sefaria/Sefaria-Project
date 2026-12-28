import gzip
import json
import threading
import time
import uuid
from unittest.mock import Mock, patch

import pytest
import requests
from django.http import Http404
from django.test import RequestFactory
from django.urls import resolve

from api.parallels_views import DictaParallels, Parallels, ParallelsPage

TEXT = "בראשית ברא אלהים"
HIT = {
    "id": "Genesis.1.1",
    "score": 3.2,
    "qchars": [0, 16],
    "passage": {"ref": "Genesis.1.1", "before": "", "match": "בראשית ברא אלהים", "after": " את", "marks": [[0, 6]]},
}


@pytest.fixture(autouse=True)
def service_url(settings):
    settings.PARALLELS_SEARCH_URL = "http://parallels"


def post(view, body):
    data = body if isinstance(body, str) else json.dumps(body)
    response = view.as_view()(RequestFactory().post("/api/parallels", data, content_type="application/json"))
    return response.status_code, json.loads(response.content)


def answer(data, status=200):
    return Mock(status_code=status, json=lambda: data, content=json.dumps(data).encode("utf-8-sig"))


@pytest.mark.parametrize("body", ["not json", [], {}, {"text": " "}, {"text": 5}, {"text": TEXT, "limit": "5"}])
def test_bad_requests(body):
    status, data = post(Parallels, body)
    assert status == 400 and data["error"]


def test_too_long():
    assert post(Parallels, {"text": "א" * 100001})[0] == 413


def test_our_results():
    found = {"build": "b1", "complete": True, "missing": [], "hits": [HIT, HIT]}
    with patch("sefaria.helper.parallels.requests.post", return_value=answer(found)) as call:
        status, data = post(Parallels, {"text": TEXT, "limit": 1})
    assert call.call_args.args[0] == "http://parallels/find"
    assert status == 200 and data["total"] == 2 and len(data["results"]) == 1
    result = data["results"][0]
    assert result["ref"] == "Genesis 1:1" and result["url"] == "Genesis.1.1" and result["categories"][0] == "Tanakh"
    assert (
        result["indexTitle"] == "Genesis" and result["heIndexTitle"] == "בראשית" and result["heCategories"][0] == 'תנ"ך'
    )
    assert result["query"] == {"start": 0, "end": 16}
    assert result["passage"]["marks"] == [[0, 6]]


@pytest.mark.parametrize("theirs,ours", [(413, 413), (429, 429), (503, 502), (500, 502)])
def test_service_errors(theirs, ours):
    with patch("sefaria.helper.parallels.requests.post", return_value=answer({"error": "no"}, theirs)):
        assert post(Parallels, {"text": TEXT}) == (ours, {"error": "no"})


def test_service_down():
    with patch("sefaria.helper.parallels.requests.post", side_effect=requests.ConnectionError):
        assert post(Parallels, {"text": TEXT})[0] == 502


def later(search_id):
    path = f"/api/parallels/{search_id}"
    view, args, kwargs = resolve(path, "sefaria.urls_library")
    response = view(RequestFactory().get(path), *args, **kwargs)
    return response.status_code, json.loads(response.content)


@pytest.mark.parametrize(
    "found,status", [({"build": "b1", "complete": True, "missing": [], "hits": [HIT]}, 200), ({"error": "no"}, 429)]
)
def test_long_search(found, status):
    kept, finish = {}, threading.Event()

    def slow(*args, **kwargs):
        finish.wait(10)
        return answer(found, status)

    with (
        patch("api.parallels_views.WAIT", 0.05),
        patch("api.parallels_views.set_shared_cache_elem", lambda key, value, timeout: kept.update({key: value})),
        patch("api.parallels_views.get_shared_cache_elem", kept.get),
        patch("sefaria.helper.parallels.requests.post", side_effect=slow),
    ):
        first, ticket = post(Parallels, {"text": TEXT})
        assert first == 202 and later(ticket["id"]) == (202, ticket)
        finish.set()
        for _ in range(100):
            done, data = later(ticket["id"])
            if done != 202:
                break
            time.sleep(0.05)
        assert later(uuid.uuid4())[0] == 404
    assert done == status and (data["total"] == 1 if status == 200 else data == {"error": "no"})


def test_long_answers_are_compressed():
    kept = (200, {"results": ["אמר רבי"] * 1000})
    with patch("api.parallels_views.get_shared_cache_elem", return_value=kept):
        path = f"/api/parallels/{uuid.uuid4()}"
        view, args, kwargs = resolve(path, "sefaria.urls_library")
        response = view(RequestFactory().get(path, HTTP_ACCEPT_ENCODING="gzip"), *args, **kwargs)
    assert response["Content-Encoding"] == "gzip" and json.loads(gzip.decompress(response.content)) == kept[1]


def test_dicta_results():
    row = {
        "baseStartChar": 0, "baseTextLength": 6, "compStartChar": 3, "compTextLength": 6,
        "compMatchedText": "אב בראשית גד", "compName": "A book", "compNameHe": "ספר",
    }  # fmt: skip
    rows = [
        {**row, "score": "2.0", "url": "https://library.dicta.org.il/book/x"},
        {**row, "score": "10.5", "url": "//www.sefaria.org/Genesis.1.1"},
    ]
    with patch("sefaria.helper.parallels.requests.post", return_value=answer({"results": [{"data": rows}]})):
        status, data = post(DictaParallels, {"text": TEXT})
    first, second = data["results"]
    assert status == 200 and first["ref"] == "Genesis 1:1" and first["in_sefaria"] and first["score"] == 10.5
    assert first["passage"] == {"before": "אב ", "match": "בראשית", "after": " גד", "marks": [[0, 6]]}
    assert second["ref"] == "A book" and not second["in_sefaria"] and second["url"] is None


@pytest.mark.parametrize("view", [Parallels, DictaParallels, ParallelsPage])
def test_off_without_a_service(view, settings):
    settings.PARALLELS_SEARCH_URL = ""
    request = RequestFactory().get("/parallels") if view is ParallelsPage else RequestFactory().post("/api/parallels")
    with pytest.raises(Http404):
        view.as_view()(request)
