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
import time
import uuid
from datetime import UTC, datetime

from django.conf import settings

from .developer import ENABLED_SETTING, PROFILE_SETTING, PUBLISH_CATEGORIES
from .models import ApiKey, ApiProject, ApiTier, ApiTierMeterLimit, Project, Purpose, SubmissionSource

BIGQUERY_SCOPE = "https://www.googleapis.com/auth/bigquery"
API_ROOT = "https://bigquery.googleapis.com/bigquery/v2"
UPLOAD_ROOT = "https://bigquery.googleapis.com/upload/bigquery/v2"

# project_reach holds the publish form's choice, or the number typed under "Other".
MONTHLY_USERS = ("poc", "10", "100", "1000")
TECHNICAL_LEVELS = ("very", "somewhat", "not")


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
    for p in ApiProject.objects.order_by("id").values(
        "id", "profile_id", "owner_id", "tier_id", "created_at", "updated_at", "deleted_at"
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
    for k in ApiKey.objects.order_by("created_at", "id").values(
        "id", "project_id", "allowed_origins", "created_at", "revoked_at", "last_used_at"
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
    for t in ApiTier.objects.order_by("id").values("id", "name", "per_minute_per_project"):
        yield {"tier": t["id"], "name": t["name"], "per_minute_per_project": t["per_minute_per_project"]}


def api_tier_meter_limit_rows():
    for m in ApiTierMeterLimit.objects.order_by("tier_id", "meter").values("tier_id", "meter", "monthly_per_project"):
        yield {"tier": m["tier_id"], "meter": m["meter"], "monthly_per_project": m["monthly_per_project"]}


def project_rows():
    has_technical_level = any(f.name == "technical_level" for f in Project._meta.get_fields())
    columns = [
        "id",
        "owner_id",
        "submission_source",
        "submission_date",
        "created_at",
        "updated_at",
        "purpose",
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
    if has_technical_level:
        columns.append("technical_level")
    for p in Project.objects.order_by("id").values(*columns):
        yield {
            "profile_id": p["id"],
            "owner_user_id": p["owner_id"],
            "submission_source": _one_of(p["submission_source"], SubmissionSource.values),
            "submission_date": _ts(p["submission_date"]),
            "created_at": _ts(p["created_at"]),
            "updated_at": _ts(p["updated_at"]),
            "purpose": _one_of(p["purpose"], Purpose.values),
            "technical_level": _one_of(p.get("technical_level"), TECHNICAL_LEVELS),
            "is_developer": p["is_developer"],
            "built_with_ai": p["vibe_coded"],
            "categories": _categories(p["project_category"]),
            "monthly_users": _monthly_users(p["project_reach"]),
            "has_website": bool(p["project_link"]),
            "has_source_code": bool(p["project_source_code"]),
            "show_name": p["show_name"],
            "added_logo": p["has_pbs_logo"],
            "added_donate_link": p["has_donate_link"],
            "link_status": p["status"],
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
        user_settings = doc.get("settings") or {}
        answers = user_settings.get(PROFILE_SETTING)
        answers = answers if isinstance(answers, dict) else {}
        not_a_developer = answers.get("notADeveloper")
        yield {
            "user_id": doc["id"],
            "developer_enabled": bool(user_settings.get(ENABLED_SETTING)),
            "has_profile": bool(answers),
            "technical_level": _one_of(answers.get("technicalLevel"), TECHNICAL_LEVELS),
            "not_a_developer": not_a_developer if isinstance(not_a_developer, bool) else None,
            "developer_news": bool(answers.get("developerNews")) if answers else None,
            "terms_accepted": bool(answers.get("termsAccepted")) if answers else None,
        }


# table name -> (description, schema, row source). Every column of every row is in the schema, and nothing else.
TABLES = {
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


def snapshot(tables=None, now=None):
    """{table: (description, schema, rows)} for every table (or the named ones), with synced_at on every row."""
    synced_at = _ts(now or datetime.now(UTC))
    result = {}
    for table, (description, schema, source) in TABLES.items():
        if tables and table not in tables:
            continue
        rows = [{**row, "synced_at": synced_at} for row in source()]
        result[table] = (description, [*schema, SYNCED_AT], rows)
    return result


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

    def __init__(self, session, project, dataset, location, poll_seconds=2, timeout_seconds=300):
        self.session = session
        self.project = project
        self.dataset = dataset
        self.location = location
        self.poll_seconds = poll_seconds
        self.timeout_seconds = timeout_seconds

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
        response = self.session.post(
            f"{UPLOAD_ROOT}/projects/{self.project}/jobs?uploadType=multipart",
            data=payload,
            headers={"Content-Type": f"multipart/related; boundary={boundary}"},
        )
        job = self._json(response, f"starting the load of {table}")
        return self._wait(job, table)

    def _wait(self, job, table):
        job_id = job["jobReference"]["jobId"]
        deadline = time.monotonic() + self.timeout_seconds
        while job.get("status", {}).get("state") != "DONE":
            if time.monotonic() > deadline:
                raise BigQueryError(f"The load of {table} (job {job_id}) did not finish in {self.timeout_seconds}s.")
            time.sleep(self.poll_seconds)
            response = self.session.get(
                f"{API_ROOT}/projects/{self.project}/jobs/{job_id}", params={"location": self.location}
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
    """Loads every table (or the named ones); returns {table: row count}."""
    counts = {}
    for table, (description, schema, rows) in snapshot(tables, now).items():
        loader.load(table, description, schema, rows)
        counts[table] = len(rows)
    return counts
