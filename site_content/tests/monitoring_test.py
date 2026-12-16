import json
from datetime import UTC, datetime, timedelta
from io import StringIO
from unittest import mock

import pytest
from django.core.management import call_command
from django.test import override_settings

from site_content.models import Message, SidebarAd
from site_content.monitoring import Problem, confirmed, expected_live, find_problems
from site_content.public_api import build_mobile_message
from site_content.serializers import apply_item

from .helpers import banner_item, modal_item, sidebar_ad_item

pytestmark = pytest.mark.django_db

START = datetime(2030, 1, 1, tzinfo=UTC)
NOW = datetime(2030, 1, 8, 12, 0, tzinfo=UTC)
BASE = "https://site.test"


def web_only(builder, **overrides):
    return builder(should_deploy_on_mobile=False, **overrides)


def make(model, item, saved_at=START):
    with mock.patch("django.utils.timezone.now", return_value=saved_at):
        return apply_item(model, item, updated_by="editor@sefaria.org")


def fake_site(promotions=None, mobile=None, status=200):
    """A fetch that serves `promotions` data and {locale: body} app messages."""
    calls = []

    def fetch(url):
        calls.append(url)
        if status != 200:
            return status, "error"
        if url.endswith("/api/site-content/promotions"):
            return 200, json.dumps({"data": promotions or {}, "meta": {}})
        locale = url.rsplit("-", 1)[1].split(".")[0]
        return 200, json.dumps((mobile or {}).get(locale))

    fetch.calls = calls
    return fetch


def test_nothing_live_needs_no_request():
    make(Message, web_only(banner_item, enabled=False))
    fetch = fake_site()
    assert find_problems(BASE, fetch, NOW) == []
    assert fetch.calls == []


def test_live_banner_served_is_ok():
    make(Message, web_only(banner_item))
    fetch = fake_site(promotions={"en_banners": [{"id": 1}], "he_banners": [{"id": 1}]})
    assert find_problems(BASE, fetch, NOW) == []


def test_live_surfaces_served_empty_are_problems():
    make(Message, web_only(banner_item))
    make(Message, web_only(modal_item))
    make(SidebarAd, sidebar_ad_item())
    problems = find_problems(BASE, fake_site(promotions={"en_banners": [{"id": 1}]}), NOW)
    keys = {p.key for p in problems}
    assert "promotions:en_banners" not in keys
    assert {"promotions:he_banners", "promotions:en_modals", "promotions:en_sidebarAds"} <= keys


def test_failing_endpoint_is_one_problem():
    make(Message, web_only(banner_item))
    problems = find_problems(BASE, fake_site(status=503), NOW)
    assert [p.key for p in problems] == ["promotions"]
    assert "HTTP 503" in problems[0].message


def test_recent_start_or_edit_is_within_grace():
    make(Message, web_only(banner_item, start_at="2030-01-08T11:55:00.000Z"))
    make(Message, web_only(banner_item, internal_name="edited"), saved_at=NOW - timedelta(minutes=3))
    assert expected_live(NOW)[0]["banner"]["en"] == 0
    assert find_problems(BASE, fake_site(), NOW) == []


def test_app_message_expected_but_null():
    make(Message, modal_item(should_deploy_on_mobile=True))
    fetch = fake_site(promotions={"en_modals": [{"id": 1}]}, mobile={"en": None})
    problems = find_problems(BASE, fetch, NOW)
    assert [p.key for p in problems] == ["mobile:en"]
    assert f"{BASE}/static/mobile/message-en.json" in fetch.calls


def test_app_message_served_is_ok():
    make(Message, modal_item(should_deploy_on_mobile=True))
    fetch = fake_site(promotions={"en_modals": [{"id": 1}]}, mobile={"en": {"name": "x", "schemaVersion": 1}})
    assert find_problems(BASE, fetch, NOW) == []


def test_confirmed_keeps_only_repeated_problems():
    first = [Problem("a", "1"), Problem("b", "1")]
    second = [Problem("b", "2"), Problem("c", "2")]
    assert confirmed(first, second) == [Problem("b", "2")]


def run_command(*args):
    out = StringIO()
    call_command("check_site_content", "--base-url", BASE, "--confirm-after", "0", *args, stdout=out)
    return out.getvalue()


@override_settings(SITE_CONTENT_SOURCE="strapi")
def test_command_skips_while_strapi_serves():
    assert run_command().startswith("skipped")


@override_settings(SITE_CONTENT_SOURCE="sefaria")
def test_command_alerts_once_confirmed(monkeypatch):
    make(Message, web_only(banner_item))
    monkeypatch.setenv("SITE_CONTENT_ALERT_WEBHOOK_URL", "https://hooks.test/x")
    with (
        mock.patch("site_content.management.commands.check_site_content.timezone.now", return_value=NOW),
        mock.patch("site_content.management.commands.check_site_content.http_fetch", fake_site()),
        mock.patch("site_content.management.commands.check_site_content.requests.post") as post,
        mock.patch("site_content.management.commands.check_site_content.sentry_sdk.capture_message") as sentry,
        pytest.raises(SystemExit) as exit_info,
    ):
        run_command()
    assert exit_info.value.code == 1
    text = post.call_args.kwargs["json"]["text"]
    assert "none served" in text and "en banner" in text
    sentry.assert_called_once()


@override_settings(SITE_CONTENT_SOURCE="sefaria")
def test_command_does_not_alert_on_a_blip():
    make(Message, web_only(banner_item))
    results = iter([(503, ""), (200, json.dumps({"data": {"en_banners": [1], "he_banners": [1]}}))])
    with (
        mock.patch("site_content.management.commands.check_site_content.timezone.now", return_value=NOW),
        mock.patch(
            "site_content.management.commands.check_site_content.http_fetch", side_effect=lambda url: next(results)
        ),
        mock.patch("site_content.management.commands.check_site_content.requests.post") as post,
    ):
        out = run_command()
    assert "cleared" in out
    post.assert_not_called()


@override_settings(SITE_CONTENT_SOURCE="sefaria")
def test_command_dry_run_sends_nothing(monkeypatch):
    make(Message, web_only(banner_item))
    monkeypatch.setenv("SITE_CONTENT_ALERT_WEBHOOK_URL", "https://hooks.test/x")
    with (
        mock.patch("site_content.management.commands.check_site_content.timezone.now", return_value=NOW),
        mock.patch("site_content.management.commands.check_site_content.http_fetch", fake_site()),
        mock.patch("site_content.management.commands.check_site_content.requests.post") as post,
    ):
        out = run_command("--dry-run")
    assert "none served" in out
    post.assert_not_called()


def run_compare(strapi_bodies):
    out = StringIO()
    response = mock.Mock()
    response.json.side_effect = lambda: strapi_bodies.pop(0)
    with (
        mock.patch("site_content.management.commands.compare_mobile_message.timezone.now", return_value=NOW),
        mock.patch("site_content.management.commands.compare_mobile_message.requests.get", return_value=response),
    ):
        call_command("compare_mobile_message", "--strapi-url", "https://cms.test", stdout=out)
    return out.getvalue()


def test_compare_mobile_message_same():
    make(Message, modal_item(should_deploy_on_mobile=True, internal_name="eoy"))
    ours = build_mobile_message("en", NOW)
    out = run_compare([ours, None])
    assert "== en: same; 1 qualifying" in out
    assert "modal: eoy" in out


def test_compare_mobile_message_reports_the_differing_field():
    make(Message, modal_item(should_deploy_on_mobile=True, internal_name="eoy"))
    theirs = dict(build_mobile_message("en", NOW), title="")
    with pytest.raises(SystemExit):
        run_compare([theirs, None])
