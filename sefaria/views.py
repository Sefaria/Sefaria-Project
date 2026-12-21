import hashlib
import io
import json
import os
import re
import zipfile
from collections import defaultdict
from dataclasses import asdict
from datetime import datetime, timedelta
from functools import wraps
from random import choice
from typing import Any, Optional, Union
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import bleach
import requests
from celery.result import AsyncResult
from django.conf import settings
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth import REDIRECT_FIELD_NAME, authenticate
from django.contrib.auth import login as auth_login
from django.contrib.auth import logout as auth_logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib.auth.views import INTERNAL_RESET_SESSION_TOKEN, LoginView, LogoutView, PasswordResetConfirmView
from django.contrib.sites.shortcuts import get_current_site
from django.db import transaction
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseBadRequest, HttpResponseRedirect
from django.shortcuts import redirect, render, resolve_url
from django.template.loader import render_to_string
from django.template.response import TemplateResponse
from django.urls import resolve
from django.urls.exceptions import Resolver404
from django.utils.cache import patch_cache_control
from django.utils.decorators import method_decorator
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.clickjacking import xframe_options_deny
from django.views.decorators.csrf import csrf_exempt, csrf_protect
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods
from rest_framework.decorators import api_view
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

import sefaria.model as model
import sefaria.system.cache as scache
from api.api_errors import APIInvalidInputException
from api.tasks import dispatch_copy_learning_level_from_ac
from reader.views import base_props, render_template
from remote_config import remoteConfigCache
from remote_config.keys import CURRENT_LINKER_VERSION
from sefaria import tracker
from sefaria.celery_setup.config import CeleryQueue
from sefaria.clean import remove_old_counts
from sefaria.client.util import celeryResponse, jsonResponse, read_webpack_bundle, read_webpack_bundle_map, send_email
from sefaria.datatype.jagged_array import JaggedTextArray
from sefaria.decorators import webhook_auth_or_staff_required
from sefaria.export import export_all as start_export_all
from sefaria.forms import (
    SefariaDeleteSheet,
    SefariaDeleteUserForm,
    SefariaLoginForm,
    SefariaMergeAccountsForm,
    SefariaNewUserForm,
    SefariaNewUserFormAPI,
    SefariaPasswordResetForm,
    SefariaSetPasswordForm,
)
from sefaria.google_storage_manager import GoogleStorageManager
from sefaria.helper.crm.crm_mediator import CrmMediator
from sefaria.helper.crm.salesforce import SalesforceNewsletterListRetrievalError
from sefaria.helper.link import add_links_from_csv, delete_links_from_text, get_csv_links_by_refs, remove_links_from_csv
from sefaria.helper.skip_tracking import build_pathway
from sefaria.helper.text import dual_text_diff, get_core_link_stats, get_library_stats, make_versions_csv
from sefaria.helper.texts.tasks import rename_version_title, run_version_rename
from sefaria.helper.webpages import domain_for_url as webpage_domain_for_url
from sefaria.helper.webpages import normalize_url as normalize_webpage_url
from sefaria.model import *
from sefaria.model.abstract import public_query
from sefaria.model.collection import CollectionSet, process_sheet_deletion_in_collections
from sefaria.model.notification import process_sheet_deletion_in_notifications
from sefaria.model.user_profile import UserProfile, user_link
from sefaria.model.webpage import *
from sefaria.search import index_sheets_by_timestamp as search_index_sheets_by_timestamp
from sefaria.settings import CELERY_ENABLED, MAINTENANCE_MESSAGE, SEARCH_INDEX_ON_SAVE, USE_VARNISH
from sefaria.sheets import get_sheet_categorization_info
from sefaria.system.cache import (
    gen_cache,
    get_cache_elem,
    get_cache_factory,
    get_shared_cache_elem,
    invalidate_cache_by_pattern,
    set_cache_elem,
    set_shared_cache_elem,
)
from sefaria.system.database import db
from sefaria.system.decorators import catch_error_as_http, cors_allow_all

# noinspection PyUnresolvedReferences
from sefaria.system.exceptions import InputError, NoVersionFoundError
from sefaria.utils.chatbot import mark_chatbot_storage_for_clearing
from sefaria.utils.hebrew import has_hebrew, strip_nikkud
from sefaria.utils.util import strip_tags
from sso.adapters import import_gravatar

if USE_VARNISH:
    from sefaria.system.varnish.wrapper import (
        invalidate_all,
        invalidate_counts,
        invalidate_index,
        invalidate_ref,
        invalidate_title,
    )

import structlog

from sefaria.history import record_version_deletion

logger = structlog.get_logger(__name__)


class StaticViewMixin:
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["renderStatic"] = True
        return context


@method_decorator(xframe_options_deny, name="dispatch")
class CustomLoginView(LoginView):
    authentication_form = SefariaLoginForm
    template_name = "base.html"

    def get(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect("/")
        return super().get(request, *args, **kwargs)

    def render_to_response(self, context, **response_kwargs):
        return render_template(
            self.request,
            "base.html",
            {"headerMode": False},
            {
                "title": _("Log in to Sefaria"),
                "desc": _(
                    "Log in to your Sefaria account to make source sheets, write notes, and follow other Sefaria users."
                ),
            },
        )


class CustomLogoutView(StaticViewMixin, LogoutView):
    http_method_names = ["get", "post", "options"]

    def get(self, request, *args, **kwargs):
        # Django >= 5.0 dropped GET on LogoutView. Existing <a href="/logout?next=..."> links
        # in the header / mobile menu still rely on GET, so route GET through the same flow as POST.
        return self.post(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        return mark_chatbot_storage_for_clearing(request, response)

    def get_next_page(self):
        next_page = self.request.GET.get("next")
        if next_page:
            # Validate ?next= against the request host before redirecting. Django's stock
            # LogoutView.get_next_page does this; this override previously skipped it,
            # which combined with GET-based logout would let a crafted /logout?next=...
            # link bounce a user to an attacker-controlled domain (open redirect).
            url_is_safe = url_has_allowed_host_and_scheme(
                url=next_page,
                allowed_hosts={self.request.get_host()},
                require_https=self.request.is_secure(),
            )
            if url_is_safe:
                return resolve_url(next_page)
        return super().get_next_page()


@method_decorator(xframe_options_deny, name="dispatch")
class CustomPasswordResetConfirmView(PasswordResetConfirmView):
    form_class = SefariaSetPasswordForm
    template_name = "base.html"

    def render_to_response(self, context, **response_kwargs):
        # dispatch() calls this directly (bypassing get()/post()) whenever the
        # link is invalid/expired — for BOTH GET and POST. Branch on method so
        # an invalid-link POST still gets JSON, not an HTML page.
        if self.request.method == "POST":
            try:
                data = json.loads(self.request.body)
            except (json.JSONDecodeError, ValueError):
                data = {}
            if data.get("action") == "resend":
                # dispatch() already resolved self.user from the URL's uidb64
                # before checking token validity, so the account is known
                # even though the link itself has expired.
                if self.user is None:
                    return jsonResponse(
                        {
                            "error": "We couldn't find an account for this link.",
                            "_auth": {"code": "no_account_for_link"},
                        },
                        status=400,
                    )
                form = SefariaPasswordResetForm(data={"email": self.user.email})
                if form.is_valid():
                    form.save(
                        request=self.request,
                        domain_override=self.request.get_host(),
                        use_https=self.request.is_secure(),
                        email_template_name="registration/password_reset_email.txt",
                        html_email_template_name="registration/password_reset_email.html",
                    )
                return jsonResponse({})
            return jsonResponse(
                {
                    "error": "This password reset link is no longer valid.",
                    "_auth": {"code": "invalid_reset_link"},
                },
                status=400,
            )
        return render_template(
            self.request,
            "base.html",
            {
                "headerMode": False,
                "authResetUid": self.kwargs.get("uidb64", ""),
                "authResetValid": bool(context.get("validlink")),
            },
            {"title": _("Reset Your Password"), "desc": _("Reset your Sefaria account password.")},
        )

    def post(self, request, *args, **kwargs):
        # Only reached when dispatch() already confirmed validlink=True.
        try:
            data = json.loads(request.body)
        except (json.JSONDecodeError, ValueError):
            return jsonResponse({"error": "Invalid JSON"}, status=400)
        form = self.form_class(
            user=self.user,
            data={
                "new_password1": data.get("new_password1", ""),
                "new_password2": data.get("new_password2", ""),
            },
        )
        if not form.is_valid():
            return jsonResponse({k: v[0] for k, v in form.errors.items()}, status=400)
        form.save()
        request.session.pop(INTERNAL_RESET_SESSION_TOKEN, None)
        return jsonResponse({})


def process_register_form(request, auth_method="session"):
    form = SefariaNewUserForm(request.POST) if auth_method == "session" else SefariaNewUserFormAPI(request.POST)
    token_dict = None
    if form.is_valid():
        with transaction.atomic():
            form.save()
            user = authenticate(email=form.cleaned_data["email"], password=form.cleaned_data["password1"])
            p = UserProfile(id=user.id, user_registration=True)
            p.assign_slug()
            p.join_invited_collections()
            if hasattr(request, "interfaceLang"):
                p.settings["interface_language"] = request.interfaceLang
            p.save()

        import_gravatar(p)
        p.save()  # import_gravatar runs outside the transaction (slow network call) and only mutates p, so it must be saved again here
        # After the last save: the copy runs in the background and only fills in an empty learning level
        dispatch_copy_learning_level_from_ac(p)

        if auth_method == "session":
            auth_login(request, user)
        elif auth_method == "jwt":
            token_dict = TokenObtainPairSerializer().validate(
                {"username": form.cleaned_data["email"], "password": form.cleaned_data["password1"]}
            )
    return {k: v[0] if len(v) > 0 else str(v) for k, v in list(form.errors.items())}, token_dict, form


@api_view(["POST"])
def register_api(request):
    errors, token_dict, _ = process_register_form(request, auth_method="jwt")
    if len(errors) == 0:
        return jsonResponse(token_dict)

    return jsonResponse(errors)


# Maps Django's stable, language-independent error `code` to a frontend-stable token, so
# RegisterView.jsx never has to match on message text (which is gettext_lazy and resolves to
# whatever language is active when read, not when raised). Only used for the web /register JSON
# path; codes with no entry here keep their message text. register_api (Mobile) has no such
# indirection and still text-matches clean_email's account-exists messages verbatim — see the
# comment there.
WEB_REGISTER_ERROR_CODES = {
    "required": "auth.required_field",
    "sso_google_exists": "sso_google_exists",
    "sso_apple_exists": "sso_apple_exists",
    "email_exists": "email_exists",
}


def _web_register_errors(form):
    errors = {}
    for field, field_errors in form.errors.as_data().items():
        error = field_errors[0]
        errors[field] = WEB_REGISTER_ERROR_CODES.get(error.code, error.messages[0])
    return errors


@xframe_options_deny
def register(request):
    if request.user.is_authenticated:
        return redirect("/")

    next_url = request.GET.get("next", "")

    if request.method == "POST":
        errors, __, form = process_register_form(request)
        if len(errors) == 0:
            if "new?assignment=" in request.POST.get("next", ""):
                next_url = request.POST.get("next", "")
            else:
                next_url = request.POST.get("next", "/")
                parsed = urlparse(next_url)
                next_url = urlunparse(
                    parsed._replace(query=urlencode(parse_qsl(parsed.query) + [("welcome", "to-sefaria")]))
                )
            if not url_has_allowed_host_and_scheme(
                url=next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
            ):
                next_url = "/"
            if "noredirect" in request.POST:
                return jsonResponse({"redirect": next_url})
            return HttpResponseRedirect(next_url)
        if "noredirect" in request.POST:
            return jsonResponse(_web_register_errors(form))
    else:
        if request.GET.get("educator", ""):
            form = SefariaNewUserForm(initial={"subscribe_educator": True})
        else:
            form = SefariaNewUserForm()

    return render_template(
        request,
        "base.html",
        {"headerMode": False},
        {
            "form": form,
            "next": next_url,
            "title": _("Create an Account"),
            "desc": _("Create an account on Sefaria to make source sheets, take notes and follow other people."),
        },
    )


def maintenance_message(request):
    resp = render_template(request, "static/maintenance.html", None, {"message": MAINTENANCE_MESSAGE}, status=503)
    return resp


@csrf_exempt
def generic_subscribe_to_newsletter_api(request, org, email):
    """
    Generic view for subscribing a user to a newsletter
    """
    org_subscribe_fn_map = {
        "sefaria": subscribe_sefaria_newsletter,
        "steinsaltz": subscribe_steinsaltz,
    }
    body = json.loads(request.body)
    first_name = body.get("firstName")
    last_name = body.get("lastName")
    if not first_name or not last_name:
        return jsonResponse({"error": "You must provide first and last name."})
    try:
        subscribe = org_subscribe_fn_map.get(org)
        if not subscribe:
            return jsonResponse({"error": f"Organization '{org}' not recognized."})
        if subscribe(request, email, first_name, last_name):
            return jsonResponse({"status": "ok"})
        logger.error("Failed to subscribe to list")
        return jsonResponse({"error": _("Sorry, there was an error.")})
    except ValueError as e:
        logger.error(f"Failed to subscribe to list: {e}")
        return jsonResponse({"error": _("Sorry, there was an error.")})


@csrf_exempt
def subscribe_sefaria_newsletter_view(request, email):
    return generic_subscribe_to_newsletter_api(request, "sefaria", email)


def subscribe_sefaria_newsletter(request, email, first_name, last_name):
    """
    API for subscribing to mailing lists
    * By default, the user's email address is subscribed to the default lists: "Master," "General Updates" (or the one for Hebrew), and "Educator Updates" (if the user is an educator).
    * If the user's email address already exists, the email address to those lists is not resubscribed to those lists
    * When you provide additional newsletter mailing lists, the email address will be subscribed to those lists, along with the default ones, if the email address does not already exist.
    * However, if we pass the email address with any of those default newsletter lists as additional ones, Salesforce will resubscribe the email address to those lists.
    """
    body = json.loads(request.body)
    language = body.get("language", "")
    educator = body.get("educator", False)
    mailing_lists = body.get("lists", [])
    crm_mediator = CrmMediator()
    return crm_mediator.subscribe_to_lists(
        email, first_name, last_name, educator=educator, lang=language, mailing_lists=mailing_lists
    )


@csrf_exempt
def get_available_newsletter_mailing_lists(request):
    try:
        return jsonResponse({"newsletter_mailing_lists": CrmMediator().get_available_lists()})
    except SalesforceNewsletterListRetrievalError as e:
        return jsonResponse({"error": str(e)}, status=502)
    except:
        return jsonResponse({"error": "Unknown error occurred"}, status=500)


def subscribe_steinsaltz(request, email, first_name, last_name):
    """
    API for subscribing to Steinsaltz newsletter
    """
    import requests

    data = {
        "first_name": first_name,
        "last_name": last_name,
        "email": email,
    }
    headers = {"Content-Type": "application/json"}
    response = requests.post("https://steinsaltz-center.org/api/mailer", data=json.dumps(data), headers=headers)
    return response.ok


@login_required
def unlink_gauth(request):
    profile = UserProfile(id=request.user.id)
    try:
        profile.update({"gauth_token": None, "gauth_email": None})
        profile.save()
        redir = bool(int(request.GET.get("redirect", True)))
        if redir:
            return redirect(f"/profile/{profile.slug}")
        return jsonResponse({"status": "ok"})
    except:
        return jsonResponse({"error": "Failed to delete Google account"})


def generate_feedback(request):

    data = json.loads(request.POST.get("json", {}))

    fb_type = data.get("type", None)
    refs = data.get("refs", None)
    url = data.get("url", None)
    versions = data.get("currVersions", None)
    uid = data.get("uid", None)
    from_email = data.get("email", None)
    msg = data.get("msg", None)

    if not from_email:
        from_email = model.user_profile.UserProfile(id=uid).email

    if fb_type == "content_issue":
        to_email = "corrections@sefaria.org"
        subject = "Correction from website - " + " / ".join(refs)
        message_html = (
            msg + "\n\n" + "refs: " + " / ".join(refs) + "\n" + "versions: " + str(versions) + "\n\n" + "URL: " + url
        )
    elif fb_type == "user_testing":
        to_email = "gabriel@sefaria.org"
        subject = "User Testing Sign Up"
        message_html = "Hi! I want to sign up for user testing!"
    else:
        to_email = "hello@sefaria.org"
        subject = "Feedback from website - " + fb_type.replace("_", " ")
        message_html = msg + "\n\n" + "URL: " + url

    try:
        send_email(subject, message_html, from_email, to_email)
        return jsonResponse({"status": "ok"})
    except:
        return jsonResponse({"error": _("Sorry, there was an error.")})


def data_js(request):
    """
    Javascript populating dynamic data like book lists, toc.
    """
    response = render(request, "js/data.js", content_type="text/javascript; charset=utf-8")
    patch_cache_control(response, max_age=31536000, immutable=True)
    # equivalent to: response['Cache-Control'] = 'max-age=31536000, immutable'
    # cache for a year (cant cache indefinitely) and mark immutable so browser cache never revalidates.
    # This saves any roundtrip to the server untill the data.js url is changed upon update.
    return response


def sefaria_js(request):
    """
    Packaged Sefaria.js.
    """
    data_js = render_to_string("js/data.js", context={}, request=request)
    sefaria_js = read_webpack_bundle("SEFARIA_JS")
    attrs = {
        "data_js": data_js,
        "sefaria_js": sefaria_js,
    }

    return render(request, "js/sefaria.js", attrs, content_type="text/javascript; charset=utf-8")


def linker_js(request, linker_version=None):
    """
    Javascript of Linker plugin.
    """
    linker_version = linker_version or remoteConfigCache.get(CURRENT_LINKER_VERSION, "3")

    if linker_version == "3":
        # linker.v3 is bundled using webpack as opposed to previous versions which are django templates
        return HttpResponse(read_webpack_bundle("LINKER"), content_type="text/javascript; charset=utf-8")

    linker_link = "js/linker.v" + linker_version + ".js"

    attrs = {
        "book_titles": json.dumps(
            model.library.citing_title_list("en") + model.library.citing_title_list("he"), ensure_ascii=False
        )
    }

    return render(request, linker_link, attrs, content_type="text/javascript; charset=utf-8")


def linker_js_map(request):
    return HttpResponse(read_webpack_bundle_map("LINKER"), content_type="application/json")


@api_view(["POST"])
def find_refs_report_api(request):
    from sefaria.system.database import db

    post = json.loads(request.body)
    db.linker_feedback.insert_one(post)
    return jsonResponse({"ok": True})


FIND_REFS_TASK_EXPIRES_SECONDS = 60


@cors_allow_all
@api_view(["POST", "OPTIONS"])
def find_refs_api(request):
    from sefaria.helper.linker.linker import FindRefsInput, unpack_find_refs_request
    from sefaria.helper.linker.tasks import find_refs_api_task

    request_text, options, metadata = unpack_find_refs_request(request)
    find_refs_input = FindRefsInput(request_text, options, metadata)
    async_result = find_refs_api_task.apply_async(
        args=(asdict(find_refs_input),),
        queue=CeleryQueue.FIND_REFS.value,
        # The linker client gives up polling after ~60s (its 15 retries, in static/js/linker.v3/main.js, run out
        # before maxRetryTime). Past that nobody is waiting for the result, so workers should skip the task.
        expires=FIND_REFS_TASK_EXPIRES_SECONDS,
    )
    logger.info(
        "find_refs_api:enqueued",
        task_id=async_result.id,
        lang=find_refs_input.text.lang,
        title_len=len(find_refs_input.text.title or ""),
        body_len=len(find_refs_input.text.body or ""),
    )
    return jsonResponse({"task_id": async_result.id}, status=202)


@cors_allow_all
@api_view(["GET", "OPTIONS"])
def async_task_status_api(request, task_id: str):
    """
    Poll the task. If complete, include the result.
    Otherwise, return state (and any meta/progress).
    """
    result = AsyncResult(task_id)

    state = result.state

    payload = {
        "task_id": task_id,
        "state": state,
        "ready": result.ready(),
    }

    # Include progress/meta if your task updates self.update_state(meta=...)
    # Celery exposes that as `result.info` even while running
    if result.info is not None and state not in ("SUCCESS", "FAILURE"):
        payload["meta"] = result.info

    if result.failed():
        # result.result is the exception instance
        payload["error"] = str(result.result)
        logger.error("async_task_status_api:failed", task_id=task_id, state=state, error=payload["error"])
        return jsonResponse(payload, status=500)

    if result.successful():
        payload["result"] = result.result
        # summarize result shape if dict-like
        try:
            result_dict = result.result if isinstance(result.result, dict) else {}
            title_results = len(
                result_dict.get("title", {}).get("results", []) if isinstance(result_dict.get("title"), dict) else []
            )
            body_results = len(
                result_dict.get("body", {}).get("results", []) if isinstance(result_dict.get("body"), dict) else []
            )
        except Exception:
            title_results, body_results = None, None
        logger.info(
            "async_task_status_api:success",
            task_id=task_id,
            state=state,
            title_results=title_results,
            body_results=body_results,
        )
        return jsonResponse(payload, status=200)

    # PENDING / STARTED / RETRY
    logger.info("async_task_status_api:pending", task_id=task_id, state=state)
    return jsonResponse(payload, status=202)


@api_view(["GET"])
def websites_api(request, domain):
    cb = request.GET.get("callback", None)
    domain = normalize_webpage_url(domain)
    website = WebSite().load({"domains": domain})
    if website is None:
        return jsonResponse({"error": f"no website found with domain: '{domain}'"})
    return jsonResponse(website.contents(), cb)


def linker_data_api(request, titles):
    if request.method == "GET":
        cb = request.GET.get("callback", None)
        res = {}
        title_regex = title_regex_api(request, titles, json_response=False)
        if "error" in title_regex:
            res["error"] = title_regex.pop("error")
        res["regexes"] = title_regex
        url = request.GET.get("url", "")
        domain = webpage_domain_for_url(normalize_webpage_url(url))

        website_match = WebSiteSet(
            {"domains": domain}
        )  # we know there can only be 0 or 1 matches found because of a constraint
        # enforced in Sefaria-Data/sources/WebSites/populate_web_sites.py
        res["exclude_from_tracking"] = (
            getattr(website_match[0], "exclude_from_tracking", "") if website_match.count() == 1 else ""
        )
        resp = jsonResponse(res, cb)
        return resp
    return jsonResponse({"error": "Unsupported HTTP method."})


def title_regex_api(request, titles, json_response=True):
    if request.method == "GET":
        cb = request.GET.get("callback", None)
        parentheses = bool(int(request.GET.get("parentheses", False)))
        res = {}
        titles = set(titles.split("|"))
        errors = []
        # check request.domain and then look up in WebSites collection to get linker_params and return both resp and linker_params
        for title in titles:
            lang = "he" if has_hebrew(title) else "en"
            try:
                re_string = model.library.get_regex_string(
                    title, lang, anchored=False, for_js=True, parentheses=parentheses
                )
                res[title] = re_string
            except (AttributeError, AssertionError) as e:
                # There are normal errors here, when a title matches a schema node, the chatter fills up the logs.
                # logger.warning(u"Library._build_ref_from_string() failed to create regex for: {}.  {}".format(title, e))
                errors.append(f"{title} : {e}")
        if len(errors):
            res["error"] = errors
        resp = jsonResponse(res, cb)
        return resp if json_response else res
    return (
        jsonResponse({"error": "Unsupported HTTP method."}) if json_response else {"error": "Unsupported HTTP method."}
    )


def bundle_many_texts(
    refs,
    use_text_family=False,
    as_sized_string=False,
    min_char=None,
    max_char=None,
    translation_language_preference=None,
    english_version=None,
    hebrew_version=None,
):
    res = {}
    for tref in refs:
        try:
            oref = model.Ref(tref)
            lang = "he" if has_hebrew(tref) else "en"
            if use_text_family:
                # Legacy: only reached via ?useTextFamily=1, which we don't send ourselves anymore --
                # kept for templates/js/linker.v2.js, an old embed script possibly still live on
                # third-party sites we don't control.
                from sefaria.model.legacy_text import TextFamily

                text_fam = TextFamily(
                    oref,
                    commentary=0,
                    context=0,
                    pad=False,
                    translationLanguagePreference=translation_language_preference,
                    stripItags=True,
                    lang="he",
                    version=hebrew_version,
                    lang2="en",
                    version2=english_version,
                )
                he = text_fam.he
                en = text_fam.text
                res[tref] = {
                    "he": he,
                    "en": en,
                    "lang": lang,
                    "ref": oref.normal(),
                    "primary_category": text_fam.contents()["primary_category"],
                    "heRef": oref.he_normal(),
                    "url": oref.url(),
                }
            else:
                # Keyed by direction, not real language -- TopicPage.jsx's source/translation
                # toggle works on the old en/he-as-ltr/rtl dichotomy, not genuine isSource matching.
                he_tc = oref.text(direction="rtl", vtitle=hebrew_version)
                en_tc = (
                    oref.text(translation_language_preference, vtitle=english_version)
                    if translation_language_preference
                    else oref.text(direction="ltr", vtitle=english_version)
                )
                if hebrew_version and he_tc.is_empty():
                    raise NoVersionFoundError(f"{oref.normal()} does not have the Hebrew version: {hebrew_version}")
                if english_version and en_tc.is_empty():
                    raise NoVersionFoundError(f"{oref.normal()} does not have the English version: {english_version}")

                if as_sized_string:
                    kwargs = {}
                    if min_char:
                        kwargs["min_char"] = min_char
                    if max_char:
                        kwargs["max_char"] = max_char
                    he_text = he_tc.as_sized_string(**kwargs)
                    en_text = en_tc.as_sized_string(**kwargs)
                else:
                    he = he_tc.text
                    en = en_tc.text
                    # these could be flattened on the client, if need be.
                    he_text = he if isinstance(he, str) else JaggedTextArray(he).flatten_to_string()
                    en_text = en if isinstance(en, str) else JaggedTextArray(en).flatten_to_string()

                res[tref] = {
                    "he": he_text,
                    "en": en_text,
                    "lang": lang,
                    "ref": oref.normal(),
                    "heRef": oref.he_normal(),
                    "url": oref.url(),
                }
        except (InputError, ValueError, AttributeError, KeyError):
            # referer = request.META.get("HTTP_REFERER", "unknown page")
            # This chatter fills up the logs.  todo: put in it's own file
            # logger.warning(u"Linker failed to parse {} from {} : {}".format(tref, referer, e))
            res[tref] = {"error": 1}
    return res


def bulktext_api(request, refs):
    """
    Used by the linker.
    :param request:
    :param refs:
    :return:
    """
    if request.method == "GET":
        cb = request.GET.get("callback", None)
        refs = set(refs.split("|"))

        def g(x):
            return request.GET.get(x, None)

        min_char = int(g("minChar")) if g("minChar") else None
        max_char = int(g("maxChar")) if g("maxChar") else None
        use_text_family = g("useTextFamily") == "1"
        res = bundle_many_texts(
            refs, use_text_family, g("asSizedString"), min_char, max_char, g("transLangPref"), g("ven"), g("vhe")
        )
        resp = jsonResponse(res, cb)
        return resp


@csrf_exempt
def linker_tracking_api(request):
    """
    API tracking hits on the linker and storing webpages from them.
    """
    if request.method != "POST":
        return jsonResponse({"error": "Method not implemented."})

    j = request.POST.get("json")
    if not j:
        return jsonResponse({"error": "Missing 'json' parameter in post data."})
    data = json.loads(j)

    status, webpage = WebPage.add_or_update_from_linker(data)

    return jsonResponse({"status": status})


def passages_api(request, refs):
    """
    Returns a dictionary, mapping the refs in the request to the sugya that they're a part of.

    :param request:
    :param refs:
    :return:
    """
    if request.method == "GET":
        response = {}
        cb = request.GET.get("callback", None)
        refs = set(refs.split("|"))

        # TODO: Use PassageSet, so that it can be packaged as one query
        for tref in refs:
            try:
                oref = Ref(tref)
                p = Passage().load({"ref_list": oref.normal()})
                if p:
                    response[tref] = p.full_ref
                else:
                    response[tref] = oref.normal()
            except InputError:
                response[tref] = tref  # is this the best thing to do?  It passes junk along...

        resp = jsonResponse(response, cb)
        return resp


@login_required
def collections_image_upload(request, resize_image=True):
    import uuid
    from io import BytesIO
    from tempfile import NamedTemporaryFile

    from PIL import Image

    if request.method == "POST":
        MAX_FILE_MB = 2
        MAX_FILE_SIZE = MAX_FILE_MB * 1024 * 1024
        MAX_FILE_DIMENSIONS = (1048, 1048)
        uploaded_file = request.FILES["file"]
        if uploaded_file.size > MAX_FILE_SIZE:
            return jsonResponse({"error": "Uploaded files must be smaller than %dMB." % MAX_FILE_MB})
        name, extension = os.path.splitext(uploaded_file.name)
        with NamedTemporaryFile(suffix=extension) as temp_uploaded_file:
            temp_uploaded_file.write(uploaded_file.read())
            image = Image.open(temp_uploaded_file)
            resized_image_file = BytesIO()
            if resize_image:
                image.thumbnail(MAX_FILE_DIMENSIONS, Image.LANCZOS)
            image.save(resized_image_file, optimize=True, quality=70, format="PNG")
            resized_image_file.seek(0)
            bucket_name = GoogleStorageManager.COLLECTIONS_BUCKET
            unique_file_name = f"{request.user.id}-{uuid.uuid1()}.{uploaded_file.name[-3:].lower()}"
            try:
                url = GoogleStorageManager.upload_file(resized_image_file, unique_file_name, bucket_name)
                return jsonResponse({"status": "success", "url": url})
            except:
                return jsonResponse({"error": "There was an error uploading your file."})
    else:
        return jsonResponse({"error": "Unsupported HTTP method."})


@staff_member_required
def reset_cache(request):
    model.library.rebuild()

    if USE_VARNISH:
        invalidate_all()

    return HttpResponseRedirect("/?m=Cache-Reset")


@staff_member_required
def rebuild_linker_resolvers(request):
    """
    Enqueue an async rebuild of RefResolver and CategoryResolver for selected linker
    languages. Used by /linker-editor after linker metadata edits. Runs on a worker
    since walking the library to rebuild a resolver can take several seconds; poll the
    returned task_id via /api/async/<task_id>.
    """
    try:
        body = json.loads(request.body.decode("utf-8")) if request.body else {}
    except ValueError:
        return jsonResponse({"error": "Invalid JSON."}, status=400)

    from sefaria.helper import linker_editor

    try:
        task_id = linker_editor.enqueue_rebuild_linker_resolvers(body.get("langs", ["en", "he"]))
    except InputError as e:
        return jsonResponse({"error": str(e)}, status=400)

    return jsonResponse({"task_id": task_id}, status=202)


@staff_member_required
def reset_websites_data(request):
    website_set = [w.contents() for w in WebSiteSet()]
    gen_cache.publish("websites_data", website_set)
    return HttpResponseRedirect("/?m=Website-Data-Reset")


@staff_member_required
def reset_index_cache_for_text(request, title):
    try:
        index = model.library.get_index(title)
    except BookNameError:
        # The title may have been renamed in a Celery worker whose cache update
        # hasn't propagated to this web-server process yet. Load fresh from DB.
        index = model.Index().load({"title": title})
        if index is None:
            return HttpResponseRedirect("/?m=Title-Not-Found")

    model.library.refresh_index_record_in_cache(index)
    model.library.reset_text_titles_cache()

    if USE_VARNISH:
        invalidate_title(index.title)

    return HttpResponseRedirect("/%s?m=Cache-Reset" % model.Ref(title).url())


"""@staff_member_required
def view_cached_elem(request, title):
    return HttpResponse(get_template_cache('texts_list'), status=200)
"""


@staff_member_required
def reset_cached_api(request, apiurl):
    """
    This admin call gets the url of the original api that we wish to reset, backwards resolves that original function and gets its data back into cache
    :param request:
    :param apiurl:
    :return:
    """
    from undecorated import undecorated

    # from importlib import import_module
    try:
        match = resolve(f"/api/{apiurl}")
        # mod = import_module(".".join(match.view_name.split(".")[:-1])) Dont actually need this, resolve gets us the func itself
        # func = mod.__getattribute__(match.func.func_name)

        if "django_cache" in match.func.__dict__:
            api_view = undecorated(match.func)
            redecorated_api_view = scache.django_cache(action="reset")(api_view)
            redecorated_api_view(request, *match.args, **match.kwargs)

            return HttpResponseRedirect(f"/api/{apiurl}")
        raise Http404("API not in cache")

    except Resolver404:
        logger.warn("Attempted to reset invalid url")
        raise Http404
    except Exception:
        logger.warn(f"Unable to reset cache for {apiurl}")
        raise Http404


@staff_member_required
def reset_counts(request, title=None):
    if title:
        try:
            i = model.library.get_index(title)
        except:
            return HttpResponseRedirect("/dashboard?m=Unknown-Book")
        vs = model.VersionState(index=i)
        vs.refresh()

        return HttpResponseRedirect("/%s?m=Counts-Rebuilt" % model.Ref(i.title).url())
    model.refresh_all_states()

    return HttpResponseRedirect("/?m=Counts-Rebuilt")


@staff_member_required
def delete_orphaned_counts(request):
    remove_old_counts()
    # the template cache is shared by every process, so no propagation step is needed
    scache.delete_template_cache("texts_dashboard")

    return HttpResponseRedirect("/dashboard?m=Orphaned-counts-deleted")


@staff_member_required
def rebuild_toc(request):
    model.library.rebuild_toc()
    return HttpResponseRedirect("/?m=TOC-Rebuilt")


@staff_member_required
def rebuild_auto_completer(request):
    # Three builders, each of which wraps itself: group them so one click reports once.
    with build_pathway("rebuild_auto_completer"):
        library.build_full_auto_completer()
        gen_cache.mark_fresh("full_auto_completer")
        library.build_lexicon_auto_completers()
        gen_cache.mark_fresh("lexicon_auto_completer")
        library.build_cross_lexicon_auto_completer()
        gen_cache.mark_fresh("cross_lexicon_auto_completer")

    return HttpResponseRedirect("/?m=auto-completer-Rebuilt")


@staff_member_required
def reset_varnish(request, tref):
    if USE_VARNISH:
        oref = model.Ref(tref)
        if oref.is_book_level():
            invalidate_index(oref.index)
            invalidate_counts(oref.index)
        invalidate_ref(oref)
        return HttpResponseRedirect(f"/?m=Varnish-Reset-For-{oref.url()}")
    return HttpResponseRedirect("/?m=Varnish-Not-Enabled")


@staff_member_required
def reset_ref(request, tref):
    """
    resets cache, versionstate, toc, varnish, & book TOC template
    :param tref:
    :return:
    """
    try:
        oref = model.Ref(tref)
    except InputError:
        # in the case of index title change, you may need to refresh cache to get the current index since title changes now happen in celery
        library.refresh_index_record_in_cache(tref)
        oref = model.Ref(tref)
    if oref.is_book_level():
        model.library.refresh_index_record_in_cache(oref.index)
        model.library.reset_text_titles_cache()
        index = model.library.get_index(tref)  # Get a fresh instance of the index
        vs = model.VersionState(index=index)
        vs.refresh()
        model.library.update_index_in_toc(index)

        if USE_VARNISH:
            invalidate_title(oref.index.title)

        return HttpResponseRedirect(f"/{oref.url()}?m=Reset-Index")

    if USE_VARNISH:
        invalidate_ref(oref)
        return HttpResponseRedirect(f"/{oref.url()}?m=Reset-Ref")

    return HttpResponseRedirect("/?m=Nothing-to-Reset")


@staff_member_required
def rebuild_auto_links(request, title):
    from sefaria.helper.link import rebuild_links_for_title as rebuild

    rebuild(title, request.user.id)
    return HttpResponseRedirect("/?m=Automatic-Links-Rebuilt-on-%s" % title)


@staff_member_required
def rebuild_citation_links(request, title):
    from sefaria.helper.link import rebuild_links_from_text as rebuild

    rebuild(title, request.user.id)
    return HttpResponseRedirect("/?m=Citation-Links-Rebuilt-on-%s" % title)


@csrf_exempt
@webhook_auth_or_staff_required
def rebuild_shared_cache(request):
    regenerating = get_shared_cache_elem("regenerating")
    status = "build in progress" if regenerating else "start rebuilding"
    if not regenerating:
        set_shared_cache_elem("regenerating", True)
        library.init_shared_cache(rebuild=True)
    return jsonResponse({"status": status})


@staff_member_required
def delete_citation_links(request, title):
    delete_links_from_text(title, request.user.id)
    return HttpResponseRedirect("/?m=Citation-Links-Deleted-on-%s" % title)


@staff_member_required
def cache_stats(request):
    import resource

    from reader.templatetags.sefaria_tags import he_ref_link_cache, ref_link_cache
    from sefaria.model import library
    from sefaria.model.user_profile import public_user_data_cache
    from sefaria.utils.util import get_size
    # from sefaria.sheets import last_updated

    index_tref_map = model.Ref._RefCacheType__index_tref_map

    resp = {
        "ref_cache_size": f"{model.Ref.cache_size():,}",
        "index_tref_map_size": f"{len(index_tref_map):,}",
        "public_user_data_size": f"{len(public_user_data_cache):,}",
        "ref_link_cache_size": f"{len(ref_link_cache):,}",
        "he_ref_link_cache_size": f"{len(he_ref_link_cache):,}",
        "memory_usage": f"{resource.getrusage(resource.RUSAGE_SELF).ru_maxrss:,}",
        "library_cache_stats": {
            name: {
                "size": f"{len(cache):,}",
            }
            for name, cache in model.library.__dict__.items()
            if isinstance(cache, dict)
        },
    }

    if request.GET.get("bytes") == "1":
        resp["ref_cache_bytes"] = model.Ref.cache_size_bytes()
        resp["index_tref_map_bytes"] = f"{get_size(index_tref_map):,}"
        resp["he_ref_link_cache_bytes"] = f"{get_size(he_ref_link_cache):,}"
        resp["ref_link_cache_bytes"] = f"{get_size(ref_link_cache):,}"
        resp["public_user_data_bytes"] = f"{get_size(public_user_data_cache):,}"

        for name, cache in model.library.__dict__.items():
            if resp["library_cache_stats"].get(name):
                resp["library_cache_stats"][name]["bytes"] = f"{get_size(cache):,}"

    return jsonResponse(resp)


@staff_member_required
def cache_dump(request):
    resp = {"ref_cache_dump": model.Ref.cache_dump()}
    return jsonResponse(resp)


@staff_member_required
def memory_summary(request):
    """
    API endpoint that returns a summary of memory usage by object type.
    Accepts an optional 'limit' GET parameter to limit the number of object types returned.
    Returns:
        JSON response containing a list of object types with their count and size in bytes.
    Example:
        {
            "memory_summary": [
                {"type": "list", "count": 1500, "size": 240000},
                {"type": "dict", "count": 800, "size": 160000},
                ...
            ]
        }
    Example:
        /memory_summary?limit=10
    """
    from pympler import muppy, summary

    limit_param = request.GET.get("limit")
    try:
        limit = int(limit_param) if limit_param is not None else None
    except ValueError:
        return jsonResponse({"error": "limit must be an integer"}, status=400)

    all_objects = muppy.get_objects()
    summarized = summary.summarize(all_objects)
    if limit is not None:
        summarized = summarized[:limit]

    data = [{"type": type_name, "count": int(count), "size": int(size)} for type_name, count, size in summarized]
    return jsonResponse({"memory_summary": data})


@staff_member_required
def export_all(request):
    start = datetime.now()
    try:
        start_export_all()
        resp = {"status": "ok"}
    except Exception as e:
        resp = {"error": str(e)}
    resp["time"] = (datetime.now() - start).seconds
    return jsonResponse(resp)


@staff_member_required
def cause_error(request):
    resp = {}
    logger.error("This is a simple error")
    try:
        pass
    except Exception:
        logger.exception("An Exception has ocurred in the code")
    return jsonResponse(resp)


@staff_member_required
def account_stats(request):
    from django.contrib.auth.models import User

    from sefaria.stats import account_creation_stats

    html = account_creation_stats()
    html += f"\n\nTotal Accounts: {User.objects.count()}"

    return HttpResponse("<pre>" + html + "<pre>")


@staff_member_required
def sheet_stats(request):
    from dateutil.relativedelta import relativedelta

    html = ""

    html += "Total Sheets: %d\n" % len(list(db.sheets.find()))
    html += "Public Sheets: %d\n" % len(list(db.sheets.find({"status": "public"})))

    html += "\n\nYearly Totals Sheets / Public Sheets / Sheet Creators:\n\n"
    today = datetime.today()
    start = today.replace(year=today.year + 1, month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
    years = 5
    for i in range(years):
        end = start
        start = end - relativedelta(years=1)
        query = {"dateCreated": {"$gt": start.isoformat(), "$lt": end.isoformat()}}
        cursor = db.sheets.find(query)
        total = len(list(cursor.clone()))
        creators = len(cursor.distinct("owner"))
        query = {"dateCreated": {"$gt": start.isoformat(), "$lt": end.isoformat()}, "status": "public"}
        ptotal = len(list(db.sheets.find(query)))
        html += "{}: {} / {} / {}\n".format(start.strftime("%Y"), total, ptotal, creators)

    html += "\n\nUnique Source Sheet creators per month:\n\n"
    start = datetime.today().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    months = 30
    for i in range(months):
        end = start
        start = end - relativedelta(months=1)
        query = {"dateCreated": {"$gt": start.isoformat(), "$lt": end.isoformat()}}
        n = db.sheets.find(query).distinct("owner")
        html += "%s: %d\n" % (start.strftime("%b %y"), len(n))

    html += "\n\nUnique Source Sheet creators per year:\n\n"
    end = datetime.today()
    start = datetime.today().replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
    query = {"dateCreated": {"$gt": start.isoformat(), "$lt": end.isoformat()}}
    n = db.sheets.find(query).distinct("owner")
    html += "%s YTD: %d\n" % (start.strftime("%Y"), len(n))
    years = 3
    for i in range(years):
        end = start
        start = end - relativedelta(years=1)
        query = {"dateCreated": {"$gt": start.isoformat(), "$lt": end.isoformat()}}
        n = db.sheets.find(query).distinct("owner")
        html += "%s: %d\n" % (start.strftime("%Y"), len(n))

    html += "\n\nAll time contributors:\n\n"
    all_sheet_makers = db.sheets.distinct("owner")
    public_sheet_makers = db.sheets.find({"status": "public"}).distinct("owner")
    public_contributors = set(db.history.distinct("user") + public_sheet_makers)
    all_contributors = set(db.history.distinct("user") + all_sheet_makers)

    html += "Public Sheet Makers: %d\n" % len(public_sheet_makers)
    html += "All Sheet Makers: %d\n" % len(all_sheet_makers)
    html += "Public Contributors: %d\n" % len(public_contributors)
    html += "Public Contributors and Source Sheet Makers: %d\n" % len(all_contributors)

    return HttpResponse("<pre>" + html + "<pre>")


@staff_member_required
def untagged_sheets(request):
    html = ""
    page = int(request.GET.get("page", 0))
    page_size = 100
    sheets = (
        db.sheets.find({"status": "public", "tags": []}, {"id": 1, "title": 1}).limit(page_size).skip(page_size * page)
    )

    for sheet in sheets:
        html += "<li><a href='/sheets/%d' target='_blank'>%s</a></li>" % (sheet["id"], strip_tags(sheet["title"]))
    html += "<br><a href='/admin/untagged-sheets?page=%d'>More ›</a>" % (page + 1)

    return HttpResponse("<html><h1>Untagged Public Sheets</h1><ul>" + html + "</ul></html>")


@staff_member_required
def categorize_sheets(request):
    props = base_props(request)
    categorize_props = get_sheet_categorization_info("categories")
    props.update(categorize_props)
    propsJSON = json.dumps(props, ensure_ascii=False)
    context = {
        "title": "Categorize Sheets",
        "description": "Retrieve the latest uncategorized, public sheet and allow user to tag",
        "propsJSON": propsJSON,
    }
    return render(request, "static/categorize-sheets.html", context)


@staff_member_required
def sheet_spam_dashboard(request):

    from django.contrib.auth.models import User

    if request.method == "POST":
        return jsonResponse({"error": f"Unsupported Method: {request.method}"})

    date = request.GET.get("date", None)

    if date:
        date = datetime.strptime(date, "%Y-%m-%d")

    else:
        date = request.GET.get("date", datetime.now() - timedelta(days=30))

    earliest_new_user_id = User.objects.filter(date_joined__gte=date).order_by("date_joined")[0].id

    regex = r'.*(?!href=[\'"](\/|http(s)?:\/\/(www\.)?sefaria).+[\'"])(href).*'
    sheets = db.sheets.find(
        {
            "sources.ref": {"$exists": False},
            "dateCreated": {"$gt": date.strftime("%Y-%m-%dT%H:%M:%S.%f")},
            "owner": {"$gt": earliest_new_user_id},
            "includedRefs": {"$size": 0},
            "reviewed": {"$ne": True},
            "$or": [
                {"sources.outsideText": {"$regex": regex}},
                {"sources.comment": {"$regex": regex}},
                {"sources.outsideBiText.en": {"$regex": regex}},
                {"sources.outsideBiText.he": {"$regex": regex}},
            ],
        }
    )

    sheets_list = []

    for sheet in sheets:
        sheets_list.append({"id": sheet["id"], "title": strip_tags(sheet["title"]), "owner": user_link(sheet["owner"])})

    return render_template(
        request,
        "spam_dashboard.html",
        None,
        {
            "title": "Potential Spam Sheets since %s" % date.strftime("%Y-%m-%d"),
            "sheets": sheets_list,
            "type": "sheet",
        },
    )


@staff_member_required
def profile_spam_dashboard(request):

    from django.contrib.auth.models import User

    if request.method == "POST":
        return jsonResponse({"error": f"Unsupported Method: {request.method}"})

    date = request.GET.get("date", None)

    if date:
        date = datetime.strptime(date, "%Y-%m-%d")

    else:
        date = request.GET.get("date", datetime.now() - timedelta(days=30))

    earliest_new_user_id = User.objects.filter(date_joined__gte=date).order_by("date_joined")[0].id

    regex = r'.*(?!href=[\'"](\/|http(s)?:\/\/(www\.)?sefaria).+[\'"])(href).*'

    spam_keywords_regex = r"(?i).*support.*|.*coin.*|.*helpline.*|.*base.*"

    users_to_check = db.profiles.find(
        {
            "$and": [
                {
                    "id": {"$gt": earliest_new_user_id},
                    "reviewed": {"$ne": True},
                    "settings.reading_history": {"$ne": False},
                },
                {
                    "$or": [
                        {"website": {"$ne": ""}},
                        {"facebook": {"$ne": ""}},
                        {"twitter": {"$ne": ""}},
                        {"youtube": {"$ne": ""}},
                        {"linkedin": {"$ne": ""}},
                        {"bio": {"$regex": regex}},
                        {"slug": {"$regex": spam_keywords_regex}},
                    ]
                },
            ]
        }
    )

    profiles_list = []

    for user in users_to_check:
        history_count = len(list(db.user_history.find({"uid": user["id"], "book": {"$ne": "Sheet"}})))
        if history_count < 10:
            profile = model.user_profile.UserProfile(id=user["id"])

            profiles_list.append(
                {
                    "name": f"{profile.first_name} {profile.last_name}",
                    "email": profile.email,
                    "id": user["id"],
                    "slug": user["slug"],
                    "bio": strip_tags(user["bio"][0:250]),
                    "website": user["website"][0:50],
                }
            )

    return render_template(
        request,
        "spam_dashboard.html",
        None,
        {
            "title": "Potential Spam Profiles since %s" % date.strftime("%Y-%m-%d"),
            "profiles": profiles_list,
            "type": "profile",
        },
    )


@staff_member_required
def delete_user_by_email(request):
    from django.contrib.auth.models import User

    from sefaria.utils.user import delete_user_account

    if request.method == "GET":
        form = SefariaDeleteUserForm()
        return render_template(request, "registration/delete_user_account.html", None, {"form": form, "next": next})
    if request.method == "POST":
        user = User.objects.get(id=request.user.id)
        email = request.POST.get("email")
        password = request.POST.get("password")
        try:
            if not user.check_password(password):
                return jsonResponse({"failure": "incorrect password"})
        except:
            return jsonResponse({"failure": "incorrect password"})
        try:
            id_to_delete = UserProfile(email=email)
            if delete_user_account(id_to_delete.id, False):
                return jsonResponse({"success": f"deleted user {email}"})
            return jsonResponse({"failure": "user not deleted: try again or contact a developer"})
        except:
            return jsonResponse({"failure": "user not deleted: try again or contact a developer"})


@staff_member_required
def delete_sheet_by_id(request):

    from django.contrib.auth.models import User

    from sefaria.utils.user import delete_user_account

    if request.method == "GET":
        form = SefariaDeleteSheet()
        return render_template(request, "delete-sheet.html", None, {"form": form, "next": next})
    if request.method == "POST":
        user = User.objects.get(id=request.user.id)
        sheet_id = request.POST.get("sid")
        password = request.POST.get("password")
        try:
            if not user.check_password(password):
                return jsonResponse({"failure": "incorrect password"})
        except:
            return jsonResponse({"failure": "incorrect password"})
        try:
            import sefaria.search as search

            id = int(sheet_id)
            sheet = db.sheets.find_one({"id": id})
            if not sheet:
                return jsonResponse({"error": "Sheet %d not found." % id})

            db.sheets.delete_one({"id": id})
            process_sheet_deletion_in_collections(id)
            process_sheet_deletion_in_notifications(id)

            # Queued rather than deleted directly: web pods only have read access to ES. The
            # sheet is already gone from Mongo, so the queue consumer removes its search doc.
            if SEARCH_INDEX_ON_SAVE:
                try:
                    search.queue_sheet_sync(id)
                except Exception as e:
                    logger.error(f"Failed to queue deleted sheet {id} for search removal: {type(e).__name__}: {e}")

            return jsonResponse({"success": f"deleted sheet {sheet_id}"})

        except:
            return jsonResponse({"failure": "sheet not deleted: try again or contact a developer"})


@transaction.non_atomic_requests
@staff_member_required
@never_cache
@csrf_protect
@sensitive_post_parameters("password")
@require_http_methods(["GET", "POST"])
def merge_accounts(request):
    """Staff form for merging two accounts. Runs the same merge as the command line.

    The browser POSTs twice: first with action=preview to show who the accounts
    are, then with action=merge once the staff member has confirmed.
    """
    if request.method == "GET":
        # The "Merge into another account" link on a user's admin page passes
        # that user as ?source=, so the form opens with the source filled in.
        # Nothing is checked yet; that happens when the form is submitted.
        form = SefariaMergeAccountsForm(initial={"source": request.GET.get("source", "")})
        return render_template(request, "merge-accounts.html", None, {"form": form})

    form = SefariaMergeAccountsForm(request.POST)
    if not form.is_valid():
        return _merge_form_errors(form)

    # Check staff access and the password again on every POST, including the
    # preview. An old browser session or the page's JavaScript is not enough.
    operator = User.objects.get(id=request.user.id)
    if not operator.is_active or not operator.is_staff:
        return jsonResponse({"error": "An active staff account is required.", "retry_safe": True}, status=403)
    if not operator.check_password(form.cleaned_data["password"]):
        return jsonResponse(
            {"errors": {"password": [{"message": "Incorrect admin password."}]}, "retry_safe": True}, status=400
        )

    action = request.POST.get("action")
    if action not in ("preview", "merge"):
        return jsonResponse({"error": "Choose preview or merge.", "retry_safe": True}, status=400)

    accounts = _merge_accounts_from_form(form, operator)
    if form.errors:
        return _merge_form_errors(form)

    if action == "preview":
        return jsonResponse(
            {
                field: {"id": account.id, "email": account.email, "name": account.get_full_name()}
                for field, account in accounts.items()
            }
        )
    return _run_account_merge(operator, accounts["source"], accounts["destination"], form.cleaned_data["profile_mode"])


def _merge_form_errors(form):
    # retry_safe tells the page nothing has changed yet, so the form can be fixed and sent again.
    return jsonResponse({"errors": form.errors.get_json_data(), "retry_safe": True}, status=400)


def _merge_accounts_from_form(form, operator):
    """Look up the source and destination users. Problems are added to `form` as errors."""
    accounts = {}
    for field in ("source", "destination"):
        account, error = _find_account(form.cleaned_data[field])
        if error:
            form.add_error(field, error)
        else:
            accounts[field] = account
    if len(accounts) < 2:
        return accounts

    if accounts["source"].id == accounts["destination"].id:
        form.add_error("destination", "Source and destination accounts must be different.")
    for field, account in accounts.items():
        # As the source, the operator's own account would be deleted mid-request.
        # As the destination, it would lose its staff access.
        if account.id == operator.id:
            form.add_error(field, "You can't merge your own account. Ask another staff member.")
        # Read the raw profile document: loading a UserProfile would create an empty one.
        if not db.profiles.find_one({"id": account.id}, {"_id": 1}):
            form.add_error(field, "This account does not have a profile.")
    return accounts


def _find_account(id_or_email):
    """Return (user, None) if exactly one account matches, otherwise (None, error message)."""
    query = {"id": int(id_or_email)} if id_or_email.isdecimal() else {"email__iexact": id_or_email}
    try:
        return User.objects.get(**query), None
    except User.DoesNotExist:
        return None, "Account not found."
    except User.MultipleObjectsReturned:
        return None, "Several accounts have this email address. Enter the user ID instead."


def _run_account_merge(operator, source, destination, profile_mode):
    from sefaria.utils.user import MergeNotStartedError, merge_user_accounts

    try:
        # The form has already checked staff access, the password, and the typed
        # MERGE. confirm=False skips the command-line prompt, which would
        # otherwise wait for keyboard input inside the web server.
        result = merge_user_accounts(
            source.id,
            destination.id,
            fill_in_profile_data=profile_mode == "fill",
            override_profile_data=profile_mode == "override",
            confirm=False,
        )
    except MergeNotStartedError as error:
        # Raised only before the merge changes anything, so the form can be fixed and resent.
        return jsonResponse({"error": str(error), "retry_safe": True}, status=400)
    except Exception:
        # Anything else (even an InputError from code the merge calls) may have
        # happened after some data moved, so never present it as safe to retry.
        logger.exception(
            "Admin account merge failed", operator_id=operator.id, from_uid=source.id, into_uid=destination.id
        )
        return jsonResponse(
            {
                "error": "The merge stopped. Some data may already have moved. "
                "Have a developer inspect both accounts before retrying.",
                "retry_safe": False,
            },
            status=500,
        )
    logger.info(
        "Admin account merge completed",
        operator_id=operator.id,
        from_uid=source.id,
        into_uid=destination.id,
        profile_mode=profile_mode,
    )
    return jsonResponse(
        {
            "success": "Accounts merged. Source account %s was deleted; "
            "destination account %s remains." % (source.id, destination.id),
            "warnings": result["warnings"],
        }
    )


def purge_spammer_account_data(spammer_id, delete_from_crm=True):
    from django.contrib.auth.models import User

    # Delete from Nationbuilder
    profile = db.profiles.find_one({"id": spammer_id})
    if delete_from_crm:
        try:
            crm_connection_manager = CrmMediator().get_connection_manager()
            crm_connection_manager.mark_as_spam_in_crm(profile)
        except Exception as e:
            logger.error(f"Failed to mark user as spam: {e}")
    sheets = db.sheets.find({"owner": spammer_id})
    quarantined_sheet_ids = []
    for sheet in sheets:
        sheet["spam_sheet_quarantine"] = datetime.now()
        sheet["datePublished"] = None
        sheet["status"] = "unlisted"
        sheet["displayedCollection"] = None
        db.sheets.replace_one({"_id": sheet["_id"]}, sheet, upsert=True)
        quarantined_sheet_ids.append(sheet["id"])
    # Unlisted sheets must leave search; the queue consumer removes them (web cannot write to ES).
    if SEARCH_INDEX_ON_SAVE and quarantined_sheet_ids:
        from sefaria.search import queue_sheets_sync

        try:
            queue_sheets_sync(quarantined_sheet_ids)
        except Exception as e:
            logger.error(
                f"Failed to queue quarantined sheets of spammer {spammer_id} for search removal: {type(e).__name__}: {e}"
            )
    # Delete Notes
    db.notes.delete_many({"owner": spammer_id})
    # Delete Notifcations
    db.notifications.delete_many({"uid": spammer_id})
    # Delete Following Relationships
    db.following.delete_many({"follower": spammer_id})
    db.following.delete_many({"followee": spammer_id})
    # Delete Profile
    db.profiles.delete_one({"id": spammer_id})
    # Set account inactive
    spammer_account = User.objects.get(id=spammer_id)
    spammer_account.is_active = False
    spammer_account.save()


@staff_member_required
def spam_dashboard(request):
    if request.method == "POST":
        req_type = request.POST.get("type")

        if req_type == "sheet":
            spam_sheet_ids = list(map(int, request.POST.getlist("spam_sheets[]", [])))
            reviewed_sheet_ids = list(map(int, request.POST.getlist("reviewed_sheets[]", [])))
            db.sheets.update_many({"id": {"$in": reviewed_sheet_ids}}, {"$set": {"reviewed": True}})
            spammers = db.sheets.find({"id": {"$in": spam_sheet_ids}}, {"owner": 1}).distinct("owner")
            db.sheets.delete_many({"id": {"$in": spam_sheet_ids}})
            if SEARCH_INDEX_ON_SAVE:
                from sefaria.search import queue_sheets_sync

                try:
                    queue_sheets_sync(spam_sheet_ids)
                except Exception as e:
                    logger.error(
                        f"Failed to queue spam sheets {spam_sheet_ids} for search removal: {type(e).__name__}: {e}"
                    )

            for spammer in spammers:
                try:
                    purge_spammer_account_data(spammer)
                except:
                    continue

            return render_template(
                request,
                "spam_dashboard.html",
                None,
                {
                    "deleted": len(spam_sheet_ids),
                    "ids": spam_sheet_ids,
                    "reviewed": len(reviewed_sheet_ids),
                    "spammers_deactivated": len(spammers),
                },
            )

        if req_type == "profile":
            spam_profile_ids = list(map(int, request.POST.getlist("spam_profiles[]", [])))
            reviewed_profile_ids = list(map(int, request.POST.getlist("reviewed_profiles[]", [])))
            db.profiles.update_many({"id": {"$in": reviewed_profile_ids}}, {"$set": {"reviewed": True}})

            for spammer in spam_profile_ids:
                try:
                    purge_spammer_account_data(spammer)
                except:
                    continue

            return render_template(
                request,
                "spam_dashboard.html",
                None,
                {
                    "deleted": len(spam_profile_ids),
                    "ids": spam_profile_ids,
                    "reviewed": len(reviewed_profile_ids),
                    "spammers_deactivated": len(spam_profile_ids),
                },
            )

        return jsonResponse({"error": "Unknown post type."})

    return jsonResponse({"error": f"Unsupported Method: {request.method}"})


@staff_member_required
def versions_csv(request):
    return HttpResponse(make_versions_csv(), content_type="text/csv")


@csrf_exempt
def index_sheets_by_timestamp(request):
    import dateutil.parser
    from django.contrib.auth.models import User

    key = request.POST.get("apikey")
    if not key:
        return jsonResponse({"error": "You must be logged in or use an API key to index sheets by timestamp."})
    apikey = db.apikeys.find_one({"key": key})
    if not apikey:
        return jsonResponse({"error": "Unrecognized API key."})
    user = User.objects.get(id=apikey["uid"])
    if not user.is_staff:
        return jsonResponse({"error": "Only Sefaria Moderators can add or edit terms."})

    timestamp = request.POST.get("timestamp")
    try:
        dateutil.parser.parse(timestamp)
    except ValueError:
        return jsonResponse({"error": f"Timestamp {timestamp} not valid"})
    response_str = search_index_sheets_by_timestamp(timestamp)
    return jsonResponse({"success": response_str})


# Change this whenever the GraphQL query/response shape changes in a way that is not backwards compatible (e.g. the Strapi v4 -> v5 flattening)
# It's part of the cache key so queries from a newly deployed frontend cannot collide with payloads cached under the previous schema
# v6: sidebar ads gained `pageType` (page-type targeting). The cache key now also includes a hash
# of the query body (see strapi_graphql_cache), so even same-version clients posting different
# query shapes — e.g. a stale browser bundle during a deploy window — can never poison the slot
# that up-to-date clients read.
# v7: sidebar ads' hasBlueBackground (boolean) replaced by sidebarAdBackgroundColor (hex string,
# mirroring bannerBackgroundColor).
STRAPI_SCHEMA_VERSION = "v7"

# The GraphQL proxy below is unauthenticated, so the body must be one read-only query that selects only the
# promotion root fields the frontend queries (static/js/context.js). Per-locale aliases (en_banners: banners) are
# allowed because validation checks the field name, not the alias. Limit is generous: the frontend query is a few KB.
STRAPI_GRAPHQL_MAX_BODY_BYTES = 64 * 1024
STRAPI_GRAPHQL_ALLOWED_ROOT_FIELDS = frozenset({"banners", "modals", "sidebarAds"})
_STRAPI_GRAPHQL_TOKEN_RE = re.compile(r"[A-Za-z_]\w*|\d\w*|\.\.\.|\S")
_STRAPI_GRAPHQL_NAME_RE = re.compile(r"[A-Za-z_]\w*")


def _strip_graphql_strings_and_comments(query: str) -> str:
    """
    Replace each string literal with a lone '"' and drop '#' comments, so the remaining tokens match what
    Strapi's GraphQL parser sees. Raises ValueError on an unterminated string.
    """
    out = []
    i, n = 0, len(query)
    while i < n:
        if query.startswith('"""', i):
            j = i + 3
            while True:
                if j >= n:
                    raise ValueError("Unterminated block string")
                if query.startswith('\\"""', j):
                    j += 4
                elif query.startswith('"""', j):
                    break
                else:
                    j += 1
            out.append('"')
            i = j + 3
        elif query[i] == '"':
            j = i + 1
            while True:
                if j >= n or query[j] in "\r\n":
                    raise ValueError("Unterminated string")
                if query[j] == "\\":
                    j += 2
                elif query[j] == '"':
                    break
                else:
                    j += 1
            out.append('"')
            i = j + 1
        elif query[i] == "#":
            while i < n and query[i] not in "\r\n":
                i += 1
        else:
            out.append(query[i])
            i += 1
    return "".join(out)


def _validate_strapi_graphql_query(query: str) -> str | None:
    """
    Return None when the query is a single read-only query selecting only allowed root fields,
    otherwise a short reason for rejecting it. Rejects mutations, subscriptions, fragments, directives,
    variables, introspection and any other root field.
    """
    try:
        tokens = _STRAPI_GRAPHQL_TOKEN_RE.findall(_strip_graphql_strings_and_comments(query))
    except ValueError as e:
        return str(e)

    brace_depth = 0
    paren_depth = 0
    operation_count = 0
    root_fields: list[str] = []
    for index, token in enumerate(tokens):
        previous = tokens[index - 1] if index > 0 else None
        following = tokens[index + 1] if index + 1 < len(tokens) else None
        if token in ("...", "@", "$"):
            return "fragments, directives and variables are not allowed"
        if token.startswith("__"):
            return "introspection is not allowed"
        if token == "{":
            if brace_depth == 0:
                operation_count += 1
            brace_depth += 1
        elif token == "}":
            brace_depth -= 1
            if brace_depth < 0:
                return "unbalanced braces"
        elif token == "(":
            paren_depth += 1
        elif token == ")":
            paren_depth -= 1
            if paren_depth < 0:
                return "unbalanced parentheses"
        elif brace_depth == 0:
            # Only the `query` keyword and an optional operation name may appear outside the selection set
            if token != "query" and previous != "query":
                return "only query operations are allowed"
        elif brace_depth == 1 and paren_depth == 0 and _STRAPI_GRAPHQL_NAME_RE.fullmatch(token) and following != ":":
            # A name followed by ":" is an alias, so the field name is the token after it
            root_fields.append(token)

    if brace_depth != 0 or paren_depth != 0:
        return "unbalanced braces or parentheses"
    if operation_count != 1:
        return "exactly one query operation is required"
    if not root_fields:
        return "no root fields selected"
    disallowed = sorted(set(root_fields) - STRAPI_GRAPHQL_ALLOWED_ROOT_FIELDS)
    if disallowed:
        return f"root fields not allowed: {', '.join(disallowed)}"
    return None


@csrf_exempt
def strapi_graphql_cache(request: HttpRequest) -> HttpResponse:
    """
    Cache mediator for Strapi GraphQL queries with date parameters.
    POST request with start_date, end_date GET params and GraphQL query in body.

    Args:
        request: Django HttpRequest object

    Returns:
        HttpResponse: JSON response with GraphQL data or error message
    """
    if request.method != "POST":
        return jsonResponse({"error": "Only POST method supported"}, status=405)

    try:
        # Parse request parameters from URL query string
        # Request parameters are used, because the parameters act as cache configuration for the request
        start_date_raw: Union[str, list[str], None] = request.GET.get("start_date")
        end_date_raw: Union[str, list[str], None] = request.GET.get("end_date")

        # Validate that parameters are single strings, not lists or None
        if not start_date_raw or isinstance(start_date_raw, list):
            return jsonResponse({"error": "start_date parameter must be a single value"}, status=400)
        if not end_date_raw or isinstance(end_date_raw, list):
            return jsonResponse({"error": "end_date parameter must be a single value"}, status=400)

        # They are strings!
        start_date: str = start_date_raw
        end_date: str = end_date_raw

        # Validate date format (YYYY-MM-DD)
        try:
            start_date_obj = datetime.strptime(start_date, "%Y-%m-%d")
            end_date_obj = datetime.strptime(end_date, "%Y-%m-%d")
        except ValueError:
            return jsonResponse({"error": "Dates must be in YYYY-MM-DD format"}, status=400)

        # Validate that start_date is less than end_date
        if start_date_obj >= end_date_obj:
            return jsonResponse({"error": "start_date must be less than end_date"}, status=400)

        # Get GraphQL query from request body
        # For simplicity, the GraphQL query is accepted as plain text instead of JSON, so client doesn't need to send a formatted
        if len(request.body) > STRAPI_GRAPHQL_MAX_BODY_BYTES:
            return jsonResponse({"error": "GraphQL query body is too large"}, status=413)
        query: str = request.body.decode("utf-8")
        if not query:
            return jsonResponse({"error": "GraphQL query required in request body"}, status=400)

        # Only read-only queries of the promotion root fields are forwarded to Strapi (this endpoint is unauthenticated)
        validation_error = _validate_strapi_graphql_query(query)
        if validation_error:
            logger.warning(f"Rejected graphql-cache query: {validation_error}")
            return jsonResponse({"error": f"GraphQL query rejected: {validation_error}"}, status=400)

        # Create cache key from the schema version, the specified dates, AND a hash of the query body.
        # The schema version ensures payloads cached under an older, incompatible query/response shape are never served to code expecting the newer shape.
        # The query hash closes a subtler hole the version constant alone cannot: during a deploy window, a browser
        # still running the PREVIOUS frontend bundle posts the previous (smaller) query to this same endpoint. Without
        # the hash, its response — missing the newly added fields — would be cached under the key that freshly
        # deployed clients read, silently stripping the new fields from every visitor for the cache TTL.
        # Distinct query shapes therefore get distinct slots; identical clients still share one slot per date range.
        # Full SHA-256 digest, untruncated: the key must NEVER collide (a collision silently serves one
        # query shape's payload to a client that sent a different one — the exact poisoning this exists
        # to prevent), and Redis key length is not a constraint worth trading that guarantee for.
        query_hash: str = hashlib.sha256(query.encode("utf-8")).hexdigest()
        cache_key: str = f"strapi_graphql_{STRAPI_SCHEMA_VERSION}_{start_date}_{end_date}_{query_hash}"

        # Try to get from cache first
        # There should be at most 3 keys (date ranges in the cache) at the same time based on frontend usage
        cached_result: str | None = get_cache_elem(cache_key, cache_type="default")
        if cached_result:
            return HttpResponse(cached_result, content_type="application/json")

        # If not the query is not found in the cache, fetch from Strapi

        if settings.STRAPI_LOCATION is None or settings.STRAPI_PORT is None:
            return jsonResponse({"error": "Strapi environment variables are not configured"}, status=500)
        strapi_url = f"{settings.STRAPI_LOCATION}:{settings.STRAPI_PORT}"

        # Make request to Strapi GraphQL endpoint
        response = requests.post(
            f"{strapi_url}/graphql",
            json={"query": query},
            headers={"Content-Type": "application/json"},
            timeout=30,
        )

        if response.status_code != 200:
            logger.error(
                f"Strapi returned HTTP {response.status_code} for graphql-cache. Response body: {response.text[:500]}"
            )
            return jsonResponse(
                {"error": f"Strapi request failed with status {response.status_code}"},
                status=500,
            )

        result_json = response.text

        # GraphQL always returns HTTP 200, even for query errors — check the body for errors too
        parsed = response.json()
        if parsed.get("errors"):
            logger.error(f"Strapi GraphQL query returned errors: {parsed['errors']}")
            # Do not cache error responses.
            # Otherwise, a transient error (or a query/schema mismatch) would be served from the cache for the full TTL.
            # Still return the body so the client can degrade gracefully — the frontend renders nothing when there is no data.
            return HttpResponse(result_json, content_type="application/json")

        # Cache the result for 7 days - this will be invalidated by webhook when there is a change in Strapi
        set_cache_elem(cache_key, result_json, timeout=7 * 24 * 60 * 60, cache_type="default")

        return HttpResponse(result_json, content_type="application/json")

    except Exception as e:
        logger.error(f"Error in strapi_graphql_cache: {str(e)}", exc_info=True)
        return jsonResponse({"error": "Internal server error"}, status=500)


@csrf_exempt
@webhook_auth_or_staff_required
def strapi_cache_invalidate(request: HttpRequest) -> HttpResponse:
    """
    Webhook endpoint to invalidate Strapi GraphQL cache when content changes on Strapi.
    Strapi will call this endpoint with the correct token

    Args:
        request: Django HttpRequest object

    Returns:
        HttpResponse: JSON response with success/error message and cache invalidation count
    """
    if request.method != "POST":
        return jsonResponse({"error": "Only POST method supported"}, status=405)

    try:
        # Use the utility function to handle cache invalidation
        result = invalidate_cache_by_pattern("*strapi_graphql*", cache_type="default")

        if result["success"]:
            if "warning" in result:
                return jsonResponse({"success": result["message"], "warning": result["warning"]})
            return jsonResponse({"success": result["message"]})
        if result["method"] == "critical_error":
            return jsonResponse({"error": result["message"]}, status=500)
        return jsonResponse({"success": result["message"]})

    except Exception as e:
        logger.error(f"Error in strapi_cache_invalidate: {str(e)}")
        return jsonResponse({"error": "Internal server error"}, status=500)


def library_stats(request):
    return HttpResponse(get_library_stats(), content_type="text/csv")


def core_link_stats(request):
    return HttpResponse(get_core_link_stats(), content_type="text/csv")


@staff_member_required
def run_tests(request):
    # This was never fully developed, methinks
    from subprocess import call

    from .settings import DEBUG

    if not DEBUG:
        return
    call(["/var/bin/run_tests.sh"])


@catch_error_as_http
def text_download_api(request, format, title, lang, versionTitle):

    content = _get_text_version_file(format, title, lang, versionTitle)

    content_types = {
        "json": "application/json; charset=utf-8",
        "csv": "text/csv; charset=utf-8",
        "txt": "text/plain; charset=utf-8",
        "plain.txt": "text/plain; charset=utf-8",
    }
    response = HttpResponse(content, content_type=content_types[format])
    response["Content-Disposition"] = "attachment"
    return response


@staff_member_required
@catch_error_as_http
def bulk_download_versions_api(request):

    format = request.GET.get("format")
    title_pattern = request.GET.get("title_pattern")
    version_title_pattern = request.GET.get("version_title_pattern")
    language = request.GET.get("language")

    error = None
    if not format:
        error = "A value is required for 'format'"
    if not title_pattern and not version_title_pattern:
        error = "A value is required for either 'title_pattern' or 'version_title_pattern'"
    if error:
        return jsonResponse({"error": error})

    query = {}
    if title_pattern:
        query["title"] = {"$regex": title_pattern}
    if version_title_pattern:
        query["versionTitle"] = {"$regex": version_title_pattern}
    if language:
        query["language"] = language

    vs = VersionSet(query)

    if len(vs) == 0:
        return jsonResponse({"error": "No versions found to match query"})

    file_like_object = io.BytesIO()
    with zipfile.ZipFile(file_like_object, "a", zipfile.ZIP_DEFLATED) as zfile:
        for version in vs:
            filebytes = _get_text_version_file(format, version.title, version.language, version.versionTitle)
            name = f"{version.title} - {version.language} - {version.versionTitle}.{format}"
            zfile.writestr(name, filebytes)

    content = file_like_object.getvalue()
    response = HttpResponse(content, content_type="application/zip")
    filename = "{}-{}-{}-{}.zip".format(
        "".join(list(filter(str.isalnum, str(title_pattern)))),
        "".join(list(filter(str.isalnum, str(version_title_pattern)))),
        language,
        format,
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response["charset"] = "utf-8"
    return response


def _get_text_version_file(format, title, lang, versionTitle):
    from sefaria.export import (
        export_merged_csv,
        export_version_csv,
        make_json,
        make_text,
        prepare_merged_text_for_export,
        prepare_text_for_export,
        text_is_copyright,
    )

    assert lang in ["en", "he"]
    assert format in ["json", "csv", "txt", "plain.txt"]
    merged = versionTitle == "merged"
    index = library.get_index(title)

    if merged:
        if format == "csv" and merged:
            content = export_merged_csv(index, lang)

        elif format == "json" and merged:
            content = make_json(prepare_merged_text_for_export(title, lang=lang))

        elif format == "txt" and merged:
            content = make_text(prepare_merged_text_for_export(title, lang=lang))

        elif format == "plain.txt" and merged:
            content = make_text(prepare_merged_text_for_export(title, lang=lang), strip_html=True)

    else:
        version_query = {"title": title, "language": lang, "versionTitle": versionTitle}

        if format == "csv":
            version = Version().load(version_query)
            assert version, f"Can not find version of {title} in {lang}: {versionTitle}"
            assert not version.is_copyrighted(), "Cowardly refusing to export copyrighted text."
            content = export_version_csv(index, [version])
        else:
            version_object = db.texts.find_one(public_query(version_query))
            assert version_object, f"Can not find version of {title} in {lang}: {versionTitle}"
            assert not text_is_copyright(version_object), "Cowardly refusing to export copyrighted text."

            if format == "json":
                content = make_json(prepare_text_for_export(version_object))

            elif format == "txt":
                content = make_text(prepare_text_for_export(version_object))

            elif format == "plain.txt":
                content = make_text(prepare_text_for_export(version_object), strip_html=True)

    return content


@staff_member_required
def text_upload_api(request):
    if request.method != "POST":
        return jsonResponse({"error": f"Unsupported Method: {request.method}"})

    from sefaria.export import import_versions_from_stream

    skip_toc_refresh = request.POST.get("defer_toc_refresh", "").lower() in ("1", "true", "yes")
    message = ""
    files = request.FILES.getlist("texts[]")
    for f in files:
        try:
            import_versions_from_stream(f, [1], request.user.id, skip_toc_refresh=skip_toc_refresh)
            message += f"Imported: {f.name}.  "
        except Exception as e:
            return jsonResponse({"error": str(e), "message": message})

    message = f"Successfully imported {len(files)} versions"
    return jsonResponse({"status": "ok", "message": message})


@staff_member_required
def version_indices_api(request):
    """
    Get indices that have versions matching a versionTitle.

    ?versionTitle=...&language=he   →  {"indices":["Genesis","Exodus",...], "metadata": {...}}
    Returns indices and optional metadata (categories) for each index.
    """
    if request.method != "GET":
        return HttpResponseBadRequest("GET required")

    version_title = request.GET.get("versionTitle")
    if not version_title:
        raise InputError("versionTitle is required")
    language = request.GET.get("language")

    query = {"versionTitle": version_title}
    if language:
        query["language"] = language
    indices = db.texts.distinct("title", public_query(query))
    sorted_indices = sorted(indices)

    # Build metadata with categories for each index
    # Note: library.get_index() uses an in-memory cache, so this loop is efficient
    metadata = {}
    for index_title in sorted_indices:
        try:
            index = library.get_index(index_title)
            metadata[index_title] = {"categories": getattr(index, "categories", [])}
        except Exception:
            metadata[index_title] = {"categories": []}

    return jsonResponse({"indices": sorted_indices, "metadata": metadata})


# Allowed fields for version bulk edit - prevents arbitrary attribute injection
# Note: versionTitle is excluded - it's the search key used to find versions, not editable
VERSION_BULK_EDIT_ALLOWED_FIELDS = {
    "versionTitleInHebrew",
    "versionSource",
    "license",
    "status",
    "priority",
    "digitizedBySefaria",
    "isPrimary",
    "isSource",
    "versionNotes",
    "versionNotesInHebrew",
    "purchaseInformationURL",
    "purchaseInformationImage",
    "direction",
}


@staff_member_required
def version_bulk_edit_api(request):
    """
    Bulk update Version metadata for multiple indices.

    Request:
      POST {"versionTitle": "...", "language": "he", "indices": [...], "updates": {...}}

    Response:
      {"status": "ok"|"partial"|"error", "successes": [...], "failures": [{index, error}, ...]}
    """
    if request.method != "POST":
        return HttpResponseBadRequest("POST required")

    try:
        data = json.loads(request.body)
    except json.JSONDecodeError as e:
        return jsonResponse({"error": f"Invalid JSON: {str(e)}"}, status=400)

    try:
        version_title = data["versionTitle"]
        indices = data["indices"]
        updates = data["updates"]
    except KeyError as e:
        return jsonResponse({"error": f"Missing required field: {str(e)}"}, status=400)

    if not indices:
        return jsonResponse({"error": "indices may not be empty"}, status=400)

    # Validate that all update fields are allowed
    disallowed_fields = set(updates.keys()) - VERSION_BULK_EDIT_ALLOWED_FIELDS
    if disallowed_fields:
        return jsonResponse({"error": f"Disallowed fields: {', '.join(disallowed_fields)}"}, status=400)

    # Track successes and failures for detailed reporting
    successes = []
    failures = []

    for index_title in indices:
        try:
            # title + versionTitle uniquely identifies a version (pkeys in Version model)
            version = Version().load(
                {
                    "title": index_title,
                    "versionTitle": version_title,
                }
            )
            if not version:
                failures.append({"index": index_title, "error": f'No Version "{version_title}" found'})
                continue

            tracker.update_version_metadata(request.user.id, version, updates)
            successes.append(index_title)

        except Exception as e:
            error_msg = str(e) if str(e) else type(e).__name__
            failures.append({"index": index_title, "error": error_msg})

    # Return detailed results
    result = {
        "status": "ok" if not failures else "partial" if successes else "error",
        "successes": successes,
        "failures": failures,
    }
    return jsonResponse(result)


@staff_member_required
def version_rename_api(request):
    """
    Rename Version.versionTitle for a single index.

    Request:
      POST {"versionTitle": "...", "newVersionTitle": "...", "index": "...", "language": "he" (optional)}

    Response:
      Celery enabled: 202 {"task_id": "..."}
      Celery disabled: 200 {"status": "ok"} or non-200 {"error": "..."}

    Callers that need to rename a versionTitle across many indices should call
    this endpoint once per index and aggregate per-index results.
    """
    if request.method != "POST":
        return HttpResponseBadRequest("POST required")

    try:
        data = json.loads(request.body)
    except json.JSONDecodeError as e:
        return jsonResponse({"error": f"Invalid JSON: {str(e)}"}, status=400)

    try:
        version_title = data["versionTitle"]
        new_version_title = data["newVersionTitle"]
        index_title = data["index"]
    except KeyError as e:
        return jsonResponse({"error": f"Missing required field: {str(e)}"}, status=400)

    if not isinstance(new_version_title, str):
        return jsonResponse({"error": "newVersionTitle must be a string"}, status=400)

    new_version_title = new_version_title.strip()
    if not new_version_title:
        return jsonResponse({"error": "newVersionTitle may not be empty"}, status=400)

    if isinstance(version_title, str) and version_title.strip() == new_version_title:
        return jsonResponse({"error": "newVersionTitle must be different from versionTitle"}, status=400)

    language = data.get("language")
    rename_payload = {
        "user_id": request.user.id,
        "versionTitle": version_title,
        "newVersionTitle": new_version_title,
        "index": index_title,
        "language": language,
    }

    if CELERY_ENABLED:
        async_result = rename_version_title.apply_async(
            args=(rename_payload,),
            queue=CeleryQueue.TASKS.value,
        )
        return celeryResponse(async_result.id)

    result, status_code = run_version_rename(
        user_id=request.user.id,
        version_title=version_title,
        new_version_title=new_version_title,
        index_title=index_title,
        language=language,
    )
    if result.get("status") == "error" and "error" in result:
        return jsonResponse({"error": result["error"]}, status=status_code)
    return jsonResponse(result, status=status_code)


@staff_member_required
def version_bulk_delete_api(request):
    """
    Bulk delete Versions (hard delete) for multiple indices that share a versionTitle.

    Request:
      POST {"versionTitle": "...", "indices": [...], "language": "he" (optional)}

    Response:
      {"status": "ok"|"partial"|"error", "successes": [...], "failures": [{index, error}, ...]}
    """
    if request.method != "POST":
        return HttpResponseBadRequest("POST required")

    try:
        data = json.loads(request.body)
    except json.JSONDecodeError as e:
        return jsonResponse({"error": f"Invalid JSON: {str(e)}"}, status=400)

    try:
        version_title = data["versionTitle"]
        indices = data["indices"]
    except KeyError as e:
        return jsonResponse({"error": f"Missing required field: {str(e)}"}, status=400)

    if not indices:
        return jsonResponse({"error": "indices may not be empty"}, status=400)

    language = data.get("language")

    successes = []
    failures = []

    for index_title in indices:
        try:
            load_query = {"title": index_title, "versionTitle": version_title}
            if language:
                load_query["language"] = language
            version = Version().load(load_query)
            if not version:
                failures.append({"index": index_title, "error": f'No Version "{version_title}" found'})
                continue

            # Capture language before delete since it's needed for history + varnish
            lang = version.language
            version.delete()
            record_version_deletion(
                index_title, version_title, lang, request.user.id, unreleased=version.is_unreleased()
            )

            if USE_VARNISH:
                try:
                    invalidate_ref(Ref(index_title), lang, version_title)
                except Exception as e:
                    logger.warning(f"Varnish invalidation failed for {index_title}: {e}")

            successes.append(index_title)

        except Exception as e:
            error_msg = str(e) if str(e) else type(e).__name__
            failures.append({"index": index_title, "error": error_msg})

    result = {
        "status": "ok" if not failures else "partial" if successes else "error",
        "successes": successes,
        "failures": failures,
    }
    return jsonResponse(result)


@staff_member_required
def check_index_dependencies_api(request, title):
    """
    Check what dependencies exist for a given index title.
    Used by NodeTitleEditor to warn about potential impacts of title changes.

    NOTE: NodeTitleEditor is currently disabled in ModeratorToolsPanel.
    This endpoint is not in active use and should be reviewd when used but retained for future re-enablement.
    """
    if request.method != "GET":
        return jsonResponse({"error": "GET required"})

    try:
        # Get dependent indices (commentaries, etc.)
        dependent_indices = library.get_dependant_indices(title, full_records=False)

        # Get version count
        version_count = db.texts.count_documents({"title": title})

        # Get link count (approximate)
        from sefaria.model.text import (
            prepare_index_regex_for_dependency_process,  # Inline import: this specific function is not exported via sefaria.model wildcard
        )

        try:
            index = library.get_index(title)
            pattern = prepare_index_regex_for_dependency_process(index)
            link_count = db.links.count_documents({"refs": {"$regex": pattern}})
        except Exception as e:
            logger.debug(f"Failed to get link count for {title}: {e}")
            link_count = 0

        return jsonResponse(
            {
                "title": title,
                "dependent_indices": dependent_indices,
                "version_count": version_count,
                "link_count": link_count,
                "has_dependencies": len(dependent_indices) > 0 or version_count > 0 or link_count > 0,
            }
        )

    except Exception as e:
        return jsonResponse({"error": str(e)})


@staff_member_required
def update_authors_from_sheet(request):
    from sefaria.helper.descriptions import update_authors_data

    res_text = update_authors_data()
    return HttpResponse("\n".join(res_text), content_type="text/plain")


@staff_member_required
def update_categories_from_sheet(request):
    from sefaria.helper.descriptions import update_categories_data

    res_text = update_categories_data()
    return HttpResponse("\n".join(res_text), content_type="text/plain")


@staff_member_required
def update_texts_from_sheet(request):
    from sefaria.helper.descriptions import update_texts_data

    res_text = update_texts_data()
    return HttpResponse("\n".join(res_text), content_type="text/plain")


@staff_member_required
def modtools_upload_workflowy(request):
    from sefaria.helper.text import WorkflowyParser

    if request.method != "POST":
        return jsonResponse({"error": f"Unsupported Method: {request.method}"})

    # Handle both single and multiple file uploads
    files = []
    if "workflowys[]" in request.FILES:
        files = request.FILES.getlist("workflowys[]")
    else:
        return jsonResponse({"error": "No files provided. Use 'workflowys[]' for multiple files."})

    # Handle checkbox parameters
    c_index = request.POST.get("c_index", "").lower() == "true"
    c_version = request.POST.get("c_version", "").lower() == "true"

    delims = request.POST.get("delims") if request.POST.get("delims", "") != "" else None
    term_scheme = request.POST.get("term_scheme") if request.POST.get("term_scheme", "") != "" else None

    uid = request.user.id

    # Process files - collect both successes and errors
    successes = []
    failures = []

    for file in files:
        try:
            wfparser = WorkflowyParser(
                file, uid, term_scheme=term_scheme, c_index=c_index, c_version=c_version, delims=delims
            )
            res = wfparser.parse()
            if res.get("error"):
                raise InputError(res["error"])
            successes.append(file.name)
        except Exception as e:
            failures.append({"file": file.name, "error": str(e)})

    return jsonResponse({"successes": successes, "failures": failures})


@staff_member_required
def links_upload_api(request):
    if request.method != "POST":
        return jsonResponse({"error": f"Unsupported Method: {request.method}"})
    file = request.FILES["csv_file"]
    uid = request.user.id
    if request.POST.get("action") == "DELETE":
        func = remove_links_from_csv
        args = (file, uid)
    else:
        linktype = request.POST.get("linkType")
        generated_by = request.POST.get("projectName") + " csv upload"
        func = add_links_from_csv
        args = (file, linktype, generated_by, uid)
    try:
        return jsonResponse({"status": "ok", "data": func(*args)})
    except Exception as e:
        return HttpResponseBadRequest(e)


def get_csv_links_by_refs_api(request, tref1, tref2, by_segment=False):
    try:
        file = get_csv_links_by_refs([tref1, tref2], by_segment=by_segment, **dict(request.GET.items()))
    except Exception as e:
        return HttpResponseBadRequest(e)
    response = HttpResponse(file, content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{tref1}-{tref2} links.csv"'
    return response


def compare(request, comp_ref=None, lang=None, v1=None, v2=None):
    print(comp_ref)
    ref_array = None
    sec_ref = ""
    if comp_ref and Ref.is_ref(comp_ref):
        o_comp_ref = Ref(comp_ref)
        sec_ref = o_comp_ref.first_available_section_ref()
        if not sec_ref.is_section_level():
            sec_ref = sec_ref.section_ref()
        if o_comp_ref.is_book_level():
            o_comp_ref = sec_ref
        sec_ref = sec_ref.normal()
        if not o_comp_ref.is_section_level():
            ref_array = [r.normal() for r in o_comp_ref.all_subrefs()]
    if v1:
        v1 = v1.replace("_", " ")
    if v2:
        v2 = v2.replace("_", " ")

    return render_template(
        request,
        "compare.html",
        None,
        {
            "JSON_PROPS": json.dumps(
                {
                    "secRef": sec_ref,
                    "v1": v1,
                    "v2": v2,
                    "lang": lang,
                    "refArray": ref_array,
                }
            )
        },
    )
