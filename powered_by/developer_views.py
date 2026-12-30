"""
JSON API behind the developer tab of the settings page, and the emailed confirmation link.
"""

import json
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.core.mail import EmailMultiAlternatives
from django.http import Http404
from django.shortcuts import redirect
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import translation
from django.utils.cache import patch_cache_control, patch_vary_headers
from django.views.decorators.clickjacking import xframe_options_deny
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_http_methods

from reader.views import menu_page
from sefaria.client.util import jsonResponse
from sefaria.helper import reader_choice
from sefaria.system.exceptions import InputError

from . import developer, e2e_mailbox
from .submission_email import send_submission_email

MAX_BODY_BYTES = 16 * 1024


def requires_developer_settings(view):
    """
    The view exists only where DEVELOPER_SETTINGS_ENABLED is on, and with DEVELOPER_SETTINGS_STAFF_ONLY
    only for staff; elsewhere it is a 404. In staff-only mode a logged-out visitor opening a page is sent
    to log in first, since they may be staff; the API stays a 404.
    """

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not developer.settings_enabled(request.user):
            if developer.login_may_enable_settings(request) and not request.path.startswith("/api/"):
                return redirect_to_login(request.get_full_path())
            raise Http404
        return view(request, *args, **kwargs)

    return wrapper


def developer_api(func=None, login=True):
    """
    JSON endpoints, logged in through the browser session unless login=False: parses a JSON body into request.json, and maps
    input errors to 400, missing setup to 403, unknown or unowned objects to 404 and a repeated
    request to 429. Every response, errors included, is "private, no-store" and varies on the cookie: the key value
    endpoint answers with a full key value, which no HTTP cache may keep.
    """
    if func is None:
        return lambda f: developer_api(f, login=login)

    @wraps(func)
    def wrapper(request, *args, **kwargs):
        response = handle(request, *args, **kwargs)
        patch_cache_control(response, private=True, no_store=True)
        patch_vary_headers(response, ["Cookie"])
        return response

    def handle(request, *args, **kwargs):
        if login and not developer.session_login(request):
            return jsonResponse({"error": "Log in to use developer settings."}, status=401)
        request.json = {}
        if request.body:
            if len(request.body) > MAX_BODY_BYTES:
                return jsonResponse({"error": "Request is too large."}, status=400)
            try:
                request.json = json.loads(request.body)
            except ValueError:
                return jsonResponse({"error": "Could not parse JSON."}, status=400)
            if not isinstance(request.json, dict):
                return jsonResponse({"error": "Request must be a JSON object."}, status=400)
        try:
            return func(request, *args, **kwargs)
        except InputError as e:
            return jsonResponse({"error": str(e)}, status=400)
        except PermissionError as e:
            return jsonResponse({"error": str(e)}, status=403)
        except LookupError as e:
            return jsonResponse({"error": str(e)}, status=404)
        except developer.CooldownError as e:
            response = jsonResponse({"error": str(e)}, status=429)
            response["Retry-After"] = str(e.retry_after)
            return response

    return wrapper


def state_response(request, **extra):
    return jsonResponse({**developer.developer_state(request), **extra})


@requires_developer_settings
@require_http_methods(["GET"])
@developer_api
def state_api(request):
    return state_response(request)


@requires_developer_settings
@require_http_methods(["POST"])
@developer_api
def enable_api(request):
    developer.enable(request)
    return state_response(request)


@requires_developer_settings
@require_http_methods(["POST"])
@developer_api
def profile_api(request):
    if not (developer.account_verified(request) or developer.developer_enabled(request.user)):
        raise PermissionError("Confirm your email before setting up developer settings.")
    developer.save_profile(request.user, request.json.get("profile"))
    return state_response(request)


@requires_developer_settings
@require_http_methods(["POST", "DELETE"])
@developer_api
def confirmation_api(request):
    """
    POST emails the account a link that confirms its address; DELETE stops waiting for it.
    """
    if request.method == "DELETE":
        developer.mark_confirmation_sent(request.user, False)
        return state_response(request)
    if developer.account_verified(request):
        raise InputError("Your email is already confirmed.")
    if not request.user.email:
        raise InputError("Your account has no email address.")
    send_confirmation(request, request.user)
    return state_response(request)


@requires_developer_settings
@require_http_methods(["POST"])
@developer_api(login=False)
def new_link_api(request):
    """
    Sends a new link in place of an expired one, to the account it was sent for. Needs no login,
    as the link didn't; the link must still be for the account email.
    """
    key = request.json.get("key") or ""
    # Anything but text would reach django.core.signing as a TypeError.
    if not isinstance(key, str):
        raise InputError("The link key must be text.")
    user = developer.user_for_new_link(key)
    send_confirmation(request, user)
    return jsonResponse({"sent": True})


def send_confirmation(request, user):
    """
    Reserves the send (check + record, atomically) before sending, so a failed send still
    throttles. A failed send clears the "sent" marker, so the page doesn't say an email is on its way.
    """
    developer.reserve_confirmation_send(user)
    try:
        send_confirmation_email(request, user)
    except Exception:
        developer.mark_confirmation_sent(user, False)
        raise


def confirmation_url(request, key):
    return request.build_absolute_uri(reverse("developer_confirm_email", args=[key]))


def send_confirmation_email(request, user):
    context = {"activate_url": confirmation_url(request, developer.confirmation_for(user).key)}
    # /api/ requests skip the middleware that activates the interface language.
    with translation.override(getattr(request, "LANGUAGE_CODE", None) or "en"):
        subject = render_to_string("developer/email_confirmation_subject.txt", context).strip()
        text = render_to_string("developer/email_confirmation_message.txt", context)
        html = render_to_string(
            "developer/email_confirmation_message.html",
            {**context, "request": request},  # for its lang attribute
        )
    message = EmailMultiAlternatives(subject, text, None, [user.email])
    message.attach_alternative(html, "text/html")
    message.track_clicks = False  # the link must point at Sefaria, not at Mandrill's click redirect
    message.send()
    e2e_mailbox.record([user.email], subject, text)


LINK_PAGE_TITLES = {
    developer.LinkStatus.ALREADY_CONFIRMED: "Already confirmed",
    developer.LinkStatus.EXPIRED: "This link no longer works",
    developer.LinkStatus.NOT_ACCOUNT_EMAIL: "This link no longer works",
    developer.LinkStatus.ADDRESS_IN_USE: "This link no longer works",
}


# What the last confirmation link opened in this browser session did ({"status", "account"}, and "key" unless it confirmed), carried
# from the link to the page it redirects to.
LINK_SESSION_KEY = "developer_email_link"


def uses_new_reader(request):
    """Are this browser's pages served by the new reader? nginx decides by the same two cookies (sefaria/helper/reader_choice.py)."""
    cookies = request.COOKIES
    chosen = cookies.get(reader_choice.COOKIE_NAME) == reader_choice.NEXT or reader_choice.has_social_cookie(request)
    return chosen and reader_choice.available() and not reader_choice.next_disabled()


def take_link(request):
    """
    What the last link did, or None. A confirmed link's account is for analytics only and is told once; a dead link stays, so its page
    survives a reload.
    """
    link = request.session.get(LINK_SESSION_KEY)
    if link and link["status"] == developer.LinkStatus.CONFIRMED:
        del request.session[LINK_SESSION_KEY]
    return link


def email_link_response(request, link):
    return menu_page(
        request,
        page="developerEmailLink",
        title=LINK_PAGE_TITLES[link["status"]],
        props={"initialDeveloperEmailLink": link},
    )


@requires_developer_settings
@xframe_options_deny
@ensure_csrf_cookie
def confirm_email(request, key):
    status = developer.confirm_email(request, key)
    if status == developer.LinkStatus.INVALID:
        raise Http404
    link = {"status": status, "account": developer.account_of_link(key)}
    if status == developer.LinkStatus.CONFIRMED:
        request.session[LINK_SESSION_KEY] = link
        return redirect("/settings/developer/email-confirmed")
    link["key"] = key
    if uses_new_reader(request):
        # The new reader draws the page, but only Django may open the link: it learns the outcome from email_link_api.
        request.session[LINK_SESSION_KEY] = link
        return redirect("/settings/developer/email-link")
    return email_link_response(request, link)


@requires_developer_settings
@xframe_options_deny
def email_confirmed_page(request):
    link = take_link(request) or {}
    confirmed = link.get("status") == developer.LinkStatus.CONFIRMED
    return menu_page(
        request,
        page="developerEmailConfirmed",
        title="Email confirmed",
        desc="Your email is confirmed for Sefaria developer settings.",
        props={
            "initialDeveloperEmailLink": {
                "status": "confirmed",
                "account": link.get("account") if confirmed else None,
            }
        },
    )


@requires_developer_settings
@xframe_options_deny
@ensure_csrf_cookie
def email_link_page(request):
    """The new reader's address for a link that couldn't confirm, for a browser that has left the new reader since."""
    link = request.session.get(LINK_SESSION_KEY)
    if not link or link["status"] not in LINK_PAGE_TITLES:
        return redirect("/settings/developer")
    return email_link_response(request, link)


@requires_developer_settings
@require_http_methods(["GET"])
@developer_api(login=False)
def email_link_api(request):
    """What the confirmation link this session opened did. No login: the link may be opened anywhere, and only that session can ask."""
    return jsonResponse({"link": take_link(request)})


def submission_notifier(request):
    return lambda api_project_id, submitted_at: send_submission_email(request, api_project_id, submitted_at)


@requires_developer_settings
@require_http_methods(["POST"])
@developer_api
def projects_api(request):
    developer.require_verified_developer(request)
    project = developer.create_project(
        request.user, request.json.get("project"), on_submitted=submission_notifier(request)
    )
    return state_response(request, projectId=str(project.id))


@requires_developer_settings
@require_http_methods(["POST", "DELETE"])
@developer_api
def project_api(request, project_id):
    developer.require_developer(request)
    if request.method == "DELETE":
        developer.delete_project(request.user, project_id)
    else:
        project = request.json.get("project")
        if isinstance(project, dict) and (
            "poweredBy" in project
            or (
                project.get("visibility") == "public"
                and developer.get_owned_project(request.user, project_id).profile.request_not_to_publish
            )
        ):
            # Submitting to Powered by (the publish form's poweredBy, or making a private project public) needs a
            # confirmed email. Saves that keep a public project public pass.
            developer.require_verified_developer(
                request, "Confirm your email address to submit a project to Powered by."
            )
        developer.update_project(request.user, project_id, project, on_submitted=submission_notifier(request))
    return state_response(request)


@requires_developer_settings
@require_http_methods(["POST"])
@developer_api
def project_keys_api(request, project_id):
    developer.require_verified_developer(request)
    api_key = developer.create_key(request.user, project_id, request.json.get("label"))
    # The one response that carries the new key's value, so its owner can copy it without a second request.
    return state_response(request, keyId=str(api_key.id), keyValue=api_key.key)


@requires_developer_settings
@require_http_methods(["POST", "DELETE"])
@developer_api
def key_api(request, key_id):
    developer.require_developer(request)
    if request.method == "DELETE":
        developer.revoke_key(request.user, key_id)
    else:
        developer.set_key_restriction(request.user, key_id, bool(request.json.get("restrictToWebsite")))
    return state_response(request)


@requires_developer_settings
@require_http_methods(["POST"])
@developer_api
def key_value_api(request, key_id):
    """The value of one key, for its owner: the only way a key's value is sent after creation."""
    developer.require_developer(request)
    return jsonResponse({"value": developer.reveal_key(request.user, key_id)})
