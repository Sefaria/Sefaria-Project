"""
The legacy-or-new reader choice (sefaria/helper/reader_choice.py): the routing cookie nginx reads in the chart's
nodejs.mode "optin", and its sync from the profile.
"""

from unittest import mock

import pytest
from django.http import HttpResponse
from django.test import RequestFactory, override_settings

from sefaria.helper import reader_choice


@pytest.mark.parametrize(
    "posted,stored",
    [
        ("next", "next"),
        (True, "next"),
        ("true", "next"),
        ("classic", "classic"),
        (False, "classic"),
        ("", "classic"),
        ("anything", "classic"),
    ],
)
def test_normalize(posted, stored):
    assert reader_choice.normalize(posted) == stored


def test_available_follows_the_setting():
    with override_settings(READER_OPTIN=True):
        assert reader_choice.available()
    with override_settings(READER_OPTIN=False):
        assert not reader_choice.available()


def _request(cookies=None, module="library"):
    request = RequestFactory().get("/settings/account")
    request.active_module = module
    request.COOKIES.update(cookies or {})
    return request


@mock.patch.object(reader_choice, "_cookie_domain", return_value=None)
def test_apply_cookie_sets_and_clears(_):
    on = reader_choice.apply_cookie(HttpResponse(), _request(), "next")
    assert on.cookies["reader_version"].value == "next"
    assert on.cookies["reader_version"]["max-age"] == reader_choice.COOKIE_MAX_AGE
    off = reader_choice.apply_cookie(HttpResponse(), _request(), "classic")
    assert off.cookies["reader_version"].value == ""
    assert off.cookies["reader_version"]["max-age"] == 0


class _User:
    is_authenticated = True
    is_staff = True
    id = 7


class _Member(_User):
    is_staff = False


class _Anonymous:
    is_authenticated = False
    is_staff = False


def _middleware_response(
    profile_choice,
    cookie=None,
    session=None,
    user=None,
    view_sets_cookie=False,
    module="library",
    disabled=False,
    social_cookie=False,
    via=None,
):
    cookies = {"reader_version": cookie} if cookie else {}
    if social_cookie:
        cookies["reader_social"] = "1"
    request = _request(cookies, module=module)
    request.user = user or _User()
    request.session = dict(session or {})
    settings_ = {"reader_version": profile_choice} if profile_choice else {}
    if via:
        settings_["reader_version_via"] = via
    profile = mock.Mock(settings=settings_)
    profile.update.side_effect = lambda d: profile.settings.update(d.get("settings", {}))

    def view(r):
        response = HttpResponse()
        if view_sets_cookie:
            response.set_cookie("reader_version", "next")
        return response

    with (
        override_settings(READER_OPTIN=True),
        mock.patch("sefaria.model.user_profile.UserProfile", return_value=profile) as P,
        mock.patch.object(reader_choice, "_cookie_domain", return_value=None),
        mock.patch.object(reader_choice, "next_disabled", return_value=disabled),
    ):
        response = reader_choice.ReaderChoiceMiddleware(view)(request)
    request.profile_reads = P.call_count
    return request, response


def _cleared(response):
    return "reader_version" in response.cookies and response.cookies["reader_version"]["max-age"] == 0


def _set_next(response):
    return "reader_version" in response.cookies and response.cookies["reader_version"].value == "next"


# The default: every signed-in reader gets the new reader


@pytest.mark.parametrize("user", [_User(), _Member()], ids=["staff", "member"])
def test_middleware_gives_every_signed_in_reader_who_never_chose_the_new_reader(user):
    request, response = _middleware_response(None, user=user)
    assert _set_next(response)
    assert request.session[reader_choice.SESSION_CHOICE_KEY] == ""


def test_middleware_keeps_the_new_reader_of_who_chose_it_and_sets_nothing_when_it_already_matches():
    _, response = _middleware_response("next", user=_Member())
    assert _set_next(response)
    _, response = _middleware_response(None, cookie="next", user=_Member())
    assert "reader_version" not in response.cookies
    _, response = _middleware_response("next", cookie="next")
    assert "reader_version" not in response.cookies


def test_middleware_honours_an_explicit_classic():
    # chose the classic reader: never handed the cookie, and a next cookie is cleared
    _, response = _middleware_response("classic", user=_Member())
    assert "reader_version" not in response.cookies
    _, response = _middleware_response("classic", cookie="next", user=_Member())
    assert _cleared(response)


def test_middleware_reads_the_profile_once_per_session_and_still_fixes_the_cookie_on_every_response():
    request, _ = _middleware_response(None, user=_Member())
    assert request.profile_reads == 1
    # a later response in the same session: no profile read, but a cookie that went missing is set again
    later, response = _middleware_response(None, user=_Member(), session=request.session)
    assert later.profile_reads == 0
    assert _set_next(response)
    # the session says classic (chosen on this browser): the stale next cookie goes
    _, response = _middleware_response(
        None, cookie="next", user=_Member(), session={reader_choice.SESSION_CHOICE_KEY: "classic"}
    )
    assert _cleared(response)


def test_a_session_from_before_this_default_is_brought_in_line():
    # sessions that synced under the old rules carry the old key, not SESSION_CHOICE_KEY: the profile is read again
    request, response = _middleware_response(None, user=_Member(), session={"reader_version_synced": True})
    assert request.profile_reads == 1
    assert _set_next(response)


def test_middleware_clears_a_signed_out_cookie_as_before():
    _, response = _middleware_response(None, cookie="next", user=_Anonymous())
    assert _cleared(response)
    _, response = _middleware_response(None, user=_Anonymous())
    assert "reader_version" not in response.cookies


def test_middleware_leaves_a_cookie_the_view_set():
    _, response = _middleware_response("classic", cookie="next", user=_Member(), view_sets_cookie=True)
    assert response.cookies["reader_version"].value == "next"


def test_middleware_does_nothing_where_the_choice_is_not_offered():
    request = _request({"reader_version": "next"})
    request.user = _Member()
    request.session = {}
    with override_settings(READER_OPTIN=False):
        response = reader_choice.ReaderChoiceMiddleware(lambda r: HttpResponse())(request)
    assert "reader_version" not in response.cookies
    request = _request()
    request.user = _Member()
    request.session = {}
    with override_settings(READER_OPTIN=False):
        response = reader_choice.ReaderChoiceMiddleware(lambda r: HttpResponse())(request)
    assert "reader_version" not in response.cookies


@pytest.mark.parametrize(
    "user,optin,expected",
    [
        (_User(), True, True),
        (_Member(), True, True),
        (_Anonymous(), True, False),
        (_User(), False, False),
        (_Member(), False, False),
        (None, True, False),
    ],
)
def test_may_use_next_is_every_signed_in_user(user, optin, expected):
    with (
        override_settings(READER_OPTIN=optin),
        mock.patch.object(reader_choice, "next_disabled", return_value=False),
    ):
        assert reader_choice.may_use_next(user) is expected


def test_the_retired_audience_key_no_longer_matters():
    # an admin's old "staff" value must not keep members out
    from remote_config import remoteConfigCache
    from remote_config.keys import READER_OPTIN_AUDIENCE

    values = {READER_OPTIN_AUDIENCE: "staff"}
    with (
        override_settings(READER_OPTIN=True),
        mock.patch.object(remoteConfigCache, "get", side_effect=lambda k, d=None: values.get(k, d)),
    ):
        assert reader_choice.may_use_next(_Member())


@pytest.mark.parametrize("stored,uses", [(None, True), ("next", True), ("classic", False), ("junk", True)])
def test_uses_next_is_on_unless_classic(stored, uses):
    profile = mock.Mock(settings={"reader_version": stored} if stored else {})
    assert reader_choice.uses_next(profile) is uses


@pytest.mark.parametrize(
    "posted,choice",
    [("next", "next"), ("classic", "classic"), ("legacy", "classic"), (" Next ", "next"), ("on", None), (None, None)],
)
def test_parse_choice_is_strict(posted, choice):
    assert reader_choice.parse_choice(posted) == choice


def test_middleware_never_touches_a_voices_response():
    # owner rule: Voices is untouched; nothing the middleware would do on the Library happens there
    _, response = _middleware_response("classic", cookie="next", user=_Member(), module="voices")
    assert "reader_version" not in response.cookies
    _, response = _middleware_response(None, cookie="next", user=_Anonymous(), module="voices")
    assert "reader_version" not in response.cookies
    request, response = _middleware_response(None, user=_Member(), module="voices")
    assert "reader_version" not in response.cookies
    assert reader_choice.SESSION_CHOICE_KEY not in request.session


# The kill switch: remote config feature.reader.next.disabled


@pytest.mark.parametrize(
    "stored,expected",
    [(None, False), (False, False), (True, True), ("true", True), (" TRUE ", True), ("yes", False), (1, False)],
)
def test_next_disabled_reads_remote_config_and_defaults_to_false(stored, expected):
    from remote_config import remoteConfigCache
    from remote_config.keys import READER_NEXT_DISABLED

    values = {READER_NEXT_DISABLED: stored} if stored is not None else {}
    with mock.patch.object(remoteConfigCache, "get", side_effect=lambda k, d=None: values.get(k, d)):
        assert reader_choice.next_disabled() is expected


def test_the_kill_switch_closes_the_new_reader_to_everyone():
    with (
        override_settings(READER_OPTIN=True),
        mock.patch.object(reader_choice, "next_disabled", return_value=True),
    ):
        assert reader_choice.in_audience(_User())
        assert reader_choice.in_audience(_Member())
        assert not reader_choice.may_use_next(_User())
        assert not reader_choice.may_use_next(_Member())


def test_middleware_under_the_kill_switch_clears_next_and_never_sets_it():
    # signed in with a next cookie, even with a session that already read the profile
    _, response = _middleware_response(
        "next", cookie="next", session={reader_choice.SESSION_CHOICE_KEY: "next"}, disabled=True
    )
    assert _cleared(response)
    # a signed-in reader without the cookie is not handed it
    _, response = _middleware_response(None, user=_Member(), disabled=True)
    assert "reader_version" not in response.cookies
    # signed out
    _, response = _middleware_response(None, cookie="next", user=_Anonymous(), disabled=True)
    assert _cleared(response)
    # Voices: untouched
    _, response = _middleware_response("next", cookie="next", disabled=True, module="voices")
    assert "reader_version" not in response.cookies


# Social: whoever comes through /social is recorded as coming that way


def test_middleware_records_at_sign_in_a_member_holding_socials_cookie():
    # opened a Social link signed out (reader_social=1), then signed in: recorded for good, and the cookie set
    request, response = _middleware_response(None, user=_Member(), social_cookie=True)
    assert _set_next(response)
    assert request.session[reader_choice.SESSION_CHOICE_KEY] == "next"
    # even someone who had chosen classic before: coming through Social is a fresh choice
    _, response = _middleware_response("classic", user=_Member(), social_cookie=True)
    assert _set_next(response)
    # not under the kill switch
    _, response = _middleware_response(None, user=_Member(), social_cookie=True, disabled=True)
    assert "reader_version" not in response.cookies


def test_tidying_a_stale_cookie_leaves_socials_cookie_but_an_explicit_classic_clears_it():
    # signed out with a next cookie: reader_version goes, reader_social stays
    _, response = _middleware_response(None, cookie="next", user=_Anonymous(), social_cookie=True)
    assert _cleared(response)
    assert "reader_social" not in response.cookies
    # the kill switch clears both
    _, response = _middleware_response(None, cookie="next", user=_Anonymous(), social_cookie=True, disabled=True)
    assert response.cookies["reader_social"]["max-age"] == 0
    # choosing classic clears both
    request = _request({"reader_version": "next", "reader_social": "1"})
    with mock.patch.object(reader_choice, "_cookie_domain", return_value=None):
        off = reader_choice.apply_cookie(HttpResponse(), request, "classic")
    assert off.cookies["reader_social"]["max-age"] == 0
