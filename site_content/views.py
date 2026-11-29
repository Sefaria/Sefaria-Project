"""Public read endpoints (no auth, GET only, same body for every visitor).

Bodies are cached in the Django default cache under keys that include the content version, so a
write shows up as soon as it commits. On the service's own failure the JSON endpoints answer 503
with `Cache-Control: no-store`: an empty 200 would make browsers forget every dismissal.
"""

import json
import time
from datetime import UTC, datetime

import sentry_sdk
import structlog
from django.core.cache import caches
from django.http import HttpResponse
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from django.views.decorators.http import require_safe

from . import public_api
from .cache import get_content_version

logger = structlog.get_logger(__name__)

SCHEMA_VERSION = 1
PROMOTIONS_TTL = 10 * 60
PAGES_TTL = 10 * 60
MOBILE_TTL = 60
HEALTH_TTL = 30
LOCK_TIMEOUT = 10
LOCK_WAIT_SECONDS = 2.0
LOCK_POLL_SECONDS = 0.05

PROMOTIONS_CACHE_CONTROL = "public, max-age=60, stale-while-revalidate=60, stale-if-error=600"
PAGES_CACHE_CONTROL = "public, max-age=300"
MOBILE_CACHE_CONTROL = "public, max-age=300"
HEALTH_CACHE_CONTROL = "public, max-age=30"
NO_STORE = "no-store"

# Responses carrying this attribute are shared-cacheable; SharedResponseMiddleware strips the
# per-visitor Vary values and cookies that session, CSRF and locale middleware add.
SHARED_RESPONSE_ATTR = "site_content_shared"


def _dumps(payload):
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def _cache():
    return caches["default"]


def _cache_call(method, *args, **kwargs):
    try:
        return getattr(_cache(), method)(*args, **kwargs)
    except Exception:
        logger.exception("site_content_error", reason="cache_unavailable", operation=method)
        return None


def cached_body(name, bucket, build, ttl):
    """Return `(body, status)` for one endpoint, building it on a miss.

    The key holds the schema version, the content version and a time bucket. One request per key
    builds (a `cache.add` lock); the others wait briefly for its result, then build themselves
    rather than fail. If the cache is down every request builds from the database.
    """
    try:
        version = get_content_version()
    except Exception:
        logger.exception("site_content_error", reason="cache_unavailable", operation="content_version")
        return _dumps(build()), "bypass"
    key = f"site_content:{name}:v{SCHEMA_VERSION}:{version}:{bucket}"
    body = _cache_call("get", key)
    if body is not None:
        return body, "hit"
    lock_key = f"{key}:lock"
    if _cache_call("add", lock_key, 1, timeout=LOCK_TIMEOUT):
        try:
            body = _dumps(build())
            _cache_call("set", key, body, timeout=ttl)
        finally:
            _cache_call("delete", lock_key)
        return body, "miss"
    deadline = time.monotonic() + LOCK_WAIT_SECONDS
    while time.monotonic() < deadline:
        time.sleep(LOCK_POLL_SECONDS)
        body = _cache_call("get", key)
        if body is not None:
            return body, "hit"
    return _dumps(build()), "miss"


def _json_response(body, cache_control, status=200, cache_status=None):
    response = HttpResponse(body, status=status, content_type="application/json")
    response["Cache-Control"] = cache_control
    if cache_status:
        response["X-Site-Content-Cache"] = cache_status
    setattr(response, SHARED_RESPONSE_ATTR, True)
    return response


def _report_error(endpoint, error):
    logger.exception("site_content_error", endpoint=endpoint, error=repr(error))
    sentry_sdk.capture_exception(error)


def _unavailable(endpoint, error):
    _report_error(endpoint, error)
    return _json_response(_dumps({"error": "unavailable"}), NO_STORE, status=503)


def _minute_bucket(moment):
    return moment.replace(second=0, microsecond=0)


@require_safe
def promotions(request):
    now = public_api.floor_to_hour(timezone.now())

    def build():
        payload = public_api.build_promotions(now)
        logger.info(
            "site_content_served",
            endpoint="promotions",
            counts=public_api.promotion_counts(payload),
            dropped=payload["meta"]["droppedRowCount"],
        )
        return payload

    try:
        body, status = cached_body("promotions", now.strftime("%Y%m%d%H"), build, PROMOTIONS_TTL)
    except Exception as error:
        return _unavailable("promotions", error)
    return _json_response(body, PROMOTIONS_CACHE_CONTROL, cache_status=status)


def parse_user_datetime(raw):
    """An ISO-8601 date or datetime; naive values are UTC. Raises ValueError when unparseable."""
    moment = parse_datetime(raw)
    if moment is None:
        day = parse_date(raw)
        if day is None:
            raise ValueError(f"Unparseable userDateTime {raw!r}")
        moment = datetime(day.year, day.month, day.day)
    if timezone.is_naive(moment):
        moment = moment.replace(tzinfo=UTC)
    return moment


@require_safe
def mobile_message(request, locale):
    raw = request.GET.get("userDateTime")
    try:
        if raw:
            body, status = _dumps(public_api.build_mobile_message(locale, parse_user_datetime(raw))), "bypass"
        else:
            now = _minute_bucket(timezone.now())

            def build():
                message = public_api.build_mobile_message(locale, now)
                logger.info(
                    "site_content_served", endpoint="mobile-message", locale=locale, name=message and message["name"]
                )
                return message

            body, status = cached_body(f"mobile:{locale}", now.strftime("%Y%m%d%H%M"), build, MOBILE_TTL)
    except Exception as error:
        # The app ignores anything it cannot use, so a failure answers like "no message".
        _report_error("mobile-message", error)
        return _json_response("null", NO_STORE)
    return _json_response(body, MOBILE_CACHE_CONTROL, cache_status=status)


def _page_view(name, build, bucket=lambda: "all"):
    @require_safe
    def view(request):
        def build_and_log():
            payload = build()
            items = next(iter(payload["data"].values()))
            logger.info("site_content_served", endpoint=name, count=len(items))
            return payload

        try:
            body, status = cached_body(name, bucket(), build_and_log, PAGES_TTL)
        except Exception as error:
            return _unavailable(name, error)
        return _json_response(body, PAGES_CACHE_CONTROL, cache_status=status)

    view.__name__ = name
    return view


def _jobs_now():
    return _minute_bucket(timezone.now())


team = _page_view("team", lambda: public_api.build_team())
products = _page_view("products", lambda: public_api.build_products())
jobs = _page_view(
    "jobs",
    lambda: public_api.build_jobs(_jobs_now()),
    bucket=lambda: _jobs_now().strftime("%Y%m%d%H%M"),
)


@require_safe
def health(request):
    key = f"site_content:health:v{SCHEMA_VERSION}"
    body = _cache_call("get", key)
    if body is None:
        try:
            try:
                version = get_content_version()
            except Exception:
                logger.exception("site_content_error", reason="cache_unavailable", operation="content_version")
                version = None
            body = _dumps(public_api.build_health(timezone.now(), version))
        except Exception as error:
            _report_error("health", error)
            return _json_response(_dumps({"status": "error", "db": False}), NO_STORE, status=503)
        _cache_call("set", key, body, timeout=HEALTH_TTL)
    return _json_response(body, HEALTH_CACHE_CONTROL)
