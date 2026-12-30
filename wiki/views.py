"""
The identity token Sefaria gives the Wiki for Torah: a separate service that holds study skills and
the findings people make with them, and trusts Sefaria to say who a person is.

The token is signed with the same keys as Sefaria Social's (social/token.py) and verified with the
same published JWKS. Each service checks the audience, so neither accepts the other's token.
"""

from __future__ import annotations

import structlog
from django.core.cache import cache
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from sefaria.model.user_profile import public_user_data
from sefaria.utils.chatbot import MCP_TOKEN_AUDIENCE
from social.token import SocialTokenNotConfigured, sign_identity_token

logger = structlog.get_logger(__name__)

WIKI_TOKEN_AUDIENCE = "torah-wiki"
# What the MCP server may do for a person: read and change their own library. Making something public
# (wiki:publish) and reviewing (wiki:review) are left out on purpose, for staff too.
MCP_CLIENT_ID = "sefaria-mcp"
MCP_SCOPE = "wiki:read wiki:write"

# The MCP server asks for a token on every tool call, and an assistant can make several a second.
WIKI_TOKEN_RATE_LIMIT = 60
WIKI_TOKEN_RATE_WINDOW_SECONDS = 60
WIKI_TOKEN_RATE_PREFIX = "wiki-token-mint:"


def _reserve_mint(user_id) -> bool:
    """Counts one mint against the user's limit; False when over it."""
    name = WIKI_TOKEN_RATE_PREFIX + str(user_id)
    cache.add(name, 0, WIKI_TOKEN_RATE_WINDOW_SECONDS)
    try:
        count = cache.incr(name)
    except ValueError:  # expired between the add and the incr
        cache.set(name, 1, WIKI_TOKEN_RATE_WINDOW_SECONDS)
        count = 1
    return count <= WIKI_TOKEN_RATE_LIMIT


@require_POST
def wiki_token(request):
    """
    POST /api/wiki/token -- a short-lived token for the Wiki for Torah.

    Only for the AI chatbot's MCP server, with a 5-minute `mcp` token in X-Session-ID that
    SessionIDAuthMiddleware accepts on this route. The MCP server checks that the person granted it
    the wiki permission; the `mcp` token does not say so. A browser session is refused.

    Returns:
      200 { token, expires_at }  -- RS256 JWT; expires_at is its `exp`, in Unix seconds
      401 { error }              -- no mcp token
      429 { error }              -- over the per-user limit; Retry-After is set
      503 { error }              -- no signing key configured
    """
    user = request.user
    if not user.is_authenticated or getattr(request, "auth_via", None) != MCP_TOKEN_AUDIENCE:
        return JsonResponse({"error": "auth.not_authenticated"}, status=401)

    if not _reserve_mint(user.pk):
        response = JsonResponse({"error": "rate_limited"}, status=429)
        response["Retry-After"] = str(WIKI_TOKEN_RATE_WINDOW_SECONDS)
        return response

    try:
        token, expires_at = sign_identity_token(
            user,
            WIKI_TOKEN_AUDIENCE,
            {
                "name": (public_user_data(user.pk).get("name") or "").strip(),
                "scope": MCP_SCOPE,
                "client_id": MCP_CLIENT_ID,
            },
        )
    except SocialTokenNotConfigured:
        logger.warning("wiki_token_not_configured")
        return JsonResponse({"error": "wiki_token_not_configured"}, status=503)

    response = JsonResponse({"token": token, "expires_at": expires_at})
    response["Cache-Control"] = "no-store"
    return response
