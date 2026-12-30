import cProfile
import json
import os
import pstats
import re
import resource
import sys
import tempfile
from io import StringIO
from urllib.parse import quote, urljoin, urlparse

import structlog
from django.conf import settings
from django.contrib.auth import get_user_model
from django.http import HttpResponse, HttpResponsePermanentRedirect, HttpResponseRedirect
from django.shortcuts import redirect
from django.urls import resolve
from django.utils import translation
from django.utils.deprecation import MiddlewareMixin

from remote_config import remoteConfigCache
from remote_config.keys import EXPIRE_LEGACY_COOKIES, SHOW_WAS_SIGNED_IN_NUDGE
from sefaria.constants.model import LIBRARY_MODULE
from sefaria.model.user_profile import UserProfile
from sefaria.site.site_settings import SITE_SETTINGS
from sefaria.system.cache import get_shared_cache_elem, set_shared_cache_elem
from sefaria.utils.chatbot import (
    MCP_TOKEN_AUDIENCE,
    get_user_id_from_chatbot_user_token,
    is_usable_chatbot_user_id_secret,
)
from sefaria.utils.domains_and_languages import (
    current_domain_lang,
    get_cookie_domain,
    get_hostname_without_port,
    get_redirect_domain_for_language,
    needs_domain_switch,
    redirect_target_is_sefaria_domain,
    referer_is_sefaria_domain,
)
from sefaria.utils.util import get_lang_codes_for_territory, short_to_long_lang_code
from sefaria.utils.views_utils import AASA_EXCLUDED_PATHS, add_query_param, is_aasa_excluded, mark_no_applink
from sefaria.utils.was_signed_in import remember_signed_in

logger = structlog.get_logger(__name__)


class MiddlewareURLMixin:
    excluded_url_names = set()  # Set of URL names to exclude
    excluded_url_prefixes = set()  # Set of URL path prefixes to exclude

    def should_process_request(self, request):
        # Check URL name
        try:
            url_name = resolve(request.path_info).url_name
            if url_name in self.excluded_url_names:
                return False
        except:
            pass

        # Check path prefixes
        if any(request.path.startswith(prefix) for prefix in self.excluded_url_prefixes):
            return False

        return True


def adopt_newer_last_cached(shared_value):
    """
    Pages link /data.<last_cached>.js, which browsers and the CDN cache for a year, so the URL must
    change whenever the TOC does. Library.last_cached is read from the shared cache once per process,
    so when one process rebuilds the TOC (Library.set_last_cached_time writes time.time() to the
    shared "last_cached"), every other process kept linking the old bundle -- a TOC without newly
    added books -- until it restarted. Adopt the shared value, but only a timestamp newer than ours,
    so the link never moves backwards (e.g. after a shared cache restored from an older snapshot).
    """
    if isinstance(shared_value, bool) or not isinstance(shared_value, (int, float)):
        return
    from sefaria.model import library

    if shared_value > (library.last_cached or 0):
        library.last_cached = shared_value


class SharedCacheMiddleware(MiddlewareMixin):
    def process_request(self, request):
        last_cached = get_shared_cache_elem("last_cached")
        if last_cached:
            adopt_newer_last_cached(last_cached)
        else:
            regen_in_progress = get_shared_cache_elem("regenerating")
            if not regen_in_progress:
                set_shared_cache_elem("regenerating", True)
                request.init_shared_cache = True


class LocationSettingsMiddleware(MiddlewareMixin):
    """
    Determines if the user should see diaspora content or Israeli.
    """

    def process_request(self, request):
        loc = request.headers.get("cf-ipcountry", None)
        if not loc or loc.upper() == "XX":
            # Cloudflare sets cf-ipcountry to "XX" when it can't determine the visitor's country --
            # treat that the same as a missing header rather than passing "XX" on as a real country.
            try:
                from sefaria.settings import PINNED_IPCOUNTRY

                loc = PINNED_IPCOUNTRY
            except ImportError:
                # Kubernetes deploys inject PINNED_IPCOUNTRY as a pod env var, which the
                # chart-generated local_settings.py may not expose as a Django setting.
                loc = os.environ.get("PINNED_IPCOUNTRY") or "us"
        request.country_code = loc.lower()
        request.diaspora = request.country_code != "il"


class LanguageSettingsMiddleware(MiddlewareMixin):
    """
    Determines Interface and Content Language settings for each request.
    """

    @staticmethod
    def _interface_from_request_signals(request):
        # Pull language setting from cookie, location (set by Cloudflare) or Accept-Lanugage header or default to english
        interface = (
            request.COOKIES.get("interfaceLang")
            or request.headers.get("cf-ipcountry")
            or request.LANGUAGE_CODE
            or "english"
        )
        interface = "hebrew" if interface in ("IL", "he", "he-il") else interface
        # Don't allow languages other than what we currently handle
        interface = "english" if interface not in ("english", "hebrew") else interface
        return interface

    def process_request(self, request):
        # '/accounts/' and '/_allauth/' are allauth's OAuth endpoints, not user-facing pages
        # (Sefaria's own login/register live at /login and /register). They must never be
        # domain-redirected: Apple returns its response as a cross-site form POST, which
        # carries no cookies, so interfaceLang would be resolved from cf-ipcountry alone and
        # could bounce the callback to the other language domain. A 30x turns that POST into
        # a GET, and allauth's Apple callback is POST-only -- the user gets a 405.
        # '/.well-known/' covers the canonical apple-app-site-association location. Apple's
        # CDN won't follow a redirect when fetching that file, so a language bounce there
        # silently breaks universal links for the whole domain.
        excluded = (
            "/linker.js",
            "/linker.v2.js",
            "/linker.v3.js",
            "/api/",
            "/_api/",
            "/interface/",
            "/accounts/",
            "/_allauth/",
            "/apple-app-site-association",
            "/.well-known/",
            settings.STATIC_URL,
        )
        if any(request.path.startswith(start) for start in excluded):
            request.interfaceLang = self._interface_from_request_signals(request)
            request.LANGUAGE_CODE = request.interfaceLang[0:2]
            request.contentLang = "bilingual"
            request.translation_language_preference = None
            request.version_preferences_by_corpus = {}
            request.translation_language_preference_suggestion = None
            return None  # Skips UserProfile lookup and domain-redirect; only resolves interfaceLang from cookie/header

        profile = UserProfile(id=request.user.id) if request.user.is_authenticated else None
        # INTERFACE
        # Our logic for setting interface lang checks (1) User profile, (2) cookie, (3) geolocation, (4) HTTP language code
        interface = None
        if request.user.is_authenticated and not interface:
            interface = (
                profile.settings["interface_language"] if "interface_language" in profile.settings else interface
            )
        if not interface:
            interface = self._interface_from_request_signals(request)

        # Check if the current domain is pinned to  particular language in settings
        domain_lang = current_domain_lang(request)

        if domain_lang and domain_lang != interface:
            # For crawlers, don't redirect -- just return the pinned language
            no_direct = (
                "Googlebot",
                "Bingbot",
                "Slurp",
                "DuckDuckBot",
                "Baiduspider",
                "YandexBot",
                "Facebot",
                "facebookexternalhit",
                "ia_archiver",
                "Sogou",
                "python-request",
                "curl",
                "Wget",
                "sefaria-node",
                "Sefaria/",
            )
            if any(bot in request.headers.get("user-agent", "") for bot in no_direct):
                interface = domain_lang
            else:
                target_domain = get_redirect_domain_for_language(request, interface)

                if needs_domain_switch(request, target_domain):  # Prevents redirect loop in local/cauldron settings
                    # When detected language doesn't match current domain language, redirect
                    # while preserving the current module
                    path = request.get_full_path()
                    path = add_query_param(path, "set-language-cookie")
                    return redirect(target_domain + path)
                    # If no pinned domain exists for the language the user wants,
                    # the user will stay on this domain with the detected language

        # CONTENT
        default_content_lang = "hebrew" if interface == "hebrew" else "bilingual"
        # Pull language setting from cookie or Accept-Lanugage header or default to english
        content = request.GET.get("lang") or request.COOKIES.get("contentLang") or default_content_lang
        content = short_to_long_lang_code(content)
        # Don't allow languages other than what we currently handle
        content = default_content_lang if content not in ("english", "hebrew", "bilingual") else content
        # Note: URL parameters may override values set here, handled in reader view.

        if not SITE_SETTINGS["TORAH_SPECIFIC"]:
            content = "english"
            interface = "english"

        # TRANSLATION LANGUAGE PREFERENCE
        translation_language_preference = (
            profile is not None and profile.settings.get("translation_language_preference", None)
        ) or request.COOKIES.get("translation_language_preference", None)
        langs_in_country = get_lang_codes_for_territory(request.headers.get("cf-ipcountry", None))
        translation_language_preference_suggestion = None
        trans_lang_pref_suggested = (
            profile is not None and profile.settings.get("translation_language_preference_suggested", False)
        ) or request.COOKIES.get("translation_language_preference_suggested", False)
        if translation_language_preference is None and not trans_lang_pref_suggested:
            supported_translation_langs = set(SITE_SETTINGS["SUPPORTED_TRANSLATION_LANGUAGES"])
            for lang in langs_in_country:
                if lang in supported_translation_langs:
                    translation_language_preference_suggestion = lang
                    break
        if translation_language_preference_suggestion == "en":
            # dont ever suggest English to our users
            translation_language_preference_suggestion = None

        # VERSION PREFERENCE
        from urllib.parse import unquote

        version_preferences_by_corpus_cookie = json.loads(
            unquote(request.COOKIES.get("version_preferences_by_corpus", "null"))
        )
        request.version_preferences_by_corpus = (
            (profile is not None and getattr(profile, "version_preferences_by_corpus", None))
            or version_preferences_by_corpus_cookie
            or {}
        )
        request.LANGUAGE_CODE = interface[0:2]
        request.interfaceLang = interface
        request.contentLang = content
        request.translation_language_preference = translation_language_preference
        request.translation_language_preference_suggestion = translation_language_preference_suggestion

        translation.activate(request.LANGUAGE_CODE)


_OAUTH_CALLBACK_PREFIXES = tuple(p.rstrip("*") for p in AASA_EXCLUDED_PATHS)


class WebSessionRedirectMiddleware(MiddlewareMixin):
    """
    Marks a redirect Location as no_applink when it continues an in-progress web session,
    so iOS never hands it to the app mid-flow. See AASA_EXCLUDED_PATHS and NO_APPLINK_PARAM
    in sefaria/utils/views_utils.py.
    """

    def process_response(self, request, response):
        is_redirect = isinstance(response, (HttpResponseRedirect, HttpResponsePermanentRedirect))
        is_web_session = request.path.startswith(_OAUTH_CALLBACK_PREFIXES) or referer_is_sefaria_domain(request)
        if (
            is_redirect
            and is_web_session
            and redirect_target_is_sefaria_domain(response["Location"])
            and not is_aasa_excluded(response["Location"])
        ):
            response["Location"] = mark_no_applink(response["Location"])
        return response


class LanguageCookieMiddleware(MiddlewareMixin):
    """
    If `set-language-cookie` param is set, set a cookie the interfaceLange of current domain,
    then redirect to a URL without the param (so the urls with the param don't get loose in wild).
    Allows one domain to set a cookie on another.
    """

    def process_request(self, request):
        lang = current_domain_lang(request)

        if "set-language-cookie" in request.GET and lang:
            target_domain = get_redirect_domain_for_language(request, lang)

            path = quote(request.path, safe="/")
            params = request.GET.copy()
            params.pop("set-language-cookie")
            params_string = params.urlencode()
            params_string = "?" + params_string if params_string else ""
            response = redirect(urljoin(target_domain, path) + params_string)
            cookie_domain = get_cookie_domain(lang)
            response.set_cookie("interfaceLang", lang, domain=cookie_domain)
            if request.user.is_authenticated:
                p = UserProfile(id=request.user.id)
                p.settings["interface_language"] = lang
                p.save()
            return response


class SessionCookieDomainMiddleware(MiddlewareMixin):
    """
    Dynamically sets session/CSRF cookie domain based on DOMAIN_MODULES configuration.

    Enables cross-subdomain cookie sharing within the same language domain,
    allowing users to remain logged in when navigating between modules (e.g., library ↔ voices).

    Works by storing the cookie domain on the request object in process_request,
    then applying it to cookies in process_response. This approach is thread-safe
    as it avoids modifying global Django settings.

    Examples:
        - www.sefaria.org, voices.sefaria.org → cookie domain '.sefaria.org'
        - www.sefaria.org.il, chiburim.sefaria.org.il → cookie domain '.sefaria.org.il'
    """

    def __init__(self, get_response=None):
        super().__init__(get_response)
        self._approved_domains = self._build_approved_domains()

    def _get_cookie_domain_for_request(self, request):
        """
        Get the cookie domain for a request based on its hostname.

        Returns:
            str or None: The cookie domain (e.g., '.sefaria.org') if hostname is approved,
                        None otherwise.
        """
        hostname = get_hostname_without_port(request)
        return self._approved_domains.get(hostname)

    def process_request(self, request):
        """Determine cookie domain for this request and store it on the request object."""
        request._cookie_domain = self._get_cookie_domain_for_request(request)

    def _build_approved_domains(self):
        """
        Build mapping of hostname -> cookie domain from DOMAIN_MODULES.

        Groups hostnames by language and finds the common domain suffix for each group,
        enabling cookie sharing across all modules within that language.

        Returns:
            dict: {hostname: cookie_domain}, e.g., {'www.sefaria.org': '.sefaria.org'}
        """
        approved = {}
        domain_modules = getattr(settings, "DOMAIN_MODULES", {})

        for lang_code, modules in domain_modules.items():
            # Collect all hostnames for this language
            hostnames = [hostname for url in modules.values() if (hostname := urlparse(url).hostname)]

            if not hostnames:
                continue

            # Get cookie domain using get_cookie_domain for this language
            long_lang = short_to_long_lang_code(lang_code)
            cookie_domain = get_cookie_domain(long_lang)

            # Map each hostname to the common suffix
            if cookie_domain:
                for hostname in hostnames:
                    approved[hostname] = cookie_domain

        return approved

    def _expire_legacy_cookie(self, response, cookie_name):
        """
        Add a Set-Cookie header to expire a legacy cookie (one without a Domain attribute).

        This is needed because cookies with and without Domain are treated as different
        cookies by browsers. When transitioning to domain-scoped cookies, we need to
        expire the old domain-less cookies.

        Works around Django's limitation of not supporting multiple cookies with the same
        name (see https://code.djangoproject.com/ticket/10554) by storing the expiry
        morsel under a unique internal key while setting the morsel's actual output key
        to the real cookie name. Django's WSGI handler serializes cookies via
        morsel.output(), which uses morsel._key (the real name), not the SimpleCookie
        dict key.
        """
        unique_key = f"_legacy_expire_{cookie_name}"
        response.cookies[unique_key] = ""
        morsel = response.cookies[unique_key]
        morsel._key = cookie_name  # output the real cookie name, not the unique key
        morsel._coded_value = ""
        morsel["expires"] = "Thu, 01 Jan 1970 00:00:00 GMT"
        morsel["max-age"] = "0"
        morsel["path"] = "/"
        # No 'domain' attribute — this targets the legacy domain-less cookie

    def process_response(self, request, response):
        """
        Apply the cookie domain to session and CSRF cookies in the response.

        Uses the cookie domain stored on the request object by process_request.
        When EXPIRE_LEGACY_COOKIES is enabled, also expires the old cookies
        without a Domain attribute to ensure a clean transition.
        """
        cookie_domain = getattr(request, "_cookie_domain", None)

        if cookie_domain:
            expire_legacy = remoteConfigCache.get(EXPIRE_LEGACY_COOKIES, False)

            # Update session cookie domain if present
            if settings.SESSION_COOKIE_NAME in response.cookies:
                response.cookies[settings.SESSION_COOKIE_NAME]["domain"] = cookie_domain
                if expire_legacy:
                    self._expire_legacy_cookie(response, settings.SESSION_COOKIE_NAME)

            # Update CSRF cookie domain if present
            if settings.CSRF_COOKIE_NAME in response.cookies:
                response.cookies[settings.CSRF_COOKIE_NAME]["domain"] = cookie_domain
                if expire_legacy:
                    self._expire_legacy_cookie(response, settings.CSRF_COOKIE_NAME)

        return response


class WasSignedInCookieMiddleware(MiddlewareMixin):
    """Keeps the `was_signed_in` cookie (sefaria/utils/was_signed_in.py), while the nudge that reads it is on."""

    def process_response(self, request, response):
        if remoteConfigCache.get(SHOW_WAS_SIGNED_IN_NUDGE, default=False):
            remember_signed_in(request, response)
        return response


class SessionIDAuthMiddleware(MiddlewareMixin):
    """
    Authenticates anonymous requests from an encrypted X-Session-ID header.

    This supplements Django's normal session auth. If the request already has an
    authenticated user from the session, this middleware leaves it untouched.

    Two token types share the header, each encrypted with its own secret:
    - Chatbot tokens (no audience, CHATBOT_USER_ID_SECRET): accepted on any path except
      ADMIN_PATH_PREFIX. CSRF is still enforced.
    - MCP tokens (audience MCP_TOKEN_AUDIENCE, MCP_TOKEN_SECRET): minted per tool call by the AI
      chatbot's MCP server for a user who signed in at /api/mcp/authorize. Accepted only on
      MCP_ROUTES, the sheet API calls its tools make, and on MCP_ADMIN_ROUTES for staff only.
      CSRF is skipped, since a browser never attaches this header on its own.

    Chatbot tokens are only honoured when CHATBOT_USER_ID_SECRET is set to a usable value (not
    missing, not the example placeholder and, outside DEBUG, not the insecure default); otherwise the middleware logs a critical message at
    startup and leaves chatbot-token requests unauthenticated.
    """

    ADMIN_PATH_PREFIX = "/api/admin/"
    MCP_ROUTES = (
        ("GET", re.compile(r"^/api/sheets/user/\d+(/.*)?$")),
        ("GET", re.compile(r"^/api/sheets/\d+/?$")),
        ("POST", re.compile(r"^/api/sheets/?$")),
    )
    MCP_ADMIN_ROUTES = (
        ("GET", re.compile(r"^/api/admin/topic-prompts/?$")),
        ("PATCH", re.compile(r"^/api/admin/topic-prompts/[^/]+/?$")),
    )

    def __init__(self, get_response=None):
        super().__init__(get_response)
        if not is_usable_chatbot_user_id_secret(getattr(settings, "CHATBOT_USER_ID_SECRET", None)):
            logger.critical(
                "CHATBOT_USER_ID_SECRET is missing or the insecure default; X-Session-ID authentication is disabled"
            )

    def process_request(self, request):
        if getattr(request, "user", None) and request.user.is_authenticated:
            return

        header_name = getattr(settings, "SESSION_ID_AUTH_HEADER", "HTTP_X_SESSION_ID")
        encrypted_session_id = request.META.get(header_name)
        if not encrypted_session_id:
            return

        if request.path.startswith(self.ADMIN_PATH_PREFIX):
            if self._matches(request, self.MCP_ADMIN_ROUTES):
                self._authenticate_mcp(request, encrypted_session_id, staff_only=True)
            return

        if self._matches(request, self.MCP_ROUTES) and self._authenticate_mcp(request, encrypted_session_id):
            return

        user_id = get_user_id_from_chatbot_user_token(
            encrypted_session_id,
            getattr(settings, "CHATBOT_USER_ID_SECRET", None),
        )
        user = self._get_active_user(user_id)
        if user:
            self._set_user(request, user)

    @staticmethod
    def _matches(request, routes):
        return any(request.method == method and pattern.match(request.path) for method, pattern in routes)

    def _authenticate_mcp(self, request, token, staff_only=False):
        user_id = get_user_id_from_chatbot_user_token(
            token,
            getattr(settings, "MCP_TOKEN_SECRET", None),
            aud=MCP_TOKEN_AUDIENCE,
        )
        user = self._get_active_user(user_id)
        if not user or (staff_only and not user.is_staff):
            return False
        self._set_user(request, user)
        request.auth_via = MCP_TOKEN_AUDIENCE
        request._dont_enforce_csrf_checks = True
        return True

    @staticmethod
    def _get_active_user(user_id):
        if not user_id:
            return None
        User = get_user_model()
        try:
            user = User.objects.get(pk=user_id)
        except User.DoesNotExist:
            return None
        if getattr(user, "is_active", True) is False:
            return None
        return user

    @staticmethod
    def _set_user(request, user):
        request.user = user
        request._cached_user = user
        request.user_id = user.id


class ApiCorsPreflightMiddleware(MiddlewareMixin):
    """
    Answers browser CORS preflights for /api/ so a page on any origin may send x-api-key.
    nginx adds Access-Control-Allow-Origin to the actual response; the auth service checks
    a key's allowed origins.
    """

    ALLOW_HEADERS = "Content-Type, X-API-Key"

    def process_request(self, request):
        if (
            request.method != "OPTIONS"
            or not request.path.startswith("/api/")
            or "HTTP_ACCESS_CONTROL_REQUEST_METHOD" not in request.META
        ):
            return None
        response = HttpResponse(status=204)
        response["Access-Control-Allow-Origin"] = "*"
        response["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        response["Access-Control-Allow-Headers"] = self.ALLOW_HEADERS
        response["Access-Control-Max-Age"] = "86400"
        return response


class CORSDebugMiddleware(MiddlewareMixin):
    def process_response(self, request, response):
        """
        CORS headers are normally added in nginx response.
        However, nginx isn't normally running when debugging with localhost
        """
        origin = request.get_host()
        if ("localhost" in origin or "127.0.0.1" in origin) and settings.DEBUG:
            response["Access-Control-Allow-Origin"] = "*"
            response["Access-Control-Allow-Methods"] = "POST, GET"
            response["Access-Control-Allow-Headers"] = "*"
        return response


class ProfileMiddleware(MiddlewareMixin):
    """
    Displays profiling for any view.
    http://yoursite.com/yourview/?prof

    Add the "prof" key to query string by appending ?prof (or &prof=)
    and you'll see the profiling results in your browser.
    It's set up to only be available in django's debug mode,
    but you really shouldn't add this middleware to any production configuration.
    * Only tested on Linux
    """

    def process_request(self, request):
        if settings.DEBUG and "prof" in request.GET:
            self.prof = cProfile.Profile()

    def process_view(self, request, callback, callback_args, callback_kwargs):
        if settings.DEBUG and "prof" in request.GET:
            return self.prof.runcall(callback, request, *callback_args, **callback_kwargs)

    def process_response(self, request, response):
        if settings.DEBUG and "prof" in request.GET:
            self.prof.create_stats()

            io = StringIO()
            stats = pstats.Stats(self.prof, stream=io)

            stats.strip_dirs().sort_stats(request.GET.get("sort", "cumulative"))
            stats.print_stats()

            response = HttpResponse("<pre>%s</pre>" % io.getvalue())
        return response


class MaxRSSMiddleware:
    """
    Samples maxrss at the start and end of each request and binds the delta
    to structlog so it appears in the request_finished log.

    Must be placed after django_structlog's RequestMiddleware in MIDDLEWARE
    so it runs inside structlog's threadlocal context.
    """

    # On macOS, ru_maxrss is in bytes; on Linux it's in KB.
    _maxrss_divisor = 1024 if sys.platform == "darwin" else 1

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        maxrss_before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        response = self.get_response(request)
        maxrss_after = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        logger.bind(
            maxrss_delta_kb=(maxrss_after - maxrss_before) // self._maxrss_divisor,
            maxrss_kb=maxrss_after // self._maxrss_divisor,
        )
        return response


class ModuleMiddleware(MiddlewareURLMixin):
    excluded_url_prefixes = {
        "/linker.js",
        "/api/",
        "/_api/",
        "/apple-app-site-association",
        "/static/",
    }

    def __init__(self, get_response):
        self.get_response = get_response
        self.default_module = LIBRARY_MODULE

    def should_process_request(self, request):
        if request.path.startswith("/api/img-gen/"):
            return True
        return super().should_process_request(request)

    def _set_active_module(self, request):
        """
        Determine the active module based on the request host using DOMAIN_MODULES.
        Returns the module name if found, the default module otherwise.
        """
        current_hostname = urlparse(f"http://{request.get_host()}").hostname

        for module in settings.DOMAIN_MODULES.values():
            for module_name, module_domain in module.items():
                if current_hostname == urlparse(module_domain).hostname:
                    return module_name

        return self.default_module

    def __call__(self, request):
        if not self.should_process_request(request):
            request.active_module = self.default_module
            return self.get_response(request)

        request.active_module = self._set_active_module(request)
        return self.get_response(request)

    # TODO: Maybe during Django upgrade, investigate why this doesnt get called and try to recall why we arent using
    # a TemplateResponse in our reader.views.render
    def process_template_response(self, request, response):
        # For template responses, add active_module to context
        if hasattr(response, "context_data") and response.context_data is not None:
            response.context_data["active_module"] = request.active_module
        return response


class ClearSsoNextCookieMiddleware(MiddlewareMixin):
    """
    Deletes the `sefaria_sso_next` cookie (written by static/js/auth/useSsoSignIn.jsx,
    read by sso.adapters.SefariaAccountAdapter) as soon as one of the two views that
    might consume it responds, success or failure, so it can't be reused by a later,
    unrelated SSO attempt within its own max-age window. These are the only two call
    sites in the codebase that reach SefariaAccountAdapter.get_login_redirect_url /
    get_signup_redirect_url — email login/register/password-reset are all fully custom
    Sefaria views that never touch that adapter machinery. Keep this cookie name in
    sync with sso.adapters.SefariaAccountAdapter.SSO_NEXT_COOKIE.

    Also sets the `sefaria_sso_outcome` cookie here, for the same two paths, when those
    adapter methods set `request._sefaria_sso_outcome` — they return a plain URL string,
    not a response, so this is the first point in the request a Set-Cookie can happen.
    Read by static/js/auth/authAnalytics.js's resumePendingAuthAttempt() on the next
    page load to report `outcome` for redirect-mode SSO (mobile web).
    """

    SSO_NEXT_COOKIE = "sefaria_sso_next"
    SSO_OUTCOME_COOKIE = "sefaria_sso_outcome"
    SSO_CALLBACK_PATHS = {
        "/api/auth/google/redirect",
        "/accounts/apple/login/callback/finish/",
    }

    def process_response(self, request, response):
        if request.path in self.SSO_CALLBACK_PATHS:
            # samesite must match the original cookie's (SameSite=None) for browsers to
            # treat this as the same cookie being cleared.
            response.delete_cookie(self.SSO_NEXT_COOKIE, samesite="None")
            outcome = getattr(request, "_sefaria_sso_outcome", None)
            if outcome:
                response.set_cookie(self.SSO_OUTCOME_COOKIE, outcome, max_age=300, samesite="None", secure=True)
        return response
