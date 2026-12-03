"""
The MongoDB collections of Reader Experiments (READER_EXPERIMENTS_ARCHITECTURE.md, "Data: tagged collections"). Every document carries
the experiment's slug; the indexes are made with the project's others, in sefaria/system/database.py ensure_indices.

- experiment_enrollments: {uid, slug, first_entered, last_entered, days_entered: ["YYYY-MM-DD", ...], exits}, unique on (uid, slug).
  days_entered holds UTC dates, each at most once; it feeds "came back" (phase 2).
- experiment_feedback: {slug, uid (or None when signed out), rating (1, -1 or None), text, path, created}.

Only the views in this app write here. Never write these collections from an experiment's module.
"""

from __future__ import annotations

from datetime import datetime

from pymongo.errors import DuplicateKeyError

ENROLLMENTS = "experiment_enrollments"
FEEDBACK = "experiment_feedback"


def _db():
    from sefaria.system.database import db

    return db


def record_entry(uid: int, slug: str, now: datetime) -> None:
    """Upserts the (uid, slug) enrolment: first_entered once, last_entered every time, today's UTC date added once."""
    update = {
        "$setOnInsert": {"first_entered": now, "exits": 0},
        "$set": {"last_entered": now},
        "$addToSet": {"days_entered": now.date().isoformat()},
    }
    collection = _db()[ENROLLMENTS]
    try:
        collection.update_one({"uid": uid, "slug": slug}, update, upsert=True)
    except DuplicateKeyError:
        # Two first entries at once: the other one inserted the row, so this one now updates it.
        collection.update_one({"uid": uid, "slug": slug}, update, upsert=True)


def record_exit(uid: int, slug: str) -> bool:
    """Counts one exit on the enrolment, if there is one (True), and never creates a row (False when there is none)."""
    return _db()[ENROLLMENTS].update_one({"uid": uid, "slug": slug}, {"$inc": {"exits": 1}}).matched_count > 0


def enrolled_slugs(uid: int, slugs) -> set[str]:
    """Which of `slugs` this user has an enrolment in, in one query."""
    slugs = list(slugs)
    if not slugs:
        return set()
    rows = _db()[ENROLLMENTS].find({"uid": uid, "slug": {"$in": slugs}}, {"slug": 1, "_id": 0})
    return {row["slug"] for row in rows}


def add_feedback(slug: str, uid: int | None, rating: int | None, text: str, path: str, now: datetime) -> None:
    _db()[FEEDBACK].insert_one({"slug": slug, "uid": uid, "rating": rating, "text": text, "path": path, "created": now})
