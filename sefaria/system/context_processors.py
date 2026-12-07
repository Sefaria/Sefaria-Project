"""
Djagno Context Processors, for decorating all HTTP requests with common data.
"""

import json
import time
from functools import wraps

import structlog
from django.conf import settings
from django_recaptcha.constants import TEST_PUBLIC_KEY as TEST_RECAPTCHA_PUBLIC_KEY

from reader.models import user_has_experiments
from sefaria.constants.model import LIBRARY_MODULE
from sefaria.helper import library_assistant
from sefaria.model import library
from sefaria.settings import *
from sefaria.site.site_settings import SITE_SETTINGS
from sefaria.utils.chatbot import CLEAR_STORAGE_COOKIE
from sefaria.utils.design_system import design_system_preview
from sefaria.utils.util import is_int

logger = structlog.get_logger(__name__)


def builtin_only(view):
    """
    Marks processors only needed when using on Django builtin auth views.
    """

    @wraps(view)
    def wrapper(request):
        if request.path == "/login" or request.path.startswith("/password"):
            return view(request)
        return {}

    return wrapper


def data_only(view):
    """
    Marks processors only needed when setting the data JS.
    Passed in Source Sheets which rely on S1 JS.
    """

    @wraps(view)
    def wrapper(request):
        if request.path == "/sefaria.js" or request.path.startswith("/data.") or request.path.startswith("/sheets/"):
            return view(request)
        return {}

    return wrapper


def user_only(view):
    """
    Marks processors only needed on user visible pages.
    """

    @wraps(view)
    def wrapper(request):
        # exclude = ('/linker.js')
        if request.path == "/linker.js" or request.path.startswith("/api/") or request.path.startswith("/data."):
            return {}
        return view(request)

    return wrapper


def global_settings(request):
    return {
        "SEARCH_INDEX_NAME_TEXT": SEARCH_INDEX_NAME_TEXT,
        "SEARCH_INDEX_NAME_SHEET": SEARCH_INDEX_NAME_SHEET,
        "SEARCH_INDEX_NAME_TOPIC": SEARCH_INDEX_NAME_TOPIC,
        "SEARCH_INDEX_NAME_BOOK": SEARCH_INDEX_NAME_BOOK,
        "SEARCH_INDEX_NAME_CATEGORY": SEARCH_INDEX_NAME_CATEGORY,
        "STRAPI_LOCATION": STRAPI_LOCATION,
        "STRAPI_PORT": STRAPI_PORT,
        "GOOGLE_TAG_MANAGER_CODE": GOOGLE_TAG_MANAGER_CODE,
        "GOOGLE_GTAG": GOOGLE_GTAG,
        "HOTJAR_ID": HOTJAR_ID,
        # Session recording and heatmap tools (Hotjar, VWO) could capture API keys and project details shown in
        # Developer Settings. The settings tabs switch on the client, so every settings page leaves them out.
        "SESSION_RECORDING_OFF": request.path.startswith("/settings/"),
        "DEBUG": DEBUG,
        "OFFLINE": OFFLINE,
        "SITE_SETTINGS": SITE_SETTINGS,
        "CLIENT_SENTRY_DSN": CLIENT_SENTRY_DSN,
        "GOOGLE_SSO_CLIENT_ID": getattr(settings, "GOOGLE_SSO_CLIENT_ID", ""),
        "APPLE_SSO_CLIENT_ID": getattr(settings, "APPLE_SSO_CLIENT_ID", ""),
        "RECAPTCHA_PUBLIC_KEY": getattr(
            settings, "RECAPTCHA_PUBLIC_KEY", TEST_RECAPTCHA_PUBLIC_KEY if settings.DEBUG else None
        ),
    }


@builtin_only
def base_props(request):
    from reader.views import base_props

    return {"propsJSON": json.dumps(base_props(request), ensure_ascii=False)}


@user_only
def module_context(request):
    return {"active_module": request.active_module, "domain_modules": DOMAIN_MODULES}


@user_only
def cache_timestamp(request):
    return {"last_cached": library.get_last_cached_time(), "last_cached_short": round(library.get_last_cached_time())}


@data_only
def large_data(request):
    return {
        "toc": library.get_toc(),
        "toc_json": library.get_toc_json(),
        "topic_toc": library.get_topic_toc(),
        "topic_toc_json": library.get_topic_toc_json(),
        "titles_json": library.get_text_titles_json(),
        "terms_json": library.get_simple_term_mapping_json(),
        "virtual_books": library.get_virtual_books(),
    }


@user_only
def body_flags(request):
    return {"EMBED": "embed" in request.GET}


def _chatbot_script_url_and_type(chatbot_version):
    """Return (url, type) for the chatbot script. type is None for classic, 'module' for ES module."""
    if chatbot_version:
        # is_int check is a safeguard to ensure chatbot_version is a valid integer before using it,
        # as it is used for a script insersion and we want to avoid any potential security issues with malicious input.
        if not is_int(chatbot_version):
            return None, None
        return (
            f"https://{chatbot_version}.ai-server.coolifydev.sefaria.org/static/js/lc-chatbot.umd.cjs?rand={int(time.time())}",
            None,
        )
    if settings.CHATBOT_USE_LOCAL_SCRIPT:
        return ("http://localhost:5173/src/main.js", "module")

    if settings.CHATBOT_API_BASE_URL:
        chatbot_base = settings.CHATBOT_API_BASE_URL.replace("/api", "")
    else:
        chatbot_base = "https://chat-dev.sefaria.org"
    return (
        f"{chatbot_base}/static/js/lc-chatbot.umd.cjs",
        None,
    )


def apply_chatbot_version_param(request):
    """
    Apply ?chatbot_version=N|clear to the session and return the effective version string (or "").
    Idempotent, so it may run both while a view builds its props and later in the context processor:
    the props must see the parameter on the very request that carries it.
    """
    chatbot_version = request.GET.get("chatbot_version", "").strip()
    # if chatbot_version add it to the session so it can be used in subsequent requests
    if chatbot_version:
        if chatbot_version == "clear":
            if "chatbot_version" in request.session:
                del request.session["chatbot_version"]
            chatbot_version = ""  # cleared: no preview version on this request either
        else:
            request.session["chatbot_version"] = chatbot_version
    # if chatbot_version is not in request.GET, check if it's in session (from previous requests)
    elif "chatbot_version" in request.session:
        chatbot_version = request.session["chatbot_version"]
    return chatbot_version


@user_only
def chatbot_user_token(request):
    chatbot_version = apply_chatbot_version_param(request)

    clearing = _chatbot_storage_clearing(request)
    if not library_assistant.is_enabled_for_user(request.user):
        return {
            "chatbot_script_url": None,
            "chatbot_script_type": None,
            **clearing,
        }

    script_url, script_type = _chatbot_script_url_and_type(chatbot_version)
    return {
        "chatbot_script_url": script_url,
        "chatbot_script_type": script_type,
        **clearing,
    }


@user_only
def design_system(request):
    """The unreleased design-system version to preview, outside production (sefaria/utils/design_system.py)."""
    return {"design_system_preview": design_system_preview(request)}


def _chatbot_storage_clearing(request):
    """
    After a logout (which sets CLEAR_STORAGE_COOKIE), the next Library page clears the
    Library Assistant's localStorage and deletes the cookie (templates/base.html). Only
    on Library pages: that's the origin where the assistant keeps its data, so a Voices
    page must leave the cookie for it.
    """
    return {
        "chatbot_clear_storage": (
            request.COOKIES.get(CLEAR_STORAGE_COOKIE) == "1"
            and getattr(request, "active_module", LIBRARY_MODULE) == LIBRARY_MODULE
        ),
        "chatbot_clear_storage_cookie": CLEAR_STORAGE_COOKIE,
        # The domain the cookie was set on (SessionCookieDomainMiddleware); deleting needs it.
        "chatbot_cookie_domain": getattr(request, "_cookie_domain", None),
    }
