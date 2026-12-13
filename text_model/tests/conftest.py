"""Fixtures for the text model schema tests.

The tests connect straight to the `text_model` database (TEXT_MODEL_DB_* environment variables, default the local
`sefaria_text_model`) with psycopg2; they do not use Django's test databases. Build it first:

    ./venv/bin/python manage.py migrate text_model --database=text_model

Every test runs in one transaction that is rolled back, so the database is left empty.
"""

import psycopg2
import pytest

from text_model.db_settings import text_model_database_config


def _connect():
    config = text_model_database_config()
    kwargs = {
        "dbname": config["NAME"],
        "user": config["USER"],
        "password": config["PASSWORD"],
        "host": config["HOST"],
        "port": config["PORT"],
    }
    return psycopg2.connect(**{k: v for k, v in kwargs.items() if v})


@pytest.fixture(scope="session")
def text_model_connection():
    try:
        connection = _connect()
    except psycopg2.OperationalError as error:
        pytest.skip(f"text_model database not reachable: {error}")
    yield connection
    connection.close()


@pytest.fixture(scope="session")
def applied_migrations(text_model_connection):
    with text_model_connection.cursor() as cursor:
        cursor.execute("SELECT name FROM django_migrations WHERE app = 'text_model'")
        names = {row[0] for row in cursor.fetchall()}
    text_model_connection.rollback()
    if "0004_derived_tables" not in names:
        pytest.skip("text_model migrations through 0004 are not applied to the text_model database")
    return names


@pytest.fixture
def cursor(text_model_connection, applied_migrations):
    """A cursor inside a transaction that is rolled back; deferred constraints are checked immediately."""
    with text_model_connection.cursor() as cur:
        cur.execute("SET CONSTRAINTS ALL IMMEDIATE")
        try:
            yield cur
        finally:
            text_model_connection.rollback()


@pytest.fixture
def later_phase(applied_migrations):
    if "0005_later_phase" not in applied_migrations:
        pytest.skip("later-phase migration 0005 is not applied")
