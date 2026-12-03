"""
POST and DELETE /api/experiments/<slug>/vote, and the catalogue's voted, stats, new and trending order. Unmarked: mongomock.
"""

from datetime import timedelta
from unittest.mock import patch

from django.test import Client
from django.utils import timezone

from experiments import live, store
from experiments.models import Experiment, Status
from experiments.tests.helpers import make_experiment, set_experiments_switch
from experiments.tests.routes_test import RoutesTestBase, url
from sefaria.system.database import db


class PhaseTwoBase(RoutesTestBase):
    def setUp(self):
        super().setUp()
        for name in store.SLUG_COLLECTIONS:
            db[name].delete_many({})
            self.addCleanup(db[name].delete_many, {})

    def delete(self, client, path, csrf=True):
        headers = {"HTTP_X_CSRFTOKEN": "a" * 32} if csrf else {}
        return client.delete(path, **headers)

    def votes(self, slug="live_one"):
        return list(db[store.VOTES].find({"slug": slug}, {"_id": 0}))


class VoteTest(PhaseTwoBase):
    def enrolled_client(self, user=None, slug="live_one"):
        user = user or self.user
        store.record_entry(user.id, slug, timezone.now())
        return self.client_for(user)

    def test_vote_and_unvote(self):
        client = self.enrolled_client()
        res = self.post(client, url("live_one", "vote"))
        self.assertEqual((res.status_code, res.json()), (200, {"voted": True}))
        [row] = self.votes()
        self.assertEqual(row["uid"], self.user.id)
        self.assertIn("created", row)
        res = self.delete(client, url("live_one", "vote"))
        self.assertEqual((res.status_code, res.json()), (200, {"voted": False}))
        self.assertEqual(self.votes(), [])

    def test_voting_twice_keeps_one_row_and_the_first_created(self):
        client = self.enrolled_client()
        self.post(client, url("live_one", "vote"))
        first = self.votes()[0]["created"]
        res = self.post(client, url("live_one", "vote"))
        self.assertEqual((res.status_code, res.json()), (200, {"voted": True}))
        self.assertEqual(len(self.votes()), 1)
        self.assertEqual(self.votes()[0]["created"], first)

    def test_removing_a_missing_vote_is_fine(self):
        res = self.delete(self.enrolled_client(), url("live_one", "vote"))
        self.assertEqual((res.status_code, res.json()), (200, {"voted": False}))

    def test_unique_index_on_uid_and_slug(self):
        from sefaria.system import database

        specs = database.ensure_indices(dry_run=True)
        self.assertIn((store.VOTES, [[("uid", 1), ("slug", 1)]], {"unique": True}), specs)
        self.assertIn((store.VOTES, ["slug"], {}), specs)
        self.assertIn((store.DATA, [[("slug", 1), ("uid", 1), ("key", 1)]], {"unique": True}), specs)
        self.assertIn((store.STATS, ["slug"], {"unique": True}), specs)

    def test_votes_of_two_users_are_separate(self):
        self.post(self.enrolled_client(), url("live_one", "vote"))
        self.post(self.enrolled_client(self.staff), url("live_one", "vote"))
        self.assertEqual(len(self.votes()), 2)

    def test_not_enrolled_is_403(self):
        client = self.client_for(self.user)
        for res in (self.post(client, url("live_one", "vote")), self.delete(client, url("live_one", "vote"))):
            self.assertEqual((res.status_code, res.json()), (403, {"error": "not_enrolled"}))
        self.assertEqual(self.votes(), [])

    def test_signed_out_is_401_and_unknown_is_404(self):
        res = self.post(self.client_for(), url("live_one", "vote"))
        self.assertEqual((res.status_code, res.json()), (401, {"error": "signin_required"}))
        res = self.post(self.client_for(self.user), url("nope_none", "vote"))
        self.assertEqual((res.status_code, res.json()), (404, {"error": "unknown_experiment"}))

    def test_a_paused_experiment_or_the_switch_refuses_with_the_reason(self):
        client = self.enrolled_client()
        store.record_entry(self.user.id, "a_paused", timezone.now())
        res = self.post(client, url("a_paused", "vote"))
        self.assertEqual((res.status_code, res.json()), (403, {"error": "not_live"}))
        set_experiments_switch(True)
        res = self.post(client, url("live_one", "vote"))
        self.assertEqual((res.status_code, res.json()), (403, {"error": "experiments_off"}))
        self.assertEqual(self.votes(), [])

    def test_csrf_is_enforced(self):
        self.enrolled_client()
        res = self.post(self.client_for(self.user, csrf=False), url("live_one", "vote"), csrf=False)
        self.assertEqual(res.status_code, 403)
        self.assertEqual(self.votes(), [])

    def test_get_is_refused(self):
        self.assertEqual(self.enrolled_client().get(url("live_one", "vote")).status_code, 405)


class CatalogueStatsTest(PhaseTwoBase):
    def items(self, user=None):
        res = self.client_for(user).get("/api/experiments")
        self.assertEqual(res.status_code, 200)
        return res.json()["experiments"]

    def by_slug(self, user=None):
        return {i["slug"]: i for i in self.items(user)}

    def stats_row(self, slug, **fields):
        row = {
            "tried": 0,
            "came_back": 0,
            "votes": 0,
            "votes_14d": 0,
            "tried_14d": 0,
            "loved": None,
            "up": 0,
            "down": 0,
        }
        row.update(fields)
        store.write_stats(slug, {**row, "computed_at": timezone.now()})

    def test_voted_reflects_the_viewers_votes(self):
        make_experiment(slug="live_two", status=Status.LIVE)
        store.add_vote(self.user.id, "live_one", timezone.now())
        store.add_vote(self.staff.id, "live_two", timezone.now())
        items = self.by_slug(self.user)
        self.assertTrue(items["live_one"]["voted"])
        self.assertFalse(items["live_two"]["voted"])

    def test_voted_one_query_and_none_signed_out(self):
        with patch.object(store, "voted_slugs", return_value={"live_one"}) as lookup:
            self.assertTrue(self.by_slug(self.user)["live_one"]["voted"])
        lookup.assert_called_once()
        with patch.object(store, "voted_slugs") as lookup:
            self.assertFalse(self.by_slug()["live_one"]["voted"])
        lookup.assert_not_called()

    def test_no_stats_row_is_null(self):
        self.assertIsNone(self.by_slug()["live_one"]["stats"])

    def test_counts_below_ten_are_null_and_up_down_are_staff_only(self):
        self.stats_row("live_one", tried=40, came_back=9, votes=10, votes_14d=3, tried_14d=25, loved=0.12, up=2, down=1)
        public = self.by_slug(self.user)["live_one"]["stats"]
        self.assertEqual(
            public, {"tried": 40, "came_back": None, "votes": 10, "votes_14d": None, "tried_14d": 25, "loved": 0.12}
        )
        self.assertEqual(self.by_slug()["live_one"]["stats"], public)
        staff = self.by_slug(self.staff)["live_one"]["stats"]
        self.assertEqual(staff, {**public, "up": 2, "down": 1})

    def test_trending_order_uses_the_real_counts(self):
        now = timezone.now()
        Experiment.objects.filter(slug="live_one").update(live_at=now - timedelta(days=30))
        make_experiment(slug="many_votes", status=Status.LIVE, live_at=now - timedelta(days=40))
        make_experiment(slug="tie_more_tried", status=Status.LIVE, live_at=now - timedelta(days=50))
        make_experiment(slug="newest_no_stats", status=Status.LIVE, live_at=now - timedelta(days=1))
        make_experiment(slug="older_no_stats", status=Status.LIVE, live_at=now - timedelta(days=60))
        make_experiment(slug="undated", status=Status.LIVE)
        live.clear()
        # votes_14d below 10 is hidden in the response, but still orders
        self.stats_row("many_votes", votes_14d=5, tried_14d=1)
        self.stats_row("tie_more_tried", votes_14d=2, tried_14d=8)
        self.stats_row("live_one", votes_14d=2, tried_14d=3)
        slugs = [i["slug"] for i in self.items()]
        self.assertEqual(
            slugs, ["many_votes", "tie_more_tried", "live_one", "newest_no_stats", "older_no_stats", "undated"]
        )

    def test_new_is_live_at_within_14_days(self):
        now = timezone.now()
        Experiment.objects.filter(slug="live_one").update(live_at=now - timedelta(days=13))
        make_experiment(slug="old_one", status=Status.LIVE, live_at=now - timedelta(days=15))
        make_experiment(slug="no_date", status=Status.LIVE)
        live.clear()
        items = self.by_slug()
        self.assertTrue(items["live_one"]["new"])
        self.assertFalse(items["old_one"]["new"])
        self.assertFalse(items["no_date"]["new"])

    def test_a_mongo_failure_leaves_stats_null(self):
        from pymongo.errors import ServerSelectionTimeoutError

        self.stats_row("live_one", tried=40)
        with patch.object(store, "stats_rows", side_effect=ServerSelectionTimeoutError("down")):
            items = self.by_slug(self.user)
        self.assertIsNone(items["live_one"]["stats"])

    def test_signed_out_still_public_cacheable(self):
        res = Client().get("/api/experiments")
        self.assertEqual(res["Cache-Control"], "public, max-age=60")

    def test_one_readers_enrolment_and_vote_reach_only_that_reader(self):
        # the only response a shared cache may keep is the signed-out list, and it carries nobody's state
        store.record_entry(self.user.id, "live_one", timezone.now())
        store.add_vote(self.user.id, "live_one", timezone.now())
        mine = self.client_for(self.user).get("/api/experiments")
        theirs = self.client_for(self.staff).get("/api/experiments")
        anon = Client().get("/api/experiments")
        row = {i["slug"]: i for i in mine.json()["experiments"]}["live_one"]
        self.assertEqual((row["enrolled"], row["voted"]), (True, True))
        self.assertEqual(mine["Cache-Control"], "private, no-store")
        for res in (theirs, anon):
            self.assertTrue(all(not i["enrolled"] and not i["voted"] for i in res.json()["experiments"]))
            self.assertIn("Cookie", res["Vary"])
        self.assertEqual(theirs["Cache-Control"], "private, no-store")
        self.assertEqual(anon["Cache-Control"], "public, max-age=60")
