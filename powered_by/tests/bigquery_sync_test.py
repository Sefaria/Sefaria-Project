"""
The registry sync to BigQuery: what each table holds, that no key value, email, name or typed text leaves the
database, the load job it sends, and that the command does nothing until it is configured.
"""

import json
import logging
import types
from datetime import UTC, datetime
from io import StringIO
from unittest import mock

import pytest
import requests
from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from google.auth.exceptions import DefaultCredentialsError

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
        self.timeouts = []

    def _job(self):
        status = {"state": self.states.pop(0)}
        if status["state"] == "DONE" and self.error:
            status["errorResult"] = {"message": self.error}
        return FakeResponse({"jobReference": {"jobId": "job1"}, "status": status})

    def post(self, url, data, headers, timeout=None):
        self.timeouts.append(timeout)
        self.posts.append((url, data, headers))
        return self._job()

    def get(self, url, params, timeout=None):
        self.timeouts.append(timeout)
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


@override_settings(REGISTRY_BIGQUERY_PROJECT="p", REGISTRY_BIGQUERY_DATASET="d")
def test_command_credentials_failure_is_a_command_error(registry):
    for error, match in [
        (DefaultCredentialsError("no ADC"), "Application Default Credentials"),
        (FileNotFoundError("key.json"), "REGISTRY_BIGQUERY_CREDENTIALS_FILE"),
    ]:
        with (
            mock.patch.object(bigquery_sync, "authorized_session", side_effect=error),
            pytest.raises(CommandError, match=match),
        ):
            run()


def test_dry_run_sends_nothing(registry):
    with mock.patch.object(bigquery_sync, "authorized_session") as session:
        out = run("--dry-run", "--table", "api_keys")
    session.assert_not_called()
    assert "api_keys: 2 row(s)" in out
    assert registry["key"].key not in out


# Hardening: timeouts, retries, the time budget, one table at a time, small data fixes.


class ScriptedSession(FakeSession):
    """Answers each call from a script of statuses (or exceptions), then DONE."""

    def __init__(self, script):
        super().__init__(states=["DONE"] * 10)
        self.script = list(script)

    def _job(self):
        step = self.script.pop(0) if self.script else 200
        if isinstance(step, Exception):
            raise step
        if step != 200:
            return FakeResponse({"error": step}, status_code=step)
        return super()._job()


@pytest.fixture
def no_sleep():
    with mock.patch.object(bigquery_sync.time, "sleep") as sleep:
        yield sleep


def test_timeout_every_call_passes_one(no_sleep):
    session = FakeSession(states=("RUNNING", "RUNNING", "DONE"))
    bigquery_sync.Loader(session, "p", "d", "US", poll_seconds=0).load("api_tiers", "", [], [])
    assert len(session.timeouts) == 3
    assert set(session.timeouts) == {bigquery_sync.HTTP_TIMEOUT}
    assert bigquery_sync.HTTP_TIMEOUT == (10, 120)


def test_retry_a_503_then_200_succeeds(no_sleep):
    session = ScriptedSession([503])
    bigquery_sync.Loader(session, "p", "d", "US", poll_seconds=0).load("api_tiers", "", [], [])
    assert len(session.posts) == 2
    no_sleep.assert_called()


def test_retry_a_connection_error_then_200_succeeds(no_sleep):
    session = ScriptedSession([requests.ConnectionError("reset")])
    bigquery_sync.Loader(session, "p", "d", "US", poll_seconds=0).load("api_tiers", "", [], [])
    assert len(session.posts) == 2


def test_retry_a_409_on_insert_is_polled_not_failed(no_sleep):
    session = ScriptedSession([409])
    session.states = ["DONE"]
    bigquery_sync.Loader(session, "p", "d", "US", poll_seconds=0).load("api_tiers", "", [], [])
    assert len(session.posts) == 1
    ((url, _),) = session.gets
    assert url.startswith("https://bigquery.googleapis.com/bigquery/v2/projects/p/jobs/registry_sync_api_tiers_")


def test_retry_a_poll_503_then_200_succeeds(no_sleep):
    session = ScriptedSession([200, 503])
    session.states = ["RUNNING", "DONE"]
    bigquery_sync.Loader(session, "p", "d", "US", poll_seconds=0).load("api_tiers", "", [], [])
    assert len(session.posts) == 1
    assert len(session.gets) == 2


def test_retry_every_attempt_a_connection_error_ends_in_a_bigquery_error(no_sleep):
    session = ScriptedSession([requests.ConnectionError("down")] * 10)
    with pytest.raises(bigquery_sync.BigQueryError, match="Could not reach BigQuery"):
        bigquery_sync.Loader(session, "p", "d", "US", poll_seconds=0).load("api_tiers", "", [], [])
    assert len(session.posts) == bigquery_sync.MAX_RETRIES + 1


def test_retry_a_400_on_the_poll_is_not_retried(no_sleep):
    session = ScriptedSession([200, 400])
    session.states = ["RUNNING", "DONE"]
    with pytest.raises(bigquery_sync.BigQueryError, match="400"):
        bigquery_sync.Loader(session, "p", "d", "US", poll_seconds=0).load("api_tiers", "", [], [])
    assert len(session.gets) == 1


def test_retry_a_409_polls_the_job_id_the_insert_sent(no_sleep):
    session = ScriptedSession([409])
    session.states = ["DONE"]
    bigquery_sync.Loader(session, "p", "d", "US", poll_seconds=0).load("api_tiers", "", [], [])
    ((_, data, headers),) = session.posts
    meta, _ = parts(data, headers)
    ((url, _),) = session.gets
    assert url.rsplit("/", 1)[1] == meta["jobReference"]["jobId"]


def test_retry_a_400_is_not_retried(no_sleep):
    session = ScriptedSession([400])
    with pytest.raises(bigquery_sync.BigQueryError, match="400"):
        bigquery_sync.Loader(session, "p", "d", "US", poll_seconds=0).load("api_tiers", "", [], [])
    assert len(session.posts) == 1
    no_sleep.assert_not_called()


def test_retry_gives_up_after_the_cap_with_one_clear_error(no_sleep):
    session = ScriptedSession([503] * 10)
    with pytest.raises(bigquery_sync.BigQueryError, match="503"):
        bigquery_sync.Loader(session, "p", "d", "US", poll_seconds=0).load("api_tiers", "", [], [])
    assert len(session.posts) == bigquery_sync.MAX_RETRIES + 1
    assert max(c.args[0] for c in no_sleep.call_args_list) <= bigquery_sync.RETRY_WAIT_CAP


def test_retry_a_request_error_becomes_a_bigquery_error(no_sleep):
    session = ScriptedSession([requests.exceptions.InvalidURL("bad")])
    with pytest.raises(bigquery_sync.BigQueryError, match="bad"):
        bigquery_sync.Loader(session, "p", "d", "US", poll_seconds=0).load("api_tiers", "", [], [])


def test_budget_a_stalled_session_ends_in_a_bigquery_error_before_the_deadline():
    clock = [1000.0]
    deadline = clock[0] + 300
    seen = []

    def sleep(seconds):
        seen.append(("sleep", seconds, deadline - clock[0]))
        clock[0] += seconds

    fake_time = types.SimpleNamespace(monotonic=lambda: clock[0], sleep=sleep)

    class StalledSession:
        def post(self, url, data, headers, timeout=None):
            seen.append(("post", timeout, deadline - clock[0]))
            clock[0] += timeout[1]  # every call waits out its whole read timeout
            raise requests.Timeout("stalled")

    loader = bigquery_sync.Loader(StalledSession(), "p", "d", "US", run_seconds=300)
    with (
        mock.patch.object(bigquery_sync, "time", fake_time),
        pytest.raises(bigquery_sync.BigQueryError, match="api_tiers"),
    ):
        loader.load("api_tiers", "", [], [])

    assert clock[0] <= deadline
    assert len([step for step in seen if step[0] == "post"]) > 1
    for kind, wait, left in seen:
        assert (wait[1] if kind == "post" else wait) <= left, (kind, wait, left)


def test_empty_table_still_sends_a_valid_load_request(no_sleep):
    session = FakeSession()
    schema = [{"name": "a", "type": "INTEGER", "mode": "NULLABLE"}]
    bigquery_sync.Loader(session, "p", "d", "US", poll_seconds=0).load("api_tiers", "Tiers", schema, [])
    ((_, data, headers),) = session.posts
    meta, rows = parts(data, headers)
    assert meta["configuration"]["load"]["schema"] == {"fields": schema}
    assert rows == []


def test_payload_size_is_logged_per_table(caplog, no_sleep):
    with caplog.at_level(logging.INFO, logger="powered_by.bigquery_sync"):
        bigquery_sync.Loader(FakeSession(), "p", "d", "US", poll_seconds=0).load("api_tiers", "", [], [{"a": 1}])
    assert any("api_tiers" in r.getMessage() and "bytes" in r.getMessage() for r in caplog.records)


def project_with_status(registry, status):
    """The project row as the sync sees it, with a status the database's check constraint would not let us store."""
    row = Project.objects.filter(pk=registry["profile"].pk).values()[0]
    row["status"] = status
    queryset = mock.MagicMock()
    queryset.order_by.return_value.values.return_value.iterator.return_value = iter([row])
    with mock.patch.object(bigquery_sync.Project, "objects", queryset):
        (project,) = bigquery_sync.project_rows()
    return project


def test_link_status_outside_the_fixed_choices_becomes_null(registry):
    assert project_with_status(registry, "Ada Lovelace was here")["link_status"] is None
    assert project_with_status(registry, "dead")["link_status"] == "dead"


def test_project_technical_level_outside_the_form_choices_becomes_null(registry):
    for value in ("Ada Lovelace", "", None):
        Project.objects.filter(pk=registry["profile"].pk).update(technical_level=value)
        (project,) = bigquery_sync.project_rows()
        assert project["technical_level"] is None
    for value in ("very", "somewhat", "not"):
        Project.objects.filter(pk=registry["profile"].pk).update(technical_level=value)
        (project,) = bigquery_sync.project_rows()
        assert project["technical_level"] == value


def test_profile_without_id_is_skipped_without_error():
    class Cursor(list):
        def sort(self, field, direction):
            return self

    class Profiles:
        def find(self, query, fields):
            return Cursor(
                [{"settings": {"developer_enabled": True}}, {"id": 4, "settings": {"developer_enabled": True}}]
            )

    rows = list(bigquery_sync.developer_profile_rows(Profiles()))
    assert [r["user_id"] for r in rows] == [4]


def test_profile_with_non_int_id_is_skipped():
    class Cursor(list):
        def sort(self, field, direction):
            return self

    class Profiles:
        def find(self, query, fields):
            return Cursor(
                [
                    {"id": "abc", "settings": {"developer_enabled": True}},
                    {"id": True, "settings": {"developer_enabled": True}},
                    {"id": 4.5, "settings": {"developer_enabled": True}},
                    {"id": 4, "settings": {"developer_enabled": True}},
                ]
            )

    rows = list(bigquery_sync.developer_profile_rows(Profiles()))
    assert [r["user_id"] for r in rows] == [4]


def test_load_order_puts_parents_first():
    assert list(bigquery_sync.TABLES) == [
        "api_tiers",
        "api_tier_meter_limits",
        "projects",
        "api_projects",
        "api_keys",
        "developer_profiles",
    ]


def test_one_table_at_a_time_the_loader_gets_one_before_the_next_is_built():
    events = []

    def source(name):
        def rows():
            events.append(f"built {name}")
            yield {"a": 1}

        return rows

    tables = {name: ("d", [], source(name)) for name in ("first", "second")}

    class Loader:
        def start_run(self):
            pass

        def load(self, table, description, schema, rows):
            events.append(f"loaded {table}")

    with mock.patch.object(bigquery_sync, "TABLES", tables):
        assert bigquery_sync.sync(Loader(), now=NOW) == {"first": 1, "second": 1}
    assert events == ["built first", "loaded first", "built second", "loaded second"]


def test_dry_run_builds_table_b_only_after_table_a_is_reported():
    events = []

    def source(name):
        def rows():
            events.append(f"built {name}")
            yield {"a": 1}

        return rows

    tables = {name: ("d", [], source(name)) for name in ("first", "second", "third")}

    class RecordingOut:
        def write(self, text):
            if "row(s)" in text:
                events.append(f"reported {text.split(':')[0]}")

        def flush(self):
            pass

    with mock.patch.object(bigquery_sync, "TABLES", tables):
        call_command("sync_registry_to_bigquery", "--dry-run", stdout=RecordingOut())
    assert events == [
        "built first",
        "reported first",
        "built second",
        "reported second",
        "built third",
        "reported third",
    ]


# REGISTRY_BIGQUERY_TABLES: which tables the sync covers.


@override_settings(REGISTRY_BIGQUERY_TABLES="")
def test_table_list_empty_means_all_six():
    assert bigquery_sync.enabled_tables() == list(bigquery_sync.TABLES)
    assert len(bigquery_sync.enabled_tables()) == 6
    assert "developer_profiles" in bigquery_sync.enabled_tables()


@override_settings(REGISTRY_BIGQUERY_TABLES="api_keys, api_tiers")
def test_table_list_narrows_in_load_order():
    assert bigquery_sync.enabled_tables() == ["api_tiers", "api_keys"]


@override_settings(REGISTRY_BIGQUERY_TABLES="api_keys,nope")
def test_table_list_unknown_name_errors_naming_the_valid_tables():
    with pytest.raises(ImproperlyConfigured, match="nope") as error:
        bigquery_sync.enabled_tables()
    for table in bigquery_sync.TABLES:
        assert table in str(error.value)


@override_settings(REGISTRY_BIGQUERY_PROJECT="p", REGISTRY_BIGQUERY_DATASET="d", REGISTRY_BIGQUERY_TABLES="api_keys")
def test_table_list_command_syncs_only_the_enabled_tables(registry):
    fake = FakeSession(states=["DONE"])
    with mock.patch.object(bigquery_sync, "authorized_session", return_value=fake):
        out = run()
    assert "Synced 1 table(s) to p.d." in out
    assert len(fake.posts) == 1


@override_settings(REGISTRY_BIGQUERY_PROJECT="p", REGISTRY_BIGQUERY_DATASET="d", REGISTRY_BIGQUERY_TABLES="api_keys")
def test_table_list_table_outside_the_list_errors_naming_the_setting(registry):
    with (
        mock.patch.object(bigquery_sync, "authorized_session") as session,
        pytest.raises(CommandError, match="REGISTRY_BIGQUERY_TABLES"),
    ):
        run("--table", "api_projects")
    session.assert_not_called()


@override_settings(REGISTRY_BIGQUERY_TABLES="api_keys,api_projects")
def test_table_list_dry_run_honours_the_list(registry):
    out = run("--dry-run")
    assert "api_keys: 2 row(s)" in out
    assert "api_projects: 1 row(s)" in out
    assert "api_tiers" not in out
    with pytest.raises(CommandError, match="REGISTRY_BIGQUERY_TABLES"):
        run("--dry-run", "--table", "api_tiers")


@override_settings(REGISTRY_BIGQUERY_PROJECT="", REGISTRY_BIGQUERY_DATASET="", REGISTRY_BIGQUERY_TABLES="nope")
def test_command_order_when_off_it_never_reads_the_table_list():
    assert "Registry sync is off" in run()


@override_settings(REGISTRY_BIGQUERY_PROJECT="p", REGISTRY_BIGQUERY_DATASET="d", REGISTRY_BIGQUERY_TABLES="nope")
def test_command_order_when_on_a_bad_table_list_still_fails():
    with pytest.raises(CommandError, match="nope"):
        run()


def test_unknown_table_name_raises_instead_of_being_skipped():
    with pytest.raises(ValueError, match="nope"):
        list(bigquery_sync.iter_snapshot(["api_keys", "nope"]))
    loader = mock.Mock()
    with pytest.raises(ValueError, match="nope"):
        bigquery_sync.sync(loader, ["nope"])
    loader.load.assert_not_called()


GOLDEN = {
    "api_tiers": [
        {
            "name": "Developer",
            "per_minute_per_project": 600,
            "synced_at": "2026-11-30T12:00:00+00:00",
            "tier": "developer",
        },
        {
            "name": "Internal",
            "per_minute_per_project": 60000,
            "synced_at": "2026-11-30T12:00:00+00:00",
            "tier": "internal",
        },
        {"name": "MCP server", "per_minute_per_project": 6000, "synced_at": "2026-11-30T12:00:00+00:00", "tier": "mcp"},
        {
            "name": "Partner",
            "per_minute_per_project": 6000,
            "synced_at": "2026-11-30T12:00:00+00:00",
            "tier": "partner",
        },
    ],
    "api_tier_meter_limits": [
        {
            "meter": "general",
            "monthly_per_project": 1000000,
            "synced_at": "2026-11-30T12:00:00+00:00",
            "tier": "developer",
        },
        {
            "meter": "semantic",
            "monthly_per_project": 100000,
            "synced_at": "2026-11-30T12:00:00+00:00",
            "tier": "developer",
        },
        {
            "meter": "general",
            "monthly_per_project": 300000000,
            "synced_at": "2026-11-30T12:00:00+00:00",
            "tier": "internal",
        },
        {
            "meter": "semantic",
            "monthly_per_project": 100000000,
            "synced_at": "2026-11-30T12:00:00+00:00",
            "tier": "internal",
        },
        {
            "meter": "general",
            "monthly_per_project": 10000000,
            "synced_at": "2026-11-30T12:00:00+00:00",
            "tier": "mcp",
        },
        {
            "meter": "semantic",
            "monthly_per_project": 1000000,
            "synced_at": "2026-11-30T12:00:00+00:00",
            "tier": "mcp",
        },
        {
            "meter": "general",
            "monthly_per_project": 10000000,
            "synced_at": "2026-11-30T12:00:00+00:00",
            "tier": "partner",
        },
        {
            "meter": "semantic",
            "monthly_per_project": 1000000,
            "synced_at": "2026-11-30T12:00:00+00:00",
            "tier": "partner",
        },
    ],
    "projects": [
        {
            "added_donate_link": True,
            "added_logo": False,
            "built_with_ai": True,
            "categories": ["learning", "ai"],
            "consent_withdrawn_at": None,
            "created_at": "<ts>",
            "deleted_at": None,
            "featured": False,
            "has_source_code": True,
            "has_website": True,
            "is_buggy": False,
            "is_developer": True,
            "is_published": True,
            "link_status": "unknown",
            "monthly_users": "other",
            "owner_user_id": "<id>",
            "profile_id": "<id>",
            "purpose": "research",
            "request_not_to_publish": False,
            "show_name": True,
            "submission_date": None,
            "submission_source": "developer_settings",
            "synced_at": "2026-11-30T12:00:00+00:00",
            "technical_level": "very",
            "updated_at": "<ts>",
        }
    ],
    "api_projects": [
        {
            "api_project_id": "<id>",
            "created_at": "<ts>",
            "deleted_at": None,
            "owner_user_id": "<id>",
            "profile_id": "<id>",
            "synced_at": "2026-11-30T12:00:00+00:00",
            "tier": "developer",
            "updated_at": "<ts>",
        }
    ],
    "api_keys": [
        {
            "allowed_domain_count": 1,
            "api_project_id": "<id>",
            "created_at": "<ts>",
            "key_id": "<uuid>",
            "last_used_at": None,
            "restricted_to_website": True,
            "revoked_at": None,
            "synced_at": "2026-11-30T12:00:00+00:00",
        },
        {
            "allowed_domain_count": 0,
            "api_project_id": "<id>",
            "created_at": "<ts>",
            "key_id": "<uuid>",
            "last_used_at": None,
            "restricted_to_website": False,
            "revoked_at": "2026-11-30T12:00:00+00:00",
            "synced_at": "2026-11-30T12:00:00+00:00",
        },
    ],
    "developer_profiles": [
        {
            "developer_enabled": False,
            "developer_news": None,
            "has_profile": False,
            "not_a_developer": None,
            "synced_at": "2026-11-30T12:00:00+00:00",
            "technical_level": None,
            "terms_accepted": None,
            "user_id": 3,
        },
        {
            "developer_enabled": True,
            "developer_news": True,
            "has_profile": True,
            "not_a_developer": None,
            "synced_at": "2026-11-30T12:00:00+00:00",
            "technical_level": "somewhat",
            "terms_accepted": True,
            "user_id": 7,
        },
        {
            "developer_enabled": False,
            "developer_news": False,
            "has_profile": True,
            "not_a_developer": True,
            "synced_at": "2026-11-30T12:00:00+00:00",
            "technical_level": None,
            "terms_accepted": True,
            "user_id": 9,
        },
    ],
}

ID_COLUMNS = ("api_project_id", "profile_id", "owner_user_id")
VARYING_TIMESTAMPS = ("created_at", "updated_at")


def normalised(rows):
    """Ids and timestamps that differ between runs become placeholders; everything else is compared as it is."""
    out = []
    for row in rows:
        row = dict(row)
        for column in ID_COLUMNS:
            if row.get(column) is not None:
                row[column] = "<id>"
        if "key_id" in row:
            row["key_id"] = "<uuid>"
        for column in VARYING_TIMESTAMPS:
            if row.get(column) is not None:
                row[column] = "<ts>"
        out.append(row)
    return out


def test_parity_rows_match_the_rows_before_the_hardening(registry):
    now = {table: normalised(rows) for table, (_, _, rows) in take(registry).items()}
    assert now == GOLDEN


def test_parity_rows_only_link_status_outside_the_choices_changes(registry):
    project = project_with_status(registry, "whatever")
    project["synced_at"] = NOW.isoformat()
    golden = dict(GOLDEN["projects"][0])
    golden["link_status"] = None
    assert normalised([project]) == [golden]
