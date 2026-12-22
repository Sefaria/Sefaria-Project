"""
The registry sync against real BigQuery. Skipped unless REGISTRY_BIGQUERY_LIVE_PROJECT and
REGISTRY_BIGQUERY_LIVE_DATASET are both set; then it loads synthetic rows for all six tables into that dataset
(which must already exist and whose name must start with "scratch" or end with "_scratch") with Application Default Credentials, and reads every table's row count back.
"""

import os
from unittest import mock

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model

from powered_by import bigquery_sync
from powered_by.models import ApiKey, ApiProject, ApiTierMeterLimit, Project, SubmissionSource
from powered_by.tests.bigquery_sync_test import FakeProfiles

LIVE_PROJECT = os.getenv("REGISTRY_BIGQUERY_LIVE_PROJECT", "")
LIVE_DATASET = os.getenv("REGISTRY_BIGQUERY_LIVE_DATASET", "")

pytestmark = pytest.mark.skipif(
    not (LIVE_PROJECT and LIVE_DATASET),
    reason="Set REGISTRY_BIGQUERY_LIVE_PROJECT and REGISTRY_BIGQUERY_LIVE_DATASET to run against real BigQuery.",
)

LIVE_PROFILES = FakeProfiles(
    [
        {"id": 9001, "settings": {"developer_enabled": True, "developer_profile": {"termsAccepted": True}}},
        {"id": 9002, "settings": {"developer_enabled": False}},
    ]
)


@pytest.fixture
def synthetic_registry(db):
    owner = get_user_model().objects.create_user("live-fake-owner", "fake-owner@example.com", "pw")
    profile = Project.objects.create(
        submission_source=SubmissionSource.DEVELOPER_SETTINGS,
        owner=owner,
        project_name="Fake Live Project",
        purpose="research",
    )
    api_project = ApiProject.objects.create(profile=profile, owner=owner)
    ApiKey.objects.create(project=api_project, label="fake key")
    ApiKey.objects.create(project=api_project, label="fake key two")
    # Migrations seed this table, so delete it to make one table load empty.
    ApiTierMeterLimit.objects.all().delete()
    with mock.patch.object(bigquery_sync, "_profiles_collection", return_value=LIVE_PROFILES):
        yield


def count_rows(session, table):
    response = session.post(
        f"{bigquery_sync.API_ROOT}/projects/{LIVE_PROJECT}/queries",
        json={
            "query": f"SELECT COUNT(*) FROM `{LIVE_PROJECT}.{LIVE_DATASET}.{table}`",
            "useLegacySql": False,
            "location": "US",
            "timeoutMs": 60000,
        },
        timeout=bigquery_sync.HTTP_TIMEOUT,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body.get("jobComplete"), f"count query for {table} did not finish: {body}"
    return int(body["rows"][0]["f"][0]["v"])


def live_target_problem(project, dataset):
    """Why this project and dataset must not be loaded into (a load replaces every table in it), or "" if it is safe."""
    if not (dataset.startswith("scratch") or dataset.endswith("_scratch")):
        return f'REGISTRY_BIGQUERY_LIVE_DATASET is "{dataset}": it must start with "scratch" or end with "_scratch".'
    app_project = getattr(settings, "REGISTRY_BIGQUERY_PROJECT", "")
    app_dataset = getattr(settings, "REGISTRY_BIGQUERY_DATASET", "")
    if dataset == app_dataset:
        return f'REGISTRY_BIGQUERY_LIVE_DATASET "{dataset}" is the app\'s REGISTRY_BIGQUERY_DATASET.'
    if (project, dataset) == (app_project, app_dataset):
        return f'REGISTRY_BIGQUERY_LIVE_PROJECT and dataset "{project}.{dataset}" are the app\'s real registry tables.'
    return ""


def test_live_load_reads_back_every_row_count(synthetic_registry):
    # A load replaces whole tables (WRITE_TRUNCATE), so this must never be pointed at the real dataset.
    problem = live_target_problem(LIVE_PROJECT, LIVE_DATASET)
    if problem:
        pytest.fail(f"{problem} Refusing to replace the tables in it.")
    session = bigquery_sync.authorized_session()
    loader = bigquery_sync.Loader(session, LIVE_PROJECT, LIVE_DATASET, "US")

    sent = bigquery_sync.sync(loader)

    assert sorted(sent) == sorted(bigquery_sync.TABLES)
    assert sent["api_tier_meter_limits"] == 0
    assert sent["api_keys"] == 2
    assert sent["developer_profiles"] == 2
    for table, expected in sent.items():
        assert count_rows(session, table) == expected, table
