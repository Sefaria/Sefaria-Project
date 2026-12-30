"""
Serving an asset's file. The file is a stranger's code, so it is served only from ASSETS_CONTENT_ORIGIN, a domain
apart from sefaria.org, sandboxed and unable to load or send anything. The middleware answers that host by itself, before
sessions, cookies and the site's own routes; on every other host there is no address that returns a file.

    <origin>/<version id>              a version of an unlisted or public asset
    <origin>/<version id>/<grant>      a version of a private asset, for ten minutes
"""

import re
from urllib.parse import urlsplit

import structlog
from django.conf import settings
from django.core import signing
from django.http import HttpResponse
from django.http.request import split_domain_port

from .models import AssetVersion, Visibility
from .storage import StorageUnavailable, get_store

logger = structlog.get_logger(__name__)

GRANT_SECONDS = 600
_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_PATH = re.compile(rf"/(?P<version>{_UUID})(?:/(?P<grant>[A-Za-z0-9_:-]{{1,200}}))?")

_signer = signing.TimestampSigner(salt="library_assets.content")


def _origin():
    return (settings.ASSETS_CONTENT_ORIGIN or "").rstrip("/")


def content_url(version, *, private=False):
    """The address of a version's file, or None while there is no content origin."""
    if not _origin():
        return None
    url = f"{_origin()}/{version.pk}"
    if private:
        url += "/" + _signer.sign(str(version.pk)).partition(":")[2]
    return url


def _granted(version_id, grant):
    try:
        _signer.unsign(f"{version_id}:{grant}", max_age=GRANT_SECONDS)
    except signing.BadSignature:
        return False
    return True


def policy():
    return "; ".join(
        [
            "sandbox allow-scripts",
            f"frame-ancestors {' '.join(settings.ASSETS_FRAME_ANCESTORS) or chr(39) + 'none' + chr(39)}",
            "base-uri 'none'",
            "form-action 'none'",
            "default-src 'none'",
            "script-src 'unsafe-inline'",
            "style-src 'unsafe-inline'",
            "img-src data: blob:",
            "media-src data: blob:",
            "font-src data:",
        ]
    )


def _response(body, *, status=200, content_type="text/plain; charset=utf-8", cache="no-store"):
    response = HttpResponse(body, status=status, content_type=content_type)
    response["Content-Security-Policy"] = policy()
    response["X-Content-Type-Options"] = "nosniff"
    response["Referrer-Policy"] = "no-referrer"
    response["Cache-Control"] = cache
    return response


def serve(request):
    if request.method not in ("GET", "HEAD"):
        return _response("Method not allowed", status=405)
    match = _PATH.fullmatch(request.path)
    if not match or not settings.LIBRARY_ASSETS_ENABLED:
        return _response("Not found", status=404)
    version = (
        AssetVersion.objects.select_related("asset")
        .filter(pk=match["version"], asset__hidden=False, asset__owner__is_active=True)
        .first()
    )
    private = version is not None and version.asset.visibility == Visibility.PRIVATE
    if version is None or (private and not (match["grant"] and _granted(match["version"], match["grant"]))):
        return _response("Not found", status=404)
    try:
        body = get_store().get(version.storage_key)
    except StorageUnavailable as error:
        logger.error("library_asset_store_unavailable", reason=str(error))
        return _response("Unavailable", status=503)
    if body is None:
        logger.error("library_asset_file_missing", version=str(version.pk))
        return _response("Not found", status=404)
    return _response(
        body,
        content_type="text/html; charset=utf-8",
        cache="private, no-store" if private or match["grant"] else "public, max-age=300",
    )


class AssetContentMiddleware:
    """Answers every request to the content host, so nothing of the site is ever served there."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Host names only: "assets.example.:443" is the same host, and must not fall through to the site.
        host = urlsplit(_origin()).hostname
        if host and split_domain_port(request.get_host())[0] == host:
            return serve(request)
        return self.get_response(request)
