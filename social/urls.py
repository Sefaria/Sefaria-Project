"""
Every route Sefaria serves for Sefaria Social, in one place (see social/README.md):

- /api/social/<name>           browser-facing, authenticated by the signed-in session (CSRF applies)
- /api/social/internal/<name>  called only by Social's server, signed with SOCIAL_INTERNAL_SECRET
- /.well-known/sefaria-social-jwks.json  public key discovery, at the standard well-known location
"""

from django.urls import path

from social import views

urlpatterns = [
    # Browser: a short-lived RS256 identity token for the signed-in session (social/token.py).
    path("api/social/token", views.social_token),
    # Public: the keys that verify those tokens. /.well-known/ skips the language-domain redirect
    # (middleware) and Varnish passes it uncached; the response's Cache-Control governs Cloudflare.
    path(".well-known/sefaria-social-jwks.json", views.social_jwks),
    # Social's server: invite an email address to a room (social/room_invites.py).
    path("api/social/internal/room-invites", views.room_invite),
]
