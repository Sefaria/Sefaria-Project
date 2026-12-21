"""HTTP endpoints for community books.

Each view checks the method and authentication, parses the request and calls
CommunityBookService, which owns every rule. Service errors carry their own
status and user-facing message."""

import json
from functools import wraps

from django.conf import settings
from django.http import JsonResponse

from sefaria.community_books.clock import SystemClock
from sefaria.community_books.errors import CommunityBookError, InvalidRequest, MethodNotAllowed, NotAuthenticated
from sefaria.community_books.service import (
    Action,
    CommunityBookService,
    ConfirmationLedger,
    IndexRepository,
    ListQuery,
    UploadForm,
    can_view_community_book,
    is_community_book_publicly_readable,
)
from sefaria.community_books.statuses import CommunityBookStatus
from sefaria.community_books.storage import get_storage
from sefaria.system.decorators import catch_error_as_json

__all__ = [
    "approve",
    "bulk_books",
    "can_view_community_book",
    "confirm",
    "is_community_book_publicly_readable",
    "list_books",
    "reject",
    "upload",
    "withdraw",
]


def get_service() -> CommunityBookService:
    return CommunityBookService(
        repository=IndexRepository(),
        storage=get_storage(),
        clock=SystemClock(),
        ledger=ConfirmationLedger(),
        settings=settings,
    )


def _error_response(error: CommunityBookError) -> JsonResponse:
    return JsonResponse({"error": error.message}, status=error.status)


def endpoint(method: str, require_auth: bool = True):
    def decorate(view):
        @catch_error_as_json
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if request.method != method:
                return _error_response(MethodNotAllowed(f"{method} required"))
            if require_auth and not request.user.is_authenticated:
                return _error_response(NotAuthenticated())
            try:
                return view(request, *args, **kwargs)
            except CommunityBookError as e:
                return _error_response(e)

        return wrapper

    return decorate


def _json_body(request) -> dict:
    try:
        body = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, ValueError) as e:
        raise InvalidRequest("Invalid JSON body") from e
    if not isinstance(body, dict):
        raise InvalidRequest("Invalid JSON body")
    return body


def _int_param(value, default: int, name: str) -> int:
    if value is None or value == "":
        return default
    try:
        return int(value)
    except (TypeError, ValueError) as e:
        raise InvalidRequest(f"{name} must be an integer") from e


def _upload_form(post) -> UploadForm:
    try:
        topics = json.loads(post.get("topics", "[]"))
    except (json.JSONDecodeError, ValueError) as e:
        raise InvalidRequest("Invalid topics") from e
    if not isinstance(topics, list):
        raise InvalidRequest("Invalid topics")
    return UploadForm(
        title_en=post.get("title_en", "").strip(),
        title_he=post.get("title_he", "").strip(),
        language=post.get("language", "en").strip(),
        description_en=post.get("description_en", "").strip(),
        description_he=post.get("description_he", "").strip(),
        license=post.get("license", "").strip(),
        topics=topics,
        depth=_int_param(post.get("depth"), 1, "depth"),
    )


@endpoint("POST")
def upload(request):
    form = _upload_form(request.POST)
    result = get_service().upload(request.user, request.FILES.get("file"), form)
    return JsonResponse({"status": "success", **result})


@endpoint("POST")
def confirm(request):
    token = _json_body(request).get("upload_token")
    result = get_service().confirm(request.user, token)
    body = {"status": CommunityBookStatus.SUBMITTED, "index_title": result.title}
    return JsonResponse(body, status=201 if result.created else 200)


@endpoint("GET", require_auth=False)
def list_books(request):
    query = ListQuery(
        mine=request.GET.get("mine") == "true",
        status=request.GET.get("status") or None,
        cursor=request.GET.get("cursor") or None,
        limit=_int_param(request.GET.get("limit"), ListQuery.limit, "limit"),
    )
    return JsonResponse(get_service().list_books(request.user, query))


@endpoint("GET", require_auth=False)
def bulk_books(request):
    titles = [t.strip() for t in request.GET.get("titles", "").split(",") if t.strip()]
    return JsonResponse(get_service().bulk_books(titles))


@endpoint("POST")
def approve(request, title):
    status = get_service().transition(request.user, title, Action.APPROVE)
    return JsonResponse({"status": status})


@endpoint("POST")
def reject(request, title):
    reason = str(_json_body(request).get("reason", "")).strip()
    status = get_service().transition(request.user, title, Action.REJECT, reason=reason)
    return JsonResponse({"status": status})


@endpoint("POST")
def withdraw(request, title):
    status = get_service().transition(request.user, title, Action.WITHDRAW)
    return JsonResponse({"status": status})
