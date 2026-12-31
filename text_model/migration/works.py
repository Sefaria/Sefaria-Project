"""Domain 1: term schemes, section names, terms, term translations, categories, works, titles, work base texts.

Units (each its own transaction and checkpoint): `vocabulary` (term_scheme, section_name, term_translation, term and
the terms' titles), `categories` (category and its one titled row), `works` (work rows and work titles, every work in
scope), `base_texts` (work_base_text).

Rows are upserted by stable ids from the id map (`term`, `category`, `work`, `section_name`, `term_scheme`), so a
rerun gives the same ids and does not break rows of later domains that point at them. Titles are deleted and
rewritten per owner (nothing references `title_id`). On a full run (no `--titles`) rows whose Mongo source has
disappeared are deleted.

Hooks for other domains:
* `work_author` needs topics: the topics domain reads `index.authors` (topic slugs) from Mongo and finds work ids with
  `ctx.ids.get("work", <index title>)`; positions are the list order.
* `term.anchor_id` (54 parasha terms, Mongo `term.ref`) is set by the links/anchors domain: it reads `term.ref` and
  finds the term with `ctx.ids.get("term", <term name>)`.
* `work.default_structure_id` is set by the structures domain.
"""

from __future__ import annotations

from collections import Counter

from text_model.migration.base import Context
from text_model.migration.schema_walk import node_kind

DESCRIPTION = "categories, terms, section names, term translations, works, titles, work base texts"

INDEX_FIELDS = {
    "title",
    "categories",
    "schema",
    "authors",
    "dependence",
    "collective_title",
    "base_text_titles",
    "compDate",
    "pubDate",
    "pubPlace",
    "hasErrorMargin",
    "era",
    "enDesc",
    "compPlace",
    "base_text_mapping",
    "heDesc",
    "enShortDesc",
    "heShortDesc",
    "alt_structs",
    "exclude_structs",
    "is_cited",
    "order",
    "corpora",
    "default_struct",
    "hidden",
    "dedication",
    "lexiconName",
}
TERM_FIELDS = {"name", "titles", "category", "good_to_promote", "scheme", "order", "ref", "description"}
CATEGORY_FIELDS = {
    "lastPath",
    "path",
    "depth",
    "sharedTitle",
    "order",
    "enDesc",
    "heDesc",
    "enShortDesc",
    "heShortDesc",
    "isPrimary",
    "searchRoot",
    "match_templates",
    "titles",
}
TITLE_FIELDS = {"text", "lang", "primary", "presentation"}
VSTATE_COMPLETE_FLAGS = {"heComplete": "is_complete_he", "enComplete": "is_complete_en"}
VSTATE_EDITORIAL_FLAGS = {"heSegmented", "heReviewed", "enAligned", "enReviewed", "linked"}
DEPENDENCE_VALUES = {"commentary": "Commentary", "targum": "Targum", "midrash": "Midrash", "guides": "Guides"}
BASE_TEXT_MAPPINGS = {"many_to_one", "one_to_one", "many_to_one_default_only", "one_to_one_default_only"}
ERA_VALUES = {"GN", "RI", "AH", "CO", "T", "A", "KG", "GE", "TA", "PM"}
SKIPPED_INDEXES = {"Sheet"}  # the Sheet index and its SheetLibraryNode stay a code-level special case
ID_ENTITIES = ["term_scheme", "section_name", "term", "category", "work"]


def truncate(ctx: Context):
    """DELETE, never TRUNCATE ... CASCADE: rows of other loaders that still point here make the truncate fail (and
    are reported) instead of being silently emptied."""
    for table in (
        "title",
        "work_base_text",
        "work",
        "category",
        "term",
        "term_translation",
        "section_name",
        "term_scheme",
    ):
        ctx.execute(f"DELETE FROM {table}")


# --------------------------------------------------------------------------------------------------------------------
# scope
# --------------------------------------------------------------------------------------------------------------------


def scope_titles(ctx: Context) -> list[str]:
    """Index titles in scope, in Mongo order (`--titles` resolves alternative titles through the library)."""
    if "scope_titles" in ctx.options.extra:
        return ctx.options.extra["scope_titles"]
    all_titles = [d["title"] for d in ctx.mongo.index.find({}, {"title": 1}).sort("_id", 1)]
    known = set(all_titles)
    if ctx.options.titles:
        chosen = []
        for t in ctx.options.titles:
            if t in known:
                chosen.append(t)
                continue
            try:
                from sefaria.model import library

                chosen.append(library.get_index(t).title)
            except Exception:
                ctx.problem("unknown_title_option", t, "not an index title", severity="warning")
        titles = list(dict.fromkeys(chosen))
    else:
        titles = all_titles
    titles = [t for t in titles if t not in SKIPPED_INDEXES]
    if ctx.options.limit:
        titles = titles[: ctx.options.limit]
    ctx.options.extra["scope_titles"] = titles
    return titles


def is_full_run(ctx: Context) -> bool:
    return not ctx.options.titles and not ctx.options.limit


# --------------------------------------------------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------------------------------------------------


def as_bool(ctx: Context, value, key, field, entity):
    """Bool per the design's coercion rule; non-bool values are coerced and counted."""
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().lower() in ("true", "false"):
        ctx.problem("coerced_bool", key, {"field": field, "value": value}, entity=entity, severity="warning")
        return value.strip().lower() == "true"
    if isinstance(value, int):
        ctx.problem("coerced_bool", key, {"field": field, "value": value}, entity=entity, severity="warning")
        return bool(value)
    ctx.problem("unexpected_type", key, {"field": field, "value": repr(value)[:200]}, entity=entity)
    return None


def as_text(ctx: Context, value, key, field, entity):
    if value is None or isinstance(value, str):
        return value
    ctx.problem("unexpected_type", key, {"field": field, "value": repr(value)[:200]}, entity=entity)
    return str(value)


def title_rows(ctx: Context, titles, owner_key, entity) -> list[tuple]:
    """(language, title_text, is_primary, display_mode) for a Mongo `titles` list."""
    rows = []
    if titles is None:
        return rows
    if not isinstance(titles, list):
        ctx.problem("unexpected_type", owner_key, {"field": "titles", "value": repr(titles)[:200]}, entity=entity)
        return rows
    seen = set()
    for t in titles:
        if not isinstance(t, dict) or not isinstance(t.get("text"), str) or not t.get("lang"):
            ctx.problem("bad_title", owner_key, repr(t)[:300], entity=entity)
            continue
        ctx.check_known_fields(t, TITLE_FIELDS, f"{entity}.title", owner_key)
        k = (t["lang"], t["text"])
        if k in seen:
            ctx.problem(
                "duplicate_title", owner_key, {"lang": t["lang"], "text": t["text"]}, entity=entity, severity="warning"
            )
        seen.add(k)
        presentation = t.get("presentation")
        if presentation not in (None, "both", "combined", "alone"):
            ctx.problem("unknown_title_presentation", owner_key, presentation, entity=entity)
        rows.append((t["lang"], t["text"], bool(t.get("primary", False)), presentation))
    langs_primary = Counter(r[0] for r in rows if r[2])
    for lang, n in langs_primary.items():
        if n > 1:
            ctx.problem("several_primary_titles", owner_key, {"lang": lang, "n": n}, entity=entity, severity="warning")
    return rows


def primary_title(titles, lang):
    for t in titles or []:
        if isinstance(t, dict) and t.get("primary") and t.get("lang") == lang:
            return t.get("text")
    return None


def iter_schema_nodes(raw):
    yield raw
    for c in raw.get("nodes", []) or []:
        yield from iter_schema_nodes(c)


# --------------------------------------------------------------------------------------------------------------------
# unit: vocabulary (term schemes, section names, terms, term translations)
# --------------------------------------------------------------------------------------------------------------------


def collect_term_roles(ctx: Context):
    """Names used as category titles, shared node titles, collective titles, and section names (schema JANs)."""
    category_titles, shared_titles, collective, section_names = set(), set(), set(), []
    for c in ctx.mongo.category.find({}, {"sharedTitle": 1}):
        if c.get("sharedTitle"):
            category_titles.add(c["sharedTitle"])
    seen_sn = set()
    for idx in ctx.mongo.index.find({}, {"schema": 1, "alt_structs": 1, "collective_title": 1, "title": 1}):
        if idx.get("title") in SKIPPED_INDEXES:
            continue
        if idx.get("collective_title"):
            collective.add(idx["collective_title"])
        for n in iter_schema_nodes(idx.get("schema") or {}):
            if n.get("sharedTitle"):
                shared_titles.add(n["sharedTitle"])
            if node_kind(n) == "jagged_array":
                for s in n.get("sectionNames") or []:
                    if isinstance(s, str) and s not in seen_sn:
                        seen_sn.add(s)
                        section_names.append(s)
        for struct in (idx.get("alt_structs") or {}).values():
            for n in iter_schema_nodes(struct):
                if n.get("sharedTitle"):
                    shared_titles.add(n["sharedTitle"])
    return category_titles, shared_titles, collective, section_names


def section_name_row(ctx: Context, name: str, section_name_id: int, term_names) -> tuple:
    """(section_name_id, name, name_he, is_in_client_terms) of one section name: the Hebrew exactly as heSectionNames
    gives it today (hebrew_term). Shared by the vocabulary unit and the write path (a section name a schema is the
    first to use)."""
    from sefaria.utils.hebrew import hebrew_term

    try:
        he = hebrew_term(name) or ""
    except Exception as exc:
        ctx.problem("section_name_hebrew_failed", name, str(exc), entity="section_name")
        he = ""
    return (section_name_id, name, he, name in term_names)


def load_vocabulary(ctx: Context, unit, payload) -> int:
    category_titles, shared_titles, collective, section_names = collect_term_roles(ctx)
    structural = category_titles | shared_titles | collective
    rows = 0

    terms = list(ctx.mongo.term.find({}).sort("_id", 1))  # 2,781 small documents
    term_names = set()
    schemes_seen = []
    for t in terms:
        ctx.check_known_fields(t, TERM_FIELDS, "term", t.get("name"))
        sch = t.get("scheme")
        if sch and isinstance(sch, str) and not sch.startswith(("http://", "https://")) and sch not in schemes_seen:
            schemes_seen.append(sch)
    scheme_docs = [s["name"] for s in ctx.mongo.term_scheme.find({}).sort("_id", 1)]
    scheme_names = list(dict.fromkeys(scheme_docs + schemes_seen))
    for s in schemes_seen:
        if s not in scheme_docs:
            ctx.problem(
                "term_scheme_created",
                s,
                "scheme value without a term_scheme document",
                entity="term_scheme",
                severity="info",
            )
    scheme_ids = ctx.ids.get_or_create_many("term_scheme", scheme_names)
    ctx.execute_values(
        "INSERT INTO term_scheme (term_scheme_id, name) VALUES %s ON CONFLICT (term_scheme_id) DO UPDATE "
        "SET name = EXCLUDED.name",
        [(scheme_ids[n], n) for n in scheme_names],
    )
    rows += len(scheme_names)

    # term split
    term_rows, translation_rows, term_title_rows, translation_title_rows = [], [], [], []
    by_name = {}
    for t in terms:
        name = t.get("name")
        if not isinstance(name, str):
            ctx.problem("bad_term", repr(t.get("_id")), "term without a string name", entity="term")
            continue
        if name in by_name:
            ctx.problem("duplicate_term_name", name, None, entity="term")
            continue
        by_name[name] = t
        term_names.add(name)
    section_name_set = set(section_names)
    term_section_only = 0
    for name, t in by_name.items():
        sch = t.get("scheme")
        if sch is not None and not isinstance(sch, str):
            ctx.problem("unexpected_type", name, {"field": "scheme", "value": repr(sch)}, entity="term")
            sch = None
        is_url_scheme = bool(sch) and sch.startswith(("http://", "https://"))
        if is_url_scheme:
            ctx.problem("term_scheme_url_nulled", name, sch, entity="term", severity="info")
        # TERM: shared titles (category, node, collective) and scheme members (complete-model.md section 2). A scheme
        # member that is also a section name is a TERM too (owner ruling 2026-11-27: its scheme and titles are kept;
        # 29 terms); a term used only as a section name, with no scheme, lives on as its SECTION_NAME row
        if name in structural or (sch and (not is_url_scheme or name not in section_name_set)):
            term_id = ctx.ids.get_or_create("term", name)
            # term `category` is not migrated (owner ruling); Torah Portions are found through the Parasha scheme
            term_rows.append((term_id, name, None if (not sch or is_url_scheme) else scheme_ids[sch]))
            for lang, text, prim, disp in title_rows(ctx, t.get("titles"), name, "term"):
                term_title_rows.append((term_id, lang, text, prim, disp))
            if t.get("ref") is not None and sch != "Parasha":
                ctx.problem("term_ref_not_parasha", name, t.get("ref"), entity="term", severity="warning")
        elif name in section_name_set:
            term_section_only += 1
        else:
            translation_rows.append((name,))
            # every title, in stored order (owner ruling 2026-11-27); the primary titles are among them (no mirror
            # columns, Decided 52)
            for lang, text, prim, disp in title_rows(ctx, t.get("titles"), name, "term_translation"):
                translation_title_rows.append((name, lang, text, prim, disp))
            if t.get("ref") is not None:
                ctx.problem("term_ref_dropped", name, t.get("ref"), entity="term")
    for name in sorted(structural - term_names):
        ctx.problem("missing_term", name, "used as a shared, category or collective title but no term", entity="term")

    ctx.execute_values(
        "INSERT INTO term (term_id, name, term_scheme_id) VALUES %s ON CONFLICT (term_id) DO UPDATE "
        "SET name = EXCLUDED.name, term_scheme_id = EXCLUDED.term_scheme_id",
        term_rows,
    )
    term_ids = [r[0] for r in term_rows]
    ctx.execute("DELETE FROM title WHERE term_id = ANY(%s)", (term_ids,))
    ctx.copy("title", ["term_id", "language", "title_text", "is_primary", "display_mode"], term_title_rows)
    ctx.execute("DELETE FROM title WHERE term_translation_name IS NOT NULL")
    ctx.execute("DELETE FROM term_translation")
    ctx.copy("term_translation", ["name"], translation_rows)
    ctx.copy(
        "title",
        ["term_translation_name", "language", "title_text", "is_primary", "display_mode"],
        translation_title_rows,
    )
    rows += len(term_rows) + len(term_title_rows) + len(translation_rows) + len(translation_title_rows)

    # section names: byte for byte, Hebrew exactly as heSectionNames gives it today (hebrew_term)
    sn_ids = ctx.ids.get_or_create_many("section_name", section_names)
    sn_rows = [section_name_row(ctx, s, sn_ids[s], term_names) for s in section_names]
    ctx.execute_values(
        "INSERT INTO section_name (section_name_id, name, name_he, is_in_client_terms) VALUES %s "
        "ON CONFLICT (section_name_id) DO UPDATE SET name = EXCLUDED.name, name_he = EXCLUDED.name_he, "
        "is_in_client_terms = EXCLUDED.is_in_client_terms",
        sn_rows,
    )
    rows += len(sn_rows)
    # delete rows whose source disappeared (ids not produced by this run)
    ctx.execute("DELETE FROM term WHERE NOT (term_id = ANY(%s))", (term_ids,))
    ctx.execute("DELETE FROM section_name WHERE NOT (section_name_id = ANY(%s))", ([r[0] for r in sn_rows],))
    ctx.execute("DELETE FROM term_scheme WHERE NOT (term_scheme_id = ANY(%s))", (list(scheme_ids.values()),))
    ctx.stat("terms", len(term_rows))
    ctx.stat("term_translations", len(translation_rows))
    ctx.stat("term_translation_titles", len(translation_title_rows))
    ctx.stat("section_names", len(sn_rows))
    ctx.stat("section_name_only_terms", term_section_only)
    return rows


# --------------------------------------------------------------------------------------------------------------------
# unit: categories
# --------------------------------------------------------------------------------------------------------------------


def load_categories(ctx: Context, unit, payload) -> int:
    cats = list(ctx.mongo.category.find({}).sort("_id", 1))  # ~1,300 small documents
    by_path = {}
    for c in cats:
        path = c.get("path")
        key = "/".join(path) if isinstance(path, list) else repr(path)
        ctx.check_known_fields(c, CATEGORY_FIELDS, "category", key)
        if not isinstance(path, list) or not path or not all(isinstance(p, str) for p in path):
            ctx.problem("bad_category_path", key, None, entity="category")
            continue
        if key in by_path:
            ctx.problem("duplicate_category_path", key, None, entity="category")
            continue
        by_path[key] = c
    ids = ctx.ids.get_or_create_many("category", list(by_path))
    rows, title_rows_out, owned = [], [], []
    for key, c in by_path.items():
        path = c["path"]
        parent_key = "/".join(path[:-1]) if len(path) > 1 else None
        parent_id = ids.get(parent_key) if parent_key else None
        if parent_key and parent_id is None:
            ctx.problem("category_parent_missing", key, parent_key, entity="category")
        if c.get("lastPath") != path[-1]:
            ctx.problem("category_lastpath_mismatch", key, c.get("lastPath"), entity="category", severity="warning")
        if c.get("depth") not in (None, len(path)):
            ctx.problem("category_depth_mismatch", key, c.get("depth"), entity="category", severity="warning")
        shared = c.get("sharedTitle")
        term_id = ctx.ids.get("term", shared) if shared else None
        if shared and term_id is None:
            ctx.problem("category_term_missing", key, shared, entity="category")
        if not shared and not c.get("titles"):
            ctx.problem("category_without_title", key, None, entity="category")
        if shared and c.get("titles"):
            ctx.problem("category_title_and_term", key, shared, entity="category", severity="warning")
        order = c.get("order")
        if order is not None and not isinstance(order, int):
            ctx.problem("unexpected_type", key, {"field": "order", "value": repr(order)}, entity="category")
            order = None
        rows.append(
            (
                ids[key],
                parent_id,
                term_id,
                order,
                as_bool(ctx, c.get("isPrimary"), key, "isPrimary", "category"),
                as_text(ctx, c.get("searchRoot"), key, "searchRoot", "category"),
                c.get("enDesc"),
                c.get("heDesc"),
                c.get("enShortDesc"),
                c.get("heShortDesc"),
            )
        )
        owned.append(ids[key])
        for lang, text, prim, disp in title_rows(ctx, c.get("titles"), key, "category"):
            title_rows_out.append((ids[key], lang, text, prim, disp))
    ctx.execute_values(
        """INSERT INTO category (category_id, parent_id, term_id, position, is_primary, search_root, description_en,
             description_he, short_description_en, short_description_he) VALUES %s
           ON CONFLICT (category_id) DO UPDATE SET parent_id = EXCLUDED.parent_id, term_id = EXCLUDED.term_id,
             position = EXCLUDED.position, is_primary = EXCLUDED.is_primary, search_root = EXCLUDED.search_root,
             description_en = EXCLUDED.description_en, description_he = EXCLUDED.description_he,
             short_description_en = EXCLUDED.short_description_en,
             short_description_he = EXCLUDED.short_description_he""",
        rows,
    )
    ctx.execute("DELETE FROM title WHERE category_id IS NOT NULL")
    ctx.copy("title", ["category_id", "language", "title_text", "is_primary", "display_mode"], title_rows_out)
    ctx.execute("DELETE FROM category WHERE NOT (category_id = ANY(%s))", (owned,))
    return len(rows) + len(title_rows_out)


# --------------------------------------------------------------------------------------------------------------------
# unit: works
# --------------------------------------------------------------------------------------------------------------------


def year_pair(ctx: Context, value, key, field):
    if value is None:
        return None, None
    if (
        not isinstance(value, list)
        or len(value) > 2
        or not all(isinstance(x, int) and not isinstance(x, bool) for x in value)
    ):
        ctx.problem("bad_date", key, {"field": field, "value": repr(value)[:100]}, entity="work")
        return None, None
    if not value:
        ctx.problem("empty_date", key, {"field": field}, entity="work", severity="info")
        return None, None
    return value[0], value[-1]


def work_row(ctx: Context, idx: dict, vstate: dict | None, work_id: int):
    title = idx["title"]
    ctx.check_known_fields(idx, INDEX_FIELDS, "index", title)
    cats = idx.get("categories")
    cat_key = "/".join(cats) if isinstance(cats, list) and all(isinstance(c, str) for c in cats) else None
    category_id = ctx.ids.get("category", cat_key) if cat_key else None
    if category_id is None:
        ctx.problem("work_category_missing", title, cats, entity="work")
    coll = idx.get("collective_title")
    collective_term_id = ctx.ids.get("term", coll) if coll else None
    if coll and collective_term_id is None:
        ctx.problem("collective_term_missing", title, coll, entity="work")
    dep = idx.get("dependence")
    if dep is not None:
        if not isinstance(dep, str) or dep.lower() not in DEPENDENCE_VALUES:
            ctx.problem("unknown_dependence", title, repr(dep), entity="work")
            dep = None
        elif DEPENDENCE_VALUES[dep.lower()] != dep:
            # kept as stored (owner ruling 2026-11-27): the web, mobile and Reader Next clients compare it with
            # exact case ("Commentary"), so normalising would change their behaviour for these works
            ctx.problem("dependence_case_variant_kept", title, dep, entity="work", severity="info")
    btm = idx.get("base_text_mapping")
    if btm in ("", None):
        btm = None
    elif not isinstance(btm, str):
        ctx.problem("unexpected_type", title, {"field": "base_text_mapping", "value": repr(btm)}, entity="work")
        btm = None
    elif btm not in BASE_TEXT_MAPPINGS:
        # kept as stored (owner ruling 2026-11-27); no auto-linker class has this key
        ctx.problem("unknown_base_text_mapping_kept", title, btm, entity="work", severity="warning")
    cy = year_pair(ctx, idx.get("compDate"), title, "compDate")
    py = year_pair(ctx, idx.get("pubDate"), title, "pubDate")
    era = idx.get("era")
    if era is not None and era not in ERA_VALUES:
        ctx.problem("unknown_era", title, repr(era), entity="work", severity="warning")
    # hasErrorMargin is stored as Mongo has it (owner ruling 2026-11-27, Decided 52: "the date is approximate" is
    # editorial); record where it disagrees with the rule "the composition date is a range"
    margin = as_bool(ctx, idx.get("hasErrorMargin"), title, "hasErrorMargin", "work")
    derived_margin = cy[0] is not None and cy[0] != cy[1]
    if bool(margin) != derived_margin:
        ctx.problem(
            "has_error_margin_differs_from_derivation",
            title,
            {"hasErrorMargin": idx.get("hasErrorMargin"), "compDate": idx.get("compDate")},
            entity="work",
            severity="info",
        )
    empty_dates = [f for f in ("compDate", "pubDate") if idx.get(f) == []] or None
    ded = idx.get("dedication")
    ded_en = ded_he = None
    if isinstance(ded, dict):
        ded_en, ded_he = ded.get("en"), ded.get("he")
        extra = set(ded) - {"en", "he"}
        if extra:
            ctx.problem("unknown_field", title, {"field": f"dedication.{sorted(extra)}"}, entity="index")
    elif ded is not None:
        ctx.problem("unexpected_type", title, {"field": "dedication", "value": repr(ded)[:200]}, entity="work")
    order = idx.get("order")
    cat_pos = None
    if order is not None:
        if isinstance(order, list) and order and isinstance(order[0], (int, float)) and not isinstance(order[0], bool):
            cat_pos = order[0]
            if len(order) > 2:
                ctx.problem("order_longer_than_two", title, order, entity="work", severity="warning")
        else:
            ctx.problem("unexpected_type", title, {"field": "order", "value": repr(order)}, entity="work")
    corpora = idx.get("corpora")
    corpus = None
    if corpora is not None:
        if isinstance(corpora, list) and all(isinstance(x, str) for x in corpora):
            if len(corpora) > 1:
                ctx.problem("several_corpora", title, corpora, entity="work")
            corpus = corpora[0] if corpora else None
        else:
            ctx.problem("unexpected_type", title, {"field": "corpora", "value": repr(corpora)}, entity="work")
    is_he = is_en = None
    editorial = None
    if vstate is not None:
        flags = vstate.get("flags") or {}
        is_he = as_bool(ctx, flags.get("heComplete"), title, "vstate.heComplete", "work")
        is_en = as_bool(ctx, flags.get("enComplete"), title, "vstate.enComplete", "work")
        editorial = {k: v for k, v in flags.items() if k not in VSTATE_COMPLETE_FLAGS}
        for k in editorial:
            if k not in VSTATE_EDITORIAL_FLAGS:
                ctx.problem("unknown_vstate_flag", title, k, entity="work", severity="warning")
        editorial = editorial or None
    return (
        work_id,
        title,
        category_id,
        collective_term_id,
        dep,
        btm,
        cy[0],
        cy[1],
        margin,
        py[0],
        py[1],
        as_text(ctx, era, title, "era", "work"),
        as_text(ctx, idx.get("compPlace"), title, "compPlace", "work"),
        as_text(ctx, idx.get("pubPlace"), title, "pubPlace", "work"),
        idx.get("enDesc"),
        idx.get("heDesc"),
        idx.get("enShortDesc"),
        idx.get("heShortDesc"),
        ded_en,
        ded_he,
        as_bool(ctx, idx.get("is_cited"), title, "is_cited", "work"),
        as_bool(ctx, idx.get("hidden"), title, "hidden", "work"),
        cat_pos,
        corpus,
        is_he,
        is_en,
        editorial,
        empty_dates,
    )


WORK_COLUMNS = [
    "work_id",
    "title",
    "category_id",
    "collective_term_id",
    "dependence",
    "base_text_mapping",
    "composition_year_start",
    "composition_year_end",
    "has_error_margin",
    "publication_year_start",
    "publication_year_end",
    "era",
    "composition_place_key",
    "publication_place_key",
    "description_en",
    "description_he",
    "short_description_en",
    "short_description_he",
    "dedication_en",
    "dedication_he",
    "is_cited",
    "is_hidden",
    "category_position",
    "corpus",
    "is_complete_he",
    "is_complete_en",
    "editorial_flags",
    "empty_date_fields",
]


def load_works(ctx: Context, unit, titles: list[str]) -> int:
    from psycopg2.extras import Json

    title_set = set(titles)
    # every index title gets an id (cheap), so references to works outside a subset are still stable
    all_titles = [d["title"] for d in ctx.mongo.index.find({}, {"title": 1}).sort("_id", 1)]
    ids = ctx.ids.get_or_create_many("work", [t for t in all_titles if t not in SKIPPED_INDEXES], "work")
    rows, titles_out = [], []
    vstates = {}
    for v in ctx.mongo.vstate.find({"title": {"$in": titles}}, {"title": 1, "flags": 1}):
        vstates[v["title"]] = v
    for idx in ctx.mongo.index.find({"title": {"$in": titles}}, {"alt_structs": 0}).sort("_id", 1):
        title = idx["title"]
        try:
            row = work_row(ctx, idx, vstates.get(title), ids[title])
            if title not in vstates:
                ctx.problem("vstate_missing", title, None, entity="work", severity="info")
            schema = idx.get("schema") or {}
            if schema.get("sharedTitle"):
                ctx.problem("root_node_shared_title", title, schema.get("sharedTitle"), entity="work")
            root_titles = schema.get("titles")
            if primary_title(root_titles, "en") != title:
                ctx.problem(
                    "work_title_mismatch", title, {"root_primary_en": primary_title(root_titles, "en")}, entity="work"
                )
            if schema.get("key") != title:
                ctx.problem("schema_key_mismatch", title, schema.get("key"), entity="work", severity="warning")
            row = list(row)
            row[-2] = Json(row[-2]) if row[-2] is not None else None
            rows.append(tuple(row))
            for lang, text, prim, disp in title_rows(ctx, root_titles, title, "work"):
                titles_out.append((ids[title], lang, text, prim, disp))
        except Exception as exc:  # per-work handler: record and continue with the next work
            import traceback

            ctx.problem("work_transform_failed", title, traceback.format_exc()[-2000:], entity="work")
            ctx.note_failure(f"work_transform:{title}", f"{type(exc).__name__}: {exc}", entity="work")
            ctx.log(f"work {title} failed: {exc}")
    missing = title_set - {r[1] for r in rows}
    for t in sorted(missing):
        ctx.problem("work_not_loaded", t, None, entity="work")
    cols = WORK_COLUMNS
    sets = ", ".join(f"{c} = EXCLUDED.{c}" for c in cols[1:])
    ctx.execute_values(
        f"INSERT INTO work ({', '.join(cols)}) VALUES %s ON CONFLICT (work_id) DO UPDATE SET {sets}", rows
    )
    work_ids = [r[0] for r in rows]
    ctx.execute("DELETE FROM title WHERE work_id = ANY(%s)", (work_ids,))
    ctx.copy("title", ["work_id", "language", "title_text", "is_primary", "display_mode"], titles_out)
    if is_full_run(ctx):
        stale = ctx.execute("SELECT work_id, title FROM work WHERE NOT (work_id = ANY(%s))", (work_ids,))
        for wid, t in stale:
            ctx.problem("work_deleted_in_mongo", t, wid, entity="work", severity="warning")
        ctx.execute(
            "DELETE FROM title WHERE work_id IN (SELECT work_id FROM work WHERE NOT (work_id = ANY(%s)))", (work_ids,)
        )
        ctx.execute(
            "DELETE FROM work_base_text WHERE NOT (work_id = ANY(%s)) OR NOT (base_work_id = ANY(%s))",
            (work_ids, work_ids),
        )
        ctx.execute("DELETE FROM work WHERE NOT (work_id = ANY(%s))", (work_ids,))
    return len(rows) + len(titles_out)


def load_base_texts(ctx: Context, unit, titles: list[str]) -> int:
    loaded = {r[0]: r[1] for r in ctx.execute("SELECT title, work_id FROM work")}
    rows = []
    for idx in ctx.mongo.index.find({"title": {"$in": titles}}, {"title": 1, "base_text_titles": 1}):
        title = idx["title"]
        btt = idx.get("base_text_titles")
        if btt is None:
            continue
        if not isinstance(btt, list):
            ctx.problem("unexpected_type", title, {"field": "base_text_titles", "value": repr(btt)}, entity="work")
            continue
        seen = set()
        for pos, b in enumerate(btt):
            if b in seen:
                ctx.problem("duplicate_base_text", title, b, entity="work_base_text", severity="warning")
                continue
            seen.add(b)
            base_title = b if isinstance(b, str) and ctx.ids.get("work", b) is not None else None
            if base_title is None and isinstance(b, str):
                # an alternative or underscored title (owner ruling 2026-11-27: kept as written, resolved as the
                # library resolves it, e.g. 'Shulchan_Arukh,_Orach_Chayim', 'Avot')
                try:
                    from sefaria.model import library

                    base_title = library.get_index(b).title
                    ctx.problem(
                        "base_text_title_as_written_kept",
                        title,
                        {"written": b, "work": base_title},
                        entity="work_base_text",
                        severity="info",
                    )
                except Exception:
                    base_title = None
            base_id = ctx.ids.get("work", base_title) if base_title else None
            if base_id is None:
                ctx.problem("base_text_not_an_index", title, repr(b), entity="work_base_text")
                continue
            if base_title not in loaded:
                ctx.problem("base_text_out_of_subset", title, b, entity="work_base_text", severity="info")
                continue
            rows.append((loaded[title], base_id, pos, None if b == base_title else b))
    work_ids = [loaded[t] for t in titles if t in loaded]
    ctx.execute("DELETE FROM work_base_text WHERE work_id = ANY(%s)", (work_ids,))
    return ctx.copy("work_base_text", ["work_id", "base_work_id", "position", "written_title"], rows)


# --------------------------------------------------------------------------------------------------------------------


def load(ctx: Context):
    titles = scope_titles(ctx)
    ctx.log(f"{len(titles)} works in scope")
    units = [
        ("vocabulary", None, load_vocabulary),
        ("categories", None, load_categories),
        ("works", titles, load_works),
        ("base_texts", titles, load_base_texts),
    ]
    fns = {u[0]: u[2] for u in units}
    ctx.run_units(((u[0], u[1]) for u in units), lambda c, k, p: fns[k](c, k, p), total=len(units), label="units")
    if not ctx.options.validate_only:
        ctx.reset_sequences(["term_scheme", "section_name", "term", "category", "work", "title"])


def reconcile(ctx: Context) -> list[dict]:
    m = ctx.mongo
    titles = scope_titles(ctx)
    n_idx = m.index.count_documents({"title": {"$in": titles}})
    return [
        {
            "table": "term_scheme",
            "mongo": m.term_scheme.count_documents({}),
            "pg": ctx.table_count("term_scheme"),
            "note": "Mongo term_scheme documents; PG adds scheme values that have no document (problem term_scheme_created)",
        },
        {
            "table": "term + term_translation (+ section-name-only terms)",
            "mongo": m.term.count_documents({}),
            "pg": ctx.table_count("term")
            + ctx.table_count("term_translation")
            + ctx.table_count(
                "section_name s",
                "WHERE s.is_in_client_terms AND NOT EXISTS (SELECT 1 FROM term t WHERE t.name = s.name)",
            ),
            "note": "every Mongo term is a TERM, a TERM_TRANSLATION or a SECTION_NAME",
        },
        {
            "table": "section_name",
            "mongo": None,
            "pg": ctx.table_count("section_name"),
            "note": "distinct sectionNames of schema jagged-array nodes",
        },
        {"table": "category", "mongo": m.category.count_documents({}), "pg": ctx.table_count("category"), "note": ""},
        {"table": "work", "mongo": n_idx, "pg": ctx.table_count("work"), "note": "indexes in scope (Sheet excluded)"},
        {
            "table": "title (work-owned)",
            "mongo": None,
            "pg": ctx.table_count("title", "WHERE work_id IS NOT NULL"),
            "note": "root-node titles",
        },
        {
            "table": "title (term-owned)",
            "mongo": None,
            "pg": ctx.table_count("title", "WHERE term_id IS NOT NULL"),
            "note": "",
        },
        {
            "table": "work_base_text",
            "mongo": sum(
                len(d.get("base_text_titles") or [])
                for d in m.index.find({"title": {"$in": titles}}, {"base_text_titles": 1})
            ),
            "pg": ctx.table_count("work_base_text"),
            "note": "entries naming no index are dropped and reported",
        },
    ]
