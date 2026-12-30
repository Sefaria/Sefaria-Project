"""
The Experiment model refuses bad rows through the ORM as well as in admin (save runs full_clean), and the seed migrations ran.
"""

from datetime import timedelta

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from experiments import live
from experiments.models import Experiment, Kind, Status
from experiments.tests.helpers import make_experiment
from remote_config.keys import READER_EXPERIMENTS_DISABLED
from remote_config.models import RemoteConfigEntry


class ExperimentValidationTest(TestCase):
    def setUp(self):
        live.clear()
        self.addCleanup(live.clear)

    def test_good_row_saves(self):
        experiment = make_experiment(slug="ok_slug_2", start_path="/Genesis.1?lang=en")
        self.assertEqual(Experiment.objects.get(slug="ok_slug_2").start_path, "/Genesis.1?lang=en")
        self.assertEqual(experiment.kind, Kind.BUILTIN)

    def test_bad_slugs_are_refused(self):
        for slug in ("A_upper", "1digit", "a", "has-dash", "has space", "x" * 33, "_lead", "émoji", ""):
            with self.subTest(slug=slug):
                with self.assertRaises(ValidationError) as ctx:
                    make_experiment(slug=slug)
                self.assertIn("slug", ctx.exception.message_dict)
        self.assertFalse(Experiment.objects.exclude(slug__in=["sample_reading_time", "sample_saved_place"]).exists())

    def test_longest_slug_is_accepted(self):
        make_experiment(slug="a" + "b" * 31)

    def test_bad_start_paths_are_refused(self):
        for path in (
            "Genesis.1",
            "//evil.example/x",
            "https://evil.example/",
            "/\\evil.example",
            "/a b",
            "/a\nb",
            " /x",
        ):
            with self.subTest(path=path):
                with self.assertRaises(ValidationError) as ctx:
                    make_experiment(slug="paths", start_path=path)
                self.assertIn("start_path", ctx.exception.message_dict)

    def test_ends_at_must_follow_live_at(self):
        now = timezone.now()
        with self.assertRaises(ValidationError) as ctx:
            make_experiment(slug="dates", live_at=now, ends_at=now - timedelta(days=1))
        self.assertIn("ends_at", ctx.exception.message_dict)

    def test_unknown_status_is_refused(self):
        with self.assertRaises(ValidationError):
            make_experiment(slug="status_x", status="beta")

    def test_slug_is_unique(self):
        make_experiment(slug="twice")
        with self.assertRaises(ValidationError):
            make_experiment(slug="twice")


class SeedMigrationsTest(TestCase):
    def test_sample_experiment_is_a_draft(self):
        sample = Experiment.objects.get(slug="sample_reading_time")
        self.assertEqual(sample.status, Status.DRAFT)
        self.assertFalse(sample.requires_signin)
        self.assertFalse(sample.stores_data)
        self.assertEqual(sample.kind, Kind.BUILTIN)
        self.assertEqual(sample.title_he, "זמן קריאה")
        sample.full_clean()

    def test_kill_switch_entry_is_off(self):
        entry = RemoteConfigEntry.objects.get(key=READER_EXPERIMENTS_DISABLED)
        self.assertEqual(entry.value_type, "bool")
        self.assertIs(entry.parse_value(), False)
