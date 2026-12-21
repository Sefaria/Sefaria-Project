"""
Developer settings: a developer's projects (Powered by Sefaria rows they own) and their API keys,
the developer profile kept in the user's profile settings, and the email check that gates them.

An account may use developer settings while its current email is verified: Google or Apple
reported that address as verified, or it was confirmed through the emailed link (allauth's
EmailAddress). Changing the account email therefore ends verification until the new address is
confirmed; existing keys keep working, but no new project or key can be created.
"""

import ipaddress
import logging
import re
from datetime import UTC, datetime, timedelta
from datetime import timezone as dt_timezone
from urllib.error import URLError
from urllib.parse import urlsplit

import idna
from allauth.account import app_settings as account_settings
from allauth.account.models import EmailAddress, EmailConfirmationHMAC
from django.conf import settings
from django.contrib.auth import SESSION_KEY, get_user_model
from django.core import signing
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator, validate_email
from django.db import transaction
from django.utils import timezone
from django_recaptcha import client as recaptcha_client
from django_recaptcha.constants import TEST_PRIVATE_KEY, TEST_PUBLIC_KEY
from publicsuffixlist import PublicSuffixList

from sefaria.model.user_profile import UserProfile
from sefaria.system.database import db
from sefaria.system.exceptions import InputError

from .models import KEY_DISPLAY_PREFIX, ApiKey, ApiProject, Project, Purpose, SubmissionSource, TechnicalLevel

MAX_KEYS_PER_PROJECT = 5
MAX_PROJECTS_PER_ACCOUNT = 10
# Staff raise an account's project limit in admin by adding it to this group.
RAISED_PROJECT_LIMIT_GROUP = "Developer project limit raised"
RAISED_MAX_PROJECTS_PER_ACCOUNT = 100
MAX_DESCRIPTION_LENGTH = 150
MAX_PROFILE_DESCRIPTION_LENGTH = 300
MAX_PUBLISH_ANSWER_LENGTH = 2000
MAX_PUBLISH_CHOICES = 20
# "What kind of project is it?" on the publish form. project_category holds the chosen ids joined with commas.
PUBLISH_CATEGORIES = ("learning", "ai", "visualization", "community", "extensions", "other")

ENABLED_SETTING = "developer_enabled"
PROFILE_SETTING = "developer_profile"
# Set on the request while confirm_email holds the account lock: sso.adapters.SefariaAccountAdapter confirms an
# address for no other caller (allauth's own confirm page and headless endpoint would skip the lock and its checks).
EMAIL_CONFIRMATION_FLAG = "developer_email_confirmation_locked"
CONFIRMATION_SENT_SETTING = "developer_confirmation_sent_at"
# The address that pending link went to: a link sent before the account email changed doesn't count.
CONFIRMATION_SENT_TO_SETTING = "developer_confirmation_sent_to"
# The times of the sends in the last day now live in their own Mongo collection (THROTTLE_COLLECTION), where a
# whole-profile save cannot overwrite them; this setting is only read, for sends an older version recorded. Never
# cleared by cancelling or confirming, so neither resets the limits.
CONFIRMATION_SENDS_SETTING = "developer_confirmation_sends"
THROTTLE_COLLECTION = "developer_confirmation_throttle"
CONFIRMATION_COOLDOWN = timedelta(seconds=60)
CONFIRMATION_DAILY_LIMIT = 5
CONFIRMATION_LINK_MAX_AGE = timedelta(days=account_settings.EMAIL_CONFIRMATION_EXPIRE_DAYS)
SSO_PROVIDERS = ("google", "apple")

# Written only through developer settings; the generic profile APIs drop them.
DEVELOPER_PROFILE_SETTINGS = (
    ENABLED_SETTING,
    PROFILE_SETTING,
    CONFIRMATION_SENT_SETTING,
    CONFIRMATION_SENT_TO_SETTING,
    CONFIRMATION_SENDS_SETTING,
)

# A key's value is sent only when its owner asks, at most REVEAL_LIMIT times per REVEAL_WINDOW seconds per account.
# Every attempt counts, a failed one included, so guessing key ids is throttled too.
REVEAL_LIMIT = 20
REVEAL_WINDOW = 60
REVEAL_THROTTLE_PREFIX = "developer-key-reveal:"

audit_logger = logging.getLogger("powered_by.key_reveal")
logger = logging.getLogger(__name__)

_url_validator = URLValidator(schemes=["http", "https"])
# A public host name, as the settings page checks it: dotted labels and a top-level domain of letters or
# punycode. No IP addresses, localhost, single labels or trailing dot.
WEBSITE_HOST_RE = re.compile(
    r"^(?=.{4,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:[a-z]{2,63}|xn--[a-z0-9-]{2,59})$"
)


class CooldownError(Exception):
    """Too soon to send another confirmation email; retry_after is in whole seconds."""

    def __init__(self, retry_after, message="Wait a minute before asking for another email."):
        super().__init__(message)
        self.retry_after = retry_after


class LinkStatus:
    """What opening an emailed confirmation link did."""

    CONFIRMED = "confirmed"
    ALREADY_CONFIRMED = "already-confirmed"
    EXPIRED = "expired"
    NOT_ACCOUNT_EMAIL = "not-account-email"
    ADDRESS_IN_USE = "address-in-use"
    INVALID = "invalid"


def settings_enabled(user):
    if not getattr(settings, "DEVELOPER_SETTINGS_ENABLED", False):
        return False
    return not getattr(settings, "DEVELOPER_SETTINGS_STAFF_ONLY", False) or bool(getattr(user, "is_staff", False))


def login_may_enable_settings(request):
    """True when developer settings are on for staff only and the visitor, being logged out, may be staff."""
    return (
        getattr(settings, "DEVELOPER_SETTINGS_ENABLED", False)
        and getattr(settings, "DEVELOPER_SETTINGS_STAFF_ONLY", False)
        and not request.user.is_authenticated
        and request.method == "GET"
    )


def iso(dt):
    return dt.isoformat() if dt else None


def _origin_host(hostname):
    """A host as browsers write it in the Origin header: punycode for a non-Latin name, IPv6 in brackets."""
    try:
        return f"[{ipaddress.IPv6Address(hostname).compressed}]"
    except ValueError:
        pass
    try:
        return idna.encode(hostname, uts46=True).decode("ascii")
    except idna.IDNAError:
        return hostname.lower()


def domain_of(url):
    """
    The domain a restricted key works on: the website's host, lowercase, in ASCII (punycode)
    form, without a leading www., scheme or port. The auth service accepts an Origin whose host
    is this domain or a subdomain of it; an IP address only matches itself.
    """
    host = _origin_host(urlsplit(url).hostname or "").rstrip(".")
    return host[len("www.") :] if host.startswith("www.") else host


# A key restricted to a public suffix (co.uk, vercel.app, github.io, ...) would work for every site under it, so
# that is refused; a site of one's own under it (myapp.vercel.app) is fine. The Public Suffix List's private
# section covers most shared hosts; these are shared hosts it doesn't list.
PUBLIC_SUFFIXES = PublicSuffixList()
EXTRA_SHARED_HOSTS = frozenset(
    {
        "sites.google.com",
        "googleusercontent.com",
        "wordpress.com",
        "squarespace.com",
        "netlify.com",
        "glitch.me",
        "railway.app",
        "codesandbox.io",
        "stackblitz.io",
    }
)

SHARED_DOMAIN_ERROR = (
    "A key can't be restricted to {domain}, because other people's sites share it. Use your "
    "site's own address, such as yourapp.{domain}, or leave the key unrestricted."
)
NOT_A_DOMAIN_ERROR = (
    "A key can't be restricted to {domain}, because it isn't a public domain. Leave keys "
    "you use for local development unrestricted."
)


def _is_ip(host):
    try:
        ipaddress.ip_address(host.strip("[]"))
        return True
    except ValueError:
        return False


def check_restrictable(domain):
    """Raises InputError when a key restricted to the domain would work for sites that aren't the owner's."""
    if _is_ip(domain):
        return
    if "." not in domain:
        raise InputError(NOT_A_DOMAIN_ERROR.format(domain=domain))
    if domain in EXTRA_SHARED_HOSTS or PUBLIC_SUFFIXES.is_public(domain):
        raise InputError(SHARED_DOMAIN_ERROR.format(domain=domain))


def session_login(request):
    """
    The user signed in through this browser's session cookie. Other ways a request can carry a
    user, such as the Library Assistant's X-Session-ID token, don't count for developer settings.
    """
    user = request.user
    return user.is_authenticated and request.session.get(SESSION_KEY) == str(user.pk)


# --- Verification ------------------------------------------------------------


def sso_connected(request):
    """
    Whether a Google or Apple login of this account vouches for the account email: the provider
    marked that address verified at the last sign-in. Signing in with an address the provider
    hasn't verified doesn't count; that account confirms by link instead.
    """
    email = (request.user.email or "").lower()
    if not email:
        return False
    for account in request.user.socialaccount_set.filter(provider__in=SSO_PROVIDERS):
        addresses = account.get_provider(request).extract_email_addresses(account.extra_data or {})
        if any(a.verified and a.email.lower() == email for a in addresses):
            return True
    return False


def account_email_address(user):
    return EmailAddress.objects.filter(user=user, email__iexact=user.email).first()


def email_verified(user):
    address = account_email_address(user)
    return bool(address and address.verified)


def account_verified(request):
    return sso_connected(request) or email_verified(request.user)


def forget_email_address(user, email):
    """
    Called when the account email changes away from `email`. allauth's login backend accepts any
    address with a row in EmailAddress, so a row left for the old address would keep it working
    as a login, while password reset only knows the account email.
    """
    EmailAddress.objects.filter(user=user, email__iexact=email).delete()


def confirmation_for(user):
    address = account_email_address(user)
    if address is None:
        # An account whose email changed still has a primary address row for the old one.
        has_primary = EmailAddress.objects.filter(user=user, primary=True).exists()
        address = EmailAddress.objects.create(
            user=user, email=user.email.lower(), primary=not has_primary, verified=False
        )
    return EmailConfirmationHMAC(address)


def _address_id_of_link(key):
    """The EmailAddress id an emailed link was signed for, however old the link, or None if we didn't sign it."""
    try:
        return signing.loads(key, salt=account_settings.SALT)
    except signing.BadSignature:
        return None


def account_of_link(key):
    """
    The id of the account an emailed link was sent to, or None if we didn't sign it or its address is gone. Only for
    analytics: the link pages need no login, and this ties a visit to them to the account (the id GA already gets as
    user_id for signed-in users).
    """
    pk = _address_id_of_link(key)
    if pk is None:
        return None
    return EmailAddress.objects.filter(pk=pk).values_list("user_id", flat=True).first()


def address_of_link(key):
    """The address an emailed link was sent for, or None if we didn't sign it or the address is gone."""
    pk = _address_id_of_link(key)
    if pk is None:
        return None
    return EmailAddress.objects.select_related("user").filter(pk=pk).first()


def link_expired(key):
    try:
        signing.loads(key, salt=account_settings.SALT, max_age=CONFIRMATION_LINK_MAX_AGE)
    except signing.SignatureExpired:
        return True
    return False


def is_account_email(address):
    return address.email.lower() == (address.user.email or "").lower()


def verified_elsewhere(address):
    """Another account already verified this address, so allauth won't verify it for this one."""
    return (
        EmailAddress.objects.filter(email__iexact=address.email, verified=True).exclude(user=address.user_id).exists()
    )


def confirm_email(request, key):
    """
    Confirms the address behind an emailed link and turns developer settings on for its
    account. Opening it needs no login. Returns a LinkStatus: a link for an address that is no
    longer the account email is refused, as is one older than the link lifetime.

    The account's auth row is locked from the check to the confirmation, and the address and the account email
    are read again under that lock: allauth's confirmation sets the account email to the address it confirms, so a
    link for a previous address, checked just before an email change, would otherwise undo that change.
    """
    pk = _address_id_of_link(key)
    if pk is None:
        return LinkStatus.INVALID
    owner_id = EmailAddress.objects.filter(pk=pk).values_list("user_id", flat=True).first()
    # A missing address was removed from its account when the account email changed.
    if owner_id is None:
        return LinkStatus.NOT_ACCOUNT_EMAIL
    with transaction.atomic():
        get_user_model().objects.select_for_update().filter(pk=owner_id).first()
        address = address_of_link(key)
        if address is None or address.user_id != owner_id or not is_account_email(address):
            return LinkStatus.NOT_ACCOUNT_EMAIL
        if address.verified:
            return LinkStatus.ALREADY_CONFIRMED
        if link_expired(key):
            return LinkStatus.EXPIRED
        if verified_elsewhere(address):
            return LinkStatus.ADDRESS_IN_USE
        setattr(request, EMAIL_CONFIRMATION_FLAG, True)
        if EmailConfirmationHMAC(address).confirm(request) is None:
            return LinkStatus.INVALID
        profile = UserProfile(id=address.user_id)
        profile.settings[ENABLED_SETTING] = True
        profile.settings.pop(CONFIRMATION_SENT_SETTING, None)
        profile.settings.pop(CONFIRMATION_SENT_TO_SETTING, None)
        profile.save()
    return LinkStatus.CONFIRMED


def user_for_new_link(key):
    """
    The account an expired link was sent to, if a new link may go to it: the link's address is
    still the account email and isn't confirmed yet. Otherwise LookupError.
    """
    address = address_of_link(key)
    if address is None or not is_account_email(address) or address.verified:
        raise LookupError("This link can't be renewed.")
    return address.user


# --- State -------------------------------------------------------------------


def serialize_key(api_key):
    return {
        "id": str(api_key.id),
        "label": api_key.label,
        # Never the value: that comes from the reveal endpoint, so no state response, page or cache holds it.
        "prefix": api_key.key[:KEY_DISPLAY_PREFIX],
        "created": iso(api_key.created_at),
        "restrictToWebsite": bool(api_key.allowed_origins),
    }


def serialize_project(api_project):
    profile = api_project.profile
    keys = [k for k in api_project.api_keys.all() if k.revoked_at is None]
    return {
        "id": str(api_project.id),
        "name": profile.project_name,
        "description": profile.project_desc,
        "organization": profile.organization,
        "websiteUrl": profile.project_link,
        "purpose": profile.purpose,
        "visibility": "private" if profile.request_not_to_publish else "public",
        "aiAssisted": profile.vibe_coded,
        "linkedListing": profile.submission_source != SubmissionSource.DEVELOPER_SETTINGS,
        "poweredBy": serialize_publish_answers(profile),
        "consentWithdrawnAt": iso(profile.consent_withdrawn_at),
        "contactEmail": api_project.contact_email,
        "keys": [serialize_key(k) for k in keys],
    }


def owned_projects(user):
    """The account's live API projects, each with its profile and keys."""
    return (
        ApiProject.objects.filter(owner=user, deleted_at__isnull=True)
        .select_related("profile")
        .prefetch_related("api_keys")
        .order_by("-created_at")
    )


def developer_state(request):
    user = request.user
    profile = UserProfile(id=user.id)
    verified = account_verified(request)
    sent_at = None
    if not verified and profile.settings.get(CONFIRMATION_SENT_TO_SETTING) == (user.email or "").lower():
        sent_at = profile.settings.get(CONFIRMATION_SENT_SETTING)
    state = {
        "developerEnabled": bool(profile.settings.get(ENABLED_SETTING)),
        "ssoConnected": sso_connected(request),
        "emailVerified": email_verified(user),
        "confirmationSentAt": sent_at,
        "profile": serialize_profile(profile.settings.get(PROFILE_SETTING)),
        "projects": [serialize_project(p) for p in owned_projects(user)],
        "maxKeysPerProject": MAX_KEYS_PER_PROJECT,
        "maxProjects": max_projects(user),
    }
    return state


# --- Profile -----------------------------------------------------------------

FIELD_LABELS = {
    "developerName": "The name",
    "description": "The description",
    "additionalEmail": "The additional email",
    "name": "The project name",
    "organization": "The organization",
    "websiteUrl": "The website",
    "contactEmail": "The contact email",
    "currentRole": "The current role",
    "sourceCode": "The source code link",
    "otherTech": "The other technologies",
    "inspiration": "What inspired you",
    "monthlyUsers": "The monthly users",
    "anythingElse": "Anything else",
}


# api_project.contact_email is a varchar(254), the length of an email address.
CONTACT_EMAIL_MAX_LENGTH = 254


def _text(data, field, max_length=255):
    label = FIELD_LABELS.get(field, field)
    value = data.get(field, "")
    if not isinstance(value, str):
        raise InputError(f"{label} must be text.")
    value = value.strip()
    if len(value) > max_length:
        raise InputError(f"{label} can be at most {max_length} characters.")
    return value


def _technical_level(data):
    """The answer to "What best describes you?", or None when it's left out or empty."""
    value = data.get("technicalLevel") or None
    if value is not None and value not in TechnicalLevel.values:
        raise InputError("Choose what best describes you from the list.")
    return value


def serialize_profile(stored):
    """
    The stored profile, with technicalLevel read from the older yes/no notADeveloper when a profile has only that
    (yes reads as Somewhat technical, since Somewhat and Not were both stored as yes).
    """
    if not stored:
        return stored
    profile = {k: v for k, v in stored.items() if k != "notADeveloper"}
    if not profile.get("technicalLevel") and "notADeveloper" in stored:
        profile["technicalLevel"] = (
            TechnicalLevel.SOMEWHAT.value if stored["notADeveloper"] else TechnicalLevel.VERY.value
        )
    return profile


def clean_profile(data):
    if not isinstance(data, dict):
        raise InputError("The profile must be a JSON object.")
    profile = {
        "developerName": _text(data, "developerName"),
        "description": _text(data, "description", MAX_PROFILE_DESCRIPTION_LENGTH),
        "additionalEmail": _text(data, "additionalEmail"),
        "termsAccepted": bool(data.get("termsAccepted")),
        "developerNews": bool(data.get("developerNews")),
        "technicalLevel": _technical_level(data),
    }
    if not profile["termsAccepted"]:
        raise InputError("Accept the Terms of Use to continue.")
    if profile["additionalEmail"]:
        try:
            validate_email(profile["additionalEmail"])
        except ValidationError:
            raise InputError("The additional email is not a valid address.")
    return profile


def drop_developer_settings(profile_settings):
    """Removes the developer settings from profile settings a client sent, in place."""
    if isinstance(profile_settings, dict):
        for key in DEVELOPER_PROFILE_SETTINGS:
            profile_settings.pop(key, None)
    return profile_settings


def save_profile(user, data):
    profile = UserProfile(id=user.id)
    cleaned = clean_profile(data)
    if cleaned["technicalLevel"] is None:
        # An older page (a cached bundle) sends notADeveloper and no technicalLevel: keep the stored answer,
        # or read it from notADeveloper, instead of erasing it.
        stored = serialize_profile(profile.settings.get(PROFILE_SETTING)) or {}
        legacy = serialize_profile({"notADeveloper": data["notADeveloper"]}) if "notADeveloper" in data else {}
        cleaned["technicalLevel"] = stored.get("technicalLevel") or legacy.get("technicalLevel")
    profile.settings[PROFILE_SETTING] = cleaned
    profile.save()
    return profile.settings[PROFILE_SETTING]


def enable(request):
    if not account_verified(request):
        raise InputError("Confirm your email before turning on developer settings.")
    profile = UserProfile(id=request.user.id)
    profile.settings[ENABLED_SETTING] = True
    profile.save()


def developer_enabled(user):
    return bool(UserProfile(id=user.id).settings.get(ENABLED_SETTING))


def require_developer(request):
    """
    Developer settings were set up. Managing what exists (editing, deleting, revoking) needs only
    this, so an account whose email changed keeps control of its projects and keys.
    """
    profile = UserProfile(id=request.user.id)
    if not (profile.settings.get(ENABLED_SETTING) and profile.settings.get(PROFILE_SETTING)):
        raise PermissionError("Developer settings are not set up for this account.")
    return profile


def require_verified_developer(request, message="Confirm your email address to create projects and keys."):
    """
    Developer settings were set up and the current account email is verified: needed to add projects and keys,
    and to submit a project to Powered by.
    """
    profile = require_developer(request)
    if not account_verified(request):
        raise PermissionError(message)
    return profile


def _recent_sends(profile, now):
    """The sends an older version kept in the profile settings: still counted, never written any more."""
    sends = []
    for sent in profile.settings.get(CONFIRMATION_SENDS_SETTING, []):
        try:
            sent_at = datetime.fromisoformat(sent)
        except (TypeError, ValueError):
            continue
        if now - sent_at < timedelta(days=1):
            sends.append(sent_at)
    return sorted(sends)


def _seconds(delta):
    return int(delta.total_seconds()) + 1


def _aware(moment):
    """Mongo returns UTC datetimes without a zone."""
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _ceil_to_millisecond(moment):
    """Mongo keeps milliseconds; rounding a send up never shortens a wait."""
    micro = -(-moment.microsecond // 1000) * 1000
    return moment.replace(microsecond=0) + timedelta(microseconds=micro)


def _throttle_error(sends, now):
    """The CooldownError for these send times, or None if another email may go."""
    if sends and now - sends[-1] < CONFIRMATION_COOLDOWN:
        return CooldownError(_seconds(CONFIRMATION_COOLDOWN - (now - sends[-1])))
    if len(sends) >= CONFIRMATION_DAILY_LIMIT:
        return CooldownError(
            _seconds(timedelta(days=1) - (now - sends[-CONFIRMATION_DAILY_LIMIT])),
            f"You've asked for {CONFIRMATION_DAILY_LIMIT} links today. Try again tomorrow, or contact hello@sefaria.org.",
        )
    return None


def _reserve_throttle_slot(user, now):
    """
    Atomically checks the limits and records a send in the account's throttle document. The throttle lives in its
    own Mongo collection, not in the profile settings: UserProfile.save() rewrites the whole settings object, so a
    stale profile save could erase it. The check and the record are one conditional update, so they cannot be split.
    Raises CooldownError.
    """
    throttle = db[THROTTLE_COLLECTION]
    day_ago = now - timedelta(days=1)
    # The first use takes over whatever an older version kept in the profile settings.
    legacy = _recent_sends(UserProfile(id=user.id), now)
    throttle.update_one({"uid": user.id}, {"$setOnInsert": {"sends": legacy}}, upsert=True)
    throttle.update_one({"uid": user.id}, {"$pull": {"sends": {"$lte": day_ago}}})
    reserved = throttle.update_one(
        {
            "uid": user.id,
            "sends": {"$not": {"$elemMatch": {"$gt": now - CONFIRMATION_COOLDOWN}}},
            f"sends.{CONFIRMATION_DAILY_LIMIT - 1}": {"$exists": False},
        },
        {"$push": {"sends": _ceil_to_millisecond(now)}},
    )
    if reserved.modified_count == 1:
        return
    document = throttle.find_one({"uid": user.id}) or {}
    sends = sorted(_aware(sent) for sent in document.get("sends", []))
    raise _throttle_error(sends, now) or CooldownError(_seconds(CONFIRMATION_COOLDOWN))


def reserve_confirmation_send(user):
    """
    Atomically checks the limits and records this send, so concurrent requests for one account
    cannot both pass. The account's auth row is locked around the check and the write; the caller
    sends the email afterwards, so a failed send still throttles. Raises CooldownError.
    """
    with transaction.atomic():
        _lock_account(user)
        _reserve_throttle_slot(user, timezone.now())
        mark_confirmation_sent(user, True)


def _lock_account(user):
    get_user_model().objects.select_for_update().get(pk=user.pk)


def mark_confirmation_sent(user, sent):
    """
    Every write of the confirmation settings holds the account's row lock: UserProfile.save()
    rewrites the whole profile, so an unlocked cancel could erase a concurrent send's timestamp.
    """
    with transaction.atomic():
        _lock_account(user)
        profile = UserProfile(id=user.id)
        if sent:
            now = timezone.now()
            profile.settings[CONFIRMATION_SENT_SETTING] = iso(now)
            profile.settings[CONFIRMATION_SENT_TO_SETTING] = (user.email or "").lower()
        else:
            profile.settings.pop(CONFIRMATION_SENT_SETTING, None)
            profile.settings.pop(CONFIRMATION_SENT_TO_SETTING, None)
        profile.save()


# --- Projects ----------------------------------------------------------------


def clean_project_fields(data):
    if not isinstance(data, dict):
        raise InputError("The project must be a JSON object.")
    fields = {
        "name": _text(data, "name"),
        "description": _text(data, "description", MAX_DESCRIPTION_LENGTH),
        "organization": _text(data, "organization"),
        "websiteUrl": _text(data, "websiteUrl", 200),
        "visibility": data.get("visibility"),
        # None when the request leaves it out or empty, so an edit keeps the stored answer.
        "purpose": data.get("purpose") or None,
        "aiAssisted": bool(data.get("aiAssisted")),
        # None when the request leaves it out, so an edit keeps the stored address.
        "contactEmail": _text(data, "contactEmail", CONTACT_EMAIL_MAX_LENGTH) if "contactEmail" in data else None,
        # Only the publish form sends these; other saves leave the stored answers as they are.
        "poweredBy": clean_publish_answers(data["poweredBy"]) if "poweredBy" in data else None,
    }
    if not fields["name"]:
        raise InputError("Give the project a name.")
    if fields["visibility"] not in ("public", "private"):
        raise InputError("Choose whether the project is public or private.")
    if fields["purpose"] is not None and fields["purpose"] not in Purpose.values:
        raise InputError("Choose what you are building from the list.")
    if fields["websiteUrl"]:
        try:
            _url_validator(fields["websiteUrl"])
            if not WEBSITE_HOST_RE.match(_origin_host(urlsplit(fields["websiteUrl"]).hostname or "")):
                raise ValidationError("not a public host name")
        except ValidationError:
            raise InputError("The website is not a valid web address.")
    if fields["contactEmail"]:
        try:
            validate_email(fields["contactEmail"])
        except ValidationError:
            raise InputError("The contact email is not a valid address.")
    return fields


def _choices(data, field, allowed=None):
    value = data.get(field, [])
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise InputError(f"{field} must be a list of text.")
    chosen = list(dict.fromkeys(v.strip() for v in value if v.strip()))
    if len(chosen) > MAX_PUBLISH_CHOICES or any(len(v) > 255 for v in chosen):
        raise InputError(f"{field} has too many or too long choices.")
    if allowed is not None and any(v not in allowed for v in chosen):
        raise InputError(f"{field} has a choice that isn't on the form.")
    return chosen


# Matched on by SettingsPage.jsx, which shows the captcha's own error state for it.
CAPTCHA_FAILED_MESSAGE = "Complete the captcha to submit a project to Powered by."


def recaptcha_site_key():
    """The site key the page renders the captcha with (reader.views.base_props): None turns the captcha off."""
    return getattr(settings, "RECAPTCHA_PUBLIC_KEY", TEST_PUBLIC_KEY if settings.DEBUG else None)


def submits_to_powered_by(data, currently_private=None):
    """
    True when a project save sends it to Powered by, which needs a confirmed email and the publish captcha: the
    publish form's poweredBy answers, or a save that turns a project public. currently_private is a function that
    says whether an existing project is private now; it is only called for a public save. Without it (a new project)
    a public save always counts.
    """
    if not isinstance(data, dict):
        return False
    if "poweredBy" in data:
        return True
    return data.get("visibility") == "public" and (currently_private is None or bool(currently_private()))


def verify_publish_captcha(request, token):
    """
    The publish form's reCAPTCHA, checked with Google as /register checks its own. Skipped where no site key is
    set, since the page shows no captcha there either. A missing, used, expired or rejected token, or a check
    that cannot reach Google, is an InputError the form shows on the captcha.
    """
    if not recaptcha_site_key():
        return
    if not isinstance(token, str) or not token:
        raise InputError(CAPTCHA_FAILED_MESSAGE)
    try:
        result = recaptcha_client.submit(
            recaptcha_response=token,
            private_key=getattr(settings, "RECAPTCHA_PRIVATE_KEY", TEST_PRIVATE_KEY),
            # Only a hint to Google. Never X-Forwarded-For, which the client can set to anything.
            remoteip=request.META.get("REMOTE_ADDR", ""),
        )
    except (URLError, OSError, ValueError, KeyError):
        logger.warning("Could not verify the Powered by publish captcha", exc_info=True)
        raise InputError(CAPTCHA_FAILED_MESSAGE)
    if not result.is_valid:
        logger.info("Powered by publish captcha rejected: %s", result.error_codes)
        raise InputError(CAPTCHA_FAILED_MESSAGE)


def clean_publish_answers(data):
    """The Powered by answers from the publish form, as sent next to the project's own fields."""
    if not isinstance(data, dict):
        raise InputError("The publish answers must be a JSON object.")
    answers = {
        "showName": bool(data.get("showName")),
        "currentRole": _text(data, "currentRole"),
        "technicalLevel": _technical_level(data),
        "categories": _choices(data, "categories", PUBLISH_CATEGORIES),
        "sourceCode": _text(data, "sourceCode", 200),
        "tools": _choices(data, "tools"),
        "otherTech": _text(data, "otherTech", MAX_PUBLISH_ANSWER_LENGTH),
        "inspiration": _text(data, "inspiration", MAX_PUBLISH_ANSWER_LENGTH),
        "monthlyUsers": _text(data, "monthlyUsers"),
        "anythingElse": _text(data, "anythingElse", MAX_PUBLISH_ANSWER_LENGTH),
        "addedLogo": bool(data.get("addedLogo")),
        "addedDonateLink": bool(data.get("addedDonateLink")),
    }
    if not answers["categories"]:
        raise InputError("Choose at least one category.")
    if answers["sourceCode"]:
        try:
            _url_validator(answers["sourceCode"])
        except ValidationError:
            raise InputError("The source code link is not a valid web address.")
    return answers


def serialize_publish_answers(profile):
    categories = [c.strip() for c in (profile.project_category or "").split(",")]
    return {
        "showName": profile.show_name,
        "currentRole": profile.job_title,
        "technicalLevel": profile.technical_level,
        "categories": [c for c in categories if c in PUBLISH_CATEGORIES],
        "sourceCode": profile.project_source_code or "",
        "tools": profile.sefaria_tools_used if isinstance(profile.sefaria_tools_used, list) else [],
        "otherTech": profile.tech_used_raw,
        "inspiration": profile.project_why,
        "monthlyUsers": profile.project_reach,
        "anythingElse": profile.anything_else or "",
        "addedLogo": profile.has_pbs_logo,
        "addedDonateLink": profile.has_donate_link,
    }


def _apply_publish_answers(project, answers):
    project.show_name = answers["showName"]
    project.job_title = answers["currentRole"]
    if answers["technicalLevel"] is not None:
        project.technical_level = answers["technicalLevel"]
        project.is_developer = answers["technicalLevel"] == TechnicalLevel.VERY
    project.project_category = ",".join(answers["categories"])
    project.project_source_code = answers["sourceCode"] or None
    project.sefaria_tools_used = answers["tools"]
    project.tech_used_raw = answers["otherTech"]
    project.project_why = answers["inspiration"]
    project.project_reach = answers["monthlyUsers"]
    project.anything_else = answers["anythingElse"]
    project.has_pbs_logo = answers["addedLogo"]
    project.has_donate_link = answers["addedDonateLink"]


def _apply_fields(project, fields):
    project.project_name = fields["name"]
    project.project_desc = fields["description"]
    project.organization = fields["organization"]
    project.project_link = fields["websiteUrl"]
    project.vibe_coded = fields["aiAssisted"]
    if fields["purpose"] is not None:
        project.purpose = fields["purpose"]
    if fields["poweredBy"] is not None:
        _apply_publish_answers(project, fields["poweredBy"])


def _set_visibility(project, visibility):
    """
    Public is the owner's consent to be listed on Powered by Sefaria; private sets request_not_to_publish,
    which also unpublishes (Project.save).

    A settings-made project that has been private since it was created is listed as soon as its owner makes
    it public, like a new public project; staff review it afterwards. A project whose owner withdrew consent,
    and a linked listing, stay unlisted until staff publish them: going private hides staff's unpublish
    behind the owner's request, so only staff can tell whether it may be listed again.
    """
    if visibility == "public":
        if (
            project.request_not_to_publish
            and project.consent_withdrawn_at is None
            and project.submission_source == SubmissionSource.DEVELOPER_SETTINGS
        ):
            project.is_published = True
        project.request_not_to_publish = False
        project.consent_withdrawn_at = None
    elif not project.request_not_to_publish:
        project.request_not_to_publish = True
        project.consent_withdrawn_at = timezone.now()


def get_owned_project(user, project_id):
    try:
        return owned_projects(user).get(id=int(project_id))
    except (ApiProject.DoesNotExist, ValueError):
        raise LookupError("No such project.")


def _lock_owned_project(user, project_id):
    """
    The owned, undeleted API project with its row locked until the transaction ends, so key creation,
    project edits and deletion of one project run one at a time. Call inside transaction.atomic().

    The profile is read only after the lock is held: one joined into the locking query can be the version from
    before the edit this lock waited for, since Postgres re-checks only the locked row.
    """
    try:
        api_project = ApiProject.objects.select_for_update().get(
            id=int(project_id), owner=user, deleted_at__isnull=True
        )
    except (ApiProject.DoesNotExist, ValueError):
        raise LookupError("No such project.")
    api_project.profile = Project.objects.get(pk=api_project.profile_id)
    return api_project


def max_projects(user):
    if user.groups.filter(name=RAISED_PROJECT_LIMIT_GROUP).exists():
        return RAISED_MAX_PROJECTS_PER_ACCOUNT
    return MAX_PROJECTS_PER_ACCOUNT


def _check_project_limit(user):
    """Call inside transaction.atomic(): holds the account's row lock so concurrent creates count each other."""
    _lock_account(user)
    limit = max_projects(user)
    if owned_projects(user).count() >= limit:
        raise InputError(f"An account can have at most {limit} projects. To add more, contact developers@sefaria.org.")


def _unpublish(profile):
    profile.request_not_to_publish = True
    profile.is_published = False
    profile.save()


def _is_submission(fields, was_public):
    """The publish form (the only save that sends Powered by answers) turning a new project public: one submission."""
    return fields["poweredBy"] is not None and fields["visibility"] == "public" and not was_public


def _after_submission(on_submitted, api_project, made_public=False):
    """
    Calls on_submitted(api_project_id, submitted_at, made_public) once the transaction commits. made_public marks
    an existing project going from private to public.
    """
    if on_submitted is None:
        return
    api_project_id, submitted_at = api_project.id, timezone.now()
    transaction.on_commit(lambda: on_submitted(api_project_id, submitted_at, made_public))


@transaction.atomic
def create_project(user, data, on_submitted=None):
    """
    Creates the profile of a settings-made project and its API project. Returns the API project.
    on_submitted runs after commit when the save is a Powered by submission.
    """
    fields = clean_project_fields(data)
    _check_project_limit(user)
    profile = Project(
        submission_source=SubmissionSource.DEVELOPER_SETTINGS,
        submission_date=timezone.now(),
        creator=user.get_full_name(),
        creator_email=user.email,
        request_not_to_publish=fields["visibility"] != "public",
    )
    _apply_fields(profile, fields)
    profile.save()
    api_project = ApiProject.objects.create(profile=profile, owner=user, contact_email=fields["contactEmail"] or "")
    if _is_submission(fields, was_public=False):
        _after_submission(on_submitted, api_project)
    return api_project


@transaction.atomic
def update_project(user, project_id, data, on_submitted=None):
    """
    Restricted keys follow the website to a new address. Removing the website turns the website
    limit off on every key that had it, in the same save: the settings page warns first and names
    those keys (Penina, 2026-11-09). on_submitted runs after commit when the save makes a private project public,
    with or without the publish form's answers.
    """
    api_project = _lock_owned_project(user, project_id)
    profile = api_project.profile
    fields = clean_project_fields(data)
    old_link = profile.project_link
    was_public = not profile.request_not_to_publish
    restricted_keys = list(api_project.api_keys.filter(revoked_at__isnull=True).exclude(allowed_origins=[]))
    if fields["websiteUrl"] != old_link and fields["websiteUrl"] and restricted_keys:
        check_restrictable(domain_of(fields["websiteUrl"]))
    _apply_fields(profile, fields)
    _set_visibility(profile, fields["visibility"])
    profile.save()
    if fields["contactEmail"] is not None:
        api_project.contact_email = fields["contactEmail"]
    api_project.save()
    if profile.project_link != old_link:
        new_origins = [domain_of(profile.project_link)] if profile.project_link else []
        for api_key in restricted_keys:
            api_key.allowed_origins = new_origins
            api_key.save(update_fields=["allowed_origins"])
    if fields["visibility"] == "public" and not was_public:
        _after_submission(on_submitted, api_project, made_public=True)
    return get_owned_project(user, project_id)


@transaction.atomic
def delete_project(user, project_id):
    soft_delete(_lock_owned_project(user, project_id))


def soft_delete(api_project):
    """Revokes the API project's keys and marks it deleted. Call inside transaction.atomic() with its row locked."""
    now = timezone.now()
    api_project.api_keys.filter(revoked_at__isnull=True).update(revoked_at=now)
    if api_project.deleted_at is not None:
        return
    api_project.deleted_at = now
    api_project.save()
    _unpublish(api_project.profile)


@transaction.atomic
def release_account_projects(user):
    """
    For an account being deleted: every key of its API projects is revoked and live API projects are
    deleted with their profiles unpublished, claimed listings included. The API project rows are locked
    first, in the same order as project edits and key creation take them, then the profiles are read.
    """
    locked = list(ApiProject.objects.select_for_update().filter(owner=user).order_by("id"))
    profiles = Project.objects.in_bulk([api_project.profile_id for api_project in locked])
    for api_project in locked:
        api_project.profile = profiles[api_project.profile_id]
        soft_delete(api_project)
        api_project.owner = None
        api_project.save()


# --- Keys --------------------------------------------------------------------


@transaction.atomic
def create_key(user, project_id, label):
    project = _lock_owned_project(user, project_id)
    label = (label or "").strip() if isinstance(label, str) else ""
    if not label:
        raise InputError("Give the key a name.")
    if len(label) > 100:
        raise InputError("The key name can be at most 100 characters.")
    if project.api_keys.filter(revoked_at__isnull=True).count() >= MAX_KEYS_PER_PROJECT:
        raise InputError(f"A project can have at most {MAX_KEYS_PER_PROJECT} keys.")
    return ApiKey.objects.create(project=project, label=label)


def get_owned_key(user, key_id):
    try:
        return ApiKey.objects.select_related("project__profile").get(
            id=key_id,
            revoked_at__isnull=True,
            project__owner=user,
            project__deleted_at__isnull=True,
        )
    except (ApiKey.DoesNotExist, ValidationError, ValueError):
        raise LookupError("No such key.")


@transaction.atomic
def set_key_restriction(user, key_id, restrict):
    """Holds the API project's row lock, so a concurrent update_project can't remove the website under it."""
    api_key = get_owned_key(user, key_id)
    website = _lock_owned_project(user, api_key.project_id).profile.project_link
    if restrict and not website:
        raise InputError("Add the project's website before restricting a key to it.")
    if restrict:
        check_restrictable(domain_of(website))
    api_key.allowed_origins = [domain_of(website)] if restrict else []
    api_key.save(update_fields=["allowed_origins"])
    return api_key


def _reserve_reveal(user):
    """Counts one reveal against the account's limit. Raises CooldownError over it."""
    name = REVEAL_THROTTLE_PREFIX + str(user.id)
    cache.add(name, 0, REVEAL_WINDOW)
    try:
        count = cache.incr(name)
    except ValueError:  # expired between the add and the incr
        cache.set(name, 1, REVEAL_WINDOW)
        count = 1
    if count > REVEAL_LIMIT:
        raise CooldownError(REVEAL_WINDOW, "Too many requests for key values. Wait a minute and try again.")


def reveal_key(user, key_id):
    """
    The value of a live key of one of the account's projects. An unknown key and another account's key are the
    same LookupError. Logs the user id and the key's display prefix, never the value.
    """
    _reserve_reveal(user)
    api_key = get_owned_key(user, key_id)
    audit_logger.info("API key value revealed: user=%s key=%s", user.id, api_key.key[:KEY_DISPLAY_PREFIX])
    return api_key.key


def revoke_key(user, key_id):
    api_key = get_owned_key(user, key_id)
    api_key.revoked_at = timezone.now()
    api_key.save(update_fields=["revoked_at"])
