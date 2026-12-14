"""
Copies the API key registry and the developer answers to BigQuery, so analytics events and request logs, which carry
only ids, can be joined to projects, keys and developers.

Each run replaces every table with a full snapshot (a WRITE_TRUNCATE load job per table): the tables are small, a load
job is free, and a snapshot can't drift the way an incremental copy can.

What leaves the database is listed column by column in TABLES. Nothing else does: never a key's value, an email, a
name, a description, a link, or any other text a person typed. Choices from a fixed list are copied only when they are
on that list.

Off unless REGISTRY_BIGQUERY_PROJECT and REGISTRY_BIGQUERY_DATASET are set.
"""

import json
import logging
import time
import uuid
from datetime import UTC, datetime

import requests
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from google.auth.exceptions import GoogleAuthError

from .developer import ENABLED_SETTING, PROFILE_SETTING, PUBLISH_CATEGORIES
from .models import (
    ApiKey,
    ApiProject,
    ApiTier,
    ApiTierMeterLimit,
    Project,
    Purpose,
    Status,
    SubmissionSource,
    TechnicalLevel,
)

BIGQUERY_SCOPE = "https://www.googleapis.com/auth/bigquery"
API_ROOT = "https://bigquery.googleapis.com/bigquery/v2"
UPLOAD_ROOT = "https://bigquery.googleapis.com/upload/bigquery/v2"

logger = logging.getLogger(__name__)

# The CronJob has activeDeadlineSeconds 1800. The Loader holds one run-level deadline (RUN_DEADLINE, under that), and
# every HTTP call and every retry wait is cut to the time left, so a stalled BigQuery ends the run with a BigQueryError
# before the CronJob would kill it.
HTTP_TIMEOUT = (10, 120)  # connect, read
RETRY_STATUSES = (429, 500, 502, 503, 504)
MAX_RETRIES = 3
RETRY_WAIT_CAP = 10
POLL_DEADLINE = 200
RUN_DEADLINE = 1700


# project_reach holds the publish form's choice, or the number typed under "Other".
MONTHLY_USERS = ("poc", "10", "100", "1000")


def _ts(value):
    return value.isoformat() if value else None


def _field(name, kind, description="", mode="NULLABLE"):
    field = {"name": name, "type": kind, "mode": mode}
    if description:
        field["description"] = description
    return field


def _one_of(value, allowed):
    return value if value in allowed else None


def _monthly_users(value):
    if not value:
        return None
    return value if value in MONTHLY_USERS else "other"


def _categories(value):
    return [c for c in (c.strip() for c in (value or "").split(",")) if c in PUBLISH_CATEGORIES]


SYNCED_AT = _field("synced_at", "TIMESTAMP", "When this snapshot was taken.", "REQUIRED")


def api_project_rows():
    for p in (
        ApiProject.objects.order_by("id")
        .values("id", "profile_id", "owner_id", "tier_id", "created_at", "updated_at", "deleted_at")
        .iterator()
    ):
        yield {
            "api_project_id": p["id"],
            "profile_id": p["profile_id"],
            "owner_user_id": p["owner_id"],
            "tier": p["tier_id"],
            "created_at": _ts(p["created_at"]),
            "updated_at": _ts(p["updated_at"]),
            "deleted_at": _ts(p["deleted_at"]),
        }


def api_key_rows():
    for k in (
        ApiKey.objects.order_by("created_at", "id")
        .values("id", "project_id", "allowed_origins", "created_at", "revoked_at", "last_used_at")
        .iterator()
    ):
        domains = k["allowed_origins"] if isinstance(k["allowed_origins"], list) else []
        yield {
            "key_id": str(k["id"]),
            "api_project_id": k["project_id"],
            "restricted_to_website": bool(domains),
            "allowed_domain_count": len(domains),
            "created_at": _ts(k["created_at"]),
            "revoked_at": _ts(k["revoked_at"]),
            "last_used_at": _ts(k["last_used_at"]),
        }


def api_tier_rows():
    for t in ApiTier.objects.order_by("id").values("id", "name", "per_minute_per_project").iterator():
        yield {"tier": t["id"], "name": t["name"], "per_minute_per_project": t["per_minute_per_project"]}


def api_tier_meter_limit_rows():
    for m in (
        ApiTierMeterLimit.objects.order_by("tier_id", "meter")
        .values("tier_id", "meter", "monthly_per_project")
        .iterator()
    ):
        yield {"tier": m["tier_id"], "meter": m["meter"], "monthly_per_project": m["monthly_per_project"]}


def project_rows():
    columns = [
        "id",
        "owner_id",
        "submission_source",
        "submission_date",
        "created_at",
        "updated_at",
        "purpose",
        "technical_level",
        "is_developer",
        "vibe_coded",
        "project_category",
        "project_reach",
        "project_link",
        "project_source_code",
        "show_name",
        "has_pbs_logo",
        "has_donate_link",
        "status",
        "is_buggy",
        "is_published",
        "featured",
        "request_not_to_publish",
        "consent_withdrawn_at",
        "deleted_at",
    ]
    for p in Project.objects.order_by("id").values(*columns).iterator():
        yield {
            "profile_id": p["id"],
            "owner_user_id": p["owner_id"],
            "submission_source": _one_of(p["submission_source"], SubmissionSource.values),
            "submission_date": _ts(p["submission_date"]),
            "created_at": _ts(p["created_at"]),
            "updated_at": _ts(p["updated_at"]),
            "purpose": _one_of(p["purpose"], Purpose.values),
            "technical_level": _one_of(p["technical_level"], TechnicalLevel.values),
            "is_developer": p["is_developer"],
            "built_with_ai": p["vibe_coded"],
            "categories": _categories(p["project_category"]),
            "monthly_users": _monthly_users(p["project_reach"]),
            "has_website": bool(p["project_link"]),
            "has_source_code": bool(p["project_source_code"]),
            "show_name": p["show_name"],
            "added_logo": p["has_pbs_logo"],
            "added_donate_link": p["has_donate_link"],
            "link_status": _one_of(p["status"], Status.values),
            "is_buggy": p["is_buggy"],
            "is_published": p["is_published"],
            "featured": p["featured"],
            "request_not_to_publish": p["request_not_to_publish"],
            "consent_withdrawn_at": _ts(p["consent_withdrawn_at"]),
            "deleted_at": _ts(p["deleted_at"]),
        }


def _profiles_collection():
    from sefaria.system.database import db

    return db.profiles


def developer_profile_rows(profiles=None):
    """The "About you" answers and the developer switch, kept in each account's Mongo profile settings."""
    profiles = _profiles_collection() if profiles is None else profiles
    query = {
        "$or": [
            {f"settings.{ENABLED_SETTING}": {"$exists": True}},
            {f"settings.{PROFILE_SETTING}": {"$exists": True}},
        ]
    }
    fields = {"id": 1, f"settings.{ENABLED_SETTING}": 1, f"settings.{PROFILE_SETTING}": 1}
    for doc in profiles.find(query, fields).sort("id", 1):
        user_id = doc.get("id")
        if not isinstance(user_id, int) or isinstance(user_id, bool):
            continue
        user_settings = doc.get("settings") or {}
        answers = user_settings.get(PROFILE_SETTING)
        answers = answers if isinstance(answers, dict) else {}
        not_a_developer = answers.get("notADeveloper")
        yield {
            "user_id": user_id,
            "developer_enabled": bool(user_settings.get(ENABLED_SETTING)),
            "has_profile": bool(answers),
            "technical_level": _one_of(answers.get("technicalLevel"), TechnicalLevel.values),
            "not_a_developer": not_a_developer if isinstance(not_a_developer, bool) else None,
            "developer_news": bool(answers.get("developerNews")) if answers else None,
            "terms_accepted": bool(answers.get("termsAccepted")) if answers else None,
        }


# table name -> (description, schema, row source). Every column of every row is in the schema, and nothing else.
# The order is the load order: parents first (tiers, then profiles, then api projects, then keys).
TABLES = {
    "api_tiers": (
        "API tiers and their per-minute limit.",
        [
            _field("tier", "STRING", "api_tier.id.", "REQUIRED"),
            _field("name", "STRING"),
            _field("per_minute_per_project", "INTEGER"),
        ],
        api_tier_rows,
    ),
    "api_tier_meter_limits": (
        "Monthly limits per tier and meter.",
        [
            _field("tier", "STRING", "", "REQUIRED"),
            _field("meter", "STRING", "", "REQUIRED"),
            _field("monthly_per_project", "INTEGER"),
        ],
        api_tier_meter_limit_rows,
    ),
    "projects": (
        "Powered by Sefaria profiles (powered_by_project): the project's answers from fixed lists and yes/no "
        "questions only.",
        [
            _field("profile_id", "INTEGER", "powered_by_project.id.", "REQUIRED"),
            _field("owner_user_id", "INTEGER", "auth_user.id of the owner; GA4 user_id."),
            _field("submission_source", "STRING", "formstack | in_the_wild | manual | developer_settings."),
            _field("submission_date", "TIMESTAMP"),
            _field("created_at", "TIMESTAMP"),
            _field("updated_at", "TIMESTAMP"),
            _field("purpose", "STRING", '"What are you building?"'),
            _field(
                "technical_level", "STRING", '"What best describes you?" on the publish form: very | somewhat | not.'
            ),
            _field("is_developer", "BOOLEAN"),
            _field("built_with_ai", "BOOLEAN"),
            _field("categories", "STRING", "Publish form categories.", "REPEATED"),
            _field("monthly_users", "STRING", "poc | 10 | 100 | 1000 | other."),
            _field("has_website", "BOOLEAN"),
            _field("has_source_code", "BOOLEAN"),
            _field("show_name", "BOOLEAN"),
            _field("added_logo", "BOOLEAN"),
            _field("added_donate_link", "BOOLEAN"),
            _field("link_status", "STRING", "live | dead | unknown, from the liveness check."),
            _field("is_buggy", "BOOLEAN"),
            _field("is_published", "BOOLEAN"),
            _field("featured", "BOOLEAN"),
            _field("request_not_to_publish", "BOOLEAN"),
            _field("consent_withdrawn_at", "TIMESTAMP"),
            _field("deleted_at", "TIMESTAMP"),
        ],
        project_rows,
    ),
    "api_projects": (
        "API projects (api_project): the unit that holds keys. GA4 item_id when item_type = 'project'; "
        "nginx logs' sefariaProject.",
        [
            _field("api_project_id", "INTEGER", "api_project.id.", "REQUIRED"),
            _field("profile_id", "INTEGER", "The Powered by profile (projects.profile_id).", "REQUIRED"),
            _field("owner_user_id", "INTEGER", "auth_user.id of the owner; GA4 user_id."),
            _field("tier", "STRING", "api_tiers.tier.", "REQUIRED"),
            _field("created_at", "TIMESTAMP"),
            _field("updated_at", "TIMESTAMP"),
            _field("deleted_at", "TIMESTAMP", "Set when the owner deleted the project."),
        ],
        api_project_rows,
    ),
    "api_keys": (
        "API keys, without their values. GA4 item_id when item_type = 'key'.",
        [
            _field("key_id", "STRING", "powered_by_apikey.id (a UUID).", "REQUIRED"),
            _field("api_project_id", "INTEGER", "api_projects.api_project_id.", "REQUIRED"),
            _field("restricted_to_website", "BOOLEAN", "Limited to the project's website."),
            _field("allowed_domain_count", "INTEGER"),
            _field("created_at", "TIMESTAMP"),
            _field("revoked_at", "TIMESTAMP"),
            _field("last_used_at", "TIMESTAMP"),
        ],
        api_key_rows,
    ),
    "developer_profiles": (
        "Developer settings' About you answers and switch, per account (Mongo profiles).",
        [
            _field("user_id", "INTEGER", "auth_user.id; GA4 user_id.", "REQUIRED"),
            _field("developer_enabled", "BOOLEAN"),
            _field("has_profile", "BOOLEAN", "About you was saved."),
            _field("technical_level", "STRING", "very | somewhat | not."),
            _field("not_a_developer", "BOOLEAN", "The older yes/no answer, on profiles saved before technical_level."),
            _field("developer_news", "BOOLEAN", "Ticked the developer news box."),
            _field("terms_accepted", "BOOLEAN"),
        ],
        developer_profile_rows,
    ),
}


def enabled_tables():
    """The tables REGISTRY_BIGQUERY_TABLES turns on, in load order. Empty or unset means all of them."""
    raw = getattr(settings, "REGISTRY_BIGQUERY_TABLES", "") or ""
    names = [name.strip() for name in raw.split(",") if name.strip()]
    unknown = [name for name in names if name not in TABLES]
    if unknown:
        raise ImproperlyConfigured(
            f"REGISTRY_BIGQUERY_TABLES names unknown table(s) {', '.join(unknown)}. Valid tables: {', '.join(TABLES)}."
        )
    return [table for table in TABLES if table in names] if names else list(TABLES)


def iter_snapshot(tables=None, now=None):
    """Yields (table, description, schema, rows) for every table (or the named ones), one table at a time, in load
    order, with the same synced_at on every row. A table is built only when the caller asks for it."""
    unknown = [name for name in tables or [] if name not in TABLES]
    if unknown:
        raise ValueError(f"Unknown table(s) {', '.join(unknown)}. Valid tables: {', '.join(TABLES)}.")
    synced_at = _ts(now or datetime.now(UTC))
    for table, (description, schema, source) in TABLES.items():
        if tables and table not in tables:
            continue
        rows = [{**row, "synced_at": synced_at} for row in source()]
        yield table, description, [*schema, SYNCED_AT], rows


def snapshot(tables=None, now=None):
    """{table: (description, schema, rows)}: every table at once, for callers that want them all in memory."""
    return {table: (description, schema, rows) for table, description, schema, rows in iter_snapshot(tables, now)}


class SyncNotConfigured(Exception):
    pass


class BigQueryError(Exception):
    pass


def config():
    project = getattr(settings, "REGISTRY_BIGQUERY_PROJECT", "")
    dataset = getattr(settings, "REGISTRY_BIGQUERY_DATASET", "")
    if not project or not dataset:
        raise SyncNotConfigured("Set REGISTRY_BIGQUERY_PROJECT and REGISTRY_BIGQUERY_DATASET to turn the sync on.")
    return {
        "project": project,
        "dataset": dataset,
        "location": getattr(settings, "REGISTRY_BIGQUERY_LOCATION", "") or "US",
        "credentials_file": getattr(settings, "REGISTRY_BIGQUERY_CREDENTIALS_FILE", ""),
    }


def authorized_session(credentials_file=""):
    from google.auth.transport.requests import AuthorizedSession

    if credentials_file:
        from google.oauth2 import service_account

        credentials = service_account.Credentials.from_service_account_file(credentials_file, scopes=[BIGQUERY_SCOPE])
    else:
        import google.auth

        credentials, _ = google.auth.default(scopes=[BIGQUERY_SCOPE])
    return AuthorizedSession(credentials)


class Loader:
    """Replaces BigQuery tables through load jobs (REST, so no client library is needed)."""

    def __init__(
        self,
        session,
        project,
        dataset,
        location,
        poll_seconds=2,
        timeout_seconds=POLL_DEADLINE,
        run_seconds=RUN_DEADLINE,
    ):
        self.session = session
        self.project = project
        self.dataset = dataset
        self.location = location
        self.poll_seconds = poll_seconds
        self.timeout_seconds = timeout_seconds
        self.run_seconds = run_seconds
        self.deadline = None

    def start_run(self):
        """Starts the run-level clock; sync() calls this once, and a lone load() starts it if nobody has."""
        self.deadline = time.monotonic() + self.run_seconds

    def _time_left(self, table):
        if self.deadline is None:
            self.start_run()
        left = self.deadline - time.monotonic()
        if left <= 0:
            raise BigQueryError(f"The sync ran out of time ({self.run_seconds}s) while loading {table}.")
        return left

    def job_body(self, table, description, schema):
        return {
            "jobReference": {
                "projectId": self.project,
                "jobId": f"registry_sync_{table}_{uuid.uuid4().hex}",
                "location": self.location,
            },
            "configuration": {
                "load": {
                    "destinationTable": {"projectId": self.project, "datasetId": self.dataset, "tableId": table},
                    "destinationTableProperties": {"description": description},
                    "schema": {"fields": schema},
                    "sourceFormat": "NEWLINE_DELIMITED_JSON",
                    "writeDisposition": "WRITE_TRUNCATE",
                    "createDisposition": "CREATE_IF_NEEDED",
                }
            },
        }

    def load(self, table, description, schema, rows):
        body = self.job_body(table, description, schema)
        data = "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows)
        boundary = uuid.uuid4().hex
        payload = (
            f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{json.dumps(body)}\r\n"
            f"--{boundary}\r\nContent-Type: application/octet-stream\r\n\r\n{data}\r\n"
            f"--{boundary}--\r\n"
        ).encode()
        logger.info("Loading %s: %d bytes", table, len(payload))
        response = self._send(
            "post",
            f"{UPLOAD_ROOT}/projects/{self.project}/jobs?uploadType=multipart",
            f"starting the load of {table}",
            table,
            data=payload,
            headers={"Content-Type": f"multipart/related; boundary={boundary}"},
        )
        if response.status_code == 409:
            # The job id is ours, so "already exists" means an earlier attempt of this same insert got through.
            job = {"jobReference": {"jobId": body["jobReference"]["jobId"]}}
        else:
            job = self._json(response, f"starting the load of {table}")
        return self._wait(job, table)

    def _send(self, method, url, doing, table, **kwargs):
        """One HTTP call with a timeout, retried (capped, with exponential backoff) on 429/5xx and connection
        errors. The timeout and each backoff are never longer than the run time left; when it is gone, a
        BigQueryError names the table. Returns the last response; any other failure is raised as a BigQueryError."""
        for attempt in range(MAX_RETRIES + 1):
            last = attempt == MAX_RETRIES
            left = self._time_left(table)
            timeout = tuple(min(seconds, left) for seconds in HTTP_TIMEOUT)
            try:
                response = getattr(self.session, method)(url, timeout=timeout, **kwargs)
            except (requests.ConnectionError, requests.Timeout) as e:
                if last:
                    raise BigQueryError(f"Could not reach BigQuery while {doing}: {e}") from e
            except (requests.RequestException, GoogleAuthError) as e:
                raise BigQueryError(f"Could not talk to BigQuery while {doing}: {e}") from e
            else:
                if response.status_code not in RETRY_STATUSES or last:
                    return response
            time.sleep(min(2**attempt, RETRY_WAIT_CAP, self._time_left(table)))

    def _wait(self, job, table):
        job_id = job["jobReference"]["jobId"]
        deadline = time.monotonic() + self.timeout_seconds
        while job.get("status", {}).get("state") != "DONE":
            if time.monotonic() > deadline:
                raise BigQueryError(f"The load of {table} (job {job_id}) did not finish in {self.timeout_seconds}s.")
            time.sleep(min(self.poll_seconds, self._time_left(table)))
            response = self._send(
                "get",
                f"{API_ROOT}/projects/{self.project}/jobs/{job_id}",
                f"checking the load of {table}",
                table,
                params={"location": self.location},
            )
            job = self._json(response, f"checking the load of {table}")
        error = job["status"].get("errorResult")
        if error:
            raise BigQueryError(f"The load of {table} (job {job_id}) failed: {error.get('message', error)}")
        return job

    @staticmethod
    def _json(response, doing):
        if response.status_code >= 400:
            raise BigQueryError(f"BigQuery answered {response.status_code} while {doing}: {response.text[:500]}")
        return response.json()


def sync(loader, tables=None, now=None):
    """Loads every table (or the named ones), parents first, one table at a time; returns {table: row count}.

    Each table swaps atomically (one WRITE_TRUNCATE load job), but the six together do not: a failed run can leave
    some tables at the new synced_at and the rest at an older one.
    """
    counts = {}
    loader.start_run()
    for table, description, schema, rows in iter_snapshot(tables, now):
        loader.load(table, description, schema, rows)
        counts[table] = len(rows)
    return counts
