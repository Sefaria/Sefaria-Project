"""Siddur personalization: remembering the reader's choice, a siddur's id (profile setting, cookie, base props)."""

import json

import pytest
from django.test import SimpleTestCase, TestCase

from reader.conftest import create_test_user, page_props, purge_test_profiles
from sefaria.helper import siddur as siddur_helper
from sefaria.model.user_profile import UserProfile
from sefaria.system.database import db

SEFARD = "sefard-standard"
SEFARD_LINEAR = "sefard-shabbat-linear"
CHABAD = "chabad-weekday"
EDOT = "edot-hamizrach"
KOREN = "ashkenaz-koren"


class ValidChoiceTest(SimpleTestCase):
    def test_the_id_of_an_offered_siddur_is_valid(self):
        for title, entry in siddur_helper.SIDDUR_BOOKS.items():
            with self.subTest(title=title):
                self.assertTrue(siddur_helper.valid_choice(entry["id"]))

    def test_anything_else_is_not(self):
        for value in ("Siddur Sefard", "sefard", "Sefard-Standard", "", None, 3, ["sefard-standard"], {}):
            with self.subTest(value=value):
                self.assertFalse(siddur_helper.valid_choice(value))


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
            "Siddur Sefard",
            "no-such-siddur",
            {"id": "sefard-standard"},
            3,
            ["sefard-standard"],
        ):
            with self.subTest(bad=bad):
                self.post_profile({"settings": {"siddur": bad, "interface_language": "hebrew"}})

                self.assertEqual(self.stored_choice(), EDOT)
                self.assertEqual(self.stored_settings().get("interface_language"), "hebrew")

    def test_a_new_choice_replaces_one_in_the_shape_before_ids(self):
        # {nusach, book}, which test accounts on a cauldron may still hold: settings are deep-merged.
        self.store_choice({"nusach": "sefard", "book": "Siddur Sefard"})
        self.post_profile({"settings": {"siddur": CHABAD}})

        self.assertEqual(self.stored_choice(), CHABAD)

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
        self.sync_settings({"siddur": "Siddur Edot HaMizrach"})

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
        stored = {"siddur": CHABAD, "interface_language": "english"}
        posted = {"interface_language": "hebrew"}
        siddur_helper.clean_settings_update(posted)
        stored.update(posted)

        self.assertEqual(stored["siddur"], CHABAD)

    def test_valid_kept_invalid_dropped_empty_clears(self):
        valid = {"siddur": SEFARD_LINEAR}
        invalid = {"siddur": "Siddur Sefard"}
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
        return self.props()["siddurId"]

    def set_cookie(self, siddur_id):
        self.client.cookies["siddur_choice"] = siddur_id

    def test_siddur_books_are_always_sent(self):
        books = self.props()["siddurBooks"]

        self.assertEqual([n["key"] for n in books["nusachim"]], ["ashkenaz", "sefard", "edot", "chabad"])
        self.assertEqual(books, json.loads(json.dumps(siddur_helper.siddur_books_prop())))

    def test_anonymous_without_a_cookie_gets_none(self):
        self.assertIsNone(self.choice())

    def test_anonymous_valid_cookie_is_sent(self):
        self.set_cookie(KOREN)

        self.assertEqual(self.choice(), KOREN)

    def test_anonymous_bad_cookie_is_ignored(self):
        for bad in ("<script>", "Siddur Sefard", "", "no-such-siddur"):
            with self.subTest(bad=bad):
                self.set_cookie(bad)

                self.assertIsNone(self.choice())

    def test_profile_wins_over_the_cookie(self):
        self.store_choice(CHABAD)
        self.client.force_login(self.user)
        self.set_cookie(SEFARD)

        self.assertEqual(self.choice(), CHABAD)

    def test_logged_in_without_saved_choice_ignores_the_cookie(self):
        self.client.force_login(self.user)
        self.set_cookie(SEFARD)

        self.assertIsNone(self.choice())

    def test_bad_profile_value_is_ignored(self):
        # The last is the shape before ids, which test accounts on a cauldron may still hold.
        for bad in ("Siddur Sefard", 3, ["sefard-standard"], {"nusach": "sefard", "book": "Siddur Sefard"}):
            with self.subTest(bad=bad):
                self.store_choice(bad)
                self.client.force_login(self.user)

                self.assertIsNone(self.choice())
