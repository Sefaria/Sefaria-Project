import json
import os
import re
import socket
import urllib.parse
import urllib.request
import uuid
from collections import OrderedDict
from dataclasses import asdict
from datetime import datetime, timedelta
from enum import Enum
from functools import lru_cache
from html import unescape
from random import choice
from urllib.parse import urljoin

import bleach
import pytz
from babel import Locale
from bson.json_util import dumps
from bson.objectid import ObjectId
from django import http
from django.conf import settings
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib.auth.views import redirect_to_login
from django.core.mail import EmailMultiAlternatives
from django.http import FileResponse, Http404, QueryDict
from django.shortcuts import redirect, render
from django.template.loader import render_to_string
from django.urls import Resolver404, resolve
from django.utils import timezone
from django.utils.cache import patch_cache_control, patch_vary_headers
from django.utils.encoding import iri_to_uri
from django.utils.html import escape, strip_tags
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.clickjacking import xframe_options_deny
from django.views.decorators.csrf import csrf_exempt, csrf_protect, ensure_csrf_cookie, requires_csrf_token
from django_hosts.resolvers import get_host
from django_recaptcha.constants import TEST_PUBLIC_KEY as TEST_RECAPTCHA_PUBLIC_KEY
from elasticsearch_dsl import Search
from PIL import Image
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated

import sefaria.tracker as tracker
from powered_by.developer import developer_state, drop_developer_settings, session_login
from powered_by.developer import settings_enabled as developer_settings_enabled
from reader import static_content
from reader.models import UserExperimentSettings, _set_user_experiments, user_has_experiments
from remote_config import remoteConfigCache
from remote_config.keys import (
    CHATBOT_MAX_INPUT_CHARS,
    CHATBOT_MAX_PROMPTS,
    CHATBOT_PROMO_LEARN_MORE_URLS,
    CHATBOT_PROMO_MAYBE_LATER_JSON,
    CHATBOT_PROMO_SESSION_LENGTH_SECONDS,
    CLIENT_REMOTE_CONFIG_JSON,
    ENABLE_WEBPAGES,
    SHOW_JOIN_CHATBOT_BANNER,
)
from sefaria.client.util import celeryResponse, jsonResponse
from sefaria.client.wrapper import format_note_object_for_client, format_object_for_client, get_links, get_notes
from sefaria.constants.model import (
    LIBRARY_MODULE,
    MIN_SOURCES_FOR_TOPIC_DISPLAY,
    VOICES_MODULE,
    get_direction_from_legacy_lang,
    get_legacy_lang_from_direction,
)
from sefaria.donors.types import DonorStatus
from sefaria.google_storage_manager import GoogleStorageManager
from sefaria.helper import library_assistant, reader_choice, siddur_map
from sefaria.helper import siddur as siddur_helper
from sefaria.helper.category import update_order_of_category_children
from sefaria.helper.crm.crm_mediator import CrmMediator
from sefaria.helper.file import get_resized_file
from sefaria.helper.search import get_query_obj
from sefaria.helper.skip_tracking import build_pathway
from sefaria.helper.texts.tasks import save_changes, save_link, save_version
from sefaria.helper.topic import (
    delete_ref_topic_link,
    edit_topic_source,
    get_all_topics,
    get_author_indexes,
    get_bulk_topics,
    get_num_library_topics,
    get_random_topic,
    get_random_topic_source,
    get_top_topic,
    get_topic,
    get_topics_for_book,
    get_topics_for_ref,
    recommend_topics,
    update_authors_place_and_time,
    update_order_of_topic_sources,
    update_topic,
)
from sefaria.history import (
    get_maximal_collapsed_activity,
    record_index_deletion,
    record_version_deletion,
    text_at_revision,
    text_history,
    top_contributors,
)
from sefaria.image_generator import (
    make_img_http_response,
    make_module_fallback_img_http_response,
    make_static_img_http_response,
    normalize_social_image_module,
)
from sefaria.model import *
from sefaria.model.abstract import SluggedAbstractMongoRecord, public_query, show_unreleased_content
from sefaria.model.collection import CollectionSet
from sefaria.model.following import general_follow_recommendations
from sefaria.model.media import get_media_for_ref
from sefaria.model.schema import SheetLibraryNode
from sefaria.model.text import TocSerializationOptions
from sefaria.model.text_request_adapter import TextRequestAdapter
from sefaria.model.trend import site_stats_data, user_stats_data
from sefaria.model.user_profile import UserProfile, UserWrapper, public_user_data, user_link
from sefaria.model.webpage import get_webpages_for_ref
from sefaria.search import get_search_categories
from sefaria.sefaria_tasks_interace.history_change import LinkChange, VersionChange
from sefaria.settings import (
    ALLOWED_HOSTS,
    APP_VERSION,
    CELERY_ENABLED,
    CHATBOT_API_BASE_URL,
    CHATBOT_USE_LOCAL_SCRIPT,
    CHATBOT_USER_ID_SECRET,
    DEBUG,
    DEFAULT_HOST,
    DISABLE_AUTOCOMPLETER,
    NODE_HOST,
    NODE_TIMEOUT,
    STATIC_URL,
    STATICFILES_DIRS,
    USE_NODE,
    USE_VARNISH,
)
from sefaria.sheets import annotate_user_links, get_sheet_anchors_for_ref, get_sheet_for_panel, get_sheets_for_ref
from sefaria.site.site_settings import SITE_SETTINGS
from sefaria.system.cache import django_cache, gen_cache
from sefaria.system.database import db
from sefaria.system.decorators import catch_error_as_json, json_response_decorator, sanitize_get_params
from sefaria.system.exceptions import (
    BookNameError,
    DictionaryEntryNotFoundError,
    InputError,
    NoVersionFoundError,
    PartialRefInputError,
)
from sefaria.utils.calendars import (
    get_all_calendar_items,
    get_keyed_calendar_items,
    get_parasha,
    get_todays_calendar_items,
    parashat_hashavua_and_haftara,
)
from sefaria.utils.chatbot import build_chatbot_user_token
from sefaria.utils.design_system import design_system_preview
from sefaria.utils.domains_and_languages import (
    current_domain_lang,
    get_cookie_domain,
    get_redirect_domain_for_language,
    needs_domain_switch,
)
from sefaria.utils.hebrew import has_hebrew, hebrew_term
from sefaria.utils.user import delete_user_account
from sefaria.utils.util import (
    epoch_time,
    get_redirect_to_help_center,
    get_short_lang,
    is_int,
    short_to_long_lang_code,
    text_preview,
)
from sefaria.utils.views_utils import AASA_EXCLUDED_PATHS, NO_APPLINK_PARAM, add_query_param, safe_next_url

if USE_VARNISH:
    from sefaria.system.varnish.wrapper import invalidate_ref

import structlog

logger = structlog.get_logger(__name__)


class SocialImagePageType(Enum):
    """Kinds of social images supported by /api/img-gen/."""

    REF = "ref"
    STATIC = "static"
    MODULE_FALLBACK = "module_fallback"


class PageTypes:
    """Page type constants for title generation."""

    HOME = "home"
    SHEET = "sheet"
    TOPIC = "topic"
    COLLECTION = "collection"
    COLLECTIONS = "collections"
    TEXT = "text"
    PROFILE = "profile"
    DEFAULT = ""


def get_page_title(base_title, module, page_type=""):
    """
    Generate consistent, module-aware and language-aware page titles with appropriate suffixes.

    Takes a base title and appends a module-specific suffix based on the active module
    and interface language. The title format uses translatable named-string interpolation,
    allowing localization of separators and ordering.

    Args:
        base_title (str): Main title content.
        module (str): Active module identifier (e.g., 'voices', 'library')
        page_type (str, optional): Page type for specialized suffixes. Options include:
                                   'home', 'sheet', 'topic', 'collection', 'collections'

    Returns:
        str: Formatted title string in the pattern "%(title)s | %(suffix)s"

    Examples:
        >>> get_page_title("Topics", module=request.active_module, page_type=PageTypes.DEFAULT)
        "נושאים | ספריית ספריא"  # Hebrew interface

        >>> get_page_title("My Torah Sources", module=request.active_module, page_type=PageTypes.SHEET)
        "My Torah Sources | Voices on Sefaria"  # English interface

    """

    # Page title suffix configuration
    suffixes = {
        PageTypes.HOME: {"voices": "Voices on Sefaria", "library": "Sefaria: a Living Library of Jewish Texts Online"},
        PageTypes.TOPIC: {"voices": "Sheets from Voices on Sefaria", "library": "Texts from the Sefaria Library"},
        PageTypes.COLLECTIONS: {"voices": "Voices on Sefaria"},
        PageTypes.COLLECTION: {"voices": "Voices on Sefaria Collection"},
        "default": {"voices": "Voices on Sefaria", "library": "Sefaria Library"},
    }

    # Special case: Sheet titles need cleaning
    if page_type == PageTypes.SHEET:
        base_title = strip_tags(base_title) if base_title else "Untitled"

    # Get appropriate suffix based on page type
    if page_type not in suffixes:
        page_type = "default"
    suffix = suffixes[page_type][module]

    # Combine base title with suffix using Django's named-string interpolation
    # This allows translators to customize the format, separator, and ordering
    if base_title:
        return _("%(title)s | %(suffix)s") % {"title": base_title, "suffix": suffix}
    return _(suffix)


# File extension to content type mapping for favicon serving
FAVICON_CONTENT_TYPES = {".ico": "image/x-icon", ".png": "image/png", ".svg": "image/svg+xml"}


def render_template(
    request,
    template_name="base.html",
    app_props=None,
    template_context=None,
    content_type=None,
    status=None,
    using=None,
):
    """
    This is a general purpose custom function that serves to render all the templates in the project and provide a central point for all similar processing.
    It can take props that are meant for the Node render of ReaderApp (and will properly combine them with base_props() and serialize
    It also takes care of adding these props to the template context
    If needed (i.e. currently, if props are passed in) it will also attempt to call render_react_component so it doesnt have to be called by the view itself.
    :param request: the request object
    :param template_name: the template name to pass to render (defaults to base.html)
    :param app_props: props to pass to ReaderApp, either via node or the template for client side
    :param template_context: regular template context for the django template
    :param content_type: param from Django's render, if needed
    :param status: param from Django's render, if needed
    :param using: param from Django's render, if needed
    :return:
    """
    app_props = app_props if app_props else {}
    template_context = template_context if template_context else {}
    props = base_props(request)
    props.update(app_props)
    props["remoteConfig"] = remoteConfigCache.get(CLIENT_REMOTE_CONFIG_JSON, {})
    propsJSON = json.dumps(props, ensure_ascii=False)
    template_context["propsJSON"] = propsJSON
    if app_props:  # We are rendering the ReaderApp in Node, otherwise its jsut a Django template view with ReaderApp set to headerMode
        html = render_react_component("ReaderApp", propsJSON, request=request)
        template_context["html"] = html
    else:
        template_context["renderStatic"] = True
    return render(
        request,
        template_name=template_name,
        context=template_context,
        content_type=content_type,
        status=status,
        using=using,
    )


def render_react_component(component, props, request):
    """
    Asks the Node Server to render `component` with `props`.
    `props` may either be JSON (to save reencoding) or a dictionary.
    Returns HTML.
    """
    if not USE_NODE:
        return render_to_string("elements/loading.html", request=request)

    propsJSON = json.dumps(props, ensure_ascii=False) if isinstance(props, dict) else props
    cache_key = "todo"  # zlib.compress(propsJSON)
    url = NODE_HOST + "/" + component + "/" + cache_key

    data = propsJSON.encode("utf-8")
    headers = {"Content-Type": "application/json; charset=utf-8"}
    try:
        req = urllib.request.Request(url, data=data, headers=headers)
        response = urllib.request.urlopen(req, timeout=NODE_TIMEOUT)
        html = response.read().decode("utf-8")
        return html
    except Exception as e:
        # Catch timeouts, however they may come.
        if settings.FAIL_IF_NODE_SSR_UNAVAILABLE:
            # Log full error details before raising so they appear in logs for debugging
            props_dict = json.loads(propsJSON) if isinstance(propsJSON, str) else propsJSON
            logger.exception(
                "Node SSR failed (FAIL_IF_NODE_SSR_UNAVAILABLE=True)",
                component=component,
                url=url,
                error_type=type(e).__name__,
                error_message=str(e),
                initial_path=props_dict.get("initialPath"),
                multi_panel=props_dict.get("multiPanel", True),
                logged_in=props_dict.get("loggedIn", False),
                interface_lang=props_dict.get("interfaceLang"),
            )
            raise e
        if isinstance(e, socket.timeout) or (hasattr(e, "reason") and isinstance(e.reason, socket.timeout)):
            props = json.loads(props) if isinstance(props, str) else props
            logger.warning(
                "Node timeout: {} / {} / {} / {}\n".format(
                    props.get("initialPath"),
                    "MultiPanel" if props.get("multiPanel", True) else "Mobile",
                    "Logged In" if props.get("loggedIn", False) else "Logged Out",
                    props.get("interfaceLang"),
                )
            )
            return render_to_string("elements/loading.html", request=request)
        # If anything else goes wrong with Node, just fall back to client-side rendering
        logger.warning("Node error: Fell back to client-side rendering.")
        return render_to_string("elements/loading.html", request=request)


def chatbot_access_props(request, profile):
    """
    Whether this visitor gets the Library Assistant, and the token it runs with.
    A logged-out visitor gets it without a token; the widget identifies them itself.
    `profile` is the logged-in user's UserProfile, or None when logged out.
    """
    props = {"chatbot_user_token": None, "chatbot_enabled": False}
    if request.user.is_authenticated:
        if library_assistant.is_enabled(profile):
            props["chatbot_user_token"] = build_chatbot_user_token(request.user.id, CHATBOT_USER_ID_SECRET)
            props["chatbot_enabled"] = True
            props["chatbot_hide_launcher"] = library_assistant.is_floating_button_hidden(profile)
        # TEMPORARY (goes with the experiments framework): `in_chatbot_experiment`
        # suppresses the "try the Library Assistant" promo banner for users who have
        # already made a choice about the assistant — whether they are using it or
        # deliberately turned it off.
        if library_assistant.SETTING_KEY in profile.settings or user_has_experiments(request.user):
            props["in_chatbot_experiment"] = True
    elif library_assistant.is_enabled_for_anonymous():
        props["chatbot_enabled"] = True
        props["chatbot_anon_free_answers"] = library_assistant.anonymous_free_answers()
    return props


def requested_chatbot_version(request):
    """The chatbot preview build to use, or None. The query param wins over the session, so the
    first visit with ?chatbot_version= already talks to that build's server (the context processor
    saves it to the session only while the template renders, after these props are built)."""
    chatbot_version = request.GET.get("chatbot_version", "").strip() or request.session.get("chatbot_version")
    return chatbot_version if is_int(chatbot_version) else None


def base_props(request):
    """
    Returns a dictionary of props that all App pages get based on the request
    AND are able to be sent over the wire to the Node SSR server.
    """
    if hasattr(request, "init_shared_cache"):
        logger.warning("Shared cache disappeared while application was running")
        library.init_shared_cache(rebuild=True)

    if request.user.is_authenticated:
        profile = UserProfile(user_obj=request.user)
        active_module = getattr(request, "active_module", LIBRARY_MODULE)
        sheets_only = active_module == VOICES_MODULE
        user_data = {
            "_uid": request.user.id,
            "_email": request.user.email,
            "slug": profile.slug if profile else "",
            "is_moderator": request.user.is_staff,
            # staff site (SHOW_UNRELEASED_CONTENT): moderators see unreleased badges and Release buttons
            "show_unreleased": request.user.is_staff and show_unreleased_content(),
            "is_editor": UserWrapper(user_obj=request.user).has_permission_group("Editors"),
            "is_sustainer": profile.is_sustainer,
            # Decoded here so a missing or unexpected stored value reaches the page as "unknown".
            "donor_status": DonorStatus.from_stored_value(profile.donor_status).value,
            "experiments": profile.experiments,
            "full_name": profile.full_name,
            "profile_pic_url": profile.profile_pic_url,
            "is_history_enabled": profile.settings.get("reading_history", True),
            "currently_learning_prompts": profile.settings.get("currently_learning_prompts", {}),
            "translationLanguagePreference": request.translation_language_preference,
            "versionPrefsByCorpus": request.version_preferences_by_corpus,
            "following": profile.followees.uids,
            "blocking": profile.blockees.uids,
            "calendars": get_todays_calendar_items(**_get_user_calendar_params(request)),
            "notificationCount": profile.unread_notification_count(scope=active_module),
            "notifications": profile.recent_notifications(scope=active_module).client_contents(),
            "saved": {
                "loaded": False,
                "items": profile.get_history(
                    saved=True, secondary=False, serialized=True, annotate=False, sheets_only=sheets_only
                ),
            },  # saved is initially loaded without text annotations so it can quickly immediately mark any texts/sheets as saved, but marks as `loaded: false` so the full annotated data will be requested if the user visits the saved/history page
        }
    else:
        user_data = {
            "_uid": None,
            "_email": "",
            "slug": "",
            "is_moderator": False,
            "show_unreleased": False,
            "is_editor": False,
            "is_sustainer": False,
            "donor_status": DonorStatus.UNKNOWN.value,
            "experiments": False,
            "full_name": "",
            "profile_pic_url": "",
            "is_history_enabled": True,
            "currently_learning_prompts": {},  # logged-out readers' are kept by the client
            "translationLanguagePreference": request.translation_language_preference,
            "versionPrefsByCorpus": request.version_preferences_by_corpus,
            "following": [],
            "blocking": [],
            "calendars": get_todays_calendar_items(**_get_user_calendar_params(request)),
            "notificationCount": 0,
            "notifications": [],
            "saved": {"loaded": False, "items": []},
            "last_place": [],
        }
    user_data.update(
        {
            "activeModule": getattr(request, "active_module", LIBRARY_MODULE),
            "last_cached": library.get_last_cached_time(),
            "multiPanel": not request.user_agent.is_mobile and "mobile" not in request.GET,
            "initialPath": request.get_full_path(),
            "interfaceLang": request.interfaceLang,
            "countryCode": request.country_code,
            # Sent whether or not siddur_personalization is on: the flag gates what is shown.
            "siddurId": siddur_helper.request_choice(request, profile if request.user.is_authenticated else None),
            "siddurBooks": siddur_helper.siddur_books_prop(),
            "domainModules": settings.DOMAIN_MODULES,
            "translation_language_preference_suggestion": request.translation_language_preference_suggestion,
            "initialSettings": {
                "language": getattr(request, "contentLang", "english"),
                "layoutDefault": request.COOKIES.get("layoutDefault", "segmented"),
                "layoutTalmud": request.COOKIES.get("layoutTalmud", "continuous"),
                "layoutTanakh": request.COOKIES.get("layoutTanakh", "segmented"),
                "aliyotTorah": request.COOKIES.get("aliyotTorah", "aliyotOff"),
                "vowels": request.COOKIES.get("vowels", "all"),
                "punctuationTalmud": request.COOKIES.get("punctuationTalmud", "punctuationOn"),
                "biLayout": request.COOKIES.get("biLayout", "stacked"),
                "color": request.COOKIES.get("color", "light"),
                "fontSize": request.COOKIES.get("fontSize", 62.5),
            },
            "numLibraryTopics": get_num_library_topics(),
            "_siteSettings": SITE_SETTINGS,
            "_debug": DEBUG,
            "_debug_mode": request.GET.get("debug_mode", None),
            "appVersion": APP_VERSION,
        }
    )

    chatbot_version = requested_chatbot_version(request)

    # Chatbot props (passed through base_props for ReaderApp)
    chatbot_data = {
        "chatbot_api_base_url": CHATBOT_API_BASE_URL,
        "chatbot_version": chatbot_version,
        # The Library Assistant previews this design-system version too (its design-system-preview attribute).
        "design_system_preview": design_system_preview(request),
        "chatbot_max_input_chars": remoteConfigCache.get(CHATBOT_MAX_INPUT_CHARS, default=10000),
        "chatbot_max_prompts": remoteConfigCache.get(CHATBOT_MAX_PROMPTS, default=100),
        "chatbot_promo_learn_more_urls": remoteConfigCache.get(CHATBOT_PROMO_LEARN_MORE_URLS, default=None),
        "chatbot_promo_maybe_later_json": remoteConfigCache.get(CHATBOT_PROMO_MAYBE_LATER_JSON, default=None),
        "chatbot_origin": f"sefaria-{os.getenv('SENTRY_ENVIRONMENT', 'local')}",
        "chatbot_promo_session_length_seconds": remoteConfigCache.get(
            CHATBOT_PROMO_SESSION_LENGTH_SECONDS, default=30 * 60
        ),
        "show_join_chatbot_banner": remoteConfigCache.get(SHOW_JOIN_CHATBOT_BANNER, default=False),
    }
    chatbot_data.update(chatbot_access_props(request, profile if request.user.is_authenticated else None))
    user_data.update(chatbot_data)
    user_data.update(
        {
            "googleClientId": getattr(settings, "GOOGLE_SSO_CLIENT_ID", ""),
            "appleClientId": getattr(settings, "APPLE_SSO_CLIENT_ID", ""),
            "recaptchaSiteKey": getattr(
                settings, "RECAPTCHA_PUBLIC_KEY", TEST_RECAPTCHA_PUBLIC_KEY if settings.DEBUG else None
            ),
        }
    )
    return user_data


def user_credentials(request):
    if request.user.is_authenticated:
        return {"user_type": "session", "user_id": request.user.id}
    req_key = request.POST.get("apikey", None)
    header_key = request.headers.get("x-api-key", None)  # request.META["HTTP_AUTHORIZATION"]?
    key = req_key if req_key else header_key
    if not key:
        return {
            "user_type": "session",
            "user_id": None,
            "error": "You must be logged in or use an API key to add, edit or delete links.",
        }
    apikey = db.apikeys.find_one({"key": key})
    if not apikey:
        return {"user_type": "API", "user_id": None, "error": "Unrecognized API key."}
    # user = User.objects.get(id=apikey["uid"])
    return {"user_type": "API", "user_id": apikey["uid"]}


def _reader_redirect_versions(request, tref, current_versions, normalized_versions):
    """
    Redirect to a URL with normalized version query params.
    Replaces version params that have a normalized form and removes those that don't match any known version.
    """
    query_params = QueryDict(request.GET.urlencode(), mutable=True)
    for version in current_versions:
        if version in normalized_versions:
            query_params[version] = normalized_versions[version]
        else:
            query_params.pop(version, None)
    return redirect(f"/{tref}/?{query_params.urlencode()}")


def _get_normalized_versions(tref, ven, vhe):
    """
    Normalize version params for a single ref into the canonical 'language|version_title' format.
    Matches each param against known versions by title and/or language, falling back to partial matches
    (language-only or title-only) when an exact match isn't found. Returns None for unmatched params.
    """
    if not ven and not vhe:
        return [None, None]  # saves `version_list()` db query
    versions = Ref(tref).version_list()
    normalized = []
    for version_param, direction in [(ven, "ltr"), (vhe, "rtl")]:
        if not version_param:
            normalized.append(None)
            continue
        if "|" in version_param:
            lang, vtitle = version_param.split("|", 1)
        else:
            lang, vtitle = None, version_param  # Legacy url with only version title
        vtitle = vtitle.replace("_", " ")
        candidates = [v for v in versions if v["direction"] == direction]
        version = (
            next((v for v in candidates if v["versionTitle"] == vtitle and v["languageFamilyName"] == lang), None)
            or next((v for v in candidates if v["languageFamilyName"] == lang), None)
            or next((v for v in candidates if v["versionTitle"] == vtitle), None)
        )
        if version:
            normalized.append(f"{version['languageFamilyName']}|{version['versionTitle'].replace(' ', '_')}")
        else:
            normalized.append(None)
    return normalized


def _get_current_and_normalized_versions(request, tref):
    """
    Extract current version query params (ven/vhe) from the request for each panel and normalize them.
    Normalization resolves legacy or partial version params (e.g. title-only without language) to the
    canonical 'language|version_title' format by matching against known versions in the database.
    Returns two dicts mapping param names to their current and normalized values respectively.
    """
    current_versions, normalized_versions = {}, {}
    tref_mappings = {k[1:]: v for k, v in request.GET.items() if re.match(r"^p\d+$", k)}
    tref_mappings[""] = tref
    tref_mappings = dict(sorted(tref_mappings.items()))
    for panel_num, tref in tref_mappings.items():
        ven = request.GET.get(f"ven{panel_num}")
        vhe = request.GET.get(f"vhe{panel_num}")
        norm_ven, norm_vhe = _get_normalized_versions(tref, ven, vhe)
        current_versions.update({k: v for k, v in [(f"ven{panel_num}", ven), (f"vhe{panel_num}", vhe)] if v})
        normalized_versions.update(
            {k: v for k, v in [(f"ven{panel_num}", norm_ven), (f"vhe{panel_num}", norm_vhe)] if v}
        )
    return current_versions, normalized_versions


@ensure_csrf_cookie
def catchall(request, tref, sheet=None):
    """
    Handle any URL not explicitly covers in urls.py.
    Catches text refs for text content and text titles for text table of contents.
    """
    active_module = getattr(request, "active_module", LIBRARY_MODULE)

    current_versions, normalized_versions = _get_current_and_normalized_versions(request, tref)
    if current_versions != normalized_versions:
        return _reader_redirect_versions(request, tref, current_versions, normalized_versions)

    if sheet is None:
        # Validate ref first
        try:
            oref = Ref.instantiate_ref_with_legacy_parse_fallback(tref)
        except InputError:
            raise Http404

        # If on wrong module, redirect to library module
        if active_module != LIBRARY_MODULE:
            return redirect_to_module(request, f"/{tref}", LIBRARY_MODULE)

        # Normal processing for library module
        uref = oref.url(False)
        if uref and tref != uref:
            return redirect_to_module(request, uref, target_module=None)

        return text_panels(request, ref=tref)
    help_center_redirect = get_redirect_to_help_center(request, tref)
    if help_center_redirect:
        return redirect(help_center_redirect)

    return text_panels(request, ref=tref, sheet=sheet)


def _full_title_tref(tref, lang, version):
    """
    A title can itself contain segments that resemble the legacy
    /<ref>/<lang>/<version> route (e.g. "Book/en/Part"). Return the rejoined
    string if it is exactly a canonical ref, otherwise None.

    This is deliberately strict: the legacy parser and partial matches would
    accept "Genesis.1.1/en/Some_Version" as Ref("Genesis") and drop the
    section and version.
    """
    full_tref = f"{tref}/{lang}/{version}"
    try:
        oref = Ref(full_tref)
    except InputError:
        return None
    return full_tref if oref.url(False) == full_tref else None


@ensure_csrf_cookie
def old_versions_redirect(request, tref, lang, version):
    full_tref = _full_title_tref(tref, lang, version)
    if full_tref:
        return catchall(request, full_tref)

    url = f"/{tref}?v{lang}={version}"
    response = redirect(iri_to_uri(url), permanent=True)
    params = request.GET.urlencode()
    response["Location"] += f"&{params}" if params else ""
    return response


def get_connections_mode(filter):
    # List of sidebar modes that can function inside a URL parameter to open the sidebar in that state.
    sidebarModes = (
        "Sheets",
        "Notes",
        "About",
        "AboutSheet",
        "Navigation",
        "Translations",
        "Translation Open",
        "Version Open",
        "WebPages",
        "extended notes",
        "Topics",
        "Torah Readings",
        "manuscripts",
        "Lexicon",
        "SidebarSearch",
        "Guide",
        "LinkerAdmin",
    )
    if filter[0] in sidebarModes:
        return filter[0], True
    if filter[0].endswith(" ConnectionsList"):
        return "ConnectionsList", False
    if filter[0].startswith("WebPage:"):
        return "WebPagesList", False
    return "TextList", False


def make_panel_dict(oref, primaryVersion, translationVersion, filter, versionFilter, mode, **kwargs):
    """
    Returns a dictionary corresponding to the React panel state,
    additionally setting `text` field with textual content.
    """
    if oref.is_book_level():
        index_details = library.get_index(oref.normal()).contents(with_content_counts=True)
        index_details["relatedTopics"] = get_topics_for_book(oref.normal(), annotate=True)
        if kwargs.get("extended notes", 0):
            currVersions = {"en": translationVersion, "he": primaryVersion}
            panel = {
                "menuOpen": "extended notes",
                "mode": "Menu",
                "bookRef": oref.normal(),
                "indexDetails": index_details,
                "currVersions": currVersions,
            }
        else:
            panel = {
                "menuOpen": "book toc",
                "mode": "Menu",
                "bookRef": oref.normal(),
                "indexDetails": index_details,
                "versions": oref.version_list(),
            }
    else:
        section_ref = oref.first_available_section_ref()
        oref = section_ref if section_ref else oref
        panel = {
            "mode": mode,
            "ref": oref.normal(),
            "refs": [oref.normal()] if not oref.is_spanning() else [r.normal() for r in oref.split_spanning_ref()],
            "currVersions": {"en": translationVersion, "he": primaryVersion},
            "filter": filter,
            "versionFilter": versionFilter,
        }
        if filter is not None:
            panel["highlightedRefs"] = kwargs.get("highlightedRefs")
            panel["showHighlight"] = kwargs.get("showHighlight")
            if len(filter):
                panel["connectionsMode"], delete_filter = get_connections_mode(filter)
                if panel["connectionsMode"] == "ConnectionsList":
                    panel["filter"] = [x.replace(" ConnectionsList", "") for x in panel["filter"]]
                    if len(panel["filter"]) == 1:
                        panel["connectionsCategory"] = panel["filter"][0]
                if panel["connectionsMode"] == "WebPagesList":
                    panel["webPagesFilter"] = [x.replace("WebPage:", "") for x in panel["filter"]][0]
                if delete_filter:
                    del panel["filter"]
        settings_override = {}
        panelDisplayLanguage = (
            kwargs.get("connectionsPanelDisplayLanguage")
            if mode == "Connections"
            else kwargs.get("panelDisplayLanguage")
        )
        aliyotOverride = kwargs.get("aliyotOverride")
        panel["selectedWords"] = kwargs.get("selectedWords")
        panel["sidebarSearchQuery"] = kwargs.get("sidebarSearchQuery")
        panel["selectedNamedEntity"] = kwargs.get("selectedNamedEntity")
        panel["selectedNamedEntityText"] = kwargs.get("selectedNamedEntityText")
        if panelDisplayLanguage:
            settings_override.update({"language": short_to_long_lang_code(panelDisplayLanguage)})
        if aliyotOverride:
            settings_override.update({"aliyotTorah": aliyotOverride})
        if settings_override:
            panel["settings"] = settings_override
        if mode != "Connections" and oref is not None:
            primary_params = [primaryVersion["languageFamilyName"], primaryVersion["versionTitle"]]
            primary_params[0] = primary_params[0] or "primary"
            translation_params = [translationVersion["languageFamilyName"], translationVersion["versionTitle"]]
            translation_params[0] = translation_params[0] or "translation"
            text_adapter = TextRequestAdapter(
                oref.section_ref(), [primary_params, translation_params], return_format="wrap_all_entities"
            )
            text = text_adapter.get_versions_for_query()
            # text['ref'] = oref.normal()
            # now we we should add the he and text attributes
            if len(text["versions"]) == 2:
                if text["versions"][0]["isPrimary"] and not text["versions"][1]["isSource"]:
                    text["he"], text["text"] = text["versions"][0]["text"], text["versions"][1]["text"]
                else:
                    text["he"], text["text"] = text["versions"][1]["text"], text["versions"][0]["text"]
            elif len(text["versions"]) == 1:
                if primary_params == translation_params:
                    text["he"] = text["text"] = text["versions"][0]["text"]
                elif [
                    text["versions"][0]["languageFamilyName"],
                    text["versions"][0]["versionTitle"],
                ] == translation_params:
                    text["text"], text["he"] = text["versions"][0]["text"], []
                else:
                    text["he"], text["text"] = text["versions"][0]["text"], []

            text["updateFromAPI"] = True
            panel["text"] = text

            if oref.index.categories == ["Tanakh", "Torah"]:
                panel["indexDetails"] = oref.index.contents()  # Included for Torah Parashah titles rendered in text

            if (
                oref.is_segment_level() or oref.is_range()
            ):  # we don't want to highlight "Genesis 3" but we do want "Genesis 3:4" and "Genesis 3-5"
                panel["highlightedRefs"] = [subref.normal() for subref in oref.range_list()]

    return panel


def make_search_panel_dict(get_dict, i, **kwargs):
    search_params = get_search_params(get_dict, i)
    # TODO hard to pass search params related to textSearchState and sheetSearchState as those are JS objects
    # TODO this is not such a pressing issue though
    panel = {
        "menuOpen": "search",
        "searchQuery": search_params["query"],
        "searchType": search_params["tab"],
        "tab": search_params["search_tab"],
        "searchDisableAutocorrect": search_params["disable_autocorrect"],
    }
    panelDisplayLanguage = kwargs.get("panelDisplayLanguage")
    if panelDisplayLanguage:
        panel["settings"] = {"language": short_to_long_lang_code(panelDisplayLanguage)}

    return panel


def make_sheet_panel_dict(sheet_id, filter, **kwargs):
    # Django 6.0: path('sheets/<int:sheet_id>') passes an int; coerce so the "." substring check below is safe.
    sheet_id = str(sheet_id)
    highlighted_node = None
    if "." in sheet_id:
        highlighted_node = int(sheet_id.split(".")[1])
        sheet_id = int(sheet_id.split(".")[0])
    else:
        sheet_id = int(sheet_id)

    db.sheets.update_one({"id": sheet_id}, {"$inc": {"views": 1}})
    sheet = get_sheet_for_panel(sheet_id)
    if "error" in sheet and sheet["error"] != "Sheet updated.":
        raise Http404
    sheet["ownerProfileUrl"] = public_user_data(sheet["owner"])["profileUrl"]

    if "assigner_id" in sheet:
        asignerData = public_user_data(sheet["assigner_id"])
        sheet["assignerName"] = asignerData["name"]
        sheet["assignerProfileUrl"] = asignerData["profileUrl"]
    if "viaOwner" in sheet:
        viaOwnerData = public_user_data(sheet["viaOwner"])
        sheet["viaOwnerName"] = viaOwnerData["name"]
        sheet["viaOwnerProfileUrl"] = viaOwnerData["profileUrl"]

    sheet["sources"] = annotate_user_links(sheet["sources"])
    panel = {"sheetID": sheet_id, "mode": "Sheet", "sheet": sheet, "highlightedNode": highlighted_node}

    ref = None
    if highlighted_node:
        ref = next(
            (
                element["ref"]
                for element in sheet["sources"]
                if element.get("ref") and element["node"] == int(highlighted_node)
            ),
            "Sheet " + str(sheet_id) + "." + str(highlighted_node),
        )

    panelDisplayLanguage = kwargs.get("panelDisplayLanguage")
    if panelDisplayLanguage:
        panel["settings"] = {"language": short_to_long_lang_code(panelDisplayLanguage)}

    referer = kwargs.get("referer")
    if referer == "/sheets/new":
        panel["sheet"]["editor"] = True

    panels = []
    panels.append(panel)

    if filter is not None and ref is not None:
        panels += [make_panel_dict(Ref(ref), None, None, filter, None, "Connections", **kwargs)]
        return panels
    return panels


def make_panel_dicts(oref, primaryVersion, translationVersion, filter, versionFilter, multi_panel, **kwargs):
    """
    Returns an array of panel dictionaries.
    Depending on whether `multi_panel` is True, connections set in `filter` are displayed in either 1 or 2 panels.
    """
    panels = []
    # filter may have value [], meaning "all".  Therefore we test filter with "is not None".
    if filter is not None and multi_panel:
        panels += [make_panel_dict(oref, primaryVersion, translationVersion, filter, versionFilter, "Text", **kwargs)]
        panels += [
            make_panel_dict(oref, primaryVersion, translationVersion, filter, versionFilter, "Connections", **kwargs)
        ]
    elif filter is not None and not multi_panel:
        panels += [
            make_panel_dict(
                oref, primaryVersion, translationVersion, filter, versionFilter, "TextAndConnections", **kwargs
            )
        ]
    else:
        panels += [make_panel_dict(oref, primaryVersion, translationVersion, filter, versionFilter, "Text", **kwargs)]

    return panels


def _extract_version_params(request, key):
    params = request.GET.get(key, "|")
    params = params.replace("_", " ")
    languageFamilyName, versionTitle = params.split("|")
    return {"languageFamilyName": languageFamilyName, "versionTitle": versionTitle}


def _extract_version_title_param(request, key: str) -> str | None:
    """
    Accept both the current ReaderApp URL shape, languageFamilyName|versionTitle,
    and older links that pass only the version title.
    """
    params = request.GET.get(key)
    if not params:
        return None
    params = params.replace("_", " ")
    if "|" in params:
        _, version_title = params.split("|", 1)
        return version_title or None
    return params


@lru_cache(maxsize=512)
def _classify_social_image_path(tref: str, module: str) -> SocialImagePageType:
    """
    Decide what kind of image /api/img-gen/ should return for this path.

    The image API receives one free-form path string. It may be a text ref
    like "Genesis.1.1", a normal static page like "jobs", or a module page
    like "topics/shabbat". We classify the string with Django routing before
    trying Ref(...), so non-text pages do not accidentally become broken ref
    images.
    """
    # Cache common paths to avoid repeating Django route resolution for every
    # social image request.
    if not tref:
        # /api/img-gen/ with no path is valid. It means "give me the default
        # fallback image for the current host/module."
        return SocialImagePageType.MODULE_FALLBACK

    path = f"/{tref.lstrip('/')}"
    try:
        # The same path can mean different things on different Sefaria modules.
        # Resolve against the module's own URLconf (defined in sefaria/hosts.py)
        # so that /topics, /sheets, etc. are classified the same way Django
        # would classify them for that host. get_host() looks up the host
        # definition by module name — 'library' or 'voices' — and .urlconf
        # gives the dotted path of the URLconf it uses (e.g. sefaria.urls_library).
        match = resolve(path, urlconf=get_host(module).urlconf)
    except Resolver404:
        # Unknown paths get the module fallback instead of raising an error.
        # This keeps Open Graph images available even when a page cannot be
        # represented by a custom image.
        return SocialImagePageType.MODULE_FALLBACK

    if match.func is serve_static:
        # Static pages are shared between modules and should use the simple
        # Sefaria fallback image, not Library or Voices module branding.
        return SocialImagePageType.STATIC

    if module == LIBRARY_MODULE and match.func == catchall:
        # Only the Library module should generate text-ref images. A ref-like
        # string on Voices should stay module-branded because Voices pages are
        # not currently supported by the text image generator.
        return SocialImagePageType.REF

    # Topics, sheets, and other module pages do not have custom image builders
    # yet, so they use the module fallback image.
    return SocialImagePageType.MODULE_FALLBACK


# Highest `pN` param text_panels reads. The client shows one panel per 360px of window width
# (ReaderApp.MIN_PANEL_WIDTH), so 10 covers screens up to about 3600px.
MAX_PANEL_PARAM = 10


@sanitize_get_params
def text_panels(request, ref, version=None, lang=None, sheet=None):
    """
    Handles views of ReaderApp that involve texts, connections, and text table of contents in panels.
    """
    if sheet is None:
        try:
            primary_ref = oref = Ref(ref)
            if primary_ref.book == "Sheet":
                sheet = True
                ref = ".".join(map(str, primary_ref.sections))
        except InputError:
            raise Http404

    panels = []
    multi_panel = not request.user_agent.is_mobile and "mobile" not in request.GET
    # Handle first panel which has a different signature in params
    primaryVersion = _extract_version_params(request, "vhe")
    translationVersion = _extract_version_params(request, "ven")

    filter = request.GET.get("with")
    if request.active_module == VOICES_MODULE:
        filter = None  # remove side panel from legacy voices urls
    elif filter == "all":
        filter = []
    elif filter:
        filter = filter.replace("_", " ").split("+")

    noindex = False

    if sheet is None:
        versionFilter = [request.GET.get("vside").replace("_", " ")] if request.GET.get("vside") else []
        kwargs = {
            "panelDisplayLanguage": request.GET.get("lang", request.contentLang),
            "extended notes": int(request.GET.get("notes", 0)),
            "translationLanguagePreference": request.translation_language_preference,
        }
        if filter is not None:
            lang1 = kwargs["panelDisplayLanguage"]
            lang2 = request.GET.get("lang2", None)
            if lang2:
                kwargs["connectionsPanelDisplayLanguage"] = (
                    lang2 if lang2 in ["en", "he"] else lang1 if lang1 in ["en", "he"] else request.interfaceLang[0:2]
                )
            kwargs["highlightedRefs"] = [oref.normal()]
            kwargs["showHighlight"] = True
        if request.GET.get("aliyot", None):
            kwargs["aliyotOverride"] = "aliyotOn" if int(request.GET.get("aliyot")) == 1 else "aliyotOff"
        kwargs["selectedWords"] = request.GET.get("lookup", None)
        kwargs["sidebarSearchQuery"] = request.GET.get("sbsq", None)
        kwargs["selectedNamedEntity"] = request.GET.get("namedEntity", None)
        kwargs["selectedNamedEntityText"] = request.GET.get("namedEntityText", None)
        panels += make_panel_dicts(
            oref, primaryVersion, translationVersion, filter, versionFilter, multi_panel, **kwargs
        )

    elif sheet is True:
        panels += make_sheet_panel_dict(
            ref, filter, panelDisplayLanguage=request.GET.get("lang", request.contentLang), referer=request.path
        )

    # Handle any panels after 1 which are identified with params like `p2`, `v2`, `l2`.
    # Stop after MAX_PANEL_PARAM: each panel loads a whole section, and a URL could otherwise ask for any number.
    i = 2
    while i <= MAX_PANEL_PARAM:
        ref = request.GET.get(f"p{i}")

        if not ref:
            break
        if ref == "search":
            panelDisplayLanguage = request.GET.get(f"lang{i}", request.contentLang)
            panels += [make_search_panel_dict(request.GET, i, panelDisplayLanguage=panelDisplayLanguage)]
        else:
            try:
                oref = Ref(ref)
            except InputError:
                i += 1
                continue  # Stop processing all panels?
                # raise Http404

            versionEn = _extract_version_params(request, f"ven{i}")
            versionHe = _extract_version_params(request, f"vhe{i}")
            versionEn, versionHe = override_version_with_preference(oref, request, versionEn, versionHe)
            filter = request.GET.get(f"w{i}").replace("_", " ").split("+") if request.GET.get(f"w{i}") else None
            filter = [] if filter == ["all"] else filter
            versionFilter = [request.GET.get("vside").replace("_", " ")] if request.GET.get("vside") else []
            kwargs = {
                "panelDisplayLanguage": request.GET.get(f"lang{i}", request.contentLang),
                "extended notes": int(request.GET.get(f"notes{i}", 0)),
                "translationLanguagePreference": request.translation_language_preference,
            }
            if request.GET.get(f"aliyot{i}", None):
                kwargs["aliyotOverride"] = "aliyotOn" if int(request.GET.get(f"aliyot{i}")) == 1 else "aliyotOff"
            kwargs["selectedWords"] = request.GET.get(f"lookup{i}", None)
            kwargs["sidebarSearchQuery"] = request.GET.get(f"sbsq{i}", None)
            kwargs["selectedNamedEntity"] = request.GET.get(f"namedEntity{i}", None)
            kwargs["selectedNamedEntityText"] = request.GET.get(f"namedEntityText{i}", None)
            if (
                versionEn["versionTitle"]
                and not Version().load({"versionTitle": versionEn["versionTitle"], "language": "en"})
            ) or (
                versionHe["versionTitle"]
                and not Version().load({"versionTitle": versionHe["versionTitle"], "language": "he"})
            ):
                i += 1
                continue  # Stop processing all panels?
                # raise Http404

            panels += make_panel_dicts(oref, versionHe, versionEn, filter, versionFilter, multi_panel, **kwargs)
        i += 1

    props = {
        "headerMode": False,
        "initialPanels": panels,
        "initialTab": request.GET.get("tab", None),
        "initialPanelCap": len(panels),
        "initialQuery": None,
        "initialNavigationCategories": None,
        "initialNavigationTopicCategory": None,
        "initialNavigationTopicTitle": None,
    }
    if sheet is None:
        ref_text = primary_ref.he_normal() if request.interfaceLang == "hebrew" else primary_ref.normal()
        title = get_page_title(ref_text, module=request.active_module, page_type=PageTypes.TEXT)
        breadcrumb = ld_cat_crumbs(request, oref=primary_ref)

        if primary_ref.is_book_level():
            if request.interfaceLang == "hebrew":
                desc = getattr(primary_ref.index, "heDesc", "")
                book = primary_ref.he_normal()
            else:
                desc = getattr(primary_ref.index, "enDesc", "")
                book = primary_ref.normal()
            read = _("Read the text of %(book)s online with commentaries and connections.") % {"book": book}
            desc = desc + " " + read if desc else read

        else:
            segmentIndex = primary_ref.sections[-1] - 1 if primary_ref.is_segment_level() else 0
            try:
                enText = _reduce_ranged_ref_text_to_first_section(panels[0]["text"].get("text", []))
                heText = _reduce_ranged_ref_text_to_first_section(panels[0]["text"].get("he", []))
                enDesc = (
                    enText[segmentIndex] if segmentIndex < len(enText) else ""
                )  # get english text for section if it exists
                heDesc = (
                    heText[segmentIndex] if segmentIndex < len(heText) else ""
                )  # get hebrew text for section if it exists
                if request.interfaceLang == "hebrew":
                    desc = heDesc or enDesc  # if no hebrew, fall back on hebrew
                else:
                    desc = enDesc or heDesc  # if no english, fall back on hebrew

                desc = _meta_desc_from_segment(desc)

            except (IndexError, KeyError):
                desc = _("Explore 3,000 years of Jewish texts in Hebrew and English translation.")

    else:
        sheet = panels[0].get("sheet", {})
        sheet["title"] = unescape(sheet["title"])
        title = get_page_title(sheet["title"], module=request.active_module, page_type=PageTypes.SHEET)
        breadcrumb = sheet_crumbs(request, sheet)
        desc = unescape(sheet.get("summary", _("A source sheet created with Sefaria's Source Sheet Builder")))
        noindex = sheet.get("noindex", False) or sheet["status"] != "public"

    if len(panels) > 0 and panels[0].get("refs") == [] and panels[0].get("mode") == "Text":
        logger.debug(f"Mangled panel state: {panels}", stack_info=True)
    return render_template(
        request,
        "base.html",
        props,
        {
            "title": title,
            "desc": desc,
            "canonical_url": canonical_url(request),
            "ldBreadcrumbs": breadcrumb,
            "noindex": noindex,
        },
    )


def _meta_desc_from_segment(segment_html):
    """
    Returns a segment's text as a page description of about 160 characters, ending on a whole word.
    bleach returns HTML (`&` becomes `&amp;`), so unescape it before cutting, to avoid cutting an entity in half.
    The result is escaped and marked safe, so the template neither strips `&lt;word&gt;` as a tag nor escapes it again.
    """
    text = unescape(bleach.clean(segment_html, strip=True, tags=()))
    return escape(text[:160].rsplit(" ", 1)[0] + "...")


def _reduce_ranged_ref_text_to_first_section(text_list):
    """
    given jagged-array-like list, return only first section
    :param text_list: list
    :return: returns list of text representing first section
    """
    if len(text_list) == 0:
        return text_list
    while not isinstance(text_list[0], str):
        text_list = text_list[0]
    return text_list


@sanitize_get_params
def texts_category_list(request, cats=None):
    """
    List of texts in a category.
    """
    if "Tanach" in cats:
        cats = cats.replace("Tanach", "Tanakh")
        return redirect("/texts/%s" % cats)

    if cats == "recent":
        title = get_page_title("Recently Viewed", module=request.active_module)
        desc = _("Texts that you've recently viewed on Sefaria.")
    else:
        cats = cats.split("/")
        tocObject = library.get_toc_tree().lookup(cats)
        if len(cats) == 0 or tocObject is None:
            return texts_list(request)
        cat_string = (
            ", ".join(cats) if request.interfaceLang == "english" else ", ".join([hebrew_term(cat) for cat in cats])
        )
        catDesc = (
            getattr(tocObject, "enDesc", "") if request.interfaceLang == "english" else getattr(tocObject, "heDesc", "")
        )
        catShortDesc = (
            getattr(tocObject, "enShortDesc", "")
            if request.interfaceLang == "english"
            else getattr(tocObject, "heShortDesc", "")
        )
        catDefaultDesc = _("Read %(categories)s texts online with commentaries and connections.") % {
            "categories": cat_string
        }
        title = get_page_title(cat_string, module=request.active_module)
        desc = catDesc if len(catDesc) else catShortDesc if len(catShortDesc) else catDefaultDesc

    props = {
        "initialMenu": "navigation",
        "initialNavigationCategories": cats,
    }
    return render_template(
        request,
        "base.html",
        props,
        {
            "title": title,
            "desc": desc,
            "canonical_url": canonical_url(request),
            "ldBreadcrumbs": ld_cat_crumbs(request, cats),
        },
    )


@sanitize_get_params
def topics_category_page(request, topicCategory=None):
    """
    List of topics in a category.
    """
    topic_obj = Topic.init(topicCategory)
    if not topic_obj:
        raise Http404
    props = {
        "initialMenu": "topics",
        "initialNavigationTopicCategory": topicCategory,
        "initialNavigationTopicTitle": {
            "en": topic_obj.get_primary_title("en"),
            "he": topic_obj.get_primary_title("he"),
        },
    }

    short_lang = get_short_lang(request.interfaceLang)
    title = get_page_title(
        topic_obj.get_primary_title(short_lang), module=request.active_module, page_type=PageTypes.TOPIC
    )
    desc = _(
        "Jewish texts and source sheets about %(topic)s from Torah, Talmud and other sources in Sefaria's library."
    ) % {"topic": topic_obj.get_primary_title(short_lang)}

    return render_template(
        request,
        "base.html",
        props,
        {
            "title": title,
            "desc": desc,
        },
    )


def all_topics_page(request, letter):
    """
    Page listing all topics alphabetically.
    """
    props = {
        "initialMenu": "allTopics",
        "initialNavigationTopicLetter": letter,
    }
    return render_template(
        request,
        "base.html",
        props,
        {
            "title": get_page_title("Explore Jewish Texts by Topic", module=request.active_module),
            "desc": _(
                "Explore Jewish texts related to traditional and contemporary topics, coming from Torah, Talmud, and more."
            ),
        },
    )


def get_search_params(get_dict, i=None):
    def get_param(param, i=None):
        return "{}{}".format(param, "" if i is None else i)

    def get_filters(prefix, filter_type):
        return (
            [urllib.parse.unquote(f) for f in get_dict.get(get_param(prefix + filter_type + "Filters", i)).split("|")]
            if get_dict.get(get_param(prefix + filter_type + "Filters", i), "")
            else []
        )

    sheet_filters_types = ("collections", "topics_en", "topics_he")
    filters = []
    agg_types = []
    sort = None
    field = None
    if get_dict.get("tab") == "text":
        filters = get_filters("t", "path")
        sort = get_dict.get(get_param("tsort", i), None)
        agg_types = ["path" for _ in filters]  # text search always filters on the "path" field
        field = (
            ("naive_lemmatizer" if get_dict.get(get_param("tvar", i)) == "1" else "exact")
            if get_dict.get(get_param("tvar", i))
            else ""
        )
    else:
        for filter_type in sheet_filters_types:
            filters += get_filters("s", filter_type)
            agg_types += [filter_type] * len(filters)
        sort = get_dict.get(get_param("ssort", i), None)

    return {
        "query": urllib.parse.unquote(get_dict.get(get_param("q", i), "")),
        "tab": urllib.parse.unquote(get_dict.get(get_param("tab", i), "text")),
        # `tab` is the text/sheet search type; `search_tab` is the active results tab
        # on the search page (sources/books/authors/topics).
        "search_tab": urllib.parse.unquote(get_dict.get(get_param("search_tab", i), "")) or None,
        # Set by "Search instead for <query>": search `query` exactly as typed.
        "disable_autocorrect": get_dict.get(get_param("disable_autocorrect", i)) == "1",
        "field": field,
        "sort": sort,
        "filters": filters,
        "filterAggTypes": agg_types,
    }


def get_version_preferences_from_dict(oref, version_preferences_by_corpus):
    corpus = oref.index.get_primary_corpus()
    vpref_dict = version_preferences_by_corpus.get(corpus, None)
    if vpref_dict is None:
        return None
    return vpref_dict


def override_version_with_preference(oref, request, versionEn, versionHe):
    vpref_dict = get_version_preferences_from_dict(oref, request.version_preferences_by_corpus)
    if vpref_dict is None:
        return versionEn, versionHe
    for lang, vtitle in vpref_dict.items():
        if Version().load({"versionTitle": vtitle, "language": lang, "title": oref.index.title}):
            # vpref exists and the version exists for this text
            if lang == "en" and not versionEn:
                versionEn["versionTitle"] = vtitle
            elif lang == "he" and not versionHe:
                versionHe["versionTitle"] = vtitle
    return versionEn, versionHe


@ensure_csrf_cookie
@sanitize_get_params
def search(request):
    """
    Search or Search Results page.
    """
    search_params = get_search_params(request.GET)

    props = {
        "initialMenu": "search",
        "initialQuery": search_params["query"],
        "initialSearchTab": search_params["search_tab"],
        "initialSearchDisableAutocorrect": search_params["disable_autocorrect"],
        "initialSearchFilters": search_params["filters"],
        "initialSearchFilterAggTypes": search_params["filterAggTypes"],
        "initialSearchField": search_params["field"],
        "initialSearchSortType": search_params["sort"],
    }
    search_title = (search_params["query"] + " | Search") if search_params["query"] else "Search"
    return render_template(
        request,
        "base.html",
        props,
        {
            "title": get_page_title(search_title, module=request.active_module),
            "desc": _("Search 3,000 years of Jewish texts in Hebrew and English translation."),
            "noindex": True,
        },
    )


@ensure_csrf_cookie
def public_collections(request):
    props = base_props(request)
    props.update({"collectionListing": CollectionSet.get_collection_listing(request.user.id)})
    title = get_page_title("", request.active_module, page_type=PageTypes.COLLECTIONS)
    return menu_page(request, props, "collectionsPublic", title=title)


@login_required
def my_notes_redirect(request):
    return redirect("/my/profile?tab=notes")


def topic_page_redirect(request, tag):
    """
    Redirect legacy URLs to topics pages.
    """
    return redirect(f"/topics/{tag}", permanent=True)


def sheets_pages_redirect(request, type=None):
    """
    Redirects old sheet pages URLs
    """
    if type == "public":
        return redirect("/sheets", permanent=True)

    if type == "private":
        return redirect("/my/profile", permanent=True)


def topics_redirect(request):
    """
    Redirect legacy URLs (sheet tags page) to topics
    """
    return redirect("/topics", permanent=True)


def sheets_redirect_to_getstarted(request):
    """
    Redirect /sheets/ to /getstarted/
    """
    return redirect("/getstarted/", permanent=True)


@ensure_csrf_cookie
@sanitize_get_params
def collection_page(request, slug):
    """
    Main page for collection named by `slug`
    """
    collection = Collection().load({"$or": [{"slug": slug}, {"privateSlug": slug}]})
    if not collection:
        raise Http404
    if slug != collection.slug:
        # Support URLs using previous set private slug
        return redirect(f"/collections/{collection.slug}")

    authenticated = request.user.is_authenticated and collection.is_member(request.user.id)

    props = base_props(request)
    props.update(
        {
            "initialMenu": "collection",
            "initialCollectionName": collection.name,
            "initialCollectionSlug": collection.slug,
            "initialCollectionTag": request.GET.get("tag", None),
            "initialTab": request.GET.get("tab", None),
        }
    )

    props["collectionData"] = collection.contents(with_content=True, authenticated=authenticated)
    del props["collectionData"]["lastModified"]

    return render_template(
        request,
        "base.html",
        props,
        {
            "title": get_page_title(collection.name, module=request.active_module, page_type=PageTypes.COLLECTION),
            "desc": props["collectionData"].get("description", ""),
            "noindex": not getattr(collection, "listed", False),
        },
    )


@login_required
def edit_collection_page(request, slug=None):
    if slug:
        collection = Collection().load({"slug": slug})
        if not collection:
            raise Http404
        collectionData = collection.contents()
        del collectionData["lastModified"]
    else:
        collectionData = None

    props = base_props(request)
    props.update(
        {
            "initialMenu": "editCollection",
            "initialCollectionData": collectionData,
        }
    )

    edit_title = "Edit Collection" if collectionData else "Create Collection"
    return render_template(
        request,
        "base.html",
        props,
        {
            "title": get_page_title(edit_title, module=request.active_module),
            "desc": "Edit your collection settings and details",
            "noindex": True,
        },
    )


def groups_redirect(request, group=None):
    """
    Redirect legacy groups URLs to collections.
    """
    if not group:
        return redirect("/collections")
    collection = Collection().load({"name": group.replace("-", " ")})
    if not collection:
        raise Http404

    param = "?tag={}".format(request.GET["tag"]) if "tag" in request.GET else ""
    url = f"/collections/{collection.slug}{param}"
    return redirect(url)


@sanitize_get_params
def translations_page(request, slug):
    """
    Main page for translations
    """
    title_dictionary = {
        "ar": {
            "name": "Arabic",
            "nativeName": "عربى",
            "title": "نصوص يهودية بالعربية",
            "desc": "أكبر مكتبة مجانية للنصوص اليهودية المتاحة للقراءة عبر الإنترنت باللغات العبرية والعربية والإنجليزية بما في ذلك التوراة والتناخ والتلمود والميشناه والمدراش والتعليقات والمزيد.",
        },
        "de": {
            "name": "German",
            "nativeName": "Deutsch",
            "title": "Jüdische Texte in Deutscher Sprache",
            "desc": "Die größte kostenlose Bibliothek jüdischer Texte, die online auf Hebräisch, Deutsch und Englisch gelesen werden kann, einschließlich Tora, Tanach, Talmud, Mischna, Midrasch, Kommentare und mehr.",
        },
        "en": {
            "name": "English",
            "nativeName": "English",
            "title": "Jewish Texts in English",
            "desc": "The largest free library of Jewish texts available to read online in Hebrew and English including Torah, Tanakh, Talmud, Mishnah, Midrash, commentaries and more.",
        },
        "eo": {
            "name": "Esperanto",
            "nativeName": "Esperanto",
            "title": "Judaj Tekstoj en Esperanto",
            "desc": "La plej granda senpaga biblioteko de judaj tekstoj legebla interrete en la hebrea, Esperanto kaj la angla inkluzive de Torao, Tanaĥo, Talmudo, Miŝnao, Midraŝo, komentaĵoj kaj pli.",
        },
        "es": {
            "name": "Spanish",
            "nativeName": "Español",
            "title": "Textos Judíos en Español",
            "desc": "La biblioteca gratuita más grande de textos judíos disponibles para leer en línea en hebreo, español e inglés, incluyendo Torá, Tanaj, Talmud, Mishná, Midrash, comentarios y más.",
        },
        "fa": {
            "name": "Persian",
            "nativeName": "فارسی",
            "title": "متون یهودی به زبان فارسی",
            "desc": "بزرگترین کتابخانه رایگان متون یهودی در دسترس برای خواندن آنلاین به زبان های عبری، فارسی و انگلیسی از جمله تورات، تناخ، تلمود، میشنا، میدراش، تفسیرها و غیره.",
        },
        "fi": {
            "name": "Finnish",
            "nativeName": "suomen kieli",
            "title": "Juutalaiset tekstit suomeksi",
            "desc": "Suurin ilmainen kirjasto juutalaisia tekstejä luettavaksi verkossa hepreaksi, suomeksi ja englanniksi, mukaan lukien Toora, Tanakh, Talmud, Mishna, Midrash, kommentit ja paljon muuta.",
        },
        "fr": {
            "name": "French",
            "nativeName": "Français",
            "title": "Textes juifs en français",
            "desc": "La plus grande bibliothèque gratuite de textes juifs disponibles à lire en ligne en hébreu, français et anglais, y compris Torah, Tanakh, Talmud, Mishnah, Midrash, commentaires et plus encore.",
        },
        "he": {
            "name": "Hebrew",
            "nativeName": "עברית",
            "title": "ספריה בעברית",
            "desc": "הספרייה החינמית הגדולה ביותר של טקסטים יהודיים הזמינים לקריאה מקוונת בעברית ובאנגלית, לרבות תורה, תנח, תלמוד, משנה, מדרש, פירושים ועוד.",
        },
        "it": {
            "name": "Italian",
            "nativeName": "Italiano",
            "title": "Testi ebraici in italiano",
            "desc": "La più grande libreria gratuita di testi ebraici disponibile per la lettura online in ebraico, italiano e inglese, inclusi Torah, Tanakh, Talmud, Mishnah, Midrash, commenti e altro ancora.",
        },
        # "lad": {"name": "Ladino", "nativeName": "Judeo-español"},
        "pl": {
            "name": "Polish",
            "nativeName": "Polski",
            "title": "Teksty żydowskie w języku polskim",
            "desc": "Największa bezpłatna biblioteka tekstów żydowskich dostępna do czytania online w języku hebrajskim, polskim i angielskim, w tym Tora, Tanach, Talmud, Miszna, Midrasz, komentarze i wiele innych.",
        },
        "pt": {
            "name": "Portuguese",
            "nativeName": "Português",
            "title": "Textos judaicos em portugues",
            "desc": "A maior biblioteca gratuita de textos judaicos disponível para leitura online em hebraico, português e inglês, incluindo Torá, Tanakh, Talmud, Mishnah, Midrash, comentários e muito mais.",
        },
        "ru": {
            "name": "Russian",
            "nativeName": "Pусский",
            "title": "Еврейские тексты на русском языке",
            "desc": "Самая большая бесплатная библиотека еврейских текстов, доступных для чтения онлайн на иврите, русском и английском языках, включая Тору, Танах, Талмуд, Мишну, Мидраш, комментарии и многое другое.",
        },
        "yi": {
            "name": "Yiddish",
            "nativeName": "יידיש",
            "title": "יידישע טעקסטן אויף יידיש",
            "desc": "די גרעסטע פרייע ביבליאָטעק פון יידישע טעקסטן צו לייענען אָנליין אין לשון קדוש ,יידיש און ענגליש. תורה, תנך, תלמוד, משנה, מדרש, פירושים און אזוי אנדערע.",
        },
    }
    if slug not in title_dictionary:
        raise Http404
    props = base_props(request)
    props.update(
        {
            "initialMenu": "translationsPage",
            "initialTranslationsSlug": slug,
        }
    )
    return render_template(
        request,
        "base.html",
        props,
        {
            "title": title_dictionary[slug]["title"]
            if "title" in title_dictionary[slug]
            else "Jewish Texts in " + title_dictionary[slug]["name"]
            if slug in title_dictionary
            else "Jewish Texts in" + " " + slug,
            "desc": title_dictionary[slug]["desc"]
            if "desc" in title_dictionary[slug]
            else "The largest free library of Jewish texts available to read online in Hebrew, "
            + title_dictionary[slug]["name"]
            + ", and English including Torah, Tanakh, Talmud, Mishnah, Midrash, commentaries and more.",
            "noindex": False,
        },
    )


@sanitize_get_params
def menu_page(request, props=None, page="", title="", desc=""):
    """
    View for any App page that can described with the `menuOpen` param in React
    """
    # Here we call props.update() and not a new dict because props are passed in from higher functions
    props = props if props else {}
    props.update(
        {
            "initialMenu": page,
        }
    )
    return render_template(
        request,
        "base.html",
        props,
        {
            "title": title,
            "desc": desc,
            "canonical_url": canonical_url(request),
            "page": page,
        },
    )


def _get_user_calendar_params(request):
    if request.user.is_authenticated:
        profile = UserProfile(user_obj=request.user)
        custom = profile.settings.get("textual_custom", "ashkenazi")
    else:
        custom = "ashkenazi"  # this is default because this is the most complete data set
    return {"diaspora": request.diaspora, "custom": custom}


@ensure_csrf_cookie
def texts_list(request):
    title = get_page_title("", module=request.active_module, page_type=PageTypes.HOME)
    desc = _(
        "The largest free library of Jewish texts available to read online in Hebrew and English including Torah, Tanakh, Talmud, Mishnah, Midrash, commentaries and more."
    )
    return menu_page(request, page="navigation", title=title, desc=desc, props=get_recent_books_props(request))


def calendars(request):
    title = get_page_title("Learning Schedules", module=request.active_module)
    desc = _("Weekly Torah portions, Daf Yomi, and other schedules for Torah learning.")
    return menu_page(request, page="calendars", title=title, desc=desc)


@login_required
def saved_content(request):
    """
    Unified saved content view that works for both library and sheets modules
    """
    title = get_page_title("My Saved Content", module=request.active_module)
    desc = _("See your saved content on Sefaria")
    profile = UserProfile(user_obj=request.user)
    sheets_only = request.active_module == VOICES_MODULE
    props = {
        "saved": {
            "loaded": True,
            "items": profile.get_history(
                saved=True, secondary=False, serialized=True, annotate=True, limit=20, sheets_only=sheets_only
            ),
        }
    }
    return menu_page(request, props, page="saved", title=title, desc=desc)


def get_user_history_props(request):
    if request.user.is_authenticated:
        profile = UserProfile(user_obj=request.user)
        sheets_only = request.active_module == VOICES_MODULE
        reading_history_enabled = profile.settings.get("reading_history", True)
        uhistory = []
        if reading_history_enabled:
            uhistory = profile.get_history(
                secondary=False, serialized=True, annotate=True, limit=20, sheets_only=sheets_only
            )
    else:
        uhistory = _get_anonymous_user_history(request)
    return {"userHistory": {"loaded": True, "items": uhistory}}


@login_required
def user_history_content(request):
    """
    Unified user history view that works for both library and sheets modules.
    Logged-out readers are sent to log in and come back here.
    """
    # The library's history page opens on the Texts view, which loads its own data; the activity list loads when
    # it's chosen, so rendering it here would be wasted.
    props = get_user_history_props(request) if request.active_module != LIBRARY_MODULE else {}
    title = get_page_title("My User History", module=request.active_module)
    desc = _("See your user history on Sefaria")
    return menu_page(request, props, page="history", title=title, desc=desc)


@login_required
def notes(request):
    title = get_page_title("My Notes", module=request.active_module)
    desc = _("See your notes on Sefaria")
    return menu_page(request, page="notes", title=title, desc=desc)


@login_required
def user_stats(request):
    title = get_page_title("User Stats", module=request.active_module)
    return menu_page(request, page="user_stats", title=title)


@login_required
def notifications(request):
    # Notifications content is not rendered server side
    title = get_page_title("Notifications", module=request.active_module)
    active_module = getattr(request, "active_module", LIBRARY_MODULE)
    notifications = UserProfile(user_obj=request.user).recent_notifications(scope=active_module)
    props = {
        "notifications": notifications.client_contents(),
    }
    return menu_page(request, props, page="notifications", title=title)


@ensure_csrf_cookie
@staff_member_required
def modtools(request):
    title = _("Moderator Tools")
    return menu_page(request, page="modtools", title=title)


@ensure_csrf_cookie
@staff_member_required
@sanitize_get_params
def linker_editor(request):
    title = _("Linker Editor")
    props = {"initialLinkerEditorBook": request.GET.get("book")}
    return menu_page(request, props, page="linkerEditor", title=title)


# Query params that change what a page shows (a specific translation). Every other param only changes
# the display (language, open panels, sidebar, tracking, app-link markers), so it stays out of the
# canonical URL and crawlers treat those variants as the plain page.
CANONICAL_QUERY_PARAMS = ("ven", "vhe")


def canonical_url(request):
    if not SITE_SETTINGS["TORAH_SPECIFIC"]:
        return None

    # This interface language's domain for the current module (DOMAIN_MODULES), e.g. www.sefaria.org.il
    # for Hebrew library pages and the voices subdomain for voices pages.
    host = get_redirect_domain_for_language(request, request.interfaceLang)
    if not host:
        return None
    path, _, query = request.get_full_path().partition("?")
    # Keep the kept params exactly as they were sent, so their encoding doesn't change.
    kept = [part for part in query.split("&") if part.partition("=")[0] in CANONICAL_QUERY_PARAMS]

    path = "" if path == "/" and not kept else path
    return host + path + ("?" + "&".join(kept) if kept else "")


"""
JSON - LD snippets for use in "rich snippets" - semantic markup.
"""


def _crumb(pos, id, name):
    return {
        "@type": "ListItem",
        "position": pos,
        "name": name,
        "item": {
            "@id": id,
        },
    }


def sheet_crumbs(request, sheet=None):
    if sheet is None:
        return ""
    short_lang = get_short_lang(request.interfaceLang)
    main_topic = get_top_topic(sheet)
    if main_topic is None:  # crumbs make no sense if there are no topics on sheet
        return ""
    breadcrumbJsonList = [
        _crumb(1, "/topics", _("Topics")),
        _crumb(2, f"/topics/{main_topic.slug}", main_topic.get_primary_title(short_lang)),
        _crumb(3, f"/sheets/{sheet['id']}", _("Source Sheet")),
    ]
    return json.dumps(
        {"@context": "http://schema.org", "@type": "BreadcrumbList", "itemListElement": breadcrumbJsonList}
    )


def ld_cat_crumbs(request, cats=None, title=None, oref=None):
    """
    JSON - LD breadcrumbs(https://developers.google.com/search/docs/data-types/breadcrumbs)
    :param cats: List of category names
    :param title: String
    :return: serialized json-ld object, for inclusion in <script> tag.
    """

    if cats is None and title is None and oref is None:
        return ""

    # Fill in missing information
    if oref is not None:
        assert isinstance(oref, Ref)
        if cats is None:
            cats = oref.index.categories[:]
        if title is None:
            title = oref.index.title
    elif title is not None and cats is None:
        cats = library.get_index(title).categories[:]

    breadcrumbJsonList = [_crumb(1, "/texts", _("Texts"))]
    nextPosition = 2

    for i, c in enumerate(cats):
        name = hebrew_term(c) if request.interfaceLang == "hebrew" else c
        breadcrumbJsonList += [_crumb(nextPosition, "/texts/" + "/".join(cats[0 : i + 1]), name)]
        nextPosition += 1

    if title:
        name = hebrew_term(title) if request.interfaceLang == "hebrew" else title
        breadcrumbJsonList += [_crumb(nextPosition, "/" + title.replace(" ", "_"), name)]
        nextPosition += 1

        if oref and oref.index_node != oref.index.nodes:
            for snode in oref.index_node.ancestors()[1:] + [oref.index_node]:
                if snode.is_default():
                    continue
                name = snode.primary_title(get_short_lang(request.interfaceLang))
                breadcrumbJsonList += [_crumb(nextPosition, "/" + snode.ref().url(), name)]
                nextPosition += 1

        # TODO: range?
        if oref and getattr(oref.index_node, "depth", None) and not oref.is_range():
            depth = oref.index_node.depth
            for i in range(len(oref.sections)):
                if request.interfaceLang == "english":
                    name = oref.index_node.sectionNames[i] + " " + oref.normal_section(i, "en")
                else:
                    name = hebrew_term(oref.index_node.sectionNames[i]) + " " + oref.normal_section(i, "he")
                breadcrumbJsonList += [_crumb(nextPosition, "/" + oref.context_ref(depth - i - 1).url(), name)]
                nextPosition += 1

    return json.dumps(
        {"@context": "http://schema.org", "@type": "BreadcrumbList", "itemListElement": breadcrumbJsonList}
    )


@ensure_csrf_cookie
@sanitize_get_params
def edit_text(request, ref=None, language_family_name=None, version=None):
    """
    Opens a view directly to adding, editing or translating a given text.
    `language_family_name` (e.g. "english", "yiddish"), when given together with `version`,
    identifies the exact existing version being edited.
    """
    if version:
        version = version.replace("_", " ")
    if ref is not None:
        try:
            oref = Ref(ref)
            if oref.sections == []:
                # Only text name specified, let them chose section first
                initJSON = json.dumps({"mode": "add new", "newTitle": oref.normal()})
                mode = "Add"
            else:
                # Pull a particular section to edit: the specific named version (if any) plus the
                # primary, for comparison/translating-from. If nothing's being edited yet (add/new
                # flow), only the primary is needed.
                if language_family_name and version:
                    versions_params = [[language_family_name, version], [TextRequestAdapter.PRIMARY, ""]]
                else:
                    versions_params = [[TextRequestAdapter.PRIMARY, ""]]
                # Zoom out to section level, matching TextFamily's old default (pad then context_ref
                # level=1) -- editor.js expects a full section's worth of array data, with sections/
                # toSections telling it which entry within that array is actually selected.
                padded_oref = oref.padded_ref()
                fetch_oref = padded_oref.context_ref()
                adapter = TextRequestAdapter(fetch_oref, versions_params, fill_in_missing_segments=False)
                text = adapter.get_versions_for_query()
                # Position within that array must come from the padded (not further zoomed) ref,
                # not the raw original one: padded_ref() leaves an already segment-level ref
                # untouched (preserving the precise position context_ref()'s truncation would
                # lose), but still pads a coarser-than-section-level ref (only possible at depth
                # >= 3) up to the section-level length editor.js's postUrl-building loop requires
                # -- the original ref alone could be shorter than that.
                text["sections"] = padded_oref.sections[:]
                text["toSections"] = padded_oref.toSections[:]
                text["sectionRef"] = oref.section_ref().normal()
                text["heSectionRef"] = oref.section_ref().he_normal()

                # Sent as-is (real field names, incl. the full versions list) -- editor.js looks up
                # the primary itself (isPrimary), and reads the specific one straight off the flag
                # below, rather than the server pre-sorting them into a legacy en/he pair.
                edited = next(
                    (
                        v
                        for v in text["versions"]
                        if version and v["languageFamilyName"] == language_family_name and v["versionTitle"] == version
                    ),
                    None,
                )
                if edited:
                    edited["isEdited"] = True

                text["mode"] = request.path.split("/")[1]
                mode = text["mode"].capitalize()
                # sjs.langMode (the legacy en/he/bi toggle used throughout editor.js) is derived
                # from the edited version's actual direction, not the family name string, so this
                # also works correctly for non-English/Hebrew languages (e.g. Yiddish is rtl, so
                # it must map to "he" here even though its family name isn't "hebrew").
                text["edit_lang"] = (
                    get_legacy_lang_from_direction(edited["direction"]) if edited else request.contentLang
                )
                text["edit_version"] = version
                initJSON = json.dumps(text)
        except Exception:
            index = library.get_index(ref)
            if index:
                ref = None
                initJSON = json.dumps({"mode": "add new", "newTitle": index.contents()["title"]})
    else:
        initJSON = json.dumps({"mode": "add new"})

    titles = json.dumps(library.full_title_list())
    page_title = "%s %s" % (mode, ref) if ref else "Add a New Text"

    return render_template(
        request,
        "edit_text.html",
        None,
        {
            "titles": titles,
            "initJSON": initJSON,
            "page_title": page_title,
        },
    )


@ensure_csrf_cookie
@staff_member_required
@sanitize_get_params
def edit_text_info(request, title=None, new_title=None):
    """
    Opens the Edit Text Info page.
    """
    if title:
        # Edit Existing
        title = title.replace("_", " ")
        i = library.get_index(title)
        if not request.user.is_staff:
            return render_template(
                request,
                "static/generic.html",
                None,
                {
                    "title": "Permission Denied",
                    "content": "The Text Info for %s is locked.<br><br>Please email hello@sefaria.org if you believe edits are needed."
                    % title,
                },
            )
        indexJSON = json.dumps(i.contents() if "toc" in request.GET else i.contents())
        versions = VersionSet({"title": title})
        text_exists = versions.count() > 0
        new = False
    elif new_title:
        # Add New
        new_title = new_title.replace("_", " ")
        try:  # Redirect to edit path if this title already exists
            library.get_index(new_title)
            return redirect("/edit/textinfo/%s" % new_title)
        except BookNameError:
            pass
        indexJSON = json.dumps({"title": new_title})
        text_exists = False
        new = True

    return render_template(
        request,
        "edit_text_info.html",
        None,
        {"title": title, "indexJSON": indexJSON, "text_exists": text_exists, "new": new, "toc": library.get_toc()},
    )


@ensure_csrf_cookie
@staff_member_required
def terms_editor(request, term=None):
    """
    Add/Editor a term using the JSON Editor.
    """
    if term is not None:
        existing_term = Term().load_by_title(term)
        data = existing_term.contents() if existing_term else {"name": term, "titles": []}
    else:
        return render_template(
            request,
            "static/generic.html",
            None,
            {
                "title": "Terms Editor",
                "content": "Please include the primary Term name in the URL to uses the Terms Editor.",
            },
        )

    dataJSON = json.dumps(data)
    return render_template(
        request,
        "edit_term.html",
        None,
        {"term": term, "dataJSON": dataJSON, "is_update": "true" if existing_term else "false"},
    )


def interface_language_redirect(request, language):
    """
    Set the interfaceLang cookie, saves to UserProfile (if logged in)
    and redirects to `next` url param.
    Preserves current module and path when switching language.
    """
    next = request.GET.get("next")

    if not next or not url_has_allowed_host_and_scheme(url=next, allowed_hosts=set(ALLOWED_HOSTS)):
        next = "/"

    # Look up the target domain based on current module + target language
    target_domain = get_redirect_domain_for_language(request, language)

    if needs_domain_switch(request, target_domain):
        # Switching domains - preserve path and add set-language-cookie param
        next = urljoin(target_domain, next)
        next = add_query_param(next, "set-language-cookie")

    response = redirect(next)

    # Set cookie on current domain (before redirect), using current domain's cookie domain
    # This ensures both the source and target domains get cookies set
    current_lang = current_domain_lang(request)
    # current_lang is None when domain is not pinned to a single language (e.g., localhost, cauldron)
    # In that case, get_cookie_domain(None) finds the common suffix across all languages/modules
    # If no common suffix exists, cookie_domain=None sets cookie on exact current host
    cookie_domain = get_cookie_domain(current_lang)
    response.set_cookie("interfaceLang", language, domain=cookie_domain)
    if request.user.is_authenticated:
        p = UserProfile(id=request.user.id)
        p.settings["interface_language"] = language
        p.save()

    return response


@catch_error_as_json
@csrf_exempt
def modify_bulk_text_api(request, title):
    title = title.replace("_", " ")
    if request.method == "POST":
        skip_links = request.GET.get("skip_links", False)
        count_after = int(request.GET.get("count_after", 0))
        j = request.POST.get("json")
        if not j:
            return jsonResponse({"error": "Missing 'json' parameter in post data."})
        t = json.loads(j)
        versionTitle = t["versionTitle"]
        language = t["language"]
        versionSource = t.get("versionSource", None)
        version = Version().load({"title": title, "versionTitle": versionTitle, "language": language})
        if version is None:
            return jsonResponse(
                {"error": f"Version does not exist. Title: {title}, VTitle: {versionTitle}, Language: {language}"}
            )

        def modify(uid):
            error_map = tracker.modify_bulk_text(
                uid, version, t["text_map"], vsource=versionSource, skip_links=skip_links, count_after=count_after
            )
            response = {"status": "ok"}
            if len(error_map) > 0:
                response["status"] = "some refs failed"
                response["ref_error_map"] = error_map
            return response

        if not request.user.is_authenticated:
            key = request.POST.get("apikey")
            if not key:
                return jsonResponse({"error": "You must be logged in or use an API key to save texts."})
            apikey = db.apikeys.find_one({"key": key})
            if not apikey:
                return jsonResponse({"error": "Unrecognized API key."})
            return jsonResponse(modify(apikey["uid"]))

        @staff_member_required
        @csrf_protect
        def protected_post(request):
            return jsonResponse(modify(request.user.id))

        return protected_post(request)
    return jsonResponse({"error": "Unsupported HTTP method."}, callback=request.GET.get("callback", None))


@catch_error_as_json
@csrf_exempt
def texts_api(request, tref):
    oref = Ref.instantiate_ref_with_legacy_parse_fallback(tref)
    tref = oref.url()

    if request.method == "GET":
        uref = oref.url()
        if uref and tref != uref:  # This is very similar to reader.reader_redirect subfunction, above.
            url = "/api/texts/" + uref
            response = redirect(iri_to_uri(url), permanent=True)
            params = request.GET.urlencode()
            response["Location"] += "?%s" % params if params else ""
            return response

        cb = request.GET.get("callback", None)
        context = int(request.GET.get("context", 1))
        commentary = bool(int(request.GET.get("commentary", False)))
        pad = bool(int(request.GET.get("pad", 1)))
        versionEn = request.GET.get("ven", None)
        versionHe = request.GET.get("vhe", None)
        firstAvailableRef = bool(
            int(request.GET.get("firstAvailableRef", False))
        )  # use first available ref, which may not be the same as oref
        if firstAvailableRef:
            temp_oref = oref.first_available_section_ref()
            oref = temp_oref or oref  # don't overwrite oref if first available section ref fails
        layer_name = request.GET.get("layer", None)
        alts = bool(int(request.GET.get("alts", True)))
        wrapLinks = bool(int(request.GET.get("wrapLinks", False)))
        stripItags = bool(int(request.GET.get("stripItags", False)))
        multiple = int(
            request.GET.get("multiple", 0)
        )  # Either undefined, or a positive integer (indicating how many sections forward) or negative integer (indicating backward)
        translationLanguagePreference = request.GET.get(
            "transLangPref", None
        )  # as opposed to vlangPref, this refers to the actual lang of the text
        fallbackOnDefaultVersion = bool(int(request.GET.get("fallbackOnDefaultVersion", False)))

        # Guard against pathologically expensive link-expansion requests.
        # e.g. /api/texts/Deuteronomy?commentary=1&pad=0 fetches every link in the book.
        if commentary and not pad and oref.is_book_level():
            return jsonResponse(
                {
                    "error": "commentary=1 and pad=0 is not supported for whole-book refs. Request a specific section or segment.",
                    "ref": oref.normal(),
                },
                cb,
                400,
            )

        def _get_text(
            oref,
            versionEn=versionEn,
            versionHe=versionHe,
            commentary=commentary,
            context=context,
            pad=pad,
            alts=alts,
            wrapLinks=wrapLinks,
            layer_name=layer_name,
        ):
            # Legacy v1 texts API (superseded internally by the v3 TextRequestAdapter-backed API),
            # kept live for external API consumers. Not called by our own client. Candidate for
            # future deprecation.
            from sefaria.model.legacy_text import TextFamily

            text_family_kwargs = {
                "version": versionEn,
                "lang": "en",
                "version2": versionHe,
                "lang2": "he",
                "commentary": commentary,
                "context": context,
                "pad": pad,
                "alts": alts,
                "wrapLinks": wrapLinks,
                "stripItags": stripItags,
                "translationLanguagePreference": translationLanguagePreference,
                "fallbackOnDefaultVersion": fallbackOnDefaultVersion,
            }
            try:
                text = TextFamily(oref, **text_family_kwargs).contents()
            except AttributeError:
                oref = oref.default_child_ref()
                text = TextFamily(oref, **text_family_kwargs).contents()
            except NoVersionFoundError as e:
                return {"error": str(e), "ref": oref.normal(), "enVersion": versionEn, "heVersion": versionHe}

            # TODO: what if pad is false and the ref is of an entire book? Should next_section_ref return None in that case?
            oref = oref.padded_ref() if pad else oref
            try:
                text["next"] = oref.next_section_ref().normal() if oref.next_section_ref() else None
                text["prev"] = oref.prev_section_ref().normal() if oref.prev_section_ref() else None
            except AttributeError:
                # There are edge cases where the TextFamily call above works on a default node, but the next section call here does not.
                oref = oref.default_child_ref()
                text["next"] = oref.next_section_ref().normal() if oref.next_section_ref() else None
                text["prev"] = oref.prev_section_ref().normal() if oref.prev_section_ref() else None
            text["commentary"] = text.get("commentary", [])
            text["sheets"] = get_sheets_for_ref(tref) if int(request.GET.get("sheets", 0)) else []

            if layer_name:
                layer = Layer().load({"urlkey": layer_name})
                if not layer:
                    raise InputError("Layer not found.")
                layer_content = [format_note_object_for_client(n) for n in layer.all(tref=tref)]
                text["layer"] = layer_content
                text["layer_name"] = layer_name
                text["_loadSourcesFromDiscussion"] = True
            else:
                text["layer"] = []

            return text

        if not multiple or abs(multiple) == 1:
            try:
                text = _get_text(
                    oref,
                    versionEn=versionEn,
                    versionHe=versionHe,
                    commentary=commentary,
                    context=context,
                    pad=pad,
                    alts=alts,
                    wrapLinks=wrapLinks,
                    layer_name=layer_name,
                )
            except Exception as e:
                return jsonResponse({"error": str(e)}, status=400)
            return jsonResponse(text, cb)
        # Return list of many sections
        assert multiple != 0
        direction = "next" if multiple > 0 else "prev"
        target_count = abs(multiple)

        current = 0
        texts = []

        while current < target_count:
            text = _get_text(
                oref,
                versionEn=versionEn,
                versionHe=versionHe,
                commentary=commentary,
                context=context,
                pad=pad,
                alts=alts,
                wrapLinks=wrapLinks,
                layer_name=layer_name,
            )
            texts += [text]
            if not text[direction]:
                break
            oref = Ref(text[direction])
            current += 1

        return jsonResponse(texts, cb)

    if request.method == "POST":
        j = request.POST.get("json")
        if not j:
            return jsonResponse({"error": "Missing 'json' parameter in post data."})

        oref = oref.default_child_ref()  # Make sure we're on the textual child
        skip_links = request.GET.get("skip_links", False)
        count_after = int(request.GET.get("count_after", 0))

        if not request.user.is_authenticated:
            key = request.POST.get("apikey")
            if not key:
                return jsonResponse({"error": "You must be logged in or use an API key to save texts."})
            apikey = db.apikeys.find_one({"key": key})
            if not apikey:
                return jsonResponse({"error": "Unrecognized API key."})
            t = json.loads(j)
            # Only derive direction from the legacy en/he bucket when `language` really is that
            # bucket (callers that predate the `direction` field, e.g.
            # scripts/pull_text_from_server.py). A caller sending a real ISO code (e.g. our own
            # editor, or any future caller) must send direction itself -- guessing one from a
            # real language via the binary en/he mapping would silently be wrong for any
            # non-Hebrew rtl language.
            direction = t.get("direction") or (
                get_direction_from_legacy_lang(t["language"]) if t["language"] in ("en", "he") else None
            )
            chunk = tracker.modify_text(
                apikey["uid"],
                oref,
                t["versionTitle"],
                t["language"],
                t["text"],
                t["versionSource"],
                direction=direction,
                method="API",
                skip_links=skip_links,
                count_after=count_after,
            )
            return jsonResponse({"status": "ok", "versionTitle": chunk.vtitle})

        @csrf_protect
        def protected_post(request):
            t = json.loads(j)
            direction = t.get("direction") or (
                get_direction_from_legacy_lang(t["language"]) if t["language"] in ("en", "he") else None
            )
            chunk = tracker.modify_text(
                request.user.id,
                oref,
                t["versionTitle"],
                t["language"],
                t["text"],
                t.get("versionSource", None),
                direction=direction,
                skip_links=skip_links,
                count_after=count_after,
            )
            return jsonResponse({"status": "ok", "versionTitle": chunk.vtitle})

        return protected_post(request)

    if request.method == "DELETE":
        versionEn = request.GET.get("ven", None)
        versionHe = request.GET.get("vhe", None)
        if not request.user.is_staff:
            return jsonResponse({"error": "Only moderators can delete texts."})
        if not (tref and (versionEn or versionHe)):
            return jsonResponse(
                {"error": "To delete a text version please specifiy a text title, version title and language."}
            )

        tref = tref.replace("_", " ")
        if versionEn:
            versionEn = versionEn.replace("_", " ")
            v = Version().load({"title": tref, "versionTitle": versionEn, "language": "en"})

            if not v:
                return jsonResponse({"error": "Text version not found."})

            v.delete()
            record_version_deletion(tref, versionEn, "en", request.user.id, unreleased=v.is_unreleased())

            if USE_VARNISH:
                invalidate_ref(oref, "en", versionEn)
        if versionHe:
            versionHe = versionHe.replace("_", " ")
            v = Version().load({"title": tref, "versionTitle": versionHe, "language": "he"})

            if not v:
                return jsonResponse({"error": "Text version not found."})

            v.delete()
            record_version_deletion(tref, versionHe, "he", request.user.id, unreleased=v.is_unreleased())

            if USE_VARNISH:
                invalidate_ref(oref, "he", versionHe)

        return jsonResponse({"status": "ok"})

    return jsonResponse({"error": "Unsupported HTTP method."}, callback=request.GET.get("callback", None))


@catch_error_as_json
@csrf_exempt
def complete_version_api(request):

    def internal_do_post(request):
        skip_links = bool(int(request.POST.get("skip_links", 0)))
        count_after = int(request.POST.get("count_after", 0))
        version_change = VersionChange(
            raw_version=data,
            uid=uid,
            method=method,
            patch=patch,
            count_after=count_after,
            skip_links=skip_links,
        )
        task_title = f"Version Post: {data['title']} / {data['versionTitle']} / {data['language']}"
        return save_changes([asdict(version_change)], save_version, method, task_title)

    if request.method == "POST":
        patch = False
    elif request.method == "PATCH":
        patch = True
    else:
        return jsonResponse({"error": "Unsupported HTTP method."}, callback=request.GET.get("callback", None))

    body_unicode = request.body.decode("utf-8")
    body_data = urllib.parse.parse_qs(body_unicode)
    json_data = body_data.get("json")[0]
    if not json_data:
        return jsonResponse({"error": "Missing 'json' parameter in post data."})
    data = json.loads(json_data)

    title = data.get("title")
    if not title:
        return jsonResponse({"error": "Missing title in 'json' parameter."})

    try:
        library.get_index(title.replace("_", " "))
    except BookNameError:
        return jsonResponse({"error": f"No index named: {title}"})

    if not request.user.is_authenticated:
        key = (body_data.get("apikey") or [None])[0]
        if not key:
            return jsonResponse({"error": "You must be logged in or use an API key to save texts."})
        apikey = db.apikeys.find_one({"key": key})
        method = "API"
        if not apikey:
            return jsonResponse({"error": "Unrecognized API key."})
        uid = apikey["uid"]
    else:
        method = None
        uid = request.user.id
        internal_do_post = staff_member_required(csrf_protect(internal_do_post))

    return internal_do_post(request)


@catch_error_as_json
@csrf_exempt
def social_image_api(request, tref):
    # Host language is the safest default because crawlers hit this endpoint
    # directly. lang=en/he may override it, but lang=bi is not a real image
    # mode yet, so it falls back to the host language.
    domain_lang = current_domain_lang(request)
    default_lang = "he" if domain_lang == "hebrew" else "en"
    lang = request.GET.get("lang") or default_lang
    if lang == "bi":
        lang = default_lang
    if lang not in {"en", "he"}:
        lang = default_lang
    version = (
        _extract_version_title_param(request, "ven") if lang == "en" else _extract_version_title_param(request, "vhe")
    )
    platform = request.GET.get("platform") or "facebook"
    if platform not in {"facebook", "twitter"}:
        platform = "facebook"
    module = normalize_social_image_module(getattr(request, "active_module", None))
    page_type = _classify_social_image_path(tref, module)

    if page_type == SocialImagePageType.STATIC:
        return make_static_img_http_response(platform)

    if page_type == SocialImagePageType.MODULE_FALLBACK:
        return make_module_fallback_img_http_response(lang, platform, module)

    try:
        ref = Ref(tref)
        ref_str = ref.normal() if lang == "en" else ref.he_normal()

        direction = get_direction_from_legacy_lang(lang)
        chunk = ref.padded_ref().text(direction=direction, vtitle=version)
        text = " ".join(chunk.strip_itags(s) for s in chunk.ja().flatten_to_array())
        cat = ref.primary_category

    except:
        text = None
        cat = None
        ref_str = None

    res = make_img_http_response(text, cat, ref_str, lang, platform, module)

    return res


@catch_error_as_json
@csrf_exempt
def old_text_versions_api_redirect(request, tref, lang, version):
    full_tref = _full_title_tref(tref, lang, version)
    if full_tref:
        return texts_api(request, full_tref)

    url = f"/api/texts/{tref}?v{lang}={version}"
    response = redirect(iri_to_uri(url), permanent=True)
    params = request.GET.urlencode()
    response["Location"] += f"&{params}" if params else ""
    return response


def old_recent_redirect(request):
    return redirect("/texts/history", permanent=True)


@catch_error_as_json
def parashat_hashavua_api(request):
    # Documented as broken: consistent 504 timeouts during endpoint capture on 2026-05-05
    # (see docs/decisions/documented_endpoints.md). No known caller in the current client or
    # mobile app. Not actively maintained.
    from sefaria.model.legacy_text import TextFamily

    callback = request.GET.get("callback", None)
    p = get_parasha(datetime.now(), request.diaspora)
    p["date"] = p["date"].isoformat()
    p.update(TextFamily(Ref(p["ref"])).contents())
    return jsonResponse(p, callback)


@catch_error_as_json
def table_of_contents_api(request):
    include_authors = bool(int(request.GET.get("include_authors", False)))
    toc = library.get_toc_with_authors() if include_authors else library.get_toc()
    return jsonResponse(toc, callback=request.GET.get("callback", None))


@catch_error_as_json
def topics_toc_api(request):
    """
    The topics table of contents (the tree the topics pages and search's topic crumbs are built from): the same JSON every page
    of the old client carries in its data.js (topic_toc_json), so nothing in it is new to the public. The same for every
    visitor. Not in Varnish's cached list, deliberately: it would not be purged when a topic is edited.
    """
    if request.method != "GET":
        return jsonResponse({"error": "Unsupported HTTP method."}, status=405)
    return http.HttpResponse(library.get_topic_toc_json(), content_type="application/json; charset=utf-8")


@catch_error_as_json
def num_library_topics_api(request):
    """
    How many topics the library's pool has: the topics landing page's "Search N Topics A-Z" (the old pages read it from their props,
    base_props' numLibraryTopics; the new reader asks for it). The same for every visitor.
    """
    if request.method != "GET":
        return jsonResponse({"error": "Unsupported HTTP method."}, status=405)
    return jsonResponse({"count": get_num_library_topics()})


@catch_error_as_json
def search_autocomplete_redirecter(request):
    query = request.GET.get("q", "")
    topic_override = query.startswith("#")
    query = query[1:] if topic_override else query
    completions_dict = get_name_completions(query, 1, topic_override)
    ref = completions_dict["ref"]
    object_data = completions_dict["object_data"]
    if ref:
        response = redirect(f"/{ref.url()}", permanent=False)
    elif object_data is not None and object_data.get("type", "") in {"Topic", "PersonTopic", "AuthorTopic"}:
        response = redirect("/topics/{}".format(object_data["key"]), permanent=False)
    elif object_data is not None and object_data.get("type", "") == "TocCategory":
        response = redirect("/{}".format(object_data["key"]), permanent=False)
    else:
        response = redirect(f"/search?q={query}", permanent=False)
    return response


@catch_error_as_json
def opensearch_suggestions_api(request):
    # see here for docs: http://www.opensearch.org/Specifications/OpenSearch/Extensions/Suggestions/1.1
    query = request.GET.get("q", "")
    completions_dict = get_name_completions(query, 5)
    ret_data = [query, completions_dict["completions"]]
    return jsonResponse(ret_data, callback=request.GET.get("callback", None))


@catch_error_as_json
def text_titles_api(request):
    return jsonResponse({"books": library.full_title_list()}, callback=request.GET.get("callback", None))


@catch_error_as_json
@csrf_exempt
def index_node_api(request, title):
    pass


@csrf_exempt
@catch_error_as_json
def index_api(request, title, raw=False):
    CONTENT_TYPE = "CONTENT"
    ADMIN_TYPE = "ADMIN"

    def handle_get_request(request, title, raw):
        with_content_counts = bool(int(request.GET.get("with_content_counts", False)))
        index_record = library.get_index(title).contents(raw=raw, with_content_counts=with_content_counts)

        if bool(int(request.GET.get("with_related_topics", False))):
            index_record["relatedTopics"] = get_topics_for_book(title, annotate=True)

        return jsonResponse(index_record, callback=request.GET.get("callback", None))

    def handle_post_request(request, title, raw):
        json_data = json.loads(request.POST.get("json"))
        if not json_data:
            return jsonResponse({"error": "Missing 'json' parameter in post data."})

        user_type, uid = determine_user_type_and_id(request)
        if uid is None:
            return jsonResponse({"error": "Authentication failed. Must be staff or provide a valid API key."})
        if user_type == CONTENT_TYPE:
            return index_post(request, uid, json_data, "API", raw)
        if user_type == ADMIN_TYPE:
            admin_post = csrf_protect(index_post)
            return admin_post(request, uid, json_data, None, raw)

    def determine_user_type_and_id(request):
        if request.user.is_staff:
            return ADMIN_TYPE, request.user.id
        key = request.POST.get("apikey")
        if key:
            apikey = db.apikeys.find_one({"key": key})
            if apikey:
                return CONTENT_TYPE, apikey["uid"]

        return None, None

    def index_post(request, uid, j, method, raw):
        is_title_change = bool(j.get("oldTitle") and j.get("oldTitle") != j.get("title"))
        if is_title_change and CELERY_ENABLED:
            from sefaria.celery_setup.config import CeleryQueue
            from sefaria.helper.texts.tasks import update_index_title

            async_result = update_index_title.apply_async(
                args=(uid, j, raw, method),
                queue=CeleryQueue.TASKS.value,
            )
            logger.info(
                "index_api:title_change_enqueued",
                old_title=j["oldTitle"],
                new_title=j.get("title"),
                uid=uid,
                task_id=async_result.id,
            )
            return jsonResponse({"task_id": async_result.id}, status=202)
        func = tracker.update if "update" in j else tracker.add
        return jsonResponse(func(uid, Index, j, raw=raw, method=method).contents(raw=raw))

    def handle_delete_request(request, title):
        if not request.user.is_staff:
            return jsonResponse({"error": "Only moderators can delete indices."})

        title = title.replace("_", " ")
        index = library.get_index(title)
        index.delete()
        record_index_deletion(title, request.user.id, unreleased=index.is_unreleased())

        return jsonResponse({"status": "ok"})

    if request.method == "GET":
        return handle_get_request(request, title, raw)
    if request.method == "POST":
        return handle_post_request(request, title, raw)
    if request.method == "DELETE":
        return handle_delete_request(request, title)


@catch_error_as_json
@json_response_decorator
@django_cache(cache_type="persistent", default_on_miss=True, decorate_data_with_key=True)
def bare_link_api(request, book, cat):
    if request.method == "GET":
        resp = get_book_link_collection(book, cat)
        return resp

    if request.method == "POST":
        return {"error": "Not implemented."}


@catch_error_as_json
@json_response_decorator
@django_cache(cache_type="persistent", default_on_miss=True, decorate_data_with_key=True)
def link_count_api(request, cat1, cat2):
    """
    Return a count document with the number of links between every text in cat1 and every text in cat2
    """
    if request.method == "GET":
        resp = get_link_counts(cat1, cat2)
        return resp

    if request.method == "POST":
        return {"error": "Not implemented."}


@catch_error_as_json
def word_count_api(request, title, version, language):
    if request.method == "GET":
        counts = VersionSet({"title": title, "versionTitle": version, "language": language}).word_count()
        resp = jsonResponse({"wordCount": counts}, callback=request.GET.get("callback", None))
        return resp

    if request.method == "POST":
        return jsonResponse({"error": "Not implemented."})


@catch_error_as_json
def counts_api(request, title):
    """
    API for retrieving the counts document for a given text node.
    :param title: A valid node title
    """
    title = title.replace("_", " ")

    if request.method == "GET":
        return jsonResponse(StateNode(title).contents(), callback=request.GET.get("callback", None))

    if request.method == "POST":
        if not request.user.is_staff:
            return jsonResponse({"error": "Not permitted."})

        if "update" in request.GET:
            flag = request.GET.get("flag", None)
            if not flag:
                return jsonResponse({"error": "'flag' parameter missing."})
            val = request.GET.get("val", None)
            val = val == "true"

            vs = VersionState(title)
            if not vs:
                raise InputError(f"State not found for : {title}")
            vs.set_flag(flag, val).save()

            return jsonResponse({"status": "ok"})

        return jsonResponse({"error": "Not implemented."})


@catch_error_as_json
def shape_api(request, title):
    """
    API for retrieving a shape document for a given text or category.
    For simple texts, returns a dict with keys:
        {
                "section": Category immediately above book
                "heTitle": Hebrew title of node
                "length": Number of chapters
                "chapters": List of Chapter Lengths (think about depth 1 & 3)
                "title": English title of node
                "book": English title of Book
        }
    For complex texts or categories, returns a list of dicts.
    :param title: A valid node title or a path to a category, separated by /.

    "depth" parameter is DEPRECATED. I don't believe it's used but if so, below is the old documenation for it
    The "depth" parameter in the query string indicates how many levels in the category tree to descend.  Default is 2.
    If depth == 0, descends to end of tree

    The "dependents" parameter, if true, includes dependent texts.  By default, they are filtered out.
    """

    def _simple_shape(snode):
        sn = StateNode(snode=snode)
        shape = sn.var("all", "shape")

        return {
            "section": snode.index.categories[-1],
            "heTitle": snode.full_title("he"),
            "title": snode.full_title("en"),
            "length": len(shape) if isinstance(shape, list) else 1,  # hmmmm
            "chapters": shape,
            "book": snode.index.title,
            "heBook": snode.index.get_title(lang="he"),
        }

    def _collapse_book_leaf_shapes(leaf_shapes):
        """Groups leaf node shapes for a single book into one object so that resulting list corresponds 1:1 to books"""
        if type(leaf_shapes) != list:
            return leaf_shapes

        results = []
        prev_shape = None
        complex_book_in_progress = None

        for shape in leaf_shapes:
            if prev_shape and prev_shape["book"] != shape["book"]:
                if complex_book_in_progress:
                    results.append(complex_book_in_progress)
                    complex_book_in_progress = None
                else:
                    results.append(prev_shape)
            elif prev_shape:
                complex_book_in_progress = complex_book_in_progress or {
                    "isComplex": True,
                    "section": prev_shape["section"],
                    "length": prev_shape["length"],
                    "chapters": [prev_shape],
                    "book": prev_shape["book"],
                    "heBook": prev_shape["heBook"],
                }
                complex_book_in_progress["chapters"].append(shape)
                complex_book_in_progress["length"] += shape["length"]
            prev_shape = shape

        results.append(complex_book_in_progress or prev_shape)

        return results

    title = title.replace("_", " ")

    if request.method == "GET":
        sn = library.get_schema_node(title, "en")

        # Leaf Node
        if sn and not sn.children:
            res = [_simple_shape(sn)]

        # Branch Node
        elif sn and sn.children:
            res = [_simple_shape(n) for n in sn.get_leaf_nodes()]

        # Category
        else:
            cat_list = title.split("/")
            request.GET.get("depth", 2)
            include_dependents = bool(int(request.GET.get("dependents", False)))
            indexes = []
            if len(cat_list) == 1:
                # try as corpus
                indexes = library.get_indexes_in_corpus(
                    cat_list[0], include_dependant=include_dependents, full_records=True
                )
            if len(indexes) == 0:
                cat = library.get_toc_tree().lookup(cat_list)  # just used for validating that the cat exists
                if not cat:
                    res = {"error": f"No index or category found to match {title}"}
                    return jsonResponse(res, callback=request.GET.get("callback", None))
                indexes = library.get_indexes_in_category_path(
                    cat_list, include_dependant=include_dependents, full_records=True
                )

            res = [_simple_shape(jan) for index in indexes for jan in index.nodes.get_leaf_nodes()]

        res = _collapse_book_leaf_shapes(res)
        return jsonResponse(res, callback=request.GET.get("callback", None))


@catch_error_as_json
def text_preview_api(request, title):
    """
    API for retrieving a document that gives preview text (first characters of each section)
    for text 'title'
    """
    oref = Ref(title)
    response = oref.index.contents()
    response["node_title"] = oref.index_node.full_title()

    def get_preview(prev_oref):
        en_text = prev_oref.text(direction="ltr").text
        he_text = prev_oref.text(direction="rtl").text

        if prev_oref.index_node.depth == 1:
            # Give deeper previews for texts with depth 1 (boring to look at otherwise)
            en_text, he_text = [[i] for i in en_text], [[i] for i in he_text]
        preview = text_preview(en_text, he_text) if (en_text or he_text) else []
        return preview if isinstance(preview, list) else [preview]

    if not oref.index_node.has_children():
        response["preview"] = get_preview(oref)
    elif oref.index_node.has_default_child():
        r = (
            oref.index_node.get_default_child().ref()
        )  # Get ref through ref() to get default leaf node and avoid getting parent node
        response["preview"] = get_preview(r)

    return jsonResponse(response, callback=request.GET.get("callback", None))


def revarnish_link(link):
    if USE_VARNISH:
        for ref in link.refs:
            invalidate_ref(Ref(ref), purge=True)


@catch_error_as_json
@csrf_exempt
def links_api(request, link_id_or_ref=None):
    """
    API for textual links.
    Currently also handles post notes.
    #TODO: can we distinguish between a link_id (mongo id) for POSTs and a ref for GETs?
    """

    def _internal_do_post(request, obj, uid, method, skip_check, override_preciselink):
        if isinstance(obj, dict):
            obj = [obj]
        links = []
        for l, link in enumerate(obj):
            if skip_check:
                link["_skip_lang_check"] = True
            if override_preciselink:
                link["_override_preciselink"] = True
            links.append(asdict(LinkChange(raw_link=link, uid=uid, method=method)))

        task_title = f"Links Post. First link: {obj[0]['refs'][0]}-{obj[0]['refs'][1]}"
        return save_changes(links, save_link, method, task_title)

    def _internal_do_delete(request, link_id_or_ref, uid):
        obj = tracker.delete(uid, Link, link_id_or_ref, callback=revarnish_link)
        return obj

    def _get_requested_categories(request):
        categories = []
        categories += request.GET.getlist("category")
        raw_categories = request.GET.get("categories", "")
        if raw_categories:
            categories += re.split(r"[|,]", raw_categories)
        categories = [c.strip() for c in categories if c and c.strip()]
        return categories or None

    if request.method == "GET":
        callback = request.GET.get("callback", None)
        if link_id_or_ref is None:
            return jsonResponse({"error": "Missing text identifier"}, callback)
        # The Ref instantiation is also used to validate the Ref and let an error bubble up.
        oref = Ref.instantiate_ref_with_legacy_parse_fallback(link_id_or_ref, fallback_to_partial_match=False)
        with_text = int(request.GET.get("with_text", 0))
        with_sheet_links = int(request.GET.get("with_sheet_links", 0))
        # With text, allow only one section or less: refs above section level (whole books, whole nodes of a
        # complex book, or a chapter of a depth-3 commentary) and refs spanning sections load too much text.
        within_one_section = (oref.is_section_level() or oref.is_segment_level()) and not oref.is_spanning()
        if with_text and not within_one_section:
            error_msg = "with_text=1 supports refs within one section, such as a chapter or one side of a daf. Request a smaller ref, or set with_text to 0.  Alternatively, the whole database is available as a downloadable export."
            return jsonResponse({"error": error_msg, "ref": oref.normal()}, callback, 400)
        categories = _get_requested_categories(request)
        return jsonResponse(
            get_links(oref.normal(), with_text=with_text, with_sheet_links=with_sheet_links, categories=categories),
            callback,
        )

    if not request.user.is_authenticated:
        delete_query = QueryDict(request.body)
        key = delete_query.get("apikey")  # key = request.POST.get("apikey")
        if not key:
            return jsonResponse({"error": "You must be logged in or use an API key to add, edit or delete links."})
        apikey = db.apikeys.find_one({"key": key})
        if not apikey:
            return jsonResponse({"error": "Unrecognized API key."})
        uid = apikey["uid"]
        method = "API"
        user = User.objects.get(id=apikey["uid"])
    else:
        user = request.user
        uid = request.user.id
        method = None
        _internal_do_post = csrf_protect(_internal_do_post)
        _internal_do_delete = staff_member_required(csrf_protect(_internal_do_delete))

    if request.method == "POST":
        j = request.POST.get("json")
        if not j:
            return jsonResponse({"error": "Missing 'json' parameter in post data."})

        j = json.loads(j)
        skip_check = request.GET.get("skip_lang_check", 0)
        override_preciselink = request.GET.get("override_preciselink", 0)
        return _internal_do_post(request, j, uid, method, skip_check, override_preciselink)

    if request.method == "DELETE":
        if not link_id_or_ref:
            return jsonResponse({"error": "No link id given for deletion."})

        if not user.is_staff:
            return jsonResponse({"error": "Only Sefaria Moderators can delete links."})

        try:
            ref = Ref(link_id_or_ref)
        except InputError as e:
            if ObjectId.is_valid(link_id_or_ref):
                # link_id_or_ref is id so just delete this link
                retval = _internal_do_delete(request, link_id_or_ref, uid)
                return jsonResponse(retval)
            return jsonResponse({"error": f"{link_id_or_ref} is neither a valid Ref nor a valid Mongo ObjectID. {e}"})

        ls = LinkSet(ref)
        if ls.count() == 0:
            return jsonResponse({"error": f"No links found for {ref}"})

        results = []
        for l in ls:
            link_id = str(l._id)
            refs = l.refs
            try:
                retval = _internal_do_delete(request, link_id, uid)
                if "error" in retval:
                    raise Exception(retval["error"])
                results.append({"status": f"ok. Link: {refs[0]} | {refs[1]} Deleted"})
            except Exception as e:
                results.append({"error": f"Link: {refs[0]} | {refs[1]} Error: {str(e)}"})

        return jsonResponse(results)

    return jsonResponse({"error": "Unsupported HTTP method."})


@catch_error_as_json
@csrf_exempt
def link_summary_api(request, ref):
    """
    Returns a summary of links available for ref.
    """
    oref = Ref(ref)
    summary = oref.linkset().summary(oref)
    return jsonResponse(summary, callback=request.GET.get("callback", None))


@catch_error_as_json
@csrf_exempt
def notes_api(request, note_id_or_ref):
    """
    API for user notes.
    A call to this API with GET returns the list of public notes and private notes belong to the current user on this Ref.
    """
    if request.method == "GET":
        creds = user_credentials(request)
        if not note_id_or_ref:
            raise Http404
        oref = Ref(note_id_or_ref)
        cb = request.GET.get("callback", None)
        private = bool(int(request.GET.get("private", False)))
        res = get_notes(oref, uid=creds["user_id"], public=(not private))
        return jsonResponse(res, cb)

    if request.method == "POST":
        j = request.POST.get("json")
        if not j:
            return jsonResponse({"error": "Missing 'json' parameter in post data."})
        note = json.loads(j)

        if "refs" in note:
            # If data was posted with an array or refs, squish them into one
            # This assumes `refs` are sequential.
            note["ref"] = Ref(note["refs"][0]).to(Ref(note["refs"][-1])).normal()
            del note["refs"]

        func = tracker.update if "_id" in note else tracker.add
        if "_id" in note:
            note["_id"] = ObjectId(note["_id"])
        if not request.user.is_authenticated:
            key = request.POST.get("apikey")
            if not key:
                return jsonResponse({"error": "You must be logged in or use an API key to add, edit or delete links."})

            apikey = db.apikeys.find_one({"key": key})
            if not apikey:
                return jsonResponse({"error": "Unrecognized API key."})
            note["owner"] = apikey["uid"]
            response = format_object_for_client(func(apikey["uid"], Note, note, method="API"))
        else:
            note["owner"] = request.user.id

            @csrf_protect
            def protected_note_post(req):
                resp = format_object_for_client(func(req.user.id, Note, note))
                return resp

            response = protected_note_post(request)
        if request.POST.get("layer", None):
            layer = Layer().load({"urlkey": request.POST.get("layer")})
            if not layer:
                raise InputError("Layer not found.")
            # Create notifications for this activity
            path = "/" + note["ref"] + "?layer=" + layer.urlkey
            if ObjectId(response["_id"]) not in layer.note_ids:
                # only notify for new notes, not edits
                for uid in layer.listeners():
                    if request.user.id == uid:
                        continue
                    n = Notification({"uid": uid})
                    n.make_discuss(adder_id=request.user.id, discussion_path=path)
                    n.save()
            layer.add_note(response["_id"])
            layer.save()

        return jsonResponse(response)

    if request.method == "DELETE":
        if not request.user.is_authenticated:
            return jsonResponse({"error": "You must be logged in to delete notes."})
        return jsonResponse(tracker.delete(request.user.id, Note, note_id_or_ref))

    return jsonResponse({"error": "Unsupported HTTP method."})


@api_view(["GET"])
@catch_error_as_json
def all_notes_api(request):

    private = bool(int(request.GET.get("private", False)))
    if private:
        if not request.user.is_authenticated:
            res = {"error": "You must be logged in to access you notes."}
        else:
            res = [
                note.contents(with_string_id=True) for note in NoteSet({"owner": request.user.id}, sort=[("_id", -1)])
            ]
    else:
        pass
    return jsonResponse(res, callback=request.GET.get("callback", None))


@catch_error_as_json
def related_api(request, tref):
    """
    Single API to bundle available content related to `tref`.
    """
    tref = Ref.instantiate_ref_with_legacy_parse_fallback(tref, fallback_to_partial_match=False).normal()
    if bool(int(request.GET.get("private", False))) and request.user.is_authenticated:
        oref = Ref(tref)
        response = {
            "sheets": get_sheets_for_ref(tref, uid=request.user.id),
            "notes": get_notes(oref, uid=request.user.id, public=False),
        }
    elif bool(int(request.GET.get("private", False))) and not request.user.is_authenticated:
        response = {"error": "You must be logged in to access private content."}
    else:
        # `with_links=0` leaves out the links (a client that already has them from /api/links); `sheets=count` gives only each
        # sheet's id, owner and anchors, enough to count the sheets on the verses shown. Both are new URLs, so new Varnish keys:
        # every other caller gets the same answer as before. Invalidated by sefaria/system/varnish/wrapper.py invalidate_ref.
        # The answer depends on the URL only, never on the host: Varnish keys this endpoint on the URL alone, so a host-specific
        # answer requested on one host would be served from the cache on the other.
        with_links = request.GET.get("with_links", "1") != "0"
        sheets_count_only = request.GET.get("sheets") == "count"
        with_sheet_links = bool(int(request.GET.get("with_sheet_links", False)))
        # with_sheet_links is used here as a marker for "the request comes from our web reader", the only client that
        # sends it. The reader only counts the public sheets, so slim ones are enough. Other clients (the mobile app,
        # third parties) still get full sheets: we don't know whether they use them at all (probably not), so we keep
        # the response they had. We don't add a slim param, because changing the reader's URL would make every
        # chapter start uncached in Varnish, and heavy chapters time out when uncached.
        if sheets_count_only:
            sheets = get_sheet_anchors_for_ref(tref)
        else:
            sheets = get_sheets_for_ref(tref, slim=with_sheet_links)
        response = {}
        if with_links:
            response["links"] = get_links(
                tref,
                with_text=False,
                with_sheet_links=with_sheet_links,
                public_sheets=None if sheets_count_only else sheets,
            )
        response |= {
            "sheets": sheets,
            "notes": [],  # get_notes(oref, public=True) # Hiding public notes for now
            "topics": get_topics_for_ref(tref, request.interfaceLang, annotate=True),
            "manuscripts": ManuscriptPageSet.load_set_for_client(tref),
            "media": get_media_for_ref(tref),
            "guides": GuideSet.load_set_for_client(tref),
        }
        for value in response.values():
            for item in value:
                if "expandedRefs" in item:
                    del item["expandedRefs"]
    return jsonResponse(response, callback=request.GET.get("callback", None))


@catch_error_as_json
def websites_api(request, tref):
    """
    API for retrieving related webpages for a segment-level ref.
    """
    if not remoteConfigCache.get(ENABLE_WEBPAGES, True):
        return jsonResponse([], callback=request.GET.get("callback", None))
    webpages = get_webpages_for_ref(tref)
    for item in webpages:
        if "expandedRefs" in item:
            del item["expandedRefs"]
    return jsonResponse(webpages, callback=request.GET.get("callback", None))


@catch_error_as_json
def versions_api(request, tref):
    """
    API for retrieving available text versions list of a ref.
    """
    oref = Ref(tref)
    versions = oref.version_list()

    return jsonResponse(versions, callback=request.GET.get("callback", None))


@catch_error_as_json
def version_status_api(request):
    res = []
    for v in VersionSet():
        try:
            res.append(
                {
                    "id": str(v._id),
                    "title": v.title,
                    "version": v.versionTitle,
                    "language": v.language,
                    "categories": v.get_index().categories,
                    "wordcount": v.word_count(),
                }
            )
        except Exception:
            pass
    return jsonResponse(
        sorted(res, key=lambda x: x["title"] + x["version"]), callback=request.GET.get("callback", None)
    )


@json_response_decorator
@django_cache(cache_type="persistent", default_on_miss=True, decorate_data_with_key=True)
def version_status_tree_api(request, lang=None):
    return library.simplify_toc(lang=lang)


@sanitize_get_params
def visualize_library(request, lang=None, cats=None):

    template_vars = {"lang": lang or "", "cats": json.dumps(cats.replace("_", " ").split("/") if cats else [])}

    return render_template(request, "visual_library.html", None, template_vars)


def visualize_toc(request):
    return render_template(request, "visual_toc.html", None, {})


def visualize_parasha_colors(request):
    return render_template(request, "visual_parasha_colors.html", None, {})


def visualize_links_through_rashi(request):
    level = request.GET.get("level", 1)
    json_file = "../static/files/torah_rashi_torah.json" if level == 1 else "../static/files/tanach_rashi_tanach.json"
    return render_template(request, "visualize_links_through_rashi.html", None, {"json_file": json_file})


def talmudic_relationships(request):
    json_file = "../static/files/talmudic_relationships_data.json"
    return render_template(request, "talmudic_relationships.html", None, {"json_file": json_file})


def sefer_hachinukh_mitzvot(request):
    csv_file = "../static/files/mitzvot.csv"
    return render_template(request, "sefer_hachinukh_mitzvot.html", None, {"csv": csv_file})


def unique_words_viz(request):
    csv_file = "../static/files/commentators_torah_unique_words.csv"
    return render_template(request, "unique_words_viz.html", None, {"csv": csv_file})


@catch_error_as_json
def set_lock_api(request, tref, lang, version):
    """
    API to set an edit lock on a text segment.
    """
    user = request.user.id if request.user.is_authenticated else 0
    set_lock(Ref(tref).normal(), lang, version.replace("_", " "), user)
    return jsonResponse({"status": "ok"})


@catch_error_as_json
def release_lock_api(request, tref, lang, version):
    """
    API to release the edit lock on a text segment.
    """
    release_lock(Ref(tref).normal(), lang, version.replace("_", " "))
    return jsonResponse({"status": "ok"})


@catch_error_as_json
def check_lock_api(request, tref, lang, version):
    """
    API to check whether a text segment currently has an edit lock.
    """
    locked = check_lock(Ref(tref).normal(), lang, version.replace("_", " "))
    return jsonResponse({"locked": locked})


@catch_error_as_json
def lock_text_api(request, title, lang, version):
    """
    API for locking or unlocking a text as a whole.
    To unlock, include the URL parameter "action=unlock"
    """
    if not request.user.is_staff:
        return jsonResponse({"error": "Only Sefaria Moderators can lock texts."})

    title = title.replace("_", " ")
    version = version.replace("_", " ")
    vobj = Version().load({"title": title, "language": lang, "versionTitle": version})

    if request.GET.get("action", None) == "unlock":
        updates = {"status": None}  # None signals deletion in tracker
    else:
        updates = {"status": "locked"}

    tracker.update_version_metadata(request.user.id, vobj, updates)
    return jsonResponse({"status": "ok"})


@catch_error_as_json
@csrf_exempt
def flag_text_api(request, title, lang, version):
    """
    API for manipulating attributes of versions.
    versionTitle changes are handled with an attribute called `newVersionTitle`

    Non-Identifying attributes handled:
        versionSource, versionNotes, license, priority, digitizedBySefaria

    `language` attributes are not handled.
    """
    _attributes_to_save = Version.optional_attrs + ["versionSource", "direction", "isSource", "isPrimary"]

    def update_version(request, title, lang, version, user_id):
        flags = json.loads(request.POST.get("json"))
        title = title.replace("_", " ")
        version = version.replace("_", " ")
        vobj = Version().load({"title": title, "language": lang, "versionTitle": version})

        # Build updates dict for tracker function
        updates = {}
        if flags.get("newVersionTitle"):
            updates["versionTitle"] = flags.get("newVersionTitle")
        for flag in _attributes_to_save:
            if flag in flags:
                if flag == "license" and flags[flag] == "":
                    updates[flag] = None  # None signals deletion in tracker
                else:
                    updates[flag] = flags[flag]

        if updates:
            tracker.update_version_metadata(user_id, vobj, updates)
        return jsonResponse({"status": "ok"})

    if not request.user.is_authenticated:
        key = request.POST.get("apikey")
        if not key:
            return jsonResponse({"error": "You must be logged in or use an API key to perform this action."})
        apikey = db.apikeys.find_one({"key": key})
        if not apikey:
            return jsonResponse({"error": "Unrecognized API key."})
        user = User.objects.get(id=apikey["uid"])
        if not user.is_staff:
            return jsonResponse({"error": "Only Sefaria Moderators can flag texts."})

        return update_version(request, title, lang, version, apikey["uid"])
    if request.user.is_staff:

        def update_version_with_user(request, title, lang, version):
            return update_version(request, title, lang, version, request.user.id)

        protected_post = csrf_protect(update_version_with_user)
        return protected_post(request, title, lang, version)
    return jsonResponse({"error": "Unauthorized"})


@catch_error_as_json
@csrf_exempt
def tag_category_api(request, path=None):
    if request.method == "GET":
        if not path or path == "index":
            categories = TopicSet({"isTopLevelDisplay": True}, sort=[("displayOrder", 1)])
        else:
            slug = SluggedAbstractMongoRecord.normalize_slug(path)
            topic = Topic.init(slug)
            if not topic:
                categories = []
            else:
                links = topic.link_set(query_kwargs={"linkType": "displays-under", "toTopic": slug})
                categories = [Topic.init(l.topic) for l in links]
                categories.sort(key=lambda x: getattr(x, "displayOrder", 10000))

        category_names = [
            {"tag": category.get_primary_title("en"), "heTag": category.get_primary_title("he"), "slug": category.slug}
            for category in categories
        ]
        return jsonResponse(category_names)


@catch_error_as_json
@csrf_exempt
def category_api(request, path=None):
    """
    API for looking up categories and adding Categories to the Category collection.
    DELETE takes a category path on the URL
    GET takes a category path on the URL.  Returns the category specified.
       e.g. "api/category/Tanakh/Torah"
       If the category is not found, it will return "error" in a json object.
       It will also attempt to find the closest parent.  If found, it will include "closest_parent" alongside "error".
    POST can take the argument 'reorder' on the URL and if provided, its children will be reordered.  Takes complete category as payload.  Parent of category must exist.
    """
    if request.method == "DELETE":
        cat = Category().load({"path": path.split("/")})
        if cat and cat.can_delete():
            cat.delete()
            library.rebuild(include_toc=True)
            return jsonResponse({"status": "OK"})
        return jsonResponse({"error": f"Category {path} doesn't exist"})
    if request.method == "GET":
        if not path:
            return jsonResponse({"error": "Please provide category path."})
        cats = path.split("/")
        cat = Category().load({"path": cats})
        if cat:
            return jsonResponse(cat.contents())
        for i in range(len(cats) - 1, 0, -1):
            cat = Category().load({"path": cats[:i]})
            if cat:
                return jsonResponse({"error": "Category not found", "closest_parent": cat.contents()})
        return jsonResponse({"error": "Category not found"})

    if request.method == "POST":

        def _internal_do_post(request, update, cat, uid, **kwargs):
            func = tracker.update if update else tracker.add
            return func(uid, Category, cat, **kwargs).contents()

        if not request.user.is_authenticated:
            key = request.POST.get("apikey")
            if not key:
                return jsonResponse({"error": "You must be logged in or use an API key to add or delete categories."})
            apikey = db.apikeys.find_one({"key": key})
            if not apikey:
                return jsonResponse({"error": "Unrecognized API key."})
            user = User.objects.get(id=apikey["uid"])
            if not user.is_staff:
                return jsonResponse({"error": "Only Sefaria Moderators can add or delete categories."})
            uid = apikey["uid"]
            kwargs = {"method": "API"}
        elif request.user.is_staff:
            uid = request.user.id
            kwargs = {}
            _internal_do_post = csrf_protect(_internal_do_post)
        else:
            return jsonResponse({"error": "Only Sefaria Moderators can add or delete categories."})

        # The admin UI sends a JSON body; API-key clients (e.g. scripts/move_draft_text.py) send it
        # form-encoded as json=...&apikey=..., since the key is read from request.POST above.
        j = request.POST.get("json") or request.body
        if not j:
            return jsonResponse({"error": "Missing data in POST request."})
        j = json.loads(j)
        update = int(request.GET.get("update", False))
        new_category = Category().load({"path": j["path"]})
        if "path" not in j:
            return jsonResponse({"error": "'path' is a required attribute"})
        if not update and new_category is not None:
            return jsonResponse({"error": "Category {} already exists.".format(", ".join(j["path"]))})

        parent = j["path"][:-1]
        if len(parent) > 0 and not Category().load({"path": parent}):
            # ignore len(parent) == 0 since these categories are at the root of the TOC tree and have no parent
            return jsonResponse({"error": "No parent category found: {}".format(", ".join(j["path"][:-1]))})

        reorder = request.GET.get("reorder", False)
        last_path = j.get("sharedTitle", "")
        he_last_path = j.get("heSharedTitle", "")

        if (
            new_category is not None
            and "origPath" in j
            and j["origPath"] != j["path"]
            and j["origPath"][-1] == last_path
        ):
            # this case occurs when moving Tanakh's Rashi category into
            # Rishonim on Bavli where there is already a Rashi, which may mean user wants to merge the two
            return {"error": f"Merging two categories named {last_path} is not supported."}
        if "heSharedTitle" in j:
            # if heSharedTitle provided, make sure sharedTitle and heSharedTitle correspond to same Term
            en_term = Term().load_by_title(last_path)
            he_term = Term().load_by_title(he_last_path)
            if en_term and en_term == he_term:
                pass  # both titles are found in an existing Term object
            else:
                # titles weren't found in same Term object, so try to create a new Term
                t = Term()
                t.name = last_path
                t.add_primary_titles(last_path, he_last_path)
                t.save()

        results = {}
        if reorder:
            orig_path = j.get("path", []) if "origPath" not in j else j.get("origPath", [])
            results["reorder"] = update_order_of_category_children(orig_path, uid, j["subcategoriesAndBooks"])
        if len(j["path"]) > 0:  # not at root of TOC
            results["update"] = _internal_do_post(request, update, j, uid, **kwargs)

        return jsonResponse(results)

    return jsonResponse({"error": "Unsupported HTTP method."})


@catch_error_as_json
@csrf_exempt
def parasha_data_api(request):
    from sefaria.utils.calendars import make_parashah_response_from_calendar_entry

    diaspora = request.GET.get("diaspora", "1")
    datetime_obj = timezone.localtime(timezone.now())
    if diaspora not in ["0", "1"]:
        return jsonResponse({"error": "'Diaspora' parameter must be 1 or 0."})
    diaspora = diaspora == "1"
    db_parasha = get_parasha(datetime_obj, diaspora=diaspora)
    return jsonResponse(make_parashah_response_from_calendar_entry(db_parasha, include_topic_slug=True)[0])


@catch_error_as_json
@csrf_exempt
def calendars_api(request):
    if request.method == "GET":
        diaspora = request.GET.get("diaspora", "1")
        custom = request.GET.get("custom", None)
        zone_name = request.GET.get("timezone", timezone.get_current_timezone_name())

        try:
            zone = pytz.timezone(zone_name)
        except pytz.exceptions.UnknownTimeZoneError:
            return jsonResponse({"error": "Unknown 'timezone' value: '%s'." % zone_name})

        try:
            year = int(request.GET.get("year", None))
            month = int(request.GET.get("month", None))
            day = int(request.GET.get("day", None))
            # If a user is asking the API for a specific date there's really no reason to specify a timezone.
            # The user also doesnt expect the date to get mangled by the default timzone which might implicitly set it back a day
            datetimeobj = datetime(year, month, day, tzinfo=pytz.timezone("UTC"))
        except Exception:
            datetimeobj = timezone.localtime(timezone.now(), timezone=zone)

        if diaspora not in ["0", "1"]:
            return jsonResponse({"error": "'Diaspora' parameter must be 1 or 0."})
        diaspora = diaspora == "1"
        calendars = get_all_calendar_items(datetimeobj, diaspora=diaspora, custom=custom)
        return jsonResponse(
            {"date": datetimeobj.date().isoformat(), "timezone": datetimeobj.tzinfo.zone, "calendar_items": calendars},
            callback=request.GET.get("callback", None),
        )


@catch_error_as_json
@csrf_exempt
def parasha_next_read_api(request, parasha):
    """
    Get info on when `parasha` is next read.
    Returns JSON with Haftarahs read and date of when this parasha is next read
    :param request:
    :return:
    """
    if request.method == "GET":
        datetimeobj = timezone.localtime(timezone.now())
        return jsonResponse(
            parashat_hashavua_and_haftara(datetimeobj, request.diaspora, parasha=parasha, ret_type="dict")
        )


@catch_error_as_json
@csrf_exempt
def terms_api(request, name):
    """
    API for adding a Term to the Term collection.
    This is mainly to be used for adding hebrew internationalization language for section names, categories and commentators
    """
    if request.method == "GET":
        term = Term().load({"name": name}) or Term().load_by_title(name)
        if term is None:
            return jsonResponse({"error": "Term does not exist."})
        return jsonResponse(term.contents(), callback=request.GET.get("callback", None))

    if request.method in ("POST", "DELETE"):

        def _internal_do_post(request, uid):
            t = Term().load({"name": name}) or Term().load_by_title(name)
            if request.method == "POST":
                if "json" in request.POST:
                    term = request.POST.get("json")
                else:
                    term = request.body
                term = json.loads(term)
                if t and not request.GET.get("update"):
                    return {"error": "Term already exists."}
                if t and request.GET.get("update"):
                    term["_id"] = t._id

                func = tracker.update if request.GET.get("update", False) else tracker.add
                return func(uid, Term, term, **kwargs).contents()

            if request.method == "DELETE":
                if not t:
                    return {"error": 'Term "%s" does not exist.' % name}
                return tracker.delete(uid, Term, t._id)

        if not request.user.is_authenticated:
            key = request.POST.get("apikey")
            if not key:
                return jsonResponse({"error": "You must be logged in or use an API key to add, edit or delete terms."})
            apikey = db.apikeys.find_one({"key": key})
            if not apikey:
                return jsonResponse({"error": "Unrecognized API key."})
            user = User.objects.get(id=apikey["uid"])
            if not user.is_staff:
                return jsonResponse({"error": "Only Sefaria Moderators can add or edit terms."})
            uid = apikey["uid"]
            kwargs = {"method": "API"}
        elif request.user.is_staff:
            uid = request.user.id
            kwargs = {}
            _internal_do_post = csrf_protect(_internal_do_post)
        else:
            return jsonResponse({"error": "Only Sefaria Moderators can add or edit terms."})

        return jsonResponse(_internal_do_post(request, uid))

    return jsonResponse({"error": "Unsupported HTTP method."})


def get_name_completions(
    name,
    limit,
    topic_override=False,
    types=None,
    topic_pool=None,
    exact_continuations=False,
    order_by_matched_length=False,
):
    """
    Function to get completions (objects and titles) for a given name.
    :param name: string to get completions for
    :param limit: int number of items to return
    :param topic_override: bool
    :param types: list of strings - get only completions of objects of those specific types
    :param topic_pool: string - get completions of topic-objects of this specific topic pool
    :param exact_continuations: bool - if true get only completions of objects whose title contains an exact match to 'name'
    :param order_by_matched_length: bool - if true return completion objects by ascending order of length - such that shorter titles whose greater part is a match to 'name' will appear first.
    """
    lang = "he" if has_hebrew(name) else "en"
    completer = library.full_auto_completer(lang)
    object_data = None
    ref = None
    topic = None
    if topic_override:
        matching_topics = TopicSet({"titles.text": re.compile(rf"^{re.escape(name)}$", flags=re.IGNORECASE)}).array()
        if len(matching_topics) > 0:
            topic = max(matching_topics, key=lambda t: t.total_sources)
    try:
        ref = Ref(name)
        inode = ref.index_node
        if isinstance(inode, SheetLibraryNode):
            ref = None
            raise InputError

        # Find possible dictionary entries.  This feels like a messy way to do this.  Needs a refactor.
        if (
            inode.is_virtual
            and inode.parent
            and getattr(inode.parent, "lexiconName", None) in library._lexicon_auto_completer
        ):
            base_title = inode.parent.full_title()
            lexicon_ac = library.lexicon_auto_completer(inode.parent.lexiconName)
            t = [base_title + ", " + t[1] for t in lexicon_ac.items(inode.word)[: limit or None]]
            completions = list(OrderedDict.fromkeys(t))  # filter out dupes
            completion_objects = [o for n in completions for o in lexicon_ac.get_data(n)]

        else:
            completions, completion_objects = completer.complete(
                name,
                limit,
                types=types,
                topic_pool=topic_pool,
                exact_continuations=exact_continuations,
                order_by_matched_length=order_by_matched_length,
            )
            object_data = completer.get_object(name)

    except DictionaryEntryNotFoundError as e:
        # A dictionary beginning, but not a valid entry
        lexicon_ac = library.lexicon_auto_completer(e.lexicon_name)
        t = [e.base_title + ", " + t[1] for t in lexicon_ac.items(e.word)[: limit or None]]
        completions = list(OrderedDict.fromkeys(t))  # filter out dupes
        completion_objects = [o for n in completions for o in lexicon_ac.get_data(n)]
    except InputError:  # Not a Ref
        completions, completion_objects = completer.complete(
            name,
            limit,
            types=types,
            topic_pool=topic_pool,
            exact_continuations=exact_continuations,
            order_by_matched_length=order_by_matched_length,
        )
        object_data = completer.get_object(name)

    return {
        "completions": completions,
        "completion_objects": completion_objects,
        "lang": lang,
        "object_data": object_data,
        "ref": ref,
        "topic": topic,
    }


@catch_error_as_json
def name_api(request, name):
    if request.method != "GET":
        return jsonResponse({"error": "Unsupported HTTP method."})
    topic_override = name.startswith("#")
    name = name[1:] if topic_override else name
    # Number of results to return.  0 indicates no limit
    LIMIT = int(request.GET.get("limit", 10))
    types = request.GET.getlist("type", None)
    topic_pool = request.GET.get("topic_pool", None)
    exact_continuations = bool(int(request.GET.get("exact_continuations", False)))
    order_by_matched_length = bool(int(request.GET.get("order_by_matched_length", False)))
    completions_dict = get_name_completions(
        name,
        LIMIT,
        topic_override,
        types=types,
        topic_pool=topic_pool,
        exact_continuations=exact_continuations,
        order_by_matched_length=order_by_matched_length,
    )
    ref = completions_dict["ref"]
    topic = completions_dict["topic"]
    d = {
        "lang": completions_dict["lang"],
        "is_ref": False,
        "completions": completions_dict["completions"],
        "completion_objects": completions_dict["completion_objects"],
    }
    if ref:
        inode = ref.index_node
        d.update(
            {
                "is_ref": True,
                "is_book": ref.is_book_level(),
                "is_node": len(ref.sections) == 0,
                "is_section": ref.is_section_level(),
                "is_segment": ref.is_segment_level(),
                "is_range": ref.is_range(),
                "type": "ref",
                "ref": ref.normal(),
                "url": ref.url(),
                "index": ref.index.title,
                "book": ref.book,
                "internalSections": ref.sections,
                "internalToSections": ref.toSections,
                "sections": ref.normal_sections(),  # this switch is to match legacy behavior of parseRef
                "toSections": ref.normal_toSections(),
                # TODO: ADD textual completions as well (huh?)
                "examples": [],
            }
        )
        if inode.has_numeric_continuation():
            inode = inode.get_default_child() if inode.has_default_child() else inode
            d["sectionNames"] = inode.sectionNames
            d["heSectionNames"] = list(map(hebrew_term, inode.sectionNames))
            d["addressExamples"] = [t.toStr("en", 3 * i + 3) for i, t in enumerate(inode._addressTypes)]
            d["heAddressExamples"] = [t.toStr("he", 3 * i + 3) for i, t in enumerate(inode._addressTypes)]
    elif topic:
        d["topic_slug"] = topic.slug
    elif completions_dict["object_data"]:
        # let's see if it's a known name of another sort
        d["type"] = completions_dict["object_data"]["type"]
        d["key"] = completions_dict["object_data"]["key"]

    return jsonResponse(d)


@catch_error_as_json
def dictionary_completion_api(request, word, lexicon=None):
    """
    Given a dictionary, looks up the word in that dictionary
    :param request:
    :param word:
    :param dictionary:
    :return:
    """
    if request.method != "GET":
        return jsonResponse({"error": "Unsupported HTTP method."})

    # Number of results to return.  0 indicates no limit
    LIMIT = int(request.GET.get("limit", 10))

    if lexicon is None:
        ac = library.cross_lexicon_auto_completer()
        rs, _ = ac.complete(word, LIMIT)
        result = [
            [r, r] for r in rs
        ]  # ac.title_trie[ac.normalizer(r)][0]["key"] - this was when we wanted the first option with nikud
    else:
        matches = [
            (item[0], x) for item in library.lexicon_auto_completer(lexicon).items(word)[:LIMIT] for x in item[1]
        ]
        result = sorted(set(matches), key=lambda x: matches.index(x))  # dedup matches
    return jsonResponse(result)


@catch_error_as_json
def dictionary_api(request, word):
    """
    Looks for lexicon entries for the given string.
    If the string is more than one word, this will look for substring matches when not finding for the original input
    Optional attributes:
    'lookup_ref' to fine tune the search
    'never_split' to limit lookup to only the actual input string
    'always_split' to look for substring matches regardless of results for original input
    :param request:
    :param word:
    :return:
    """
    kwargs = {}
    for key in ["lookup_ref", "never_split", "always_split", "always_consonants"]:
        if request.GET.get(key, None):
            kwargs[key] = request.GET.get(key)
    result = []
    ls = LexiconLookupAggregator.lexicon_lookup(word, **kwargs)
    if ls:
        for l in ls:
            result.append(l.contents())

    return jsonResponse(result, callback=request.GET.get("callback", None))


@login_required
def user_stats_api(request, uid):

    assert request.method == "GET", "Unsupported Method"
    u = request.user
    assert (u.is_active and u.is_staff) or (int(uid) == u.id)
    quick = bool(int(request.GET.get("quick", False)))
    if quick:
        return jsonResponse(public_user_data(uid))
    return jsonResponse(user_stats_data(uid))


@login_required
def site_stats_api(request):
    assert request.method == "GET", "Unsupported Method"
    return jsonResponse(site_stats_data())


@catch_error_as_json
def updates_api(request, gid=None):
    """
    API for retrieving general notifications.
    """
    if request.method == "GET":
        page = int(request.GET.get("page", 0))
        page_size = int(request.GET.get("page_size", 10))

        notifications = GlobalNotificationSet({}, limit=page_size, page=page)

        return jsonResponse(
            {
                "updates": notifications.client_contents(),
                "page": page,
                "page_size": page_size,
                "count": notifications.count(),
            }
        )

    if request.method == "POST":
        if not request.user.is_authenticated:
            key = request.POST.get("apikey")
            if not key:
                return jsonResponse({"error": "You must be logged in or use an API key to perform this action."})
            apikey = db.apikeys.find_one({"key": key})
            if not apikey:
                return jsonResponse({"error": "Unrecognized API key."})
            user = User.objects.get(id=apikey["uid"])
            if not user.is_staff:
                return jsonResponse({"error": "Only Sefaria Moderators can add announcements."})

            payload = json.loads(request.POST.get("json"))
            try:
                GlobalNotification(payload).save()
                return jsonResponse({"status": "ok"})
            except AssertionError as e:
                return jsonResponse({"error": str(e)})

        elif request.user.is_staff:

            @csrf_protect
            def protected_post(request):
                payload = json.loads(request.POST.get("json"))
                try:
                    GlobalNotification(payload).save()
                    return jsonResponse({"status": "ok"})
                except AssertionError as e:
                    return jsonResponse({"error": str(e)})

            return protected_post(request)
        else:
            return jsonResponse({"error": "Unauthorized"})

    elif request.method == "DELETE":
        if not gid:
            return jsonResponse({"error": "No post id given for deletion."})
        if request.user.is_staff:

            @csrf_protect
            def protected_post(request):
                GlobalNotification().load_by_id(gid).delete()
                return jsonResponse({"status": "ok"})

            return protected_post(request)
        return jsonResponse({"error": "Unauthorized"})


@catch_error_as_json
def notifications_api(request):
    """
    API for retrieving user notifications.
    """
    if not request.user.is_authenticated:
        return jsonResponse({"error": "You must be logged in to access your notifications."})

    page = int(request.GET.get("page", 0))
    page_size = int(request.GET.get("page_size", 10))
    scope = str(request.GET.get("scope", VOICES_MODULE))

    notifications = NotificationSet().recent_for_user(request.user.id, limit=page_size, page=page, scope=scope)

    return jsonResponse(
        {
            "notifications": notifications.client_contents(),
            "page": page,
            "page_size": page_size,
            "count": len(notifications),
        }
    )


@catch_error_as_json
def notifications_read_api(request):
    """
    API for marking notifications as read

    Takes JSON in the "notifications" parameter of an array of
    notifcation ids as strings.
    """
    if request.method == "POST":
        notifications = request.POST.get("notifications")
        scope = request.POST.get("scope", VOICES_MODULE)

        if not notifications:
            return jsonResponse({"error": "'notifications' post parameter missing."})
        if notifications == "all":
            notificationSet = NotificationSet().unread_for_user(request.user.id, scope=scope)
            for notification in notificationSet:
                notification.mark_read().save()
        else:
            notifications = json.loads(notifications)
            for id in notifications:
                notification = Notification().load_by_id(id)
                if notification.uid != request.user.id:
                    # Only allow expiring your own notifications
                    continue
                notification.mark_read().save()

        unread_count = UserProfile(user_obj=request.user).unread_notification_count(scope=scope)

        return jsonResponse({"status": "ok", "unreadCount": unread_count})

    return jsonResponse({"error": "Unsupported HTTP method."})


@catch_error_as_json
def follow_api(request, action, uid):
    """
    API for following and unfollowing another user.
    """
    if request.method != "POST":
        return jsonResponse({"error": "Unsupported HTTP method."})

    if not request.user.is_authenticated:
        return jsonResponse({"error": "You must be logged in to follow."})

    follow = FollowRelationship(follower=request.user.id, followee=int(uid))
    if action == "follow":
        follow.follow()
    elif action == "unfollow":
        follow.unfollow()

    return jsonResponse({"status": "ok"})


@catch_error_as_json
def follow_list_api(request, kind, uid):
    """
    API for retrieving a list of followers/followees for a given user.
    """
    if kind == "followers":
        f = FollowersSet(int(uid))
    elif kind == "followees":
        f = FolloweesSet(int(uid))

    return jsonResponse(annotate_user_list(f.uids))


@catch_error_as_json
def block_api(request, action, uid):
    """
    API for following and unfollowing another user.
    """

    if request.method != "POST":
        return jsonResponse({"error": "Unsupported HTTP method."}, status=405)

    if not request.user.is_authenticated:
        return jsonResponse({"error": "You must be logged in to follow."}, status=401)

    block = BlockRelationship(blocker=request.user.id, blockee=int(uid))
    if action == "block":
        block.block()
    elif action == "unblock":
        block.unblock()

    return jsonResponse({"status": "ok"})


def background_data_api(request):
    """
    API that bundles data which we want the client to prefetch,
    but should not block initial pageload.
    """
    language = request.GET.get("locale", "english")
    # This is an API, its excluded from interfacelang middleware. There's no point in defaulting to request.interfaceLang here as its always 'english'.

    data = {}
    if request.user.is_authenticated:
        profile = UserProfile(user_obj=request.user)
        data["followRecommendations"] = profile.follow_recommendations(lang=language)
    else:
        data["followRecommendations"] = general_follow_recommendations(lang=language)

    return jsonResponse(data)


@catch_error_as_json
def texts_history_api(request, tref, lang=None, version=None):
    """
    API for retrieving history information about a given text.
    """
    if request.method != "GET":
        return jsonResponse({"error": "Unsupported HTTP method."})

    tref = Ref(tref).normal()
    refRe = "^%s$|^%s:" % (tref, tref)
    if lang and version:
        query = {"ref": {"$regex": refRe}, "language": lang, "version": version.replace("_", " ")}
    else:
        query = {"ref": {"$regex": refRe}}
    history = db.history.find(public_query(query))

    summary = {"copiers": set(), "translators": set(), "editors": set(), "reviewers": set()}
    updated = history[0]["date"].isoformat() if len(history) else "Unknown"

    for act in history:
        if act["rev_type"].startswith("edit"):
            summary["editors"].update([act["user"]])
        elif act["rev_type"] == "review":
            summary["reviewers"].update([act["user"]])
        elif act["version"] == "Sefaria Community Translation":
            summary["translators"].update([act["user"]])
        else:
            summary["copiers"].update([act["user"]])

    # Don't list copiers and translators as editors as well
    summary["editors"].difference_update(summary["copiers"])
    summary["editors"].difference_update(summary["translators"])

    for group in summary:
        uids = list(summary[group])
        names = []
        for uid in uids:
            try:
                user = User.objects.get(id=uid)
                name = "%s %s" % (user.first_name, user.last_name)
                link = user_link(uid)
            except User.DoesNotExist:
                name = "Someone"
                link = user_link(-1)
            u = {"name": name, "link": link}
            names.append(u)
        summary[group] = names

    summary["lastUpdated"] = updated

    return jsonResponse(summary, callback=request.GET.get("callback", None))


@ensure_csrf_cookie
@sanitize_get_params
def topics_page(request):
    """
    Page of all Topics
    """
    props = {
        "initialMenu": "topics",
        "initialTopic": None,
    }
    desc = (
        "Explore Jewish Texts by Topic on Sefaria"
        if request.active_module == LIBRARY_MODULE
        else "Explore Source Sheets by Topic on Sefaria"
    )
    return render_template(
        request,
        "base.html",
        props,
        {
            "title": get_page_title("Topics", module=request.active_module),
            "desc": _(desc),
        },
    )


def topic_page_b(request, slug):
    return topic_page(request, slug, test_version="b")


@ensure_csrf_cookie
@sanitize_get_params
def topic_page(request, slug, test_version=None):
    """
    Page of an individual Topic
    """
    from django_topics.utils import get_topic_pool_name_for_module

    slug = SluggedAbstractMongoRecord.normalize_slug(slug)
    topic_obj = Topic.init(slug)

    # Get the actual pool name that should be used for this active_module
    expected_pool_name = get_topic_pool_name_for_module(request.active_module)

    if topic_obj is None or expected_pool_name not in topic_obj.get_pools():
        raise Http404

    short_lang = get_short_lang(request.interfaceLang)
    desc = title = ""
    short_title = topic_obj.get_primary_title(short_lang)
    title = get_page_title(short_title, module=request.active_module, page_type=PageTypes.TOPIC)
    if request.active_module == LIBRARY_MODULE:
        desc = _("Jewish texts about %(topic)s from Torah, Talmud and other sources in Sefaria's library.") % {
            "topic": short_title
        }
    elif request.active_module == VOICES_MODULE:
        desc = _("Source Sheets about %(topic)s from Torah, Talmud and other sources in Sefaria's library.") % {
            "topic": short_title
        }

    topic_desc = getattr(topic_obj, "description", {}).get(short_lang, "")
    if topic_desc is not None:
        desc += " " + topic_desc

    props = {
        "initialMenu": "topics",
        "initialTopic": slug,
        "initialTab": urllib.parse.unquote(request.GET.get("tab", "notable-sources")),
        "initialTopicSort": urllib.parse.unquote(request.GET.get("sort", "Relevance")),
        "initialTopicTitle": {"en": topic_obj.get_primary_title("en"), "he": topic_obj.get_primary_title("he")},
        "topicData": _topic_page_data(slug, request.interfaceLang),
    }

    if test_version is not None:
        props["topicTestVersion"] = test_version

    return render_template(
        request,
        "base.html",
        props,
        {
            "title": title,
            "desc": desc,
            "noindex": not topic_obj.should_display(min_sources=MIN_SOURCES_FOR_TOPIC_DISPLAY, textual_only=True),
        },
    )


@catch_error_as_json
def topics_list_api(request):
    """
    API used by the topics A-Z page.
    """
    limit = int(request.GET.get("limit", 1000))
    minify = bool(int(request.GET.get("minify", 1)))
    all_topics = get_all_topics(
        limit, active_module=request.active_module, min_sources=MIN_SOURCES_FOR_TOPIC_DISPLAY, textual_only=True
    )
    all_topics_json = []
    for topic in all_topics:
        topic_json = topic.contents(minify=minify, with_html=True)
        topic_json["titles"] = topic.titles
        all_topics_json.append(topic_json)
    response = jsonResponse(all_topics_json, callback=request.GET.get("callback", None))
    response["Cache-Control"] = "max-age=3600"
    return response


@catch_error_as_json
def author_indexes_api(request, author_slug):
    if request.method != "GET":
        return jsonResponse({"error": "This API only accepts GET requests."}, status=405)
    include_aggregations = bool(int(request.GET.get("include_aggregations", False)))
    include_descriptions = bool(int(request.GET.get("include_descriptions", False)))
    response = get_author_indexes(
        author_slug,
        include_aggregations=include_aggregations,
        include_descriptions=include_descriptions,
    )
    if response is None:
        return jsonResponse({"error": f"Author slug '{author_slug}' does not exist"}, status=404)
    return jsonResponse(response, callback=request.GET.get("callback", None))


@staff_member_required
def generate_topic_prompts_api(request, slug: str):
    if request.method == "POST":
        task_ids = []
        from sefaria.helper.llm.tasks.topic_prompts import generate_and_save_topic_prompts
        from sefaria.helper.llm.topic_prompt import get_ref_context_hints_by_lang

        topic = Topic.init(slug)
        post_body = json.loads(request.body)
        ref_topic_links = post_body.get("ref_topic_links")
        for lang, ref__context_hints in get_ref_context_hints_by_lang(ref_topic_links).items():
            orefs, context_hints = zip(*ref__context_hints)
            task_ids.append(generate_and_save_topic_prompts(lang, topic, orefs, context_hints).id)
        return celeryResponse(task_ids)
    return jsonResponse({"error": "This API only accepts POST requests."})


def rebuild_full_auto_completer_across_servers():
    """
    Rebuilds the full auto completer locally and, when this server cannot serve
    completion traffic itself (DISABLE_AUTOCOMPLETER), bumps GenCache's counter so the name
    service picks it up. When this server holds its own completers the rebuild stays local
    rather than triggering a fleet-wide build.
    """
    library.build_full_auto_completer()
    if DISABLE_AUTOCOMPLETER:
        gen_cache.mark_fresh("full_auto_completer")


@staff_member_required
def add_new_topic_api(request):
    if request.method == "POST":
        data = json.loads(request.POST["json"])
        isTopLevelDisplay = data["category"] == Topic.ROOT
        t = Topic({"slug": "", "isTopLevelDisplay": isTopLevelDisplay, "data_source": "sefaria", "numSources": 0})
        titles = data.get("titles")
        if titles:
            t.set_titles(titles)
        t.set_slug_to_primary_title()
        if not isTopLevelDisplay:  # not Top Level so create an IntraTopicLink to category
            new_link = IntraTopicLink(
                {
                    "toTopic": data["category"],
                    "fromTopic": t.slug,
                    "linkType": "displays-under",
                    "dataSource": "sefaria",
                }
            )
            new_link.save()

        if data["category"] == "authors":
            t = update_authors_place_and_time(t, **data)

        t.description_published = True
        t.data_source = (
            "sefaria"  # any topic edited manually should display automatically in the TOC and this flag ensures this
        )
        if "description" in data:
            t.change_description(data["description"], data.get("categoryDescription", None))

        if "image" in data:
            t.image = data["image"]

        t.save()
        with build_pathway("topic_admin"):
            rebuild_full_auto_completer_across_servers()
            library.get_topic_toc(rebuild=True)
            library.get_topic_toc_json(rebuild=True)
            library.get_topic_toc_category_mapping(rebuild=True)

        def protected_index_post(request):
            return jsonResponse(t.contents())

        return protected_index_post(request)


@staff_member_required
def delete_topic(request, topic):
    if request.method == "DELETE":
        topic_obj = Topic().load({"slug": topic})
        if topic_obj:
            topic_obj.delete()
            with build_pathway("topic_admin"):
                rebuild_full_auto_completer_across_servers()
                library.get_topic_toc(rebuild=True)
                library.get_topic_toc_json(rebuild=True)
                library.get_topic_toc_category_mapping(rebuild=True)
            return jsonResponse({"status": "OK"})
        return jsonResponse({"error": f"Topic {topic} doesn't exist"})
    return jsonResponse({"error": "This API only accepts DELETE requests."})


@catch_error_as_json
def topics_api(request, topic, v2=False):
    """
    API to get data or edit data for an existing topic
    """
    if request.method == "GET":
        with_html = bool(int(request.GET.get("with_html", False)))
        with_links = bool(int(request.GET.get("with_links", False)))
        annotate_links = bool(int(request.GET.get("annotate_links", False)))
        group_related = bool(int(request.GET.get("group_related", False)))
        with_refs = bool(int(request.GET.get("with_refs", False)))
        annotate_time_period = bool(int(request.GET.get("annotate_time_period", False)))
        with_indexes = bool(int(request.GET.get("with_indexes", False)))
        ref_link_type_filters = set(
            filter(lambda x: len(x) > 0, request.GET.get("ref_link_type_filters", "").split("|"))
        )
        response = get_topic(
            v2,
            topic,
            request.interfaceLang,
            with_html=with_html,
            with_links=with_links,
            annotate_links=annotate_links,
            with_refs=with_refs,
            group_related=group_related,
            annotate_time_period=annotate_time_period,
            ref_link_type_filters=ref_link_type_filters,
            with_indexes=with_indexes,
        )
        return jsonResponse(response, callback=request.GET.get("callback", None))
    if request.method == "POST":
        if not request.user.is_staff:
            return jsonResponse(
                {
                    "error": "Adding topics is locked.<br><br>Please email hello@sefaria.org if you believe edits are needed."
                }
            )
        topic_data = json.loads(request.POST["json"])
        topic = Topic().load({"slug": topic_data["origSlug"]})
        topic_data["manual"] = True
        author_status_changed = (topic_data["category"] == "authors") ^ (topic_data["origCategory"] == "authors")
        with build_pathway("topic_admin"):
            topic = update_topic(topic, **topic_data)
            if author_status_changed:
                rebuild_full_auto_completer_across_servers()

        def protected_index_post(request):
            return jsonResponse(topic.contents())

        return protected_index_post(request)


@catch_error_as_json
def topic_graph_api(request, topic):
    link_type = request.GET.get("link-type", "is-a")
    max_depth = int(request.GET.get("max-depth", -1))
    if max_depth == -1:
        max_depth = None
    topic_obj = Topic.init(topic)

    if topic_obj is None:
        response = {"error": f"Topic slug {topic} does not exist"}
    else:
        topics, links = topic_obj.topics_and_links_by_link_type_recursively(linkType=link_type, max_depth=max_depth)
        response = {"topics": [t.contents() for t in topics], "links": [l.contents() for l in links]}
    return jsonResponse(response, callback=request.GET.get("callback", None))


@catch_error_as_json
def topic_pool_api(request, pool_name):
    from django_topics.models import Topic as DjangoTopic
    from django_topics.utils import get_topic_pool_name_for_module

    # Map the pool_name to the correct topic pool based on active_module
    # If pool_name is 'voices', we need to use 'sheets' pool
    expected_pool_name = get_topic_pool_name_for_module(pool_name)

    n_samples = int(request.GET.get("n"))
    order = request.GET.get("order", "random")
    topic_slugs = DjangoTopic.objects.sample_topic_slugs(order, expected_pool_name, n_samples)
    response = [Topic.init(slug).contents() for slug in topic_slugs]
    return jsonResponse(response, callback=request.GET.get("callback", None))


@catch_error_as_json
def featured_topic_api(request):
    from django_topics.models import TopicOfTheDay

    lang = request.GET.get("lang")
    featured_topic = TopicOfTheDay.objects.get_featured_topic(lang)
    if not featured_topic:
        return jsonResponse({"error": f'No featured topic found for lang "{lang}"'}, status=404)
    mongo_topic = Topic.init(featured_topic.topic.slug)
    response = {"topic": mongo_topic.contents(), "date": featured_topic.start_date.isoformat()}
    return jsonResponse(response)


def trending_topics_api(request):
    from sefaria.helper.topic import get_trending_topics

    n = int(request.GET.get("n"))
    pool_name = request.GET.get("pool", None)

    trending_slugs = get_trending_topics(n * n)
    # Bulk loading of topics (for better performance) then sorting them:
    loaded_topics = TopicSet({"slug": {"$in": trending_slugs}}).array()
    trending_order_map = {slug: index for index, slug in enumerate(trending_slugs)}
    sorted_loaded_topics = sorted(loaded_topics, key=lambda x: trending_order_map.get(x.slug, float("inf")))
    trending_topics = [
        topic.contents()
        for topic in sorted_loaded_topics
        if topic and (not pool_name or pool_name in topic.get_pools())
    ]
    return jsonResponse(trending_topics[:n])


@staff_member_required
def reorder_topics(request):
    topics = json.loads(request.POST["json"]).get("topics", [])
    results = []
    for display_order, t in enumerate(topics):
        topic = Topic().load({"slug": t["slug"]})
        topic.displayOrder = display_order * 10
        topic.save()
        results.append(topic.contents())
    return jsonResponse({"topics": results})


@staff_member_required()
def topic_ref_bulk_api(request):
    """
    API to bulk edit RefTopicLinks
    """
    topic_links = json.loads(request.body)
    all_links_touched = []
    for link in topic_links:
        tref = link.get("ref")
        tref = Ref(tref).normal()
        slug = link.get("toTopic")
        linkType = _CAT_REF_LINK_TYPE_FILTER_MAP["authors"][0] if AuthorTopic.init(slug) else "about"
        descriptions = link.get("descriptions", link.get("description"))
        languages = descriptions.keys()
        for language in languages:
            ref_topic_dict = edit_topic_source(
                slug,
                orig_tref=tref,
                new_tref=tref,
                linkType=linkType,
                description=descriptions[language],
                interface_lang=language,
            )
        all_links_touched.append(ref_topic_dict)
    return jsonResponse(all_links_touched)


@catch_error_as_json
def seasonal_topic_api(request):
    from django_topics.models import SeasonalTopic

    lang = request.GET.get("lang")
    cb = request.GET.get("callback", None)
    diaspora = request.GET.get("diaspora", False)

    stopic = SeasonalTopic.objects.get_seasonal_topic(lang)
    if not stopic:
        return jsonResponse({"error": f'No seasonal topic found for lang "{lang}"'}, status=404)
    mongo_topic = Topic.init(stopic.topic.slug)
    mongo_secondary_topic = Topic.init(stopic.secondary_topic.slug) if stopic.secondary_topic else None
    response = {
        "topic": mongo_topic.contents(),
        "secondary_topic": mongo_secondary_topic.contents() if mongo_secondary_topic else None,
        "display_start_date": stopic.get_display_start_date(diaspora).isoformat() if mongo_secondary_topic else None,
        "display_end_date": stopic.get_display_end_date(diaspora).isoformat() if mongo_secondary_topic else None,
        "display_date_prefix": stopic.display_date_prefix,
        "display_date_suffix": stopic.display_date_suffix,
    }
    return jsonResponse(response, callback=cb)


@catch_error_as_json
def topic_ref_api(request, tref):
    """
    API to get RefTopicLinks, as well as creating, editing, and deleting of RefTopicLinks
    """
    try:
        data = request.GET if request.method in ["DELETE", "GET"] else json.loads(request.POST.get("json"))
    except Exception:
        data = json.loads(request.body)
    slug = data.get("topic")
    interface_lang = get_short_lang(data.get("interface_lang"))
    tref = Ref(tref).normal()  # normalize input
    linkType = _CAT_REF_LINK_TYPE_FILTER_MAP["authors"][0] if AuthorTopic.init(slug) else "about"
    annotate = bool(int(data.get("annotate", False)))

    if request.method == "GET":
        response = get_topics_for_ref(tref, request.interfaceLang, annotate)
        return jsonResponse(response, callback=request.GET.get("callback", None))
    if not request.user.is_staff:
        return jsonResponse({"error": "Only moderators can connect edit topic sources."})
    if request.method == "DELETE":
        return jsonResponse(delete_ref_topic_link(tref, slug, linkType, interface_lang))
    if request.method == "POST":
        description = data.get("description", {})
        creating_new_link = data.get("is_new", True)
        new_tref = Ref(
            data.get("new_ref", tref)
        ).normal()  # `new_tref` is only present when editing (`creating_new_link` is False)
        ref_topic_dict = edit_topic_source(
            slug,
            orig_tref=tref,
            new_tref=new_tref,
            creating_new_link=creating_new_link,
            linkType=linkType,
            description=description,
            interface_lang=interface_lang,
        )
        return jsonResponse(ref_topic_dict)


@staff_member_required
def reorder_sources(request):
    sources = json.loads(request.body).get("sources", [])
    slug = request.GET.get("topic")
    lang = get_short_lang(request.GET.get("lang"))
    return jsonResponse(update_order_of_topic_sources(slug, sources, request.user.id, lang=lang))


_CAT_REF_LINK_TYPE_FILTER_MAP = {
    "authors": ["popular-writing-of"],
}


def _topic_page_data(topic, lang):
    _topic_data(topic=topic, lang=lang, annotate_time_period=True)


def _topic_data(**kwargs):
    cat = library.get_topic_toc_category_mapping().get(topic, None)
    ref_link_type_filters = _CAT_REF_LINK_TYPE_FILTER_MAP.get(cat, ["about", "popular-writing-of"])

    response = get_topic(True, ref_link_type_filters=ref_link_type_filters, **kwargs)
    return response


@catch_error_as_json
def bulk_topic_api(request):
    """
    Use POST because topic_slug_list can be very large when used for search topic filters
    :param request:
    :return:
    """
    if request.method == "POST":
        minify = request.GET.get("minify", False)
        postJSON = request.POST.get("json")
        topic_slug_list = json.loads(postJSON)
        response = [t.contents(minify=minify) for t in get_bulk_topics(topic_slug_list)]
        return jsonResponse(response, callback=request.GET.get("callback", None))


@catch_error_as_json
def recommend_topics_api(request, ref_list=None):
    """
    API to receive recommended topics for list of strings `refs`.
    """
    if request.method == "GET":
        refs = [Ref(ref).normal() for ref in ref_list.split("+")] if ref_list else []

    elif request.method == "POST":
        postJSON = request.POST.get("json")
        if not postJSON:
            return jsonResponse({"error": "No post JSON."})
        refs = json.loads(postJSON)

    response = {"topics": recommend_topics(refs)}
    response = jsonResponse(response, callback=request.GET.get("callback", None))
    return response


@api_view(["GET"])
@catch_error_as_json
def portals_api(request, slug):
    """
    API to get data for a Portal object by slug
    """
    portal = Portal.init(slug)
    return jsonResponse(portal.contents(), callback=request.GET.get("callback", None))


@login_required
@ensure_csrf_cookie
@sanitize_get_params
def global_activity(request, page=1):
    """
    Recent Activity page listing all recent actions and contributor leaderboards.
    """
    page = int(page)
    page_size = 100

    if page > 40:
        return render_template(
            request,
            "static/generic.html",
            None,
            {
                "title": "Activity Unavailable",
                "content": "You have requested a page deep in Sefaria's history.<br><br>For performance reasons, this page is unavailable. If you need access to this information, please <a href='mailto:hello@sefaria.org'>email us</a>.",
            },
        )

    if "api" in request.GET:
        q = {}
    else:
        q = {"method": {"$ne": "API"}}

    filter_type = request.GET.get("type", None)
    activity, page = get_maximal_collapsed_activity(query=q, page_size=page_size, page=page, filter_type=filter_type)

    next_page = page + 1 if page else None
    next_page = "/activity/%d" % next_page if next_page else None
    next_page = "%s?type=%s" % (next_page, filter_type) if next_page and filter_type else next_page

    email = request.user.email if request.user.is_authenticated else False
    return render_template(
        request,
        "activity.html",
        None,
        {
            "activity": activity,
            "filter_type": filter_type,
            "email": email,
            "next_page": next_page,
            "he": request.interfaceLang == "hebrew",  # to make templates less verbose
        },
    )


@login_required
@ensure_csrf_cookie
@sanitize_get_params
def user_activity(request, slug, page=1):
    """
    Recent Activity page for a single user.
    """
    page = int(page) if page else 1
    page_size = 100

    try:
        profile = UserProfile(slug=slug)
    except Exception:
        raise Http404

    if page > 40:
        return render_template(
            request,
            "static/generic.html",
            None,
            {
                "title": "Activity Unavailable",
                "content": "You have requested a page deep in Sefaria's history.<br><br>For performance reasons, this page is unavailable. If you need access to this information, please <a href='mailto:hello@sefaria.org'>email us</a>.",
            },
        )

    q = {"user": profile.id}
    filter_type = request.GET.get("type", None)
    activity, page = get_maximal_collapsed_activity(query=q, page_size=page_size, page=page, filter_type=filter_type)

    next_page = page + 1 if page else None
    next_page = "/activity/%d" % next_page if next_page else None
    next_page = "%s?type=%s" % (next_page, filter_type) if next_page and filter_type else next_page

    email = request.user.email if request.user.is_authenticated else False
    return render_template(
        request,
        "activity.html",
        None,
        {
            "activity": activity,
            "filter_type": filter_type,
            "profile": profile,
            "for_user": True,
            "email": email,
            "next_page": next_page,
            "he": request.interfaceLang == "hebrew",  # to make templates less verbose
        },
    )


@login_required
@ensure_csrf_cookie
@sanitize_get_params
def segment_history(request, tref, lang, version, page=1):
    """
    View revision history for the text segment named by ref / lang / version.
    """
    try:
        oref = Ref(tref)
    except InputError:
        raise Http404

    page = int(page)
    nref = oref.normal()

    version = version.replace("_", " ")
    version_record = Version().load({"title": oref.index.title, "versionTitle": version, "language": lang})
    if not version_record:
        raise Http404(
            f"We do not have a version of {oref.index.title} called '{version}'.  Please use the menu to find the text you are looking for."
        )
    filter_type = request.GET.get("type", None)
    history = text_history(oref, version, lang, filter_type=filter_type, page=page)

    next_page = page + 1 if page else None
    next_page = "/activity/%s/%s/%s/%d" % (nref, lang, version, next_page) if next_page else None
    next_page = "%s?type=%s" % (next_page, filter_type) if next_page and filter_type else next_page

    email = request.user.email if request.user.is_authenticated else False
    return render_template(
        request,
        "activity.html",
        None,
        {
            "activity": history,
            "single": True,
            "ref": nref,
            "lang": lang,
            "version": version,
            "versionTitleInHebrew": getattr(version_record, "versionTitleInHebrew", version_record.versionTitle),
            "email": email,
            "filter_type": filter_type,
            "next_page": next_page,
            "he": request.interfaceLang == "hebrew",  # to make templates less verbose
        },
    )


# Each page is an $or of $regex clauses over history with a skip of (page - 1) * 100: 100 pages bound the skip at ~10,000 rows.
SEGMENT_HISTORY_MAX_PAGE = 100


@catch_error_as_json
def segment_history_api(request, tref, lang, version):
    """
    JSON twin of segment_history (the revision history page, templates/activity.html), for the new reader:
    GET /api/activity/<tref>/<lang>/<version>?type=<filter>&page=<n>. Each item carries what the template's filters computed
    (the user's name and profile URL, refs' Hebrew names and URLs, the version's Hebrew title); `new` / `old` are passed through
    as JSON for the "details" of index and term changes.
    """
    from sefaria.model.user_profile import public_user_data

    if request.method != "GET":
        return jsonResponse({"error": "Unsupported HTTP method."}, status=405)
    # Signed in only, as the page (segment_history is @login_required, which sends a signed-out visitor to /login?next=).
    if not request.user.is_authenticated:
        response = jsonResponse({"error": "You must be signed in to see revision history."}, status=401)
        patch_cache_control(response, private=True, no_store=True)
        return response
    # `page` counts from 1, in pages of 100 (text_history)
    try:
        page = int(request.GET.get("page", 1))
    except ValueError:
        page = 0
    if not 1 <= page <= SEGMENT_HISTORY_MAX_PAGE:
        return jsonResponse({"error": f"page must be a whole number from 1 to {SEGMENT_HISTORY_MAX_PAGE}."}, status=400)
    # An unknown ref or version is a 404, as on the page (segment_history raises Http404), so the new reader hands the address
    # to Django like any other 404 (reader-next/src/lib/activity/segment-history.ts), rather than the 200 {"error"} that
    # catch_error_as_json gives other InputErrors.
    try:
        oref = Ref(tref)
    except InputError:
        return jsonResponse({"error": f"Unknown ref: {tref}"}, status=404)
    version = version.replace("_", " ")
    version_record = Version().load({"title": oref.index.title, "versionTitle": version, "language": lang})
    if not version_record:
        return jsonResponse(
            {"error": f"We do not have a version of {oref.index.title} called '{version}'."}, status=404
        )
    filter_type = request.GET.get("type") or None
    history = text_history(oref, version, lang, filter_type=filter_type, page=page)

    he_versions = {}

    def he_version(title):
        if title not in he_versions:
            v = Version().load({"versionTitle": title})
            he_versions[title] = getattr(v, "versionTitleInHebrew", title) if v else title
        return he_versions[title]

    def ref_obj(r):
        if not r:
            return None
        try:
            o = Ref(r)
            return {"en": r, "he": re.sub(r"\d+(-\d+)?", "", o.he_normal()), "url": "/" + o.url()}
        except Exception:
            return {"en": r, "he": r, "url": None}

    def plain(x):
        return json.loads(json.dumps(x, default=str)) if x is not None else None

    items = []
    for a in history:
        new, old = a.get("new") or {}, a.get("old") or {}
        refs = (new.get("refs") or old.get("refs") or []) if isinstance(new, dict) and isinstance(old, dict) else []
        items.append(
            {
                "rev_type": a.get("rev_type"),
                "date": a["date"].isoformat() if a.get("date") else None,
                "user": {k: v for k, v in public_user_data(a.get("user")).items() if k in ("name", "profileUrl")}
                if a.get("user")
                else None,
                "method": a.get("method"),
                "ref": ref_obj(a.get("ref")),
                "title": ref_obj(a.get("title")) if a.get("title") else None,
                "version": a.get("version"),
                "versionHe": he_version(a["version"]) if a.get("version") else None,
                "language": a.get("language"),
                "diff_html": a.get("diff_html"),
                "history_url": a.get("history_url"),
                "summary": bool(a.get("summary")),
                "updates_count": a.get("updates_count"),
                "linkRefs": [ref_obj(r) for r in refs[:2]],
                "noteRef": ref_obj(new.get("ref") or old.get("ref"))
                if isinstance(new, dict) and "note" in (a.get("rev_type") or "")
                else None,
                "new": plain(new),
                "old": plain(old),
                "score": a.get("score"),
                "comment": a.get("comment"),
                "sheet": a.get("sheet"),
            }
        )
    response = jsonResponse(
        {
            "ref": oref.normal(),
            "heRef": oref.he_normal(),
            "url": "/" + oref.url(),
            "lang": lang,
            "version": version,
            "versionTitleInHebrew": getattr(version_record, "versionTitleInHebrew", version_record.versionTitle),
            "filterType": filter_type,
            "page": page,
            "hasMore": len(history) >= 100 and page < SEGMENT_HISTORY_MAX_PAGE,
            "items": items,
        }
    )
    patch_cache_control(response, private=True)  # for signed-in readers only: never in a shared cache
    return response


@catch_error_as_json
def revert_api(request, tref, lang, version, revision):
    """
    API for reverting a text segment to a previous revision.
    """
    if not request.user.is_authenticated:
        return jsonResponse({"error": "You must be logged in to revert changes."})

    if request.method != "POST":
        return jsonResponse({"error": "Unsupported HTTP method."})

    revision = int(revision)
    version = version.replace("_", " ")
    oref = Ref(tref)

    new_text = text_at_revision(oref.normal(), version, lang, revision)

    tracker.modify_text(request.user.id, oref, version, lang, new_text, type="revert")

    return jsonResponse({"status": "ok"})


@login_required
def leaderboard(request):
    return render_template(
        request,
        "leaderboard.html",
        None,
        {
            "leaders": top_contributors(),
            "leaders30": top_contributors(30),
            "leaders7": top_contributors(7),
            "leaders1": top_contributors(1),
        },
    )


@ensure_csrf_cookie
@sanitize_get_params
def user_profile(request, username):
    """
    User's profile page.
    """
    requested_profile = UserProfile(slug=username)
    if requested_profile.user is None:
        raise Http404
    if not requested_profile.user.is_active:
        raise Http404("Profile is inactive.")

    owner_of_profile = request.user.is_authenticated and request.user.id == requested_profile.id

    tab = request.GET.get("tab", "sheets")
    props = {
        "initialMenu": "profile",
        "initialProfile": requested_profile.to_api_dict(basic=not owner_of_profile),
        "initialTab": tab,
    }
    title = get_page_title(requested_profile.full_name, module=request.active_module, page_type=PageTypes.PROFILE)
    desc = _("%(full_name)s is on Sefaria. Follow to view their public source sheets, notes and translations.") % {
        "full_name": requested_profile.full_name
    }
    return render_template(
        request,
        "base.html",
        props,
        {
            "title": title,
            "desc": desc,
        },
    )


@catch_error_as_json
def profile_api(request, slug=None):
    """
    API for user profiles.
    """
    if request.method == "GET":
        profile = UserProfile(slug=slug)
        if not slug or profile.id is None:
            raise Http404("Please Supply a valid user identification")
        owner_of_profile = request.user.is_authenticated and request.user.id == profile.id
        return jsonResponse(profile.to_api_dict(basic=not owner_of_profile))

    if request.method == "POST":
        # The POST only works for the logged in user, which is more common for a website view rather than API.
        # If the API were to be consistent, we might need to add ability to post updates for any user,
        # and of course limit authorization on who can do that
        if not request.user.is_authenticated:
            return jsonResponse({"error": _("You must be logged in to update your profile.")})

        profileJSON = request.POST.get("json")
        if not profileJSON:
            return jsonResponse({"error": "No post JSON."})
        profileUpdate = json.loads(profileJSON)
        # Donor status is recorded only from verified webhooks (sefaria/donors/), and
        # is_sustainer only by the CRM sync. Without this, any logged-in user could POST
        # {"donor_status": "donor"} or {"is_sustainer": true} and be targeted as a donor, or
        # store a non-date that would break the donor task's date comparison.
        for donor_field in ("donor_status", "became_donor_at", "is_sustainer"):
            profileUpdate.pop(donor_field, None)
        # Written only by the CRM code: it says which Salesforce record is this account's, so a posted one could point
        # updates at somebody else's record.
        profileUpdate.pop("sf_app_user_id", None)
        # TEMPORARY (goes with the experiments framework): legacy handling of the
        # `experiments` field.
        if "experiments" in profileUpdate and not user_has_experiments(request.user):
            profileUpdate.pop("experiments", None)

        drop_developer_settings(profileUpdate.get("settings"))
        # Library host only (the switch is on the Library's account settings); a Voices request is handled as before
        reader_choice_posted = reader_choice.on_library(request) and reader_choice.SETTING_KEY in profileUpdate.get(
            "settings", {}
        )
        if reader_choice_posted:
            profileUpdate["settings"][reader_choice.SETTING_KEY] = reader_choice.normalize(
                profileUpdate["settings"][reader_choice.SETTING_KEY]
            )
            # the new reader only for whom the audience includes (remote config feature.reader.optin.audience)
            if profileUpdate["settings"][
                reader_choice.SETTING_KEY
            ] == reader_choice.NEXT and not reader_choice.may_use_next(request.user, request):
                profileUpdate["settings"].pop(reader_choice.SETTING_KEY)
                reader_choice_posted = False

        for la_key in (library_assistant.SETTING_KEY, library_assistant.FLOATING_BUTTON_HIDDEN_KEY):
            if la_key in profileUpdate.get("settings", {}):
                # Public endpoint — coerce so a posted "false" can't read as truthy.
                profileUpdate["settings"][la_key] = library_assistant.normalize(profileUpdate["settings"][la_key])
        # Keep only a valid siddur choice; an explicit empty one removes the saved choice.
        clear_siddur_choice = siddur_helper.clean_settings_update(profileUpdate.get("settings")) is siddur_helper.CLEAR

        profile = UserProfile(id=request.user.id)
        la_was_enabled = library_assistant.is_enabled(profile)
        profile.update(profileUpdate)
        if clear_siddur_choice:
            siddur_helper.clear_choice(profile)
        library_assistant.show_floating_button_if_turned_on(profile, la_was_enabled)

        error = profile.errors()
        # TODO: should validation not need to be called manually? maybe inside the save
        if error:
            return jsonResponse({"error": error})
        profile.save()
        # TEMPORARY (goes with the experiments framework): keep the Postgres
        # whitelist row in sync for the still-whitelisted `experiments` field.
        if "experiments" in profileUpdate:
            _set_user_experiments(request.user, profile.experiments)
        response = jsonResponse(profile.to_mongo_dict())
        # the choice of reader takes effect through its cookie, which nginx routes page requests by
        if reader_choice_posted and reader_choice.available():
            reader_choice.apply_cookie(response, request, profile.settings[reader_choice.SETTING_KEY])
        return response

    return jsonResponse({"error": "Unsupported HTTP method."})


@catch_error_as_json
def experiments_opt_in_api(request):
    """
    API endpoint for users to self-enroll in the experiments whitelist.
    This enables the experiments toggle in their settings menu.

    TEMPORARY (goes with the experiments framework): no first-party caller.
    """
    if request.method != "POST":
        return jsonResponse({"error": "Unsupported HTTP method."})
    if not request.user.is_authenticated:
        return jsonResponse({"error": _("You must be logged in to join experiments.")})
    _set_user_experiments(request.user, True)
    return jsonResponse({"status": "ok"})


def library_assistant_api(request):
    """
    GET /api/library-assistant: whether the signed-in reader gets the Library Assistant, and the token that names them to it.

    For clients that do not render through base_props (the new reader, reader-next/src/lib/assistant/access.ts): the same rule
    (library_assistant.is_enabled) and the same token (build_chatbot_user_token with CHATBOT_USER_ID_SECRET) as the page props.
    The client chooses the build and API itself (?chatbot_version=, CHATBOT_API_BASE_URL). Never cached: it names the reader.

    Returns {"enabled": bool, "userToken": str | None, "isModerator": bool, "floatingButtonHidden": bool}. floatingButtonHidden
    is the reader's saved "Hide Ask button" choice (library_assistant.is_floating_button_hidden, base_props'
    chatbot_hide_launcher); always False when the assistant is off for them or they are signed out.
    """
    if request.method != "GET":
        response = jsonResponse({"error": "Unsupported HTTP method."}, status=405)
        patch_cache_control(response, private=True, no_store=True)
        return response
    enabled, token, floating_button_hidden = False, None, False
    if request.user.is_authenticated:
        profile = UserProfile(user_obj=request.user)
        if library_assistant.is_enabled(profile):
            token = build_chatbot_user_token(request.user.id, CHATBOT_USER_ID_SECRET)
            enabled = token is not None
            floating_button_hidden = enabled and library_assistant.is_floating_button_hidden(profile)
    response = jsonResponse(
        {
            "enabled": enabled,
            "userToken": token,
            "isModerator": bool(request.user.is_authenticated and request.user.is_staff),
            "floatingButtonHidden": floating_button_hidden,
        }
    )
    patch_cache_control(response, private=True, no_store=True)
    return response


@ensure_csrf_cookie  # a GET hands a signed-out reader with no csrftoken yet the cookie its POST needs (answers are private)
@catch_error_as_json
def reader_choice_api(request):
    """
    /api/reader-choice: which reader this browser gets (the legacy one or the new one), read and switched without a legacy page
    (account settings stays the other place to switch).

    GET answers {"available", "canChooseNext", "reader", "saved"}:
      available      this deployment offers the choice (READER_OPTIN, chart nodejs.mode "optin")
      disabled       the kill switch (remote config feature.reader.next.disabled) is on: nobody gets the new reader
      canChooseNext  this user may switch to the new reader (signed in, and staff unless the remote-config audience is "all")
      reader         what this browser gets now: "next" when it holds the routing cookie, else "classic"
      saved          the signed-in user's stored choice ("next" / "classic"), null when they never chose or are signed out

    Every answer sets the csrftoken cookie if the browser has none (ensure_csrf_cookie): GET first, then POST.

    POST {"reader": "classic" | "legacy" | "next", "via"?: "social"} (JSON body, or a form field), with the CSRF token (X-CSRFToken):
      - "classic" (alias "legacy") always works, signed in or out: the response clears the cookie, and a signed-in user's
        profile records the choice so other browsers follow at their next sign-in;
      - "next" only when available and canChooseNext (else 403; while the kill switch is on the 403 says so and carries
        "disabled": true): the response sets the cookie and the profile records it.
      - "next" with "via": "social" (a Social page opts its reader in): for any signed-in user while available and the kill switch
        is off, audience or not; the profile records it with ``reader_version_via: "social"``, which puts them in the audience for
        good (sefaria/helper/reader_choice.py). Signed out: 403 (Social's own cookie, reader_social, keeps them on the new reader).
      Answers {"reader": <the choice>, "saved": <whether a profile recorded it>}; 400 for any other value.

    Never cached: the answer is this browser's.
    """
    if request.method == "GET":
        saved = None
        if request.user.is_authenticated:
            saved = (UserProfile(id=request.user.id).settings or {}).get(reader_choice.SETTING_KEY)
        response = jsonResponse(
            {
                "available": reader_choice.available(),
                "disabled": reader_choice.next_disabled(),
                "canChooseNext": reader_choice.may_use_next(request.user, request),
                "reader": reader_choice.NEXT
                if request.COOKIES.get(reader_choice.COOKIE_NAME) == reader_choice.NEXT
                else reader_choice.CLASSIC,
                "saved": saved if saved in (reader_choice.NEXT, reader_choice.CLASSIC) else None,
            }
        )
    elif request.method == "POST":
        posted = request.POST.get("reader")
        via = request.POST.get("via")
        if posted is None and request.content_type == "application/json":
            try:
                body = json.loads(request.body)
            except ValueError:
                body = None
            posted = body.get("reader") if isinstance(body, dict) else None
            via = body.get("via") if isinstance(body, dict) else None
        choice = reader_choice.parse_choice(posted)
        via_social = choice == reader_choice.NEXT and via == reader_choice.VIA_SOCIAL
        if choice is None:
            response = jsonResponse({"error": 'Send "reader": "classic" or "next".'}, status=400)
        elif choice == reader_choice.NEXT and reader_choice.available() and reader_choice.next_disabled():
            response = jsonResponse(
                {"error": "The new reader is switched off for now. Please use the classic reader.", "disabled": True},
                status=403,
            )
        elif via_social and reader_choice.available() and request.user.is_authenticated:
            reader_choice.opt_in_via_social(request.user, request)
            response = jsonResponse({"reader": choice, "saved": True})
            reader_choice.apply_cookie(response, request, choice)
        elif choice == reader_choice.NEXT and not reader_choice.may_use_next(request.user, request):
            response = jsonResponse({"error": "The new reader is not open to this account."}, status=403)
        else:
            saved = False
            if request.user.is_authenticated:
                profile = UserProfile(id=request.user.id)
                profile.update({"settings": {reader_choice.SETTING_KEY: choice}})
                profile.save()
                saved = True
            response = jsonResponse({"reader": choice, "saved": saved})
            reader_choice.apply_cookie(response, request, choice)
    else:
        response = jsonResponse({"error": "Unsupported HTTP method."}, status=405)
    patch_cache_control(response, private=True, no_store=True)
    return response


def enable_library_assistant(request):
    """
    Turns the Library Assistant on after a promo-driven login or registration.
    The promo CTA points login/register's ?next= here, so once authentication
    completes the user lands here; we write settings.library_assistant = True for them
    and bounce them back to where they were. On that reload the Library Assistant
    appears with no extra "Join" click. Normal logins (which don't route through here)
    are unaffected.
    """
    next_url = safe_next_url(request, request.GET.get("next"))

    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path())

    # Prevent a cross-site request from turning the setting on via GET.
    if request.headers.get("Sec-Fetch-Site") != "cross-site":
        library_assistant.set_enabled(request.user, True)

    # The register flow appends ?welcome=to-sefaria to its redirect target; forward
    # it onto the final destination so the new-user welcome still shows after the hop.
    if request.GET.get("welcome"):
        next_url = add_query_param(next_url, "welcome", request.GET["welcome"])

    return redirect(next_url)


def save_siddur_choice(request):
    """
    Saves the siddur a reader chose before logging in, then returns them to where they were.
    Modelled on enable_library_assistant: My Siddur sends an anonymous reader to login/register
    with `next` pointing here, so once authentication completes we write settings.siddur
    (the siddur's id) and redirect to the page they should land on. Under /api/ because
    Reader Next always passes /api/ to Django.
    """
    next_url = safe_next_url(request, request.GET.get("next"))

    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path())

    # A GET that writes, so it saves only the choice the reader's own browser holds: My Siddur sets
    # the visit cookie before sending a logged-out reader to login, and another site cannot set
    # it. Not Sec-Fetch-Site: after Google or Apple sign-in by redirect, the whole chain that
    # lands here counts as cross-site, and some browsers send no such header at all.
    siddur_id = request.GET.get("siddur")
    saved = False
    if siddur_id and siddur_helper.visit_choice(request) == siddur_id:
        saved = siddur_helper.set_choice(UserProfile(user_obj=request.user), siddur_id)

    # The register flow appends ?welcome=to-sefaria to its redirect target; forward
    # it onto the final destination so the new-user welcome still shows after the hop.
    if request.GET.get("welcome"):
        next_url = add_query_param(next_url, "welcome", request.GET["welcome"])

    response = redirect(next_url)
    if saved:
        # The landing page shows My Siddur's menu note from this (and clears it): only a save that went through.
        response.set_cookie(
            siddur_helper.SAVED_COOKIE, "1", max_age=300, path="/", samesite="Lax", secure=request.is_secure()
        )
    return response


def siddur_choice_api(request):
    """
    My Siddur's data for a client that has no base props (Reader Next): {"siddurId": <the reader's choice or null>,
    "siddurBooks": <the siddurim offered>}, the same two values base_props sends. The choice is the profile's when
    logged in, else the visit cookie's. Reads only; answered whether or not siddur_personalization is on, as in
    base props: the flag gates what the client shows.
    """
    profile = UserProfile(user_obj=request.user) if request.user.is_authenticated else None
    response = jsonResponse(
        {"siddurId": siddur_helper.request_choice(request, profile), "siddurBooks": siddur_helper.siddur_books_prop()}
    )
    # The answer differs per reader: no shared cache may keep it.
    response["Cache-Control"] = "private, no-store"
    return response


@catch_error_as_json
def siddur_switch_api(request):
    """
    Where a reader at `ref` lands on switching to siddur `book` (My Siddur):
    {"ref": <ref to open>, "how": same|prayer|fallback|service|book}. For `book` the ref is the
    book's title: open its table of contents. Reads only; no login needed. All the logic, and the
    only reader of the section map, is sefaria/helper/siddur_map.py.
    """
    ref, how = siddur_map.resolve_switch(request.GET.get("ref"), request.GET.get("book"))
    return jsonResponse({"ref": ref, "how": how})


@login_required
@csrf_protect
def account_user_update(request):
    """
    API for user profiles.
    """
    if not request.user.is_authenticated:
        return jsonResponse({"error": _("You must be logged in to update your profile.")})

    if request.method == "POST":
        accountJSON = request.POST.get("json")
        if not accountJSON:
            return jsonResponse({"error": "No post JSON."})
        accountUpdate = json.loads(accountJSON)
        error = None
        # some validation on post fields
        if accountUpdate["email"] != accountUpdate["confirmEmail"]:
            error = _("Email fields did not match")
        elif not request.user.check_password(accountUpdate["confirmPassword"]):
            error = _("Incorrect account password for this account")
        else:
            # get the logged in user
            uuser = UserWrapper(request.user.email)
            try:
                uuser.set_email(accountUpdate["email"])
                uuser.save()
            except Exception:
                error = uuser.errors()

            try:
                crm_mediator = CrmMediator()
                if not crm_mediator.update_user_email(accountUpdate["email"], uid=request.user.id):
                    logger.warning("failed to add user to CRM")

            except Exception as e:
                logger.warning(f"failed to add user to salesforce: {e}")

        if not error:
            return jsonResponse({"status": "ok"})
        return jsonResponse({"error": error})

    return jsonResponse({"error": "Unsupported HTTP method."})


@catch_error_as_json
def profile_follow_api(request, ftype, slug):
    if request.method == "GET":
        profile = UserProfile(slug=slug)
        follow_set = FollowersSet(profile.id) if ftype == "followers" else FolloweesSet(profile.id)
        response = [UserProfile(id=uid).to_api_dict(basic=True) for uid in follow_set.uids]
        return jsonResponse(response)
    return jsonResponse({"error": "Unsupported HTTP method."})


@staff_member_required
def topic_upload_photo(request, slug, secondary=False):
    import uuid

    from sefaria.helper.topic import (
        add_image_to_topic,
        add_secondary_image_to_topic,
        delete_image_from_topic,
        delete_secondary_image_from_topic,
    )

    if request.method == "DELETE":
        old_filename = request.GET.get("old_filename")
        if old_filename is None:
            return jsonResponse({"error": "You cannot remove an image as you haven't selected one yet."})
        old_filename = f"topics/{old_filename.split('/')[-1]}"
        GoogleStorageManager.delete_filename(old_filename, GoogleStorageManager.TOPICS_BUCKET)
        if secondary:
            delete_secondary_image_from_topic(slug)
        else:
            delete_image_from_topic(slug)
        return jsonResponse({"success": "You have successfully removed the image."})
    if request.method == "POST":
        old_filename = request.POST.get("old_filename")  # delete file from google storage if there is one there
        if old_filename:
            old_filename = f"topics/{old_filename.split('/')[-1]}"

        to_filename = f"topics/{slug}-{'secondary-' if secondary else ''}{uuid.uuid1()}.png"
        img_url = GoogleStorageManager.upload_file(
            request.FILES.get("file"), to_filename, GoogleStorageManager.TOPICS_BUCKET, old_filename=old_filename
        )
        if secondary:
            add_secondary_image_to_topic(slug, img_url)
        else:
            add_image_to_topic(slug, img_url)
        return jsonResponse({"url": img_url})
    return jsonResponse({"error": "Unsupported HTTP method."})


@catch_error_as_json
def profile_upload_photo(request):
    if not request.user.is_authenticated:
        return jsonResponse({"error": _("You must be logged in to update your profile photo.")})
    if request.method == "POST":
        now = epoch_time()

        profile = UserProfile(id=request.user.id)
        bucket_name = GoogleStorageManager.PROFILES_BUCKET
        image = Image.open(request.FILES["file"])
        old_big_pic_filename = GoogleStorageManager.get_filename_from_url(profile.profile_pic_url)
        old_small_pic_filename = GoogleStorageManager.get_filename_from_url(profile.profile_pic_url_small)

        big_pic_url = GoogleStorageManager.upload_file(
            get_resized_file(image, (250, 250)), f"{profile.slug}-{now}.png", bucket_name, old_big_pic_filename
        )
        small_pic_url = GoogleStorageManager.upload_file(
            get_resized_file(image, (80, 80)), f"{profile.slug}-{now}-small.png", bucket_name, old_small_pic_filename
        )

        profile.update({"profile_pic_url": big_pic_url, "profile_pic_url_small": small_pic_url})
        profile.save()
        return jsonResponse({"urls": [big_pic_url, small_pic_url]})
    return jsonResponse({"error": "Unsupported HTTP method."})


MAX_LEN_USER_HISTORY = 3000


@api_view(["POST"])
@catch_error_as_json
def profile_sync_api(request):
    """
    API for syncing history and settings with your profile
    Required POST fields: settings, last_sync
    POST payload should look like
    {
        settings: {..., time_stamp},
        user_history: [{...},...],
        last_sync: ...
    }
    """
    if not request.user.is_authenticated:
        return jsonResponse({"error": _("You must be logged in to update your profile.")})
    # fields in the POST req which can be synced
    syncable_fields = ["settings", "user_history"]
    if request.method == "POST":
        profile_updated = False
        post = request.POST
        now = epoch_time()
        no_return = request.GET.get("no_return", False)
        annotate = bool(int(request.GET.get("annotate", 0)))
        profile = UserProfile(id=request.user.id)
        ret = {"created": []}
        report_first_place = request.GET.get("first_place") == "1"
        had_last_place = report_first_place and profile.has_last_place()
        # sync items from request
        for field in syncable_fields:
            if field not in post:
                continue
            field_data = json.loads(post[field])
            if field == "settings":
                settings_time_stamp = field_data.pop("time_stamp")  # don't save time_stamp as a field of profile
                drop_developer_settings(field_data)
                try:
                    # mobile app is sending time_stamps as strings. for now, patch by casting server-side. can be None if user hasn't updated settings yet.
                    settings_time_stamp = 0 if settings_time_stamp is None else int(settings_time_stamp)
                except ValueError as e:
                    logger.warning(f"profile_sync_api: {e}")
                    continue
                if library_assistant.SETTING_KEY in field_data:
                    # Public endpoint — coerce so a posted "false" can't read as truthy.
                    field_data[library_assistant.SETTING_KEY] = library_assistant.normalize(
                        field_data[library_assistant.SETTING_KEY]
                    )
                # Same siddur validation as /api/profile. A client that never sends `siddur` leaves it alone.
                clear_siddur_choice = siddur_helper.clean_settings_update(field_data) is siddur_helper.CLEAR
                if settings_time_stamp > profile.attr_time_stamps[field]:
                    # this change happened after other changes in the db
                    profile.attr_time_stamps.update({field: settings_time_stamp})
                    la_was_enabled = library_assistant.is_enabled(profile)
                    settingsInDB = profile.settings
                    settingsInDB.update(field_data)
                    if clear_siddur_choice:
                        siddur_helper.clear_choice(profile)
                    profile.update({field: settingsInDB, "attr_time_stamps": profile.attr_time_stamps})
                    library_assistant.show_floating_button_if_turned_on(profile, la_was_enabled)
                    profile_updated = True
            elif field == "user_history":
                if len(field_data) > MAX_LEN_USER_HISTORY:
                    return jsonResponse(
                        {
                            "error": f"Length of user history sync too large. Maximum supported is {MAX_LEN_USER_HISTORY}."
                        }
                    )
                # oldest first (clients send newest first), so each book's newest item becomes its UserLastPlace
                for hist in reversed(field_data):
                    if "ref" not in hist:
                        logger.warning(f"Ref not in hist. History item: {hist}. User ID: {request.user.id}")
                        continue
                    try:
                        uh = profile.process_history_item(hist, now)
                        if uh:
                            ret["created"] += [uh.contents(for_api=True, annotate=annotate)]
                    except InputError:
                        # validation failed
                        continue

        if report_first_place:
            # whether this request saved the user's first ever last place
            ret["first_place"] = not had_last_place and profile.has_last_place()
        if not no_return:
            # determine return value after new history saved to include new saved and deleted saves
            # send back items after `last_sync`
            if (
                post.get("last_sync", None) == "undefined"
            ):  # in certain rare sitatuations, last_sync is literally 'undefined'. This should be equivalent to sending '0'.
                last_sync = 0
            else:
                last_sync = json.loads(post.get("last_sync", str(profile.last_sync_web)))

            uhs = profile.get_sync_history(last_sync)
            ret["last_sync"] = now
            ret["user_history"] = [uh.contents(for_api=True, annotate=False) for uh in uhs]
            ret["settings"] = profile.settings
            ret["settings"]["time_stamp"] = profile.attr_time_stamps["settings"]
            if post.get("client", "") == "web":
                # TODO: This future proofing might not work, because even if we did want to keep local history for browsers, they'd need to store last sync time locally anyway.
                # request was made from web. update last_sync on profile
                profile.update({"last_sync_web": now})
                profile_updated = True
        if profile_updated:
            profile.save()
        return jsonResponse(ret)

    return jsonResponse({"error": "Unsupported HTTP method."})


@catch_error_as_json
@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def delete_user_account_api(request):
    # Deletes the user and emails sefaria staff for followup
    if not request.user.is_authenticated:
        return jsonResponse({"error": _("You must be logged in to delete your account.")})
    uid = request.user.id
    user_email = request.user.email
    email_subject = "User Account Deletion Followup"
    email_msg = f"User {user_email} has requested deletion of his account"
    reply_email = None
    try:
        delete_user_account(uid, False)
        email_msg += "\n\n The request was completed automatically."
        reply_email = user_email
        response = jsonResponse({"status": "ok"})
    except Exception as e:
        # There are on rare occasions ForeignKeyViolation exceptions due to records in gauth_credentialsmodel or gauth_flowmodel in the sql db not getting
        # removed properly
        email_msg += (
            "\n\n The request failed to complete automatically. The user has been directed to email in his request."
        )
        logger.error(f"User {uid} deletion failed. {e}")
        response = jsonResponse({"error": "There was an error deleting the account", "user": user_email})

    EmailMultiAlternatives(
        email_subject,
        email_msg,
        from_email="Sefaria System <dev@sefaria.org>",
        to=["Sefaria <hello@sefaria.org>"],
        reply_to=[reply_email if reply_email else "hello@sefaria.org"],
    ).send()
    return response


def get_url_params_user_history(request):
    saved = request.GET.get("saved", None)
    if saved is not None:
        saved = bool(int(saved))
    secondary = request.GET.get("secondary", None)
    if secondary is not None:
        secondary = bool(int(secondary))
    last_place = request.GET.get("last_place", None)
    if last_place is not None:
        last_place = bool(int(last_place))
    tref = request.GET.get("tref", None)
    oref = Ref(tref) if tref else None
    book = request.GET.get("book", None)
    return saved, secondary, last_place, book, oref


def saved_history_for_ref(request):
    """
    GET API for saved history of a ref
    :tref: Ref associated with history item
    """
    if request.method == "GET":
        _, _, _, _, oref = get_url_params_user_history(request)
        if oref is None:
            return jsonResponse({"error": "Must specify 'tref' param"})
        return jsonResponse(UserHistory.get_user_history(oref=oref, saved=True, serialized=True))
    return jsonResponse({"error": "Unsupported HTTP method."})


def _get_anonymous_user_history(request):
    history = json.loads(urllib.parse.unquote(request.COOKIES.get("user_history", "[]")))
    return history


HOMEPAGE_RECENT_BOOKS = 3  # the homepage's "currently learning" section
MAX_RECENT_BOOKS = 20


def recent_books_page(request, limit, skip=0):
    """A page of the user's recent books, with their number counted up to one past MAX_RECENT_BOOKS."""
    if not request.user.is_authenticated:
        return {"items": [], "total": 0}
    profile = UserProfile(user_obj=request.user)
    return {
        "items": profile.get_recent_books(limit, skip),
        "total": profile.count_recent_books(MAX_RECENT_BOOKS + 1),
    }


def get_recent_books_props(request):
    """SSR data for the homepage's "currently learning" section. Logged-out readers' books are in a cookie the client reads."""
    if not request.user.is_authenticated or request.active_module != LIBRARY_MODULE:
        return {}
    return {"recentBooks": {"limit": HOMEPAGE_RECENT_BOOKS, **recent_books_page(request, HOMEPAGE_RECENT_BOOKS)}}


@catch_error_as_json
def recent_books_api(request):
    """
    GET the logged-in user's most recently read books, each at its last place: the "currently learning" lists.
    :limit: how many books (default 3, at most 20)
    :skip: how many of the newest books to pass over (default 0)
    Returns {"items": [...], "total": the number of the user's books, counted up to 21}
    """
    limit = min(_int_param(request, "limit", HOMEPAGE_RECENT_BOOKS), MAX_RECENT_BOOKS)
    skip = _int_param(request, "skip", 0)
    if limit < 1 or skip < 0:  # Mongo reads a limit of 0 as no limit
        raise InputError("'limit' must be positive and 'skip' can't be negative")
    return jsonResponse(recent_books_page(request, limit, skip))


def _int_param(request, name, default):
    try:
        return int(request.GET.get(name, default))
    except ValueError:
        raise InputError(f"'{name}' must be an integer")


def user_history_api(request):
    """
    GET API for user history for a particular user. optional URL params are
    :saved: bool. True if you only want saved items. None if you dont care
    :secondary: bool. True if you only want secondary items. None if you dont care
    :tref: Ref associated with history item
    :book: index title, to only get items of this book
    """
    if request.method == "GET":
        if not request.user.is_authenticated:
            return jsonResponse(_get_anonymous_user_history(request))
        saved, secondary, last_place, book, oref = get_url_params_user_history(request)
        user = UserProfile(id=request.user.id)
        if "reading_history" in user.settings and not user.settings["reading_history"] and not saved:
            return jsonResponse([])
        skip = int(request.GET.get("skip", 0))
        limit = int(request.GET.get("limit", 100))
        annotate = bool(int(request.GET.get("annotate", 0)))
        sheets_only = bool(int(request.GET.get("sheets_only", 0)))
        if last_place:
            places = user.get_last_places(book=book)[skip : skip + limit]
            return jsonResponse([uh.contents(for_api=True, annotate=annotate) for uh in places])
        return jsonResponse(
            user.get_history(
                oref=oref,
                saved=saved,
                secondary=secondary,
                sheets_only=sheets_only,
                serialized=True,
                annotate=annotate,
                skip=skip,
                limit=limit,
                book=book,
            )
        )
    return jsonResponse({"error": "Unsupported HTTP method."})


def profile_redirect(request, uid, page=1):
    """ "
    Redirect to the profile of the logged in user.
    """
    return redirect("/profile/%s" % uid, permanent=True)


@login_required
def my_profile(request):
    """
    Redirect to a user profile
    """
    url = "/profile/%s" % UserProfile(id=request.user.id).slug
    if "tab" in request.GET:
        url += "?tab=" + request.GET.get("tab")
    return redirect(url)


@login_required
@ensure_csrf_cookie
def edit_profile(request):
    """
    Page for editing a user's profile.
    """
    profile = UserProfile(id=request.user.id)
    sheets = db.sheets.find({"owner": profile.id, "status": "public"}, {"id": 1, "datePublished": 1}).sort(
        [["datePublished", -1]]
    )
    return render_template(
        request,
        "edit_profile.html",
        None,
        {
            "user": request.user,
            "profile": profile,
            "sheets": sheets,
        },
    )


def _account_settings_props(request, profile):
    """
    The values the account tab of the settings page renders.
    """
    translation_languages = [
        {"code": lang, "name": Locale(lang).languages[lang].capitalize()}
        for lang in SITE_SETTINGS["SUPPORTED_TRANSLATION_LANGUAGES"]
    ]
    return {
        "emailNotifications": profile.settings.get("email_notifications"),
        "interfaceLanguage": profile.settings.get("interface_language"),
        "translationLanguagePreference": profile.settings.get("translation_language_preference")
        or request.COOKIES.get("translation_language_preference", None),
        "translationLanguages": translation_languages,
        "readingHistory": profile.settings.get("reading_history", True),
        "textualCustom": profile.settings.get("textual_custom"),
        # The toggle must render the *effective* value: a user who is on through the
        # legacy rule has no setting key yet, and must still see "On".
        "libraryAssistantEnabled": library_assistant.is_enabled(profile),
        # TEMPORARY (goes with the experiments framework): only gates the parked
        # Experiments toggle.
        "experimentsAvailable": user_has_experiments(request.user),
        "email": request.user.email,
        "socialProviders": list(request.user.socialaccount_set.values_list("provider", flat=True)),
        "sheetsExport": {"gauthEmail": profile.gauth_email or None},
        "torahSpecific": SITE_SETTINGS["TORAH_SPECIFIC"],
        "diaspora": request.diaspora,
        # nodejs.mode "optin": the choice between the legacy reader and the new one, for whom the audience includes
        "readerChoiceAvailable": reader_choice.may_use_next(request.user, request),
        # the kill switch is on for someone who would otherwise see the switch: say why it is gone
        "newReaderPaused": reader_choice.in_audience(request.user, request) and reader_choice.next_disabled(),
        "newReaderEnabled": reader_choice.chose_next(profile),
    }


@xframe_options_deny
@login_required
@ensure_csrf_cookie
def settings_page(request, tab="account", project_id=None):
    """
    Account, Library Assistant and developer settings, as one React page. Without DEVELOPER_SETTINGS_ENABLED
    (or for non-staff, with DEVELOPER_SETTINGS_STAFF_ONLY) there is no developer tab: its URLs are a 404 (gated in urls_library.py, before the login
    check) and the page gets no developer state.
    """
    developer_on = developer_settings_enabled(request.user)
    profile = UserProfile(id=request.user.id)
    props = {
        "initialSettingsTab": tab,
        "initialDeveloperProjectId": project_id,
        "initialAccountSettings": _account_settings_props(request, profile),
        "initialDeveloper": developer_state(request) if developer_on and session_login(request) else None,
    }
    titles = {
        "account": "Account Settings",
        "developer": "Developer Settings",
        "library-assistant": "Library Assistant Settings",
    }
    descs = {
        "account": "Manage your Sefaria account settings.",
        "developer": "Register your projects and manage keys for the Sefaria API.",
        "library-assistant": "Choose how the Library Assistant answers you.",
    }
    response = menu_page(request, props=props, page="settings", title=titles[tab], desc=descs[tab])
    if props["initialDeveloper"] is not None:
        # The page embeds the developer state (key display prefixes, never values), private to the account: no HTTP cache may keep it.
        patch_cache_control(response, private=True, no_store=True)
    return response


def settings_state_api(request):
    """
    GET /api/settings/state: what settings_page puts in its page's props, for a front end that gets none (Reader Next).

    Returns {"account": <_account_settings_props>, "developerAvailable": bool, "developer": <developer_state or null>,
    "fullName": str, "email": str}. developerAvailable is false exactly where the page has no developer tab. A visitor who is
    not signed in gets a JSON 401, never a login page. Never cached: it is the account's own data.
    """
    if request.method != "GET":
        response = jsonResponse({"error": "Unsupported HTTP method."}, status=405)
    elif not request.user.is_authenticated:
        response = jsonResponse({"error": "login_required"}, status=401)
    else:
        profile = UserProfile(id=request.user.id)
        developer_available = developer_settings_enabled(request.user) and session_login(request)
        account = _account_settings_props(request, profile)
        response = jsonResponse(
            {
                "account": account,
                "developerAvailable": developer_available,
                "developer": developer_state(request) if developer_available else None,
                "fullName": profile.full_name,
                "email": account["email"],
            }
        )
    patch_cache_control(response, private=True, no_store=True)
    patch_vary_headers(response, ["Cookie"])
    return response


@ensure_csrf_cookie
def home(request):
    """
    Homepage (which is the texts page)
    """
    return redirect("/texts")


def new_home_redirect(request):
    """Redirect old /new-home urls to /"""
    return redirect("/")


@ensure_csrf_cookie
def discussions(request):
    """
    Discussions page.
    """
    discussions = LayerSet({"owner": request.user.id})
    return render_template(
        request,
        "discussions.html",
        None,
        {
            "discussions": discussions,
        },
    )


@catch_error_as_json
def new_discussion_api(request):
    """
    API for user profiles.
    """
    if not request.user.is_authenticated:
        return jsonResponse({"error": "You must be logged in to start a discussion."})

    if request.method == "POST":
        attempts = 10
        while attempts > 0:
            key = str(uuid.uuid4())[:8]
            if LayerSet({"urlkey": key}).count() > 0:
                attempts -= 1
                continue

            discussion = Layer(
                {
                    "urlkey": key,
                    "owner": request.user.id,
                }
            )
            discussion.save()
            return jsonResponse(discussion.contents())

        return jsonResponse({"error": "An extremely unlikely event has occurred."})

    return jsonResponse({"error": "Unsupported HTTP method."})


@ensure_csrf_cookie
def dashboard(request):
    """
    Dashboard page -- table view of all content
    """
    states = VersionStateSet(
        {},
        proj={
            "title": 1,
            "flags": 1,
            "linksCount": 1,
            "content._en.percentAvailable": 1,
            "content._he.percentAvailable": 1,
        },
    ).array()
    flat_toc = library.get_toc_tree().flatten()

    def toc_sort(a):
        try:
            return flat_toc.index(a["title"])
        except:
            return 9999

    states = sorted(states, key=toc_sort)

    return render_template(
        request,
        "dashboard.html",
        None,
        {
            "states": states,
        },
    )


@ensure_csrf_cookie
def metrics(request):
    """
    Metrics page. Shows graphs of core metrics.
    """
    metrics = db.metrics.find().sort("timestamp", 1)
    metrics_json = dumps(metrics)
    return render_template(
        request,
        "metrics.html",
        None,
        {
            "metrics_json": metrics_json,
        },
    )


@ensure_csrf_cookie
def digitized_by_sefaria(request):
    """
    Metrics page. Shows graphs of core metrics.
    """
    texts = VersionSet(
        {"digitizedBySefaria": True},
        sort=[["title", 1]],
        proj={"title": 1, "versionTitle": 1, "heVersionTitle": 1, "language": 1},
    )
    if static_content.requested(request):  # ?format=json: the content only (reader/static_content.py)
        return static_content.respond(request, lambda lang_code: "static/digitized-by-sefaria.html", {"texts": texts})
    return render_template(
        request,
        "static/digitized-by-sefaria.html",
        None,
        {
            "texts": texts,
        },
    )


def parashat_hashavua_redirect(request):
    """Redirects to this week's Parashah"""
    request.GET.get("diaspora", "1")
    calendars = get_keyed_calendar_items()  # TODO Support israel / customs
    parashah = calendars["Parashat Hashavua"]
    return redirect(iri_to_uri("/" + parashah["url"]), permanent=False)


def daf_yomi_redirect(request):
    """Redirects to today's Daf Yomi"""
    calendars = get_keyed_calendar_items()
    daf_yomi = calendars["Daf Yomi"]
    return redirect(iri_to_uri("/" + daf_yomi["url"]), permanent=False)


def random_ref(categories=None, titles=None):
    """
    Returns a valid random ref within the Sefaria library.
    """

    # refs = library.ref_list()
    # ref  = choice(refs)
    if categories is not None or titles is not None:
        if categories is None:
            categories = set()
        if titles is None:
            titles = set()
        all_indexes = [
            x for x in library.all_index_records() if x.title in titles or (x.get_primary_category() in categories)
        ]
    else:
        all_indexes = library.all_index_records()
    # picking by text first biases towards short texts
    index = choice(all_indexes)
    try:
        ref = choice(index.all_segment_refs()).normal()  # check for orphaned texts
        # ref = Ref(text).normal()
    except Exception:
        return random_ref()
    return ref


def random_redirect(request):
    """
    Redirect to a random text page.
    """
    response = redirect(iri_to_uri("/" + random_ref()), permanent=False)
    return response


def random_text_page(request):
    """
    Page for generating random texts.
    """
    return render_template(request, "random.html", None, {})


def random_text_api(request):
    """
    Return Texts API data for a random ref.
    """

    if "categories" in request.GET:
        categories = set(request.GET.get("categories", "").split("|"))
    else:
        categories = None

    if "titles" in request.GET:
        titles = set(request.GET.get("titles", "").split("|"))
    else:
        titles = None

    response = redirect(
        iri_to_uri("/api/texts/" + random_ref(categories, titles)) + "?commentary=0&context=0", permanent=False
    )
    return response


def translations_api(request, lang=None):
    """
    When a lang is provided, returns a dictionary of texts translated into that language,
    organized by category & secondary category.
    When a language is not provided, returns a list of distinct languages for which
    translations exist in the database.
    """
    bundle_commentaries_langs = ["en", "he"]
    if not lang:
        # The actualLanguage filter lets the {actualLanguage, unreleased} index cover this; with the
        # unreleased filter alone Mongo reads every text document.
        res = db.texts.distinct("actualLanguage", public_query({"actualLanguage": {"$type": "string"}}))
        return jsonResponse(res)
    # import time
    # t0 = time.time()
    aggregation_query = [
        {"$match": public_query({"actualLanguage": lang})},
        {"$lookup": {"from": "index", "localField": "title", "foreignField": "title", "as": "index"}},
        {"$lookup": {"from": "vstate", "localField": "title", "foreignField": "title", "as": "vstate"}},
    ]
    if lang == "en":
        aggregation_query.append({"$match": {"vstate.flags.enComplete": True}})

    aggregation_query.extend(
        [
            {
                "$project": {
                    "index.dependence": 1,
                    "index.order": 1,
                    "index.collective_title": 1,
                    "index.title": 1,
                    "languageFamilyName": 1,
                    "versionTitle": 1,
                    "language": 1,
                    "title": 1,
                    "index.categories": 1,
                    "priority": 1,
                    "vstate.first_section_ref": 1,
                }
            },
            {"$sort": {"index.order.0": 1, "index.order.1": 1, "priority": -1}},
        ]
    )

    texts = db.texts.aggregate(aggregation_query)
    # t1 = time.time()
    # print("aggregation: ")
    # print(f"{t1 - t0}")
    res = {}
    titles = []
    for my_index in texts:
        if my_index["title"] not in titles:
            if len(my_index["index"]) > 0:
                my_index_info = my_index["index"][0]
                categories = my_index_info["categories"]
                if "Reference" in categories:
                    continue  # don't list references (also they don't fit assumptions)
                titles.append(my_index["title"])
                depth = 2
                ind = 0
                cur = res
                while len(categories) < depth:
                    categories = categories + ["Uncategorized"]
                while ind < depth and ind < len(categories):
                    if categories[ind] not in cur:
                        cur[categories[ind]] = [] if ind == depth - 1 else {}
                    cur = cur[categories[ind]]
                    ind += 1
                to_add = {}
                if (
                    "dependence" in my_index_info
                    and "collective_title" in my_index_info
                    and my_index_info["dependence"] == "Commentary"
                    and lang in bundle_commentaries_langs
                ):
                    if len(list(filter(lambda x: x["title"] == my_index_info["collective_title"], cur))) > 0:
                        continue
                    try:
                        to_add["title"] = my_index_info["collective_title"]
                        categories_to_add = categories[: categories.index(my_index_info["collective_title"]) + 1]
                        to_add["url"] = "/texts/" + "/".join(categories_to_add)
                    except:
                        print(
                            "failed to find author page for "
                            + my_index_info["collective_title"]
                            + ": "
                            + my_index_info["title"]
                        )
                        # these are also not showing up in TOC
                        # TODO: fix assumptions?
                        continue
                else:
                    to_add["title"] = my_index_info["title"]
                    ref = Ref(my_index["vstate"][0]["first_section_ref"]).url()
                    version_param = f"{my_index['languageFamilyName']}|{my_index['versionTitle']}"
                    params = urllib.parse.urlencode({"ven": version_param, "lang": "bi"})
                    to_add["url"] = f"/{ref}?{params}"

                if "order" in my_index["index"][0]:
                    to_add["order"] = my_index["index"][0]["order"]
                to_add["versionTitle"] = my_index["versionTitle"]
                to_add["rtlLanguage"] = my_index["language"]
                cur.append(to_add)
    # t2 = time.time()
    # print("create dictionary")
    # print(f"{t2 - t1}")
    return jsonResponse(res)


def random_by_topic_api(request):
    """
    Returns Texts API data for a random text taken from popular topic tags
    """
    from django_topics.models import PoolType

    cb = request.GET.get("callback", None)
    random_topic = get_random_topic(PoolType.TORAH_TAB.value)
    if random_topic is None:
        return random_by_topic_api(request)
    random_source = get_random_topic_source(random_topic)
    if random_source is None:
        return random_by_topic_api(request)
    tref = random_source.normal()
    url = random_source.url()
    resp = jsonResponse({"ref": tref, "topic": random_topic.contents(), "url": url}, callback=cb)
    resp["Content-Type"] = "application/json; charset=utf-8"
    return resp


@csrf_exempt
def dummy_search_api(request):
    # Thou shalt upgrade thine app or thou shalt not glean the results of search thou seeketh
    # this api is meant to information users of the old search.sefaria.org to upgrade their apps to get search to work again
    were_sorry = "We're sorry, but your version of the app is no longer compatible with our new search. We recommend you upgrade the Sefaria app to fully enjoy all it has to offer <br> עמכם הסליחה, אך גרסת האפליקציה הנמצאת במכשירכם איננה תואמת את מנוע החיפוש החדש. אנא עדכנו את אפליקצית ספריא להמשך שימוש בחיפוש"
    resp = jsonResponse(
        {
            "took": 613,
            "timed_out": False,
            "_shards": {"total": 5, "successful": 5, "skipped": 0, "failed": 0},
            "hits": {
                "total": 1,
                "max_score": 1234,
                "hits": [
                    {
                        "_index": "merged-c",
                        "_type": "text",
                        "_id": "yoyo [he]",
                        "_score": 1,
                        "_source": {
                            "titleVariants": ["Upgrade"],
                            "path": "Tanakh/Torah/Genesis",
                            "version_priority": 0,
                            "content": were_sorry,
                            "exact": were_sorry,
                            "naive_lemmatizer": were_sorry,
                            "comp_date": -1400,
                            "categories": ["Tanakh", "Torah"],
                            "lang": "he",
                            "pagesheetrank": 1,
                            "ref": "Genesis 1:1",
                            "heRef": "בראשית א:א",
                            "version": None,
                            "order": "A00000100220030",
                        },
                        "highlight": {"content": [were_sorry], "exact": [were_sorry], "naive_lemmatizer": [were_sorry]},
                    }
                ],
            },
            "aggregations": {"category": {"buckets": []}},
        }
    )
    resp["Content-Type"] = "application/json; charset=utf-8"
    return resp


@catch_error_as_json
def search_autocorrect_api(request):
    """
    GET /api/search-autocorrect?q=<query>
    -> {"corrected_query": str|None, "suggested_queries": [str]|None}, at most one set.

    The client calls this before searching and searches the correction it returns. Served by
    the name service, which holds the tables. Varnish caches by URL, so don't add per-request
    parameters beyond `q`.
    """
    if request.method != "GET":
        return jsonResponse({"error": "Unsupported HTTP method."})
    query = request.GET.get("q", "").strip()
    result = library.autocorrect_query(query) if query else None
    return jsonResponse(
        {
            "corrected_query": result.corrected_query if result else None,
            "suggested_queries": result.suggested_queries if result else None,
        }
    )


@csrf_exempt
def search_wrapper_api(request, es6_compat=False):
    """
    @param request:
    @param es6_compat: True to return API response that's compatible with an Elasticsearch 6 compatible client
    @return:
    """
    from sefaria.helper.search import get_elasticsearch_client_for_online_search

    if request.method == "POST":
        if "json" in request.POST:
            j = request.POST.get("json")  # using form-urlencoded
        else:
            j = request.body  # using content-type: application/json
        j = json.loads(j)
        es_client = get_elasticsearch_client_for_online_search()
        search_obj = Search(using=es_client, index=j.get("type")).params(request_timeout=5)
        search_obj = get_query_obj(search_obj=search_obj, **j)
        response = search_obj.execute()
        if response.success():
            response_json = response.to_dict().body
            if es6_compat and isinstance(response_json["hits"]["total"], dict):
                response_json["hits"]["total"] = response_json["hits"]["total"]["value"]
            return jsonResponse(response_json, callback=request.GET.get("callback", None))
        return jsonResponse(
            {
                "error": f"Error with connection to Elasticsearch. Total shards: {response._shards.total}, Shards successful: {response._shards.successful}, Timed out: {response.timed_out}"
            },
            callback=request.GET.get("callback", None),
        )
    return jsonResponse({"error": "Unsupported HTTP method."}, callback=request.GET.get("callback", None))


@csrf_exempt
def entity_search_api(request):
    """
    Entity search endpoint powering the Topics / Authors / Books tabs.

    GET /api/entity-search?q=<query>&type=<topic|author|book>&sort=<relevance|alpha|year_asc|year_desc>
                          &filter=<category path>&start=<offset>&size=<page size>

    `start` (default 0) and `size` (default 20, capped at 100) page the results; the tab
    fetches successive pages on scroll. `total` always reports the full match count.
    Paging stops at Elasticsearch's result window (ENTITY_MAX_RESULT_WINDOW): a request
    straddling the edge keeps its `start` and comes back short rather than being shifted
    backward, so successive pages never overlap.

    `topic` and `author` search the `topic` Elasticsearch index (filtered by subtype);
    `book` searches the `book` index, or — when the query resolves to an author — returns
    that author's works aggregated by category. Returns {"hits": [...], "total": N}.

    A `book` response carries one extra key, `categoryCounts`: {category path -> number of
    matching books}, e.g. {"Tanakh": 11, "Tanakh/Torah": 5}. These counts are computed by an
    aggregation over the *entire* match set, so they are unaffected by `filter` and by how
    many pages the client has fetched — that is what lets the Books sidebar show true
    numbers and stay complete once a category is selected.

    `sort` defaults to "relevance". "alpha" is A-Z on the English title; "year_asc"/
    "year_desc" sort books by composition date and authors by birth year (topics have no
    year, so they only accept relevance/alpha).

    `filter` (books only, repeatable) restricts hits to books at or under a category path
    (e.g. filter=Tanakh/Torah); multiple filters OR together. A filter always returns the
    flat list — category rows collapse many books, so they carry no per-row path.
    Explicit sorts keep the aggregation (rows are sorted in code by their own compDate).
    """
    from sefaria.helper.search import ENTITY_MAX_RESULT_WINDOW, ENTITY_SORTS, ENTITY_TYPES, entity_search

    query = request.GET.get("q", "").strip()
    entity_type = request.GET.get("type", "topic").strip()
    sort = request.GET.get("sort", "relevance").strip()
    category_paths = [f.strip() for f in request.GET.getlist("filter") if f.strip()]
    callback = request.GET.get("callback", None)

    if not query:
        return jsonResponse({"error": "Missing required query parameter 'q'."}, callback=callback)
    if entity_type not in ENTITY_TYPES:
        return jsonResponse(
            {"error": f"Invalid 'type' parameter '{entity_type}'. Must be one of {list(ENTITY_TYPES)}."},
            callback=callback,
        )
    if sort not in ENTITY_SORTS[entity_type]:
        return jsonResponse(
            {
                "error": f"Invalid 'sort' parameter '{sort}' for type '{entity_type}'. Must be one of {list(ENTITY_SORTS[entity_type])}."
            },
            callback=callback,
        )
    if category_paths and entity_type != "book":
        return jsonResponse(
            {"error": f"The 'filter' parameter is only supported for type 'book', not '{entity_type}'."},
            callback=callback,
        )

    try:
        size = max(1, min(int(request.GET.get("size", 20)), 100))
    except (TypeError, ValueError):
        size = 20

    try:
        start = max(0, min(int(request.GET.get("start", 0)), ENTITY_MAX_RESULT_WINDOW - 1))
    except (TypeError, ValueError):
        start = 0

    # The result window is a ceiling on start+size, and the only way to honour it without
    # corrupting the response is to shorten the final page. Clamping `start` backward to
    # ENTITY_MAX_RESULT_WINDOW - size instead would silently re-serve rows the caller
    # already has: start=9950&size=100 would become start=9900 and repeat 50 earlier hits
    # as if they were new. `start` is capped at WINDOW - 1 above, so this stays >= 1.
    size = min(size, ENTITY_MAX_RESULT_WINDOW - start)

    try:
        results = entity_search(query, entity_type, start=start, size=size, sort=sort, category_paths=category_paths)
    except Exception as e:
        logger.error(
            f"entity_search_api failed - q: {query}, type: {entity_type}, sort: {sort}, filter: {category_paths}, error: {e}",
            exc_info=True,
        )
        return jsonResponse({"error": "Error running entity search."}, callback=callback)

    return jsonResponse(results, callback=callback)


@csrf_exempt
def search_path_filter(request, book_title):
    oref = Ref(book_title)

    categories = oref.index.categories
    indexed_categories = get_search_categories(oref, categories)
    path = "/".join(indexed_categories + [book_title])
    return jsonResponse(path)


_ABOUT_SIDEBAR_PATHS = {p["path"] for p in SITE_SETTINGS.get("ABOUT_SIDEBAR_PAGES", [])}


def serve_static(request, page, by_lang=False):
    # ?format=json: only the page's content, for the new reader's own shell (reader/static_content.py).
    # Library host only (requested() is False on Voices, which keeps its behaviour below unchanged).
    if static_content.requested(request):
        return static_content.respond(
            request, lambda lang_code: f"static/{lang_code + '/' if by_lang else ''}{page}.html"
        )
    return _serve_static_page(request, page, by_lang)


@ensure_csrf_cookie
def _serve_static_page(request, page, by_lang=False):
    if request.active_module == VOICES_MODULE and page in _ABOUT_SIDEBAR_PATHS:
        return redirect_to_module(request, f"/{page}", LIBRARY_MODULE)
    lang_prefix = f"{request.LANGUAGE_CODE}/" if by_lang else ""
    template = f"static/{lang_prefix}{page}.html"
    return render_template(request, template, {"headerMode": True}, {"renderStatic": True})


# TODO: This really should be handled by a CMS :)
def annual_report(request, report_year=None):
    pdfs = {
        "2020": STATIC_URL + "files/Sefaria 2020 Annual Report.pdf",
        "2021": "https://indd.adobe.com/embed/98a016a2-c4d1-4f06-97fa-ed8876de88cf?startpage=1&allowFullscreen=true",
        "2022": STATIC_URL + "files/Sefaria_AnnualImpactReport_R14.pdf",
        "2023": "https://issuu.com/sefariaimpact/docs/sefaria_2023_impact_report?fr=sMmRkNTcyMzMyNTk",
        "2024": STATIC_URL + "files/Sefaria_Impact_Report_2024.pdf",
        "2025": "https://issuu.com/sefariaimpact/docs/sefaria_impact_report_2025?fr=xKAE9_zU1NQ",
    }
    # Assume the most recent year as default when one is not provided
    if not report_year:
        report_year = max(pdfs.keys())  # Earlier versions of Python do not preserve insertion order in dictionaries :(
    elif report_year not in pdfs:
        raise Http404
    # Renders a simple template, does not extend base.html
    return render(
        request,
        template_name="static/annualreport.html",
        context={"reportYear": report_year, "pdfURL": pdfs[report_year]},
    )


@lru_cache(maxsize=1)
def get_current_990_form_filename():
    """Return the most recent Form 990 PDF in static/files for this process."""
    files_dir = os.path.join(STATICFILES_DIRS[0], "files")
    form_990_pattern = re.compile(r"^Sefaria_(\d{4})_990_Public\.pdf$")
    form_990_files = [
        (int(match.group(1)), filename)
        for filename in os.listdir(files_dir)
        if (match := form_990_pattern.match(filename))
    ]
    if not form_990_files:
        raise Http404
    _, latest_form_990 = max(form_990_files)
    return latest_form_990


def current_990_form(request):
    """Redirect to the most recent Form 990 PDF in static/files."""
    latest_form_990 = get_current_990_form_filename()
    return redirect(f"{STATIC_URL}files/{latest_form_990}")


@ensure_csrf_cookie
def explore(request, topCat=None, bottomCat=None, book1=None, book2=None, lang=None):
    """
    Serve the explorer, with the provided deep linked books
    """
    books = []
    for book in [book1, book2]:
        if book:
            books.append(book)

    if not topCat and not bottomCat:
        topCat, bottomCat = "Tanakh", "Bavli"
        urlRoot = "/explore"
    else:
        urlRoot = "/explore-" + topCat + "-and-" + bottomCat

    (topCat, bottomCat) = [x.replace("-", "") for x in (topCat, bottomCat)]

    categories = {
        "Tanakh": {
            "title": "Tanakh",
            "heTitle": 'התנ"ך',
            "shapeParam": "Tanakh",
            "linkCountParam": "Tanakh",
        },
        "Torah": {
            "title": "Torah",
            "heTitle": "תורה",
            "shapeParam": "Tanakh/Torah",
            "linkCountParam": "Torah",
        },
        "Bavli": {
            "title": "Talmud",
            "heTitle": "התלמוד",
            "shapeParam": "Bavli",
            "linkCountParam": "Bavli",
            "talmudAddressed": True,
        },
        "Yerushalmi": {
            "title": "Jerusalem Talmud",
            "heTitle": "התלמוד ירושלמי",
            "shapeParam": "Yerushalmi",
            "linkCountParam": "Yerushalmi",
            "talmudAddressed": True,
        },
        "Mishnah": {
            "title": "Mishnah",
            "heTitle": "המשנה",
            "shapeParam": "Mishnah",
            "linkCountParam": "Mishnah",
        },
        "Tosefta": {
            "title": "Tosefta",
            "heTitle": "התוספתא",
            "shapeParam": "Tosefta",
            "linkCountParam": "Tosefta",
        },
        "MidrashRabbah": {
            "title": "Midrash Rabbah",
            "heTitle": "מדרש רבה",
            "shapeParam": "Midrash Rabbah",
            "linkCountParam": "Midrash Rabbah",
            "colorByBook": True,
        },
        "MishnehTorah": {
            "title": "Mishneh Torah",
            "heTitle": "משנה תורה",
            "shapeParam": "Halakhah/Mishneh Torah",
            "linkCountParam": "Mishneh Torah",
            "labelBySection": True,
        },
        "ShulchanArukh": {
            "title": "Shulchan Arukh",
            "heTitle": "השולחן ערוך",
            "shapeParam": "Halakhah/Shulchan Arukh",
            "linkCountParam": "Shulchan Arukh",
            "colorByBook": True,
        },
        "Zohar": {
            "title": "Zohar",
            "heTitle": "הזוהר",
            "shapeParam": "Zohar",
            "linkCountParam": "Zohar",
            "talmudAddressed": True,
        },
    }

    template_vars = {
        "books": json.dumps(books),
        "categories": json.dumps(categories),
        "topCat": topCat,
        "bottomCat": bottomCat,
        "topCatTitle": categories[topCat]["heTitle"]
        if request.interfaceLang == "hebrew"
        else categories[topCat]["title"],
        "bottomCatTitle": categories[bottomCat]["heTitle"]
        if request.interfaceLang == "hebrew"
        else categories[bottomCat]["title"],
        "urlRoot": urlRoot,
    }
    if lang == "he":  # Override language settings if 'he' is in URL
        request.contentLang = "hebrew"

    return render_template(request, "explore.html", None, template_vars)


@staff_member_required
def visualize_timeline(request):
    return render_template(request, "timeline.html", None, {})


def person_page_redirect(request, name):
    person = PersonTopic.get_person_by_key(name)

    if not person:
        raise Http404

    url = f"/topics/{person.slug}"
    return redirect(iri_to_uri(url), permanent=True)


def person_index_redirect(request):
    return redirect(iri_to_uri("/topics/category/authors"), permanent=True)


def talmud_person_index_redirect(request):
    return redirect(iri_to_uri("/topics/category/talmudic-figures"), permanent=True)


def redirect_to_module(request, target_path, target_module=None):
    """
    Redirect to a path, optionally to a different module (library or voices).

    Args:
        request: Django request object
        target_path: Path to redirect to (e.g., "/Jeremiah.16.19-17.14" or "Jeremiah.16.19-17.14")
        target_module: Optional target module constant (LIBRARY_MODULE or VOICES_MODULE).
                      If None, redirects within the same module.

    Returns:
        HttpResponseRedirect to the target URL
    """
    # Preserve query parameters
    params = request.GET.urlencode()

    if target_module is None:
        # Same-module redirect (URL normalization)
        # Ensure path starts with "/"
        url = target_path if target_path.startswith("/") else f"/{target_path}"
        response = redirect(iri_to_uri(url), permanent=True)
        if params:
            response["Location"] += f"?{params}"
        return response
    # Cross-module redirect
    # Get the target domain from settings
    lang_code = get_short_lang(request.interfaceLang)
    target_domain = settings.DOMAIN_MODULES.get(lang_code, {}).get(target_module)
    target_url = urllib.parse.urljoin(target_domain, target_path)
    if params:
        target_url += f"?{params}"
    return redirect(target_url, permanent=True)


def settings_profile_redirect(request):
    """
    Redirect /settings/profile from library module to voices module
    """
    return redirect_to_module(request, "/settings/profile/", VOICES_MODULE)


def community_to_voices_redirect(request):
    """
    Redirect /community from library module to voices module root
    """
    return redirect_to_module(request, "/", VOICES_MODULE)


def collections_redirect(request, slug=None):
    """
    Redirect /collections and /collections/[slug] from library module to voices module
    """
    # Build the target URL
    if slug:
        target_path = f"/collections/{slug}"
    else:
        target_path = "/collections"

    return redirect_to_module(request, target_path, VOICES_MODULE)


def profile_redirect_to_voices(request, username=None):
    """
    Redirect /profile and /profile/[username] from library module to voices module
    """
    # Build the target URL
    if username:
        target_path = f"/profile/{username}"
    else:
        target_path = "/profile"

    return redirect_to_module(request, target_path, VOICES_MODULE)


def sheets_redirect_to_voices(request, sheet_id=None):
    """
    Redirect /sheets and /sheets/[sheet_id] from library module to voices module
    """
    # Build the target URL
    if sheet_id:
        target_path = f"/sheets/{sheet_id}"
    else:
        target_path = "/sheets"

    return redirect_to_module(request, target_path, VOICES_MODULE)


def _get_sheet_tag_garden(tag):
    garden_key = f"sheets.tagged.{tag}"
    g = Garden().load({"key": garden_key})
    if not g:
        g = Garden(
            {
                "key": garden_key,
                "title": f"Sources from Sheets Tagged {tag}",
                "heTitle": "מקורות מדפים מתויגים:" + " " + str(tag),
            }
        )
        g.import_sheets_by_tag(tag)
        g.save()
    return g


def sheet_tag_garden_page(request, key):
    g = _get_sheet_tag_garden(key)
    return garden_page(request, g)


def sheet_tag_visual_garden_page(request, key):
    g = _get_sheet_tag_garden(key)
    return visual_garden_page(request, g)


def custom_visual_garden_page(request, key):
    g = Garden().load({"key": f"sefaria.custom.{key}"})
    if not g:
        raise Http404
    return visual_garden_page(request, g)


def _get_search_garden(q):
    garden_key = f"search.query.{q}"
    g = Garden().load({"key": garden_key})
    if not g:
        g = Garden({"key": garden_key, "title": f"Search: {q}", "heTitle": "חיפוש:" + " " + str(q)})
        g.import_search(q)
        g.save()
    return g


def search_query_visual_garden_page(request, q):
    g = _get_search_garden(q)
    return visual_garden_page(request, g)


def garden_page(request, g):
    template_vars = {
        "title": g.title,
        "heTitle": g.heTitle,
        "key": g.key,
        "stopCount": g.stopSet().count(),
        "stopsByTime": g.stopsByTime(),
        "stopsByPlace": g.stopsByPlace(),
        "stopsByAuthor": g.stopsByAuthor(),
        "stopsByTag": g.stopsByTag(),
    }

    return render_template(request, "garden.html", None, template_vars)


def visual_garden_page(request, g):
    template_vars = {
        "title": g.title,
        "heTitle": g.heTitle,
        "subtitle": getattr(g, "subtitle", ""),
        "heSubtitle": getattr(g, "heSubtitle", ""),
        "key": g.key,
        "stopCount": g.stopSet().count(),
        "stops": json.dumps(g.stopData()),
        "places": g.placeSet().asGeoJson(as_string=True),
        "config": json.dumps(getattr(g, "config", {})),
    }

    return render_template(request, "visual_garden.html", None, template_vars)


@requires_csrf_token
def custom_page_not_found(request, exception, template_name="404.html"):
    return render_template(request, template_name=template_name, app_props=None, template_context={}, status=404)


@catch_error_as_json
@csrf_exempt
def manuscripts_for_source(request, tref):
    if request.method == "GET":
        if not Ref.is_ref(tref):
            return jsonResponse({"error": "Unrecognized Reference"})
        return jsonResponse(ManuscriptPageSet.load_set_for_client(tref))
    return jsonResponse({"error": "Unsupported HTTP method."}, callback=request.GET.get("callback", None))


@requires_csrf_token
def custom_server_error(request, template_name="500.html"):
    """
    500 error handler.

    Templates: `500.html`
    """
    return render_template(request, template_name=template_name, app_props=None, template_context={}, status=500)
    # t = get_template(template_name) # You need to create a 500.html template.
    # return http.HttpResponseServerError(t.render({'request_path': request.path}, request))


# AASA_EXCLUDED_PATHS statically excludes the OAuth callback paths (referer is always
# external there -- see sefaria/utils/views_utils.py). Everything else that must stay in
# the browser (e.g. the post-login landing page) is excluded dynamically instead, via
# NO_APPLINK_PARAM, set by WebSessionRedirectMiddleware (sefaria/system/middleware.py).
AASA_PATHS = ["NOT " + path for path in AASA_EXCLUDED_PATHS] + ["*"]


def apple_app_site_association(request):
    teamID = "2626EW4BML"
    bundleID = "org.sefaria.sefariaApp"
    appID = f"{teamID}.{bundleID}"
    return jsonResponse(
        {
            "applinks": {
                "apps": [],
                "details": [
                    {
                        "appID": appID,
                        "appIDs": [appID],
                        # `paths` is the pre-iOS 13 format, `components` the current one.
                        # Both are ordered, first match wins, so the exclusions must come
                        # before the catch-all.
                        "paths": AASA_PATHS,
                        "components": (
                            [{"/": path, "exclude": True} for path in AASA_EXCLUDED_PATHS]
                            # Must be "?*" (one or more characters), not "*": iOS treats an
                            # absent query item as the empty string, and "*" matches the
                            # empty string, so "*" would exclude every URL (sc-47695).
                            # mark_no_applink always sets a non-empty value.
                            + [{"/": "*", "?": {NO_APPLINK_PARAM: "?*"}, "exclude": True}]
                            + [{"/": "*"}]
                        ),
                    }
                ],
            }
        }
    )


def module_favicon(request, filename):
    """
    Serve module-specific icon files based on the active module from the root of the hostname.
    This handles clients that request /favicon.ico, /apple-touch-icon.png, or /favicon.svg directly without parsing an HTML response.
    """

    # Get the active module and default to the same default as middleware
    active_module = getattr(request, "active_module", DEFAULT_HOST)

    # Construct the path to the module-specific icon file
    # Filename comes from the capture group in the URL pattern
    icon_path = os.path.join(STATICFILES_DIRS[0], "icons", active_module, filename)

    # Determine content type based on file extension
    file_extension = os.path.splitext(filename)[1].lower()
    content_type = FAVICON_CONTENT_TYPES[file_extension]

    response = FileResponse(open(icon_path, "rb"), content_type=content_type)

    # Tell client to cache for 1 month, since favicons change infrequently
    response["Cache-Control"] = "max-age=2592000"

    return response


def serve_llms_txt(request):
    """
    Serve llms.txt from the static directory.
    This provides LLM-friendly documentation about Sefaria's API and resources.
    """
    llms_path = os.path.join(STATICFILES_DIRS[0], "llms.txt")
    response = FileResponse(open(llms_path, "rb"), content_type="text/plain; charset=utf-8")
    response["Cache-Control"] = "max-age=86400"  # 1 day
    return response


def android_asset_links_json(request):
    return jsonResponse(
        [
            {
                "relation": ["delegate_permission/common.handle_all_urls"],
                "target": {
                    "namespace": "android_app",
                    "package_name": "org.sefaria.sefaria",
                    "sha256_cert_fingerprints": [
                        "FD:86:BA:99:63:C2:71:D9:5F:E6:0D:0B:0F:A1:67:EA:26:15:45:BE:0C:D0:DF:69:64:01:F3:AD:D0:EE:C6:87"
                    ],
                },
            }
        ]
    )


def rollout_health_api(request):
    """
    Defines the /healthz-rollout API endpoint which responds with
        200 if the application is ready for requests,
        500 if the application is not ready for requests
    """
    if library.is_initialized():
        return http.HttpResponse("Healthy", status="200")
    return http.HttpResponse("Unhealthy", status="500")


def application_health_api_nonlibrary(request):
    return http.HttpResponse("Healthy", status="200")


def application_health_api(request):
    """
    Defines the /healthz API endpoint which responds with
        200 if the services Django depends on, Redis, and NodeJs
            are available.
        500 if any of the aforementioned services are not available

    {
        allReady: (true|false)
        redisReady: (true|false)
        nodejsReady: (true|false)
    }
    """

    def isRedisReachable():
        try:
            return gen_cache.redis.ping()
        except Exception as e:
            logger.warn(f"Failed redis healthcheck. Error: {e}")
            return False

    def isNodeJsReachable():
        # Django depends on the Node server only for its own server rendering. With USE_NODE off (Helm nodejs.mode "reader")
        # the node pods are the reader client, which sends /healthz back to Django: checking it would wait on ourselves.
        if not USE_NODE:
            return True
        url = NODE_HOST + "/healthz"
        try:
            statusCode = urllib.request.urlopen(url).status
            return statusCode == 200
        except Exception as e:
            logger.warn(f"Failed node healthcheck. Error: {e}")
            return False

    def is_database_reachable():
        try:
            from sefaria.system.database import db

            return True
        except SystemError:
            return False

    allReady = isRedisReachable() and isNodeJsReachable() and is_database_reachable()

    resp = {
        "allReady": allReady,
        "dbConnected": f"Database Connection: {is_database_reachable()}",
        "redisReady": isRedisReachable(),
        "nodejsReady": isNodeJsReachable(),
        "revisionNumber": os.getenv("HELM_REVISION"),
    }

    print(resp)

    if allReady:
        statusCode = 200
        logger.info("Passed rollout healthcheck.")
    else:
        statusCode = 503
        logger.warn(f"Failed rollout healthcheck. Healthcheck Response: {resp}")

    return http.JsonResponse(resp, status=statusCode)


def dynamic_manifest(request, filename):
    """
    Serve module-specific web manifest with dynamic scope and start_url.
    Supports both Hebrew and English.
    """
    active_module = getattr(request, "active_module", DEFAULT_HOST)
    lang = getattr(request, "interfaceLang", "english")

    # Always use "/" for scope to allow PWA control over all paths
    scope = "/"
    start_url = "/"

    context = {
        "active_module": active_module,
        "lang": lang,
        "start_url": start_url,
        "scope": scope,
        "is_hebrew": lang in ("hebrew", "he"),
    }

    response = render(request, "manifest.json", context, content_type="application/manifest+json")

    # Use Vary headers to cache different variants based on language preference and host
    # This should work with the  existing Varnish config and LanguageSettingsMiddleware
    response["Vary"] = "Accept-Language, Host"
    response["Cache-Control"] = "max-age=2592000"  # 30 days - manifests are static metadata

    return response
