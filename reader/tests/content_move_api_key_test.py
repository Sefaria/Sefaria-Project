"""
scripts/move_draft_text.py writes to another environment with a legacy API key in a form-encoded body
(json=...&apikey=...). These pin the two write endpoints that had drifted from that contract.
"""

import json
import secrets
import urllib.parse

import pytest
from django.test import Client

from reader.conftest import create_test_user, purge_test_profiles
from sefaria.client.util import jsonResponse
from sefaria.system.database import db


@pytest.fixture
def staff_key():
    user = create_test_user("contentmove")
    user.is_staff = True
    user.save()
    purge_test_profiles(user)
    key = "content-move-test-" + secrets.token_hex(16)
    db.apikeys.insert_one({"key": key, "uid": user.id})
    yield user, key
    db.apikeys.delete_many({"key": key})
    purge_test_profiles(user)


@pytest.mark.django_db
def test_category_post_reads_form_encoded_json_with_an_api_key(staff_key):
    # Posting an existing category is refused after the body is parsed, so this writes nothing and still
    # proves the form-encoded json was read (a JSON parse failure would answer with a different error).
    _, key = staff_key
    cat = {"path": ["Tanakh", "Torah"]}

    response = Client(enforce_csrf_checks=True).post("/api/category", {"json": json.dumps(cat), "apikey": key})

    assert response.status_code == 200
    assert json.loads(response.content) == {"error": "Category Tanakh, Torah already exists."}


@pytest.mark.django_db
def test_version_post_with_an_api_key_records_the_key_owner(staff_key, monkeypatch):
    user, key = staff_key
    captured = {}

    def fake_save_changes(changes, func, method, task_title=""):
        captured["changes"] = changes
        captured["method"] = method
        return jsonResponse([{"status": "ok"}])

    monkeypatch.setattr("reader.views.save_changes", fake_save_changes)
    version = {"title": "Genesis", "versionTitle": "Content Move Test", "language": "en", "chapter": []}
    body = urllib.parse.urlencode({"json": json.dumps(version), "apikey": key})

    response = Client(enforce_csrf_checks=True).post(
        "/api/versions", body, content_type="application/x-www-form-urlencoded"
    )

    assert response.status_code == 200, response.content
    assert captured["method"] == "API"
    assert captured["changes"][0]["uid"] == user.id
