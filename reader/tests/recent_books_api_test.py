"""
The "currently learning" server side: /api/profile/recent_books, the sync's first_place flag, the prompts setting
and the history page's login redirect.
"""

import json
from unittest import mock

from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory, TestCase

from reader.conftest import create_test_user, purge_test_profiles
from reader.views import base_props, get_recent_books_props
from sefaria.model.user_profile import UserHistorySet, UserLastPlaceSet, UserProfile
from sefaria.utils.util import epoch_time


class RecentBooksApiTest(TestCase):
    def setUp(self):
        self.user = create_test_user("recent-books")

    def tearDown(self):
        UserHistorySet({"uid": self.user.id}).delete(bulk_delete=True)
        UserLastPlaceSet({"uid": self.user.id}).delete(bulk_delete=True)
        purge_test_profiles(self.user)

    def read(self, ref, time_stamp, params="no_return=1"):
        self.client.force_login(self.user)
        hist = {"ref": ref, "versions": {}, "time_stamp": time_stamp}
        response = self.client.post(f"/api/profile/sync?{params}", {"user_history": json.dumps([hist])})
        return json.loads(response.content)

    def get(self, url):
        return json.loads(self.client.get(url).content)

    def homepage_request(self, user=None):
        """A request for the library's homepage carrying what base_props() reads."""
        request = RequestFactory().get("/texts")
        request.user = user or AnonymousUser()
        request.session = {}
        request.LANGUAGE_CODE = "en"
        request.interfaceLang = "english"
        request.contentLang = "english"
        request.active_module = "library"
        request.country_code = "us"
        request.diaspora = True
        request.user_agent = mock.MagicMock(is_mobile=False)
        request.translation_language_preference = None
        request.translation_language_preference_suggestion = None
        request.version_preferences_by_corpus = {}
        return request

    def test_logged_out_has_no_recent_books(self):
        self.assertEqual(self.get("/api/profile/recent_books"), {"items": [], "total": 0})

    def test_recent_books_at_their_last_place(self):
        now = epoch_time()
        self.read("Exodus 2:1", now - 60)
        self.read("Genesis 1:3", now)
        data = self.get("/api/profile/recent_books?limit=5")
        self.assertEqual(
            [(b["book"], b["ref"]) for b in data["items"]], [("Genesis", "Genesis 1:3"), ("Exodus", "Exodus 2:1")]
        )
        self.assertEqual(data["total"], 2)

    def test_recent_books_pages(self):
        now = epoch_time()
        self.read("Exodus 2:1", now - 60)
        self.read("Genesis 1:3", now)
        first = self.get("/api/profile/recent_books?limit=1")
        self.assertEqual(([b["book"] for b in first["items"]], first["total"]), (["Genesis"], 2))
        second = self.get("/api/profile/recent_books?limit=1&skip=1")
        self.assertEqual(([b["book"] for b in second["items"]], second["total"]), (["Exodus"], 2))

    def test_recent_books_needs_a_positive_limit_and_a_non_negative_integer_skip(self):
        self.client.force_login(self.user)
        self.assertIn("error", self.get("/api/profile/recent_books?limit=0"))
        self.assertIn("error", self.get("/api/profile/recent_books?skip=-1"))
        self.assertIn("error", self.get("/api/profile/recent_books?skip=some"))

    def test_recent_books_with_reading_history_off(self):
        self.read("Genesis 1:3", epoch_time())
        profile = UserProfile(id=self.user.id)
        profile.update({"settings": {"reading_history": False}})
        profile.save()
        self.assertEqual(self.get("/api/profile/recent_books"), {"items": [], "total": 0})

    def test_homepage_props_have_recent_books(self):
        self.read("Genesis 1:3", epoch_time())
        recent_books = get_recent_books_props(self.homepage_request(self.user))["recentBooks"]
        self.assertEqual((recent_books["limit"], recent_books["total"]), (3, 1))
        self.assertEqual([b["book"] for b in recent_books["items"]], ["Genesis"])

    def test_sync_reports_the_first_place(self):
        now = epoch_time()
        self.assertNotIn("first_place", self.read("Genesis 1:3", now - 120, params="no_return=1"))
        UserLastPlaceSet({"uid": self.user.id}).delete(bulk_delete=True)
        self.assertIs(self.read("Genesis 1:3", now - 60, params="no_return=1&first_place=1")["first_place"], True)
        self.assertIs(self.read("Exodus 2:1", now, params="no_return=1&first_place=1")["first_place"], False)

    def test_sync_reports_no_first_place_for_a_sidebar_read(self):
        self.client.force_login(self.user)
        hist = {"ref": "Genesis 1:3", "versions": {}, "time_stamp": epoch_time(), "secondary": True}
        response = self.client.post("/api/profile/sync?first_place=1", {"user_history": json.dumps([hist])})
        data = json.loads(response.content)
        self.assertIs(data["first_place"], False)
        self.assertIn("user_history", data)

    def test_prompts_setting_is_saved_and_rendered(self):
        self.client.force_login(self.user)
        self.assertEqual(base_props(self.homepage_request(self.user))["currently_learning_prompts"], {})
        for prompts in ({"welcomeShown": 1}, {"welcomeDone": True}):
            update = {"settings": {"currently_learning_prompts": prompts}}
            self.client.post("/api/profile", {"json": json.dumps(update)})
        props = base_props(self.homepage_request(self.user))
        self.assertEqual(props["currently_learning_prompts"], {"welcomeShown": 1, "welcomeDone": True})

    def test_logged_out_has_no_prompts_setting(self):
        self.assertEqual(base_props(self.homepage_request())["currently_learning_prompts"], {})
        self.assertEqual(get_recent_books_props(self.homepage_request()), {})

    def test_logged_out_history_page_asks_to_log_in(self):
        response = self.client.get("/history")
        self.assertEqual((response.status_code, response["Location"]), (302, "/login?next=/history"))
