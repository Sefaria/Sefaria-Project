"""
experiments/access.py and experiments/live.py: the may_enter matrix, catalogue visibility, and the 15-second cache that carries a
pause or the kill switch to every process.
"""

import itertools
from unittest.mock import patch

from django.contrib.auth.models import AnonymousUser, User
from django.test import TestCase

from experiments import access, live
from experiments.models import Experiment, Status
from experiments.tests.helpers import make_experiment, set_experiments_switch
from remote_config.keys import READER_EXPERIMENTS_DISABLED
from remote_config.models import RemoteConfigEntry

STATUSES = [s.value for s in Status]
VIEWERS = ("staff", "user", "anon")


def expected(status, viewer, requires_signin, reader_off, experiments_off):
    """The rule from READER_EXPERIMENTS_ARCHITECTURE.md, "Who may enter", written out independently of access.py."""
    if reader_off:
        return False, "reader_off"
    if experiments_off:
        return False, "experiments_off"
    if status == "live" or (status == "draft" and viewer == "staff"):
        if requires_signin and viewer == "anon":
            return False, "signin"
        return True, None
    return False, "not_live"


class MayEnterMatrixTest(TestCase):
    def setUp(self):
        live.clear()
        self.viewers = {
            "staff": User.objects.create_user(
                username="staff@test.com", email="staff@test.com", password="pw", is_staff=True
            ),
            "user": User.objects.create_user(username="user@test.com", email="user@test.com", password="pw"),
            "anon": AnonymousUser(),
        }

    def tearDown(self):
        live.clear()

    def test_full_matrix(self):
        experiment = make_experiment()
        checked = 0
        for reader_off, experiments_off in itertools.product((False, True), repeat=2):
            set_experiments_switch(experiments_off)
            with patch("sefaria.helper.reader_choice.next_disabled", return_value=reader_off):
                for status, requires_signin in itertools.product(STATUSES, (False, True)):
                    experiment.status = status
                    experiment.requires_signin = requires_signin
                    experiment.save()  # clears this process's cache, as an admin save does
                    for viewer in VIEWERS:
                        want = expected(status, viewer, requires_signin, reader_off, experiments_off)
                        got = access.may_enter(self.viewers[viewer], experiment)
                        self.assertEqual(
                            got,
                            want,
                            f"status={status} viewer={viewer} requires_signin={requires_signin} reader_off={reader_off} "
                            f"experiments_off={experiments_off}",
                        )
                        checked += 1
        self.assertEqual(checked, 2 * 2 * len(STATUSES) * 2 * len(VIEWERS))

    def test_spot_checks(self):
        experiment = make_experiment(status=Status.DRAFT)
        self.assertEqual(access.may_enter(self.viewers["staff"], experiment), (True, None))
        self.assertEqual(access.may_enter(self.viewers["user"], experiment), (False, "not_live"))
        self.assertEqual(access.may_enter(self.viewers["anon"], experiment), (False, "not_live"))
        experiment.status = Status.PAUSED
        experiment.save()
        self.assertEqual(access.may_enter(self.viewers["staff"], experiment), (False, "not_live"))
        experiment.status = Status.LIVE
        experiment.requires_signin = True
        experiment.save()
        self.assertEqual(access.may_enter(self.viewers["anon"], experiment), (False, "signin"))
        self.assertEqual(access.may_enter(self.viewers["user"], experiment), (True, None))

    def test_reader_off_comes_before_experiments_off(self):
        experiment = make_experiment()
        set_experiments_switch(True)
        with patch("sefaria.helper.reader_choice.next_disabled", return_value=True):
            self.assertEqual(access.may_enter(self.viewers["staff"], experiment), (False, "reader_off"))

    def test_missing_or_inactive_switch_is_off(self):
        experiment = make_experiment()
        RemoteConfigEntry.objects.filter(key=READER_EXPERIMENTS_DISABLED).delete()
        live.clear()
        self.assertEqual(access.may_enter(self.viewers["anon"], experiment), (True, None))
        RemoteConfigEntry.objects.create(
            key=READER_EXPERIMENTS_DISABLED, raw_value="1", value_type="bool", is_active=False
        )
        self.assertEqual(access.may_enter(self.viewers["anon"], experiment), (True, None))

    def test_visible(self):
        for status in STATUSES:
            experiment = Experiment(slug="v_" + status, status=status)
            self.assertEqual(access.visible(self.viewers["staff"], experiment), status in ("live", "draft"), status)
            self.assertEqual(access.visible(self.viewers["user"], experiment), status == "live", status)
            self.assertEqual(access.visible(self.viewers["anon"], experiment), status == "live", status)


class LiveCacheTest(TestCase):
    def setUp(self):
        live.clear()
        self.now = 1000.0
        patcher = patch("experiments.live._clock", side_effect=lambda: self.now)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(live.clear)
        set_experiments_switch(False)

    def test_kill_switch_changed_elsewhere_is_seen_after_15_seconds(self):
        self.assertFalse(live.experiments_disabled())
        # Another process saves the switch: this process gets no signal, only the database changes.
        RemoteConfigEntry.objects.filter(key=READER_EXPERIMENTS_DISABLED).update(raw_value="1")
        self.now += 14
        self.assertFalse(live.experiments_disabled())
        self.now += 2
        self.assertTrue(live.experiments_disabled())

    def test_pause_changed_elsewhere_is_seen_after_15_seconds(self):
        make_experiment(slug="pausable")
        self.assertEqual(live.get("pausable").status, Status.LIVE)
        Experiment.objects.filter(slug="pausable").update(status=Status.PAUSED)
        self.now += 14
        self.assertEqual(live.get("pausable").status, Status.LIVE)
        self.now += 2
        self.assertEqual(live.get("pausable").status, Status.PAUSED)

    def test_cache_is_read_once_per_window(self):
        live.all_experiments()
        with self.assertNumQueries(0):
            live.all_experiments()
            live.experiments_disabled()
        self.now += 31
        with self.assertNumQueries(2):
            live.all_experiments()

    def test_a_save_in_this_process_clears_the_cache(self):
        self.assertFalse(live.experiments_disabled())
        set_experiments_switch(True)  # a model save: the post_save signal clears the cache
        self.assertTrue(live.experiments_disabled())
        make_experiment(slug="fresh")
        self.assertIsNotNone(live.get("fresh"))
