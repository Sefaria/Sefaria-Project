"""
Brings Salesforce up to date with one account (sync_account) or one Powered by project (sync_project), from what the
database holds now. Both can run any number of times: nothing is sent when nothing changed. Live events, the nightly
run and the backfill all call them.

What is sent, and nothing else:
- a developer: the Sefaria App User (their account id; the name, email and language only when we create it), and on
  its Contact whether they have a live API key and, when it changes, their developer newsletter choice.
- a Powered by submission: the answers in project_values. A project that was only ever private is not sent.
Never key values, prefixes or labels, staff notes, or the additional and per-project contact emails.
"""

import hashlib
import json
import logging
import re
import traceback
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from django.contrib.auth import get_user_model
from django.db import DatabaseError, transaction
from django.utils import timezone

from sefaria.system.database import db

from .developer import ENABLED_SETTING, PROFILE_SETTING, serialize_profile
from .formstack_answers import convert_category, convert_tools, gallery_reach
from .models import ApiKey, ApiProject, Project, Purpose, SalesforceSync, SubmissionSource, TechnicalLevel
from .salesforce_client import RECORD_ID_RE, SalesforceError, soql_quote

logger = logging.getLogger(__name__)

APP_USER = "Sefaria_App_User__c"
APP_USER_KEY = "Sefaria_App_User_Id__c"
CONTACT = "Contact"
PROJECT = "Powered_by_Sefaria_Project__c"
PROJECT_KEY = "Sefaria_Project_ID__c"
LISTING_STATUS = "Listing_Status__c"

# Sent only where the org has them.
OPTIONAL_FIELDS = {LISTING_STATUS, "Submission_Date__c"}

SUBMITTED_SOURCES = (SubmissionSource.FORMSTACK, SubmissionSource.DEVELOPER_SETTINGS)
STAFF_ONLY_TIERS = ("internal", "mcp")

PROJECT_TYPES = {
    "learning": "Learning & Study Tools",
    "ai": "AI Projects, Apps, & Other Tools",
    "visualization": "Visualization & Data Analysis",
    "community": "Community, Interaction, & Social",
    "extensions": "Extensions & API Integrations",
    "other": "Other",
}
TOOL_NAMES = {"Sefaria ML models on HuggingFace": "ML models on HuggingFace", "Sefaria Patot": "Patot"}


def describe_error(error):
    """The error without any data it may quote: a SalesforceError as is, anything else as its type and place."""
    if isinstance(error, SalesforceError):
        return str(error)
    frames = traceback.extract_tb(error.__traceback__)
    place = f" at {Path(frames[-1].filename).name}:{frames[-1].lineno}" if frames else ""
    return type(error).__name__ + place


# --- Sync state ---------------------------------------------------------------


def _state(client, kind, object_id, lock=False):
    states = SalesforceSync.objects.select_for_update() if lock else SalesforceSync.objects
    state = states.filter(kind=kind, object_id=object_id).first() or SalesforceSync(kind=kind, object_id=object_id)
    if state.salesforce_url != client.base_url:
        _forget(state)
        state.sent_developer_news = None
        state.salesforce_url = client.base_url
    return state


def _forget(state):
    state.salesforce_id = state.contact_id = state.payload_hash = ""
    state.sent_fields = []
    state.needs_contact = False


@contextmanager
def _tracked(client, kind, object_id):
    """
    The state row, locked so that two workers never send the same thing at once. What was achieved is saved even
    when a later step fails, and the error is kept on the row.
    """
    if client.dry_run:
        yield _state(client, kind, object_id)
        return
    error = None
    SalesforceSync.objects.get_or_create(kind=kind, object_id=object_id)
    with transaction.atomic():
        state = _state(client, kind, object_id, lock=True)
        try:
            yield state
        except DatabaseError:
            raise
        except Exception as e:
            error = e
        state.last_error = describe_error(error)[:255] if error else ""
        if not error:
            state.last_success_at = timezone.now()
        state.save()
    if error:
        raise error


def _hash(values):
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


# --- Fitting values to Salesforce's fields -------------------------------------


def _cut(text, length):
    """
    The text cut to a Salesforce field length. Salesforce counts UTF-16 units, and a line break as two characters.
    """
    text = text.replace("\r\n", "\n")
    used = 0
    for position, char in enumerate(text):
        used += 2 if char == "\n" or ord(char) > 0xFFFF else 1
        if used > length:
            return text[:position].rstrip()
    return text


def _choice(value, allowed):
    if value in allowed:
        return value
    return "Other" if "Other" in allowed else None


def fit(client, object_name, values):
    """
    The values as the org's fields take them: empty ones left out, text cut to length, and a value a restricted
    picklist doesn't have turned into Other or left out.
    """
    fields = client.describe(object_name)
    fitted = {}
    for name, value in values.items():
        field = fields.get(name) or {}
        if name in OPTIONAL_FIELDS and not field.get("updateable"):
            continue
        if field.get("restrictedPicklist"):
            allowed = {option["value"] for option in field["picklistValues"] if option["active"]}
            if isinstance(value, list):
                value = list(dict.fromkeys(c for c in (_choice(v, allowed) for v in value) if c))
            elif value:
                value = _choice(value, allowed)
        if isinstance(value, list):
            value = ";".join(value)
        elif isinstance(value, str) and field.get("length"):
            value = _cut(value.strip(), field["length"])
        if value not in (None, ""):
            fitted[name] = value
    return fitted


# --- Accounts -----------------------------------------------------------------


@dataclass
class Developer:
    first_name: str
    last_name: str
    email: str
    language: str
    app_user_id: str
    profile: dict


def _profile_document(user_id):
    """The stored profile. Not UserProfile, which creates a missing one."""
    fields = {
        f"settings.{ENABLED_SETTING}": 1,
        f"settings.{PROFILE_SETTING}": 1,
        "settings.interface_language": 1,
        "sf_app_user_id": 1,
    }
    return db.profiles.find_one({"id": user_id}, fields)


def _developer(user_id):
    """The account if it exists and set up developer settings, else None."""
    user = get_user_model().objects.filter(pk=user_id).first()
    document = (_profile_document(user_id) if user else None) or {}
    settings = document.get("settings") or {}
    if not (settings.get(ENABLED_SETTING) and settings.get(PROFILE_SETTING)):
        return None
    return Developer(
        first_name=user.first_name,
        last_name=user.last_name,
        email=user.email or "",
        language="Hebrew" if settings.get("interface_language") == "hebrew" else "English",
        app_user_id=str(document.get("sf_app_user_id") or ""),
        profile=serialize_profile(settings[PROFILE_SETTING]),
    )


def developer_ids():
    query = {f"settings.{ENABLED_SETTING}": True, f"settings.{PROFILE_SETTING}": {"$exists": True}}
    return [document["id"] for document in db.profiles.find(query, {"id": 1}) if isinstance(document.get("id"), int)]


def _has_live_key(user_ids):
    return ApiKey.objects.filter(
        project__owner_id__in=user_ids, project__deleted_at__isnull=True, revoked_at__isnull=True
    ).exists()


def _same_contact_accounts(client, contact_id):
    """Accounts sharing a Contact: it has a key while any of them does."""
    if not contact_id:
        return []
    return list(
        SalesforceSync.objects.filter(
            kind=SalesforceSync.Kind.ACCOUNT, salesforce_url=client.base_url, contact_id=contact_id
        ).values_list("object_id", flat=True)
    )


def sync_account(client, user_id):
    """The account's app user and Contact, then every Powered by project it owns."""
    project_ids = owned_project_ids([user_id])
    steps = [lambda: _sync_developer(client, user_id)]
    steps += [lambda project_id=project_id: sync_project(client, project_id) for project_id in project_ids]
    first_error = None
    for step in steps:
        try:
            step()
        except Exception as e:
            if getattr(e, "stop", False):
                raise
            first_error = first_error or e
    if first_error:
        raise first_error


def _sync_developer(client, user_id):
    kind = SalesforceSync.Kind.ACCOUNT
    if _developer(user_id) is None and not _state(client, kind, user_id).salesforce_id:
        return
    with _tracked(client, kind, user_id) as state:
        developer = _developer(user_id)
        if developer is None and not state.salesforce_id:
            return
        values = {"Has_API_Key__c": _has_live_key([user_id])}
        sent = _hash(values)
        # Compared with what we last sent, not with Salesforce: the person may have changed it there since.
        news = bool(developer.profile.get("developerNews")) if developer else bool(state.sent_developer_news)
        news_changed = news != bool(state.sent_developer_news)
        if state.payload_hash == sent and not news_changed:
            return

        contact_id = _find_contact(client, state, user_id, developer)
        if contact_id is None:
            # The account is gone and so is its app user.
            state.payload_hash = sent
            return
        values["Has_API_Key__c"] = _has_live_key([user_id, *_same_contact_accounts(client, contact_id)])
        if news_changed:
            values["Technology_Developer_Updates__c"] = news
            values["Technology_Developer_Updates_Status__c"] = "Subscribed" if news else "Unsubscribed"
        client.update(CONTACT, contact_id, values)
        state.payload_hash = sent
        if news_changed:
            state.sent_developer_news = news


def _find_contact(client, state, user_id, developer):
    """
    The Contact of the account's app user, which is found, given our account id, or created. "" when a dry run would
    create it; None when a deleted account's app user no longer exists.
    """
    fields = ("Id", APP_USER_KEY, "Contact__c")
    app_user = _find_app_user(client, state, user_id, developer, fields)
    if app_user is None and developer is None:
        return None
    if app_user is None:
        values = {
            "Sefaria_App_Email__c": developer.email,
            "First_Name__c": developer.first_name,
            "Last_Name__c": developer.last_name,
            "Hebrew_English__c": developer.language,
        }
        state.salesforce_id = client.create(APP_USER, APP_USER_KEY, user_id, fit(client, APP_USER, values))
        contact_id = None
    else:
        state.salesforce_id = app_user["Id"]
        contact_id = app_user.get("Contact__c")
        if not app_user.get(APP_USER_KEY) or not contact_id:
            # Saving the app user is also what makes Salesforce link its Contact.
            client.update(APP_USER, app_user["Id"], {APP_USER_KEY: str(user_id)}, action="set Sefaria id on")
    if not contact_id and state.salesforce_id:
        contact_id = (client.get(APP_USER, state.salesforce_id, fields) or {}).get("Contact__c")
    if not contact_id and not client.dry_run:
        message = "the app user has no Contact"
        raise SalesforceError(message, retryable=True)
    state.contact_id = contact_id or ""
    return state.contact_id


def _find_app_user(client, state, user_id, developer, fields):
    """By stored id, then by our account id, then by email. Never one that carries another account's id."""
    stored_ids = [state.salesforce_id, developer.app_user_id if developer else ""]
    for record_id in dict.fromkeys(stored_ids):
        record = client.get(APP_USER, record_id, fields) if RECORD_ID_RE.match(record_id) else None
        if record is None:
            continue
        if record.get(APP_USER_KEY) in (None, "", str(user_id)):
            return record
        logger.warning("The stored Salesforce app user of account %s carries another account's id", user_id)
    if developer is None:
        return None
    select = f"SELECT {', '.join(fields)} FROM {APP_USER} WHERE"
    records = client.query(f"{select} {APP_USER_KEY} = {soql_quote(user_id)}")
    if records:
        return records[0]
    if not developer.email:
        return None
    records = client.query(f"{select} Sefaria_App_Email__c = {soql_quote(developer.email)}")
    free = [record for record in records if not record.get(APP_USER_KEY)]
    if len(free) > 1:
        message = f"{len(free)} app users have the account's email"
        raise SalesforceError(message)
    return free[0] if free else None


# --- Projects -----------------------------------------------------------------


def owned_project_ids(user_ids):
    return list(
        ApiProject.objects.filter(owner_id__in=user_ids)
        .order_by("profile_id")
        .values_list("profile_id", flat=True)
        .distinct()
    )


def _is_deleted(project):
    """
    Deleting a project deletes its API project and makes the listing private. A listing staff published again is not
    deleted.
    """
    if project.deleted_at:
        return True
    deletions = [api_project.deleted_at for api_project in project.api_projects.all()]
    return bool(deletions) and all(deletions) and project.request_not_to_publish


def _was_submitted(project):
    """
    The Formstack form is itself a submission. A project from developer settings was submitted if it is public, or if
    its owner made it private after it was public; other private ones never were, as far as the data can tell.
    """
    if any(p.tier_id in STAFF_ONLY_TIERS and not p.deleted_at for p in project.api_projects.all()):
        return False
    if project.submission_source == SubmissionSource.FORMSTACK:
        return True
    return not project.request_not_to_publish or project.consent_withdrawn_at is not None


def _should_create(project):
    """A deleted project that never reached Salesforce stays out of it."""
    return (
        project is not None
        and project.submission_source in SUBMITTED_SOURCES
        and not _is_deleted(project)
        and _was_submitted(project)
    )


def _owner_id(project):
    owned = [p for p in project.api_projects.all() if p.owner_id]
    live = [p for p in owned if not p.deleted_at]
    return (live or owned)[0].owner_id if owned else None


def _listing_status(project):
    if project.request_not_to_publish:
        return "Private"
    return "Published" if project.is_published else "Under Review"


def project_values(project, owner_profile):
    technical_level = project.technical_level or owner_profile.get("technicalLevel")
    return {
        "Project_Name__c": project.project_name,
        "Project_Description__c": project.project_desc,
        "Project_Purpose__c": dict(Purpose.choices).get(project.purpose, project.purpose),
        "Project_Type__c": [PROJECT_TYPES[c] for c in convert_category(project.project_category)[0].split(",") if c],
        "Sefaria_Tools__c": [TOOL_NAMES.get(tool, tool) for tool in convert_tools(project.sefaria_tools_used)[0]],
        "Non_Sefaria_Tools__c": project.tech_used_raw,
        "Inspiration__c": project.project_why,
        "Further_Information__c": project.anything_else,
        "Source_Code__c": project.project_source_code,
        "Website__c": project.project_link,
        "AI_Assisted__c": project.vibe_coded,
        "Technical_Level__c": dict(TechnicalLevel.choices).get(technical_level),
        "Users_per_Month__c": gallery_reach(project.project_reach),
        "Email__c": project.creator_email,
        "Personal_Description__c": owner_profile.get("description"),
        "OrganizationCompany__c": project.organization,
        "Role__c": project.job_title,
        LISTING_STATUS: _listing_status(project),
        "Submission_Date__c": project.submission_date.date().isoformat() if project.submission_date else None,
    }


def _project(project_id):
    return Project.objects.prefetch_related("api_projects").filter(pk=project_id).first()


def sync_project(client, project_id):
    kind = SalesforceSync.Kind.PROJECT
    if not _state(client, kind, project_id).salesforce_id and not _should_create(_project(project_id)):
        return
    with _tracked(client, kind, project_id) as state:
        project = _project(project_id)
        if project is not None and project.submission_source not in SUBMITTED_SOURCES:
            return
        if not state.salesforce_id and not _should_create(project):
            return
        if project is None or _is_deleted(project):
            _send_deleted(client, state)
        else:
            _send_project(client, state, project)


def _send_deleted(client, state):
    values = fit(client, PROJECT, {LISTING_STATUS: "Deleted"})
    if not values or state.payload_hash == _hash(values):
        return
    try:
        client.update(PROJECT, state.salesforce_id, values)
    except SalesforceError as e:
        if e.status != 404:
            raise
    state.payload_hash = _hash(values)


def _send_project(client, state, project):
    owner_id = _owner_id(project)
    owner = _developer(owner_id) if owner_id else None
    values = fit(client, PROJECT, project_values(project, owner.profile if owner else {}))
    if state.payload_hash != _hash(values):
        # Only a field we filled is ever emptied: an adopted record can hold answers we don't have.
        cleared = {name: None for name in state.sent_fields if name not in values}
        if state.salesforce_id:
            try:
                client.update(PROJECT, state.salesforce_id, {**values, **cleared})
            except SalesforceError as e:
                if e.status != 404:
                    raise
                _forget(state)
        if not state.salesforce_id and _should_create(project):
            _create_or_adopt(client, state, project, values)
        state.payload_hash = _hash(values)
        state.sent_fields = sorted(values)

    if state.needs_contact and owner_id:
        contact_id = _state(client, SalesforceSync.Kind.ACCOUNT, owner_id).contact_id
        if contact_id:
            # Salesforce sets both itself when a record is created, by matching the email, so this comes after.
            client.update(
                PROJECT,
                state.salesforce_id,
                {"Contact__c": contact_id, "Needs_Manual_Review__c": False},
                action="link Contact of",
            )
            state.needs_contact = False


def _create_or_adopt(client, state, project, values):
    record = _find_project_record(client, project)
    if record:
        client.update(PROJECT, record["Id"], {PROJECT_KEY: str(project.pk), **values}, action="adopt")
        state.salesforce_id = record["Id"]
        state.needs_contact = not record.get("Contact__c")
    else:
        state.salesforce_id = client.create(PROJECT, PROJECT_KEY, project.pk, values)
        state.needs_contact = True


def _normalized(name):
    return re.sub(r"\s+", "", name or "").casefold()


def _find_project_record(client, project):
    """The project's record: by our id, else the one record without an id that has its email and name."""
    records = client.query(f"SELECT Id, Contact__c FROM {PROJECT} WHERE {PROJECT_KEY} = {soql_quote(project.pk)}")
    if records:
        return records[0]
    if not project.creator_email:
        return None
    records = client.query(
        f"SELECT Id, Contact__c, Project_Name__c FROM {PROJECT} "
        f"WHERE Email__c = {soql_quote(project.creator_email)} AND {PROJECT_KEY} = null"
    )
    matches = [r for r in records if _normalized(r.get("Project_Name__c")) == _normalized(project.project_name)]
    if len(matches) > 1:
        message = f"{len(matches)} records without a Sefaria id have the project's email and name"
        raise SalesforceError(message)
    if matches and not _earlier_twin_unsent(client, project):
        return matches[0]
    return None


def _earlier_twin_unsent(client, project):
    """An older submission with the same email and name that isn't sent yet: the record is that one's."""
    twins = Project.objects.prefetch_related("api_projects").filter(
        creator_email__iexact=project.creator_email, pk__lt=project.pk
    )
    return any(
        _normalized(twin.project_name) == _normalized(project.project_name)
        and _should_create(twin)
        and not _state(client, SalesforceSync.Kind.PROJECT, twin.pk).salesforce_id
        for twin in twins
    )


# --- Everything ---------------------------------------------------------------


def all_targets():
    """(account ids, ids of the projects those accounts don't cover), rows already sent included."""
    kinds = SalesforceSync.Kind
    accounts = set(developer_ids()) | _tracked_ids(kind=kinds.ACCOUNT)
    projects = set(Project.objects.filter(submission_source__in=SUBMITTED_SOURCES).values_list("id", flat=True))
    projects |= _tracked_ids(kind=kinds.PROJECT)
    return sorted(accounts), sorted(projects - set(owned_project_ids(accounts)))


def failed_targets():
    kinds = SalesforceSync.Kind
    return (
        sorted(_tracked_ids(kind=kinds.ACCOUNT, last_error__gt="")),
        sorted(_tracked_ids(kind=kinds.PROJECT, last_error__gt="")),
    )


def _tracked_ids(**filters):
    return set(SalesforceSync.objects.filter(**filters).values_list("object_id", flat=True))
