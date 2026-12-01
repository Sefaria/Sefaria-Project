"""Siddur personalization: remembering the reader's nusach (profile setting, cookie, base props)."""

import json
from unittest import mock

import pytest
from django.test import SimpleTestCase, TestCase

from reader.conftest import create_test_user, page_props, purge_test_profiles
from remote_config.keys import CLIENT_REMOTE_CONFIG_JSON
from sefaria.helper import siddur as siddur_helper
from sefaria.model.user_profile import UserProfile
from sefaria.system.database import db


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

    def stored_nusach(self):
        return self.stored_settings().get("siddur", {}).get("nusach", "<absent>")

    def store_nusach(self, nusach):
        db.profiles.update_one({"id": self.user.id}, {"$set": {"settings.siddur": {"nusach": nusach}}})

    def post_profile(self, payload):
        self.client.force_login(self.user)
        return self.client.post("/api/profile", {"json": json.dumps(payload)})


class ProfileApiTest(SiddurUserTestCase):
    def test_valid_nusach_is_saved(self):
        self.post_profile({"settings": {"siddur": {"nusach": "chabad"}}})

        self.assertEqual(self.stored_nusach(), "chabad")

    def test_invalid_nusach_is_dropped_and_the_rest_is_saved(self):
        self.store_nusach("edot")
        for bad in ("sfard", "ASHKENAZ", 3, ["sefard"], {"x": 1}):
            with self.subTest(bad=bad):
                self.post_profile({"settings": {"siddur": {"nusach": bad}, "interface_language": "hebrew"}})

                self.assertEqual(self.stored_nusach(), "edot")
                self.assertEqual(self.stored_settings().get("interface_language"), "hebrew")

    def test_non_dict_siddur_value_is_dropped(self):
        self.store_nusach("edot")
        self.post_profile({"settings": {"siddur": "sefard"}})

        self.assertEqual(self.stored_nusach(), "edot")

    def test_extra_keys_under_siddur_are_not_stored(self):
        self.post_profile({"settings": {"siddur": {"nusach": "sefard", "other": "x"}}})

        self.assertEqual(self.stored_settings().get("siddur"), {"nusach": "sefard"})

    def test_explicit_empty_value_removes_the_saved_nusach(self):
        for empty in ("", None):
            with self.subTest(empty=empty):
                self.store_nusach("sefard")
                self.post_profile({"settings": {"siddur": {"nusach": empty}}})

                self.assertNotIn("siddur", self.stored_settings())

    def test_update_without_siddur_leaves_it_alone(self):
        self.store_nusach("ashkenaz")
        self.post_profile({"settings": {"interface_language": "hebrew"}})

        self.assertEqual(self.stored_nusach(), "ashkenaz")

    def test_new_profile_has_no_siddur_default(self):
        self.assertNotIn("siddur", self.stored_settings())


class ProfileSyncApiTest(SiddurUserTestCase):
    url = "/api/profile/sync"

    def sync_settings(self, settings, time_stamp=1):
        self.client.force_login(self.user)
        return self.client.post(self.url, {"settings": json.dumps({**settings, "time_stamp": time_stamp})})

    @pytest.mark.needs_corpus  # hint="uid_1_server_time_stamp_1" (reader/views.py profile_sync) is ignored by mongomock
    def test_sync_without_siddur_leaves_it_alone(self):
        self.store_nusach("sefard")
        self.sync_settings({"interface_language": "hebrew"})

        self.assertEqual(self.stored_nusach(), "sefard")

    @pytest.mark.needs_corpus  # hint is ignored by mongomock
    def test_sync_drops_an_invalid_nusach(self):
        self.store_nusach("sefard")
        self.sync_settings({"siddur": {"nusach": "sfard"}})

        self.assertEqual(self.stored_nusach(), "sefard")

    @pytest.mark.needs_corpus  # hint is ignored by mongomock
    def test_sync_saves_a_valid_nusach(self):
        self.sync_settings({"siddur": {"nusach": "edot"}})

        self.assertEqual(self.stored_nusach(), "edot")


class CleanSettingsUpdateTest(SimpleTestCase):
    """The validation both public endpoints share, read without a database."""

    def test_update_without_siddur_is_untouched(self):
        update = {"interface_language": "hebrew"}

        self.assertIsNone(siddur_helper.clean_settings_update(update))
        self.assertEqual(update, {"interface_language": "hebrew"})

    def test_sync_style_shallow_merge_keeps_the_saved_value(self):
        # profile_sync_api shallow-merges the posted settings into the stored ones; a client that
        # has never heard of `siddur` sends no such key, so the stored value survives the merge.
        stored = {"siddur": {"nusach": "chabad"}, "interface_language": "english"}
        posted = {"interface_language": "hebrew"}
        siddur_helper.clean_settings_update(posted)
        stored.update(posted)

        self.assertEqual(stored["siddur"], {"nusach": "chabad"})

    def test_valid_kept_invalid_dropped_empty_clears(self):
        valid = {"siddur": {"nusach": "edot"}}
        invalid = {"siddur": {"nusach": "nope"}}
        empty = {"siddur": {"nusach": ""}}

        self.assertIsNone(siddur_helper.clean_settings_update(valid))
        self.assertEqual(valid, {"siddur": {"nusach": "edot"}})
        self.assertIsNone(siddur_helper.clean_settings_update(invalid))
        self.assertEqual(invalid, {})
        self.assertIs(siddur_helper.clean_settings_update(empty), siddur_helper.CLEAR)
        self.assertEqual(empty, {})


class BasePropsTest(SiddurUserTestCase):
    url = "/texts"

    def props(self):
        return page_props(self.client.get(self.url).content.decode("utf-8"))

    def test_anonymous_without_cookie_gets_none(self):
        self.assertIsNone(self.props()["siddurNusach"])

    def test_anonymous_valid_cookie_is_sent(self):
        self.client.cookies["siddur_nusach"] = "sefard"

        self.assertEqual(self.props()["siddurNusach"], "sefard")

    def test_anonymous_bad_cookie_is_ignored(self):
        self.client.cookies["siddur_nusach"] = "<script>"

        self.assertIsNone(self.props()["siddurNusach"])

    def test_profile_wins_over_cookie(self):
        self.store_nusach("chabad")
        self.client.force_login(self.user)
        self.client.cookies["siddur_nusach"] = "sefard"

        self.assertEqual(self.props()["siddurNusach"], "chabad")

    def test_logged_in_without_saved_nusach_ignores_cookie(self):
        self.client.force_login(self.user)
        self.client.cookies["siddur_nusach"] = "sefard"

        self.assertIsNone(self.props()["siddurNusach"])

    def test_bad_profile_value_is_ignored(self):
        self.store_nusach("sfard")
        self.client.force_login(self.user)

        self.assertIsNone(self.props()["siddurNusach"])


class AccountSettingsPropsTest(SiddurUserTestCase):
    def account_props(self):
        self.client.force_login(self.user)
        return page_props(self.client.get("/settings/account").content.decode("utf-8"))["initialAccountSettings"]

    def test_saved_nusach_is_in_the_account_props(self):
        self.store_nusach("edot")

        self.assertEqual(self.account_props()["siddurNusach"], "edot")

    def test_no_saved_nusach_is_none(self):
        self.assertIsNone(self.account_props()["siddurNusach"])


class FlagTest(SimpleTestCase):
    """siddur_personalization is read from inside the client remote-config JSON; absent means off."""

    def flag(self, value):
        cache = mock.Mock()
        cache.get.side_effect = lambda key, default=None: value if key == CLIENT_REMOTE_CONFIG_JSON else default
        with mock.patch("sefaria.helper.siddur.remoteConfigCache", cache):
            return siddur_helper.is_enabled()

    def test_on_only_when_set_true(self):
        self.assertTrue(self.flag({"siddur_personalization": True}))
        self.assertFalse(self.flag({"siddur_personalization": False}))
        self.assertFalse(self.flag({}))
        self.assertFalse(self.flag(None))
        self.assertFalse(self.flag("not a dict"))
