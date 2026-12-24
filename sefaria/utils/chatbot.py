import base64
import binascii
import hashlib
import json
import os
from datetime import timedelta

import requests
import structlog
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.conf import settings
from django.utils import timezone
from django.utils.dateparse import parse_datetime

logger = structlog.get_logger(__name__)

DEFAULT_TTL_HOURS = 72
# MCP sign-in (api/mcp_auth_views.py). Both audiences use MCP_TOKEN_SECRET, shared with the
# AI chatbot. Sefaria mints mcp-login tokens to prove who signed in; the chatbot's MCP server mints
# short-lived mcp tokens per tool call, which Sefaria accepts only on the API routes its tools use
# (see SessionIDAuthMiddleware).
MCP_LOGIN_TOKEN_AUDIENCE = "mcp-login"
MCP_LOGIN_TOKEN_TTL_MINUTES = 5
MCP_TOKEN_AUDIENCE = "mcp"
NONCE_SIZE_BYTES = 12
# The token Sefaria sends the chatbot, server to server, when an account is deleted. The chatbot
# accepts it only on its personalization-delete endpoint; the audience keeps it from working as a
# chat token there, and from signing anyone in here (SessionIDAuthMiddleware wants no audience).
LA_ACCOUNT_DELETE_AUDIENCE = "la-account-delete"
LA_ACCOUNT_DELETE_TOKEN_TTL_MINUTES = 5
# (connect, read) seconds: an account deletion waits at most this long for the chatbot.
LA_ACCOUNT_DELETE_TIMEOUT = (2, 5)
# Development-only default value; it is only accepted under DEBUG.
INSECURE_DEFAULT_CHATBOT_USER_ID_SECRET = "secret"


# The value the old example settings file shipped with; never usable, whatever DEBUG is.
EXAMPLE_PLACEHOLDER_CHATBOT_USER_ID_SECRET = "insert your chatbot user id secret here"


def is_usable_chatbot_user_id_secret(secret):
    if not secret or not isinstance(secret, str):
        return False
    if secret.strip() == EXAMPLE_PLACEHOLDER_CHATBOT_USER_ID_SECRET:
        return False
    if secret == INSECURE_DEFAULT_CHATBOT_USER_ID_SECRET and not settings.DEBUG:
        return False
    return True


# Set on logout from any module. The next Library page load clears the Library
# Assistant's localStorage (templates/base.html) and deletes the cookie, so the next
# visitor or user on this browser doesn't see the previous user's chat. A cookie,
# because localStorage is per subdomain: a logout on voices.* can't reach www.*'s.
CLEAR_STORAGE_COOKIE = "lc_chatbot_clear"
CLEAR_STORAGE_COOKIE_MAX_AGE = 365 * 24 * 60 * 60


def _hash_user_id(user_id):
    return hashlib.sha256(str(user_id).encode("utf-8")).hexdigest()


def _derive_key(secret):
    return hashlib.sha256(secret.encode("utf-8")).digest()


def _decrypt_chatbot_user_token(token, secret):
    padded_token = token + ("=" * (-len(token) % 4))
    token_bytes = base64.urlsafe_b64decode(padded_token.encode("ascii"))
    if len(token_bytes) <= NONCE_SIZE_BYTES:
        return None

    nonce = token_bytes[:NONCE_SIZE_BYTES]
    encrypted = token_bytes[NONCE_SIZE_BYTES:]
    aesgcm = AESGCM(_derive_key(secret))
    payload_bytes = aesgcm.decrypt(nonce, encrypted, None)
    payload = json.loads(payload_bytes.decode("utf-8"))

    expiration = parse_datetime(payload.get("expiration"))
    if expiration is None:
        return None
    if timezone.is_naive(expiration):
        expiration = timezone.make_aware(expiration, timezone.utc)
    if expiration <= timezone.now():
        return None

    return payload


def build_chatbot_user_token(user_id, secret, now=None, ttl_hours=DEFAULT_TTL_HOURS, aud=None, state=None):
    """
    Build an encrypted user token. `aud` scopes the token to a consumer other than the chatbot
    (e.g. MCP_TOKEN_AUDIENCE); chatbot tokens carry no audience. `state` ties an mcp-login token to
    the one sign-in flow it was issued for, so it cannot complete another.
    """
    if not user_id or not is_usable_chatbot_user_id_secret(secret):
        return None

    expires_at = (now or timezone.now()) + timedelta(hours=ttl_hours)
    payload = {
        "id": _hash_user_id(user_id),
        "user_id": int(user_id),
        "expiration": expires_at.replace(microsecond=0).isoformat(),
    }
    if aud:
        payload["aud"] = aud
    if state:
        payload["state"] = state
    payload_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    key = _derive_key(secret)
    aesgcm = AESGCM(key)
    nonce = os.urandom(NONCE_SIZE_BYTES)
    encrypted = aesgcm.encrypt(nonce, payload_bytes, None)
    token_bytes = nonce + encrypted
    return base64.urlsafe_b64encode(token_bytes).decode("ascii")


def get_user_id_from_chatbot_user_token(token, secret, aud=None):
    """
    Returns the user id in `token`, or None if the token is invalid, expired, or was issued for a
    different audience than `aud` (None means the chatbot, whose tokens carry no audience).
    """
    if not token or not is_usable_chatbot_user_id_secret(secret):
        return None

    try:
        payload = _decrypt_chatbot_user_token(token, secret)
        if payload is None:
            return None
        if payload.get("aud") != aud:
            return None
        user_id = int(payload["user_id"])
        return user_id if user_id > 0 else None
    except (binascii.Error, InvalidTag, KeyError, TypeError, ValueError):
        return None


def mark_chatbot_storage_for_clearing(request, response):
    """Ask the next Library page load to clear the Library Assistant's localStorage."""
    response.set_cookie(
        CLEAR_STORAGE_COOKIE,
        "1",
        max_age=CLEAR_STORAGE_COOKIE_MAX_AGE,
        # The session cookie's domain (SessionCookieDomainMiddleware), e.g. '.sefaria.org',
        # so a logout on voices.* is seen on www.*.
        domain=getattr(request, "_cookie_domain", None),
        samesite="Lax",
        secure=request.is_secure(),
    )
    return response


def delete_chatbot_personalization(uid):
    """
    Ask the Library Assistant to delete the personalization data (Profile, Instructions, job rows)
    of the deleted account `uid`. Chats are not deleted. Never raises and never waits more than
    LA_ACCOUNT_DELETE_TIMEOUT: the account deletion must not fail because the chatbot is down.

    Returns True when the chatbot confirmed. On failure it logs `chatbot_personalization_delete_failed`
    with the uid (never the token or the user's email or name); retry with
    `python manage.py delete_chatbot_personalization <uid> ...`, which is safe to repeat.
    """
    try:
        base_url = getattr(settings, "CHATBOT_API_BASE_URL", None)
        secret = getattr(settings, "CHATBOT_USER_ID_SECRET", None)
        if not base_url or not is_usable_chatbot_user_id_secret(secret):
            logger.warning("chatbot_personalization_delete_skipped", uid=uid, reason="not_configured")
            return False
        token = build_chatbot_user_token(
            uid, secret, ttl_hours=LA_ACCOUNT_DELETE_TOKEN_TTL_MINUTES / 60, aud=LA_ACCOUNT_DELETE_AUDIENCE
        )
        response = requests.post(
            f"{base_url.rstrip('/')}/v2/personalization/delete",
            json={"userId": token},
            timeout=LA_ACCOUNT_DELETE_TIMEOUT,
            allow_redirects=False,  # a redirect is a misconfigured URL: never resend the token
        )
        if response.status_code == 200:
            logger.info("chatbot_personalization_deleted", uid=uid)
            return True
        reason = f"http_{response.status_code}"
    except requests.RequestException as e:
        reason = type(e).__name__
    except Exception as e:  # anything else must not break the account deletion either
        reason = f"error_{type(e).__name__}"
    # A 404 means the chatbot has no personalization endpoint yet (not deployed, or switched off): expected, not an error
    log = logger.warning if reason == "http_404" else logger.error
    log(
        "chatbot_personalization_delete_failed",
        uid=uid,
        reason=reason,
        retry=f"python manage.py delete_chatbot_personalization {uid}",
    )
    return False
