"""
The HTTP endpoints of Reader Experiments. Routes are in experiments/urls.py; see experiments/README.md.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
from datetime import datetime

import structlog
from django.conf import settings
from django.contrib.auth import SESSION_KEY
from django.core.cache import cache
from django.http import JsonResponse
from django.utils import timezone
from django.utils.cache import patch_vary_headers
from django.views.decorators.http import require_GET, require_POST
from pymongo.errors import PyMongoError

from experiments import access, live, store
from experiments.models import Status, is_valid_slug, start_path_error
from reader.browser_errors import _client_address
from sefaria.helper import reader_choice

logger = structlog.get_logger(__name__)

PUBLIC_MAX_AGE_SECONDS = 60
MAX_BODY_BYTES = 16 * 1024
MAX_TEXT_CHARS = 2000
MAX_PATH_CHARS = 500
RATINGS = (1, -1)
FEEDBACK_RATE_PREFIX = "experiments-feedback:"


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _pair(experiment, field: str) -> dict:
    return {"en": getattr(experiment, f"{field}_en"), "he": getattr(experiment, f"{field}_he")}


def _item(user, experiment, listed: bool, enrolled: bool = False) -> dict:
    can_enter, reason = access.may_enter(user, experiment)
    if not listed:
        # Named by ?slug= but not in this viewer's catalogue (paused, retired, graduated): the reason, and no catalogue field at all.
        return {
            "slug": experiment.slug,
            "listed": False,
            "can_enter": can_enter,
            "reason": reason,
            "enrolled": enrolled,
            "voted": False,
        }
    return {
        "slug": experiment.slug,
        "title": _pair(experiment, "title"),
        "pitch": _pair(experiment, "pitch"),
        "description": _pair(experiment, "description"),
        "data_notice": _pair(experiment, "data_notice"),
        "image_url": experiment.image_url or None,
        "owner": {"name": experiment.owner_name},  # owner_email is never public
        "status": experiment.status,
        "requires_signin": experiment.requires_signin,
        "stores_data": experiment.stores_data,
        "start_path": experiment.start_path or None,
        "kind": experiment.kind,
        "live_at": _iso(experiment.live_at),
        "ends_at": _iso(experiment.ends_at),
        "listed": True,
        "can_enter": can_enter,
        "reason": reason,
        "enrolled": enrolled,
        "voted": False,  # phase 2
        "stats": None,  # phase 2
    }


def _enrolled(user, slugs) -> set[str]:
    """The slugs a signed-in viewer is enrolled in; empty for a signed-out one, or when Mongo fails (the catalogue still answers)."""
    if not user.is_authenticated or not slugs:
        return set()
    try:
        return store.enrolled_slugs(user.id, slugs)
    except PyMongoError as exc:
        logger.warning("experiments_enrolled_lookup_failed", error=f"{type(exc).__name__}: {exc}")
        return set()


def _newest_first(experiment):
    # live_at descending, rows without one last, then by slug (trending order comes in phase 2)
    live_at = experiment.live_at
    return (live_at is None, -(live_at.timestamp()) if live_at else 0, experiment.slug)


@require_GET
def catalogue(request):
    """
    GET /api/experiments[?slug=<slug>] -- the experiments this viewer may see.

    Every viewer gets the live experiments; staff also get drafts. ``?slug=`` adds that one experiment even when it is not listed
    for this viewer and is not a draft (paused, retired, graduated), as a short item with ``listed: false``, ``can_enter`` and
    ``reason`` and no catalogue field (no title), so the client can tell a try-link's visitor it cannot be entered. For a viewer who
    may not see drafts, a draft is indistinguishable from an unknown or malformed slug: nothing is added.

    ``enrolled`` is true on the items a signed-in viewer has an enrolment in (one query for all of them).

    Returns 200 { experiments: [...], disabled } -- disabled: the experiments kill switch or the new reader's is on.
    Cache-Control: no-store with ``?slug=`` (the active experiment's check: a pause must reach the reader within the server's
    TTL, never from a shared cache) or for a signed-in viewer (private); public, max-age=60 for the signed-out list. Vary: Cookie.
    """
    user = request.user
    rows = [e for e in sorted(live.all_experiments(), key=_newest_first) if access.visible(user, e)]

    slug = request.GET.get("slug", "")
    named = None
    if is_valid_slug(slug) and not any(e.slug == slug for e in rows):
        named = live.get(slug)
        if named is not None and named.status == Status.DRAFT:
            named = None

    enrolled = _enrolled(user, [e.slug for e in rows] + ([named.slug] if named is not None else []))
    items = [_item(user, e, True, e.slug in enrolled) for e in rows]
    if named is not None:
        items.append(_item(user, named, False, named.slug in enrolled))

    disabled = reader_choice.next_disabled() or live.experiments_disabled()
    response = JsonResponse({"experiments": items, "disabled": disabled})
    if user.is_authenticated:
        response["Cache-Control"] = "private, no-store"
    elif slug:
        response["Cache-Control"] = "no-store"
    else:
        response["Cache-Control"] = f"public, max-age={PUBLIC_MAX_AGE_SECONDS}"
    patch_vary_headers(response, ("Cookie",))
    return response


# ── Writes: POST /api/experiments/<slug>/{enter,exit,feedback} ──────────────────────────────────────────────────────────────────
# On the session, with CSRF (Django's middleware; send X-CSRFToken). Errors are {"error": "<code>"} with an HTTP status.


def _error(code: str, status: int) -> JsonResponse:
    return JsonResponse({"error": code}, status=status)


def _signed_in(request) -> bool:
    """Signed in with a session. A user set from another credential (the chatbot's X-Session-ID) is treated as signed out."""
    return request.user.is_authenticated and request.session.get(SESSION_KEY) is not None


class _BadBody(Exception):
    pass


def _body(request) -> dict:
    """The JSON object in the body; {} for an empty body. Raises _BadBody for anything else."""
    raw = request.body
    if not raw.strip():
        return {}
    try:
        body = json.loads(raw)
    except (ValueError, UnicodeDecodeError) as exc:
        raise _BadBody from exc
    if not isinstance(body, dict):
        raise _BadBody
    return body


def _feedback_fields(body: dict, text_required: bool):
    """(rating, text, path) from the body, validated; raises _BadBody. text is stripped; "" when absent."""
    rating = body.get("rating")
    # bool is an int in Python: True must not pass as 1
    if rating is not None and (type(rating) is not int or rating not in RATINGS):
        raise _BadBody
    text = body.get("text")
    if text is None:
        text = ""
    if not isinstance(text, str):
        raise _BadBody
    text = text.strip()
    if len(text) > MAX_TEXT_CHARS or (text_required and not text):
        raise _BadBody
    path = body.get("path")
    if path is None:
        path = ""
    if not isinstance(path, str) or len(path) > MAX_PATH_CHARS or start_path_error(path):
        raise _BadBody
    return rating, text, path


def _too_large(request) -> bool:
    try:
        declared = int(request.META.get("CONTENT_LENGTH") or 0)
    except ValueError:
        declared = 0
    return declared > MAX_BODY_BYTES or len(request.body) > MAX_BODY_BYTES


def _counted_over(key: str, limit: int, window: int) -> bool:
    """Counts one against `key`; True when that takes it over `limit`. The pattern of social/views.py."""
    cache.add(key, 0, window)
    try:
        count = cache.incr(key)
    except ValueError:  # expired between the add and the incr
        cache.set(key, 1, window)
        count = 1
    return count > limit


def _rate_address(request) -> str:
    """The client address as a rate-limit key: an IPv6 address by its /64 (one host usually holds the whole /64), IPv4 as is."""
    address = _client_address(request)
    try:
        parsed = ipaddress.ip_address(address)
    except ValueError:
        return address
    if parsed.version == 6:
        return str(ipaddress.ip_network(f"{parsed}/64", strict=False))
    return str(parsed)


def _feedback_over_limit(request) -> bool:
    """
    Each submission counts against its own key, then against everyone together (the pattern of reader/browser_errors.py):
    - signed in: the user id, so readers behind one office address are not capped together;
    - signed out: the client address (an IPv6 address by its /64) and, when the visitor has one, the session; each against the limit;
    - then, when those pass, EXPERIMENTS_FEEDBACK_RATE_LIMIT_GLOBAL for every visitor together, which bounds what a caller who can
      vary its address or session can write.
    """
    limit = getattr(settings, "EXPERIMENTS_FEEDBACK_RATE_LIMIT", 10)
    window = getattr(settings, "EXPERIMENTS_FEEDBACK_RATE_WINDOW_SECONDS", 3600)
    global_limit = getattr(settings, "EXPERIMENTS_FEEDBACK_RATE_LIMIT_GLOBAL", 500)
    if _signed_in(request):
        keys = [f"{FEEDBACK_RATE_PREFIX}user:{request.user.id}"]
    else:
        keys = [FEEDBACK_RATE_PREFIX + "ip:" + _rate_address(request)]
        session_key = request.session.session_key
        if session_key:
            # hashed, so a session id never appears in a cache key name
            keys.append(FEEDBACK_RATE_PREFIX + "session:" + hashlib.sha256(session_key.encode()).hexdigest()[:32])
    over = False
    for key in keys:
        over = _counted_over(key, limit, window) or over
    if over:
        return True
    return _counted_over(FEEDBACK_RATE_PREFIX + "all", global_limit, window)


def _rate_limited() -> JsonResponse:
    response = _error("rate_limited", 429)
    response["Retry-After"] = str(getattr(settings, "EXPERIMENTS_FEEDBACK_RATE_WINDOW_SECONDS", 3600))
    return response


def _experiment_for(request, slug):
    """
    The catalogue row of `slug` as this request may know it, or None. A draft is None for anyone but staff, so every route answers a
    draft exactly as an unknown slug (404 unknown_experiment) and a draft's slug cannot be found by probing.
    """
    experiment = live.get(slug) if is_valid_slug(slug) else None
    if experiment is not None and experiment.status == Status.DRAFT and not access._is_staff(request.user):
        return None
    return experiment


@require_POST
def enter(request, slug):
    """
    POST /api/experiments/<slug>/enter -- a signed-in user starts (or returns to) an experiment.

    Runs access.may_enter again; when it allows, upserts the enrolment: first_entered once, last_entered now, today (UTC) added to
    days_entered once. Body: none.

    Returns:
      200 {"enrolled": true}
      401 {"error": "signin_required"}
      403 {"error": "<reason>"}     -- may_enter's reason: reader_off, experiments_off or not_live
      404 {"error": "unknown_experiment"} -- also a draft, for anyone but staff

    The reader calls it when an experiment starts and again, while one is active and the reader is signed in, once a day per browser
    (src/features/experiments/actions.ts enterOncePerDay): that records return visits, and enrols a reader who started signed out
    and signed in later.
    """
    if not _signed_in(request):
        return _error("signin_required", 401)
    experiment = _experiment_for(request, slug)
    if experiment is None:
        return _error("unknown_experiment", 404)
    allowed, reason = access.may_enter(request.user, experiment)
    if not allowed:
        return _error(reason, 403)
    store.record_entry(request.user.id, experiment.slug, timezone.now())
    return JsonResponse({"enrolled": True})


@require_POST
def exit_experiment(request, slug):
    """
    POST /api/experiments/<slug>/exit -- a signed-in user leaves an experiment.

    Counts one exit on the enrolment, if there is one. Succeeds whatever the experiment's status or the kill switches say: a client
    ejected by a pause still reports its exit. Optional JSON body {rating: 1 | -1 | null, text: string (up to 2,000 characters),
    path: same-site path (up to 500)}; when rating or a non-empty text is present it is stored as one feedback row, under the same
    rate limit as /feedback. The rating is kept only from a user enrolled in the experiment (else dropped; the text is kept).

    Returns:
      200 {"ok": true}
      400 {"error": "bad_request"}  -- the body is not that object
      401 {"error": "signin_required"}
      404 {"error": "unknown_experiment"} -- also a draft, for anyone but staff
      413 {"error": "too_large"}    -- over 16 KB
      429 {"error": "rate_limited"} -- the exit is counted, the feedback is not stored; Retry-After is set
    """
    if not _signed_in(request):
        return _error("signin_required", 401)
    experiment = _experiment_for(request, slug)
    if experiment is None:
        return _error("unknown_experiment", 404)
    if _too_large(request):
        return _error("too_large", 413)
    try:
        rating, text, path = _feedback_fields(_body(request), text_required=False)
    except _BadBody:
        return _error("bad_request", 400)
    uid = request.user.id
    enrolled = store.record_exit(uid, experiment.slug)
    if not enrolled:
        rating = None
    if rating is not None or text:
        if _feedback_over_limit(request):
            return _rate_limited()
        store.add_feedback(experiment.slug, uid, rating, text, path, timezone.now())
    return JsonResponse({"ok": True})


@require_POST
def feedback(request, slug):
    """
    POST /api/experiments/<slug>/feedback -- a comment on an experiment, from anyone (CSRF still applies).

    Body: {text: string (1 to 2,000 characters after trimming, required), rating: 1 | -1 | null (optional), path: same-site path (up
    to 500, optional)}. Stored with the user's id when signed in, else null. Any known experiment, whatever its status (a draft only
    from staff). At most settings.EXPERIMENTS_FEEDBACK_RATE_LIMIT comments per EXPERIMENTS_FEEDBACK_RATE_WINDOW_SECONDS per user
    (signed in) or per client address and session (signed out), and EXPERIMENTS_FEEDBACK_RATE_LIMIT_GLOBAL from everyone together.

    Returns:
      201 {"ok": true}
      400 {"error": "bad_request"}
      404 {"error": "unknown_experiment"} -- also a draft, for anyone but staff
      413 {"error": "too_large"}
      429 {"error": "rate_limited"} -- Retry-After is set
    """
    experiment = _experiment_for(request, slug)
    if experiment is None:
        return _error("unknown_experiment", 404)
    if _too_large(request):
        return _error("too_large", 413)
    try:
        rating, text, path = _feedback_fields(_body(request), text_required=True)
    except _BadBody:
        return _error("bad_request", 400)
    if _feedback_over_limit(request):
        return _rate_limited()
    uid = request.user.id if _signed_in(request) else None
    store.add_feedback(experiment.slug, uid, rating, text, path, timezone.now())
    return JsonResponse({"ok": True}, status=201)
