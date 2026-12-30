"""
The leaderboard numbers (READER_EXPERIMENTS_ARCHITECTURE.md, "Leaderboard"), computed from the collections and stored in
experiment_stats, one row per live experiment. The catalogue reads those rows and never counts live.

Run hourly: the Celery task ``experiments.compute_stats`` (experiments/tasks.py), the management command
``compute_experiment_stats``, or the Helm CronJob that runs the command.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta

import structlog
from django.utils import timezone

from experiments import store

logger = structlog.get_logger(__name__)

WINDOW_DAYS = 14
LOVED_MIN_TRIED = 20
Z = 1.96


def wilson_lower_bound(votes: int, tried: int, z: float = Z) -> float | None:
    """The Wilson score lower bound of votes / tried, or None when tried is 0. votes is capped at tried."""
    if tried <= 0:
        return None
    n = tried
    p = min(votes, tried) / n
    z2 = z * z
    centre = p + z2 / (2 * n)
    margin = z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n))
    return (centre - margin) / (1 + z2 / n)


def compute_one(slug: str, now: datetime) -> dict:
    """The stats fields for one slug (without the slug), as of `now`."""
    db = store._db()
    enrolments = db[store.ENROLLMENTS]
    votes_col = db[store.VOTES]
    feedback = db[store.FEEDBACK]
    since = now - timedelta(days=WINDOW_DAYS)
    since_day = since.date().isoformat()  # days_entered holds UTC "YYYY-MM-DD" strings, which compare in date order

    tried = enrolments.count_documents({"slug": slug})
    votes = votes_col.count_documents({"slug": slug})
    loved = wilson_lower_bound(votes, tried) if tried >= LOVED_MIN_TRIED else None
    return {
        "tried": tried,
        # two or more distinct days in days_entered
        "came_back": enrolments.count_documents({"slug": slug, "days_entered.1": {"$exists": True}}),
        "votes": votes,
        "votes_14d": votes_col.count_documents({"slug": slug, "created": {"$gte": since}}),
        # an entry on any day from the date 14 days ago through today
        "tried_14d": enrolments.count_documents({"slug": slug, "days_entered": {"$gte": since_day}}),
        "loved": loved,
        "up": feedback.count_documents({"slug": slug, "rating": 1}),
        "down": feedback.count_documents({"slug": slug, "rating": -1}),
        "computed_at": now,
    }


def compute_stats(now: datetime | None = None) -> dict[str, dict]:
    """Recomputes and upserts experiment_stats for every live experiment. Returns the rows written, by slug."""
    from experiments.models import Experiment, Status

    now = now or timezone.now()
    written = {}
    for slug in Experiment.objects.filter(status=Status.LIVE).values_list("slug", flat=True):
        fields = compute_one(slug, now)
        store.write_stats(slug, fields)
        written[slug] = fields
    logger.info("experiments_stats_computed", experiments=len(written))
    return written
