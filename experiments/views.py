"""
The HTTP endpoints of Reader Experiments. Routes are in experiments/urls.py; see experiments/README.md.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import re
from datetime import UTC, datetime, timedelta

import structlog
from django.conf import settings
from django.contrib.auth import SESSION_KEY
from django.core.cache import cache
from django.http import JsonResponse
from django.utils import timezone
from django.utils.cache import patch_vary_headers
from django.views.decorators.http import require_GET, require_http_methods, require_POST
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
DATA_RATE_PREFIX = "experiments-data:"
NEW_DAYS = 14
# Public counts below this are returned as null, so small numbers are hidden at the source.
MIN_PUBLIC_COUNT = 10
PUBLIC_COUNTS = ("votes", "tried", "came_back", "votes_14d", "tried_14d")
STAFF_COUNTS = ("up", "down")
DATA_KEY_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _pair(experiment, field: str) -> dict:
    return {"en": getattr(experiment, f"{field}_en"), "he": getattr(experiment, f"{field}_he")}


def _shown(value) -> int | None:
    return value if isinstance(value, int) and value >= MIN_PUBLIC_COUNT else None


def _public_stats(row: dict | None, staff: bool, loved_rank: int | None = None) -> dict | None:
    """
    The stats a viewer sees, or None without a row. Counts below MIN_PUBLIC_COUNT are null. ``came_back_share`` (came_back / tried,
    two decimals) only when both counts are shown. ``loved_rank`` (1 is most loved; null while tried is under 20) instead of the raw
    ``loved``: for a known ``tried`` the Wilson bound maps one-to-one to ``votes``, so the raw value would give away a hidden vote
    count. Staff also get ``loved``, ``up`` and ``down``.
    """
    if row is None:
        return None
    stats = {field: _shown(row.get(field)) for field in PUBLIC_COUNTS}
    tried, came_back = stats["tried"], stats["came_back"]
    stats["came_back_share"] = round(came_back / tried, 2) if tried and came_back is not None else None
    stats["loved_rank"] = loved_rank
    if staff:
        stats["loved"] = row.get("loved")
        for field in STAFF_COUNTS:
            stats[field] = row.get(field, 0)
    return stats


def _loved_ranks(rows: dict[str, dict], slugs) -> dict[str, int]:
    """
    Rank by the stored ``loved`` among `slugs`, highest first (1 is most loved; equal values share a rank, the next one skips).
    A slug without a ``loved`` value (tried under 20, or no stats row) has no rank.
    """
    scored = sorted(
        (
            (rows[slug]["loved"], slug)
            for slug in slugs
            if isinstance((rows.get(slug) or {}).get("loved"), (int, float))
        ),
        reverse=True,
    )
    ranks: dict[str, int] = {}
    previous = None
    for position, (loved, slug) in enumerate(scored, start=1):
        ranks[slug] = ranks[scored[position - 2][1]] if previous == loved else position
        previous = loved
    return ranks


def _is_new(experiment, now: datetime) -> bool:
    return experiment.live_at is not None and experiment.live_at >= now - timedelta(days=NEW_DAYS)


def _item(
    user,
    experiment,
    listed: bool,
    enrolled: bool = False,
    voted: bool = False,
    stats: dict | None = None,
    now: datetime | None = None,
) -> dict:
    can_enter, reason = access.may_enter(user, experiment)
    if not listed:
        # Named by ?slug= but not in this viewer's catalogue (paused, retired, graduated): the reason, and no catalogue field at all.
        return {
            "slug": experiment.slug,
            "listed": False,
            "can_enter": can_enter,
            "reason": reason,
            "enrolled": enrolled,
            "voted": voted,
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
        "voted": voted,
        "stats": stats,
        "new": _is_new(experiment, now or timezone.now()),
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


def _voted(user, slugs) -> set[str]:
    """The slugs a signed-in viewer has voted for; empty for a signed-out one, or when Mongo fails."""
    if not user.is_authenticated or not slugs:
        return set()
    try:
        return store.voted_slugs(user.id, slugs)
    except PyMongoError as exc:
        logger.warning("experiments_voted_lookup_failed", error=f"{type(exc).__name__}: {exc}")
        return set()


def _stats_rows(slugs) -> dict[str, dict]:
    """The stored experiment_stats rows by slug; empty when Mongo fails (every item then has stats null)."""
    if not slugs:
        return {}
    try:
        return store.stats_rows(slugs)
    except PyMongoError as exc:
        logger.warning("experiments_stats_lookup_failed", error=f"{type(exc).__name__}: {exc}")
        return {}


def _trending(rows: dict[str, dict]):
    """
    The sort key of the trending order: votes_14d descending, then tried_14d descending, then live_at descending (rows without
    one last), then slug. Uses the stored counts, not the nulled ones; a missing stats row counts as 0.
    """

    def key(experiment):
        row = rows.get(experiment.slug) or {}
        live_at = experiment.live_at
        return (
            -(row.get("votes_14d") or 0),
            -(row.get("tried_14d") or 0),
            live_at is None,
            -(live_at.timestamp()) if live_at else 0,
            experiment.slug,
        )

    return key


@require_GET
def catalogue(request):
    """
    GET /api/experiments[?slug=<slug>] -- the experiments this viewer may see, in trending order.

    Every viewer gets the live experiments; staff also get drafts. ``?slug=`` adds that one experiment even when it is not listed
    for this viewer and is not a draft (paused, retired, graduated), as a short item with ``listed: false``, ``can_enter`` and
    ``reason`` and no catalogue field (no title), so the client can tell a try-link's visitor it cannot be entered. For a viewer who
    may not see drafts, a draft is indistinguishable from an unknown or malformed slug: nothing is added.

    ``enrolled`` and ``voted`` are true on the items a signed-in viewer has an enrolment in or a vote for (one query each).
    ``stats`` comes from experiment_stats (written hourly by experiments/stats.py; never counted here): {votes, tried, came_back,
    votes_14d, tried_14d, came_back_share, loved_rank}, each count below 10 as null, came_back_share null unless both its counts are
    shown, loved_rank among the live experiments listed (null while tried is under 20); staff also get loved, up and down. null when
    the experiment has no stats row yet. ``new`` is true while live_at is within 14 days.

    Order (trending): votes_14d descending, then tried_14d descending, then live_at descending; the short item comes last.

    Returns 200 { experiments: [...], disabled } -- disabled: the experiments kill switch or the new reader's is on.
    Cache-Control: no-store with ``?slug=`` (the active experiment's check: a pause must reach the reader within the server's
    TTL, never from a shared cache) or for a signed-in viewer (private); public, max-age=60 for the signed-out list. Vary: Cookie.
    """
    user = request.user
    now = timezone.now()
    rows = [e for e in live.all_experiments() if access.visible(user, e)]

    slug = request.GET.get("slug", "")
    named = None
    if is_valid_slug(slug) and not any(e.slug == slug for e in rows):
        named = live.get(slug)
        if named is not None and named.status == Status.DRAFT:
            named = None

    slugs = [e.slug for e in rows] + ([named.slug] if named is not None else [])
    enrolled = _enrolled(user, slugs)
    voted = _voted(user, slugs)
    stats = _stats_rows([e.slug for e in rows])
    rows.sort(key=_trending(stats))
    staff = access._is_staff(user)
    ranks = _loved_ranks(stats, [e.slug for e in rows if e.status == Status.LIVE])
    items = [
        _item(
            user,
            e,
            True,
            e.slug in enrolled,
            e.slug in voted,
            _public_stats(stats.get(e.slug), staff, ranks.get(e.slug)),
            now,
        )
        for e in rows
    ]
    if named is not None:
        items.append(_item(user, named, False, named.slug in enrolled, named.slug in voted))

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


# ── Writes: /api/experiments/<slug>/{enter,exit,feedback,vote,data} ─────────────────────────────────────────────────────────────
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


FEEDBACK_PAGE_SIZE = 50


@require_http_methods(["GET", "POST"])
def feedback(request, slug):
    """POST: a comment (feedback_post). GET: staff read the comments (feedback_list)."""
    if request.method == "GET":
        return feedback_list(request, slug)
    return feedback_post(request, slug)


def feedback_list(request, slug):
    """
    GET /api/experiments/<slug>/feedback[?page=N] -- staff only: the experiment's feedback, newest first, FEEDBACK_PAGE_SIZE a page.

    Each row is {rating: 1 | -1 | null, text, path, created (ISO 8601), signed_in: bool}; the text is the stored plain text, as a
    JSON string (never markup; the client shows it as text). No user id. The owner page that reads it comes in phase 3.

    Returns:
      200 {"feedback": [...], "page": N, "has_more": bool}   -- Cache-Control: private, no-store
      400 {"error": "bad_request"}  -- page is not a whole number from 1
      401 {"error": "signin_required"}
      403 {"error": "staff_only"}   -- before the slug is looked at, so it says nothing about which slugs exist
      404 {"error": "unknown_experiment"}
    """
    if not _signed_in(request):
        return _error("signin_required", 401)
    if not access._is_staff(request.user):
        return _error("staff_only", 403)
    experiment = _experiment_for(request, slug)
    if experiment is None:
        return _error("unknown_experiment", 404)
    raw_page = request.GET.get("page", "1")
    if not raw_page.isdigit() or int(raw_page) < 1:
        return _error("bad_request", 400)
    page = int(raw_page)
    rows = store.feedback_page(experiment.slug, (page - 1) * FEEDBACK_PAGE_SIZE, FEEDBACK_PAGE_SIZE + 1)
    items = [
        {
            "rating": row.get("rating"),
            "text": row.get("text") or "",
            "path": row.get("path") or "",
            "created": _iso(_aware(row.get("created"))),
            "signed_in": row.get("uid") is not None,
        }
        for row in rows[:FEEDBACK_PAGE_SIZE]
    ]
    response = JsonResponse({"feedback": items, "page": page, "has_more": len(rows) > FEEDBACK_PAGE_SIZE})
    response["Cache-Control"] = "private, no-store"
    return response


def _aware(value: datetime | None) -> datetime | None:
    """pymongo returns naive datetimes in UTC."""
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


@require_POST
def feedback_post(request, slug):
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


def _refused_for_vote_or_data(request, slug, needs_data: bool, write: bool):
    """
    The shared checks of the vote and data routes, in order, as an error response, or (None, experiment) when they pass:
    401 signin_required; 404 unknown_experiment (also a draft, for anyone but staff); 403 no_data (data routes: stores_data is
    off); for a write (adding a vote, PUT) 403 <may_enter reason>; 403 not_enrolled.

    Reading and removing what is already the user's (withdrawing a vote, listing, reading or deleting saved data) needs only an
    experiment that exists and an enrolment, so it works while the experiment is paused or switched off. Adding needs may_enter.
    """
    if not _signed_in(request):
        return _error("signin_required", 401), None
    experiment = _experiment_for(request, slug)
    if experiment is None:
        return _error("unknown_experiment", 404), None
    if needs_data and not experiment.stores_data:
        return _error("no_data", 403), None
    if write:
        allowed, reason = access.may_enter(request.user, experiment)
        if not allowed:
            return _error(reason, 403), None
    if not store.is_enrolled(request.user.id, experiment.slug):
        return _error("not_enrolled", 403), None
    return None, experiment


@require_http_methods(["POST", "DELETE"])
def vote(request, slug):
    """
    POST /api/experiments/<slug>/vote -- add the user's vote; DELETE the same -- remove it. Both idempotent. Body: none.

    The user must be signed in and enrolled; adding a vote also needs the experiment enterable now (access.may_enter), while
    withdrawing one works whatever its status (a paused experiment's vote can still be taken back).

    Returns:
      200 {"voted": true}  (POST) / {"voted": false}  (DELETE)
      401 {"error": "signin_required"}
      403 {"error": "<reason>"}     -- POST only: may_enter's reason, reader_off, experiments_off or not_live
      403 {"error": "not_enrolled"}
      404 {"error": "unknown_experiment"} -- also a draft, for anyone but staff
    """
    refused, experiment = _refused_for_vote_or_data(request, slug, needs_data=False, write=request.method == "POST")
    if refused is not None:
        return refused
    if request.method == "POST":
        store.add_vote(request.user.id, experiment.slug, timezone.now())
        return JsonResponse({"voted": True})
    store.remove_vote(request.user.id, experiment.slug)
    return JsonResponse({"voted": False})


# ── Data: /api/experiments/<slug>/data[/<key>] ─ an experiment's only write path; per user, JSON values ───────────────────────────


def _data_limit(name: str, default: int) -> int:
    return getattr(settings, name, default)


def _data_over_rate_limit(uid: int) -> bool:
    limit = _data_limit("EXPERIMENTS_DATA_RATE_LIMIT", 120)
    window = _data_limit("EXPERIMENTS_DATA_RATE_WINDOW_SECONDS", 60)
    return _counted_over(f"{DATA_RATE_PREFIX}user:{uid}", limit, window)


def _reject_constant(name):
    raise ValueError(f"{name} is not JSON")


@require_GET
def data_keys(request, slug):
    """
    GET /api/experiments/<slug>/data -- the keys this user has saved in this experiment.

    The experiment must have stores_data and the user be signed in and enrolled; it works whatever the experiment's status.

    Returns:
      200 {"keys": ["...", ...]}    -- sorted
      401 {"error": "signin_required"}
      403 {"error": "no_data" | "not_enrolled"}
      404 {"error": "unknown_experiment"} -- also a draft, for anyone but staff
    """
    refused, experiment = _refused_for_vote_or_data(request, slug, needs_data=True, write=False)
    if refused is not None:
        return refused
    return JsonResponse({"keys": store.data_keys(request.user.id, experiment.slug)})


@require_http_methods(["GET", "PUT", "DELETE"])
def data_item(request, slug, key):
    """
    GET, PUT, DELETE /api/experiments/<slug>/data/<key> -- one saved value of this user in this experiment.

    The same checks as data_keys (a PUT also needs the experiment enterable now: access.may_enter; reading and deleting work
    whatever its status), then the key must match ^[A-Za-z0-9_.-]{1,64}$.
      GET     200 {"value": <json>}; 404 {"error": "not_found"} when the key is not saved
      PUT     body {"value": <any JSON>} -> 200 {"ok": true}. 400 bad_request (not a JSON object with "value"); 413 too_large (the
              value, serialized, is over EXPERIMENTS_DATA_MAX_VALUE_BYTES); 409 too_many_keys (a new key while the user already
              has EXPERIMENTS_DATA_MAX_KEYS); 429 rate_limited with Retry-After (over EXPERIMENTS_DATA_RATE_LIMIT PUTs per
              EXPERIMENTS_DATA_RATE_WINDOW_SECONDS per user)
      DELETE  200 {"ok": true}, whether or not the key was saved
    Also 400 {"error": "bad_key"}, 401 signin_required, 403 no_data / <may_enter reason> (PUT) / not_enrolled, 404
    unknown_experiment (also a draft, for anyone but staff).
    """
    refused, experiment = _refused_for_vote_or_data(request, slug, needs_data=True, write=request.method == "PUT")
    if refused is not None:
        return refused
    if DATA_KEY_RE.fullmatch(key) is None:
        return _error("bad_key", 400)
    uid = request.user.id

    if request.method == "GET":
        value = store.data_get(uid, experiment.slug, key)
        if value is None:
            return _error("not_found", 404)
        return JsonResponse({"value": json.loads(value)})

    if request.method == "DELETE":
        store.data_delete(uid, experiment.slug, key)
        return JsonResponse({"ok": True})

    # PUT
    if _data_over_rate_limit(uid):
        response = _error("rate_limited", 429)
        response["Retry-After"] = str(_data_limit("EXPERIMENTS_DATA_RATE_WINDOW_SECONDS", 60))
        return response
    max_bytes = _data_limit("EXPERIMENTS_DATA_MAX_VALUE_BYTES", 65536)
    # The body is the value plus a little wrapping; anything far over the value limit is refused before it is parsed.
    if len(request.body) > max_bytes + 1024:
        return _error("too_large", 413)
    try:
        body = json.loads(request.body, parse_constant=_reject_constant)
    except (ValueError, UnicodeDecodeError):
        return _error("bad_request", 400)
    if not isinstance(body, dict) or "value" not in body:
        return _error("bad_request", 400)
    try:
        # allow_nan=False: a number too large for a float (1e999) parses as inf, which is not JSON
        value_json = json.dumps(body["value"], ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    except ValueError:
        return _error("bad_request", 400)
    if len(value_json.encode("utf-8")) > max_bytes:
        return _error("too_large", 413)
    max_keys = _data_limit("EXPERIMENTS_DATA_MAX_KEYS", 200)
    if not store.data_has(uid, experiment.slug, key) and store.data_count(uid, experiment.slug) >= max_keys:
        return _error("too_many_keys", 409)
    store.data_put(uid, experiment.slug, key, value_json, timezone.now())
    return JsonResponse({"ok": True})
