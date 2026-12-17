"""Siddur personalization: remembering the reader's choice, a nusach and a siddur (profile setting, cookies, base props)."""

import json

import pytest
from django.test import SimpleTestCase, TestCase

from reader.conftest import create_test_user, page_props, purge_test_profiles
from sefaria.helper import siddur as siddur_helper
from sefaria.model.user_profile import UserProfile
from sefaria.system.database import db

SEFARD = {"nusach": "sefard", "book": "Siddur Sefard"}
SEFARD_LINEAR = {"nusach": "sefard", "book": "Shabbat Siddur Sefard Linear"}
CHABAD = {"nusach": "chabad", "book": "Weekday Siddur Chabad"}
EDOT = {"nusach": "edot", "book": "Siddur Edot HaMizrach"}
KOREN = {"nusach": "ashkenaz", "book": "The Koren Shalem Siddur; Ashkenaz"}


class ValidChoiceTest(SimpleTestCase):
    def test_a_book_listed_under_its_nusach_is_valid(self):
        for title, entry in siddur_helper.SIDDUR_BOOKS.items():
            with self.subTest(title=title):
                self.assertTrue(siddur_helper.valid_choice(entry["nusach"], title))

    def test_anything_else_is_not(self):
        for nusach, book in (
            ("ashkenaz", "Siddur Sefard"),  # a real book under another nusach
            ("sefard", "Rabbi Sacks on Siddur"),  # in the category, not offered
            ("sfard", "Siddur Sefard"),
            ("Sefard", "Siddur Sefard"),
            ("sefard", "siddur sefard"),
            ("sefard", None),
            (None, "Siddur Sefard"),
            ("sefard", ["Siddur Sefard"]),
            (3, 4),
        ):
            with self.subTest(nusach=nusach, book=book):
                self.assertFalse(siddur_helper.valid_choice(nusach, book))


class SiddurUserTestCase(TestCase):
    databases = "__all__"

    def setUp(self):
        self.user = create_test_user("siddur")
        purge_test_profiles(self.user)
        UserProfile(id=self.user.id)

    def tearDown(self):
        purge_test_profiles(self.user)

    def stored_settings(self):
        return (db.profiles.find_one({"id": self.user.id}) or {}).get("settings", {})

    def stored_choice(self):
        return self.stored_settings().get("siddur", "<absent>")

    def store_choice(self, siddur):
        # Any value, valid or not, as an older client or a hand edit might have left it.
        profile = UserProfile(id=self.user.id)
        profile.settings["siddur"] = siddur
        profile.save()

    def post_profile(self, payload):
        self.client.force_login(self.user)
        return self.client.post("/api/profile", {"json": json.dumps(payload)})


class ProfileApiTest(SiddurUserTestCase):
    def test_valid_choice_is_saved(self):
        self.post_profile({"settings": {"siddur": CHABAD}})

        self.assertEqual(self.stored_choice(), CHABAD)

    def test_a_new_choice_replaces_the_old(self):
        self.store_choice(SEFARD)
        self.post_profile({"settings": {"siddur": KOREN}})

        self.assertEqual(self.stored_choice(), KOREN)

    def test_invalid_choice_is_dropped_and_the_rest_is_saved(self):
        self.store_choice(EDOT)
        for bad in (
            {"nusach": "sfard", "book": "Siddur Sefard"},
            {"nusach": "ashkenaz", "book": "Siddur Sefard"},
            {"nusach": "sefard"},
            {"book": "Siddur Sefard"},
            "sefard",
            3,
            ["sefard"],
        ):
            with self.subTest(bad=bad):
                self.post_profile({"settings": {"siddur": bad, "interface_language": "hebrew"}})

                self.assertEqual(self.stored_choice(), EDOT)
                self.assertEqual(self.stored_settings().get("interface_language"), "hebrew")

    def test_extra_keys_under_siddur_are_not_stored(self):
        self.post_profile({"settings": {"siddur": {**SEFARD, "other": "x"}}})

        self.assertEqual(self.stored_choice(), SEFARD)

    def test_explicit_empty_value_removes_the_saved_choice(self):
        for empty in ("", None, {}):
            with self.subTest(empty=empty):
                self.store_choice(SEFARD)
                self.post_profile({"settings": {"siddur": empty}})

                self.assertNotIn("siddur", self.stored_settings())

    def test_update_without_siddur_leaves_it_alone(self):
        self.store_choice(KOREN)
        self.post_profile({"settings": {"interface_language": "hebrew"}})

        self.assertEqual(self.stored_choice(), KOREN)

    def test_new_profile_has_no_siddur_default(self):
        self.assertNotIn("siddur", self.stored_settings())


class ProfileSyncApiTest(SiddurUserTestCase):
    url = "/api/profile/sync"

    def sync_settings(self, settings, time_stamp=1):
        self.client.force_login(self.user)
        return self.client.post(self.url, {"settings": json.dumps({**settings, "time_stamp": time_stamp})})

    @pytest.mark.needs_corpus  # hint="uid_1_server_time_stamp_1" (reader/views.py profile_sync) is ignored by mongomock
    def test_sync_without_siddur_leaves_it_alone(self):
        self.store_choice(SEFARD)
        self.sync_settings({"interface_language": "hebrew"})

        self.assertEqual(self.stored_choice(), SEFARD)

    @pytest.mark.needs_corpus  # hint is ignored by mongomock
    def test_sync_drops_an_invalid_choice(self):
        self.store_choice(SEFARD)
        self.sync_settings({"siddur": {"nusach": "edot", "book": "Siddur Sefard"}})

        self.assertEqual(self.stored_choice(), SEFARD)

    @pytest.mark.needs_corpus  # hint is ignored by mongomock
    def test_sync_saves_a_valid_choice(self):
        self.sync_settings({"siddur": EDOT})

        self.assertEqual(self.stored_choice(), EDOT)

    @pytest.mark.needs_corpus  # hint is ignored by mongomock
    def test_sync_empty_value_removes_the_saved_choice(self):
        self.store_choice(SEFARD)
        self.sync_settings({"siddur": None})

        self.assertNotIn("siddur", self.stored_settings())


class CleanSettingsUpdateTest(SimpleTestCase):
    """The validation both public endpoints share, read without a database."""

    def test_update_without_siddur_is_untouched(self):
        update = {"interface_language": "hebrew"}

        self.assertIsNone(siddur_helper.clean_settings_update(update))
        self.assertEqual(update, {"interface_language": "hebrew"})

    def test_sync_style_shallow_merge_keeps_the_saved_value(self):
        # profile_sync_api shallow-merges the posted settings into the stored ones; a client that
        # has never heard of `siddur` sends no such key, so the stored value survives the merge.
        stored = {"siddur": dict(CHABAD), "interface_language": "english"}
        posted = {"interface_language": "hebrew"}
        siddur_helper.clean_settings_update(posted)
        stored.update(posted)

        self.assertEqual(stored["siddur"], CHABAD)

    def test_valid_kept_invalid_dropped_empty_clears(self):
        valid = {"siddur": dict(SEFARD_LINEAR)}
        invalid = {"siddur": {"nusach": "edot", "book": "Siddur Sefard"}}
        empty = {"siddur": ""}

        self.assertIsNone(siddur_helper.clean_settings_update(valid))
        self.assertEqual(valid, {"siddur": SEFARD_LINEAR})
        self.assertIsNone(siddur_helper.clean_settings_update(invalid))
        self.assertEqual(invalid, {})
        self.assertIs(siddur_helper.clean_settings_update(empty), siddur_helper.CLEAR)
        self.assertEqual(empty, {})


class BasePropsTest(SiddurUserTestCase):
    url = "/texts"

    def props(self):
        return page_props(self.client.get(self.url).content.decode("utf-8"))

    def choice(self):
        props = self.props()
        return props["siddurNusach"], props["siddurBook"]

    def set_cookies(self, nusach, book):
        self.client.cookies["siddur_nusach"] = nusach
        self.client.cookies["siddur_book"] = book

    def test_siddur_books_are_always_sent(self):
        books = self.props()["siddurBooks"]

        self.assertEqual([n["key"] for n in books["nusachim"]], ["ashkenaz", "sefard", "edot", "chabad"])
        self.assertEqual(books, json.loads(json.dumps(siddur_helper.siddur_books_prop())))

    def test_anonymous_without_cookies_gets_none(self):
        self.assertEqual(self.choice(), (None, None))

    def test_anonymous_valid_cookies_are_sent(self):
        self.set_cookies("sefard", "Weekday Siddur Sefard Linear")

        self.assertEqual(self.choice(), ("sefard", "Weekday Siddur Sefard Linear"))

    def test_anonymous_koren_cookie_with_semicolon_is_read(self):
        # Set by the client's $.cookie, which percent-encodes the semicolon.
        self.set_cookies("ashkenaz", "The%20Koren%20Shalem%20Siddur%3B%20Ashkenaz")

        self.assertEqual(self.choice(), ("ashkenaz", "The Koren Shalem Siddur; Ashkenaz"))

    def test_anonymous_bad_cookies_are_ignored(self):
        for nusach, book in (
            ("<script>", "Siddur Sefard"),
            ("ashkenaz", "Siddur Sefard"),
            ("sefard", ""),
            ("sefard", "No Such Siddur"),
        ):
            with self.subTest(nusach=nusach, book=book):
                self.set_cookies(nusach, book)

                self.assertEqual(self.choice(), (None, None))

    def test_profile_wins_over_cookies(self):
        self.store_choice(CHABAD)
        self.client.force_login(self.user)
        self.set_cookies("sefard", "Siddur Sefard")

        self.assertEqual(self.choice(), ("chabad", "Weekday Siddur Chabad"))

    def test_logged_in_without_saved_choice_ignores_cookies(self):
        self.client.force_login(self.user)
        self.set_cookies("sefard", "Siddur Sefard")

        self.assertEqual(self.choice(), (None, None))

    def test_bad_profile_value_is_ignored(self):
        for bad in ({"nusach": "sfard", "book": "Siddur Sefard"}, {"nusach": "sefard"}, "sefard"):
            with self.subTest(bad=bad):
                self.store_choice(bad)
                self.client.force_login(self.user)

                self.assertEqual(self.choice(), (None, None))
