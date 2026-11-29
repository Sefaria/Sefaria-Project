"""
Inviting someone to a Sefaria Social room by email address (sefaria-social spec 059). Social calls
this after it has already answered the inviter, so neither the answer nor its timing tells the
inviter whether the address has a Sefaria account.

    POST /api/social/internal/room-invites
    Content-Type: application/json
    X-Sefaria-Signature: sha256=<lowercase hex HMAC-SHA256(SOCIAL_INTERNAL_SECRET, raw body)>

    {"email": "<address>", "room_id": "<uuid>", "room_title": "<text>",
     "inviter_name": "<text>", "lang": "en" | "he"}

    200 {"user_id": <int>}  -- an active account has that address; nothing is sent, Social tells
                               the account in Social
    202 {"emailed": true}   -- no active account; one invitation email is queued (at most one per
                               address a day: a repeat is answered the same and sends nothing)
    400 {"error": ...}      -- not JSON, a missing or malformed field, or a body over 2 KB
    401 {"error": ...}      -- missing or wrong signature
    503 {"error": ...}      -- SOCIAL_INTERNAL_SECRET is not set

The email goes through the site's own email backend (anymail/Mandrill) from a Celery task, like
every other email Sefaria sends. The room's link is built here, from DOMAIN_MODULES and the room
id, never taken from the request. The address is never logged.
"""

from __future__ import annotations

import hashlib
import json
import re

import structlog
from django.conf import settings
from django.core.cache import cache
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from emailusernames.utils import get_user
from social.signing import SIGNATURE_HEADER, signature_ok

logger = structlog.get_logger(__name__)

MAX_BODY_BYTES = 2048
MAX_EMAIL_LENGTH = 320
MAX_NAME_LENGTH = 80
MAX_TITLE_LENGTH = 120
LANGS = ("en", "he")
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
ONCE_A_DAY_SECONDS = 24 * 60 * 60
ONCE_A_DAY_PREFIX = "social-room-invite-email:"


def _one_line(value: str, limit: int) -> str:
    return re.sub(r"[\r\n\t]+", " ", value).strip()[:limit]


def room_link(room_id: str, lang: str) -> str:
    """The room's page on the library domain for `lang` (English when that language has none)."""
    domain_modules = getattr(settings, "DOMAIN_MODULES", None) or {}
    origin = (
        (domain_modules.get(lang, {}) or {}).get("library") or (domain_modules.get("en", {}) or {}).get("library") or ""
    )
    return f"{origin.rstrip('/')}/social/r/{room_id}"


def _account_id(email: str) -> int | None:
    try:
        user = get_user(email)
    except Exception:  # get_user raises DoesNotExist (and MultipleObjectsReturned) for no single match
        return None
    return user.pk if user is not None and user.is_active else None


def _first_today(email: str) -> bool:
    """True the first time an address is asked for in a day (defense in depth: Social limits this too)."""
    key = ONCE_A_DAY_PREFIX + hashlib.sha256(email.encode("utf-8")).hexdigest()
    return cache.add(key, 1, ONCE_A_DAY_SECONDS)


def _parse(body: bytes) -> dict | None:
    try:
        payload = json.loads(body)
    except ValueError:
        return None
    if not isinstance(payload, dict):
        return None
    email, room_id, room_title, inviter_name, lang = (
        payload.get("email"),
        payload.get("room_id"),
        payload.get("room_title"),
        payload.get("inviter_name"),
        payload.get("lang", "en"),
    )
    if not isinstance(email, str) or len(email) > MAX_EMAIL_LENGTH or not EMAIL_RE.match(email.strip()):
        return None
    if not isinstance(room_id, str) or not UUID_RE.match(room_id):
        return None
    if not isinstance(room_title, str) or not room_title.strip() or not isinstance(inviter_name, str):
        return None
    if lang not in LANGS:
        return None
    return {
        "email": email.strip(),
        "room_id": room_id,
        "room_title": _one_line(room_title, MAX_TITLE_LENGTH),
        "inviter_name": _one_line(inviter_name, MAX_NAME_LENGTH),
        "lang": lang,
    }


def _queue_email(fields: dict) -> None:
    from sefaria.celery_setup.config import CeleryQueue
    from sefaria.settings import CELERY_ENABLED
    from social.tasks import send_room_invitation_email

    kwargs = {
        "email": fields["email"],
        "inviter_name": fields["inviter_name"],
        "room_title": fields["room_title"],
        "link": room_link(fields["room_id"], fields["lang"]),
        "lang": fields["lang"],
    }
    if CELERY_ENABLED:
        send_room_invitation_email.apply_async(kwargs=kwargs, queue=CeleryQueue.TASKS.value)
    else:
        # Local development has no worker (same fallback as social/user_deleted.py): one attempt inline.
        send_room_invitation_email(**kwargs)


@csrf_exempt
@require_POST
def room_invite(request):
    secret = getattr(settings, "SOCIAL_INTERNAL_SECRET", None)
    if not secret:
        return JsonResponse({"error": "social_internal_not_configured"}, status=503)
    body = request.body
    if len(body) > MAX_BODY_BYTES:
        return JsonResponse({"error": "body_too_large"}, status=400)
    if not signature_ok(secret, body, request.headers.get(SIGNATURE_HEADER)):
        logger.warning("social_room_invite_bad_signature")
        return JsonResponse({"error": "bad_signature"}, status=401)
    fields = _parse(body)
    if fields is None:
        return JsonResponse({"error": "invalid_request"}, status=400)

    account = _account_id(fields["email"])
    if account is not None:
        response = JsonResponse({"user_id": account}, status=200)
    else:
        if _first_today(fields["email"].lower()):
            try:
                _queue_email(fields)
            except Exception as error:
                # Only the type: broker errors can contain connection strings.
                logger.error("social_room_invite_enqueue_failed", error_type=type(error).__name__)
                return JsonResponse({"error": "enqueue_failed"}, status=503)
        response = JsonResponse({"emailed": True}, status=202)
    response["Cache-Control"] = "no-store"
    return response
