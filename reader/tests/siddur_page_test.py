"""The /siddur page (siddur personalization), with the siddur_personalization flag on and off."""

from contextlib import contextmanager
from unittest import mock

from django.test import TestCase

from reader.conftest import page_props
from remote_config import remoteConfigCache
from remote_config.keys import CLIENT_REMOTE_CONFIG_JSON


@contextmanager
def siddur_flag(on):
    """Set siddur_personalization in the client remote config, for the server and the page props."""
    real_get = remoteConfigCache.get

    def get(key, default=None):
        if key == CLIENT_REMOTE_CONFIG_JSON:
            return {"siddur_personalization": True} if on else {}
        return real_get(key, default)

    cache = mock.Mock()
    cache.get.side_effect = get
    with (
        mock.patch("sefaria.helper.siddur.remoteConfigCache", cache),
        mock.patch("reader.views.remoteConfigCache", cache),
    ):
        yield


class SiddurPageTest(TestCase):
    databases = "__all__"
    url = "/siddur"

    def test_flag_on_returns_the_siddur_menu_page(self):
        with siddur_flag(True):
            response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        props = page_props(response.content.decode("utf-8"))
        self.assertEqual(props["initialMenu"], "siddur")
        self.assertIs(props["remoteConfig"]["siddur_personalization"], True)

    def test_flag_on_sends_the_cookie_nusach_the_links_are_built_from(self):
        # The five links are rendered from siddurNusach by SiddurPage (Jest renders them to a
        # string the way the Node SSR server does; pytest runs without Node).
        self.client.cookies["siddur_nusach"] = "sefard"
        with siddur_flag(True):
            props = page_props(self.client.get(self.url).content.decode("utf-8"))

        self.assertEqual(props["siddurNusach"], "sefard")

    def test_title_and_description_name_the_four_nusachim(self):
        with siddur_flag(True):
            html = self.client.get(self.url).content.decode("utf-8")

        self.assertIn("<title>Siddur |", html)
        for name in ("Ashkenaz", "Sefard", "Edot HaMizrach", "Chabad"):
            self.assertIn(name, html)

    def test_trailing_slash_is_accepted(self):
        with siddur_flag(True):
            self.assertEqual(self.client.get("/siddur/").status_code, 200)

    def test_flag_off_keeps_the_old_404(self):
        with siddur_flag(False):
            response = self.client.get(self.url)

        self.assertEqual(response.status_code, 404)


class SiddurCategoryForwardTest(TestCase):
    databases = "__all__"

    def test_flag_on_forwards_permanently_to_siddur(self):
        for url in ("/texts/Liturgy/Siddur", "/texts/Liturgy/Siddur/"):
            with self.subTest(url=url), siddur_flag(True):
                response = self.client.get(url)

                self.assertEqual(response.status_code, 301)
                self.assertEqual(response.url, "/siddur")

    def test_flag_off_keeps_the_old_category_page(self):
        with siddur_flag(False):
            response = self.client.get("/texts/Liturgy/Siddur")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(page_props(response.content.decode("utf-8"))["initialMenu"], "navigation")

    def test_other_liturgy_paths_are_untouched(self):
        with siddur_flag(True):
            for url in ("/texts/Liturgy", "/texts/Liturgy/Siddur/Linear"):
                with self.subTest(url=url):
                    self.assertNotEqual(self.client.get(url).status_code, 301)
