"""
The registry sync to BigQuery: what each table holds, that no key value, email, name or typed text leaves the
database, the load job it sends, and that the command does nothing until it is configured.
"""

import json
from datetime import UTC, datetime
from io import StringIO
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import override_settings

from powered_by import bigquery_sync
from powered_by.models import ApiKey, ApiProject, Project, SubmissionSource

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)

SECRETS = (
    "owner@example.com",
    "creator@example.com",
    "contact@example.com",
    "Ada Lovelace",
    "Secret Project Name",
    "A description someone typed",
    "https://secret.example.org",
    "https://github.com/secret/repo",
    "My production key",
    "Something else I typed",
    "I read the source",
    "Staff note",
    "Other: about 12,345",
    "Typed tool",
    "Secret Org Ltd",
    "Chief Typist",
)


class FakeCursor(list):
    def sort(self, field, direction):
        return FakeCursor(sorted(self, key=lambda d: d[field], reverse=direction < 0))


class FakeProfiles:
    def __init__(self, docs):
        self.docs = docs
        self.query = None

    def find(self, query, fields):
        self.query = query
        return FakeCursor(self.docs)


PROFILES = FakeProfiles(
    [
        {
            "id": 7,
            "settings": {
                "developer_enabled": True,
                "developer_profile": {
                    "developerName": "Ada Lovelace",
                    "description": "A description someone typed",
                    "additionalEmail": "owner@example.com",
                    "termsAccepted": True,
                    "developerNews": True,
                    "technicalLevel": "somewhat",
                },
            },
        },
        {"id": 3, "settings": {"developer_enabled": False}},
        {"id": 9, "settings": {"developer_profile": {"termsAccepted": True, "notADeveloper": True}}},
    ]
)


@pytest.fixture
def registry(db):
    owner = get_user_model().objects.create_user("dev", "owner@example.com", "pw")
    profile = Project.objects.create(
        submission_source=SubmissionSource.DEVELOPER_SETTINGS,
        owner=owner,
        creator="Ada Lovelace",
        creator_email="creator@example.com",
        project_name="Secret Project Name",
        project_desc="A description someone typed",
        project_link="https://secret.example.org",
        project_source_code="https://github.com/secret/repo",
        project_category="learning,ai,Typed tool",
        project_reach="Other: about 12,345",
        sefaria_tools_used=["Typed tool"],
        anything_else="Something else I typed",
        found_sefaria="I read the source",
        notes="Staff note",
        purpose="research",
        vibe_coded=True,
        show_name=True,
        has_donate_link=True,
        technical_level="very",
        is_developer=True,
        organization="Secret Org Ltd",
        job_title="Chief Typist",
    )
    api_project = ApiProject.objects.create(profile=profile, owner=owner, contact_email="contact@example.com")
    key = ApiKey.objects.create(project=api_project, label="My production key", allowed_origins=["secret.example.org"])
    revoked = ApiKey.objects.create(project=api_project, label="old", revoked_at=NOW)
    with mock.patch.object(bigquery_sync, "_profiles_collection", return_value=PROFILES):
        yield {"owner": owner, "profile": profile, "api_project": api_project, "key": key, "revoked": revoked}


def take(registry):
    return bigquery_sync.snapshot(now=NOW)


def test_rows_match_their_schema_exactly(registry):
    for table, (_, schema, rows) in take(registry).items():
        columns = [f["name"] for f in schema]
        assert len(columns) == len(set(columns)), table
        assert rows, table
        for row in rows:
            assert sorted(row) == sorted(columns), table


def test_no_key_value_email_name_or_typed_text_is_sent(registry):
    sent = json.dumps({table: rows for table, (_, _, rows) in take(registry).items()})
    for key in ApiKey.objects.all():
        assert key.key not in sent
        assert key.key[: 4 + 6] not in sent  # the displayed prefix
    assert "sfr_" not in sent
    for text in SECRETS:
        assert text not in sent, text


def test_api_projects_and_keys_carry_the_ids_events_and_logs_use(registry):
    tables = take(registry)
    (api_project,) = tables["api_projects"][2]
    assert api_project == {
        "api_project_id": registry["api_project"].id,
        "profile_id": registry["profile"].id,
        "owner_user_id": registry["owner"].id,
        "tier": "developer",
        "created_at": registry["api_project"].created_at.isoformat(),
        "updated_at": registry["api_project"].updated_at.isoformat(),
        "deleted_at": None,
        "synced_at": NOW.isoformat(),
    }
    keys = {row["key_id"]: row for row in tables["api_keys"][2]}
    key = keys[str(registry["key"].id)]
    assert key["api_project_id"] == registry["api_project"].id
    assert key["restricted_to_website"] is True
    assert key["allowed_domain_count"] == 1
    assert keys[str(registry["revoked"].id)]["revoked_at"] == NOW.isoformat()
    assert keys[str(registry["revoked"].id)]["restricted_to_website"] is False


def test_projects_keep_fixed_choices_and_drop_typed_ones(registry):
    (project,) = take(registry)["projects"][2]
    assert project["profile_id"] == registry["profile"].id
    assert project["owner_user_id"] == registry["owner"].id
    assert project["purpose"] == "research"
    assert project["categories"] == ["learning", "ai"]
    assert project["monthly_users"] == "other"
    assert project["has_website"] is True
    assert project["has_source_code"] is True
    assert project["built_with_ai"] is True
    assert project["show_name"] is True
    assert project["added_donate_link"] is True
    assert project["technical_level"] == "very"
    assert project["is_developer"] is True


def test_monthly_users_keeps_the_forms_choices():
    assert [bigquery_sync._monthly_users(v) for v in ("poc", "10", "100", "1000", "", None, "about 50")] == [
        "poc",
        "10",
        "100",
        "1000",
        None,
        None,
        "other",
    ]


def test_developer_profiles_keep_answers_not_identity(registry):
    rows = take(registry)["developer_profiles"][2]
    assert [r["user_id"] for r in rows] == [3, 7, 9]
    by_id = {r["user_id"]: r for r in rows}
    assert by_id[7]["technical_level"] == "somewhat"
    assert by_id[7]["developer_news"] is True
    assert by_id[7]["developer_enabled"] is True
    assert by_id[3]["has_profile"] is False
    assert by_id[3]["developer_news"] is None
    assert by_id[9]["not_a_developer"] is True
    assert by_id[9]["technical_level"] is None


def test_developer_profiles_ignore_values_off_the_list():
    profiles = FakeProfiles([{"id": 1, "settings": {"developer_profile": {"technicalLevel": "Ada Lovelace"}}}])
    (row,) = bigquery_sync.developer_profile_rows(profiles)
    assert row["technical_level"] is None


class FakeResponse:
    def __init__(self, body, status_code=200):
        self.body = body
        self.status_code = status_code
        self.text = json.dumps(body)

    def json(self):
        return self.body


class FakeSession:
    def __init__(self, states=("RUNNING", "DONE"), error=None):
        self.posts = []
        self.gets = []
        self.states = list(states)
        self.error = error

    def _job(self):
        status = {"state": self.states.pop(0)}
        if status["state"] == "DONE" and self.error:
            status["errorResult"] = {"message": self.error}
        return FakeResponse({"jobReference": {"jobId": "job1"}, "status": status})

    def post(self, url, data, headers):
        self.posts.append((url, data, headers))
        return self._job()

    def get(self, url, params):
        self.gets.append((url, params))
        return self._job()


def parts(data, headers):
    boundary = headers["Content-Type"].split("boundary=")[1]
    chunks = data.decode().split(f"--{boundary}")
    meta = json.loads(chunks[1].split("\r\n\r\n", 1)[1])
    rows = [json.loads(line) for line in chunks[2].split("\r\n\r\n", 1)[1].strip().splitlines()]
    return meta, rows


def test_load_replaces_the_table_and_waits_for_the_job():
    session = FakeSession()
    loader = bigquery_sync.Loader(session, "proj", "registry", "US", poll_seconds=0)
    schema = [{"name": "a", "type": "INTEGER", "mode": "NULLABLE"}]
    loader.load("api_tiers", "Tiers", schema, [{"a": 1}, {"a": 2}])

    ((url, data, headers),) = session.posts
    assert url == "https://bigquery.googleapis.com/upload/bigquery/v2/projects/proj/jobs?uploadType=multipart"
    meta, rows = parts(data, headers)
    load = meta["configuration"]["load"]
    assert load["destinationTable"] == {"projectId": "proj", "datasetId": "registry", "tableId": "api_tiers"}
    assert load["writeDisposition"] == "WRITE_TRUNCATE"
    assert load["sourceFormat"] == "NEWLINE_DELIMITED_JSON"
    assert load["schema"] == {"fields": schema}
    assert meta["jobReference"]["location"] == "US"
    assert rows == [{"a": 1}, {"a": 2}]
    assert session.gets == [("https://bigquery.googleapis.com/bigquery/v2/projects/proj/jobs/job1", {"location": "US"})]


def test_a_failed_load_raises():
    loader = bigquery_sync.Loader(FakeSession(states=("DONE",), error="Access Denied"), "p", "d", "US")
    with pytest.raises(bigquery_sync.BigQueryError, match="Access Denied"):
        loader.load("api_tiers", "", [], [])


def test_an_http_error_raises():
    session = FakeSession()
    session.post = lambda *a, **k: FakeResponse({"error": "forbidden"}, status_code=403)
    loader = bigquery_sync.Loader(session, "p", "d", "US")
    with pytest.raises(bigquery_sync.BigQueryError, match="403"):
        loader.load("api_tiers", "", [], [])


def test_sync_loads_every_table(registry):
    session = FakeSession(states=["DONE"] * len(bigquery_sync.TABLES))
    counts = bigquery_sync.sync(bigquery_sync.Loader(session, "p", "d", "US"), now=NOW)
    assert sorted(counts) == sorted(bigquery_sync.TABLES)
    assert counts["api_keys"] == 2
    assert counts["developer_profiles"] == 3


def run(*args):
    out = StringIO()
    call_command("sync_registry_to_bigquery", *args, stdout=out)
    return out.getvalue()


@override_settings(REGISTRY_BIGQUERY_PROJECT="", REGISTRY_BIGQUERY_DATASET="")
def test_the_command_does_nothing_until_configured(registry):
    with mock.patch.object(bigquery_sync, "authorized_session") as session:
        assert "Registry sync is off" in run()
    session.assert_not_called()


@override_settings(REGISTRY_BIGQUERY_PROJECT="p", REGISTRY_BIGQUERY_DATASET="d")
def test_the_command_syncs_when_configured(registry):
    fake = FakeSession(states=["DONE"] * 2)
    with mock.patch.object(bigquery_sync, "authorized_session", return_value=fake) as session:
        out = run("--table", "api_projects", "--table", "api_keys")
    session.assert_called_once_with("")
    assert "p.d.api_keys: 2 row(s)" in out
    assert "Synced 2 table(s) to p.d." in out


def test_dry_run_sends_nothing(registry):
    with mock.patch.object(bigquery_sync, "authorized_session") as session:
        out = run("--dry-run", "--table", "api_keys")
    session.assert_not_called()
    assert "api_keys: 2 row(s)" in out
    assert registry["key"].key not in out
