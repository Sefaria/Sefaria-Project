"""
The HTTP endpoints Sefaria serves for Sefaria Social. Routes are in social/urls.py; the paradigm
is described in social/README.md.
"""

from __future__ import annotations

import structlog
from django.contrib.auth import SESSION_KEY
from django.core.cache import cache
from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST

from sefaria.model.user_profile import public_user_data
from sefaria.utils.chatbot import MCP_TOKEN_AUDIENCE
from social.room_invites import room_invite  # noqa: F401 (routed in social/urls.py)
from social.token import SocialTokenNotConfigured, mint_social_token, public_jwks

logger = structlog.get_logger(__name__)

# ── Browser-facing (session): POST /api/social/token ──────────────────────────────────────────
SOCIAL_TOKEN_RATE_LIMIT = 30
SOCIAL_TOKEN_RATE_WINDOW_SECONDS = 60
SOCIAL_TOKEN_RATE_PREFIX = "social-token-mint:"
SOCIAL_JWKS_MAX_AGE_SECONDS = 300


def _reserve_social_token_mint(user_id) -> bool:
    """Counts one mint against the user's limit; False when over it. Same pattern as powered_by's key reveal."""
    name = SOCIAL_TOKEN_RATE_PREFIX + str(user_id)
    cache.add(name, 0, SOCIAL_TOKEN_RATE_WINDOW_SECONDS)
    try:
        count = cache.incr(name)
    except ValueError:  # expired between the add and the incr
        cache.set(name, 1, SOCIAL_TOKEN_RATE_WINDOW_SECONDS)
        count = 1
    return count <= SOCIAL_TOKEN_RATE_LIMIT


@require_POST
def social_token(request):
    """
    POST /api/social/token -- a short-lived identity token for Sefaria Social.

    Two callers may mint:
    - A signed-in browser session, CSRF-protected by Django's middleware (send X-CSRFToken).
    - The AI chatbot's MCP server, with a 5-minute `mcp` token in X-Session-ID (SessionIDAuthMiddleware
      accepts it on this route only and skips CSRF). Its token carries the claim via="mcp", and Social
      accepts such a token only on its asset write routes.
    Any other X-Session-ID token (the chatbot's own) is treated as signed out.

    Returns:
      200 { token, expires_at }  -- RS256 JWT; expires_at is its `exp`, in Unix seconds
      401 { error }              -- not signed in with a session or an mcp token
      429 { error }              -- over the per-user limit; Retry-After is set
      503 { error }              -- no signing key configured
    """
    user = request.user
    via_mcp = getattr(request, "auth_via", None) == MCP_TOKEN_AUDIENCE
    has_session = request.session.get(SESSION_KEY) is not None
    if not user.is_authenticated or not (has_session or via_mcp):
        return JsonResponse({"error": "auth.not_authenticated"}, status=401)

    if not _reserve_social_token_mint(user.pk):
        response = JsonResponse({"error": "rate_limited"}, status=429)
        response["Retry-After"] = str(SOCIAL_TOKEN_RATE_WINDOW_SECONDS)
        return response

    profile = public_user_data(user.pk)
    try:
        token, expires_at = mint_social_token(
            user,
            name=(profile.get("name") or "").strip(),
            picture=profile.get("imageUrl"),
            via=MCP_TOKEN_AUDIENCE if via_mcp else None,
        )
    except SocialTokenNotConfigured:
        logger.warning("social_token_not_configured")
        return JsonResponse({"error": "social_token_not_configured"}, status=503)

    response = JsonResponse({"token": token, "expires_at": expires_at})
    response["Cache-Control"] = "no-store"
    return response


# ── Public discovery: GET /.well-known/sefaria-social-jwks.json ─────────────────────────────────
@require_GET
def social_jwks(request):
    """
    GET /.well-known/sefaria-social-jwks.json -- the public keys that verify social tokens,
    signing key first. {"keys": []} when none are configured.
    """
    response = JsonResponse(public_jwks())
    response["Cache-Control"] = f"public, max-age={SOCIAL_JWKS_MAX_AGE_SECONDS}"
    return response
