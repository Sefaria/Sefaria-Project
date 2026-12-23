import hashlib
import hmac
import json
import re

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import URLValidator, validate_email
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from sefaria.client.util import jsonResponse
from sefaria.system.decorators import catch_error_as_json

from .formstack_answers import NOTES_HEADING, append_notes, convert_category, convert_reach, convert_tools
from .models import ApiProject, Project, SubmissionSource, TechnicalExperience
from .salesforce_queue import queue_salesforce_sync

REQUIRED_FIELDS = ("project_name", "project_link")

WRITABLE_FIELDS = (
    "submission_date",
    "submission_source",
    "sefaria_tools_used",
    "tech_used_raw",
    "technical_experience",
    "vibe_coded",
    "project_why",
    "project_name",
    "project_link",
    "project_source_code",
    "project_reach",
    "project_desc",
    "project_category",
    "image_url",
    "has_pbs_logo",
    "request_not_to_publish",
    "creator",
    "creator_email",
    "is_developer",
    "job_title",
    "found_sefaria",
    "notes",
)

BOOLEAN_FIELDS = ("vibe_coded", "is_developer", "request_not_to_publish", "has_pbs_logo")

LIST_FIELDS = ("sefaria_tools_used",)

URL_FIELDS = ("project_link", "project_source_code", "image_url")

CHOICE_FIELDS = {
    "submission_source": SubmissionSource,
    "technical_experience": TechnicalExperience,
}

_url_validator = URLValidator()

# --- Formstack payload translation -------------------------------------------
#
# Field IDs below are from the live "Powered by Sefaria" Formstack form. The
# webhook isn't wired up yet, so the exact payload shape (Field<ID> vs bare ID
# keys, checkbox values as a list vs a comma-joined string) is an assumption
# based on Formstack's documented options; _formstack_checkbox_values() and
# _formstack_field() tolerate the reasonable variants. Once the webhook is
# live, sanity-check a real payload against these assumptions.

FORMSTACK_FIRST_NAME_FIELD = "179244240"
FORMSTACK_LAST_NAME_FIELD = "179244241"
FORMSTACK_CATEGORY_FIELD = "179248693"
FORMSTACK_TECHNICAL_EXPERIENCE_FIELD = "196457848"

# Simple 1:1 copy fields: Formstack field ID -> Project field name.
FORMSTACK_FIELD_MAP = {
    "179244264": "creator_email",
    "179244268": "job_title",
    "193691179": "found_sefaria",
    "179244711": "project_name",
    "179244929": "project_link",
    "179355747": "project_source_code",
    "179244923": "project_desc",
    "193691243": "tech_used_raw",
    "196457952": "project_why",
    "196457997": "project_reach",
    "179245600": "notes",
}

# Yes/No radio fields: Formstack field ID -> Project boolean field name.
FORMSTACK_BOOLEAN_FIELD_MAP = {
    "196457843": "is_developer",
    "196457992": "vibe_coded",
    "191150099": "has_pbs_logo",
}

# Yes/No radio fields whose answer is the opposite of the Project field: the
# form asks "do you consent to display?" (Yes = fine to publish), but we store
# request_not_to_publish, so "No" -> True. Absent/blank answers are omitted
# (consent is assumed).
FORMSTACK_INVERTED_BOOLEAN_FIELD_MAP = {
    "179245509": "request_not_to_publish",
}

# "Which Sefaria data or tools did you use?", "Which categories of endpoints
# did you utilize?", and the 11 conditional "Which specific endpoints did you
# use?" fields all merge into Project.sefaria_tools_used.
FORMSTACK_TOOLS_USED_FIELDS = (
    "196457970",
    "196602042",
    "196602151",
    "196602402",
    "196602409",
    "196602439",
    "196602489",
    "196602566",
    "196602632",
    "196602641",
    "196602679",
    "196602688",
    "196602699",
)


def _formstack_field(body, field_id):
    """Formstack fields may arrive with an upper/lowercase prefix or as bare IDs."""
    return body.get(f"Field{field_id}", body.get(f"field{field_id}", body.get(field_id)))


def _formstack_checkbox_values(value):
    """Normalize a Formstack checkbox value into a list of selected strings."""
    if value is None:
        return []
    if isinstance(value, list):
        return [v for v in value if v]
    if isinstance(value, str):
        return [v.strip() for v in value.split(",") if v.strip()]
    return [value]


def _formstack_yes_no(value):
    # Radio options can be long-form ("Yes! I have added the logo..."), so match on the leading word.
    text = str(value).strip().lower()
    return text.startswith("yes") or text in ("true", "1")


_URL_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://")


def _formstack_url(value):
    """Formstack accepts any text for link fields; assume https:// when no scheme was typed."""
    value = str(value).strip()
    return value if _URL_SCHEME_RE.match(value) else f"https://{value}"


def translate_formstack_payload(body):
    """
    Translate a raw Formstack webhook body (keyed by field ID) into the clean
    field-name dict that clean_and_default_post_body expects. Fields absent
    from the payload are omitted from the result (same partial-update
    semantics as a normal POST body).
    """
    cleaned = {}

    first = _formstack_field(body, FORMSTACK_FIRST_NAME_FIELD)
    last = _formstack_field(body, FORMSTACK_LAST_NAME_FIELD)
    if first or last:
        cleaned["creator"] = " ".join(part for part in (first, last) if part).strip()

    for field_id, project_field in FORMSTACK_FIELD_MAP.items():
        value = _formstack_field(body, field_id)
        if value:
            cleaned[project_field] = _formstack_url(value) if project_field in URL_FIELDS else value

    for field_id, project_field in FORMSTACK_BOOLEAN_FIELD_MAP.items():
        value = _formstack_field(body, field_id)
        if value not in (None, ""):
            cleaned[project_field] = _formstack_yes_no(value)

    for field_id, project_field in FORMSTACK_INVERTED_BOOLEAN_FIELD_MAP.items():
        value = _formstack_field(body, field_id)
        if value not in (None, ""):
            cleaned[project_field] = not _formstack_yes_no(value)

    category_values = _formstack_checkbox_values(_formstack_field(body, FORMSTACK_CATEGORY_FIELD))
    if category_values:
        cleaned["project_category"] = ", ".join(category_values)

    tools_used = []
    for field_id in FORMSTACK_TOOLS_USED_FIELDS:
        tools_used.extend(_formstack_checkbox_values(_formstack_field(body, field_id)))
    if tools_used:
        cleaned["sefaria_tools_used"] = tools_used

    technical_experience_values = _formstack_checkbox_values(
        _formstack_field(body, FORMSTACK_TECHNICAL_EXPERIENCE_FIELD)
    )
    if technical_experience_values:
        cleaned["technical_experience"] = technical_experience_values[0]

    return cleaned


def _writable_char_field_max_lengths():
    """
    Map of writable CharField name -> model max_length, introspected from
    Project so this stays correct if the model changes.
    """
    from django.db.models import CharField

    lengths = {}
    for field_name in WRITABLE_FIELDS:
        try:
            field = Project._meta.get_field(field_name)
        except Exception:
            continue
        if isinstance(field, CharField) and field.max_length:
            lengths[field_name] = field.max_length
    return lengths


_CHAR_FIELD_MAX_LENGTHS = _writable_char_field_max_lengths()


def clean_and_default_post_body(body):
    """
    Validate a POST body against the Project writable-field rules.

    Returns (cleaned, error). On success `cleaned` is a dict of field name ->
    validated value, containing only allowlisted fields actually present in
    `body` (no additional defaults — defaulting of submission_source/submission_date
    is the caller's responsibility). On failure `cleaned` is None and `error`
    is a human-readable message naming the offending field.
    """
    if not isinstance(body, dict):
        return None, "Request body must be a JSON object"

    for field in REQUIRED_FIELDS:
        value = body.get(field)
        if not isinstance(value, str) or not value.strip():
            return None, f"{field} is required"

    cleaned = {}
    for field in WRITABLE_FIELDS:
        if field not in body:
            continue
        value = body[field]

        if field in CHOICE_FIELDS and value not in CHOICE_FIELDS[field].values:
            return None, f"{field} must be one of {list(CHOICE_FIELDS[field].values)}"

        if field in BOOLEAN_FIELDS and not isinstance(value, bool):
            return None, f"{field} must be true or false"

        if field in LIST_FIELDS and not isinstance(value, list):
            return None, f"{field} must be a list"

        if field in URL_FIELDS:
            try:
                _url_validator(value)
            except DjangoValidationError:
                return None, f"{field} must be a valid URL"

        if field == "submission_date":
            parsed = None
            try:
                parsed = parse_datetime(value) if isinstance(value, str) else None
            except (TypeError, ValueError):
                parsed = None
            if parsed is None:
                return None, "submission_date must be a valid ISO 8601 datetime"
            value = parsed

        if field == "creator_email":
            if not isinstance(value, str):
                return None, "creator_email must be a valid email address"
            try:
                validate_email(value)
            except DjangoValidationError:
                return None, "creator_email must be a valid email address"

        max_length = _CHAR_FIELD_MAX_LENGTHS.get(field)
        if max_length is not None and isinstance(value, str) and len(value) > max_length:
            return None, f"{field} must be at most {max_length} characters"

        cleaned[field] = value

    return cleaned, None


@csrf_exempt
@catch_error_as_json
@require_http_methods(["GET", "POST"])
def powered_by_api(request):
    """
    GET: list Powered by Sefaria projects. Non-staff callers see only
    published projects, with PII / internal fields (Project.PRIVATE_FIELDS)
    stripped. Staff see all projects with all fields. No pagination.
        {"projects": [ { ...project fields... }, ... ]}

    POST: create a new Powered by Sefaria project from a JSON body (see
    clean_and_default_post_body for field rules and defaults). Requires a
    valid Formstack HMAC signature in the "X-FS-Signature" header, computed
    over the raw request body with settings.POWERED_BY_FORMSTACK_HMAC_SECRET
    (see _formstack_signature_ok) -- unrelated to the project_link exposure
    concern, this rejects any POST that didn't come from the configured
    Formstack webhook. Always inserts a new row,
    even if project_link matches an existing project -- there is no
    update/upsert path, so a caller cannot alter another project's data by
    re-submitting its project_link. Any resulting duplicates are expected to
    be resolved by staff on the admin side.
        {"project": { ...project fields... }}
    """
    if request.method == "POST":
        return _powered_by_post(request)

    authenticated = request.user.is_staff
    if authenticated:
        queryset = Project.objects.all()
    else:
        # A profile with an internal- or mcp-tier (staff-only system tiers) live API project is never listed. A settings-created profile
        # is listed only while it has a live API project; a legacy listing needs none.
        live_api_projects = ApiProject.objects.filter(profile=OuterRef("pk"), deleted_at__isnull=True)
        queryset = (
            Project.objects.filter(
                is_published=True,
                request_not_to_publish=False,
                deleted_at__isnull=True,
            )
            .filter(
                ~Exists(live_api_projects.filter(tier_id__in=("internal", "mcp"))),
            )
            .filter(
                ~Q(submission_source=SubmissionSource.DEVELOPER_SETTINGS) | Exists(live_api_projects),
            )
        )
    projects = [project.contents(authenticated=authenticated) for project in queryset]
    return jsonResponse({"projects": projects})


def _formstack_signature_ok(request):
    """
    Formstack signs the raw webhook payload and sends the signature in the
    "X-FS-Signature" header (as "sha256=<hex digest>"), computed with the
    webhook's configured secret. POWERED_BY_FORMSTACK_HMAC_SECRET lives only
    in the untracked sefaria/local_settings.py / env, never in source control.
    """
    secret = getattr(settings, "POWERED_BY_FORMSTACK_HMAC_SECRET", None)
    sent = request.headers.get("X-FS-Signature", "")
    if not secret or not sent:
        return False
    # request.body = the exact bytes received; never re-serialise a parsed dict
    digest = hmac.new(secret.encode(), request.body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(f"sha256={digest}", sent)


def _convert_to_publish_form_format(cleaned):
    """
    Save categories, tools and monthly users in the new publish form's format (ids), so the form reopens a Formstack
    submission and the gallery reads one format. Project.contents() turns the ids back into labels for the gallery.
    What doesn't fit (the text typed under "Other") goes to the staff-only notes.
    """
    # clean_and_default_post_body accepts any JSON type for these; the model stores them as text anyway.
    for field in ("project_category", "project_reach", "notes"):
        value = cleaned.get(field)
        if isinstance(value, list):
            cleaned[field] = ", ".join(str(item) for item in value)
        elif value is not None and not isinstance(value, str):
            cleaned[field] = str(value)
    lines = []
    if "project_category" in cleaned:
        cleaned["project_category"], category_lines = convert_category(cleaned["project_category"])
        lines += category_lines
    if "sefaria_tools_used" in cleaned:
        cleaned["sefaria_tools_used"], tool_lines = convert_tools(cleaned["sefaria_tools_used"])
        lines += tool_lines
    if "project_reach" in cleaned:
        cleaned["project_reach"] = convert_reach(cleaned["project_reach"])
    notes = append_notes(cleaned.get("notes"), lines, NOTES_HEADING)
    if notes:
        cleaned["notes"] = notes


def _powered_by_post(request):
    if not _formstack_signature_ok(request):  ## BEFORE json.loads
        return jsonResponse({"error": "Unauthorized"}, status=401)
    try:
        body = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return jsonResponse({"error": "Request body must be valid JSON"}, status=400)

    # "FormID" is part of Formstack's webhook envelope and never appears in
    # the clean-field POST contract, so its presence identifies a raw
    # Formstack submission that needs translating first.
    if isinstance(body, dict) and "FormID" in body:
        body = translate_formstack_payload(body)

    cleaned, error = clean_and_default_post_body(body)
    if error:
        return jsonResponse({"error": error}, status=400)

    _convert_to_publish_form_format(cleaned)
    cleaned.setdefault("submission_source", SubmissionSource.FORMSTACK)
    cleaned.setdefault("submission_date", timezone.now())
    # Consent is assumed; a submitter who explicitly asks not to be published never is.
    if cleaned.get("request_not_to_publish") is True:
        cleaned["is_published"] = False

    # No upsert: project_link is a public field (visible via GET), so keying
    # a write off it would let anyone overwrite an existing project's data by
    # POSTing its project_link back with different content. Every POST
    # inserts a new row instead; is_published defaults to True (model
    # default), and staff can unpublish and reconcile any resulting
    # project_link duplicates on the admin side.
    project = Project.objects.create(**cleaned)
    queue_salesforce_sync(project_ids=[project.id])
    authenticated = request.user.is_staff
    return jsonResponse({"project": project.contents(authenticated=authenticated)}, status=201)
