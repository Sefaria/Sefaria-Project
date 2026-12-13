import json
import re
import secrets
import uuid
from unittest.mock import MagicMock, patch

import pytest

from sefaria.tests.parity.harness import apply_text_backend

# Before anything imports sefaria.model: the text storage the tests run on (SEFARIA_TEXT_BACKEND; a no-op when unset).
apply_text_backend()

from django.contrib.auth.models import User  # noqa: E402

from sefaria.helper.library_assistant import SETTING_KEY  # noqa: E402
from sefaria.model.user_profile import UserProfile  # noqa: E402
from sefaria.system.database import db  # noqa: E402

# On Postgres the `text_model` alias stays the loaded library (no test copy): text_model/pytest_real_db.py
from text_model.pytest_real_db import _text_model_alias_allowed, django_db_setup  # noqa: E402, F401

# These tests assert on and delete Mongo `profiles` documents keyed by the Django
# user id — but Mongo is not swapped for a test database the way Postgres is. Both
# a developer's local Mongo and the shared CI sandbox Mongo are restored from the
# public dump, which ships hundreds of thousands of real profile documents,
# including dozens at the single- and double-digit ids a fresh test Postgres hands
# out. Every test user therefore gets an id above this floor, where no real user
# can exist. User.pk is a 32-bit AutoField, so the floor must stay under 2**31 - 1.
# Keep in sync with the copy in build/ci/cleanup_test_data.py.
SYNTHETIC_USER_ID_FLOOR = 2_000_000_000


def create_test_user(prefix, superuser=False):
    """Create a Django user whose id is unmistakably synthetic."""
    token = uuid.uuid4().hex
    factory = User.objects.create_superuser if superuser else User.objects.create_user
    return factory(
        id=SYNTHETIC_USER_ID_FLOOR + secrets.randbelow(100_000_000),
        username=f"{prefix}-{token}",
        email=f"{prefix}-{token}@example.com",
        password="password",
    )


def page_props(html):
    """The ReaderApp props a rendered page carries, as base.html writes them out."""
    match = re.search(r"props:\s*(\{.*\}),\n", html)
    assert match, "props JSON not found in the rendered page"
    return json.loads(match.group(1))


def purge_test_profiles(*users):
    """Delete the Mongo profile docs of synthetic users — and refuse anything else."""
    ids = [getattr(u, "id", u) for u in users]
    real = [i for i in ids if i < SYNTHETIC_USER_ID_FLOOR]
    assert not real, f"refusing to delete profile docs for non-synthetic user ids {real}"
    db.profiles.delete_many({"id": {"$in": ids}})
    db.developer_confirmation_throttle.delete_many({"uid": {"$in": ids}})


def make_profile_missing_la_setting(user):
    """
    Give `user` a pre-migration-shaped profile: the doc exists but carries no
    Library Assistant key. Profile creation writes the key on every path, so the
    only way to model these legacy users is to create the doc and then unset it.
    """
    UserProfile(id=user.id)
    db.profiles.update_one({"id": user.id}, {"$unset": {f"settings.{SETTING_KEY}": ""}})


@pytest.fixture(autouse=True)
def _block_salesforce_webhook():
    """
    Prevent any test from making real HTTP calls to the Salesforce webhook.

    sefaria/conftest.py carries the same guard; autouse fixtures only apply to tests
    under their own conftest's directory, so each tree needs its own.
    """
    with patch("sefaria.helper.crm.tasks.requests.post") as mock_post:
        mock_post.return_value = MagicMock(
            status_code=200,
            json=MagicMock(return_value={"success": True}),
            raise_for_status=MagicMock(),
        )
        yield mock_post
