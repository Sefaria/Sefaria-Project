"""The save-on-login view, /api/siddur/save-choice (reader/views.py, save_siddur_choice)."""

from urllib.parse import parse_qs, urlparse

from django.test import TestCase

from reader.conftest import create_test_user, purge_test_profiles
from sefaria.model.user_profile import UserProfile
from sefaria.system.database import db

KOREN = "The Koren Shalem Siddur; Ashkenaz"


class SaveSiddurChoiceViewTest(TestCase):
    """
    My Siddur sends an anonymous reader through login/register with this view as `next`.
    Landing here must save settings.siddur ({nusach, book}) for the now-authenticated reader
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

    def stored_choice(self):
        profile = db.profiles.find_one({"id": self.user.id}) or {}
        return profile.get("settings", {}).get("siddur", "<absent>")

    def test_anonymous_is_sent_to_login_with_the_chain_intact(self):
        response = self.client.get(
            self.url, {"nusach": "sefard", "book": "Siddur Sefard", "next": "/Siddur_Sefard,_Weekday_Mincha"}
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith("/login"))
        # The whole save-choice URL, choice and next included, is login's `next`.
        login_next = parse_qs(urlparse(response.url).query)["next"][0]
        self.assertTrue(login_next.startswith("/api/siddur/save-choice?"))
        chained = parse_qs(urlparse(login_next).query)
        self.assertEqual(chained["nusach"], ["sefard"])
        self.assertEqual(chained["book"], ["Siddur Sefard"])
        self.assertEqual(chained["next"], ["/Siddur_Sefard,_Weekday_Mincha"])
        self.assertEqual(self.stored_choice(), "<absent>")

    def test_logged_in_valid_choice_is_saved_and_redirected(self):
        self.client.force_login(self.user)
        response = self.client.get(
            self.url, {"nusach": "chabad", "book": "Weekday Siddur Chabad", "next": "/Weekday_Siddur_Chabad,_Maariv"}
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "/Weekday_Siddur_Chabad,_Maariv")
        self.assertEqual(self.stored_choice(), {"nusach": "chabad", "book": "Weekday Siddur Chabad"})

    def test_koren_title_with_semicolon_is_saved(self):
        self.client.force_login(self.user)
        self.client.get(self.url, {"nusach": "ashkenaz", "book": KOREN, "next": "/The_Koren_Shalem_Siddur;_Ashkenaz"})

        self.assertEqual(self.stored_choice(), {"nusach": "ashkenaz", "book": KOREN})

    def test_invalid_choice_is_not_saved(self):
        self.client.force_login(self.user)
        for nusach, book in (
            ("sfard", "Siddur Sefard"),
            ("", "Siddur Sefard"),
            ("ASHKENAZ", KOREN),
            ("ashkenaz", "Siddur Sefard"),
            ("sefard", ""),
            ("sefard", None),
        ):
            with self.subTest(nusach=nusach, book=book):
                params = {"nusach": nusach, "next": "/texts"}
                if book is not None:
                    params["book"] = book
                response = self.client.get(self.url, params)

                self.assertEqual(response.status_code, 302)
                self.assertEqual(response.url, "/texts")
                self.assertEqual(self.stored_choice(), "<absent>")

    def test_cross_site_request_is_not_saved(self):
        self.client.force_login(self.user)
        response = self.client.get(
            self.url,
            {"nusach": "edot", "book": "Siddur Edot HaMizrach", "next": "/texts"},
            HTTP_SEC_FETCH_SITE="cross-site",
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "/texts")
        self.assertEqual(self.stored_choice(), "<absent>")

    def test_offsite_next_falls_back_to_home(self):
        self.client.force_login(self.user)
        for offsite in ("https://evil.example.com/phish", "//evil.example.com/phish"):
            with self.subTest(next=offsite):
                response = self.client.get(self.url, {"nusach": "sefard", "book": "Siddur Sefard", "next": offsite})

                self.assertEqual(response.status_code, 302)
                self.assertEqual(response.url, "/")
        # Still saved: only the unsafe redirect target is dropped.
        self.assertEqual(self.stored_choice(), {"nusach": "sefard", "book": "Siddur Sefard"})

    def test_welcome_param_is_carried(self):
        self.client.force_login(self.user)
        response = self.client.get(
            self.url, {"nusach": "sefard", "book": "Siddur Sefard", "next": "/texts", "welcome": "to-sefaria"}
        )

        self.assertEqual(response.url, "/texts?welcome=to-sefaria")

    def test_welcome_param_appended_to_existing_query_string(self):
        self.client.force_login(self.user)
        response = self.client.get(
            self.url,
            {
                "nusach": "edot",
                "book": "Siddur Edot HaMizrach",
                "next": "/Siddur_Edot_HaMizrach?ven=english|x",
                "welcome": "to-sefaria",
            },
        )

        self.assertEqual(response.url, "/Siddur_Edot_HaMizrach?ven=english%7Cx&welcome=to-sefaria")
