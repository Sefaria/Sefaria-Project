"""HTTP endpoints for community books.

Each view checks the method and authentication, parses the request and calls
CommunityBookService, which owns every rule. Service errors carry their own
status and user-facing message."""

import json
from functools import wraps

import structlog
from django.conf import settings
from django.http import JsonResponse

from sefaria.community_books.clock import SystemClock
from sefaria.community_books.errors import (
    BookNotFound,
    CommunityBookError,
    InvalidRequest,
    MethodNotAllowed,
    NotAuthenticated,
)
from sefaria.community_books.preview import CommunityBookPreview, PreviewRequest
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
from sefaria.model import Ref
from sefaria.model.text_request_adapter import TextRequestAdapter
from sefaria.system.decorators import catch_error_as_json
from sefaria.system.exceptions import InputError

logger = structlog.get_logger(__name__)

__all__ = [
    "approve",
    "bulk_books",
    "can_view_community_book",
    "confirm",
    "is_community_book_publicly_readable",
    "list_books",
    "preview",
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


def get_preview() -> CommunityBookPreview:
    return CommunityBookPreview(
        repository=IndexRepository(),
        settings=settings,
        read_index=_read_index,
        resolve_ref=_resolve_ref,
        read_text=_read_text,
    )


def _read_index(idx) -> dict:
    """The /api/v2/index body (index_api in reader/views.py)."""
    return idx.contents()


def _resolve_ref(tref: str):
    """Parses a ref as /api/v3/texts does; any failure is the caller's bad ref."""
    try:
        return Ref.instantiate_ref_with_legacy_parse_fallback(tref, fallback_to_partial_match=False)
    except InputError:
        raise
    except Exception as e:
        raise InputError(str(e)) from e


def _read_text(oref, request: PreviewRequest) -> dict:
    """The /api/v3/texts body, built as api.views.Text.get builds it."""
    from api.views import Text

    if oref.is_empty() and not oref.index_node.is_virtual:
        raise BookNotFound(f"We have no text for {oref}.")
    if request.return_format not in Text.RETURN_FORMATS:
        raise InvalidRequest(f"return_format should be one of those formats: {Text.RETURN_FORMATS}.")
    versions_params = [Text.split_piped_params(v) for v in request.versions or ("primary",)]
    adapter = TextRequestAdapter(oref, versions_params, request.fill_in_missing_segments, request.return_format)
    try:
        data = adapter.get_versions_for_query()
    except Exception as e:
        logger.exception("community_book_preview_text_failed", ref=oref.normal())
        raise InvalidRequest("Could not read this text") from e
    text_view = Text()
    text_view.oref = oref
    return text_view._handle_warnings(data)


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


def _no_store(view):
    """Every preview response is per user: never cached by Varnish, a CDN or the browser."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        response = view(request, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response

    return wrapper


@_no_store
@endpoint("GET", require_auth=False)
def preview(request, title):
    """An unapproved book for its uploader or a moderator; the same 404 for anyone else."""
    preview_request = PreviewRequest(
        title=title,
        ref=request.GET.get("ref") or None,
        versions=tuple(request.GET.getlist("version")),
        fill_in_missing_segments=bool(
            _int_param(request.GET.get("fill_in_missing_segments"), 0, "fill_in_missing_segments")
        ),
        return_format=request.GET.get("return_format", "default"),
    )
    return JsonResponse(get_preview().read(request.user, preview_request))
