from django.test import TestCase

from reader.conftest import create_test_user, purge_test_profiles
from sefaria.model.user_profile import UserProfile
from sefaria.system.database import db


class SaveSiddurNusachViewTest(TestCase):
    """
    The nusach picker sends an anonymous reader through login/register with this view as
    `next`. Landing here must save settings.siddur.nusach for the now-authenticated reader and
    send them back to the page they were reading.
    """

    databases = "__all__"
    url = "/api/siddur/save-nusach"

    def setUp(self):
        self.user = create_test_user("siddur-save")
        purge_test_profiles(self.user)
        UserProfile(id=self.user.id)

    def tearDown(self):
        purge_test_profiles(self.user)

    def stored_nusach(self):
        profile = db.profiles.find_one({"id": self.user.id}) or {}
        return profile.get("settings", {}).get("siddur", {}).get("nusach", "<absent>")

    def test_anonymous_is_sent_to_login_with_the_chain_intact(self):
        response = self.client.get(self.url, {"nusach": "sefard", "next": "/Siddur_Sefard,_Weekday_Mincha"})

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith("/login"))
        # The whole save-nusach URL, nusach and next included, is login's `next`.
        self.assertIn("next=/api/siddur/save-nusach%3Fnusach%3Dsefard%26next%3D", response.url)
        self.assertEqual(self.stored_nusach(), "<absent>")

    def test_logged_in_valid_key_is_saved_and_redirected(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url, {"nusach": "chabad", "next": "/Weekday_Siddur_Chabad,_Maariv"})

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "/Weekday_Siddur_Chabad,_Maariv")
        self.assertEqual(self.stored_nusach(), "chabad")

    def test_invalid_key_is_not_saved(self):
        self.client.force_login(self.user)
        for bad in ("sfard", "", "ASHKENAZ"):
            with self.subTest(bad=bad):
                response = self.client.get(self.url, {"nusach": bad, "next": "/siddur"})

                self.assertEqual(response.status_code, 302)
                self.assertEqual(response.url, "/siddur")
                self.assertEqual(self.stored_nusach(), "<absent>")

    def test_cross_site_request_is_not_saved(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url, {"nusach": "edot", "next": "/siddur"}, HTTP_SEC_FETCH_SITE="cross-site")

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "/siddur")
        self.assertEqual(self.stored_nusach(), "<absent>")

    def test_offsite_next_falls_back_to_home(self):
        self.client.force_login(self.user)
        for offsite in ("https://evil.example.com/phish", "//evil.example.com/phish"):
            with self.subTest(next=offsite):
                response = self.client.get(self.url, {"nusach": "sefard", "next": offsite})

                self.assertEqual(response.status_code, 302)
                self.assertEqual(response.url, "/")
        # Still saved: only the unsafe redirect target is dropped.
        self.assertEqual(self.stored_nusach(), "sefard")

    def test_welcome_param_is_carried(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url, {"nusach": "sefard", "next": "/siddur", "welcome": "to-sefaria"})

        self.assertEqual(response.url, "/siddur?welcome=to-sefaria")

    def test_welcome_param_appended_to_existing_query_string(self):
        self.client.force_login(self.user)
        response = self.client.get(
            self.url, {"nusach": "edot", "next": "/Siddur_Edot_HaMizrach?ven=english|x", "welcome": "to-sefaria"}
        )

        self.assertEqual(response.url, "/Siddur_Edot_HaMizrach?ven=english%7Cx&welcome=to-sefaria")
