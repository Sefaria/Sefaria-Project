"""The assets API. The answers' shape follows Sefaria Social's /api/v1/claude-assets, which this replaces."""

import functools
import json
import uuid
from urllib.parse import urlsplit

import structlog
from django.conf import settings
from django.http import HttpResponse, HttpResponseRedirect, JsonResponse
from django.views.decorators.http import require_http_methods

from . import services
from .content import content_url
from .manifest import AssetInvalid
from .models import Visibility
from .storage import StorageUnavailable

logger = structlog.get_logger(__name__)


def _error(status, code, message, **more):
    return JsonResponse({"error": {"code": code, "message": message}, **more}, status=status)


def _bad_request(message):
    return services.AssetError(400, "request.invalid", message)


def assets_view(*methods):
    """The switch, the methods, the refusals and the cache header every one of these views shares."""

    def wrap(view):
        @require_http_methods(methods)
        @functools.wraps(view)
        def wrapped(request, *args, **kwargs):
            try:
                if not settings.LIBRARY_ASSETS_ENABLED:
                    raise services.not_found()
                response = view(request, *args, **kwargs)
            except AssetInvalid as invalid:
                message = "The asset was not saved. Fix each problem listed, then save again."
                response = _error(422, "asset.invalid", message, problems=invalid.problems)
            except services.AssetError as refusal:
                response = _error(refusal.status, refusal.code, refusal.message)
            except StorageUnavailable as error:
                logger.error("library_asset_store_unavailable", reason=str(error))
                response = _error(503, "asset.store_unavailable", "Assets cannot be saved just now. Try again later.")
            if not response.has_header("Cache-Control"):
                response["Cache-Control"] = "private, no-store"
            return response

        return wrapped

    return wrap


def _user_id(request):
    if not request.user.is_authenticated:
        raise services.AssetError(401, "auth.required", "Sign in to do this.")
    return request.user.id


def _viewer_id(request):
    return request.user.id if request.user.is_authenticated else None


def _body(request, fields):
    """The JSON object sent, with only the fields named, each of its type."""
    try:
        body = json.loads(request.body)
    except (ValueError, RecursionError):
        raise _bad_request("The request must be a JSON object.") from None
    if not isinstance(body, dict):
        raise _bad_request("The request must be a JSON object.")
    for name, value in body.items():
        if name not in fields:
            raise _bad_request(f'There is no field "{name[:50]}".')
        if value is not None and not isinstance(value, fields[name]):
            raise _bad_request(f'"{name}" has the wrong type.')
    return body


def _asset_id(value):
    try:
        return uuid.UUID(value)
    except ValueError:
        raise services.not_found() from None


def _source_url(value):
    if not value:
        return None
    try:
        parts = urlsplit(value)
        valid = parts.scheme == "https" and bool(parts.hostname) and len(value) <= 2000 and value.isprintable()
    except ValueError:
        valid = False
    if not valid:
        raise _bad_request('"sourceUrl" must be an https address.')
    return value


@assets_view("GET", "POST")
def assets(request):
    """GET: the signed-in user's assets. POST: save a file."""
    user_id = _user_id(request)
    if request.method == "GET":
        return JsonResponse(services.list_for_user(user_id, viewer_id=user_id))
    body = _body(request, {"html": str, "assetId": str, "sourceUrl": str, "dryRun": bool})
    if not body.get("html"):
        raise _bad_request('"html" must be the whole HTML file.')
    answer = services.save(
        user_id,
        body["html"],
        asset_id=_asset_id(body["assetId"]) if body.get("assetId") else None,
        source_url=_source_url(body.get("sourceUrl")),
        dry_run=bool(body.get("dryRun")),
    )
    stored = not answer.get("dryRun") and not answer.get("unchanged")
    return JsonResponse(answer, status=201 if stored else 200)


@assets_view("GET", "PATCH", "DELETE")
def asset(request, asset_id):
    if request.method == "GET":
        viewer_id = _viewer_id(request)
        return JsonResponse(
            services.asset_answer(services.get_asset(asset_id, viewer_id=viewer_id), viewer_id=viewer_id)
        )
    user_id = _user_id(request)
    if request.method == "DELETE":
        services.delete(user_id, asset_id)
        return HttpResponse(status=204)
    body = _body(request, {"visibility": str, "sidebar": bool})
    if body.get("visibility") is not None and body["visibility"] not in Visibility.values:
        raise _bad_request(f'"visibility" must be one of {", ".join(Visibility.values)}.')
    changed = services.update(user_id, asset_id, visibility=body.get("visibility"), sidebar=body.get("sidebar"))
    return JsonResponse(services.asset_answer(changed, viewer_id=user_id))


@assets_view("GET")
def open_asset(request, asset_id):
    """The address to share: goes to the current version's file, wherever files are served from."""
    found = services.get_asset(asset_id, viewer_id=_viewer_id(request))
    private = found.visibility == Visibility.PRIVATE
    url = content_url(found.current_version, private=private) if found.current_version and not found.hidden else None
    if not url:
        raise services.not_found()
    return HttpResponseRedirect(url)


@assets_view("GET")
def user_assets(request, user_id):
    return JsonResponse(services.list_for_user(user_id, viewer_id=_viewer_id(request)))


@assets_view("GET")
def ref_assets(_request, tref):
    from sefaria.model.text import Ref
    from sefaria.system.exceptions import InputError

    try:
        ref = Ref(tref).normal()
    except InputError:
        raise _bad_request("That is not a ref Sefaria knows.") from None
    response = JsonResponse(services.assets_for_ref(ref))
    response["Cache-Control"] = "public, max-age=60"
    return response
