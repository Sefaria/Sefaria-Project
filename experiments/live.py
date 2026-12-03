"""
What every process needs to decide who may enter, read from the database through a cache of TTL_SECONDS.

remote_config's own cache (remoteConfigCache) is local to each process and reloads only in the process that saved a change, so a
kill switch read through it would not reach the other pods until they restart. Pausing an experiment, or turning all of them off
(remote config ``feature.reader.experiments.disabled``), must reach every pod within a minute, so both are read here, straight from
the database, at most once per TTL_SECONDS per process. A save in this process clears the cache at once (Experiment.save, and the
RemoteConfigEntry signals connected in apps.py).

Tests call clear() between cases.
"""

from __future__ import annotations

import threading
import time

import structlog
from django.db.utils import DatabaseError

logger = structlog.get_logger(__name__)

TTL_SECONDS = 30

_clock = time.monotonic  # patched in tests
_lock = threading.Lock()
_snapshot = None  # (loaded_at, experiments_disabled, experiments tuple) or None


def clear() -> None:
    global _snapshot
    with _lock:
        _snapshot = None


def on_remote_config_change(sender, instance=None, **kwargs) -> None:
    from remote_config.keys import READER_EXPERIMENTS_DISABLED

    if getattr(instance, "key", None) == READER_EXPERIMENTS_DISABLED:
        clear()


def _truthy(value) -> bool:
    """The same reading as reader_choice.next_disabled: a bool true or the text "true"; anything else is false."""
    return value is True or (isinstance(value, str) and value.strip().lower() == "true")


def _load_disabled() -> bool:
    from remote_config.keys import READER_EXPERIMENTS_DISABLED
    from remote_config.models import RemoteConfigEntry

    entry = RemoteConfigEntry.objects.filter(key=READER_EXPERIMENTS_DISABLED, is_active=True).first()
    if entry is None:
        return False
    try:
        return _truthy(entry.parse_value())
    except ValueError:
        logger.warning("experiments_kill_switch_unparseable", raw_value=entry.raw_value)
        return False


def _load_experiments() -> tuple:
    from experiments.models import Experiment

    return tuple(Experiment.objects.all())


def _load():
    try:
        return _load_disabled(), _load_experiments()
    except DatabaseError as exc:
        # No table yet (before migrate) or the database is down: nothing is enterable. Kept for one TTL so a failing database is
        # not asked on every request.
        logger.warning("experiments_live_load_failed", error=f"{type(exc).__name__}: {exc}")
        return False, ()


def _current():
    global _snapshot
    now = _clock()
    snap = _snapshot
    if snap is not None and now - snap[0] < TTL_SECONDS:
        return snap
    disabled, experiments = _load()
    snap = (now, disabled, experiments)
    with _lock:
        _snapshot = snap
    return snap


def experiments_disabled() -> bool:
    """Remote config ``feature.reader.experiments.disabled``: the switch that turns every experiment off."""
    return _current()[1]


def all_experiments() -> tuple:
    """Every catalogue row, whatever its status, as of at most TTL_SECONDS ago."""
    return _current()[2]


def get(slug: str):
    """The catalogue row for `slug`, or None."""
    for experiment in all_experiments():
        if experiment.slug == slug:
            return experiment
    return None
