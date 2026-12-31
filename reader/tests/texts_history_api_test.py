"""Regression tests for the text history summary API (`/api/history/<tref>`)."""

import json
from datetime import datetime
from types import SimpleNamespace
from unittest import mock

import mongomock
import pytest
from django.test import RequestFactory

from reader.views import texts_history_api

SCT = "Sefaria Community Translation"


def _record(ref, rev_type, user, day, version="Test Version", language="en"):
    return {
        "ref": ref,
        "rev_type": rev_type,
        "user": user,
        "date": datetime(2026, 1, day),
        "version": version,
        "language": language,
    }


@pytest.fixture
def history():
    """An isolated `history` collection, with the ref and user lookups stubbed out."""
    db = mongomock.MongoClient().test
    with (
        mock.patch("reader.views.db", db),
        mock.patch("reader.views.Ref") as ref_class,
        mock.patch(
            "reader.views.User.objects.get", side_effect=lambda id: SimpleNamespace(first_name="User", last_name=id)
        ),
        mock.patch("reader.views.user_link", side_effect=lambda uid: f"/profile/{uid}"),
    ):
        ref_class.side_effect = lambda tref: SimpleNamespace(normal=lambda: tref)
        yield db.history


def _get(*args):
    response = texts_history_api(RequestFactory().get("/api/history/"), *args)
    assert response.status_code == 200
    return json.loads(response.content)


def _names(group):
    return {entry["name"] for entry in group}


def test_groups_contributors_and_reports_latest_date(history):
    history.insert_many(
        [
            _record("Genesis 1:1", "add text", 1, day=2),
            _record("Genesis 1:2", "edit text", 2, day=9),
            _record("Genesis 1:2", "review", 3, day=5),
            _record("Genesis 1:3", "add text", 4, day=4, version=SCT),
            _record("Genesis 10:1", "edit text", 5, day=20),  # another chapter
        ]
    )

    data = _get("Genesis 1")

    assert data["copiers"] == [{"name": "User 1", "link": "/profile/1"}]
    assert _names(data["editors"]) == {"User 2"}
    assert _names(data["reviewers"]) == {"User 3"}
    assert _names(data["translators"]) == {"User 4"}
    # The latest date, which is neither the first nor the last record inserted
    assert data["lastUpdated"] == "2026-01-09T00:00:00"


def test_versioned_route_filters_by_language_and_version(history):
    history.insert_many(
        [
            _record("Genesis 1:1", "edit text", 1, day=2),
            _record("Genesis 1:1", "edit text", 2, day=3, version="Other Version"),
            _record("Genesis 1:1", "edit text", 3, day=4, language="he"),
        ]
    )

    data = _get("Genesis 1", "en", "Test_Version")

    assert _names(data["editors"]) == {"User 1"}
    assert data["lastUpdated"] == "2026-01-02T00:00:00"


def test_text_without_history(history):
    assert _get("Genesis 1") == {
        "copiers": [],
        "translators": [],
        "editors": [],
        "reviewers": [],
        "lastUpdated": "Unknown",
    }
