"""Shared by the `/api/tm/` endpoint tests (one `<domain>_api_test.py` per domain).

The tests read the loaded library: run them on Postgres, one file at a time:

    SEFARIA_TEXT_BACKEND=postgres python -m pytest text_model/api/tests/<domain>_api_test.py -q -p no:cacheprovider

They only read (MongoDB and the text model database are never written), and compare each new answer with the old
endpoint's, asked through Django's test client in the same process.
"""

import json

import pytest

from sefaria.tests.parity.harness import apply_text_backend

# Before anything imports sefaria.model: the text storage the tests run on (SEFARIA_TEXT_BACKEND; a no-op when unset).
apply_text_backend()

# On Postgres the `text_model` alias stays the loaded library (no test copy): text_model/pytest_real_db.py
from text_model.pytest_real_db import _text_model_alias_allowed, django_db_setup  # noqa: E402, F401


def pytest_collection_modifyitems(config, items):
    """The endpoints exist only on Postgres: without it every test here is skipped, not failed."""
    from text_model.backend import storage_backend

    if storage_backend() == "postgres":
        return
    skip = pytest.mark.skip(reason="the /api/tm/ tests need SEFARIA_TEXT_BACKEND=postgres")
    for item in items:
        if "text_model/api/tests" in str(item.fspath):
            item.add_marker(skip)


class ApiClient:
    """Django's test client, answering parsed JSON: `get(path, **params)` -> (status, body)."""

    def __init__(self):
        from django.test import Client

        self.client = Client()

    def get(self, path, **params):
        response = self.client.get(path, params)
        try:
            body = json.loads(response.content)
        except ValueError:
            body = response.content
        return response.status_code, body


@pytest.fixture(scope="session")
def api(django_db_setup, django_db_blocker):  # noqa: F811 -- the fixture imported above
    """One client for the session, allowed to use the databases (the old endpoints read Django's too)."""
    with django_db_blocker.unblock():
        yield ApiClient()
