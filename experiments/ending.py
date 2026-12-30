"""
Ending an experiment (READER_EXPERIMENTS_ARCHITECTURE.md, "Ending an experiment"): purging its rows, exporting its saved data, and
the daily purge of retired experiments. The management commands and Celery tasks call these.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import structlog
from django.utils import timezone

from experiments import store

logger = structlog.get_logger(__name__)

PURGE_AFTER_DAYS = 30


class PurgeRefused(Exception):
    """The experiment is not retired or graduated (or has no catalogue row), and force was not given."""


def purge(slug: str, force: bool = False) -> dict[str, int]:
    """
    Deletes `slug`'s rows in all five collections and returns the count per collection. Refuses (PurgeRefused) unless the
    catalogue row is retired or graduated, or `force`.
    """
    from experiments.models import Experiment, Status

    if not force:
        experiment = Experiment.objects.filter(slug=slug).first()
        if experiment is None:
            raise PurgeRefused(f"No experiment {slug!r} in the catalogue (use --force to purge its rows anyway).")
        if experiment.status not in (Status.RETIRED, Status.GRADUATED):
            raise PurgeRefused(
                f"{slug!r} is {experiment.status}; only a retired or graduated experiment is purged (or use --force)."
            )
    counts = store.purge_slug(slug)
    logger.info("experiments_purged", slug=slug, **counts)
    return counts


class PurgeRetiredResult(dict):
    """The counts purged, by slug; ``missing_ends_at``: the retired slugs not purged because their ends_at is empty."""

    def __init__(self, purged: dict[str, dict[str, int]], missing_ends_at: list[str]):
        super().__init__(purged)
        self.missing_ends_at = missing_ends_at


def purge_retired(now: datetime | None = None) -> PurgeRetiredResult:
    """
    Purges every retired experiment whose ends_at is more than PURGE_AFTER_DAYS past. Returns the counts, by slug. A retired row
    with no ends_at is never purged (when it ended is unknown) and is reported as an error: logged, and listed in
    ``missing_ends_at`` (the model sets ends_at when a row is saved retired, so only a row changed around save() has none).
    """
    from experiments.models import Experiment, Status

    now = now or timezone.now()
    cutoff = now - timedelta(days=PURGE_AFTER_DAYS)
    purged = {}
    for slug in Experiment.objects.filter(status=Status.RETIRED, ends_at__lt=cutoff).values_list("slug", flat=True):
        purged[slug] = purge(slug)
    missing = sorted(
        Experiment.objects.filter(status=Status.RETIRED, ends_at__isnull=True).values_list("slug", flat=True)
    )
    for slug in missing:
        logger.error("experiments_retired_without_ends_at", slug=slug)
    return PurgeRetiredResult(purged, missing)


def export_lines(slug: str):
    """Yields one JSON Lines line (no newline) per experiment_data row of `slug`: {uid, key, value, updated}."""
    for row in store.data_rows(slug):
        updated = row.get("updated")
        if updated is not None and updated.tzinfo is None:
            updated = updated.replace(tzinfo=UTC)  # pymongo returns naive datetimes in UTC
        yield json.dumps(
            {
                "uid": row["uid"],
                "key": row["key"],
                "value": json.loads(row["value"]),
                "updated": updated.isoformat() if updated else None,
            },
            ensure_ascii=False,
            sort_keys=True,
        )
