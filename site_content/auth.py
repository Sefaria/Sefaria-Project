"""Service-token authentication for the hub's admin write API.

The hub sends `Authorization: Bearer <SITE_CONTENT_HUB_TOKEN>` and `X-Hub-User: <editor email>`.
Sessions, cookies and other credentials are never consulted: a request without the token is
refused even when it carries a logged-in staff session.
"""

import hmac
import json
import re
from functools import wraps

import structlog
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

logger = structlog.get_logger(__name__)

HUB_USER_DOMAIN = "@sefaria.org"
REQUEST_ID_MAX_LENGTH = 100
_REQUEST_ID_DISALLOWED = re.compile(r"[^A-Za-z0-9._:\-]")
REFUSED_STATUSES = (400, 409, 413)
LOGGED_ERROR_FIELDS_MAX = 20
LOGGED_ERROR_FIELD_MAX_LENGTH = 100


def sanitize_request_id(value):
    """Keep only characters safe for logs and storage, at most 100 of them."""
    if not value:
        return ""
    return _REQUEST_ID_DISALLOWED.sub("", value)[:REQUEST_ID_MAX_LENGTH]


def parse_hub_user(value):
    """Return the lowercased editor email, or None unless it is a valid @sefaria.org address."""
    if not value:
        return None
    email = value.strip().lower()
    if len(email) > 254 or not email.endswith(HUB_USER_DOMAIN):
        return None
    try:
        validate_email(email)
    except ValidationError:
        return None
    return email


def _bearer_token(request):
    header = request.META.get("HTTP_AUTHORIZATION", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


def _log_refusal(request, status, reason, request_id, **extra):
    logger.warning(
        "site_content_admin_refused",
        reason=reason,
        status=status,
        method=request.method,
        path=request.path,
        request_id=request_id,
        **extra,
    )


def _log_rejected_request(request, response):
    """Log a 400, 409 or 413 from an authenticated request: the error code and field paths, no values."""
    try:
        body = json.loads(response.content)
    except (ValueError, UnicodeDecodeError):
        body = {}
    if not isinstance(body, dict):
        body = {}
    errors = body.get("errors")
    if isinstance(errors, dict):
        reason = "validation failed"
        fields = sorted(str(key)[:LOGGED_ERROR_FIELD_MAX_LENGTH] for key in errors)[:LOGGED_ERROR_FIELDS_MAX]
    else:
        reason = str(body.get("error") or "refused")[:LOGGED_ERROR_FIELD_MAX_LENGTH]
        fields = []
    _log_refusal(request, response.status_code, reason, request.hub_request_id, actor=request.hub_user, fields=fields)


def _refuse(request, status, error, reason, request_id):
    _log_refusal(request, status, reason, request_id)
    response = JsonResponse({"error": error}, status=status)
    if status == 401:
        response["WWW-Authenticate"] = 'Bearer realm="site-content"'
    return response


def hub_token_required(view):
    """Allow a request only with the hub token and an @sefaria.org `X-Hub-User`.

    Sets `request.hub_user` and `request.hub_request_id`. Unset token setting → 503 for every
    request; missing or wrong token → 401; missing or invalid `X-Hub-User` → 403. Those refusals,
    and the view's own 400, 409 and 413 responses, are logged as `site_content_admin_refused`.
    """

    @csrf_exempt
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        request_id = sanitize_request_id(request.META.get("HTTP_X_REQUEST_ID", ""))
        expected = getattr(settings, "SITE_CONTENT_HUB_TOKEN", None)
        if not expected:
            return _refuse(request, 503, "not_configured", "hub token not configured", request_id)
        token = _bearer_token(request)
        if token is None:
            return _refuse(request, 401, "unauthorized", "missing bearer token", request_id)
        if not hmac.compare_digest(token.encode("utf-8"), str(expected).encode("utf-8")):
            return _refuse(request, 401, "unauthorized", "wrong bearer token", request_id)
        hub_user = parse_hub_user(request.META.get("HTTP_X_HUB_USER", ""))
        if hub_user is None:
            return _refuse(request, 403, "forbidden", "missing or invalid X-Hub-User", request_id)
        request.hub_user = hub_user
        request.hub_request_id = request_id
        response = view(request, *args, **kwargs)
        if response.status_code in REFUSED_STATUSES:
            _log_rejected_request(request, response)
        return response

    return wrapped
