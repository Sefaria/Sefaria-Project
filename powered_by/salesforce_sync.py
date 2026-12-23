"""
Brings Salesforce up to date with one account (sync_account) or one Powered by project (sync_project), from what the
database holds now. Both can run any number of times: nothing is sent when nothing changed. Live events, the nightly
run and the backfill all call them.

What is sent, and nothing else:
- a developer: the Sefaria App User (their account id; the name, email and language only when we create it), and on
  its Contact whether they have a live API key and, when it changes, their developer newsletter choice. A Contact we
  create gets the name and email only.
- a Powered by submission: the answers in project_values. A project that was only ever private is not sent.
Never key values, prefixes or labels, staff notes, or the additional and per-project contact emails.
"""

import hashlib
import json
import logging
import re
import traceback
from collections import namedtuple
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator, validate_email
from django.db import DatabaseError, OperationalError, transaction
from django.utils import timezone

from sefaria.system.database import db

from .developer import ENABLED_SETTING, PROFILE_SETTING, serialize_profile, user_verified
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
AI_ASSISTED = "AI_Assisted__c"

# Sent only where the org has them.
OPTIONAL_FIELDS = {LISTING_STATUS, "Submission_Date__c"}

# Contact's own name fields are this long, and the app user's names are copied there.
FIRST_NAME_LENGTH = 40
LAST_NAME_LENGTH = 80

# What the command's summary counts in client.notes.
EMAIL_DIFFERS = "stored app user ids whose Salesforce email differs from the account's"
UNVERIFIED = "accounts skipped because their email isn't verified"
SEVERAL_CONTACTS = "app users to create whose email is on several Contacts"
SUBSCRIBE = "newsletter: subscribe"
UNSUBSCRIBE = "newsletter: unsubscribe"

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
    states = SalesforceSync.objects.select_for_update(nowait=client.fail_fast) if lock else SalesforceSync.objects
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
    state.owner_id = None


@contextmanager
def _tracked(client, kind, object_id):
    """
    The state row, locked so that two workers never send the same thing at once. What was achieved is saved even
    when a later step fails, and the error is kept on the row. A fail_fast client doesn't wait for the lock.
    """
    if client.dry_run:
        yield _state(client, kind, object_id)
        return
    error = None
    SalesforceSync.objects.get_or_create(kind=kind, object_id=object_id)
    with transaction.atomic():
        try:
            state = _state(client, kind, object_id, lock=True)
        except OperationalError:
            message = "another sync of it is running"
            raise SalesforceError(message, retryable=True) from None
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


def _is_address(value, field):
    """Whether an email or URL is valid and fits the field whole: part of one would be another address."""
    try:
        if field["type"] == "email":
            validate_email(value)
        else:
            URLValidator(schemes=["http", "https"])(value if "://" in value else f"https://{value}")
    except ValidationError:
        return False
    return _cut(value, field["length"]) == value


def fit(client, object_name, values):
    """
    The values as the org's fields take them: empty ones left out, text cut to length, an email or URL that is
    invalid or too long left out, and a value a restricted picklist doesn't have turned into Other or left out.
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
        elif value and field.get("type") in ("email", "url"):
            value = value.strip()
            value = value if _is_address(value, field) else None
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
    email_verified: bool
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
        first_name=_cut(user.first_name.strip(), FIRST_NAME_LENGTH),
        last_name=_cut(user.last_name.strip(), LAST_NAME_LENGTH),
        email=user.email or "",
        email_verified=user_verified(user),
        language="Hebrew" if settings.get("interface_language") == "hebrew" else "English",
        app_user_id=str(document.get("sf_app_user_id") or ""),
        profile=serialize_profile(settings[PROFILE_SETTING]),
    )


def _save_app_user_id(user_id, app_user_id):
    """In the profile, where the calls that send an email change or an account deletion look for it."""
    db.profiles.update_one({"id": user_id}, {"$set": {"sf_app_user_id": app_user_id}})


def _remember_app_user(client, state, user_id, developer):
    if developer and state.salesforce_id not in ("", developer.app_user_id) and not client.dry_run:
        _save_app_user_id(user_id, state.salesforce_id)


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


def _other_account_subscribes(client, contact_id, user_id):
    """Another existing account of the same Contact last said yes to the newsletter."""
    others = SalesforceSync.objects.filter(
        object_id__in=_same_contact_accounts(client, contact_id),
        kind=SalesforceSync.Kind.ACCOUNT,
        sent_developer_news=True,
    ).exclude(object_id=user_id)
    return get_user_model().objects.filter(pk__in=list(others.values_list("object_id", flat=True))).exists()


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
            if getattr(e, "stop", False) or (client.fail_fast and getattr(e, "retryable", False)):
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
            # A whole-profile save elsewhere can put an old id back.
            _remember_app_user(client, state, user_id, developer)
            return

        contact_id = _find_contact(client, state, user_id, developer)
        if contact_id is None:
            if developer is None:
                state.payload_hash = sent
            return
        values["Has_API_Key__c"] = _has_live_key([user_id, *_same_contact_accounts(client, contact_id)])
        if news_changed and (news or not _other_account_subscribes(client, contact_id, user_id)):
            values["Technology_Developer_Updates__c"] = news
            values["Technology_Developer_Updates_Status__c"] = "Subscribed" if news else "Unsubscribed"
            client.notes[SUBSCRIBE if news else UNSUBSCRIBE] += 1
        client.update(CONTACT, contact_id, values)
        state.payload_hash = sent
        if news_changed:
            state.sent_developer_news = news


def _find_contact(client, state, user_id, developer):
    """
    The Contact of the account's app user. The app user is found, given our account id, or created; one without a
    Contact is linked to the Contact with the account's email, or to a new one. "" when a dry run would create it.
    None when there is nothing to update: a deleted account has no app user or Contact, or the app user can't be
    looked for because the email isn't verified.
    """
    fields = ("Id", APP_USER_KEY, "Contact__c", "Sefaria_App_Email__c")
    app_user = _find_app_user(client, state, user_id, developer, fields) or {}
    if app_user:
        state.salesforce_id = app_user["Id"]
        if not app_user.get(APP_USER_KEY):
            client.update(APP_USER, app_user["Id"], {APP_USER_KEY: str(user_id)}, action="set Sefaria id on")

    contact_id = app_user.get("Contact__c")
    # A Contact we created for a new app user in a run that failed before linking it.
    unlinked = state.contact_id if state.needs_contact and developer else ""
    if not contact_id or contact_id == unlinked:
        if developer is None:
            return None
        if not developer.email_verified:
            client.notes[UNVERIFIED] += 1
            return None
        matches = [unlinked] if unlinked else _contacts_by_email(client, developer.email)
        is_new = not app_user
        links_own_contact = bool(unlinked) or (is_new and not matches)
        if matches:
            contact_id = matches[0]
        else:
            # Before the app user: when Salesforce finds no Contact for a new one it creates it itself, subscribed to
            # the general newsletters.
            contact_id = state.contact_id = _create_contact(client, developer)
            state.needs_contact = is_new and bool(contact_id)
        if is_new:
            state.salesforce_id = _create_app_user(client, user_id, developer)
            app_user = client.get(APP_USER, state.salesforce_id, fields) or {} if state.salesforce_id else {}
        if links_own_contact:
            # Salesforce asks for a review of every new app user that matches an existing Contact, ours included.
            values = {"Contact__c": contact_id, "Manual_Review_Required__c": False}
            client.update(APP_USER, state.salesforce_id, values, action="link Contact of")
        elif app_user.get("Contact__c"):
            # The match Salesforce made for a new app user.
            contact_id = app_user["Contact__c"]
        elif is_new and client.dry_run:
            client.notes[SEVERAL_CONTACTS] += len(matches) > 1
        elif len(matches) > 1:
            message = f"{len(matches)} Contacts have the account's email"
            raise SalesforceError(message)
        else:
            client.update(APP_USER, state.salesforce_id, {"Contact__c": contact_id}, action="link Contact of")

    state.contact_id = contact_id
    state.needs_contact = False
    _remember_app_user(client, state, user_id, developer)
    return contact_id


def _contacts_by_email(client, email):
    """Ids of the Contacts with this email as their main address, or else as their alternate one."""
    literal = soql_quote(email)
    records = client.query(
        f"SELECT Id, Email FROM {CONTACT} WHERE Email = {literal} OR npe01__AlternateEmail__c = {literal}"
    )
    main = [r for r in records if (r.get("Email") or "").lower() == email.lower()]
    return [r["Id"] for r in main or records]


def _create_contact(client, developer):
    values = {
        "Email": developer.email,
        "FirstName": developer.first_name if developer.last_name else "",
        # Salesforce requires a last name.
        "LastName": developer.last_name or developer.first_name or "Unknown",
    }
    values = fit(client, CONTACT, values)
    if "Email" not in values:
        # Without it the next run would not find this Contact and would create another.
        message = "Salesforce can't hold the account's email"
        raise SalesforceError(message)
    return client.insert(CONTACT, values)


def _create_app_user(client, user_id, developer):
    values = {
        "Sefaria_App_Email__c": developer.email,
        "First_Name__c": developer.first_name,
        "Last_Name__c": developer.last_name,
        "Hebrew_English__c": developer.language,
    }
    return client.create(APP_USER, APP_USER_KEY, user_id, fit(client, APP_USER, values))


def _find_app_user(client, state, user_id, developer, fields):
    """
    By stored id, then by our account id, then by verified email. Never one that carries another account's id.
    """
    stored_ids = [state.salesforce_id, developer.app_user_id if developer else ""]
    for record_id in dict.fromkeys(stored_ids):
        record = client.get(APP_USER, record_id, fields) if RECORD_ID_RE.match(record_id) else None
        if record is None:
            continue
        if record.get(APP_USER_KEY) in (None, "", str(user_id)):
            if developer and (record.get("Sefaria_App_Email__c") or "").lower() != developer.email.lower():
                client.notes[EMAIL_DIFFERS] += 1
            return record
        logger.warning("The stored Salesforce app user of account %s carries another account's id", user_id)
    if developer is None:
        return None
    select = f"SELECT {', '.join(fields)} FROM {APP_USER} WHERE"
    records = client.query(f"{select} {APP_USER_KEY} = {soql_quote(user_id)}")
    if records:
        return records[0]
    if not developer.email_verified:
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
    Deleting a project deletes its API project and makes the listing private. A Formstack listing needs no API
    project, so it is not deleted once staff publish it again.
    """
    if project.deleted_at:
        return True
    deletions = [api_project.deleted_at for api_project in project.api_projects.all()]
    if not deletions or not all(deletions):
        return False
    return project.request_not_to_publish or project.submission_source == SubmissionSource.DEVELOPER_SETTINGS


def _is_submission(project):
    """
    Projects staff found are not submissions; the Formstack form is one. A project from developer settings was submitted if it is public, or if
    its owner made it private after it was public; other private ones never were, as far as the data can tell.
    """
    if project is None or project.submission_source not in SUBMITTED_SOURCES:
        return False
    if any(p.tier_id in STAFF_ONLY_TIERS and not p.deleted_at for p in project.api_projects.all()):
        return False
    if project.submission_source == SubmissionSource.FORMSTACK:
        return True
    return not project.request_not_to_publish or project.consent_withdrawn_at is not None


def _owner_id(project):
    """The live API project's owner, or the last one of a project whose API projects are all deleted."""
    api_projects = list(project.api_projects.all())
    live = [p for p in api_projects if not p.deleted_at]
    return next((p.owner_id for p in live or api_projects if p.owner_id), None)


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
        AI_ASSISTED: project.vibe_coded,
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
    if not _state(client, kind, project_id).salesforce_id and not _is_submission(_project(project_id)):
        return
    with _tracked(client, kind, project_id) as state:
        project = _project(project_id)
        if not state.salesforce_id and not _is_submission(project):
            return
        if project is None or _is_deleted(project):
            _send_deleted(client, state, project)
        else:
            _send_project(client, state, project)
        if state.salesforce_id:
            _set_contact(client, state, _owner_id(project) if project and not _is_deleted(project) else None)


def _send_deleted(client, state, project):
    """A deleted project is marked so where Salesforce has it, and never created."""
    values = fit(client, PROJECT, {LISTING_STATUS: "Deleted"})
    if not values or state.payload_hash == _hash(values):
        return
    if state.salesforce_id:
        try:
            client.update(PROJECT, state.salesforce_id, values)
        except SalesforceError as e:
            if not e.not_found:
                raise
            state.needs_contact = False
    else:
        record, _ = _find_project_record(client, project)
        if record:
            client.update(PROJECT, record["Id"], {PROJECT_KEY: str(project.pk), **values}, action="adopt")
            state.salesforce_id = record["Id"]
    state.payload_hash = _hash(values)


def _send_project(client, state, project):
    owner_id = _owner_id(project)
    owner = _developer(owner_id) if owner_id else None
    values = fit(client, PROJECT, project_values(project, owner.profile if owner else {}))
    if state.payload_hash != _hash(values):
        payload_hash = _hash(values)
        if state.salesforce_id:
            if not values.get(AI_ASSISTED) and AI_ASSISTED not in state.sent_fields:
                values.pop(AI_ASSISTED, None)
            # Only a field we filled is ever emptied: an adopted record can hold answers we don't have.
            cleared = {name: None for name in state.sent_fields if name not in values}
            try:
                client.update(PROJECT, state.salesforce_id, {**values, **cleared})
            except SalesforceError as e:
                if not e.not_found:
                    raise
                _forget(state)
        if not state.salesforce_id and _is_submission(project):
            values = _create_or_adopt(client, state, project, values, owner_id)
        state.payload_hash = payload_hash
        state.sent_fields = sorted(values)


def _set_contact(client, state, owner_id):
    """
    Links the record to its owner's Contact: the first time, and again when the owner or the owner's Contact changes.
    Salesforce links a new record itself, by email, so this comes after. Without an email it picks an unrelated
    Contact that has none either; with no owner's Contact to replace that one, it is removed and staff are asked to look.
    """
    contact_id = _state(client, SalesforceSync.Kind.ACCOUNT, owner_id).contact_id if owner_id else ""
    is_linked = state.owner_id == owner_id and state.contact_id in ("", contact_id)
    if not state.needs_contact and (not contact_id or is_linked):
        return
    values = {"Contact__c": contact_id or None, "Needs_Manual_Review__c": not contact_id}
    client.update(PROJECT, state.salesforce_id, values, action=f"{'link' if contact_id else 'remove'} Contact of")
    state.contact_id = contact_id
    state.owner_id = owner_id if contact_id else None
    state.needs_contact = False


def _create_or_adopt(client, state, project, values, owner_id):
    """Returns the values that were sent."""
    record, is_ours = _find_project_record(client, project)
    if record is None:
        state.salesforce_id = client.create(PROJECT, PROJECT_KEY, project.pk, values)
        state.needs_contact = "Email__c" not in values
        return values
    if not is_ours and record.get(AI_ASSISTED) and not values.get(AI_ASSISTED):
        # Our no is also the default of a question that wasn't asked.
        values = {name: value for name, value in values.items() if name != AI_ASSISTED}
    client.update(PROJECT, record["Id"], {PROJECT_KEY: str(project.pk), **values}, action="adopt")
    state.salesforce_id = record["Id"]
    if is_ours:
        # We created it but never got to its Contact.
        state.needs_contact = not record.get("Email__c")
    elif record.get("Contact__c"):
        # An imported record keeps the Contact it has, until the project gets another owner.
        state.owner_id = owner_id
    return values


def _normalized(name):
    return re.sub(r"\s+", "", name or "").casefold()


def _site(url):
    return re.sub(r"^https?://(www\.)?", "", (url or "").strip().casefold()).rstrip("/")


Found = namedtuple("Found", ["record", "is_ours"])


def _find_project_record(client, project):
    """The project's record: by our id, else an imported one (without an id) that has its email and name."""
    select = (
        f"SELECT Id, Contact__c, Email__c, Project_Name__c, Website__c, {AI_ASSISTED}, CreatedDate FROM {PROJECT} WHERE"
    )
    records = client.query(f"{select} {PROJECT_KEY} = {soql_quote(project.pk)}")
    if records:
        return Found(records[0], True)
    if not project.creator_email:
        return Found(None, False)
    records = client.query(f"{select} Email__c = {soql_quote(project.creator_email)} AND {PROJECT_KEY} = null")
    records = [r for r in records if _normalized(r.get("Project_Name__c")) == _normalized(project.project_name)]
    return Found(_paired_record(client, project, records) if records else None, False)


def _paired_record(client, project, records):
    """
    Which of the imported records is this submission's, when someone submitted the same project more than once: the
    submissions not sent yet and the records are paired by website, then the rest, oldest with oldest. More records
    than submissions can't be paired without guessing.
    """
    twins = Project.objects.prefetch_related("api_projects").filter(creator_email__iexact=project.creator_email)
    submissions = [
        twin
        for twin in twins
        if twin.pk == project.pk
        or (
            _normalized(twin.project_name) == _normalized(project.project_name)
            and _is_submission(twin)
            and not _state(client, SalesforceSync.Kind.PROJECT, twin.pk).salesforce_id
        )
    ]
    submissions.sort(key=lambda s: (s.submission_date or s.created_at, s.pk))
    records = sorted(records, key=lambda r: (r.get("CreatedDate") or "", r["Id"]))

    sites = {_site(s.project_link) for s in submissions} & {_site(r.get("Website__c")) for r in records} - {""}
    groups = [
        (
            [s for s in submissions if _site(s.project_link) == site],
            [r for r in records if _site(r.get("Website__c")) == site],
        )
        for site in sites
    ]
    paired = {s.pk for same, found in groups for s, _ in zip(same, found, strict=False)}
    used = {r["Id"] for _, found in groups for r in found}
    groups.append(([s for s in submissions if s.pk not in paired], [r for r in records if r["Id"] not in used]))
    for same, found in groups:
        position = next((i for i, s in enumerate(same) if s.pk == project.pk), None)
        if position is None:
            continue
        if len(found) > len(same):
            message = f"{len(found)} imported records and {len(same)} submissions have the same email and name"
            raise SalesforceError(message)
        if position < len(found):
            return found[position]
    return None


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
