"""The home page that Varnish shares between readers (varnish-config.yaml, texts_list in reader/views.py)."""

import inspect
import json
import re
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.test import TestCase

from reader.views import base_props
from sefaria.helper.siddur import CHOICE_COOKIE
from sefaria.system.middleware import LanguageSettingsMiddleware
from sefaria.utils.chatbot import CLEAR_STORAGE_COOKIE
from sefaria.utils.domains_and_languages import suggest_translation_language

VCL = (Path(__file__).parents[2] / "helm-chart/sefaria/templates/configmap/varnish-config.yaml").read_text()


class HomePageCacheTest(TestCase):
    def props(self, response):
        return json.JSONDecoder().raw_decode(response.content.decode().split("props:", 1)[1].lstrip())[0]

    def test_the_shared_page_has_nothing_of_the_reader(self):
        response = self.client.get("/texts", headers={"X-Shared-Page": "desktop", "CF-IPCountry": "FR"})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.cookies)
        self.assertContains(response, '<meta name="csrf-token" content=""/>')
        self.assertContains(response, "/api/visitor-details")
        props = self.props(response)
        self.assertIsNone(props["countryCode"])
        self.assertIsNone(props["translation_language_preference_suggestion"])

    def test_the_regular_page_is_unchanged(self):
        response = self.client.get("/texts", headers={"CF-IPCountry": "FR"})
        self.assertIn(settings.CSRF_COOKIE_NAME, response.cookies)
        self.assertNotContains(response, '<meta name="csrf-token" content=""/>')
        self.assertNotContains(response, "/api/visitor-details")
        props = self.props(response)
        self.assertEqual(props["countryCode"], "fr")
        self.assertEqual(props["translation_language_preference_suggestion"], "fr")

    def test_a_page_that_node_did_not_render_is_marked(self):
        with (
            patch("reader.views.USE_NODE", True),
            patch("reader.views.settings.FAIL_IF_NODE_SSR_UNAVAILABLE", False),
            patch("reader.views.urllib.request.urlopen") as urlopen,
        ):
            urlopen.return_value.read.return_value = b"<div>rendered</div>"
            self.assertNotIn("X-Rendered-On-Client", self.client.get("/texts"))
            urlopen.side_effect = TimeoutError
            response = self.client.get("/texts")
        self.assertEqual(response.status_code, 200)
        self.assertIn("X-Rendered-On-Client", response)
        self.assertIn("X-Rendered-On-Client", VCL)

    def test_visitor_details(self):
        response = self.client.get("/api/visitor-details", headers={"CF-IPCountry": "FR"})
        details = response.json()
        self.assertTrue(details.pop("csrfToken"))
        self.assertEqual(details, {"countryCode": "fr", "translation_language_preference_suggestion": "fr"})
        self.assertIn(settings.CSRF_COOKIE_NAME, response.cookies)
        self.assertIn("no-store", response["Cache-Control"])

    def test_varnish_does_not_share_the_page_when_a_cookie_changes_it(self):
        source = "".join(
            inspect.getsource(x) for x in (base_props, LanguageSettingsMiddleware, suggest_translation_language)
        )
        cookies = set(re.findall(r'COOKIES\.get\(\s*"(\w+)"', source)) | {
            "translation_language_preference",
            "translation_language_preference_suggested",
            settings.SESSION_COOKIE_NAME,
            CHOICE_COOKIE,
            CLEAR_STORAGE_COOKIE,
        }
        self.assertGreater(len(cookies), 10)
        rules = " ".join(re.findall(r'req\.http\.Cookie !~ "(.+)"', VCL))
        self.assertEqual({cookie for cookie in cookies if not re.search(rf"\b{cookie}\b[|)=]", rules)}, set())
