from urllib.parse import urlsplit

from django.conf import settings
from django.core.checks import Error, register


@register()
def content_origin(app_configs, **kwargs):
    """The content host runs strangers' code, so a mistake in its address must stop a deploy."""
    if not settings.ASSETS_CONTENT_ORIGIN:
        return []
    parts = urlsplit(settings.ASSETS_CONTENT_ORIGIN)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        message = "ASSETS_CONTENT_ORIGIN must be an origin, such as https://assets.example."
        return [Error(message, id="library_assets.E001")]
    if f".{parts.hostname}".endswith((".sefaria.org", ".sefaria.org.il")):
        message = "ASSETS_CONTENT_ORIGIN must not be a Sefaria domain: the files run users' code."
        return [Error(message, id="library_assets.E002")]
    return []
