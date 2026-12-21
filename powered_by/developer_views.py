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
from django.utils.cache import patch_cache_control, patch_vary_headers
from django.views.decorators.clickjacking import xframe_options_deny
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_http_methods

from reader.views import menu_page
from sefaria.client.util import jsonResponse
from sefaria.system.exceptions import InputError

from . import developer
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
    message = EmailMultiAlternatives(
        render_to_string("developer/email_confirmation_subject.txt", context).strip(),
        render_to_string("developer/email_confirmation_message.txt", context),
        None,
        [user.email],
    )
    message.attach_alternative(
        render_to_string(
            "developer/email_confirmation_message.html",
            {**context, "request": request},  # for its lang attribute
        ),
        "text/html",
    )
    message.track_clicks = False  # the link must point at Sefaria, not at Mandrill's click redirect
    message.send()


LINK_PAGE_TITLES = {
    developer.LinkStatus.ALREADY_CONFIRMED: "Already confirmed",
    developer.LinkStatus.EXPIRED: "This link no longer works",
    developer.LinkStatus.NOT_ACCOUNT_EMAIL: "This link no longer works",
    developer.LinkStatus.ADDRESS_IN_USE: "This link no longer works",
}


# The account a confirmed link belonged to, carried from the link to the confirmed page it redirects to.
LINK_ACCOUNT_SESSION_KEY = "developer_link_account"


@requires_developer_settings
@xframe_options_deny
@ensure_csrf_cookie
def confirm_email(request, key):
    status = developer.confirm_email(request, key)
    if status == developer.LinkStatus.INVALID:
        raise Http404
    account = developer.account_of_link(key)
    if status == developer.LinkStatus.CONFIRMED:
        # The confirmed page is a redirect away, so the account goes along in the session (for analytics only).
        request.session[LINK_ACCOUNT_SESSION_KEY] = account
        return redirect("/settings/developer/email-confirmed")
    return menu_page(
        request,
        page="developerEmailLink",
        title=LINK_PAGE_TITLES[status],
        props={"initialDeveloperEmailLink": {"status": status, "key": key, "account": account}},
    )


@requires_developer_settings
@xframe_options_deny
def email_confirmed_page(request):
    return menu_page(
        request,
        page="developerEmailConfirmed",
        title="Email confirmed",
        desc="Your email is confirmed for Sefaria developer settings.",
        props={
            "initialDeveloperEmailLink": {
                "status": "confirmed",
                "account": request.session.pop(LINK_ACCOUNT_SESSION_KEY, None),
            }
        },
    )


def submission_notifier(request):
    return lambda api_project_id, submitted_at, made_public: send_submission_email(
        request, api_project_id, submitted_at, made_public
    )


@requires_developer_settings
@require_http_methods(["POST"])
@developer_api
def projects_api(request):
    developer.require_verified_developer(request)
    project = request.json.get("project")
    if isinstance(project, dict) and "poweredBy" in project:
        # The publish form creating a project and submitting it to Powered by in one call.
        developer.verify_publish_captcha(request, request.json.get("captcha"))
    project = developer.create_project(request.user, project, on_submitted=submission_notifier(request))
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
        if isinstance(project, dict) and "poweredBy" in project:
            # Only the publish form sends poweredBy, and it carries the captcha.
            developer.verify_publish_captcha(request, request.json.get("captcha"))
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
