import pytest
from django.core.exceptions import ValidationError

from site_content.validators import (
    validate_content_url,
    validate_countries,
    validate_hex_color,
    validate_string_list,
)


@pytest.mark.parametrize(
    "url",
    ["", "https://www.sefaria.org/texts", "http://example.org", "HTTPS://EXAMPLE.ORG/x?y=1#z", "/donate", "/"],
)
def test_url_accepts_http_https_and_site_relative(url):
    validate_content_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "JavaScript:alert(1)",
        "data:text/html,hi",
        "mailto:a@b.org",
        "//evil.example/x",
        "/\\evil.example",
        "https://",
        "https:/x",
        "www.sefaria.org",
        "https://example.org/a b",
        "https://example.org/\n",
        "ftp://example.org/file",
    ],
)
def test_url_rejects_other_schemes_and_malformed(url):
    with pytest.raises(ValidationError):
        validate_content_url(url)


@pytest.mark.parametrize("color", ["", "#fff", "#FFF", "#18345d", "#ABCDEF"])
def test_hex_color_accepts(color):
    validate_hex_color(color)


@pytest.mark.parametrize("color", ["fff", "#ffff", "#18345", "#gggggg", "red", "#18345d ", "rgb(0,0,0)"])
def test_hex_color_rejects(color):
    with pytest.raises(ValidationError):
        validate_hex_color(color)


def test_countries_accepts_iso_codes():
    validate_countries([])
    validate_countries([{"code": "GB", "name": "United Kingdom"}, {"code": "IL", "name": "Israel"}])


@pytest.mark.parametrize(
    "value",
    [
        "GB",
        [{"code": "gb", "name": "United Kingdom"}],
        [{"code": "XX", "name": "Nowhere"}],
        [{"code": "UK", "name": "United Kingdom"}],
        [{"code": "GB"}],
        [{"code": "GB", "name": "United Kingdom", "extra": 1}],
        [{"code": "GB", "name": "United Kingdom"}, {"code": "GB", "name": "United Kingdom"}],
        ["GB"],
    ],
)
def test_countries_rejects(value):
    with pytest.raises(ValidationError):
        validate_countries(value)


def test_string_list():
    validate_string_list([])
    validate_string_list(["Weekly", "Academic"])
    for bad in ("Weekly", [""], [1], ["a", "a"], None):
        with pytest.raises(ValidationError):
            validate_string_list(bad)
