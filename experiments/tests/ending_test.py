"""
The stats task (experiments/stats.py), purge and export (experiments/ending.py and the management commands), the daily purge,
and account deletion (sefaria.utils.user.delete_user_account). Unmarked: mongomock.
"""

import json
from datetime import timedelta
from io import StringIO
from unittest.mock import MagicMock, patch

import pytest
from django.contrib.auth.models import User
from django.core.management import CommandError, call_command
from django.test import TestCase
from django.utils import timezone

from experiments import ending, live, stats, store, tasks
from experiments.models import Experiment, Status
from experiments.tests.helpers import make_experiment
from sefaria.system.database import db


def day(now, days_ago):
    return (now - timedelta(days=days_ago)).date().isoformat()


class MongoBase(TestCase):
    def setUp(self):
        live.clear()
        self.addCleanup(live.clear)
        Experiment.objects.all().delete()
        for name in store.SLUG_COLLECTIONS:
            db[name].delete_many({})
            self.addCleanup(db[name].delete_many, {})
        self.now = timezone.now()

    def enrol(self, uid, slug, days):
        db[store.ENROLLMENTS].insert_one(
            {
                "uid": uid,
                "slug": slug,
                "first_entered": self.now,
                "last_entered": self.now,
                "days_entered": days,
                "exits": 0,
            }
        )

    def fill(self, slug, uids=(1, 2)):
        """One row of `slug` in every collection, per uid."""
        for uid in uids:
            store.record_entry(uid, slug, self.now)
            store.add_vote(uid, slug, self.now)
            store.add_feedback(slug, uid, 1, "hi", "", self.now)
            store.data_put(uid, slug, "k", '{"a":1}', self.now)
        store.write_stats(slug, {"tried": len(uids), "computed_at": self.now})

    def counts(self, slug):
        return {name: db[name].count_documents({"slug": slug}) for name in store.SLUG_COLLECTIONS}


def test_wilson_lower_bound_known_values():
    assert stats.wilson_lower_bound(50, 100) == pytest.approx(0.40383, abs=1e-4)
    assert stats.wilson_lower_bound(0, 0) is None
    assert stats.wilson_lower_bound(0, 20) == pytest.approx(0.0, abs=1e-12)
    assert stats.wilson_lower_bound(20, 20) == pytest.approx(0.83887, abs=1e-4)
    assert stats.wilson_lower_bound(30, 20) == stats.wilson_lower_bound(20, 20)  # votes capped at tried


class ComputeStatsTest(MongoBase):
    def test_the_numbers(self):
        make_experiment(slug="counted", status=Status.LIVE)
        now = self.now
        # 100 enrolments: 30 came back (two days); 12 entered within the last 14 days
        for uid in range(100):
            if uid < 30:
                days = [day(now, 40), day(now, 3 if uid < 12 else 20)]
            else:
                days = [day(now, 15)]
            self.enrol(uid, "counted", days)
        # 50 votes, 20 of them in the last 14 days
        for uid in range(50):
            db[store.VOTES].insert_one(
                {"uid": uid, "slug": "counted", "created": now - timedelta(days=2 if uid < 20 else 30)}
            )
        for rating in (1, 1, 1, -1, None):
            store.add_feedback("counted", 1, rating, "x", "", now)
        # another slug's rows are not counted
        self.enrol(500, "other", [day(now, 1)])
        db[store.VOTES].insert_one({"uid": 500, "slug": "other", "created": now})

        written = stats.compute_stats(now)

        row = db[store.STATS].find_one({"slug": "counted"}, {"_id": 0})
        expected = {
            "tried": 100,
            "came_back": 30,
            "votes": 50,
            "votes_14d": 20,
            "tried_14d": 12,
            "up": 3,
            "down": 1,
        }
        self.assertEqual({k: row[k] for k in expected}, expected)
        self.assertAlmostEqual(row["loved"], 0.40383, places=4)
        self.assertIn("computed_at", row)
        self.assertEqual(set(written), {"counted"})

    def test_loved_is_null_under_20_tried(self):
        make_experiment(slug="small", status=Status.LIVE)
        for uid in range(19):
            self.enrol(uid, "small", [day(self.now, 0)])
            store.add_vote(uid, "small", self.now)
        stats.compute_stats(self.now)
        row = db[store.STATS].find_one({"slug": "small"})
        self.assertEqual(row["tried"], 19)
        self.assertIsNone(row["loved"])

    def test_only_live_experiments_and_rewrites(self):
        make_experiment(slug="is_live", status=Status.LIVE)
        make_experiment(slug="is_paused", status=Status.PAUSED)
        make_experiment(slug="is_draft", status=Status.DRAFT)
        self.enrol(1, "is_live", [day(self.now, 0)])
        stats.compute_stats(self.now)
        self.enrol(2, "is_live", [day(self.now, 0)])
        stats.compute_stats(self.now)
        self.assertEqual(db[store.STATS].count_documents({}), 1)
        self.assertEqual(db[store.STATS].find_one({"slug": "is_live"})["tried"], 2)

    def test_the_task_and_the_command_run_it(self):
        make_experiment(slug="is_live", status=Status.LIVE)
        tasks.compute_stats.apply()
        self.assertEqual(db[store.STATS].count_documents({"slug": "is_live"}), 1)
        db[store.STATS].delete_many({})
        out = StringIO()
        call_command("compute_experiment_stats", stdout=out)
        self.assertIn("is_live: tried=0", out.getvalue())
        self.assertEqual(db[store.STATS].count_documents({"slug": "is_live"}), 1)

    def test_the_catalogue_shows_the_computed_numbers(self):
        make_experiment(slug="shown", status=Status.LIVE)
        for uid in range(25):
            self.enrol(uid, "shown", [day(self.now, 1)])
        for uid in range(12):
            store.add_vote(uid, "shown", self.now)
        stats.compute_stats()
        item = next(i for i in self.client.get("/api/experiments").json()["experiments"] if i["slug"] == "shown")
        self.assertEqual(item["stats"]["tried"], 25)
        self.assertEqual(item["stats"]["votes"], 12)
        self.assertIsNone(item["stats"]["came_back"])
        self.assertEqual(item["stats"]["loved_rank"], 1)
        self.assertNotIn("loved", item["stats"])
        self.assertNotIn("up", item["stats"])


class PurgeTest(MongoBase):
    def test_purge_removes_every_row_of_the_slug_and_no_other(self):
        make_experiment(slug="gone", status=Status.RETIRED)
        self.fill("gone")
        self.fill("kept")
        out = StringIO()
        call_command("purge_experiment", "gone", stdout=out)
        self.assertEqual(set(self.counts("gone").values()), {0})
        self.assertEqual(
            self.counts("kept"),
            {store.ENROLLMENTS: 2, store.VOTES: 2, store.FEEDBACK: 2, store.DATA: 2, store.STATS: 1},
        )
        text = out.getvalue()
        self.assertIn("experiment_enrollments: 2 deleted", text)
        self.assertIn("experiment_stats: 1 deleted", text)

    def test_graduated_is_purged(self):
        make_experiment(slug="grad", status=Status.GRADUATED)
        self.fill("grad")
        call_command("purge_experiment", "grad", stdout=StringIO())
        self.assertEqual(set(self.counts("grad").values()), {0})

    def test_refused_unless_retired_or_graduated_or_forced(self):
        make_experiment(slug="running", status=Status.LIVE)
        self.fill("running")
        with self.assertRaises(CommandError):
            call_command("purge_experiment", "running", stdout=StringIO())
        with self.assertRaises(CommandError):
            call_command("purge_experiment", "no_row", stdout=StringIO())
        self.assertEqual(self.counts("running")[store.ENROLLMENTS], 2)
        call_command("purge_experiment", "running", "--force", stdout=StringIO())
        self.assertEqual(set(self.counts("running").values()), {0})

    def test_a_malformed_slug_is_refused(self):
        with self.assertRaises(CommandError):
            call_command("purge_experiment", "Bad-Slug", "--force", stdout=StringIO())

    def test_daily_purge_takes_retired_ones_ended_over_30_days_ago(self):
        make_experiment(
            slug="long_gone",
            status=Status.RETIRED,
            live_at=self.now - timedelta(days=90),
            ends_at=self.now - timedelta(days=31),
        )
        make_experiment(
            slug="recent",
            status=Status.RETIRED,
            live_at=self.now - timedelta(days=90),
            ends_at=self.now - timedelta(days=29),
        )
        make_experiment(slug="undated", status=Status.RETIRED)  # save() gives it ends_at now: purged in 30 days
        make_experiment(
            slug="grad_old",
            status=Status.GRADUATED,
            live_at=self.now - timedelta(days=90),
            ends_at=self.now - timedelta(days=60),
        )
        for slug in ("long_gone", "recent", "undated", "grad_old"):
            self.fill(slug)
        tasks.purge_retired.apply()
        self.assertEqual(set(self.counts("long_gone").values()), {0})
        for slug in ("recent", "undated", "grad_old"):
            self.assertEqual(self.counts(slug)[store.ENROLLMENTS], 2, slug)

    def test_purge_retired_command(self):
        make_experiment(
            slug="long_gone",
            status=Status.RETIRED,
            live_at=self.now - timedelta(days=90),
            ends_at=self.now - timedelta(days=31),
        )
        self.fill("long_gone")
        out = StringIO()
        call_command("purge_retired_experiments", stdout=out)
        self.assertIn("long_gone:", out.getvalue())
        self.assertEqual(set(self.counts("long_gone").values()), {0})

    def test_retired_or_graduated_without_ends_at_gets_now(self):
        before = timezone.now()
        retired = make_experiment(slug="retired_now", status=Status.RETIRED)
        graduated = make_experiment(slug="grad_now", status=Status.GRADUATED)
        live_one = make_experiment(slug="still_live", status=Status.LIVE)
        self.assertGreaterEqual(retired.ends_at, before)
        self.assertGreaterEqual(graduated.ends_at, before)
        self.assertIsNone(live_one.ends_at)
        live_one.status = Status.RETIRED
        live_one.save()
        self.assertIsNotNone(Experiment.objects.get(slug="still_live").ends_at)

    def test_a_retired_row_without_ends_at_is_reported_not_skipped_silently(self):
        make_experiment(
            slug="long_gone",
            status=Status.RETIRED,
            live_at=self.now - timedelta(days=90),
            ends_at=self.now - timedelta(days=31),
        )
        make_experiment(slug="no_end", status=Status.RETIRED)
        Experiment.objects.filter(slug="no_end").update(ends_at=None)  # changed around save()
        self.fill("long_gone")
        self.fill("no_end")
        result = ending.purge_retired()
        self.assertEqual(result.missing_ends_at, ["no_end"])
        self.assertIn("long_gone", result)
        out = StringIO()
        with self.assertRaisesRegex(CommandError, "no_end"):
            call_command("purge_retired_experiments", stdout=out)
        self.assertEqual(self.counts("no_end")[store.ENROLLMENTS], 2)
        self.assertEqual(set(self.counts("long_gone").values()), {0})


class ExportTest(MongoBase):
    def test_export_writes_json_lines(self):
        store.data_put(2, "saver", "b", '{"x":[1,"ב"]}', self.now)
        store.data_put(1, "saver", "a", "null", self.now)
        store.data_put(1, "other", "a", "1", self.now)
        out, err = StringIO(), StringIO()
        call_command("export_experiment_data", "saver", stdout=out, stderr=err)
        lines = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual([(r["uid"], r["key"], r["value"]) for r in lines], [(1, "a", None), (2, "b", {"x": [1, "ב"]})])
        self.assertEqual(set(lines[0]), {"uid", "key", "value", "updated"})
        self.assertTrue(lines[0]["updated"].endswith("+00:00"))
        self.assertIn("2 row(s)", err.getvalue())

    def test_export_to_a_file(self):
        import os
        import tempfile

        store.data_put(1, "saver", "a", "5", self.now)
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "out.jsonl")
            call_command("export_experiment_data", "saver", "--out", path, stdout=StringIO(), stderr=StringIO())
            with open(path, encoding="utf-8") as handle:
                content = handle.read()
        self.assertEqual(content.count("\n"), 1)
        self.assertEqual(json.loads(content)["value"], 5)


@patch("sefaria.utils.user.CrmMediator", MagicMock())
class AccountDeletionTest(MongoBase):
    databases = "__all__"

    def setUp(self):
        super().setUp()
        from reader.conftest import create_test_user, purge_test_profiles

        self.user = create_test_user("experimentsdelete")
        self.uid = self.user.id
        purge_test_profiles(self.uid)
        self.addCleanup(purge_test_profiles, self.uid)

    def user_rows(self, uid):
        return {name: db[name].count_documents({"uid": uid}) for name in store.USER_COLLECTIONS}

    def test_deleting_an_account_removes_its_experiment_rows(self):
        from sefaria.utils.user import delete_user_account

        other = self.uid + 100000
        for uid in (self.uid, other):
            store.record_entry(uid, "one", self.now)
            store.add_vote(uid, "one", self.now)
            store.add_feedback("one", uid, -1, "meh", "", self.now)
            store.data_put(uid, "one", "k", "1", self.now)
        store.add_feedback("one", None, None, "anon", "", self.now)
        with patch("social.user_deleted.queue_user_deleted_webhooks"):
            self.assertTrue(delete_user_account(self.uid, confirm=False))
        self.assertEqual(set(self.user_rows(self.uid).values()), {0})
        self.assertEqual(set(self.user_rows(other).values()), {1})
        self.assertEqual(db[store.FEEDBACK].count_documents({"uid": None}), 1)
        self.assertFalse(User.objects.filter(id=self.uid).exists())

    def test_a_failure_is_logged_and_stops_the_deletion_before_the_account_goes(self):
        # as the other Mongo steps of delete_user_account: the account stays, so the deletion can be run again
        from sefaria.utils import user as user_utils

        with (
            patch("social.user_deleted.queue_user_deleted_webhooks") as webhooks,
            patch.object(store, "delete_user", side_effect=RuntimeError("mongo down")),
            patch.object(user_utils.logger, "exception") as logged,
            self.assertRaises(RuntimeError),
        ):
            user_utils.delete_user_account(self.uid, confirm=False)
        logged.assert_called_once()
        webhooks.assert_not_called()
        self.assertTrue(User.objects.filter(id=self.uid).exists())

    def test_purge_experiment_user_command(self):
        for uid in (self.uid, self.uid + 1):
            store.record_entry(uid, "one", self.now)
            store.add_vote(uid, "one", self.now)
            store.add_feedback("one", uid, None, "x", "", self.now)
            store.data_put(uid, "one", "k", "1", self.now)
        out = StringIO()
        call_command("purge_experiment_user", str(self.uid), stdout=out)
        self.assertEqual(set(self.user_rows(self.uid).values()), {0})
        self.assertEqual(set(self.user_rows(self.uid + 1).values()), {1})
        self.assertIn("experiment_votes: 1 deleted", out.getvalue())


def test_purge_refused_error_names_the_status():
    experiment = MagicMock(status=Status.PAUSED)
    with (
        patch.object(Experiment.objects, "filter", return_value=MagicMock(first=lambda: experiment)),
        pytest.raises(ending.PurgeRefused, match="paused"),
    ):
        ending.purge("paused_one")
