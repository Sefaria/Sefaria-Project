"""
The MongoDB collections of Reader Experiments (READER_EXPERIMENTS_ARCHITECTURE.md, "Data: tagged collections"). Every document carries
the experiment's slug; the indexes are made with the project's others, in sefaria/system/database.py ensure_indices.

- experiment_enrollments: {uid, slug, first_entered, last_entered, days_entered: ["YYYY-MM-DD", ...], exits}, unique on (uid, slug).
  days_entered holds UTC dates, each at most once; it feeds "came back" (phase 2).
- experiment_feedback: {slug, uid (or None when signed out), rating (1, -1 or None), text, path, created}.
- experiment_votes: {uid, slug, created}, unique on (uid, slug). One vote per user and experiment; requires an enrolment.
- experiment_data: {slug, uid, key, value, updated}, unique on (slug, uid, key). `value` is the JSON text the client sent, as a
  string (so any JSON, whatever its object keys or depth, stores as it was sent); the routes parse it back.
- experiment_stats: {slug, tried, came_back, votes, votes_14d, tried_14d, loved, up, down, computed_at}, unique on slug. Written by
  experiments/stats.py, never by a request.

Only the views in this app write here. Never write these collections from an experiment's module.
"""

from __future__ import annotations

from datetime import datetime

from pymongo.errors import DuplicateKeyError

ENROLLMENTS = "experiment_enrollments"
FEEDBACK = "experiment_feedback"
VOTES = "experiment_votes"
DATA = "experiment_data"
STATS = "experiment_stats"

# Every collection that holds a slug's rows (purge) ...
SLUG_COLLECTIONS = (ENROLLMENTS, VOTES, FEEDBACK, DATA, STATS)
# ... and every one that holds a user's rows (account deletion). experiment_stats holds no user.
USER_COLLECTIONS = (ENROLLMENTS, VOTES, FEEDBACK, DATA)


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


def feedback_page(slug: str, skip: int, limit: int) -> list[dict]:
    """`slug`'s feedback rows, newest first, `skip` then up to `limit` (staff listing)."""
    cursor = _db()[FEEDBACK].find({"slug": slug}, {"_id": 0}).sort([("created", -1)]).skip(skip).limit(limit)
    return list(cursor)


def is_enrolled(uid: int, slug: str) -> bool:
    return _db()[ENROLLMENTS].count_documents({"uid": uid, "slug": slug}, limit=1) > 0


# ── Votes ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────────


def add_vote(uid: int, slug: str, now: datetime) -> None:
    """Idempotent: a second vote keeps the first one's `created`."""
    collection = _db()[VOTES]
    try:
        collection.update_one({"uid": uid, "slug": slug}, {"$setOnInsert": {"created": now}}, upsert=True)
    except DuplicateKeyError:
        pass  # a concurrent vote inserted it


def remove_vote(uid: int, slug: str) -> None:
    _db()[VOTES].delete_one({"uid": uid, "slug": slug})


def voted_slugs(uid: int, slugs) -> set[str]:
    """Which of `slugs` this user has voted for, in one query."""
    slugs = list(slugs)
    if not slugs:
        return set()
    rows = _db()[VOTES].find({"uid": uid, "slug": {"$in": slugs}}, {"slug": 1, "_id": 0})
    return {row["slug"] for row in rows}


# ── Stats ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────────


def stats_rows(slugs) -> dict[str, dict]:
    """The experiment_stats rows for `slugs`, by slug, in one query. A slug with no row is absent."""
    slugs = list(slugs)
    if not slugs:
        return {}
    rows = _db()[STATS].find({"slug": {"$in": slugs}}, {"_id": 0})
    return {row["slug"]: row for row in rows}


def write_stats(slug: str, fields: dict) -> None:
    _db()[STATS].replace_one({"slug": slug}, {"slug": slug, **fields}, upsert=True)


# ── Data ──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────


def data_keys(uid: int, slug: str) -> list[str]:
    rows = _db()[DATA].find({"slug": slug, "uid": uid}, {"key": 1, "_id": 0})
    return sorted(row["key"] for row in rows)


def data_get(uid: int, slug: str, key: str) -> str | None:
    """The stored JSON text, or None when there is no such key."""
    row = _db()[DATA].find_one({"slug": slug, "uid": uid, "key": key}, {"value": 1, "_id": 0})
    return None if row is None else row["value"]


def data_has(uid: int, slug: str, key: str) -> bool:
    return _db()[DATA].count_documents({"slug": slug, "uid": uid, "key": key}, limit=1) > 0


def data_count(uid: int, slug: str) -> int:
    return _db()[DATA].count_documents({"slug": slug, "uid": uid})


def data_put(uid: int, slug: str, key: str, value_json: str, now: datetime) -> None:
    collection = _db()[DATA]
    query = {"slug": slug, "uid": uid, "key": key}
    update = {"$set": {"value": value_json, "updated": now}}
    try:
        collection.update_one(query, update, upsert=True)
    except DuplicateKeyError:
        # Two first writes of the key at once: the other inserted it, so this one updates it.
        collection.update_one(query, update, upsert=True)


def data_delete(uid: int, slug: str, key: str) -> None:
    _db()[DATA].delete_one({"slug": slug, "uid": uid, "key": key})


def data_rows(slug: str):
    """Every experiment_data row of `slug`, ordered by uid then key (for export)."""
    return _db()[DATA].find({"slug": slug}, {"_id": 0}).sort([("uid", 1), ("key", 1)])


# ── Ending: purge and account deletion ────────────────────────────────────────────────────────────────────────────────────────


def purge_slug(slug: str) -> dict[str, int]:
    """Deletes every row of `slug` in all five collections. Returns the count deleted per collection."""
    return {name: _db()[name].delete_many({"slug": slug}).deleted_count for name in SLUG_COLLECTIONS}


def delete_user(uid: int) -> dict[str, int]:
    """Deletes every row of user `uid` in the experiment collections. Returns the count deleted per collection."""
    return {name: _db()[name].delete_many({"uid": uid}).deleted_count for name in USER_COLLECTIONS}
