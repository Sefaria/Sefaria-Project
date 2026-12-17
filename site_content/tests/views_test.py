import json
import time
from datetime import UTC, datetime, timedelta
from unittest import mock

import pytest
from django.core.cache import caches
from django.db import DatabaseError
from django.test import Client
from structlog.testing import capture_logs

from site_content import views
from site_content.cache import bump_content_version
from site_content.models import JobPosting, Message, Product, SidebarAd, TeamMember
from site_content.serializers import apply_item

from .helpers import banner_item, job_posting_item, modal_item, product_item, sidebar_ad_item, team_member_item

pytestmark = pytest.mark.django_db

NOW = datetime(2030, 1, 8, 12, 34, 56, tzinfo=UTC)
JSON_ENDPOINTS = ["promotions", "team", "jobs", "products"]


@pytest.fixture
def frozen_now():
    with mock.patch("site_content.views.timezone.now", return_value=NOW):
        yield NOW


@pytest.fixture
def client():
    return Client()


def get(client, path, **extra):
    return client.get(f"/api/site-content/{path}", **extra)


def make(model, item, callbacks):
    with callbacks(execute=True):
        return apply_item(model, item, updated_by="editor@sefaria.org")


# ---------------------------------------------------------------------------
# Promotions over HTTP
# ---------------------------------------------------------------------------


def test_promotions_body_headers_and_no_per_visitor_vary(client, frozen_now, django_capture_on_commit_callbacks):
    make(Message, banner_item(), django_capture_on_commit_callbacks)
    response = get(client, "promotions", HTTP_COOKIE="sessionid=abc", HTTP_ACCEPT_LANGUAGE="he")
    assert response.status_code == 200
    assert response["Content-Type"] == "application/json"
    assert response["Cache-Control"] == "public, max-age=60, stale-while-revalidate=60, stale-if-error=600"
    assert "Cookie" not in response.get("Vary", "")
    assert "Accept-Language" not in response.get("Vary", "")
    assert not response.cookies
    body = response.json()
    assert [row["internalBannerName"] for row in body["data"]["en_banners"]] == ["test-banner"]
    assert body["meta"] == {"droppedRowCount": {"banners": 0, "modals": 0, "sidebarAds": 0}}


def test_promotions_cached_body_keeps_dropped_counts(client, frozen_now, django_capture_on_commit_callbacks):
    bad = make(Message, modal_item(internal_name="bad"), django_capture_on_commit_callbacks)
    Message.objects.filter(pk=bad.pk).update(show_delay=99)
    with mock.patch("site_content.public_api.sentry_sdk.capture_message"):
        assert get(client, "promotions").json()["meta"]["droppedRowCount"]["modals"] == 1
    cached = get(client, "promotions")
    assert cached["X-Site-Content-Cache"] == "hit"
    assert cached.json()["meta"]["droppedRowCount"]["modals"] == 1


def test_promotions_cache_hit_then_invalidated_by_save(client, frozen_now, django_capture_on_commit_callbacks):
    banner = make(Message, banner_item(), django_capture_on_commit_callbacks)
    first = get(client, "promotions")
    assert first["X-Site-Content-Cache"] == "miss"
    second = get(client, "promotions")
    assert second["X-Site-Content-Cache"] == "hit"
    assert second.content == first.content

    item = banner_item(internal_name="renamed", version=banner.version)
    with django_capture_on_commit_callbacks(execute=True):
        apply_item(Message, item, instance=banner)
    third = get(client, "promotions")
    assert third["X-Site-Content-Cache"] == "miss"
    assert third.json()["data"]["en_banners"][0]["internalBannerName"] == "renamed"


def test_promotions_disable_and_delete_invalidate(client, frozen_now, django_capture_on_commit_callbacks):
    banner = make(Message, banner_item(), django_capture_on_commit_callbacks)
    assert get(client, "promotions").json()["data"]["en_banners"]
    with django_capture_on_commit_callbacks(execute=True):
        banner.enabled = False
        banner.save()
    assert get(client, "promotions").json()["data"]["en_banners"] == []
    with django_capture_on_commit_callbacks(execute=True):
        banner.delete()
    assert get(client, "promotions")["X-Site-Content-Cache"] == "miss"


def test_promotions_window_uses_the_hour(client, django_capture_on_commit_callbacks):
    make(Message, banner_item(), django_capture_on_commit_callbacks)
    with mock.patch("site_content.views.timezone.now", return_value=NOW):
        a = get(client, "promotions")
    with mock.patch("site_content.views.timezone.now", return_value=NOW.replace(minute=59)):
        b = get(client, "promotions")
    with mock.patch("site_content.views.timezone.now", return_value=NOW + timedelta(hours=1)):
        c = get(client, "promotions")
    assert (a["X-Site-Content-Cache"], b["X-Site-Content-Cache"], c["X-Site-Content-Cache"]) == ("miss", "hit", "miss")
    assert a.content == b.content == c.content


def test_promotions_503_no_store_on_database_error(client, frozen_now):
    with (
        mock.patch("site_content.public_api.build_promotions", side_effect=DatabaseError("db down")),
        mock.patch("site_content.views.sentry_sdk.capture_exception") as sentry,
        capture_logs() as logs,
    ):
        response = get(client, "promotions")
    assert response.status_code == 503
    assert response["Cache-Control"] == "no-store"
    assert response.json() == {"error": "unavailable"}
    assert sentry.called
    assert any(log["event"] == "site_content_error" for log in logs)


def test_promotions_failure_is_not_cached(client, frozen_now):
    with (
        mock.patch("site_content.public_api.build_promotions", side_effect=DatabaseError("db down")),
        mock.patch("site_content.views.sentry_sdk.capture_exception"),
    ):
        get(client, "promotions")
    response = get(client, "promotions")
    assert response.status_code == 200
    assert response["X-Site-Content-Cache"] == "miss"


def test_promotions_served_from_database_when_cache_is_down(client, frozen_now, django_capture_on_commit_callbacks):
    make(Message, banner_item(), django_capture_on_commit_callbacks)
    with mock.patch("site_content.views.get_content_version", side_effect=ConnectionError("redis down")):
        response = get(client, "promotions")
    assert response.status_code == 200
    assert response["X-Site-Content-Cache"] == "bypass"
    assert response.json()["data"]["en_banners"]


def test_promotions_logs_served_counts_on_build(client, frozen_now, django_capture_on_commit_callbacks):
    make(Message, banner_item(), django_capture_on_commit_callbacks)
    with capture_logs() as logs:
        get(client, "promotions")
        get(client, "promotions")
    served = [log for log in logs if log["event"] == "site_content_served"]
    assert len(served) == 1
    assert served[0]["counts"]["en_banners"] == 1
    assert served[0]["counts"]["he_banners"] == 1


def test_post_is_rejected(client):
    assert client.post("/api/site-content/promotions").status_code == 405


# ---------------------------------------------------------------------------
# Stampede lock
# ---------------------------------------------------------------------------


def test_lock_holder_builds_once_and_others_wait_for_its_result():
    build = mock.Mock(return_value={"x": 1})
    version_key = None
    with mock.patch("site_content.views.get_content_version", return_value=7):
        version_key = "site_content:thing:v1:7:b"
        caches["default"].add(f"{version_key}:lock", 1, timeout=10)

        def other_worker_finishes(_):
            caches["default"].set(version_key, '{"x":2}')

        with mock.patch("site_content.views.time.sleep", side_effect=other_worker_finishes):
            body, status = views.cached_body("thing", "b", build, 60)
    assert (body, status) == ('{"x":2}', "hit")
    build.assert_not_called()


def test_waiter_builds_itself_when_the_lock_holder_never_finishes():
    build = mock.Mock(return_value={"x": 1})
    with mock.patch("site_content.views.get_content_version", return_value=8):
        caches["default"].add("site_content:thing:v1:8:b:lock", 1, timeout=10)
        with mock.patch.object(views, "LOCK_WAIT_SECONDS", 0.01), mock.patch.object(views, "LOCK_POLL_SECONDS", 0.001):
            body, status = views.cached_body("thing", "b", build, 60)
    assert json.loads(body) == {"x": 1}
    assert status == "miss"
    build.assert_called_once()


def test_lock_is_released_after_a_failed_build():
    with mock.patch("site_content.views.get_content_version", return_value=9):
        with pytest.raises(DatabaseError):
            views.cached_body("thing", "b", mock.Mock(side_effect=DatabaseError("x")), 60)
        assert caches["default"].get("site_content:thing:v1:9:b:lock") is None


def test_new_content_version_uses_a_new_key():
    build = mock.Mock(side_effect=[{"v": 1}, {"v": 2}])
    assert views.cached_body("thing", "b", build, 60)[1] == "miss"
    assert views.cached_body("thing", "b", build, 60)[1] == "hit"
    bump_content_version()
    body, status = views.cached_body("thing", "b", build, 60)
    assert (json.loads(body), status) == ({"v": 2}, "miss")


# ---------------------------------------------------------------------------
# Mobile message over HTTP
# ---------------------------------------------------------------------------


def mobile_modal(callbacks, **overrides):
    item = modal_item(
        internal_name="app-modal",
        locales={"en": {"header": "", "text": "**Hi**\n\nThere", "button_text": "Go", "button_url": "/donate"}},
    )
    item.update(overrides)
    return make(Message, item, callbacks)


def test_mobile_message_body_and_headers(client, frozen_now, django_capture_on_commit_callbacks):
    mobile_modal(django_capture_on_commit_callbacks)
    response = get(client, "mobile-message/en", HTTP_COOKIE="sessionid=abc")
    assert response.status_code == 200
    assert response["Content-Type"] == "application/json"
    assert response["Cache-Control"] == "public, max-age=300"
    assert "Cookie" not in response.get("Vary", "")
    assert response.content.decode() == (
        '{"title":"","text":["Hi","There"],"name":"app-modal","buttonLink":"/donate","buttonText":"Go","schemaVersion":1}'
    )


def test_mobile_message_null_when_nothing_live(client, frozen_now):
    response = get(client, "mobile-message/he")
    assert response.status_code == 200
    assert response["Content-Type"] == "application/json"
    assert response.content == b"null"


def test_mobile_message_unknown_locale_is_404(client):
    assert get(client, "mobile-message/fr").status_code == 404


def test_mobile_message_user_datetime(client, frozen_now, django_capture_on_commit_callbacks):
    mobile_modal(django_capture_on_commit_callbacks)
    assert (
        get(client, "mobile-message/en", data={"userDateTime": "2030-01-05T10:00:00.000Z"}).json()["name"]
        == "app-modal"
    )
    assert get(client, "mobile-message/en", data={"userDateTime": "2031-01-01T00:00:00Z"}).content == b"null"
    assert get(client, "mobile-message/en", data={"userDateTime": "2030-01-05"}).json()["name"] == "app-modal"


def test_mobile_message_errors_answer_null_and_are_not_cached(client, frozen_now):
    with (
        mock.patch("site_content.public_api.build_mobile_message", side_effect=DatabaseError("db down")),
        mock.patch("site_content.views.sentry_sdk.capture_exception") as sentry,
    ):
        response = get(client, "mobile-message/en")
    assert response.status_code == 200
    assert response.content == b"null"
    assert response["Cache-Control"] == "no-store"
    assert sentry.called


def test_mobile_message_bad_user_datetime_answers_null(client, frozen_now):
    with mock.patch("site_content.views.sentry_sdk.capture_exception"):
        response = get(client, "mobile-message/en", data={"userDateTime": "not a date"})
    assert response.content == b"null"
    assert response["Cache-Control"] == "no-store"


def test_mobile_message_cache_invalidated_by_save(client, frozen_now, django_capture_on_commit_callbacks):
    assert get(client, "mobile-message/en").content == b"null"
    assert get(client, "mobile-message/en")["X-Site-Content-Cache"] == "hit"
    mobile_modal(django_capture_on_commit_callbacks)
    assert get(client, "mobile-message/en").json()["name"] == "app-modal"


# ---------------------------------------------------------------------------
# Team, jobs, products over HTTP
# ---------------------------------------------------------------------------


def test_static_page_endpoints(client, frozen_now, django_capture_on_commit_callbacks):
    make(TeamMember, team_member_item(), django_capture_on_commit_callbacks)
    make(JobPosting, job_posting_item(start_at=None), django_capture_on_commit_callbacks)
    make(Product, product_item(), django_capture_on_commit_callbacks)
    expected = {"team": "teamMembers", "jobs": "jobPostings", "products": "published"}
    for path, key in expected.items():
        response = get(client, path, HTTP_COOKIE="sessionid=abc")
        assert response.status_code == 200, path
        assert response["Cache-Control"] == "public, max-age=300"
        assert "Cookie" not in response.get("Vary", "")
        assert len(response.json()["data"][key]) == 1, path
        assert get(client, path)["X-Site-Content-Cache"] == "hit"


@pytest.mark.parametrize(
    "path,builder", [("team", "build_team"), ("jobs", "build_jobs"), ("products", "build_products")]
)
def test_static_page_endpoints_503_on_error(client, frozen_now, path, builder):
    with (
        mock.patch(f"site_content.public_api.{builder}", side_effect=DatabaseError("down")),
        mock.patch("site_content.views.sentry_sdk.capture_exception"),
    ):
        response = get(client, path)
    assert response.status_code == 503
    assert response["Cache-Control"] == "no-store"


def test_jobs_respect_the_current_minute(client, django_capture_on_commit_callbacks):
    end = NOW + timedelta(minutes=2)
    make(JobPosting, job_posting_item(start_at=None, end_at=end.isoformat()), django_capture_on_commit_callbacks)
    with mock.patch("site_content.views.timezone.now", return_value=NOW):
        assert len(get(client, "jobs").json()["data"]["jobPostings"]) == 1
    with mock.patch("site_content.views.timezone.now", return_value=NOW + timedelta(minutes=5)):
        assert get(client, "jobs").json()["data"]["jobPostings"] == []


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------


def test_health_ok_and_cached_for_30_seconds(client, frozen_now, django_capture_on_commit_callbacks):
    make(SidebarAd, sidebar_ad_item(), django_capture_on_commit_callbacks)
    response = get(client, "health")
    assert response.status_code == 200
    assert response["Cache-Control"] == "public, max-age=30"
    body = response.json()
    assert body["status"] == "ok" and body["db"] is True
    assert body["live"]["sidebarAd"] == {"en": 1, "he": 0}
    assert isinstance(body["contentVersion"], int)
    with mock.patch("site_content.public_api.build_health") as rebuilt:
        get(client, "health")
    rebuilt.assert_not_called()
    assert set(body) == {"status", "db", "now", "contentVersion", "lastChangeAt", "live", "published"}


def test_health_503_when_database_is_down(client, frozen_now):
    with (
        mock.patch("site_content.public_api.build_health", side_effect=DatabaseError("down")),
        mock.patch("site_content.views.sentry_sdk.capture_exception"),
    ):
        response = get(client, "health")
    assert response.status_code == 503
    assert response["Cache-Control"] == "no-store"
    assert response.json() == {"status": "error", "db": False}


# ---------------------------------------------------------------------------
# Load sanity check
# ---------------------------------------------------------------------------


def test_cached_promotions_cost_per_request(client, frozen_now, django_capture_on_commit_callbacks, capsys):
    for index in range(10):
        make(Message, banner_item(internal_name=f"b{index}"), django_capture_on_commit_callbacks)
        make(Message, modal_item(internal_name=f"m{index}"), django_capture_on_commit_callbacks)
        make(SidebarAd, sidebar_ad_item(internal_campaign_id=f"a{index}"), django_capture_on_commit_callbacks)
    get(client, "promotions")
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    with CaptureQueriesContext(connection) as queries:
        started = time.perf_counter()
        for _ in range(1000):
            response = get(client, "promotions")
        elapsed = time.perf_counter() - started
    assert response["X-Site-Content-Cache"] == "hit"
    content_queries = [q for q in queries if "site_content" in q["sql"]]
    assert content_queries == []
    with capsys.disabled():
        print(f"\n1000 cached promotions requests: {elapsed * 1000:.0f} ms total, {elapsed:.3f} ms each")
