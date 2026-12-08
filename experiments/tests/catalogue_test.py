"""
GET /api/experiments: who sees what, ?slug= for a try-link, the disabled flag, and the cache headers.
"""

from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.utils import timezone

from experiments import live
from experiments.models import Experiment, Status
from experiments.tests.helpers import make_experiment, set_experiments_switch

URL = "/api/experiments"


class CatalogueTest(TestCase):
    def setUp(self):
        live.clear()
        self.addCleanup(live.clear)
        Experiment.objects.all().delete()  # the seeded sample draft; each test makes its own rows
        set_experiments_switch(False)
        now = timezone.now()
        make_experiment(slug="live_old", status=Status.LIVE, live_at=now - timedelta(days=10))
        make_experiment(slug="live_new", status=Status.LIVE, live_at=now - timedelta(days=1), start_path="/Genesis.1")
        make_experiment(slug="live_undated", status=Status.LIVE)
        make_experiment(slug="a_draft", status=Status.DRAFT)
        make_experiment(slug="a_paused", status=Status.PAUSED)
        self.staff = User.objects.create_user(
            username="staff@test.com", email="staff@test.com", password="pw", is_staff=True
        )
        self.user = User.objects.create_user(username="user@test.com", email="user@test.com", password="pw")
        reader_off = patch("sefaria.helper.reader_choice.next_disabled", return_value=False)
        self.reader_off = reader_off.start()
        self.addCleanup(reader_off.stop)

    def get(self, as_user=None, **params):
        client = Client()
        if as_user is not None:
            client.force_login(as_user)
        res = client.get(URL, params)
        self.assertEqual(res.status_code, 200)
        return res

    def slugs(self, res):
        return [item["slug"] for item in res.json()["experiments"]]

    def test_signed_out_sees_live_only_newest_first(self):
        res = self.get()
        self.assertEqual(self.slugs(res), ["live_new", "live_old", "live_undated"])
        self.assertFalse(res.json()["disabled"])

    def test_item_shape(self):
        item = next(i for i in self.get().json()["experiments"] if i["slug"] == "live_new")
        self.assertEqual(item["title"], {"en": "Test", "he": "ניסוי"})
        self.assertEqual(item["pitch"], {"en": "Pitch", "he": "תקציר"})
        self.assertEqual(item["description"], {"en": "Description", "he": "תיאור"})
        self.assertEqual(item["data_notice"], {"en": "", "he": ""})
        self.assertEqual(item["owner"], {"name": "Labs"})
        self.assertNotIn("labs@example.org", str(item))
        self.assertEqual(item["start_path"], "/Genesis.1")
        self.assertIsNone(item["image_url"])
        self.assertIsNone(item["ends_at"])
        self.assertIsNotNone(item["live_at"])
        self.assertEqual(item["kind"], "builtin")
        self.assertEqual(item["status"], "live")
        self.assertTrue(item["listed"])
        self.assertTrue(item["can_enter"])
        self.assertIsNone(item["reason"])
        self.assertFalse(item["enrolled"])
        self.assertFalse(item["voted"])
        self.assertIsNone(item["stats"])
        self.assertFalse(item["requires_signin"])
        self.assertFalse(item["stores_data"])

    def test_draft_hidden_from_non_staff_and_shown_to_staff(self):
        self.assertNotIn("a_draft", self.slugs(self.get(self.user)))
        staff = self.get(self.staff).json()["experiments"]
        draft = next(i for i in staff if i["slug"] == "a_draft")
        self.assertTrue(draft["can_enter"])
        self.assertNotIn("a_paused", [i["slug"] for i in staff])

    def test_slug_param_for_a_draft_is_like_an_unknown_slug_for_non_staff(self):
        for viewer in (None, self.user):
            self.assertEqual(self.get(viewer, slug="a_draft").content, self.get(viewer, slug="nope_none").content)
            self.assertNotIn("a_draft", self.slugs(self.get(viewer, slug="a_draft")))

    def test_slug_param_for_a_paused_one_says_why_and_nothing_else(self):
        for viewer in (None, self.user):
            items = self.get(viewer, slug="a_paused").json()["experiments"]
            paused = next(i for i in items if i["slug"] == "a_paused")
            self.assertEqual(
                paused,
                {
                    "slug": "a_paused",
                    "listed": False,
                    "can_enter": False,
                    "reason": "not_live",
                    "enrolled": False,
                    "voted": False,
                },
            )

    def test_slug_param_for_paused_unknown_and_malformed(self):
        items = self.get(self.staff, slug="a_paused").json()["experiments"]
        paused = next(i for i in items if i["slug"] == "a_paused")
        self.assertEqual((paused["can_enter"], paused["reason"], paused["listed"]), (False, "not_live", False))
        self.assertEqual(self.slugs(self.get(slug="nope_none")), ["live_new", "live_old", "live_undated"])
        self.assertEqual(self.slugs(self.get(slug="../Bad")), ["live_new", "live_old", "live_undated"])

    def test_slug_param_for_a_listed_one_is_not_duplicated(self):
        self.assertEqual(self.slugs(self.get(slug="live_new")).count("live_new"), 1)

    def test_signin_reason_for_signed_out(self):
        make_experiment(slug="saves", status=Status.LIVE, requires_signin=True, stores_data=True)
        anon = next(i for i in self.get().json()["experiments"] if i["slug"] == "saves")
        self.assertEqual((anon["can_enter"], anon["reason"]), (False, "signin"))
        signed_in = next(i for i in self.get(self.user).json()["experiments"] if i["slug"] == "saves")
        self.assertEqual((signed_in["can_enter"], signed_in["reason"]), (True, None))

    def test_disabled_by_the_experiments_switch(self):
        set_experiments_switch(True)
        body = self.get().json()
        self.assertTrue(body["disabled"])
        self.assertTrue(all(i["reason"] == "experiments_off" and not i["can_enter"] for i in body["experiments"]))

    def test_disabled_by_the_reader_switch(self):
        self.reader_off.return_value = True
        body = self.get(self.staff).json()
        self.assertTrue(body["disabled"])
        self.assertTrue(all(i["reason"] == "reader_off" for i in body["experiments"]))

    def test_cache_headers(self):
        anon = self.get()
        self.assertEqual(anon["Cache-Control"], "public, max-age=60")
        self.assertIn("Cookie", anon["Vary"])
        signed_in = self.get(self.user)
        self.assertEqual(signed_in["Cache-Control"], "private, no-store")
        self.assertIn("Cookie", signed_in["Vary"])
        # the active experiment's check (?slug=) is never answered from a shared cache
        self.assertEqual(self.get(slug="live_new")["Cache-Control"], "no-store")
        self.assertEqual(self.get(self.user, slug="live_new")["Cache-Control"], "private, no-store")

    def test_post_is_refused(self):
        self.assertEqual(Client().post(URL).status_code, 405)
