"""
Keep the Postgres user id sequence ahead of the profile ids stored in Mongo.

Django users live in Postgres and profiles live in Mongo, keyed by the Postgres id. After Mongo
is restored into an environment with its own Postgres, the two can disagree about which ids are
in use. Advancing the sequence only ever moves it forward, and where it is already ahead
(production) the call changes nothing.
"""

from django.db import connection

from sefaria.system.database import db


def max_profile_id():
    doc = db.profiles.find_one({"id": {"$type": "number"}}, {"id": 1, "_id": 0}, sort=[("id", -1)])
    return int(doc["id"]) if doc else 0


def set_user_id_sequence_at_least(top):
    """Move the auth_user id counter so the next id is above `top`. Never moves it back."""
    with connection.cursor() as cursor:
        if connection.vendor == "postgresql":
            cursor.execute("SELECT pg_get_serial_sequence('auth_user', 'id')")
            seq = cursor.fetchone()[0]
            if not seq:
                return None
            # GREATEST keeps this safe when two requests race: the sequence never moves back.
            cursor.execute("SELECT setval(%s, GREATEST(%s, (SELECT last_value FROM " + seq + ")))", [seq, top])
            return cursor.fetchone()[0]
        if connection.vendor == "sqlite":  # local test database
            cursor.execute("SELECT seq FROM sqlite_sequence WHERE name = 'auth_user'")
            row = cursor.fetchone()
            if row is None:
                cursor.execute("INSERT INTO sqlite_sequence (name, seq) VALUES ('auth_user', %s)", [top])
            elif row[0] < top:
                cursor.execute("UPDATE sqlite_sequence SET seq = %s WHERE name = 'auth_user'", [top])
            return max(top, row[0] if row else 0)
    return None


def advance_user_id_sequence_past_profiles():
    """Make the next auth_user id larger than every id in db.profiles. Returns the counter after the call, or None."""
    top = max_profile_id()
    return set_user_id_sequence_at_least(top) if top else None
