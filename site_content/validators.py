import re
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError

from .countries import COUNTRIES

HEX_COLOR_RE = re.compile(r"^#(?:[0-9A-Fa-f]{3}|[0-9A-Fa-f]{6})$")
_FORBIDDEN_URL_CHARS_RE = re.compile(r"[\s\x00-\x1f\x7f]")


def validate_content_url(value):
    """Allow https://host..., http://host... or a site-relative path starting with a single '/'."""
    if not value:
        return
    if _FORBIDDEN_URL_CHARS_RE.search(value):
        raise ValidationError("URL must not contain spaces or control characters.", code="invalid_url")
    if value.startswith("/"):
        if value.startswith(("//", "/\\")):
            raise ValidationError("Site-relative URLs must start with a single '/'.", code="invalid_url")
        return
    try:
        parts = urlsplit(value)
    except ValueError:
        raise ValidationError("Enter a valid URL.", code="invalid_url")
    if parts.scheme.lower() not in ("https", "http") or not parts.netloc:
        raise ValidationError("URL must start with https://, http:// or /.", code="invalid_url")


def validate_hex_color(value):
    if value and not HEX_COLOR_RE.match(value):
        raise ValidationError("Enter a hex color like #fff or #1a2b3c.", code="invalid_color")


def validate_countries(value):
    """A list of {"code": <ISO 3166-1 alpha-2, uppercase>, "name": <str>} with no repeated codes."""
    if not isinstance(value, list):
        raise ValidationError("Countries must be a list.", code="invalid_countries")
    seen = set()
    for entry in value:
        if not isinstance(entry, dict) or set(entry) != {"code", "name"}:
            raise ValidationError("Each country must be an object with code and name.", code="invalid_countries")
        code = entry["code"]
        if not isinstance(code, str) or code not in COUNTRIES:
            raise ValidationError(f"Unknown country code: {code!r}.", code="invalid_country_code")
        if not isinstance(entry["name"], str):
            raise ValidationError("Country name must be a string.", code="invalid_countries")
        if code in seen:
            raise ValidationError(f"Country listed twice: {code}.", code="duplicate_country")
        seen.add(code)


def validate_string_list(value):
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        raise ValidationError("Must be a list of non-empty strings.", code="invalid_list")
    if len(set(value)) != len(value):
        raise ValidationError("List contains duplicates.", code="duplicate_entry")
