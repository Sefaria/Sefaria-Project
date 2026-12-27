"""My Siddur's data for Reader Next, /api/siddur/choice (reader/views.py, siddur_choice_api)."""

from django.test import TestCase

from reader.conftest import create_test_user, purge_test_profiles
from sefaria.helper import siddur as siddur_helper
from sefaria.model.user_profile import UserProfile


class SiddurChoiceApiTest(TestCase):
    databases = "__all__"
    url = "/api/siddur/choice"

    def setUp(self):
        self.user = create_test_user("siddur-choice-api")
        purge_test_profiles(self.user)
        UserProfile(id=self.user.id)

    def tearDown(self):
        purge_test_profiles(self.user)

    def save_choice(self, siddur_id):
        profile = UserProfile(id=self.user.id)
        profile.settings["siddur"] = siddur_id
        profile.save()

    def test_sends_the_siddurim_offered_as_base_props_does(self):
        answer = self.client.get(self.url).json()

        self.assertEqual(answer["siddurBooks"], siddur_helper.siddur_books_prop())
        self.assertIsNone(answer["siddurId"])

    def test_logged_out_the_choice_is_the_visit_cookies(self):
        self.client.cookies["siddur_choice"] = "chabad-weekday"

        self.assertEqual(self.client.get(self.url).json()["siddurId"], "chabad-weekday")

    def test_a_cookie_that_names_no_siddur_is_no_choice(self):
        for value in ("Siddur Sefard", "no-such-siddur", ""):
            with self.subTest(value=value):
                self.client.cookies["siddur_choice"] = value

                self.assertIsNone(self.client.get(self.url).json()["siddurId"])

    def test_logged_in_the_choice_is_the_profiles(self):
        self.save_choice("sefard-standard")
        self.client.force_login(self.user)

        self.assertEqual(self.client.get(self.url).json()["siddurId"], "sefard-standard")

    def test_logged_in_the_visit_cookie_is_not_a_saved_choice(self):
        self.client.force_login(self.user)
        self.client.cookies["siddur_choice"] = "chabad-weekday"

        self.assertIsNone(self.client.get(self.url).json()["siddurId"])

    def test_logged_in_a_saved_value_that_names_no_siddur_is_no_choice(self):
        self.save_choice("Siddur Sefard")
        self.client.force_login(self.user)

        self.assertIsNone(self.client.get(self.url).json()["siddurId"])

    def test_is_never_kept_by_a_shared_cache(self):
        self.assertEqual(self.client.get(self.url)["Cache-Control"], "private, no-store")
