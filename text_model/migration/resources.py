"""Domain `resources`: websites, webpages, manuscripts and their pages, media, notes and guides (complete-model.md 6.1).

Each resource is an EXTERNAL_RESOURCE row (kind webpage, manuscript_page, media, note or guide), its subtype row and its
RESOURCE_TARGET rows (one per ref, `position` = index in the Mongo list). A ref becomes a chunk, an anchor (range,
section or whole node, shared with the links loader through the anchor lock), a sheet id (`Sheet N`, `Sheet N:M`) or
`unresolved_ref` (the string kept as written; always flagged).

Units (each its own transaction and checkpoint, resumable):
  `websites`, `manuscripts`, `manuscript_pages:<last _id>`, `media`, `guides`, `notes:<last _id>`,
  `webpages:<last _id>` and `webpages_long_urls:<last _id>` (batches of `--batch-docs` documents in _id order).

Webpages are 1.5 million documents; with `--sample N --drop-after-batch` every batch is transformed, inserted and
checked against all constraints, then every row beyond the first N webpages of the stream is deleted again, so the
problem log and the per-unit counts cover the full pass while the database keeps N webpages.

Not migrated (decided): `expandedRefs` / `expanded_refs` (derived), webpage `whitelisted` (derived from the site),
website `num_webpages` (derived). Website `lastUpdated` -> `website.updated_at` (owner ruling 2026-11-26).
"""

from __future__ import annotations

import time
from datetime import datetime
from decimal import Decimal, InvalidOperation
from urllib.parse import urlparse

from text_model.migration.base import SIDE_SCHEMA, Context, FrameworkError, Json
from text_model.migration.resource_lib import (
    TARGET_COLUMNS,
    Flagger,
    TargetResolver,
    batches,
    clean_text,
    count,
    last_done_unit,
    reason_code,
    sheet_too_large,
    stream_units,
    target_row,
    title_prefix_query,
)
from text_model.migration.works import scope_titles  # noqa: F401  (kept for symmetry with the other domains)

DESCRIPTION = "websites, webpages, manuscripts, manuscript pages, media, notes, guides"
INT_MAX = 2**31 - 1

WEBSITE_FIELDS = {
    "name", "domains", "is_whitelisted", "linker_installed", "bad_urls", "normalization_rules", "title_branding",
    "initial_title_branding", "whitelist_selectors", "exclude_from_tracking", "num_webpages", "lastUpdated",
}  # fmt: skip
WEBPAGE_FIELDS = {
    "url", "title", "refs", "lastUpdated", "description", "expandedRefs", "linkerHits", "authors", "articleSource",
    "type", "whitelisted",
}  # fmt: skip
MANUSCRIPT_FIELDS = {"slug", "title", "he_title", "source", "description", "he_description", "license"}
MANUSCRIPT_PAGE_FIELDS = {
    "manuscript_slug", "page_id", "image_url", "thumbnail_url", "contained_refs", "expanded_refs",
}  # fmt: skip
MEDIA_FIELDS = {
    "media_url", "source", "source_he", "media_type", "license", "source_site", "description", "description_he", "ref",
}  # fmt: skip
MEDIA_REF_FIELDS = {"sefaria_ref", "start_time", "end_time"}
NOTE_FIELDS = {"text", "type", "owner", "ref", "public", "title", "anchorText"}
GUIDE_FIELDS = {"ref", "expanded_refs", "questions"}
QUESTION_FIELDS = {"question", "commentaries"}
COMMENTARY_FIELDS = {"commentaryRef", "summaryText"}

WEBPAGE_COLUMNS = [
    "external_resource_id", "url", "title", "description", "updated_at", "linker_hits", "authors", "type",
    "article_source", "website_id",
]  # fmt: skip

SUBTYPE_TABLE = {
    "webpage": "webpage",
    "manuscript_page": "manuscript_page",
    "media": "media",
    "note": "note",
    "guide": "guide",
    "ref_topic_link": "ref_topic_link",
}


# --------------------------------------------------------------------------------------------------------------------
# Pure mappers
# --------------------------------------------------------------------------------------------------------------------


def _str(P, entity, key, field, value, nullable=True):
    if value is None:
        return None
    if isinstance(value, str):
        return clean_text(P, entity, key, field, value)
    P.unexpected_type(entity, key, field, value, "str")
    return None


def _bool(P, entity, key, field, value):
    if value is None or isinstance(value, bool):
        return value
    P("coerced_bool", key, {"field": field, "value": repr(value)[:60]}, entity=entity, severity="warning")
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str) and value.lower() in ("true", "false"):
        return value.lower() == "true"
    P.unexpected_type(entity, key, field, value, "bool")
    return None


def _int(P, entity, key, field, value):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        P.unexpected_type(entity, key, field, value, "int")
        return None
    if isinstance(value, float):
        if value != int(value):
            P.unexpected_type(entity, key, field, value, "int")
            return None
        P("coerced_int", key, {"field": field, "value": value}, entity=entity, severity="warning")
        value = int(value)
    if not -INT_MAX - 1 <= value <= INT_MAX:
        P("integer_out_of_range", key, {"field": field, "value": value}, entity=entity)
        return None
    return value


def _str_list(P, entity, key, field, value):
    if value is None:
        return None
    if not isinstance(value, list):
        P.unexpected_type(entity, key, field, value, "list")
        return None
    out = []
    for x in value:
        if isinstance(x, str):
            out.append(clean_text(P, entity, key, field, x))
        else:
            P.unexpected_type(entity, key, f"{field}[]", x, "str")
            out.append(str(x))
    return out


def map_website(doc, P: Flagger) -> dict:
    key = str(doc.get("_id"))
    P.check_fields(doc, WEBSITE_FIELDS, "website", key)
    name = _str(P, "website", key, "name", doc.get("name"))
    domains = _str_list(P, "website", key, "domains", doc.get("domains"))
    if not domains:
        P("website_without_domains", key, {"name": name}, entity="website", severity="warning")
    policy = {}
    for f in ("bad_urls", "normalization_rules"):
        if f in doc:
            policy[f] = _str_list(P, "website", key, f, doc[f])
    branding = {}
    if "title_branding" in doc:
        branding["title_branding"] = _str_list(P, "website", key, "title_branding", doc["title_branding"])
    if "initial_title_branding" in doc:
        branding["initial_title_branding"] = _bool(
            P, "website", key, "initial_title_branding", doc["initial_title_branding"]
        )
    if branding:
        policy["branding"] = branding
    selectors = {}
    if "whitelist_selectors" in doc:
        selectors["whitelist_selectors"] = _str_list(
            P, "website", key, "whitelist_selectors", doc["whitelist_selectors"]
        )
    if "exclude_from_tracking" in doc:
        selectors["exclude_from_tracking"] = _str(
            P, "website", key, "exclude_from_tracking", doc["exclude_from_tracking"]
        )
    if selectors:
        policy["selectors"] = selectors
    updated = doc.get("lastUpdated")
    if updated is not None and not isinstance(updated, datetime):
        P.unexpected_type("website", key, "lastUpdated", updated, "datetime")
        updated = None
    if "num_webpages" in doc:
        P("website_num_webpages_derived", key, {"value": doc["num_webpages"]}, entity="website", severity="info")
    return {
        "name": name,
        "domains": domains,
        "is_allowlisted": _bool(P, "website", key, "is_whitelisted", doc.get("is_whitelisted")),
        "is_linker_installed": _bool(P, "website", key, "linker_installed", doc.get("linker_installed")),
        "policy": policy or None,
        "updated_at": updated,
    }


class SiteMatcher:
    """The website of a URL exactly as `sefaria.helper.webpages.site_data_for_domain`: the first site (Mongo order)
    with a domain equal to the URL's netloc or a parent of it."""

    def __init__(self, sites: list[tuple[int, list[str]]]):
        self.sites = sites
        self.cache: dict[str, int | None] = {}

    def website_id(self, url: str):
        domain = urlparse(url).netloc
        if domain in self.cache:
            return self.cache[domain]
        found = None
        for wid, domains in self.sites:
            if any(domain == d or domain.endswith("." + d) for d in domains):
                found = wid
                break
        self.cache[domain] = found
        return found


def map_webpage(doc, P: Flagger, matcher: SiteMatcher | None):
    """-> (row dict without external_resource_id, refs list) or None when the document cannot be migrated."""
    key = str(doc.get("_id"))
    P.check_fields(doc, WEBPAGE_FIELDS, "webpage", key)
    url = doc.get("url")
    if not isinstance(url, str) or not url:
        P("webpage_url_invalid", key, {"url": repr(url)[:200]}, entity="webpage")
        return None
    url = clean_text(P, "webpage", key, "url", url)
    refs = doc.get("refs")
    if refs is None:
        refs = []
    elif not isinstance(refs, list):
        P.unexpected_type("webpage", key, "refs", refs, "list")
        refs = []
    if not refs:
        P("webpage_without_refs", key, None, entity="webpage", severity="info")
    updated = doc.get("lastUpdated")
    if updated is not None and not isinstance(updated, datetime):
        P.unexpected_type("webpage", key, "lastUpdated", updated, "datetime")
        updated = None
    elif updated is None:
        P("webpage_without_last_updated", key, None, entity="webpage", severity="info")
    wtype = doc.get("type")
    if wtype is not None and wtype != "article":
        P("webpage_type_not_article", key, {"type": repr(wtype)[:60]}, entity="webpage")
        wtype = None
    source = doc.get("articleSource")
    if source is not None:
        if not isinstance(source, dict):
            P.unexpected_type("webpage", key, "articleSource", source, "dict")
            source = None
        else:
            bad = set(source) - {"title", "related_parts"}
            if bad or "title" not in source:
                P(
                    "article_source_unexpected_keys",
                    key,
                    {"keys": sorted(map(str, source))},
                    entity="webpage",
                    severity="warning",
                )
            if wtype is None:
                P("article_source_without_type", key, None, entity="webpage", severity="warning")
    website_id = matcher.website_id(url) if matcher is not None else None
    if website_id is None:
        P("webpage_without_website", key, None, entity="webpage", severity="info")
    return {
        "url": url,
        "title": _str(P, "webpage", key, "title", doc.get("title")),
        "description": _str(P, "webpage", key, "description", doc.get("description")),
        "updated_at": updated,
        "linker_hits": _int(P, "webpage", key, "linkerHits", doc.get("linkerHits")),
        "authors": _str_list(P, "webpage", key, "authors", doc.get("authors")),
        "type": wtype,
        "article_source": source,
        "website_id": website_id,
    }, refs


def map_manuscript(doc, P: Flagger) -> dict | None:
    key = str(doc.get("_id"))
    P.check_fields(doc, MANUSCRIPT_FIELDS, "manuscript", key)
    slug = doc.get("slug")
    if not isinstance(slug, str) or not slug:
        P("manuscript_slug_invalid", key, {"slug": repr(slug)[:100]}, entity="manuscript")
        return None
    return {
        "slug": clean_text(P, "manuscript", key, "slug", slug),
        "title": _str(P, "manuscript", key, "title", doc.get("title")),
        "title_he": _str(P, "manuscript", key, "he_title", doc.get("he_title")),
        "source_name": _str(P, "manuscript", key, "source", doc.get("source")),
        "description": _str(P, "manuscript", key, "description", doc.get("description")),
        "description_he": _str(P, "manuscript", key, "he_description", doc.get("he_description")),
        "license": _str(P, "manuscript", key, "license", doc.get("license")),
    }


def map_manuscript_page(doc, P: Flagger, manuscript_ids: dict):
    """-> (row dict, contained refs) or None."""
    key = str(doc.get("_id"))
    P.check_fields(doc, MANUSCRIPT_PAGE_FIELDS, "manuscript_page", key)
    slug = doc.get("manuscript_slug")
    mid = manuscript_ids.get(slug)
    if mid is None:
        P("manuscript_page_without_manuscript", key, {"manuscript_slug": repr(slug)[:100]}, entity="manuscript_page")
        return None
    page = doc.get("page_id")
    if page is None or isinstance(page, bool):
        P("manuscript_page_key_invalid", key, {"page_id": repr(page)}, entity="manuscript_page")
        return None
    if not isinstance(page, str):
        P("coerced_page_id", key, {"page_id": repr(page)[:40]}, entity="manuscript_page", severity="warning")
        page = str(page)
    refs = doc.get("contained_refs")
    if refs is None:
        refs = []
    elif not isinstance(refs, list):
        P.unexpected_type("manuscript_page", key, "contained_refs", refs, "list")
        refs = []
    if not refs:
        P("manuscript_page_without_refs", key, None, entity="manuscript_page", severity="info")
    return {
        "manuscript_id": mid,
        "page_key": clean_text(P, "manuscript_page", key, "page_id", page),
        "image_url": _str(P, "manuscript_page", key, "image_url", doc.get("image_url")),
        "thumbnail_url": _str(P, "manuscript_page", key, "thumbnail_url", doc.get("thumbnail_url")),
    }, refs


def cast_seconds(P: Flagger, key: str, field: str, value):
    """Media start/end times: strings in Mongo ("0", "15.723624"), cast to numeric."""
    if value is None:
        return None
    if isinstance(value, bool):
        P("media_time_not_numeric", key, {"field": field, "value": repr(value)}, entity="media")
        return None
    if isinstance(value, (int, float)):
        P("media_time_not_string", key, {"field": field, "value": value}, entity="media", severity="info")
        return Decimal(str(value))
    if isinstance(value, str):
        try:
            d = Decimal(value.strip())
        except InvalidOperation:
            d = None
        if d is not None and d.is_finite():
            return d
    P("media_time_not_numeric", key, {"field": field, "value": repr(value)[:60]}, entity="media")
    return None


def map_media(doc, P: Flagger):
    """-> (row dict, [(sefaria_ref, start_seconds, end_seconds)])."""
    key = str(doc.get("_id"))
    P.check_fields(doc, MEDIA_FIELDS, "media", key)
    items = doc.get("ref")
    refs = []
    if items is None:
        items = []
    elif not isinstance(items, list):
        P.unexpected_type("media", key, "ref", items, "list")
        items = []
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            P.unexpected_type("media", key, f"ref[{i}]", item, "dict")
            continue
        for k in item:
            if k not in MEDIA_REF_FIELDS:
                P("unknown_field", key, {"field": f"ref[].{k}", "value": repr(item[k])[:100]}, entity="media")
        start = cast_seconds(P, key, "start_time", item.get("start_time"))
        end = cast_seconds(P, key, "end_time", item.get("end_time"))
        if start is not None and end is not None and end < start:
            P(
                "media_end_before_start",
                key,
                {"ref": item.get("sefaria_ref"), "start": str(start), "end": str(end)},
                entity="media",
                severity="warning",
            )
        refs.append((item.get("sefaria_ref"), start, end))
    if not refs:
        P("media_without_refs", key, None, entity="media", severity="info")
    return {
        "media_url": _str(P, "media", key, "media_url", doc.get("media_url")),
        "media_type": _str(P, "media", key, "media_type", doc.get("media_type")),
        "source_name": _str(P, "media", key, "source", doc.get("source")),
        "source_name_he": _str(P, "media", key, "source_he", doc.get("source_he")),
        "source_site_url": _str(P, "media", key, "source_site", doc.get("source_site")),
        "license": _str(P, "media", key, "license", doc.get("license")),
        "description": _str(P, "media", key, "description", doc.get("description")),
        "description_he": _str(P, "media", key, "description_he", doc.get("description_he")),
    }, refs


def map_note(doc, P: Flagger):
    """-> (row dict, ref value) or None."""
    oid = doc.get("_id")
    key = str(oid)
    P.check_fields(doc, NOTE_FIELDS, "note", key)
    if not isinstance(oid, str):
        pass  # ObjectId: its string form is the public id
    else:
        P("note_id_is_string", key, None, entity="note", severity="info")
    owner = _int(P, "note", key, "owner", doc.get("owner"))
    if doc.get("owner") is None:
        P("note_without_owner", key, None, entity="note", severity="warning")
    public = doc.get("public")
    is_public = _bool(P, "note", key, "public", public)
    ref = doc.get("ref")
    return {
        "public_id": clean_text(P, "note", key, "_id", key),
        "owner_user_id": owner,
        "is_public": bool(is_public),
        "type": _str(P, "note", key, "type", doc.get("type")),
        "title": _str(P, "note", key, "title", doc.get("title")),
        "body": _str(P, "note", key, "text", doc.get("text")),
        "highlighted_text": _str(P, "note", key, "anchorText", doc.get("anchorText")),
    }, ref


def map_guide(doc, P: Flagger):
    """-> (questions jsonb value, ref, [commentary refs in order]) or None."""
    key = str(doc.get("_id"))
    P.check_fields(doc, GUIDE_FIELDS, "guide", key)
    ref = doc.get("ref")
    questions = doc.get("questions")
    if not isinstance(questions, list):
        P.unexpected_type("guide", key, "questions", questions, "list")
        questions = []
    commentary_refs = []
    for qi, q in enumerate(questions):
        if not isinstance(q, dict):
            P.unexpected_type("guide", key, f"questions[{qi}]", q, "dict")
            continue
        for k in q:
            if k not in QUESTION_FIELDS:
                P("unknown_field", key, {"field": f"questions[].{k}"}, entity="guide")
        comms = q.get("commentaries")
        if not isinstance(comms, list):
            P.unexpected_type("guide", key, f"questions[{qi}].commentaries", comms, "list")
            continue
        for c in comms:
            if not isinstance(c, dict):
                P.unexpected_type("guide", key, "commentaries[]", c, "dict")
                continue
            for k in c:
                if k not in COMMENTARY_FIELDS:
                    P("unknown_field", key, {"field": f"commentaries[].{k}"}, entity="guide")
            commentary_refs.append(c.get("commentaryRef"))
    return questions, ref, commentary_refs


# --------------------------------------------------------------------------------------------------------------------
# Writing
# --------------------------------------------------------------------------------------------------------------------


def delete_resources(cur, ids: list[int], subtype: str):
    """Delete resources (targets, subtype row, base row) by external_resource_id."""
    if not ids:
        return
    cur.execute("DELETE FROM resource_target WHERE external_resource_id = ANY(%s)", (ids,))
    cur.execute(f"DELETE FROM {SUBTYPE_TABLE[subtype]} WHERE external_resource_id = ANY(%s)", (ids,))
    cur.execute("DELETE FROM external_resource WHERE external_resource_id = ANY(%s)", (ids,))


class State:
    """Per-run objects shared by the units of the domain."""

    def __init__(self, ctx: Context):
        self.ctx = ctx
        self.P = Flagger(ctx)
        self.targets = TargetResolver(ctx)
        self.matcher: SiteMatcher | None = None
        self.manuscript_ids: dict[str, int] = {}
        self.losers: dict = {}
        self.abort = False
        self.started = time.time()
        self.vacuum_conn = None

    def titles(self):
        return self.ctx.options.titles or None


def get_state(ctx: Context) -> State:
    st = ctx.options.extra.get("resources_state")
    if st is None:
        st = State(ctx)
        ctx.options.extra["resources_state"] = st
    return st


def write_targets(ctx, st: State, items: list, with_extras=False):
    """items: [(external_resource_id, position, tref, extras dict)] -> resource_target rows; extras["entity"] is the
    kind of the resource. Resolves every ref
    (cached), creates the anchors, flags unresolved ones with the stable per-reason code. Returns counts by kind."""
    P = st.P
    targets = [st.targets.resolve(tref) for _, _, tref, _ in items]
    anchor_ids = st.targets.ensure_anchors(targets)
    rows = []
    kinds = {"chunk": 0, "anchor": 0, "sheet": 0, "unresolved": 0}
    for (rid, pos, tref, extra), t in zip(items, targets):
        if t[0] == "unresolved":
            kinds["unresolved"] += 1
            entity = extra["entity"]
            P(
                f"{entity}_ref_{reason_code(t[1])}",
                f"{extra.get('owner_key', rid)}",
                {"ref": tref if isinstance(tref, str) else repr(tref), "position": pos, "reason": t[1]},
                entity=entity,
                severity="warning",
            )
        elif sheet_too_large(t):
            kinds["unresolved"] += 1
            P(
                f"{extra['entity']}_sheet_id_out_of_range",
                f"{extra.get('owner_key', rid)}",
                {"ref": tref},
                entity="resource",
            )
        else:
            kinds[t[0]] += 1
        rows.append(
            target_row(
                rid,
                extra["entity"],
                pos,
                t,
                anchor_ids,
                tref,
                **{k: v for k, v in extra.items() if k not in ("entity", "owner_key")},
            )
        )
    cols = TARGET_COLUMNS if with_extras else TARGET_COLUMNS[:8]
    ctx.copy("resource_target", cols, (r if with_extras else r[:8] for r in rows))
    for k, n in kinds.items():
        count(ctx, f"targets_{k}", n)
    count(ctx, "targets", len(rows))
    return kinds


# --------------------------------------------------------------------------------------------------------------------
# Units
# --------------------------------------------------------------------------------------------------------------------


class NullFlagger(Flagger):
    """Used when a parent unit is re-run inside a validate-only unit (its first run was rolled back)."""

    def __call__(self, *a, **kw):
        pass


def upsert_websites(ctx: Context, st: State, P: Flagger) -> int:
    docs = list(ctx.mongo.websites.find({}))  # natural order = the order Sefaria matches domains in
    rows, sites = [], []
    for d in docs:
        row = map_website(d, P)
        wid = ctx.ids.get_or_create("website", str(d["_id"]))
        rows.append(
            (
                wid,
                row["name"],
                row["domains"],
                row["is_allowlisted"],
                row["is_linker_installed"],
                row["policy"],
                row["updated_at"],
            )
        )
        sites.append((wid, row["domains"] or []))
    ids = [r[0] for r in rows]
    with ctx.conn.cursor() as cur:  # websites that left Mongo (and have no webpages) go
        cur.execute(
            "DELETE FROM website WHERE website_id <> ALL(%s) "
            "AND NOT EXISTS (SELECT 1 FROM webpage w WHERE w.website_id = website.website_id)",
            (ids,),
        )
    ctx.execute_values(
        "INSERT INTO website (website_id, name, domains, is_allowlisted, is_linker_installed, policy, updated_at) "
        "VALUES %s ON CONFLICT (website_id) DO UPDATE SET name = EXCLUDED.name, domains = EXCLUDED.domains, "
        "is_allowlisted = EXCLUDED.is_allowlisted, is_linker_installed = EXCLUDED.is_linker_installed, "
        "policy = EXCLUDED.policy, updated_at = EXCLUDED.updated_at",
        [(*r[:5], None if r[5] is None else _jsonb(r[5]), r[6]) for r in rows],
    )
    st.matcher = SiteMatcher(sites)
    return len(docs)


def load_websites(ctx: Context, unit, payload) -> int:
    st = get_state(ctx)
    n = upsert_websites(ctx, st, st.P)
    count(ctx, "documents", n)
    return n


def _jsonb(value):
    """A value for execute_values (psycopg2 Json); COPY paths use base.Json."""
    import json

    from psycopg2.extras import Json as PgJson

    return PgJson(value, dumps=lambda o: json.dumps(o, ensure_ascii=False, default=str))


def load_site_matcher(ctx: Context, st: State):
    """The website matcher for webpage units. In a validate-only run the `websites` unit was rolled back, so the
    websites are written again inside the unit (silently) for the foreign keys; otherwise the matcher is built
    from the id map and Mongo when the `websites` unit did not run in this process (resume, `--only`)."""
    if ctx.options.validate_only:
        upsert_websites(ctx, st, NullFlagger(ctx))
        return
    if st.matcher is not None:
        return
    sites = []
    for d in ctx.mongo.websites.find({}):
        wid = ctx.ids.get("website", str(d["_id"]))
        if wid is not None:
            sites.append((wid, [x for x in (d.get("domains") or []) if isinstance(x, str)]))
    st.matcher = SiteMatcher(sites)


def upsert_manuscripts(ctx: Context, st: State, P: Flagger) -> int:
    rows = []
    for d in ctx.mongo.manuscripts.find({}).sort("_id", 1):
        row = map_manuscript(d, P)
        if row is None:
            continue
        mid = ctx.ids.get_or_create("manuscript", row["slug"])
        st.manuscript_ids[row["slug"]] = mid
        rows.append(
            (mid, row["slug"], row["title"], row["title_he"], row["source_name"], row["description"],
             row["description_he"], row["license"])
        )  # fmt: skip
    ctx.execute_values(
        "INSERT INTO manuscript (manuscript_id, slug, title, title_he, source_name, description, description_he, license) "
        "VALUES %s ON CONFLICT (manuscript_id) DO UPDATE SET slug = EXCLUDED.slug, title = EXCLUDED.title, "
        "title_he = EXCLUDED.title_he, source_name = EXCLUDED.source_name, description = EXCLUDED.description, "
        "description_he = EXCLUDED.description_he, license = EXCLUDED.license",
        rows,
    )
    return len(rows)


def load_manuscripts(ctx: Context, unit, payload) -> int:
    st = get_state(ctx)
    n = upsert_manuscripts(ctx, st, st.P)
    count(ctx, "documents", n)
    return n


def _manuscript_ids(ctx, st):
    if ctx.options.validate_only:
        upsert_manuscripts(ctx, st, NullFlagger(ctx))
    elif not st.manuscript_ids:
        for d in ctx.mongo.manuscripts.find({}, {"slug": 1}):
            mid = ctx.ids.get("manuscript", d.get("slug"))
            if mid is not None:
                st.manuscript_ids[d["slug"]] = mid
    return st.manuscript_ids


def _replace_by_idmap(ctx, entity, keys, subtype):
    """Stable ids by Mongo key; the rows of a previous run with these ids are deleted (replace on rerun)."""
    ids = ctx.ids.get_or_create_many(entity, keys, table="external_resource")
    with ctx.conn.cursor() as cur:
        delete_resources(cur, list(ids.values()), subtype)
    return ids


def load_manuscript_pages(ctx: Context, unit, docs) -> int:
    st = get_state(ctx)
    P = st.P
    mids = _manuscript_ids(ctx, st)
    mapped = []
    for d in docs:
        r = map_manuscript_page(d, P, mids)
        if r is not None:
            mapped.append((str(d["_id"]), r))
    seen, uniq = set(), []
    for k, (row, refs) in mapped:  # (manuscript, page key) is the identity
        ident = (row["manuscript_id"], row["page_key"])
        if ident in seen:
            P("manuscript_page_duplicate", k, {"page_key": row["page_key"]}, entity="manuscript_page")
            continue
        seen.add(ident)
        uniq.append((k, row, refs))
    ids = _replace_by_idmap(ctx, "resource_manuscript_page", [k for k, _, _ in uniq], "manuscript_page")
    with ctx.conn.cursor() as cur:  # a page with the same identity written by an earlier run under another id
        cur.execute(
            "DELETE FROM manuscript_page WHERE (manuscript_id, page_key) IN (SELECT * FROM unnest(%s::int[], %s::text[])) "
            "AND external_resource_id <> ALL(%s)",
            ([r["manuscript_id"] for _, r, _ in uniq], [r["page_key"] for _, r, _ in uniq], list(ids.values())),
        )
    ctx.copy("external_resource", ["external_resource_id", "kind"], [(i, "manuscript_page") for i in ids.values()])
    ctx.copy(
        "manuscript_page",
        ["external_resource_id", "manuscript_id", "page_key", "image_url", "thumbnail_url"],
        [(ids[k], r["manuscript_id"], r["page_key"], r["image_url"], r["thumbnail_url"]) for k, r, _ in uniq],
    )
    items = [
        (ids[k], pos, tref, {"entity": "manuscript_page", "owner_key": k})
        for k, _, refs in uniq
        for pos, tref in enumerate(refs)
    ]
    write_targets(ctx, st, items)
    count(ctx, "documents", len(docs))
    count(ctx, "loaded", len(uniq))
    return len(uniq)


def load_media(ctx: Context, unit, payload) -> int:
    st = get_state(ctx)
    P = st.P
    docs = list(ctx.mongo.media.find(title_prefix_query("ref.sefaria_ref", st.titles())).sort("_id", 1))
    mapped = [(str(d["_id"]), *map_media(d, P)) for d in docs]
    ids = _replace_by_idmap(ctx, "resource_media", [k for k, _, _ in mapped], "media")
    ctx.copy("external_resource", ["external_resource_id", "kind"], [(i, "media") for i in ids.values()])
    cols = [
        "media_url",
        "media_type",
        "source_name",
        "source_name_he",
        "source_site_url",
        "license",
        "description",
        "description_he",
    ]
    ctx.copy("media", ["external_resource_id", *cols], [(ids[k], *[row[c] for c in cols]) for k, row, _ in mapped])
    items = [
        (ids[k], pos, tref, {"entity": "media", "owner_key": k, "start_seconds": s, "end_seconds": e})
        for k, _, refs in mapped
        for pos, (tref, s, e) in enumerate(refs)
    ]
    write_targets(ctx, st, items, with_extras=True)
    count(ctx, "documents", len(docs))
    return len(mapped)


def load_guides(ctx: Context, unit, payload) -> int:
    st = get_state(ctx)
    P = st.P
    docs = list(ctx.mongo.guide.find(title_prefix_query("ref", st.titles())).sort("_id", 1))
    mapped = []
    for d in docs:
        r = map_guide(d, P)
        mapped.append((str(d["_id"]), *r))
    ids = _replace_by_idmap(ctx, "resource_guide", [k for k, _, _, _ in mapped], "guide")
    ctx.copy("external_resource", ["external_resource_id", "kind"], [(i, "guide") for i in ids.values()])
    ctx.copy("guide", ["external_resource_id", "questions"], [(ids[k], Json(q)) for k, q, _, _ in mapped])
    items = []
    for k, _, ref, crefs in mapped:
        rid = ids[k]
        items.append((rid, 0, ref, {"entity": "guide", "owner_key": k, "role": "anchor"}))
        for i, c in enumerate(crefs, 1):
            items.append((rid, i, c, {"entity": "guide", "owner_key": k, "role": "cited_commentary"}))
    write_targets(ctx, st, items, with_extras=True)
    count(ctx, "documents", len(docs))
    return len(mapped)


def collision_public_id(string_id: str) -> str:
    """A deterministic ObjectId-shaped public id for a note whose own id is taken (see `load_notes`)."""
    import hashlib

    return hashlib.md5(("sefaria-note-id-collision:" + string_id).encode()).hexdigest()[:24]


def objectid_twin_exists(ctx, string_id: str) -> bool:
    from bson import ObjectId

    if not ObjectId.is_valid(string_id):
        return False
    return ctx.mongo.notes.count_documents({"_id": ObjectId(string_id)}, limit=1) > 0


def load_notes(ctx: Context, unit, docs) -> int:
    """Notes. `public_id` is the Mongo `_id` as a string. 269 notes have a string `_id` (an old import); for 179 of
    them an ObjectId note with the same 24 hex characters exists (a different, newer document, or the same one), so
    the string would not be unique. The ObjectId note (the one the notes API can load, it converts ids to ObjectId)
    keeps the id; the string-id note gets a deterministic generated id and is flagged `note_public_id_collision`
    with both ids, so no note is dropped."""
    st = get_state(ctx)
    P = st.P
    mapped = []
    seen = set()
    for d in docs:
        row, ref = map_note(d, P)
        pid = row["public_id"]
        if isinstance(d.get("_id"), str) and objectid_twin_exists(ctx, pid):
            new = collision_public_id(pid)
            P("note_public_id_collision", pid, {"string_id": pid, "new_public_id": new}, entity="note")
            row["public_id"] = pid = new
        if pid in seen:
            P("note_duplicate_public_id", pid, None, entity="note")
            continue
        seen.add(pid)
        mapped.append((row, ref))
    ids = _replace_by_idmap(ctx, "resource_note", [r["public_id"] for r, _ in mapped], "note")
    with ctx.conn.cursor() as cur:  # a row of the same public id under another id (a rerun after a reset of the id map)
        cur.execute(
            "SELECT external_resource_id FROM note WHERE public_id = ANY(%s) AND external_resource_id <> ALL(%s)",
            ([r["public_id"] for r, _ in mapped], list(ids.values())),
        )
        delete_resources(cur, [x[0] for x in cur.fetchall()], "note")
    ctx.copy("external_resource", ["external_resource_id", "kind"], [(i, "note") for i in ids.values()])
    cols = ["public_id", "owner_user_id", "is_public", "type", "title", "body", "highlighted_text"]
    ctx.copy("note", ["external_resource_id", *cols], [(ids[r["public_id"]], *[r[c] for c in cols]) for r, _ in mapped])
    items = []
    for row, ref in mapped:
        rid = ids[row["public_id"]]
        if not isinstance(ref, str):
            P("note_ref_not_string", row["public_id"], {"ref": repr(ref)}, entity="note")
            ref = str(ref)  # kept as written, as an unresolved target
        items.append((rid, 0, ref, {"entity": "note", "owner_key": row["public_id"]}))
    write_targets(ctx, st, items)
    count(ctx, "documents", len(docs))
    return len(mapped)


def duplicate_losers(ctx: Context, st: State):
    """Webpage documents that share a URL (md5(url) is unique): the newest `lastUpdated` wins (ties: the later _id);
    the others are not migrated and are flagged. -> {loser _id: winner _id}"""
    pipeline = [
        {"$project": {"url": 1, "lastUpdated": 1}},
        {"$unionWith": {"coll": "webpages_long_urls", "pipeline": [{"$project": {"url": 1, "lastUpdated": 1}}]}},
        {"$group": {"_id": "$url", "n": {"$sum": 1}, "docs": {"$push": {"id": "$_id", "u": "$lastUpdated"}}}},
        {"$match": {"n": {"$gt": 1}}},
    ]
    losers = {}
    epoch = datetime(1970, 1, 1)
    for g in ctx.mongo.webpages.aggregate(pipeline, allowDiskUse=True):
        docs = sorted(g["docs"], key=lambda x: (x.get("u") or epoch, str(x["id"])))
        winner = docs[-1]["id"]
        for x in docs[:-1]:
            losers[x["id"]] = winner
    st.losers = losers
    ctx.log(f"webpages: {len(losers)} documents share a URL with a newer one (not migrated, flagged)")
    return losers


def load_webpage_batch(ctx: Context, unit, docs) -> int:
    st = get_state(ctx)
    P = st.P
    load_site_matcher(ctx, st)
    st.targets.anchors.begin_unit()
    count(ctx, "documents", len(docs))
    mapped = []
    for d in docs:
        if d["_id"] in st.losers:
            winner = st.losers[d["_id"]]
            P(
                "webpage_duplicate_url",
                str(d["_id"]),
                {"url": str(d.get("url"))[:200], "kept": str(winner), "refs": len(d.get("refs") or [])},
                entity="webpage",
            )
            count(ctx, "duplicate_skipped")
            continue
        r = map_webpage(d, P, st.matcher)
        if r is None:
            count(ctx, "invalid_skipped")
            continue
        mapped.append((d, r[0], r[1]))
    if not mapped:
        return 0
    import hashlib

    md5s = [hashlib.md5(row["url"].encode("utf-8")).hexdigest() for _, row, _ in mapped]
    with ctx.conn.cursor() as cur:
        cur.execute("SELECT external_resource_id FROM webpage WHERE md5(url) = ANY(%s)", (md5s,))
        delete_resources(cur, [r[0] for r in cur.fetchall()], "webpage")
    ids = ctx.ids.allocate("external_resource", len(mapped))
    ctx.copy("external_resource", ["external_resource_id", "kind"], [(i, "webpage") for i in ids])
    ctx.copy(
        "webpage",
        WEBPAGE_COLUMNS,
        [
            (
                rid,
                row["url"], row["title"], row["description"], row["updated_at"], row["linker_hits"],
                row["authors"], row["type"], None if row["article_source"] is None else Json(row["article_source"]),
                row["website_id"],
            )
            for rid, (_, row, _) in zip(ids, mapped)
        ],
    )  # fmt: skip
    items = []
    for rid, (d, _, refs) in zip(ids, mapped):
        seen = set()
        dup = False
        for pos, tref in enumerate(refs):
            if isinstance(tref, str):
                if tref in seen:
                    dup = True
                seen.add(tref)
            items.append((rid, pos, tref, {"entity": "webpage", "owner_key": str(d["_id"])}))
        if dup:
            P("webpage_duplicate_ref", str(d["_id"]), None, entity="webpage", severity="info")
    # sheet refs and unresolved refs are flagged inside write_targets
    write_targets(ctx, st, items)
    count(ctx, "webpages_inserted", len(ids))
    dropped = []
    with ctx.conn.cursor() as cur:

        def drop(cur_, keys):
            delete_resources(cur_, keys, "webpage")

        dropped = ctx.sampler.verify_and_trim(cur, "webpage", ids, drop)
        if dropped:
            gone = st.targets.anchors.drop_unreferenced_new(cur)
            count(ctx, "anchors_created_then_removed", gone)
    count(ctx, "webpages_dropped", len(dropped))
    count(ctx, "webpages_kept", len(ids) - len(dropped))
    housekeeping(ctx, st)
    return len(ids)


def housekeeping(ctx: Context, st: State):
    """Database size guard (`--max-db-gb`) and periodic VACUUM of the churned tables in sample mode."""
    n = st.ctx.options.extra.setdefault("_webpage_units", 0) + 1
    st.ctx.options.extra["_webpage_units"] = n
    max_gb = ctx.options.extra.get("max_db_gb")
    if max_gb and n % 10 == 0:
        with ctx.problem_conn.cursor() as cur:
            cur.execute("SELECT pg_database_size(current_database())")
            size = cur.fetchone()[0]
        if size > max_gb * 1024**3:
            st.abort = True
            ctx.log(f"database size {size / 1024**3:.1f} GB passed the limit of {max_gb} GB: stopping after this unit")
    every = ctx.options.extra.get("vacuum_every", 40)
    if ctx.sampler.drop and every and n % every == 0:
        if st.vacuum_conn is None:
            from text_model.migration.base import connect_text_model

            st.vacuum_conn = connect_text_model()
            st.vacuum_conn.autocommit = True
        with st.vacuum_conn.cursor() as cur:
            started = time.time()
            cur.execute("VACUUM resource_target, webpage, external_resource, anchor")
            ctx.log(f"VACUUM of the sampled tables in {time.time() - started:.0f}s")


def webpage_units(ctx: Context, st: State, batch_docs: int):
    titles = st.titles()
    limit = ctx.options.limit
    for coll, prefix in (("webpages", "webpages"), ("webpages_long_urls", "webpages_long_urls")):
        q = title_prefix_query("refs", titles)
        proj = {"expandedRefs": 0}
        for unit, docs in stream_units(ctx, coll, prefix, q, batch_docs, projection=proj, limit=limit):
            if st.abort:
                ctx.log("stopped (database size limit)")
                return
            yield unit, docs


# --------------------------------------------------------------------------------------------------------------------
# Domain
# --------------------------------------------------------------------------------------------------------------------

TABLES = [
    "website", "webpage", "manuscript", "manuscript_page", "media", "note", "guide",
]  # fmt: skip


def truncate(ctx: Context):
    """Empties the resources domain (DELETE, never CASCADE): webpage, manuscript_page, media, note and guide
    resources with their targets, websites and manuscripts. Ref-topic links are another domain's."""
    for sub in ("webpage", "manuscript_page", "media", "note", "guide"):
        ctx.execute(
            f"DELETE FROM resource_target WHERE external_resource_id IN (SELECT external_resource_id FROM {sub})"
        )
        ctx.execute(f"DELETE FROM {sub}")
    ctx.execute("DELETE FROM external_resource WHERE kind IN ('webpage', 'manuscript_page', 'media', 'note', 'guide')")
    ctx.execute("DELETE FROM manuscript")
    ctx.execute("DELETE FROM website")
    from text_model.migration.base import SIDE_SCHEMA as S

    ctx.execute(f"DELETE FROM {S}.sample_state WHERE domain = 'resources'")


ID_ENTITIES = [
    "website", "manuscript", "resource_manuscript_page", "resource_media", "resource_guide", "resource_note",
]  # fmt: skip


def load(ctx: Context):
    st = get_state(ctx)
    batch_docs = int(ctx.options.extra.get("batch_docs") or 4000)
    only = ctx.options.extra.get("only")  # --only websites,notes,...: run some steps (development, reruns)
    only = {x.strip() for x in only.split(",")} if only else None

    def want(step):
        return only is None or step in only

    if ctx.sampler.drop:
        ctx.log(f"sample mode: webpages are all processed and checked, {ctx.sampler.sample:,} are kept")
    if want("websites"):
        ctx.run_units([("websites", None)], load_websites, total=1, label="websites")
    else:
        load_site_matcher(ctx, st)
    if want("manuscripts"):
        ctx.run_units([("manuscripts", None)], load_manuscripts, total=1, label="manuscripts")
    if want("manuscript_pages"):
        n = ctx.mongo.manuscript_pages.count_documents(title_prefix_query("contained_refs", st.titles()))
        ctx.run_units(
            stream_units(
                ctx,
                "manuscript_pages",
                "manuscript_pages",
                title_prefix_query("contained_refs", st.titles()),
                batch_docs,
                projection={"expanded_refs": 0},
                limit=ctx.options.limit,
            ),
            load_manuscript_pages,
            total=max(1, -(-n // batch_docs)),
            label="manuscript page batches",
        )
    if want("media"):
        ctx.run_units([("media", None)], load_media, total=1, label="media")
    if want("guides"):
        ctx.run_units([("guides", None)], load_guides, total=1, label="guides")
    if want("notes"):
        n = ctx.mongo.notes.count_documents(title_prefix_query("ref", st.titles()))
        ctx.run_units(
            stream_units(
                ctx, "notes", "notes", title_prefix_query("ref", st.titles()), batch_docs, limit=ctx.options.limit
            ),
            load_notes,
            total=max(1, -(-n // batch_docs)),
            label="note batches",
        )
    if want("webpages"):
        if not ctx.options.resume:
            with ctx.conn.cursor() as cur:
                ctx.sampler.reset(cur, "webpage")
            ctx.conn.commit()
            if ctx.sampler.drop and not ctx.options.validate_only and st.titles() is None:
                with ctx.conn.cursor() as cur:  # a sampled rerun starts from an empty webpage set
                    cur.execute("SELECT external_resource_id FROM webpage")
                    old = [r[0] for r in cur.fetchall()]
                    for i in range(0, len(old), 50000):
                        delete_resources(cur, old[i : i + 50000], "webpage")
                ctx.conn.commit()
        duplicate_losers(ctx, st)
        n = sum(ctx.mongo[c].estimated_document_count() for c in ("webpages", "webpages_long_urls"))
        started = time.time()
        res = ctx.run_units(
            webpage_units(ctx, st, batch_docs),
            load_webpage_batch,
            total=max(1, -(-n // batch_docs)),
            label="webpage batches",
        )
        elapsed = time.time() - started
        t = st.targets
        ctx.log(
            f"webpages: {dict(res)} in {elapsed / 60:.1f} min; ref cache {len(t.cache):,} entries, "
            f"{t.misses:,} distinct resolutions, {t.hits:,} cache hits"
        )
        if st.abort:
            raise FrameworkError("webpage load stopped by the database size limit (--max-db-gb)")
    if not ctx.options.validate_only:
        ctx.reset_sequences(["external_resource", "website", "manuscript", "anchor"])
    if st.vacuum_conn is not None:
        st.vacuum_conn.close()


def reconcile(ctx: Context) -> list[dict]:
    rows = []

    def mc(coll, q=None):
        return ctx.mongo[coll].count_documents(q or {})

    rows.append({"table": "website", "mongo": mc("websites"), "pg": ctx.table_count("website")})
    n_web = mc("webpages") + mc("webpages_long_urls")
    sample = ctx.options.sample if ctx.options.drop_after_batch else None
    rows.append(
        {
            "table": "webpage",
            "mongo": n_web,
            "pg": ctx.table_count("webpage"),
            "note": f"kept sample of {sample:,}; the full pass is in 'Full pass vs kept sample'" if sample else "",
        }
    )
    rows.append({"table": "manuscript", "mongo": mc("manuscripts"), "pg": ctx.table_count("manuscript")})
    rows.append({"table": "manuscript_page", "mongo": mc("manuscript_pages"), "pg": ctx.table_count("manuscript_page")})
    rows.append({"table": "media", "mongo": mc("media"), "pg": ctx.table_count("media")})
    n_media_refs = sum(len(d.get("ref") or []) for d in ctx.mongo.media.find({}, {"ref": 1}))
    rows.append(
        {
            "table": "resource_target (media)",
            "mongo": n_media_refs,
            "pg": ctx.table_count(
                "resource_target", "WHERE external_resource_id IN (SELECT external_resource_id FROM media)"
            ),
        }
    )
    rows.append({"table": "note", "mongo": mc("notes"), "pg": ctx.table_count("note")})
    rows.append({"table": "guide", "mongo": mc("guide"), "pg": ctx.table_count("guide")})
    for kind in ("webpage", "manuscript_page", "media", "note", "guide"):
        rows.append(
            {
                "table": f"external_resource kind {kind}",
                "mongo": None,
                "pg": ctx.table_count("external_resource", "WHERE kind = %s", (kind,)),
            }
        )
        rows.append(
            {
                "table": f"resource_target of {kind}",
                "mongo": None,
                "pg": ctx.table_count(
                    "resource_target",
                    "WHERE external_resource_id IN (SELECT external_resource_id FROM external_resource WHERE kind = %s)",
                    (kind,),
                ),
            }
        )
    rows.append({"table": "anchor (all, shared)", "mongo": None, "pg": ctx.table_count("anchor")})
    return rows


def report_sections(ctx: Context, domain: str) -> list[str]:
    from text_model.migration.resource_lib import detail_totals_report

    return detail_totals_report(ctx, domain)
