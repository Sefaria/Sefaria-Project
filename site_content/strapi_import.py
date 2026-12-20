"""Import Strapi content into the site_content models.

Published documents keep their schedule. Documents that exist only as Strapi drafts are
imported switched off, so editors can copy old messages without any of them going live.
Re-running is safe: rows are matched on `strapi_document_id` and only saved when something
changed. Strapi rows with null or invalid values are imported with safe defaults and every
default applied is listed in the report.
"""

import enum
import json
import logging
import os
import tempfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.dateparse import parse_datetime

from .cache import bump_content_version
from .choices import CountryMode, Department, MessageKind, MessageShowTo, PageType, SidebarAdShowTo
from .countries import COUNTRIES
from .models import (
    JobPosting,
    Message,
    MessageLocale,
    Product,
    ProductCallToAction,
    ProductCallToActionLocale,
    ProductLocale,
    SidebarAd,
    SidebarAdLocale,
    TeamMember,
    TeamMemberLocale,
)
from .validators import HEX_COLOR_RE, validate_content_url

logger = logging.getLogger(__name__)

IMPORT_ACTOR = "strapi-import"
STRAPI_LOCALES = ("en", "he")
PLACEHOLDER_HOST = "example.com"


def is_placeholder_url(value):
    """True for links to example.com or a subdomain of it, with or without a scheme."""
    if value.startswith("/") and not value.startswith("//"):
        return False
    try:
        host = urlsplit(value if "://" in value else "//" + value).hostname or ""
    except ValueError:
        return False
    return host == PLACEHOLDER_HOST or host.endswith("." + PLACEHOLDER_HOST)


# ---------------------------------------------------------------------------
# Sources
# ---------------------------------------------------------------------------

_COUNTRIES_SELECTION = "countriesToTarget { countryMode countries { name code } }"
_MEDIA_SELECTION = "{ url alternativeText name mime }"
_AUDIENCE_FIELDS = (
    "shouldDeployOnMobile showToNewVisitors showToReturningVisitors showToSustainers "
    "showToNonSustainers showToDonor showToNonDonor"
)
_META_FIELDS = "documentId locale createdAt updatedAt publishedAt"


@dataclass(frozen=True)
class StrapiType:
    key: str
    collection: str
    snapshot_file: str
    selection: str
    localized: bool = True
    # Fields that are required in the Strapi schema but null on old rows. GraphQL refuses a row
    # whose non-nullable field is null, so they are fetched separately, filtered to non-null.
    nullable_required: tuple = ()
    supplementary_files: tuple = ()
    # Drafts are read for types with an on/off switch; a draft call to action or team member
    # would show on a published product or on /team, so those stay published-only.
    with_drafts: bool = True


STRAPI_TYPES = {
    "banners": StrapiType(
        key="banners",
        collection="banners",
        snapshot_file="banners-published.json",
        selection=(
            f"{_META_FIELDS} internalBannerName bannerText buttonText buttonURL mobileButtonURL "
            f"bannerStartDate bannerEndDate showDelay bannerBackgroundColor {_AUDIENCE_FIELDS} "
            f"{_COUNTRIES_SELECTION}"
        ),
        nullable_required=("showTo",),
        supplementary_files=("supp-banners-showTo-published.json",),
    ),
    "modals": StrapiType(
        key="modals",
        collection="modals",
        snapshot_file="modals-published.json",
        selection=(
            f"{_META_FIELDS} internalModalName modalHeader modalText buttonText buttonURL mobileButtonURL "
            f"modalStartDate modalEndDate showDelay {_AUDIENCE_FIELDS} {_COUNTRIES_SELECTION}"
        ),
        nullable_required=("showTo",),
        supplementary_files=("supp-modals-showTo-published.json",),
    ),
    "sidebarAds": StrapiType(
        key="sidebarAds",
        collection="sidebarAds",
        snapshot_file="sidebar-ads-published.json",
        selection=(
            f"{_META_FIELDS} internalCampaignId startTime endTime title bodyText buttonText buttonURL "
            f"buttonIcon {_MEDIA_SELECTION} buttonAboveOrBelow debug keywords "
            "isNewsletterSubscriptionInputForm newsletterMailingLists { newsletterName } sidebarAdBackgroundColor"
        ),
        nullable_required=("pageType", "showTo"),
        supplementary_files=("supp-sidebarAds-pageType-published.json",),
    ),
    "products": StrapiType(
        key="products",
        collection="products",
        snapshot_file="products-published.json",
        selection=(
            f"{_META_FIELDS} title url type description rectanglion {_MEDIA_SELECTION} rank "
            "call_to_actions { documentId locale }"
        ),
    ),
    "ctaLabels": StrapiType(
        key="ctaLabels",
        collection="ctaLabels",
        snapshot_file="cta-labels-published.json",
        selection=f"{_META_FIELDS} url text icon {_MEDIA_SELECTION} product {{ documentId }}",
        with_drafts=False,
    ),
    "jobPostings": StrapiType(
        key="jobPostings",
        collection="jobPostings",
        snapshot_file="job-postings-published.json",
        selection=(
            "documentId createdAt updatedAt publishedAt jobDescription jobLink jobDepartmentCategory "
            "jobPostingStartDate jobPostingEndDate"
        ),
        localized=False,
    ),
    "teamMembers": StrapiType(
        key="teamMembers",
        collection="teamMembers",
        snapshot_file="team-members-published.json",
        selection=f"{_META_FIELDS} teamName teamTitle isTeamBoardMember teamMemberImage {_MEDIA_SELECTION}",
        with_drafts=False,
    ),
}


def _merge_supplementary(rows_by_locale, supplementary_rows):
    """Copy fields from supplementary rows onto the main rows, joined on (documentId, locale)."""
    index = {}
    for locale, rows in rows_by_locale.items():
        for row in rows:
            index[(row.get("documentId"), locale)] = row
    for locale, rows in supplementary_rows.items():
        for supp in rows:
            target = index.get((supp.get("documentId"), supp.get("locale") or locale))
            if target is None:
                continue
            for key, value in supp.items():
                if key not in ("documentId", "locale"):
                    target[key] = value


PUBLISHED = "published"
DRAFT = "draft"


def _status_file(filename, status):
    return filename.replace("-published.json", f"-{status}.json")


class SnapshotSource:
    """Reads the snapshot layout: `<dir>/graphql-direct/*-{published,draft}.json` with `en_*`/`he_*` aliases.

    A missing draft file reads as no drafts.
    """

    def __init__(self, snapshot_dir):
        root = Path(snapshot_dir)
        self.dir = root / "graphql-direct" if (root / "graphql-direct").is_dir() else root

    def _read(self, filename):
        with open(self.dir / filename, encoding="utf-8") as f:
            return json.load(f).get("data") or {}

    def _rows_by_locale(self, data, collection, localized):
        if not localized:
            return {None: list(data.get(collection) or [])}
        return {locale: list(data.get(f"{locale}_{collection}") or []) for locale in STRAPI_LOCALES}

    def fetch(self, strapi_type, status=PUBLISHED):
        main_file = _status_file(strapi_type.snapshot_file, status)
        if status != PUBLISHED and not (self.dir / main_file).exists():
            return self._rows_by_locale({}, strapi_type.collection, strapi_type.localized)
        rows = self._rows_by_locale(self._read(main_file), strapi_type.collection, strapi_type.localized)
        for filename in strapi_type.supplementary_files:
            filename = _status_file(filename, status)
            if (self.dir / filename).exists():
                supp = self._rows_by_locale(self._read(filename), strapi_type.collection, True)
                _merge_supplementary(rows, supp)
        return rows


class GraphQLSource:
    """Reads published or draft content from a live Strapi GraphQL endpoint. Read-only: POSTs queries only."""

    def __init__(self, base_url, session=None, timeout=60):
        import requests

        self.url = base_url.rstrip("/") + "/graphql"
        self.session = session or requests.Session()
        self.timeout = timeout

    def _query(self, query):
        response = self.session.post(
            self.url,
            json={"query": query},
            timeout=self.timeout,
            headers={"User-Agent": "sefaria-site-content-import"},
        )
        response.raise_for_status()
        body = response.json()
        if body.get("errors"):
            raise RuntimeError(f"Strapi GraphQL errors: {json.dumps(body['errors'])[:500]}")
        return body.get("data") or {}

    @staticmethod
    def _block(alias, collection, selection, locale=None, filters=None, status=PUBLISHED):
        args = [f"status: {status.upper()}", "pagination: { limit: -1 }"]
        if locale:
            args.insert(0, f'locale: "{locale}"')
        if filters:
            args.append(f"filters: {filters}")
        return f"{alias}: {collection}({', '.join(args)}) {{ {selection} }}"

    def fetch(self, strapi_type, status=PUBLISHED):
        locales = STRAPI_LOCALES if strapi_type.localized else (None,)
        blocks = [
            self._block(
                f"{locale}_{strapi_type.collection}" if locale else strapi_type.collection,
                strapi_type.collection,
                strapi_type.selection,
                locale,
                status=status,
            )
            for locale in locales
        ]
        data = self._query("query { " + " ".join(blocks) + " }")
        rows = {
            locale: list(data.get(f"{locale}_{strapi_type.collection}" if locale else strapi_type.collection) or [])
            for locale in locales
        }
        for name in strapi_type.nullable_required:
            supp_blocks = [
                self._block(
                    f"{locale}_{strapi_type.collection}",
                    strapi_type.collection,
                    f"documentId locale {name}",
                    locale,
                    f"{{ {name}: {{ notNull: true }} }}",
                    status=status,
                )
                for locale in locales
            ]
            supp = self._query("query { " + " ".join(supp_blocks) + " }")
            _merge_supplementary(
                rows, {locale: list(supp.get(f"{locale}_{strapi_type.collection}") or []) for locale in locales}
            )
        return rows


# ---------------------------------------------------------------------------
# Media
# ---------------------------------------------------------------------------


class GoogleStorageUploader:
    """Uploads to `<bucket>/site-content/<name>` through GoogleStorageManager."""

    def __init__(self, bucket):
        self.bucket = bucket

    def url_for(self, name):
        from sefaria.google_storage_manager import GoogleStorageManager

        return GoogleStorageManager.get_url(f"site-content/{name}", self.bucket)

    def upload(self, path, name):
        from sefaria.google_storage_manager import GoogleStorageManager

        return GoogleStorageManager.upload_file(path, f"site-content/{name}", self.bucket)


class MediaHandler:
    """Moves Strapi media to our bucket and returns the URL to store.

    Files are looked up in `media_dir` by the URL's file name (the snapshot keeps CDN names),
    otherwise downloaded when `download` is on. A file whose target URL is already stored on a
    row is not uploaded again.
    """

    def __init__(
        self, uploader=None, media_dir=None, skip=False, dry_run=False, download=True, known_urls=(), fetch=None
    ):
        self.uploader = uploader
        self.media_dir = Path(media_dir) if media_dir else None
        self.skip = skip or uploader is None
        self.dry_run = dry_run
        self.download = download
        self.known_urls = set(known_urls)
        self.fetch = fetch or self._http_get
        self.resolved = {}
        self.stats = Counter()
        self.problems = []

    @staticmethod
    def _http_get(url):
        import requests

        response = requests.get(url, timeout=60, headers={"User-Agent": "sefaria-site-content-import"})
        response.raise_for_status()
        return response.content

    def resolve(self, url):
        if not url:
            return ""
        if self.skip:
            self.stats["kept_original"] += 1
            return url
        if url in self.resolved:
            return self.resolved[url]
        name = os.path.basename(urlsplit(url).path)
        target = self.uploader.url_for(name)
        if target in self.known_urls:
            self.stats["already_uploaded"] += 1
            self.resolved[url] = target
            return target
        local = self.media_dir / name if self.media_dir else None
        if self.dry_run:
            found = bool(local and local.is_file()) or self.download
            self.stats["would_upload" if found else "missing"] += 1
            self.resolved[url] = url
            return url
        try:
            if local and local.is_file():
                new_url = self.uploader.upload(str(local), name)
            elif self.download:
                data = self.fetch(url)
                with tempfile.TemporaryDirectory() as tmp:
                    path = os.path.join(tmp, name)
                    with open(path, "wb") as f:
                        f.write(data)
                    new_url = self.uploader.upload(path, name)
            else:
                raise FileNotFoundError(f"{name} not in media dir")
        except Exception as exc:
            self.stats["failed"] += 1
            self.problems.append(f"media {name}: {exc}; kept the original URL")
            self.resolved[url] = url
            return url
        self.stats["uploaded"] += 1
        self.known_urls.add(new_url)
        self.resolved[url] = new_url
        return new_url


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------


@dataclass
class TypeCounts:
    source: Counter = field(default_factory=Counter)
    draft_source: Counter = field(default_factory=Counter)
    documents: int = 0
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    skipped: int = 0
    drafts_off: int = 0


@dataclass
class ImportReport:
    counts: dict = field(default_factory=lambda: defaultdict(TypeCounts))
    defaults: list = field(default_factory=list)
    problems: list = field(default_factory=list)
    media: Counter = field(default_factory=Counter)
    dry_run: bool = False

    def default(self, type_key, document_id, locale, field_name, raw, applied, note=""):
        if isinstance(applied, enum.Enum):
            applied = applied.value
        self.defaults.append((type_key, document_id, locale, field_name, raw, applied, note))

    def problem(self, type_key, document_id, message):
        self.problems.append((type_key, document_id, message))

    def lines(self):
        out = [f"Strapi import {'(dry run, nothing written)' if self.dry_run else ''}".rstrip()]
        for key, c in self.counts.items():
            source = " ".join(f"{loc or 'rows'}={n}" for loc, n in c.source.items())
            drafts = " ".join(f"{loc or 'rows'}={n}" for loc, n in c.draft_source.items() if n)
            out.append(
                f"  {key}: source {source}{f' drafts {drafts}' if drafts else ''}; documents={c.documents} "
                f"created={c.created} updated={c.updated} unchanged={c.unchanged} skipped={c.skipped} "
                f"drafts_imported_off={c.drafts_off}"
            )
        if self.media:
            out.append("  media: " + " ".join(f"{k}={v}" for k, v in sorted(self.media.items())))
        out.append(f"Defaults applied: {len(self.defaults)}")
        by_field = Counter((t, f) for t, _, _, f, _, _, _ in self.defaults)
        for (type_key, field_name), n in sorted(by_field.items()):
            out.append(f"  {type_key}.{field_name}: {n}")
        for type_key, document_id, locale, field_name, raw, applied, note in self.defaults:
            where = f"{document_id}[{locale}]" if locale else document_id
            extra = f" ({note})" if note else ""
            out.append(f"    {type_key} {where} {field_name}: {raw!r} -> {applied!r}{extra}")
        out.append(f"Problems: {len(self.problems)}")
        for type_key, document_id, message in self.problems:
            out.append(f"  {type_key} {document_id}: {message}")
        return out


# ---------------------------------------------------------------------------
# Importer
# ---------------------------------------------------------------------------


def _group(rows_by_locale):
    """documentId -> {locale: row}, keeping first-seen order."""
    grouped = {}
    for locale, rows in rows_by_locale.items():
        for row in rows:
            doc_id = row.get("documentId")
            if not doc_id:
                continue
            grouped.setdefault(doc_id, {})[locale or row.get("locale") or "en"] = row
    return grouped


def _shared(by_locale):
    return by_locale.get("en") or next(iter(by_locale.values()))


def _parse_dt(value):
    if not value:
        return None
    parsed = parse_datetime(value)
    return parsed if parsed is not None and parsed.tzinfo is not None else None


class SkipDocument(Exception):
    pass


class StrapiImporter:
    def __init__(self, source, media=None, dry_run=False, report=None):
        self.source = source
        self.media = media or MediaHandler(skip=True)
        self.dry_run = dry_run
        self.report = report or ImportReport(dry_run=dry_run)
        self.product_ids = {}
        self.cta_order = {}

    # -- helpers --------------------------------------------------------

    def _bool(self, type_key, doc_id, row, strapi_name, locale=None):
        value = row.get(strapi_name)
        if isinstance(value, bool):
            return value
        # Null reads as false on the website and in the mobile endpoint, so false keeps behaviour.
        self.report.default(type_key, doc_id, locale, strapi_name, value, False)
        return False

    def _url(self, type_key, doc_id, locale, strapi_name, value):
        if not value:
            return ""
        if is_placeholder_url(value):
            self.report.default(type_key, doc_id, locale, strapi_name, value, "", "placeholder URL")
            return ""
        try:
            validate_content_url(value)
        except ValidationError:
            self.report.default(type_key, doc_id, locale, strapi_name, value, "", "invalid URL")
            return ""
        return value

    def _color(self, type_key, doc_id, locale, strapi_name, value):
        if not value:
            return ""
        if not HEX_COLOR_RE.match(value):
            self.report.default(type_key, doc_id, locale, strapi_name, value, "", "invalid color")
            return ""
        return value

    def _window(self, type_key, doc_id, start, end, nullable=False):
        """Return (start, end, enabled_ok). A reversed window is kept but the row is disabled."""
        if not nullable and (start is None or end is None):
            raise SkipDocument("missing start or end date")
        if start and end and end <= start:
            fixed = start + timedelta(minutes=1)
            self.report.default(
                type_key,
                doc_id,
                None,
                "end",
                end.isoformat(),
                fixed.isoformat(),
                "end was not after start; imported disabled",
            )
            return start, fixed, False
        return start, end, True

    def _countries(self, type_key, doc_id, locale, value):
        if not value:
            return CountryMode.ALL, []
        mode = value.get("countryMode") or CountryMode.ALL
        if mode not in CountryMode.values:
            self.report.default(type_key, doc_id, locale, "countryMode", mode, CountryMode.ALL)
            mode = CountryMode.ALL
        countries, seen = [], set()
        for entry in value.get("countries") or []:
            code = (entry.get("code") or "").strip().upper()
            if code not in COUNTRIES:
                self.report.default(type_key, doc_id, locale, "countries", code, None, "unknown code dropped")
                continue
            if code not in seen:
                seen.add(code)
                countries.append({"code": code, "name": COUNTRIES[code]})
        if mode == CountryMode.ALL and countries:
            self.report.default(
                type_key, doc_id, locale, "countries", len(countries), 0, "countries ignored when mode is all"
            )
            countries = []
        if mode != CountryMode.ALL and not countries:
            self.report.default(type_key, doc_id, locale, "countryMode", mode, CountryMode.ALL, "no countries listed")
            mode = CountryMode.ALL
        return mode, countries

    @staticmethod
    def _diff_assign(instance, values):
        changed = False
        for name, value in values.items():
            if getattr(instance, name) != value:
                setattr(instance, name, value)
                changed = True
        return changed

    def _upsert(self, model, doc_id, values):
        instance = model.objects.filter(strapi_document_id=doc_id).first()
        created = instance is None
        if created:
            instance = model(strapi_document_id=doc_id)
        changed = self._diff_assign(instance, values) or created
        if changed:
            instance.updated_by = IMPORT_ACTOR
            instance.full_clean(exclude=["strapi_document_id"])
        return instance, created, changed

    def _save_locales(self, parent, parent_field, locale_model, locale_values):
        """Upsert one row per locale in `locale_values` and delete the others. Returns True on change."""
        changed = False
        existing = {row.locale: row for row in parent.locales.all()} if not parent._state.adding else {}
        rows = []
        for locale, values in locale_values.items():
            row = existing.get(locale) or locale_model(locale=locale)
            setattr(row, parent_field, parent)
            row_changed = self._diff_assign(row, values) or row._state.adding
            row.full_clean(exclude=[parent_field, "locale"])
            rows.append((row, row_changed))
            changed = changed or row_changed
        stale = [row for locale, row in existing.items() if locale not in locale_values]
        return rows, stale, changed or bool(stale)

    def _write(
        self,
        type_key,
        doc_id,
        instance,
        created,
        changed,
        locale_model=None,
        parent_field=None,
        locale_values=None,
        created_at=None,
    ):
        counts = self.report.counts[type_key]
        rows, stale, locales_changed = ([], [], False)
        if locale_model is not None:
            rows, stale, locales_changed = self._save_locales(instance, parent_field, locale_model, locale_values)
        if not (changed or locales_changed):
            counts.unchanged += 1
            return instance
        with transaction.atomic():
            instance.updated_by = IMPORT_ACTOR
            instance.save()
            for row in stale:
                row.delete()
            for row, row_changed in rows:
                setattr(row, parent_field, instance)
                if row_changed:
                    row.save()
            if created and created_at:
                type(instance).objects.filter(pk=instance.pk).update(created_at=created_at)
        if created:
            counts.created += 1
        else:
            counts.updated += 1
        return instance

    def _run_document(self, type_key, doc_id, fn, is_draft=False):
        try:
            with transaction.atomic():
                fn()
        except SkipDocument as exc:
            self.report.counts[type_key].skipped += 1
            self.report.problem(type_key, doc_id, f"skipped{' draft' if is_draft else ''}: {exc}")
        except ValidationError as exc:
            self.report.counts[type_key].skipped += 1
            self.report.problem(
                type_key, doc_id, f"skipped{' draft' if is_draft else ''}, failed validation: {exc.messages}"
            )
        else:
            if is_draft:
                self.report.counts[type_key].drafts_off += 1

    @staticmethod
    def _created_at(by_locale):
        values = [_parse_dt(row.get("createdAt")) for row in by_locale.values()]
        values = [v for v in values if v]
        return min(values) if values else None

    def _count_source(self, type_key, rows_by_locale, counter="source"):
        counts = getattr(self.report.counts[type_key], counter)
        for locale, rows in rows_by_locale.items():
            counts[locale] += len(rows)

    def _documents(self, type_key):
        """Yield (doc_id, by_locale, is_draft): published documents, then draft-only documents.

        A document with any published locale is imported from its published rows only; its
        draft-only locales would go live with it, so they are reported and left out.
        """
        strapi_type = STRAPI_TYPES[type_key]
        rows = self.source.fetch(strapi_type)
        self._count_source(type_key, rows)
        published = _group(rows)
        for doc_id, by_locale in published.items():
            yield doc_id, by_locale, False
        if not strapi_type.with_drafts:
            return
        draft_rows = self.source.fetch(strapi_type, DRAFT)
        self._count_source(type_key, draft_rows, "draft_source")
        for doc_id, by_locale in _group(draft_rows).items():
            if doc_id not in published:
                yield doc_id, by_locale, True
                continue
            for locale in sorted(set(by_locale) - set(published[doc_id])):
                self.report.problem(type_key, doc_id, f"[{locale}] not imported: draft locale of a published document")

    @staticmethod
    def _switch_off_draft(values, is_draft):
        if is_draft:
            values["enabled"] = False

    # -- messages -------------------------------------------------------

    def import_messages(self, kind):
        type_key = "banners" if kind == MessageKind.BANNER else "modals"
        prefix = "banner" if kind == MessageKind.BANNER else "modal"
        for doc_id, by_locale, is_draft in self._documents(type_key):
            self.report.counts[type_key].documents += 1
            self._run_document(
                type_key,
                doc_id,
                lambda: self._import_message(kind, type_key, prefix, doc_id, by_locale, is_draft),
                is_draft,
            )

    def _import_message(self, kind, type_key, prefix, doc_id, by_locale, is_draft=False):
        shared = _shared(by_locale)
        name_key = f"internal{prefix.capitalize()}Name"
        internal_name = shared.get(name_key)
        if not internal_name:
            internal_name = f"strapi-{doc_id}"
            self.report.default(type_key, doc_id, None, name_key, None, internal_name)
        start, end, window_ok = self._window(
            type_key, doc_id, _parse_dt(shared.get(f"{prefix}StartDate")), _parse_dt(shared.get(f"{prefix}EndDate"))
        )
        show_delay = shared.get("showDelay")
        if not isinstance(show_delay, int) or isinstance(show_delay, bool) or not 0 <= show_delay <= 10:
            applied = (
                min(max(show_delay, 0), 10) if isinstance(show_delay, int) and not isinstance(show_delay, bool) else 1
            )
            self.report.default(type_key, doc_id, None, "showDelay", show_delay, applied)
            show_delay = applied
        raw_show_to = shared.get("showTo")
        show_to = (raw_show_to or "").replace("-", "_").replace(" ", "_")
        if show_to not in MessageShowTo.values:
            show_to = MessageShowTo.BOTH
            self.report.default(
                type_key, doc_id, None, "showTo", raw_show_to, show_to, "the current website shows such rows to nobody"
            )
        values = {
            "kind": kind,
            "enabled": window_ok,
            "internal_name": internal_name,
            "start_at": start,
            "end_at": end,
            "show_delay": show_delay,
            "background_color": (
                self._color(type_key, doc_id, None, "bannerBackgroundColor", shared.get("bannerBackgroundColor"))
                if kind == MessageKind.BANNER
                else ""
            ),
            "should_deploy_on_mobile": self._bool(type_key, doc_id, shared, "shouldDeployOnMobile"),
            "show_to": show_to,
            "show_to_new_visitors": self._bool(type_key, doc_id, shared, "showToNewVisitors"),
            "show_to_returning_visitors": self._bool(type_key, doc_id, shared, "showToReturningVisitors"),
            "show_to_sustainers": self._bool(type_key, doc_id, shared, "showToSustainers"),
            "show_to_non_sustainers": self._bool(type_key, doc_id, shared, "showToNonSustainers"),
            "show_to_donor": self._bool(type_key, doc_id, shared, "showToDonor"),
            "show_to_non_donor": self._bool(type_key, doc_id, shared, "showToNonDonor"),
        }
        locale_values = {}
        for locale, row in by_locale.items():
            text = row.get(f"{prefix}Text")
            if not text:
                self.report.problem(type_key, doc_id, f"[{locale}] skipped locale: no {prefix}Text")
                continue
            mode, countries = self._countries(type_key, doc_id, locale, row.get("countriesToTarget"))
            locale_values[locale] = {
                "header": (row.get("modalHeader") or "") if kind == MessageKind.MODAL else "",
                "text": text,
                "button_text": row.get("buttonText") or "",
                "button_url": self._url(type_key, doc_id, locale, "buttonURL", row.get("buttonURL")),
                "mobile_button_url": self._url(type_key, doc_id, locale, "mobileButtonURL", row.get("mobileButtonURL")),
                "country_mode": mode,
                "countries": countries,
            }
        if not locale_values:
            raise SkipDocument("no usable locale")
        self._switch_off_draft(values, is_draft)
        instance, created, changed = self._upsert(Message, doc_id, values)
        self._write(
            type_key,
            doc_id,
            instance,
            created,
            changed,
            MessageLocale,
            "message",
            locale_values,
            self._created_at(by_locale),
        )

    # -- sidebar ads ----------------------------------------------------

    def import_sidebar_ads(self):
        type_key = "sidebarAds"
        for doc_id, by_locale, is_draft in self._documents(type_key):
            self.report.counts[type_key].documents += 1
            self._run_document(
                type_key, doc_id, lambda: self._import_sidebar_ad(type_key, doc_id, by_locale, is_draft), is_draft
            )

    def _import_sidebar_ad(self, type_key, doc_id, by_locale, is_draft=False):
        shared = _shared(by_locale)
        start, end, window_ok = self._window(
            type_key, doc_id, _parse_dt(shared.get("startTime")), _parse_dt(shared.get("endTime"))
        )
        page_type = shared.get("pageType")
        if page_type not in PageType.values:
            self.report.default(type_key, doc_id, None, "pageType", page_type, PageType.ALL_PAGES)
            page_type = PageType.ALL_PAGES
        position = shared.get("buttonAboveOrBelow") or ""
        if position not in ("", "above", "below"):
            self.report.default(type_key, doc_id, None, "buttonAboveOrBelow", position, "")
            position = ""
        icon = shared.get("buttonIcon") or {}
        lists = [entry.get("newsletterName") for entry in shared.get("newsletterMailingLists") or []]
        lists = list(dict.fromkeys(name for name in lists if name))
        values = {
            "enabled": window_ok,
            "internal_campaign_id": shared.get("internalCampaignId") or f"strapi-{doc_id}",
            "start_at": start,
            "end_at": end,
            "button_icon_url": self._url(type_key, doc_id, None, "buttonIcon", self.media.resolve(icon.get("url"))),
            "button_position": position,
            "keywords": shared.get("keywords") or "",
            "page_type": page_type,
            "debug": self._bool(type_key, doc_id, shared, "debug"),
            "is_newsletter_form": self._bool(type_key, doc_id, shared, "isNewsletterSubscriptionInputForm"),
            "newsletter_lists": lists,
        }
        if not shared.get("internalCampaignId"):
            self.report.default(type_key, doc_id, None, "internalCampaignId", None, values["internal_campaign_id"])
        locale_values = {}
        for locale, row in by_locale.items():
            body = row.get("bodyText")
            if not body:
                self.report.problem(type_key, doc_id, f"[{locale}] skipped locale: no bodyText")
                continue
            show_to = row.get("showTo")
            if show_to not in SidebarAdShowTo.values:
                self.report.default(type_key, doc_id, locale, "showTo", show_to, SidebarAdShowTo.ALL)
                show_to = SidebarAdShowTo.ALL
            locale_values[locale] = {
                "title": row.get("title") or "",
                "body_text": body,
                "button_text": row.get("buttonText") or "",
                "button_url": self._url(type_key, doc_id, locale, "buttonURL", row.get("buttonURL")),
                "show_to": show_to,
                "background_color": self._color(
                    type_key, doc_id, locale, "sidebarAdBackgroundColor", row.get("sidebarAdBackgroundColor")
                ),
            }
        if not locale_values:
            raise SkipDocument("no usable locale")
        self._switch_off_draft(values, is_draft)
        instance, created, changed = self._upsert(SidebarAd, doc_id, values)
        self._write(
            type_key,
            doc_id,
            instance,
            created,
            changed,
            SidebarAdLocale,
            "sidebar_ad",
            locale_values,
            self._created_at(by_locale),
        )

    # -- team -----------------------------------------------------------

    def import_team_members(self):
        type_key = "teamMembers"
        for doc_id, by_locale, _ in self._documents(type_key):
            self.report.counts[type_key].documents += 1
            if "en" not in by_locale:
                # The team page lists only members published in English; Hebrew-only entries
                # are not public today, so they are not copied.
                self.report.counts[type_key].skipped += 1
                self.report.problem(type_key, doc_id, "skipped: Hebrew-only team member (not shown on /team)")
                continue
            self._run_document(type_key, doc_id, lambda: self._import_team_member(type_key, doc_id, by_locale))

    def _import_team_member(self, type_key, doc_id, by_locale):
        shared = _shared(by_locale)
        image = shared.get("teamMemberImage") or {}
        values = {
            "enabled": True,
            "image_url": self._url(type_key, doc_id, None, "teamMemberImage", self.media.resolve(image.get("url"))),
            "is_board_member": self._bool(type_key, doc_id, shared, "isTeamBoardMember"),
        }
        locale_values = {}
        for locale, row in by_locale.items():
            if not row.get("teamName"):
                self.report.problem(type_key, doc_id, f"[{locale}] skipped locale: no teamName")
                continue
            locale_values[locale] = {"name": row["teamName"], "title": row.get("teamTitle") or ""}
        if not locale_values:
            raise SkipDocument("no usable locale")
        instance, created, changed = self._upsert(TeamMember, doc_id, values)
        self._write(
            type_key,
            doc_id,
            instance,
            created,
            changed,
            TeamMemberLocale,
            "team_member",
            locale_values,
            self._created_at(by_locale),
        )

    # -- jobs -----------------------------------------------------------

    def import_job_postings(self):
        type_key = "jobPostings"
        for doc_id, by_locale, is_draft in self._documents(type_key):
            self.report.counts[type_key].documents += 1
            self._run_document(
                type_key, doc_id, lambda: self._import_job_posting(type_key, doc_id, by_locale, is_draft), is_draft
            )

    def _import_job_posting(self, type_key, doc_id, by_locale, is_draft=False):
        row = _shared(by_locale)
        if not row.get("jobDescription"):
            raise SkipDocument("no jobDescription")
        link = self._url(type_key, doc_id, None, "jobLink", row.get("jobLink"))
        if not link:
            raise SkipDocument("no valid jobLink")
        raw_department = row.get("jobDepartmentCategory")
        department = (raw_department or "").replace("_", " ")
        if department not in Department.values:
            self.report.default(type_key, doc_id, None, "jobDepartmentCategory", raw_department, Department.ENGINEERING)
            department = Department.ENGINEERING
        start, end, window_ok = self._window(
            type_key,
            doc_id,
            _parse_dt(row.get("jobPostingStartDate")),
            _parse_dt(row.get("jobPostingEndDate")),
            nullable=True,
        )
        if start is None or end is None:
            # The current /jobs page shows only postings with both dates; keep it hidden until an editor sets them.
            missing = [
                name for name, value in (("jobPostingStartDate", start), ("jobPostingEndDate", end)) if value is None
            ]
            self.report.default(type_key, doc_id, None, "enabled", True, False, f"no {' or '.join(missing)}")
            window_ok = False
        values = {
            "enabled": window_ok,
            "title": row["jobDescription"],
            "link": link,
            "department": department,
            "start_at": start,
            "end_at": end,
        }
        self._switch_off_draft(values, is_draft)
        instance, created, changed = self._upsert(JobPosting, doc_id, values)
        self._write(type_key, doc_id, instance, created, changed, created_at=self._created_at(by_locale))

    # -- products -------------------------------------------------------

    def import_products(self):
        type_key = "products"
        for doc_id, by_locale, is_draft in self._documents(type_key):
            self.report.counts[type_key].documents += 1
            for locale in ("en", "he"):
                for index, cta in enumerate((by_locale.get(locale) or {}).get("call_to_actions") or []):
                    self.cta_order.setdefault(cta.get("documentId"), index)
            self._run_document(
                type_key, doc_id, lambda: self._import_product(type_key, doc_id, by_locale, is_draft), is_draft
            )

    def _import_product(self, type_key, doc_id, by_locale, is_draft=False):
        shared = _shared(by_locale)
        rank = shared.get("rank")
        if isinstance(rank, bool) or not isinstance(rank, (int, float)):
            others = [r.get("rank") for r in by_locale.values() if isinstance(r.get("rank"), (int, float))]
            applied = float(others[0]) if others else 0.0
            self.report.default(type_key, doc_id, None, "rank", rank, applied)
            rank = applied
        values = {"enabled": True, "rank": float(rank)}
        locale_values = {}
        for locale, row in by_locale.items():
            image = row.get("rectanglion") or {}
            image_url = self._url(type_key, doc_id, locale, "rectanglion", self.media.resolve(image.get("url")))
            missing = [
                name
                for name, v in (
                    ("title", row.get("title")),
                    ("description", row.get("description")),
                    ("rectanglion", image_url),
                )
                if not v
            ]
            if missing:
                self.report.problem(type_key, doc_id, f"[{locale}] skipped locale: no {', '.join(missing)}")
                continue
            locale_values[locale] = {
                "title": row["title"],
                "url": self._url(type_key, doc_id, locale, "url", row.get("url")),
                "type": row.get("type") or "",
                "description": row["description"],
                "image_url": image_url,
            }
        if not locale_values:
            raise SkipDocument("no usable locale")
        self._switch_off_draft(values, is_draft)
        instance, created, changed = self._upsert(Product, doc_id, values)
        instance = self._write(
            type_key,
            doc_id,
            instance,
            created,
            changed,
            ProductLocale,
            "product",
            locale_values,
            self._created_at(by_locale),
        )
        self.product_ids[doc_id] = instance.pk

    def import_call_to_actions(self):
        type_key = "ctaLabels"
        seen_by_product = defaultdict(set)
        for doc_id, by_locale, _ in self._documents(type_key):
            self.report.counts[type_key].documents += 1
            self._run_document(
                type_key, doc_id, lambda: self._import_call_to_action(type_key, doc_id, by_locale, seen_by_product)
            )
        for product_pk, seen in seen_by_product.items():
            stale = ProductCallToAction.objects.filter(product_id=product_pk, strapi_document_id__isnull=False).exclude(
                strapi_document_id__in=seen
            )
            for cta in stale:
                self.report.problem(type_key, cta.strapi_document_id, "removed: no longer in Strapi")
                cta.delete()

    def _import_call_to_action(self, type_key, doc_id, by_locale, seen_by_product):
        product_doc_ids = [
            (row.get("product") or {}).get("documentId")
            for row in [by_locale.get("en"), *[r for loc, r in by_locale.items() if loc != "en"]]
            if row
        ]
        product_doc_id = next((p for p in product_doc_ids if p), None)
        if not product_doc_id:
            raise SkipDocument("not linked to a product")
        product_pk = self.product_ids.get(product_doc_id)
        if product_pk is None:
            raise SkipDocument(f"product {product_doc_id} was not imported")
        shared = _shared(by_locale)
        icon = shared.get("icon") or {}
        values = {
            "product_id": product_pk,
            "sort_order": self.cta_order.get(doc_id, 100),
            "icon_url": self._url(type_key, doc_id, None, "icon", self.media.resolve(icon.get("url"))),
        }
        locale_values = {}
        for locale, row in by_locale.items():
            url = self._url(type_key, doc_id, locale, "url", row.get("url"))
            if not url or not row.get("text"):
                self.report.problem(type_key, doc_id, f"[{locale}] skipped locale: no url or text")
                continue
            locale_values[locale] = {"url": url, "text": row["text"]}
        if not locale_values:
            raise SkipDocument("no usable locale")
        instance = ProductCallToAction.objects.filter(strapi_document_id=doc_id).first()
        created = instance is None
        if created:
            instance = ProductCallToAction(strapi_document_id=doc_id)
        changed = self._diff_assign(instance, values) or created
        instance.full_clean(exclude=["product", "strapi_document_id"])
        rows, stale, locales_changed = self._save_locales(
            instance, "call_to_action", ProductCallToActionLocale, locale_values
        )
        counts = self.report.counts[type_key]
        seen_by_product[product_pk].add(doc_id)
        if not (changed or locales_changed):
            counts.unchanged += 1
            return
        instance.save()
        for row in stale:
            row.delete()
        for row, row_changed in rows:
            row.call_to_action = instance
            if row_changed:
                row.save()
        if created:
            counts.created += 1
        else:
            counts.updated += 1

    # -- entry point ----------------------------------------------------

    def run(self):
        with transaction.atomic():
            self.import_messages(MessageKind.BANNER)
            self.import_messages(MessageKind.MODAL)
            self.import_sidebar_ads()
            self.import_products()
            self.import_call_to_actions()
            self.import_job_postings()
            self.import_team_members()
            if self.dry_run:
                transaction.set_rollback(True)
        if not self.dry_run:
            bump_content_version()
        self.report.media.update(self.media.stats)
        for message in self.media.problems:
            self.report.problem("media", "-", message)
        return self.report


def known_media_urls():
    """Every image URL already stored, so re-runs do not upload the same file again."""
    urls = set()
    for model, name in (
        (SidebarAd, "button_icon_url"),
        (TeamMember, "image_url"),
        (ProductLocale, "image_url"),
        (ProductCallToAction, "icon_url"),
    ):
        urls.update(model.objects.exclude(**{name: ""}).values_list(name, flat=True))
    return urls
