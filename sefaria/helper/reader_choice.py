"""
The choice between the legacy reader and the new one (reader-next), in one place.

With the chart's ``nodejs.mode: optin`` both readers run, and nginx sends a page request to the new
reader exactly when the request carries the cookie ``reader_version=next``
(helm-chart/sefaria/conf/nginx.template.conf.tpl, ``$reader_page``). This module owns that cookie:

- ``available()`` -- whether this deployment runs both readers (``READER_OPTIN``, set by the chart);
- ``next_disabled()`` -- the kill switch, remote config ``feature.reader.next.disabled`` (default false): while true nobody
  is sent to the new reader;
- **every signed-in reader gets the new reader** while it is available and the kill switch is off. There is no audience
  list and no staff check any more (remote config ``feature.reader.optin.audience`` is no longer read). Signed-out
  visitors are served as before: the legacy reader, unless a routing cookie of follow me or Social says otherwise;
- a reader can still go back: ``profile.settings["reader_version"] == "classic"`` (set from account settings through
  ``/api/profile`` or from the new reader's "Back to the classic reader" through ``/api/reader-choice``) keeps them on
  the legacy reader. Absent or ``"next"`` means the new reader;
- ``ReaderChoiceMiddleware`` puts the cookie in line with that on every Library response Django sends a signed-in
  reader (the profile is read once per session and the result kept in the session), so a reader who signs in, or
  who was signed in before this default existed, gets the cookie on their next Django response.

Social. Social's pages exist only in the new reader:

- nginx sends ``/social`` and ``/social/…`` to the new reader for everyone, and any page request carrying the cookie
  ``reader_social=1``, which the new reader sets on a Social page (reader-next src/features/shell/social-optin.ts) -- that
  keeps a signed-out visitor there;
- a signed-in reader on a Social page is recorded as ``reader_version: "next"``, ``reader_version_via: "social"``
  (``/api/reader-choice`` POST ``{"reader": "next", "via": "social"}``); a visitor who signs in holding ``reader_social=1``
  is recorded the same way by the middleware, even over an earlier "classic" (coming through Social is a fresh choice).
  Being signed in is already enough for the new reader; the record says how they came.
"""

from django.conf import settings

SETTING_KEY = "reader_version"
COOKIE_NAME = "reader_version"
NEXT = "next"
CLASSIC = "classic"
COOKIE_MAX_AGE = 365 * 24 * 60 * 60
# The signed-in reader's stored choice, read from the profile once per session: NEXT, CLASSIC or "" (never chose).
SESSION_CHOICE_KEY = "reader_version_choice"

# Social's opt-in (see the module docstring)
VIA_KEY = "reader_version_via"
VIA_SOCIAL = "social"
SOCIAL_COOKIE = "reader_social"


def available():
    return bool(getattr(settings, "READER_OPTIN", False))


def on_library(request):
    """The routing cookie is only ever set or cleared on Library-host responses; the Voices host is left exactly as it was."""
    from sefaria.constants.model import LIBRARY_MODULE

    # The host django_hosts routed the request by (sefaria/hosts.py). Not request.active_module: ModuleMiddleware leaves /api/
    # paths at the default module, so a Voices /api/ request would read as the Library's.
    host = getattr(request, "host", None)
    module = getattr(host, "name", None) or getattr(request, "active_module", None)
    return module == LIBRARY_MODULE


def next_disabled():
    """
    The kill switch: remote config ``feature.reader.next.disabled``. True only for a bool true (or the text "true"); missing or
    anything else is False. While it is on, nobody is sent to the new reader: the client clears its cookie and reloads into the
    legacy one, and Django never sets it again (may_use_next is False, the middleware clears it).
    """
    from remote_config import remoteConfigCache
    from remote_config.keys import READER_NEXT_DISABLED

    value = remoteConfigCache.get(READER_NEXT_DISABLED, False)
    return value is True or (isinstance(value, str) and value.strip().lower() == "true")


def _signed_in(user):
    return user is not None and bool(getattr(user, "is_authenticated", False))


def in_audience(user, request=None):
    """Is this user offered the new reader? Every signed-in user, wherever both readers run. ``request`` is unused (kept for callers)."""
    return available() and _signed_in(user)


def may_use_next(user, request=None):
    """May this user be sent to the new reader now? Signed in, both readers run, and the kill switch is off."""
    return in_audience(user, request) and not next_disabled()


def _profile_via_social(profile):
    return (getattr(profile, "settings", None) or {}).get(VIA_KEY) == VIA_SOCIAL


def _stored(profile):
    value = (getattr(profile, "settings", None) or {}).get(SETTING_KEY)
    return value if value in (NEXT, CLASSIC) else ""


def remember_choice(request, choice):
    """Keep a signed-in reader's stored choice in their session (the middleware reads it there on every response)."""
    session = getattr(request, "session", None)
    if session is not None:
        session[SESSION_CHOICE_KEY] = choice if choice in (NEXT, CLASSIC) else ""


def stored_choice(user, request=None):
    """A signed-in user's stored choice: NEXT, CLASSIC or "" (never chose). Read from the profile once per session."""
    if not _signed_in(user):
        return ""
    session = getattr(request, "session", None) if request is not None else None
    if session is not None and SESSION_CHOICE_KEY in session:
        return session[SESSION_CHOICE_KEY]
    from sefaria.model.user_profile import UserProfile

    choice = _stored(UserProfile(id=user.id))
    if request is not None:
        remember_choice(request, choice)
    return choice


def uses_next(profile):
    """Does this profile get the new reader (when it may)? Yes unless they chose the classic one."""
    return _stored(profile) != CLASSIC


def chose_next(profile):
    """Did this profile explicitly choose the new reader? (Kept for callers; the default is ``uses_next``.)"""
    return _stored(profile) == NEXT


def opt_in_via_social(user, request=None, profile=None):
    """
    Record that a signed-in user came to the new reader through Social: the profile stores ``next`` and ``via: social`` (an
    earlier "classic" is replaced). Returns the saved profile. The caller sets the cookie (apply_cookie).
    """
    from sefaria.model.user_profile import UserProfile

    profile = profile or UserProfile(id=user.id)
    profile.update({"settings": {SETTING_KEY: NEXT, VIA_KEY: VIA_SOCIAL}})
    profile.save()
    if request is not None:
        remember_choice(request, NEXT)
    return profile


def has_social_cookie(request):
    return request.COOKIES.get(SOCIAL_COOKIE) == "1"


def parse_choice(value):
    """A choice sent by a client, strictly: "next", or "classic" (also spelled "legacy"); None for anything else."""
    v = str(value).strip().lower() if value is not None else ""
    if v == NEXT:
        return NEXT
    if v in (CLASSIC, "legacy"):
        return CLASSIC
    return None


def normalize(value):
    """The stored value for a posted one: "next" for the new reader, "classic" for anything else."""
    if isinstance(value, bool):
        return NEXT if value else CLASSIC
    return NEXT if str(value).strip().lower() in (NEXT, "true", "1", "on") else CLASSIC


def _cookie_domain(request):
    # the same domain the interface-language cookie uses, so library and Voices pages agree
    from sefaria.utils.domains_and_languages import current_domain_lang, get_cookie_domain

    try:
        return get_cookie_domain(current_domain_lang(request))
    except Exception:
        return None


def apply_cookie(response, request, choice, clear_social=True):
    """
    Set (new reader) or clear (legacy reader) the routing cookie on ``response``. Clearing also clears Social's routing cookie
    unless ``clear_social`` is false (the middleware tidying a stale ``reader_version`` must not undo a Social opt-in).

    Clearing reaches only the cookie on this site's cookie domain. A ``reader_version`` set by a parent domain (production's
    ``.sefaria.org`` cookie arrives on every ``*.cauldron.sefaria.org`` test server) is not cleared by it: the new reader's own
    "Back to the classic reader" and kill switch clear the host and every parent domain from the browser
    (reader-next src/features/shell/reader-choice.ts clearReaderCookie).
    """
    domain = _cookie_domain(request)
    if choice == NEXT:
        response.set_cookie(
            COOKIE_NAME, NEXT, max_age=COOKIE_MAX_AGE, domain=domain, secure=request.is_secure(), samesite="Lax"
        )
    else:
        response.delete_cookie(COOKIE_NAME, domain=domain, samesite="Lax")
        # Social's routing cookie too, or nginx would keep sending this browser to the new reader (host-only: no domain)
        if clear_social and request.COOKIES.get(SOCIAL_COOKIE) is not None:
            response.delete_cookie(SOCIAL_COOKIE, samesite="Lax")
    return response


class ReaderChoiceMiddleware:
    """
    Keeps the routing cookie in line with who the reader is, on every Library response Django sends:

    - signed in, the kill switch off, and they have not chosen the classic reader: the cookie says ``next`` (set if missing);
    - signed in and they chose the classic reader: a ``next`` cookie is cleared (Social's cookie is left: it is a choice of
      its own, made by opening a Social link);
    - the kill switch on: a ``next`` cookie is cleared for everyone, Social's cookie with it;
    - signed out: a ``next`` cookie is cleared, as before this default existed (the new reader is for signed-in readers;
      Social's and follow me's own cookies keep a signed-out visitor who came that way);
    - a signed-in reader who holds Social's cookie and has not been recorded as coming through Social is recorded once
      (``opt_in_via_social``).

    The profile is read once per session (``SESSION_CHOICE_KEY``). A response whose view already set or cleared the cookie
    (``/api/profile``, ``/api/reader-choice``) is left as it is, and Voices-host responses are never touched.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if not available() or not on_library(request) or COOKIE_NAME in response.cookies:
            return response
        user = getattr(request, "user", None)
        cookie_next = request.COOKIES.get(COOKIE_NAME) == NEXT
        disabled = next_disabled()

        if disabled:
            if cookie_next:
                apply_cookie(response, request, CLASSIC, clear_social=True)
            return response
        if not _signed_in(user):
            if cookie_next:
                apply_cookie(response, request, CLASSIC, clear_social=False)
            return response

        session = getattr(request, "session", None)
        if session is not None and SESSION_CHOICE_KEY not in session:
            from sefaria.model.user_profile import UserProfile

            profile = UserProfile(id=user.id)
            if has_social_cookie(request) and not (_stored(profile) == NEXT and _profile_via_social(profile)):
                # signed in holding Social's routing cookie (a Social link opened while signed out): record it, for good
                profile = opt_in_via_social(user, request, profile)
            remember_choice(request, _stored(profile))
        choice = stored_choice(user, request)
        want_next = choice != CLASSIC
        if want_next != cookie_next:
            apply_cookie(response, request, NEXT if want_next else CLASSIC, clear_social=False)
        return response
