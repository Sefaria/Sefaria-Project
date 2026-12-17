"""
Keep the Postgres user id sequence ahead of the profile ids stored in Mongo.

Django users live in Postgres and profiles live in Mongo, keyed by the Postgres id. After Mongo
is restored into an environment with its own Postgres, the two can disagree about which ids are
in use. Advancing the sequence only ever moves it forward, and where it is already ahead
(production) the call changes nothing.
"""

import math

from django.db import connection, transaction

from sefaria.system.database import db


def max_profile_id():
    doc = db.profiles.find_one({"id": {"$type": "number"}}, {"id": 1, "_id": 0}, sort=[("id", -1)])
    return math.ceil(doc["id"]) if doc else 0


def set_user_id_sequence_at_least(top):
    """
    Make the next auth_user id larger than `top`. Never moves the counter back.
    Returns the new next id when it advanced it, otherwise None.
    """
    if connection.vendor == "postgresql":
        return _advance_postgres_sequence(top)
    if connection.vendor == "sqlite":  # local test database
        with connection.cursor() as cursor:
            cursor.execute("SELECT seq FROM sqlite_sequence WHERE name = 'auth_user'")
            row = cursor.fetchone()
            if row is None:
                cursor.execute("INSERT INTO sqlite_sequence (name, seq) VALUES ('auth_user', %s)", [top])
                return top + 1
            if row[0] < top:
                cursor.execute("UPDATE sqlite_sequence SET seq = %s WHERE name = 'auth_user'", [top])
                return top + 1
    return None


def _advance_postgres_sequence(top):
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_get_serial_sequence('auth_user', 'id')")
        seq = cursor.fetchone()[0]
        if not seq:
            return None
        # Common case (already ahead): a plain read, no lock.
        if _next_id(cursor, seq) > top:
            return None
        # A sequence cannot be locked, but nextval() runs inside inserts into auth_user, and this lock
        # blocks those inserts. So no signup can take an id between the re-check and setval().
        with transaction.atomic():
            cursor.execute("LOCK TABLE auth_user IN SHARE ROW EXCLUSIVE MODE")
            if _next_id(cursor, seq) > top:
                return None
            cursor.execute("SELECT setval(%s::regclass, %s)", [seq, top])
        return top + 1


def _next_id(cursor, seq):
    # pg_sequence_last_value is NULL until the first nextval; the sequence's own start value is then the next id.
    cursor.execute(
        "SELECT COALESCE(pg_sequence_last_value(%s::regclass) + 1, "
        "(SELECT seqstart FROM pg_sequence WHERE seqrelid = %s::regclass))",
        [seq, seq],
    )
    return cursor.fetchone()[0]


def advance_user_id_sequence_past_profiles():
    """Make the next auth_user id larger than every id in db.profiles. Returns the counter after the call, or None."""
    top = max_profile_id()
    return set_user_id_sequence_at_least(top) if top else None
