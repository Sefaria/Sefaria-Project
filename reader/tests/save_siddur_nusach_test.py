"""The save-on-login view, /api/siddur/save-choice (reader/views.py, save_siddur_choice)."""

from urllib.parse import parse_qs, urlparse

from django.test import TestCase

from reader.conftest import create_test_user, purge_test_profiles
from sefaria.model.user_profile import UserProfile
from sefaria.system.database import db


class SaveSiddurChoiceViewTest(TestCase):
    """
    My Siddur sends an anonymous reader through login/register with this view as `next`.
    Landing here must save settings.siddur (the siddur's id) for the now-authenticated reader
    and send them on to the page they should land on.
    """

    databases = "__all__"
    url = "/api/siddur/save-choice"

    def setUp(self):
        self.user = create_test_user("siddur-save")
        purge_test_profiles(self.user)
        UserProfile(id=self.user.id)

    def tearDown(self):
        purge_test_profiles(self.user)

    def visit(self, siddur_id):
        """The visit cookie My Siddur sets before login."""
        self.client.cookies["siddur_choice"] = siddur_id

    def stored_choice(self):
        profile = db.profiles.find_one({"id": self.user.id}) or {}
        return profile.get("settings", {}).get("siddur", "<absent>")

    def test_anonymous_is_sent_to_login_with_the_chain_intact(self):
        response = self.client.get(self.url, {"siddur": "sefard-standard", "next": "/Siddur_Sefard,_Weekday_Mincha"})

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith("/login"))
        # The whole save-choice URL, choice and next included, is login's `next`.
        login_next = parse_qs(urlparse(response.url).query)["next"][0]
        self.assertTrue(login_next.startswith("/api/siddur/save-choice?"))
        chained = parse_qs(urlparse(login_next).query)
        self.assertEqual(chained["siddur"], ["sefard-standard"])
        self.assertEqual(chained["next"], ["/Siddur_Sefard,_Weekday_Mincha"])
        self.assertEqual(self.stored_choice(), "<absent>")

    def test_logged_in_valid_choice_is_saved_and_redirected(self):
        self.client.force_login(self.user)
        self.visit("chabad-weekday")
        response = self.client.get(self.url, {"siddur": "chabad-weekday", "next": "/Weekday_Siddur_Chabad,_Maariv"})

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "/Weekday_Siddur_Chabad,_Maariv")
        self.assertEqual(self.stored_choice(), "chabad-weekday")

    def test_invalid_choice_is_not_saved(self):
        self.client.force_login(self.user)
        for siddur_id in ("no-such-siddur", "Siddur Sefard", "SEFARD-STANDARD", "", None):
            with self.subTest(siddur_id=siddur_id):
                params = {"next": "/texts"}
                if siddur_id is not None:
                    params["siddur"] = siddur_id
                    self.visit(siddur_id)
                response = self.client.get(self.url, params)

                self.assertEqual(response.status_code, 302)
                self.assertEqual(response.url, "/texts")
                self.assertEqual(self.stored_choice(), "<absent>")

    def test_saved_after_sign_in_by_redirect_from_google_or_apple(self):
        # The redirect chain started on accounts.google.com or appleid.apple.com, so the browser
        # marks the request cross-site; the reader's own visit cookie still carry the choice.
        self.client.force_login(self.user)
        self.visit("edot-hamizrach")
        response = self.client.get(
            self.url,
            {"siddur": "edot-hamizrach", "next": "/texts"},
            HTTP_SEC_FETCH_SITE="cross-site",
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "/texts")
        self.assertEqual(self.stored_choice(), "edot-hamizrach")

    def test_a_link_from_elsewhere_saves_nothing(self):
        # Without the reader's own visit cookie, or with a cookie for another choice, a link or
        # redirect to this URL changes nothing, whatever Sec-Fetch-Site says (or if it is absent).
        self.client.force_login(self.user)
        params = {"siddur": "edot-hamizrach", "next": "/texts"}
        for headers in ({"HTTP_SEC_FETCH_SITE": "cross-site"}, {"HTTP_SEC_FETCH_SITE": "same-origin"}, {}):
            with self.subTest(headers=headers):
                response = self.client.get(self.url, params, **headers)

                self.assertEqual(response.status_code, 302)
                self.assertEqual(response.url, "/texts")
                self.assertEqual(self.stored_choice(), "<absent>")
        self.visit("sefard-standard")
        self.client.get(self.url, params)
        self.assertEqual(self.stored_choice(), "<absent>")

    def test_offsite_next_falls_back_to_home(self):
        self.client.force_login(self.user)
        self.visit("sefard-standard")
        for offsite in ("https://evil.example.com/phish", "//evil.example.com/phish"):
            with self.subTest(next=offsite):
                response = self.client.get(self.url, {"siddur": "sefard-standard", "next": offsite})

                self.assertEqual(response.status_code, 302)
                self.assertEqual(response.url, "/")
        # Still saved: only the unsafe redirect target is dropped.
        self.assertEqual(self.stored_choice(), "sefard-standard")

    def test_welcome_param_is_carried(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url, {"siddur": "sefard-standard", "next": "/texts", "welcome": "to-sefaria"})

        self.assertEqual(response.url, "/texts?welcome=to-sefaria")

    def test_welcome_param_appended_to_existing_query_string(self):
        self.client.force_login(self.user)
        response = self.client.get(
            self.url,
            {
                "siddur": "edot-hamizrach",
                "next": "/Siddur_Edot_HaMizrach?ven=english|x",
                "welcome": "to-sefaria",
            },
        )

        self.assertEqual(response.url, "/Siddur_Edot_HaMizrach?ven=english%7Cx&welcome=to-sefaria")

    def test_a_save_that_went_through_tells_the_landing_page(self):
        # My Siddur's menu note ("Your siddur is saved") is armed from this cookie on the landing page.
        self.client.force_login(self.user)
        self.visit("sefard-standard")
        response = self.client.get(self.url, {"siddur": "sefard-standard", "next": "/texts"})

        cookie = response.cookies.get("siddur_saved")
        self.assertIsNotNone(cookie)
        self.assertEqual(cookie.value, "1")
        self.assertEqual(cookie["path"], "/")
        self.assertEqual(int(cookie["max-age"]), 300)

    def test_no_save_no_signal(self):
        # Nothing saved (no matching visit cookie, or not logged in yet): no note may follow.
        params = {"siddur": "edot-hamizrach", "next": "/texts"}
        anonymous = self.client.get(self.url, params)
        self.assertNotIn("siddur_saved", anonymous.cookies)

        self.client.force_login(self.user)
        unmatched = self.client.get(self.url, params)
        self.assertNotIn("siddur_saved", unmatched.cookies)
