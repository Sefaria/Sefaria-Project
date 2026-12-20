"""Builders for the public read endpoints: plain functions from the database to JSON-ready dicts.

Field names and value spellings match what the browser parsed from Strapi, so the frontend code
that consumes them is unchanged (see static/js/context.js, strapiSelection.js, sidebarAds.js,
pageTypes.js and the team, jobs and products pages).
"""

from contextvars import ContextVar
from datetime import timedelta

import sentry_sdk
import structlog
from django.core.exceptions import ValidationError
from django.db.models import Max, Q

from .choices import LOCALES, MessageKind
from .markdown import mobile_text_lines
from .models import ContentChange, JobPosting, Message, Product, SidebarAd, TeamMember
from .serializers import SPECS, iso_z

logger = structlog.get_logger(__name__)

PROMOTIONS_WINDOW = timedelta(days=14)
MOBILE_SCHEMA_VERSION = 1
PROMOTION_TYPES = ("banners", "modals", "sidebarAds")

# While build_promotions runs: dropped rows per content type, for the payload's `meta`.
_dropped_rows = ContextVar("site_content_dropped_rows", default=None)


class RowDropped(Exception):
    def __init__(self, errors):
        super().__init__(errors)
        self.errors = errors


def floor_to_hour(moment):
    return moment.replace(minute=0, second=0, microsecond=0)


def _blank_to_none(value):
    return value if value not in ("", None) else None


def _check(instance):
    """Run field and model validation (no database queries); raise RowDropped with the errors."""
    foreign_keys = [f.name for f in instance._meta.fields if f.is_relation]
    try:
        instance.clean_fields(exclude=foreign_keys)
        instance.clean()
    except ValidationError as error:
        raise RowDropped(error.message_dict if hasattr(error, "error_dict") else {"__all__": error.messages})


def _promotion_type(instance):
    if isinstance(instance, Message):
        return "modals" if instance.kind == MessageKind.MODAL else "banners"
    if isinstance(instance, SidebarAd):
        return "sidebarAds"
    return None


def report_dropped(surface, instance, errors, locale=None):
    details = {
        "surface": surface,
        "model": instance._meta.model_name,
        "object_id": str(instance.pk),
        "document_id": getattr(instance, "document_id", None),
        "locale": locale,
        "errors": errors,
    }
    logger.warning("site_content_row_dropped", **details)
    counts = _dropped_rows.get()
    if counts is not None:
        content_type = _promotion_type(instance)
        if content_type in counts:
            counts[content_type] += 1
    with sentry_sdk.new_scope() as scope:
        scope.set_context("site_content_row", details)
        sentry_sdk.capture_message(
            f"site_content_row_dropped: {details['model']} {details['object_id']}", level="warning"
        )


def _locale_rows(surface, owner, rows, label=None):
    """The valid rows among `rows`, in LOCALES order. Invalid rows are reported and skipped."""
    valid = {}
    for row in rows:
        try:
            if row.locale not in LOCALES:
                raise RowDropped({"locale": [f"Unknown locale {row.locale!r}."]})
            _check(row)
        except RowDropped as dropped:
            report_dropped(surface, owner, {label: dropped.errors} if label else dropped.errors, locale=row.locale)
            continue
        valid[row.locale] = row
    return [valid[locale] for locale in LOCALES if locale in valid]


def _valid_documents(surface, queryset):
    for instance in queryset:
        try:
            _check(instance)
        except RowDropped as dropped:
            report_dropped(surface, instance, dropped.errors)
            continue
        except Exception as error:  # noqa: BLE001 - one bad row must not fail the response
            report_dropped(surface, instance, {"__all__": [repr(error)]})
            continue
        yield instance


def _guarded(surface, parent, locale, build):
    try:
        return build()
    except Exception as error:  # noqa: BLE001 - one bad row must not fail the response
        report_dropped(surface, parent, {"__all__": [repr(error)]}, locale=locale)
        return None


# ---------------------------------------------------------------------------
# Promotions: banners, modals, sidebar ads
# ---------------------------------------------------------------------------


def _countries_to_target(row):
    if row.country_mode == "all" and not row.countries:
        return None
    return {
        "countryMode": row.country_mode,
        "countries": [{"name": entry.get("name", ""), "code": entry["code"]} for entry in row.countries],
    }


def _timestamps(parent):
    return {
        "createdAt": iso_z(parent.created_at),
        "updatedAt": iso_z(parent.updated_at),
        "publishedAt": iso_z(parent.updated_at),
    }


def _audience(message):
    return {
        "showTo": message.show_to,
        "showToNewVisitors": message.show_to_new_visitors,
        "showToReturningVisitors": message.show_to_returning_visitors,
        "showToSustainers": message.show_to_sustainers,
        "showToNonSustainers": message.show_to_non_sustainers,
        "showToDonor": message.show_to_donor,
        "showToNonDonor": message.show_to_non_donor,
        "shouldDeployOnMobile": message.should_deploy_on_mobile,
    }


def banner_row(message, row):
    return {
        "documentId": message.document_id,
        "internalBannerName": message.internal_name,
        "bannerText": row.text,
        "buttonText": _blank_to_none(row.button_text),
        "buttonURL": _blank_to_none(row.button_url),
        "bannerStartDate": iso_z(message.start_at),
        "bannerEndDate": iso_z(message.end_at),
        "bannerBackgroundColor": _blank_to_none(message.background_color),
        "showDelay": message.show_delay,
        **_audience(message),
        "countriesToTarget": _countries_to_target(row),
        "locale": row.locale,
        **_timestamps(message),
    }


def modal_row(message, row):
    return {
        "documentId": message.document_id,
        "internalModalName": message.internal_name,
        "modalHeader": _blank_to_none(row.header),
        "modalText": row.text,
        "buttonText": _blank_to_none(row.button_text),
        "buttonURL": _blank_to_none(row.button_url),
        "modalStartDate": iso_z(message.start_at),
        "modalEndDate": iso_z(message.end_at),
        "showDelay": message.show_delay,
        **_audience(message),
        "countriesToTarget": _countries_to_target(row),
        "locale": row.locale,
        **_timestamps(message),
    }


def sidebar_ad_row(ad, row):
    return {
        "documentId": ad.document_id,
        "internalCampaignId": ad.internal_campaign_id,
        "title": _blank_to_none(row.title),
        "bodyText": row.body_text,
        "buttonText": _blank_to_none(row.button_text),
        "buttonURL": _blank_to_none(row.button_url),
        "buttonAboveOrBelow": _blank_to_none(ad.button_position),
        "buttonIcon": {"url": ad.button_icon_url, "alternativeText": None} if ad.button_icon_url else None,
        "startTime": iso_z(ad.start_at),
        "endTime": iso_z(ad.end_at),
        "keywords": ad.keywords,
        "pageType": ad.page_type,
        "showTo": row.show_to,
        "debug": ad.debug,
        "sidebarAdBackgroundColor": _blank_to_none(row.background_color),
        "isNewsletterSubscriptionInputForm": ad.is_newsletter_form,
        "newsletterMailingLists": [{"newsletterName": name} for name in ad.newsletter_lists],
        "locale": row.locale,
        **_timestamps(ad),
    }


def _overlapping(queryset, now):
    lower, upper = now - PROMOTIONS_WINDOW, now + PROMOTIONS_WINDOW
    return (
        queryset.filter(enabled=True, start_at__lte=upper, end_at__gte=lower)
        .order_by("start_at", "created_at", "id")
        .prefetch_related("locales")
    )


def _rows_by_locale(surface, documents, build_row):
    by_locale = {locale: [] for locale in LOCALES}
    for parent in documents:
        for row in _locale_rows(surface, parent, parent.locales.all()):
            built = _guarded(surface, parent, row.locale, lambda: build_row(parent, row))
            if built is not None:
                by_locale[row.locale].append(built)
    return by_locale


def build_promotions(now):
    """The promotions payload for the window around `now` (callers pass an hour-rounded time).

    `meta.droppedRowCount` counts the rows left out for failing validation, per content type, so
    the browser can tell a partial payload from one where a campaign really ended.
    """
    counts = dict.fromkeys(PROMOTION_TYPES, 0)
    token = _dropped_rows.set(counts)
    try:
        messages = list(_valid_documents("promotions", _overlapping(Message.objects.all(), now)))
        banners = [m for m in messages if m.kind == MessageKind.BANNER]
        modals = [m for m in messages if m.kind == MessageKind.MODAL]
        ads = _valid_documents("promotions", _overlapping(SidebarAd.objects.all(), now))
        surfaces = {
            "banners": _rows_by_locale("promotions", banners, banner_row),
            "modals": _rows_by_locale("promotions", modals, modal_row),
            "sidebarAds": _rows_by_locale("promotions", ads, sidebar_ad_row),
        }
    finally:
        _dropped_rows.reset(token)
    data = {}
    for surface, by_locale in surfaces.items():
        for locale in LOCALES:
            data[f"{locale}_{surface}"] = by_locale[locale]
    return {"data": data, "meta": {"droppedRowCount": counts}}


def promotion_counts(payload):
    return {key: len(rows) for key, rows in payload["data"].items()}


# ---------------------------------------------------------------------------
# Mobile interrupting message
# ---------------------------------------------------------------------------


def _mobile_candidates(kind, locale, at):
    return (
        Message.objects.filter(
            kind=kind,
            enabled=True,
            should_deploy_on_mobile=True,
            start_at__lte=at,
            end_at__gte=at,
            locales__locale=locale,
        )
        .order_by("-start_at", "id")
        .prefetch_related("locales")
    )


def build_mobile_message(locale, at):
    """The app's interrupting message for `locale` at `at`, or None. Modals win over banners."""
    for kind in (MessageKind.MODAL, MessageKind.BANNER):
        for message in _valid_documents("mobile", _mobile_candidates(kind, locale, at)):
            row = next((r for r in _locale_rows("mobile", message, message.locales.all()) if r.locale == locale), None)
            if row is None:
                continue
            return {
                "title": (row.header or "") if kind == MessageKind.MODAL else "",
                "text": mobile_text_lines(row.text),
                "name": message.internal_name,
                "buttonLink": row.mobile_button_url or row.button_url or "",
                "buttonText": row.button_text or "",
                "schemaVersion": MOBILE_SCHEMA_VERSION,
            }
    return None


# ---------------------------------------------------------------------------
# Team, jobs, products
# ---------------------------------------------------------------------------


def _english_and_hebrew(rows):
    by_locale = {row.locale: row for row in rows}
    return by_locale.get("en"), by_locale.get("he")


def _image(url):
    return {"url": url, "alternativeText": None} if url else None


def build_team():
    members = []
    queryset = (
        TeamMember.objects.filter(enabled=True).order_by("sort_order", "created_at", "id").prefetch_related("locales")
    )
    for member in _valid_documents("team", queryset):
        en, he = _english_and_hebrew(_locale_rows("team", member, member.locales.all()))
        if en is None:
            continue
        members.append(
            {
                "documentId": member.document_id,
                "teamName": en.name,
                "teamTitle": _blank_to_none(en.title),
                "isTeamBoardMember": member.is_board_member,
                "teamMemberImage": {"url": member.image_url} if member.image_url else None,
                "localizations": (
                    [{"locale": "he", "teamName": he.name, "teamTitle": _blank_to_none(he.title)}] if he else []
                ),
            }
        )
    return {"data": {"teamMembers": members}}


def build_jobs(now):
    queryset = (
        JobPosting.objects.filter(enabled=True)
        .filter(Q(start_at__isnull=True) | Q(start_at__lte=now))
        .filter(Q(end_at__isnull=True) | Q(end_at__gte=now))
        .order_by("department", "title", "id")
    )
    postings = [
        {
            "documentId": job.document_id,
            "jobLink": job.link,
            "jobDescription": job.title,
            "jobDepartmentCategory": job.department.replace(" ", "_"),
        }
        for job in _valid_documents("jobs", queryset)
    ]
    return {"data": {"jobPostings": postings}}


def _call_to_action(product, cta):
    en, he = _english_and_hebrew(
        _locale_rows("products", product, cta.locales.all(), label=f"call_to_actions.{cta.pk}")
    )
    if en is None:
        return None
    cta_document_id = cta.strapi_document_id or str(cta.id)
    return {
        "documentId": cta_document_id,
        "text": en.text,
        "url": en.url,
        "icon": _image(cta.icon_url),
        "locale": "en",
        "localizations": [{"documentId": cta_document_id, "locale": "he", "text": he.text}] if he else [],
    }


def build_products():
    products = []
    queryset = (
        Product.objects.filter(enabled=True)
        .order_by("rank", "created_at", "id")
        .prefetch_related("locales", "call_to_actions__locales")
    )
    for product in _valid_documents("products", queryset):
        en, he = _english_and_hebrew(_locale_rows("products", product, product.locales.all()))
        if en is None:
            continue
        products.append(
            {
                "documentId": product.document_id,
                "title": en.title,
                "rank": product.rank,
                "url": _blank_to_none(en.url),
                "type": _blank_to_none(en.type),
                "description": en.description,
                "rectanglion": _image(en.image_url),
                "createdAt": iso_z(product.created_at),
                "updatedAt": iso_z(product.updated_at),
                "locale": "en",
                "call_to_actions": [
                    built for built in (_call_to_action(product, cta) for cta in product.call_to_actions.all()) if built
                ],
                "localizations": (
                    [
                        {
                            "locale": "he",
                            "title": he.title,
                            "type": _blank_to_none(he.type),
                            "description": he.description,
                        }
                    ]
                    if he
                    else []
                ),
            }
        )
    return {"data": {"published": products}}


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------


def _live_by_locale(queryset, locale_field, now):
    live = queryset.filter(enabled=True, start_at__lte=now, end_at__gte=now)
    return {locale: live.filter(**{locale_field: locale}).distinct().count() for locale in LOCALES}


def last_change_at():
    candidates = [ContentChange.objects.aggregate(at=Max("at"))["at"]]
    for model in SPECS:
        candidates.append(model.objects.aggregate(at=Max("updated_at"))["at"])
    candidates = [c for c in candidates if c is not None]
    return max(candidates) if candidates else None


def build_health(now, content_version):
    return {
        "status": "ok",
        "db": True,
        "now": iso_z(now),
        "contentVersion": content_version,
        "lastChangeAt": iso_z(last_change_at()),
        "live": {
            "banner": _live_by_locale(Message.objects.filter(kind=MessageKind.BANNER), "locales__locale", now),
            "modal": _live_by_locale(Message.objects.filter(kind=MessageKind.MODAL), "locales__locale", now),
            "sidebarAd": _live_by_locale(SidebarAd.objects.all(), "locales__locale", now),
            "mobile": {locale: build_mobile_message(locale, now) is not None for locale in LOCALES},
        },
        "published": {
            "teamMembers": TeamMember.objects.filter(enabled=True).count(),
            "jobPostings": len(build_jobs(now)["data"]["jobPostings"]),
            # What /products serves: a switched-on product without an English row isn't listed.
            "products": len(build_products()["data"]["published"]),
        },
    }
