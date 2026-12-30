from unittest.mock import patch

import pytest
from django.contrib.auth import SESSION_KEY
from django.http import HttpResponse, JsonResponse
from django.test import RequestFactory, override_settings

from sefaria.utils.was_signed_in import (
    WAS_SIGNED_IN_COOKIE,
    WAS_SIGNED_IN_MAX_AGE,
    nudge_enabled,
    remember_signed_in,
)


def make_request(session):
    request = RequestFactory().get("/texts", secure=True)
    request.session = session
    request._cookie_domain = ".sefaria.org"
    return request


def test_a_signed_in_page_sets_the_cookie_without_saying_who():
    response = remember_signed_in(make_request({SESSION_KEY: "613"}), HttpResponse("page"))
    cookie = response.cookies[WAS_SIGNED_IN_COOKIE]
    assert cookie.value == "1"
    assert cookie["max-age"] == WAS_SIGNED_IN_MAX_AGE
    assert cookie["domain"] == ".sefaria.org"
    assert cookie["secure"]
    assert not cookie["httponly"]  # the client reads it


@pytest.mark.parametrize(
    "session, response",
    [({}, HttpResponse("page")), ({SESSION_KEY: "613"}, JsonResponse({}))],
    ids=["signed out", "API response"],
)
def test_otherwise_the_response_is_left_alone(session, response):
    assert WAS_SIGNED_IN_COOKIE not in remember_signed_in(make_request(session), response).cookies


def test_a_request_without_a_session_is_left_alone():
    assert not remember_signed_in(RequestFactory().get("/"), HttpResponse("page")).cookies


@pytest.mark.parametrize(
    "setting, host, expected",
    [
        (None, "www.was-signed-in.cauldron.sefaria.org", True),
        (None, "www.sefaria.org", False),
        (None, "www.sefariastaging.org", False),
        (True, "www.sefaria.org", True),
        (False, "www.was-signed-in.cauldron.sefaria.org", False),
    ],
)
def test_unset_the_nudge_is_on_only_on_cauldrons(setting, host, expected):
    with patch("sefaria.utils.was_signed_in.remoteConfigCache") as cache, override_settings(ALLOWED_HOSTS=["*"]):
        cache.get.return_value = setting
        assert nudge_enabled(RequestFactory().get("/", HTTP_HOST=host)) is expected
