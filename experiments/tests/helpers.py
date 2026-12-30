"""Shared by the experiments tests."""

from experiments.models import Experiment, Status
from remote_config.keys import READER_EXPERIMENTS_DISABLED
from remote_config.models import RemoteConfigEntry


def make_experiment(slug="test_exp", **fields):
    defaults = {
        "title_en": "Test",
        "title_he": "ניסוי",
        "pitch_en": "Pitch",
        "pitch_he": "תקציר",
        "description_en": "Description",
        "description_he": "תיאור",
        "owner_name": "Labs",
        "owner_email": "labs@example.org",
        "status": Status.LIVE,
    }
    defaults.update(fields)
    return Experiment.objects.create(slug=slug, **defaults)


def set_experiments_switch(on: bool):
    RemoteConfigEntry.objects.update_or_create(
        key=READER_EXPERIMENTS_DISABLED, defaults={"raw_value": "1" if on else "0", "value_type": "bool"}
    )
