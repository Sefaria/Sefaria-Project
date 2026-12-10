"""
Tests for canonical_url: the host comes from DOMAIN_MODULES (interface language + module), and only
params that change the content (ven, vhe) stay in the canonical URL.
"""

import pytest
from django.test import RequestFactory, override_settings

from reader.views import canonical_url
from sefaria.constants.model import LIBRARY_MODULE, VOICES_MODULE

DOMAIN_MODULES = {
    "en": {"library": "https://www.sefaria.org", "voices": "https://voices.sefaria.org"},
    "he": {"library": "https://www.sefaria.org.il", "voices": "https://chiburim.sefaria.org.il"},
}


def _canonical(url, interface_lang="english", module=LIBRARY_MODULE):
    request = RequestFactory().get(url)
    request.interfaceLang = interface_lang
    request.active_module = module
    with override_settings(DOMAIN_MODULES=DOMAIN_MODULES):
        return canonical_url(request)


@pytest.mark.parametrize(
    "url, expected",
    [
        ("/Genesis.1", "https://www.sefaria.org/Genesis.1"),
        ("/Genesis.1?lang=bi", "https://www.sefaria.org/Genesis.1"),
        ("/Genesis.1?lang=en&with=Rashi&lang2=en", "https://www.sefaria.org/Genesis.1"),
        ("/Genesis.1?no_applink=1&utm_source=x", "https://www.sefaria.org/Genesis.1"),
        ("/Genesis.1?lang=bi&p2=Rashi_on_Genesis.1&w2=all", "https://www.sefaria.org/Genesis.1"),
        (
            "/Genesis.1?ven=The_Koren_Jerusalem_Bible&lang=bi",
            "https://www.sefaria.org/Genesis.1?ven=The_Koren_Jerusalem_Bible",
        ),
        (
            "/Genesis.1?vhe=Miqra_according_to_the_Masorah&with=all&ven=The_Koren_Jerusalem_Bible",
            "https://www.sefaria.org/Genesis.1?vhe=Miqra_according_to_the_Masorah&ven=The_Koren_Jerusalem_Bible",
        ),
        ("/", "https://www.sefaria.org"),
        ("/?set-language-cookie", "https://www.sefaria.org"),
        ("/search?q=shabbat", "https://www.sefaria.org/search"),
    ],
)
def test_english_interface(url, expected):
    assert _canonical(url) == expected


def test_hebrew_interface_uses_hebrew_domain():
    assert _canonical("/Genesis.1?lang=he&aliyot=0", "hebrew") == "https://www.sefaria.org.il/Genesis.1"
    assert _canonical("/Genesis.1?lang=en", "hebrew") == "https://www.sefaria.org.il/Genesis.1"


def test_voices_pages_use_voices_domain():
    assert _canonical("/sheets/topics?tab=x", module=VOICES_MODULE) == "https://voices.sefaria.org/sheets/topics"
    assert _canonical("/collections", "hebrew", VOICES_MODULE) == "https://chiburim.sefaria.org.il/collections"


def test_no_domain_configured():
    request = RequestFactory().get("/Genesis.1")
    request.interfaceLang = "english"
    request.active_module = LIBRARY_MODULE
    with override_settings(DOMAIN_MODULES={}):
        assert canonical_url(request) is None
