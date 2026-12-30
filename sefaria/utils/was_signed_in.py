"""
The `was_signed_in` cookie: someone has signed in to Sefaria in this browser. It outlives logout, so the client can
tell a signed-out visitor who probably has an account from a new one (static/js/sefaria/wasSignedIn.js).

The server sets it because Safari deletes cookies and localStorage written by scripts after 7 days.
It never says who signed in.
"""

from django.contrib.auth import SESSION_KEY

from remote_config import remoteConfigCache
from remote_config.keys import SHOW_WAS_SIGNED_IN_NUDGE

WAS_SIGNED_IN_COOKIE = "was_signed_in"
WAS_SIGNED_IN_MAX_AGE = 400 * 24 * 60 * 60  # the longest Chrome allows


def nudge_enabled(request):
    """The remote config switch; unset, the nudge is on only on cauldrons, which all share one remote config."""
    enabled = remoteConfigCache.get(SHOW_WAS_SIGNED_IN_NUDGE)
    if enabled is None:
        return request.get_host().split(":")[0].endswith(".cauldron.sefaria.org")
    return bool(enabled)


def remember_signed_in(request, response):
    """Set the cookie on the pages (not API responses) of a reader with a signed-in session, renewing it each time."""
    session = getattr(request, "session", None)
    is_page = response.get("Content-Type", "").startswith("text/html")
    if session is None or not is_page or not session.get(SESSION_KEY):
        return response
    response.set_cookie(
        WAS_SIGNED_IN_COOKIE,
        "1",
        max_age=WAS_SIGNED_IN_MAX_AGE,
        # As the session cookie (SessionCookieDomainMiddleware), so the Library and Voices share it
        domain=getattr(request, "_cookie_domain", None),
        samesite="Lax",
        secure=request.is_secure(),
    )
    return response
