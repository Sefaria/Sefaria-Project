import base64
import binascii
import hashlib
import json
import os
from datetime import timedelta

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.conf import settings
from django.utils import timezone
from django.utils.dateparse import parse_datetime

DEFAULT_TTL_HOURS = 72
# MCP sign-in (api/mcp_auth_views.py). Both audiences use MCP_TOKEN_SECRET, shared with the
# AI chatbot. Sefaria mints mcp-login tokens to prove who signed in; the chatbot's MCP server mints
# short-lived mcp tokens per tool call, which Sefaria accepts only on the API routes its tools use
# (see SessionIDAuthMiddleware).
MCP_LOGIN_TOKEN_AUDIENCE = "mcp-login"
MCP_LOGIN_TOKEN_TTL_MINUTES = 5
MCP_TOKEN_AUDIENCE = "mcp"
NONCE_SIZE_BYTES = 12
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


def resolve_chatbot_version(request):
    """
    The ai-chatbot PR preview this request should use: ``?chatbot_version=<PR#>`` is
    remembered in the session for later pages, and ``?chatbot_version=clear`` forgets it.
    With neither, ``settings.CHATBOT_DEFAULT_VERSION`` (the landy POC pins its preview there).

    Both the script tag (context processor) and the widget's API base (``base_props``)
    read it through here. ``base_props`` runs before the context processors, so reading
    only the session there pointed the first page at the default backend.
    """
    requested = request.GET.get("chatbot_version", "").strip()
    default = getattr(settings, "CHATBOT_DEFAULT_VERSION", None)
    if requested == "clear":
        request.session.pop("chatbot_version", None)
        return default
    if requested:
        request.session["chatbot_version"] = requested
        return requested
    return request.session.get("chatbot_version") or default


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
