"""
Keep the Postgres user id sequence ahead of the profile ids stored in Mongo.

Django users live in Postgres and profiles live in Mongo, keyed by the Postgres id. After Mongo
is restored into an environment with its own Postgres, the two can disagree about which ids are
in use. Advancing the sequence only ever moves it forward, and where it is already ahead
(production) the call changes nothing.
"""

from django.db import connection, transaction

from sefaria.system.database import db


def max_profile_id():
    doc = db.profiles.find_one({"id": {"$type": "number"}}, {"id": 1, "_id": 0}, sort=[("id", -1)])
    return int(doc["id"]) if doc else 0


def set_user_id_sequence_at_least(top):
    """Make the next auth_user id larger than `top`. Never moves the counter back."""
    if connection.vendor == "postgresql":
        return _advance_postgres_sequence(top)
    if connection.vendor == "sqlite":  # local test database
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT OR IGNORE INTO sqlite_sequence (name, seq) SELECT 'auth_user', 0 "
                "WHERE NOT EXISTS (SELECT 1 FROM sqlite_sequence WHERE name = 'auth_user')"
            )
            cursor.execute("UPDATE sqlite_sequence SET seq = %s WHERE name = 'auth_user' AND seq < %s", [top, top])
    return None


def _advance_postgres_sequence(top):
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_get_serial_sequence('auth_user', 'id')")
        seq = cursor.fetchone()[0]
        if not seq:
            return None
        quoted = _quote_qualified(connection, seq)
        # Common case (the sequence is already ahead): a plain read, no lock.
        if _next_id(cursor, quoted) > top:
            return None
        # Otherwise lock the sequence so no nextval() runs between our read and setval(), and re-check.
        with transaction.atomic():
            cursor.execute("LOCK TABLE " + quoted + " IN ACCESS EXCLUSIVE MODE")
            if _next_id(cursor, quoted) <= top:
                cursor.execute("SELECT setval(%s, %s)", [seq, top])
        return top


def _next_id(cursor, quoted_seq):
    cursor.execute("SELECT last_value, is_called FROM " + quoted_seq)
    last_value, is_called = cursor.fetchone()
    return last_value + 1 if is_called else last_value


def _quote_qualified(conn, name):
    # pg_get_serial_sequence returns schema.name already quoted where needed; re-quote defensively.
    return name if '"' in name else ".".join(conn.ops.quote_name(part) for part in name.split("."))


def advance_user_id_sequence_past_profiles():
    """Make the next auth_user id larger than every id in db.profiles. Returns the counter after the call, or None."""
    top = max_profile_id()
    return set_user_id_sequence_at_least(top) if top else None
