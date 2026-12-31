"""
pytest fixtures that keep the `text_model` database alias on the loaded library when the tests run against Postgres
(``SEFARIA_TEXT_BACKEND=postgres``). Imported by the conftest files of the test trees that hold Django-database tests.

Why: pytest-django gives every alias a test database, and Django's test cases forbid queries to aliases a test did not
ask for. A test copy of the text model would be an empty schema (the library takes hours to load), and asking for the
alias would wrap it in the test's transaction or, for transactional tests, truncate it at teardown. So on Postgres:

* ``django_db_setup`` creates test databases for every alias except `text_model`, which stays the real database;
* ``_text_model_alias_allowed`` lifts Django's query ban on the `text_model` connection for the test, without adding
  the alias to the test's databases (no transaction around it, no flush). The write tests remove their own rows by key
  (sefaria/model/tests/write_path_backends.py).

With the default backend (MongoDB) both fixtures leave pytest-django's behaviour unchanged.
"""

import pytest

ALIAS = "text_model"
# django.test.testcases.SimpleTestCase._disallowed_connection_methods
_WRAPPED_METHODS = ("connect", "temporary_connection", "cursor", "chunked_cursor")


def _on_postgres() -> bool:
    from django.conf import settings

    from text_model.backend import uses_postgres

    return ALIAS in settings.DATABASES and uses_postgres("text")


@pytest.fixture(scope="session")
def django_db_setup(
    request,
    django_test_environment,
    django_db_blocker,
    django_db_use_migrations,
    django_db_keepdb,
    django_db_createdb,
    django_db_modify_db_settings,
):
    """pytest-django's fixture, with the `text_model` alias left on the loaded database when it is the backend."""
    from django.conf import settings
    from django.test.utils import setup_databases, teardown_databases
    from pytest_django.fixtures import _disable_migrations

    args = {}
    if not django_db_use_migrations:
        _disable_migrations()
    if django_db_keepdb and not django_db_createdb:
        args["keepdb"] = True
    if _on_postgres():
        args["aliases"] = [a for a in settings.DATABASES if a != ALIAS]
    with django_db_blocker.unblock():
        db_cfg = setup_databases(verbosity=request.config.option.verbose, interactive=False, **args)
    yield
    if not django_db_keepdb:
        with django_db_blocker.unblock():
            try:
                teardown_databases(db_cfg, verbosity=request.config.option.verbose)
            except Exception as exc:  # noqa: BLE001 -- as pytest-django: a failed teardown is a warning
                request.node.warn(pytest.PytestWarning(f"Error when trying to teardown test databases: {exc!r}"))


@pytest.fixture(autouse=True)
def _text_model_alias_allowed(request):
    """Lift Django's per-test query ban on the `text_model` connection (see the module docstring)."""
    if request.node.get_closest_marker("django_db") is None or not _on_postgres():
        yield
        return
    from django.db import connections

    request.getfixturevalue("_django_db_helper")  # the ban is installed there: lift it after, restore it before
    connection = connections[ALIAS]
    banned = {}
    for name in _WRAPPED_METHODS:
        method = getattr(connection, name)
        if hasattr(method, "wrapped"):
            banned[name] = method
            setattr(connection, name, method.wrapped)
    try:
        yield
    finally:
        for name, method in banned.items():
            setattr(connection, name, method)
