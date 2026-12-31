"""Domain 2: structures (default and alternative), nodes and their subtype tables, node levels, dictionary nodes,
lexicons, lexicon entries (with their chunks and placements), linker terms, match templates, ref-context mutations.

Units: `linker_terms`, `lexicons`, `category_match_templates`, then one unit per work (`work:<title>`), then one unit
per lexicon for its entries (`entries:<lexicon>`).

Ids are stable (id map entities `structure`, `node`, `lexicon`, `lexicon_entry`); node rows are upserted, so a rerun
does not break placements of the texts domain that point at them. Per work, the rows hanging on its nodes (titles,
subtype rows, levels, match templates, mutations) are deleted and rewritten; nodes and structures that disappeared
from Mongo are deleted.

REFERENCE_NODE rows (alt-structure ranges) need chunks: their NODE rows (kind `reference`) are written here, the
REFERENCE_NODE rows by the `refnodes` domain after `texts`.
"""

from __future__ import annotations

import re

from text_model.migration.base import Context, Json
from text_model.migration.schema_walk import (
    DICTIONARY_FIELDS,
    JAGGED_ARRAY_FIELDS,
    SCHEMA_FIELDS,
    alt_node_map_key,
    node_map_key,
    structure_map_key,
    walk_schema,
)
from text_model.migration.works import SKIPPED_INDEXES, as_bool, is_full_run, scope_titles, title_rows

DESCRIPTION = "structures, nodes, node levels, dictionary nodes, lexicons and entries, linker terms, match templates"

ALT_LEAF_FIELDS = {
    "nodeType",
    "depth",
    "wholeRef",
    "addressTypes",
    "sectionNames",
    "refs",
    "match_templates",
    "isMapReferenceable",
    "sharedTitle",
    "includeSections",
    "titles",
    "numeric_equivalent",
    "isSegmentLevelDiburHamatchil",
    "referenceableSections",
    "default",
    "startingAddress",
    "referenceable",
    "addresses",
    "skipped_addresses",
    "lengths",
    "diburHamatchilRegexes",
    "key",
}
ALT_GROUP_FIELDS = {
    "nodes",
    "nodeType",
    "titles",
    "sharedTitle",
    "match_templates",
    "numeric_equivalent",
    "referenceable",
    "key",
    "default",
}
LEXICON_FIELDS = {
    "name",
    "to_language",
    "language",
    "text_categories",
    "version_lang",
    "index_title",
    "version_title",
    "should_autocomplete",
    "source",
    "attribution",
    "source_url",
    "attribution_url",
    "needsRefsWrapping",
}
ENTRY_NOT_IN_CONTENT = {"_id", "parent_lexicon", "headword", "rid", "prev_hw", "next_hw"}
MATCH_TEMPLATE_FIELDS = {"term_slugs", "scope"}
MUTATION_FIELDS = {"op", "input_terms", "output_terms"}
ORDINAL_NODE_SHIFT = 32  # placement.ordinal = (node order in the structure << 32) + segment sequence * 1024
ORDINAL_STEP = 1024
ID_ENTITIES = ["structure", "node", "lexicon", "lexicon_entry"]
# deleted and rewritten per work on a rerun: VACUUM (ANALYZE) at the end of the run (text_model.migration)
REWRITTEN_TABLES = [
    "node",
    "structure",
    "schema_node",
    "jagged_array_node",
    "derived_jagged_array_node",
    "reference_node",
    "dictionary_node",
    "node_level",
    "title",
    "match_template",
    "lexicon_entry",
    "placement",
    "chunk",
    "chunk_edition",
    "string",
]


def truncate(ctx: Context):
    ctx.execute("UPDATE work SET default_structure_id = NULL")
    ctx.execute("DELETE FROM title WHERE node_id IS NOT NULL OR linker_term_slug IS NOT NULL")
    for table in (
        "ref_context_mutation",
        "match_template",
        "dictionary_node",
        "reference_node",
        "node_level",
        "derived_jagged_array_node",
        "jagged_array_node",
        "schema_node",
        "lexicon_entry",
    ):
        ctx.execute(f"DELETE FROM {table}")
    ctx.execute("DELETE FROM placement")
    ctx.execute("DELETE FROM chunk")
    ctx.execute("DELETE FROM node")
    ctx.execute("DELETE FROM structure")
    ctx.execute("DELETE FROM lexicon")
    ctx.execute("DELETE FROM linker_term")


def ordinal(node_order: int, seq: int) -> int:
    return (node_order << ORDINAL_NODE_SHIFT) + seq * ORDINAL_STEP


def address_type_known(at) -> bool:
    from sefaria.model import schema

    return isinstance(at, str) and isinstance(getattr(schema, f"Address{at}", None), type)


def referenceability(ctx, raw, key, entity):
    r = raw.get("referenceable")
    imr = raw.get("isMapReferenceable")
    out = None
    if r is not None:
        if r is True or r == "true":
            out = "true"
        elif r is False or r == "false":
            out = "false"
        elif r == "optional":
            out = "optional"
        else:
            ctx.problem("unknown_referenceable", key, repr(r), entity=entity)
    if imr is not None:
        b = as_bool(ctx, imr, key, "isMapReferenceable", entity)
        if b is False:
            if out not in (None, "false"):
                ctx.problem(
                    "referenceable_conflict", key, {"referenceable": r, "isMapReferenceable": imr}, entity=entity
                )
            out = "false"
    return out


def int_or_none(ctx, v, key, field, entity):
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, int):
        if isinstance(v, float) and v.is_integer():
            return int(v)
        ctx.problem("unexpected_type", key, {"field": field, "value": repr(v)}, entity=entity)
        return None
    return v


class WorkRows:
    """Rows collected for one work."""

    def __init__(self):
        self.structures = []  # (structure_id, work_id, name, kind, is_canonical, is_hidden_in_nav, position)
        self.nodes = []  # (node_id, structure_id, parent_id, position, kind, node_key, is_default, term_id,
        #                            numeric_equivalent, referenceability, is_segment_level_dibbur_hamatchil)
        self.schema_nodes = []
        self.jagged = []  # (node_id, depth, regexes, toc_zoom, index_offsets_by_depth, ref_lookup_first_work_id,
        #                  lengths)
        self.levels = []  # (node_id, level, address_type, section_name_id, is_referenceable)
        self.dictionary = []  # (node_id, lexicon_id, headword_map, first_word, last_word)
        self.titles = []  # (node_id, language, title_text, is_primary, display_mode)
        self.templates = []  # (node_id, position, match_scope, term_slugs)
        self.mutations = []  # (node_id, position, operation, input_terms, output_terms)


def node_common(
    ctx,
    rows: WorkRows,
    raw,
    key,
    node_id,
    structure_id,
    parent_id,
    position,
    kind,
    node_key,
    entity,
    linker_slugs,
    with_titles=True,
):
    shared = raw.get("sharedTitle")
    term_id = None
    if shared is not None:
        term_id = ctx.ids.get("term", shared) if isinstance(shared, str) else None
        if term_id is None:
            ctx.problem("node_term_missing", key, repr(shared), entity=entity)
    if shared and raw.get("titles"):
        ctx.problem("node_title_and_term", key, shared, entity=entity, severity="warning")
    is_default = as_bool(ctx, raw.get("default"), key, "default", entity) or False
    if with_titles:
        for lang, text, prim, disp in title_rows(ctx, raw.get("titles"), key, entity):
            rows.titles.append((node_id, lang, text, prim, disp))
    rows.nodes.append(
        (
            node_id,
            structure_id,
            parent_id,
            position,
            kind,
            node_key,
            is_default,
            term_id,
            int_or_none(ctx, raw.get("numeric_equivalent"), key, "numeric_equivalent", entity),
            referenceability(ctx, raw, key, entity),
            bool(as_bool(ctx, raw.get("isSegmentLevelDiburHamatchil"), key, "isSegmentLevelDiburHamatchil", entity)),
        )
    )
    for i, mt in enumerate(raw.get("match_templates") or []):
        if not isinstance(mt, dict):
            ctx.problem("bad_match_template", key, repr(mt)[:200], entity=entity)
            continue
        ctx.check_known_fields(mt, MATCH_TEMPLATE_FIELDS, "match_template", key)
        slugs = mt.get("term_slugs")
        scope = mt.get("scope")
        if scope not in (None, "alone", "any"):
            ctx.problem("unknown_match_scope", key, repr(scope), entity="match_template")
            continue
        if not isinstance(slugs, list) or not slugs or not all(isinstance(s, str) for s in slugs):
            ctx.problem("bad_match_template", key, repr(mt)[:200], entity="match_template")
            continue
        missing = [s for s in slugs if s not in linker_slugs]
        if missing:
            ctx.problem("match_template_unknown_linker_term", key, {"slugs": missing}, entity="match_template")
            continue
        rows.templates.append((node_id, i, scope, slugs))
    muts = raw.get("ref_resolver_context_mutations")
    if muts is not None:
        if not isinstance(muts, list):
            ctx.problem("unexpected_type", key, {"field": "ref_resolver_context_mutations"}, entity=entity)
        else:
            for i, m in enumerate(muts):
                if not isinstance(m, dict) or m.get("op") not in ("swap", "add"):
                    ctx.problem("bad_context_mutation", key, repr(m)[:200], entity="ref_context_mutation")
                    continue
                ctx.check_known_fields(m, MUTATION_FIELDS, "ref_context_mutation", key)
                rows.mutations.append(
                    (node_id, i, m["op"], list(m.get("input_terms") or []), list(m.get("output_terms") or []))
                )


def default_structure_rows(ctx, title, idx, work_id, rows: WorkRows, linker_slugs, lexicon_ids):
    sid = ctx.ids.get_or_create("structure", structure_map_key(title, None))
    excl = idx.get("exclude_structs") or []
    rows.structures.append((sid, work_id, None, "complete", True, True if "schema" in excl else None, 0))
    nodes = walk_schema(
        title, idx.get("schema") or {}, lambda code, key, detail: ctx.problem(code, key, detail, entity="node")
    )
    path_ids = ctx.ids.get_or_create_many("node", [node_map_key(title, n.path) for n in nodes])
    for n in nodes:
        key = node_map_key(title, n.path)
        nid = path_ids[key]
        parent = path_ids[node_map_key(title, n.parent_path)] if n.parent_path is not None else None
        raw = n.raw
        known = {"schema": SCHEMA_FIELDS, "jagged_array": JAGGED_ARRAY_FIELDS, "dictionary": DICTIONARY_FIELDS}[n.kind]
        ctx.check_known_fields(raw, known, f"node:{n.kind}", key)
        # the root's titles are the work's titles (works domain); the root node gets none of its own
        node_common(
            ctx,
            rows,
            raw,
            key,
            nid,
            sid,
            parent,
            n.position,
            n.kind,
            n.key if n.content_key is not None else None,
            "node",
            linker_slugs,
            with_titles=n.parent_path is not None,
        )
        if n.kind == "schema":
            rows.schema_nodes.append((nid,))
        elif n.kind == "jagged_array":
            jagged_rows(ctx, rows, raw, key, nid)
        elif n.kind == "dictionary":
            lex = raw.get("lexiconName")
            lid = lexicon_ids.get(lex)
            if lid is None:
                ctx.problem("dictionary_lexicon_missing", key, repr(lex), entity="dictionary_node")
            else:
                # headwordMap, firstWord, lastWord as Mongo has them (owner ruling 2026-11-27); the entries unit
                # checks them against the entry order (problems headword_map_differs_from_entries, ...)
                hm = raw.get("headwordMap")
                if hm is not None and not (
                    isinstance(hm, list) and all(isinstance(x, list) and len(x) == 2 for x in hm)
                ):
                    ctx.problem("unexpected_type", key, {"field": "headwordMap"}, entity="dictionary_node")
                    hm = None
                rows.dictionary.append(
                    (
                        nid,
                        lid,
                        Json(hm) if hm is not None else None,
                        as_text_field(ctx, raw.get("firstWord"), key, "firstWord"),
                        as_text_field(ctx, raw.get("lastWord"), key, "lastWord"),
                    )
                )
            if n.children:
                ctx.problem("dictionary_node_with_children", key, None, entity="node")
    return sid, nodes


def as_text_field(ctx, value, key, field):
    if value is None or isinstance(value, str):
        return value
    ctx.problem("unexpected_type", key, {"field": field, "value": repr(value)[:200]}, entity="dictionary_node")
    return None


def jagged_rows(ctx, rows: WorkRows, raw, key, nid):
    depth = raw.get("depth")
    if not isinstance(depth, int) or isinstance(depth, bool) or depth < 0:
        ctx.problem("bad_depth", key, repr(depth), entity="jagged_array_node")
        return
    regexes = raw.get("diburHamatchilRegexes")
    if regexes is not None and not (isinstance(regexes, list) and all(isinstance(r, str) for r in regexes)):
        ctx.problem(
            "unexpected_type",
            key,
            {"field": "diburHamatchilRegexes", "value": repr(regexes)[:200]},
            entity="jagged_array_node",
        )
        regexes = None
    toc_zoom = int_or_none(ctx, raw.get("toc_zoom"), key, "toc_zoom", "jagged_array_node")
    offsets = raw.get("index_offsets_by_depth")
    if offsets is not None and not isinstance(offsets, dict):
        ctx.problem(
            "unexpected_type",
            key,
            {"field": "index_offsets_by_depth", "value": repr(offsets)[:200]},
            entity="jagged_array_node",
        )
        offsets = None
    first_work = None
    cf = raw.get("checkFirst")
    if cf is not None:
        en = cf.get("en") if isinstance(cf, dict) else None
        if isinstance(cf, dict) and set(cf) - {"en", "he"}:
            ctx.problem("unknown_field", key, {"field": "checkFirst", "value": repr(cf)}, entity="jagged_array_node")
        first_work = ctx.ids.get("work", en) if en else None
        if first_work is None and en:
            try:
                from sefaria.model import library

                real = library.get_index(en).title
                first_work = ctx.ids.get("work", real)
                ctx.problem(
                    "check_first_resolved_by_alt_title",
                    key,
                    {"stored": en, "work": real},
                    entity="jagged_array_node",
                    severity="warning",
                )
            except Exception:
                ctx.problem("check_first_unresolved", key, repr(cf), entity="jagged_array_node")
        he = cf.get("he") if isinstance(cf, dict) else None
        if first_work is not None and he:
            try:
                from sefaria.model import library

                if library.get_index(he).title != library.get_index(en if ctx.ids.get("work", en) else he).title:
                    ctx.problem("check_first_he_en_differ", key, repr(cf), entity="jagged_array_node")
            except Exception:
                ctx.problem("check_first_he_unresolved", key, repr(cf), entity="jagged_array_node", severity="info")
    lengths = raw.get("lengths")
    if lengths is not None and not (
        isinstance(lengths, list) and all(isinstance(x, int) and not isinstance(x, bool) for x in lengths)
    ):
        ctx.problem(
            "unexpected_type", key, {"field": "lengths", "value": repr(lengths)[:200]}, entity="jagged_array_node"
        )
        lengths = None
    # stored as Mongo has it (owner ruling 2026-11-27); refnodes' lengths_check compares it with the placements
    rows.jagged.append((nid, depth, regexes, toc_zoom, offsets, first_work, lengths))
    ats = raw.get("addressTypes") or []
    sns = raw.get("sectionNames") or []
    rs = raw.get("referenceableSections")
    if len(ats) != depth or len(sns) != depth:
        ctx.problem(
            "depth_mismatch", key, {"depth": depth, "addressTypes": ats, "sectionNames": sns}, entity="node_level"
        )
    if rs is not None and (not isinstance(rs, list) or len(rs) != depth):
        ctx.problem(
            "referenceable_sections_length", key, {"depth": depth, "referenceableSections": rs}, entity="node_level"
        )
    for level in range(min(depth, len(ats), len(sns))):
        at, sn = ats[level], sns[level]
        if not address_type_known(at):
            ctx.problem("unknown_address_type", key, repr(at), entity="node_level")
            continue
        sn_id = ctx.ids.get("section_name", sn) if isinstance(sn, str) else None
        if sn_id is None:
            ctx.problem("section_name_missing", key, repr(sn), entity="node_level")
            continue
        is_ref = None
        if isinstance(rs, list) and level < len(rs):
            is_ref = as_bool(ctx, rs[level], key, "referenceableSections", "node_level")
        rows.levels.append((nid, level, at, sn_id, is_ref))


def alt_structure_rows(ctx, title, idx, work_id, rows: WorkRows, linker_slugs):
    """Alternative structures: groupings become `schema` nodes, ArrayMapNode leaves and their numbered children
    `reference` nodes (their REFERENCE_NODE rows are written by the refnodes domain)."""
    structs = idx.get("alt_structs") or {}
    if not isinstance(structs, dict):
        ctx.problem("unexpected_type", title, {"field": "alt_structs"}, entity="structure")
        return {}
    excl = idx.get("exclude_structs") or []
    struct_ids = {}
    for pos, (name, root) in enumerate(structs.items(), start=1):
        sid = ctx.ids.get_or_create("structure", structure_map_key(title, name))
        struct_ids[name] = sid
        rows.structures.append((sid, work_id, name, "organizational", False, True if name in excl else None, pos))
        visit_alt(ctx, title, name, root, (), None, 0, sid, rows, linker_slugs)
    for e in excl:
        if e != "schema" and e not in structs:
            ctx.problem("exclude_struct_unknown", title, e, entity="structure")
    return struct_ids


def visit_alt(ctx, title, struct_name, raw, positions, parent_id, position, sid, rows: WorkRows, linker_slugs):
    key = alt_node_map_key(title, struct_name, positions)
    nid = ctx.ids.get_or_create("node", key)
    nt = raw.get("nodeType")
    if nt == "ArrayMapNode":
        ctx.check_known_fields(raw, ALT_LEAF_FIELDS, "node:alt_leaf", key)
        node_common(ctx, rows, raw, key, nid, sid, parent_id, position, "reference", None, "alt_node", linker_slugs)
        depth = raw.get("depth")
        if depth in (1, 2):
            refs = raw.get("refs")
            if not isinstance(refs, list):
                ctx.problem("alt_refs_missing", key, repr(refs)[:200], entity="alt_node")
                return
            rs = raw.get("referenceableSections")
            child_ref = "false" if isinstance(rs, list) and rs and rs[0] is False else None
            for k, item in enumerate(refs):
                if item == "":
                    continue  # empty placeholder: no row; the next child keeps its own number
                if not isinstance(item, str):
                    ctx.problem("alt_ref_not_string", key, repr(item)[:200], entity="alt_node")
                    continue
                ckey = alt_node_map_key(title, struct_name, (*positions, k))
                cid = ctx.ids.get_or_create("node", ckey)
                rows.nodes.append((cid, sid, nid, k, "reference", None, False, None, None, child_ref, False))
        elif depth not in (0,):
            ctx.problem("alt_leaf_bad_depth", key, repr(depth), entity="alt_node")
        if raw.get("nodes"):
            ctx.problem("alt_leaf_with_children", key, None, entity="alt_node")
        return
    if nt not in (None, "AltStructNode"):
        ctx.problem("unknown_node_type", key, repr(nt), entity="alt_node")
        return
    ctx.check_known_fields(raw, ALT_GROUP_FIELDS, "node:alt_group", key)
    node_common(ctx, rows, raw, key, nid, sid, parent_id, position, "schema", None, "alt_node", linker_slugs)
    rows.schema_nodes.append((nid,))
    children = raw.get("nodes")
    if not isinstance(children, list):
        ctx.problem("alt_group_without_nodes", key, None, entity="alt_node")
        return
    for i, c in enumerate(children):
        if not isinstance(c, dict):
            ctx.problem("bad_alt_node", key, repr(c)[:200], entity="alt_node")
            continue
        visit_alt(ctx, title, struct_name, c, (*positions, i), nid, i, sid, rows, linker_slugs)


NODE_COLUMNS = [
    "node_id",
    "structure_id",
    "parent_id",
    "position",
    "kind",
    "node_key",
    "is_default",
    "term_id",
    "numeric_equivalent",
    "referenceability",
    "is_segment_level_dibbur_hamatchil",
]
STRUCTURE_COLUMNS = ["structure_id", "work_id", "name", "kind", "is_canonical", "is_hidden_in_nav", "position"]


def write_work_rows(ctx: Context, work_id, rows: WorkRows):
    sids = [s[0] for s in rows.structures]
    nids = [n[0] for n in rows.nodes]
    old_nodes = "SELECT node_id FROM node WHERE structure_id IN (SELECT structure_id FROM structure WHERE work_id = %s)"
    for table in (
        "title",
        "match_template",
        "ref_context_mutation",
        "node_level",
        "schema_node",
        "jagged_array_node",
        "dictionary_node",
        "reference_node",
        "derived_jagged_array_node",
    ):
        ctx.execute(f"DELETE FROM {table} WHERE node_id IN ({old_nodes})", (work_id,))
    ctx.execute_values(
        f"INSERT INTO structure ({', '.join(STRUCTURE_COLUMNS)}) VALUES %s ON CONFLICT (structure_id) DO UPDATE SET "
        + ", ".join(f"{c} = EXCLUDED.{c}" for c in STRUCTURE_COLUMNS[1:]),
        rows.structures,
    )
    # node keys are unique among siblings: clear keys first so a reordering cannot collide mid-statement
    ctx.execute(f"UPDATE node SET node_key = NULL WHERE node_id IN ({old_nodes})", (work_id,))
    ctx.execute_values(
        f"INSERT INTO node ({', '.join(NODE_COLUMNS)}) VALUES %s ON CONFLICT (node_id) DO UPDATE SET "
        + ", ".join(f"{c} = EXCLUDED.{c}" for c in NODE_COLUMNS[1:]),
        rows.nodes,
    )
    ctx.execute(f"DELETE FROM node WHERE node_id IN ({old_nodes}) AND NOT (node_id = ANY(%s))", (work_id, nids))
    ctx.execute("DELETE FROM structure WHERE work_id = %s AND NOT (structure_id = ANY(%s))", (work_id, sids))
    ctx.copy("schema_node", ["node_id"], rows.schema_nodes)
    ctx.copy(
        "jagged_array_node",
        [
            "node_id",
            "depth",
            "dibbur_hamatchil_regexes",
            "toc_zoom",
            "index_offsets_by_depth",
            "ref_lookup_first_work_id",
            "lengths",
        ],
        rows.jagged,
    )
    ctx.copy("node_level", ["node_id", "level", "address_type", "section_name_id", "is_referenceable"], rows.levels)
    ctx.copy("dictionary_node", ["node_id", "lexicon_id", "headword_map", "first_word", "last_word"], rows.dictionary)
    ctx.copy("title", ["node_id", "language", "title_text", "is_primary", "display_mode"], rows.titles)
    ctx.copy("match_template", ["node_id", "position", "match_scope", "term_slugs"], rows.templates)
    ctx.copy(
        "ref_context_mutation", ["node_id", "position", "operation", "input_terms", "output_terms"], rows.mutations
    )
    return (
        len(rows.structures)
        + len(rows.nodes)
        + len(rows.schema_nodes)
        + len(rows.jagged)
        + len(rows.levels)
        + len(rows.dictionary)
        + len(rows.titles)
        + len(rows.templates)
        + len(rows.mutations)
    )


def node_title_texts(ctx, raw):
    """[(language, text, is_primary)] of a Mongo schema node: its own titles, or its shared term's."""
    titles = raw.get("titles")
    shared = raw.get("sharedTitle")
    if not titles and isinstance(shared, str):
        cache = ctx.options.extra.setdefault("_term_titles", {})
        if shared not in cache:
            doc = ctx.mongo.term.find_one({"name": shared}, {"titles": 1})
            cache[shared] = (doc or {}).get("titles") or []
        titles = cache[shared]
    out = []
    for t in titles or []:
        if isinstance(t, dict) and isinstance(t.get("text"), str) and t.get("lang") in ("en", "he"):
            out.append((t["lang"], t["text"], bool(t.get("primary"))))
    return out


def check_node_titles(ctx, work_title, structure, raw, path=()):
    """Flags, without changing what is loaded: sibling nodes sharing a primary title (same ref string, so only the
    first is addressable: `sibling_title_duplicate`), and titles with leading or trailing whitespace
    (`title_surrounding_whitespace`) or a colon (`title_contains_colon`), which a ref string cannot carry faithfully."""
    key = f"{work_title}|{structure}|{'/'.join(map(str, path))}"
    seen = {}
    for pos, child in enumerate(raw.get("nodes") or []):
        if not isinstance(child, dict):
            continue
        child_path = (*path, pos)
        for lang, text, primary in node_title_texts(ctx, child):
            ckey = f"{work_title}|{structure}|{'/'.join(map(str, child_path))}"
            if primary:
                seen.setdefault((lang, text), []).append(pos)
            if text != text.strip():
                ctx.problem(
                    "title_surrounding_whitespace",
                    ckey,
                    {"lang": lang, "title": repr(text)},
                    entity="node",
                    severity="warning",
                )
            if ":" in text:
                ctx.problem(
                    "title_contains_colon", ckey, {"lang": lang, "title": repr(text)}, entity="node", severity="warning"
                )
        check_node_titles(ctx, work_title, structure, child, child_path)
    for (lang, text), positions in seen.items():
        if len(positions) > 1:
            ctx.problem(
                "sibling_title_duplicate",
                key,
                {"lang": lang, "title": text, "count": len(positions), "positions": positions},
                entity="node",
                severity="warning",
            )


def check_work_titles(ctx, title, idx):
    check_node_titles(ctx, title, "", idx.get("schema") or {})
    structs = idx.get("alt_structs")
    for name, root in structs.items() if isinstance(structs, dict) else ():
        if isinstance(root, dict):
            check_node_titles(ctx, title, name, root)


def load_work(ctx: Context, unit, title) -> int:
    work_id = ctx.ids.get("work", title)
    exists = ctx.execute("SELECT 1 FROM work WHERE work_id = %s", (work_id,)) if work_id else None
    if not exists:
        ctx.problem("work_not_loaded", title, "run the works domain first", entity="structure")
        return 0
    idx = ctx.mongo.index.find_one({"title": title})
    rows = WorkRows()
    check_work_titles(ctx, title, idx)
    linker_slugs = ctx.options.extra["linker_slugs"]
    default_sid, _nodes = default_structure_rows(
        ctx, title, idx, work_id, rows, linker_slugs, ctx.options.extra["lexicon_ids"]
    )
    struct_ids = alt_structure_rows(ctx, title, idx, work_id, rows, linker_slugs)
    n = write_work_rows(ctx, work_id, rows)
    ds = idx.get("default_struct")
    ds_id = None
    if ds is not None:
        ds_id = struct_ids.get(ds)
        if ds_id is None:
            ctx.problem("default_struct_missing", title, repr(ds), entity="work")
    ctx.execute("UPDATE work SET default_structure_id = %s WHERE work_id = %s", (ds_id, work_id))
    ctx.stat("works")
    ctx.stat("nodes", len(rows.nodes))
    return n


# --------------------------------------------------------------------------------------------------------------------
# linker terms, lexicons, category match templates
# --------------------------------------------------------------------------------------------------------------------


def load_linker_terms(ctx: Context, unit, payload) -> int:
    rows, titles = [], []
    seen = set()
    for d in ctx.mongo.non_unique_terms.find({}).sort("_id", 1):
        slug = d.get("slug")
        ctx.check_known_fields(d, {"slug", "titles"}, "linker_term", slug)
        if not isinstance(slug, str) or not slug:
            ctx.problem("bad_linker_term", repr(d.get("_id")), None, entity="linker_term")
            continue
        if slug in seen:
            ctx.problem("duplicate_linker_term", slug, None, entity="linker_term")
            continue
        seen.add(slug)
        rows.append((slug,))
        for lang, text, prim, disp in title_rows(ctx, d.get("titles"), slug, "linker_term"):
            titles.append((slug, lang, text, prim, disp))
    ctx.execute_values("INSERT INTO linker_term (slug) VALUES %s ON CONFLICT (slug) DO NOTHING", rows)
    ctx.execute("DELETE FROM title WHERE linker_term_slug IS NOT NULL")
    ctx.copy("title", ["linker_term_slug", "language", "title_text", "is_primary", "display_mode"], titles)
    # stale slugs: deleting one still used by a match template is refused by the trigger (reported as a failure)
    ctx.execute("DELETE FROM linker_term WHERE NOT (slug = ANY(%s))", (list(seen),))
    ctx.options.extra["linker_slugs"] = seen
    return len(rows) + len(titles)


def lexicon_dictionary_nodes(ctx: Context) -> dict[str, tuple[str, str]]:
    """lexicon name -> (index title, node path) of the DictionaryNode that serves it."""
    out = {}
    for idx in ctx.mongo.index.find({"schema": {"$exists": True}}, {"title": 1, "schema": 1}):
        if idx["title"] in SKIPPED_INDEXES:
            continue
        for n in walk_schema(idx["title"], idx.get("schema") or {}):
            if n.kind == "dictionary":
                lex = n.raw.get("lexiconName")
                if lex in out:
                    ctx.problem("lexicon_on_several_nodes", lex, [out[lex], (idx["title"], n.path)], entity="lexicon")
                    continue
                out[lex] = (idx["title"], n.path, n.order)
    return out


def load_lexicons(ctx: Context, unit, payload) -> int:
    loaded_works = {r[0] for r in ctx.execute("SELECT title FROM work")}
    dnodes = lexicon_dictionary_nodes(ctx)
    ctx.options.extra["lexicon_nodes"] = dnodes
    rows = []
    for d in ctx.mongo.lexicon.find({}).sort("_id", 1):
        name = d.get("name")
        ctx.check_known_fields(d, LEXICON_FIELDS, "lexicon", name)
        if not isinstance(name, str):
            ctx.problem("bad_lexicon", repr(d.get("_id")), None, entity="lexicon")
            continue
        lid = ctx.ids.get_or_create("lexicon", name)
        it = d.get("index_title")
        work_id = None
        if it is not None:
            work_id = ctx.ids.get("work", it)
            if work_id is None:
                ctx.problem("lexicon_index_missing", name, it, entity="lexicon")
            elif it not in loaded_works:
                ctx.problem("lexicon_work_out_of_subset", name, it, entity="lexicon", severity="info")
                work_id = None
        node = dnodes.get(name)
        if node and it and node[0] != it:
            ctx.problem(
                "lexicon_index_title_points_at_other_work",
                name,
                {"index_title": it, "dictionary_node_in": node[0]},
                entity="lexicon",
                severity="warning",
            )
        if it and not node:
            ctx.problem("lexicon_without_dictionary_node", name, it, entity="lexicon")
        if node and not it:
            ctx.problem("lexicon_node_without_index_title", name, node[0], entity="lexicon", severity="warning")
        meta = {k: v for k, v in d.items() if k not in ("_id", "name")}
        rows.append((lid, name, work_id, Json(meta)))
    with ctx.conn.cursor() as cur:
        import psycopg2.extras

        psycopg2.extras.execute_values(
            cur,
            "INSERT INTO lexicon (lexicon_id, name, work_id, metadata) VALUES %s ON CONFLICT (lexicon_id) DO UPDATE "
            "SET name = EXCLUDED.name, work_id = EXCLUDED.work_id, metadata = EXCLUDED.metadata",
            [(r[0], r[1], r[2], psycopg2.extras.Json(r[3].value, dumps=_dumps)) for r in rows],
        )
    ctx.options.extra["lexicon_ids"] = {r[1]: r[0] for r in rows}
    return len(rows)


def _dumps(o):
    import json

    return json.dumps(o, ensure_ascii=False, default=str)


def load_category_match_templates(ctx: Context, unit, payload) -> int:
    linker_slugs = ctx.options.extra["linker_slugs"]
    rows = []
    for c in ctx.mongo.category.find({"match_templates": {"$exists": True}}):
        key = "/".join(c.get("path") or [])
        cid = ctx.ids.get("category", key)
        if cid is None:
            ctx.problem("category_missing", key, None, entity="match_template")
            continue
        for i, mt in enumerate(c.get("match_templates") or []):
            slugs = mt.get("term_slugs") if isinstance(mt, dict) else None
            scope = mt.get("scope") if isinstance(mt, dict) else None
            if not isinstance(slugs, list) or scope not in (None, "alone", "any"):
                ctx.problem("bad_match_template", key, repr(mt)[:200], entity="match_template")
                continue
            missing = [s for s in slugs if s not in linker_slugs]
            if missing:
                ctx.problem("match_template_unknown_linker_term", key, {"slugs": missing}, entity="match_template")
                continue
            rows.append((cid, i, scope, slugs))
    ctx.execute("DELETE FROM match_template WHERE category_id IS NOT NULL")
    return ctx.copy("match_template", ["category_id", "position", "match_scope", "term_slugs"], rows)


# --------------------------------------------------------------------------------------------------------------------
# lexicon entries
# --------------------------------------------------------------------------------------------------------------------


def entry_segments(ctx, cls, doc, key) -> int | None:
    try:
        entry = cls(doc)
        strings = entry.as_strings()
    except Exception as exc:
        ctx.problem("segment_count_failed", key, f"{type(exc).__name__}: {exc}"[:500], entity="lexicon_entry")
        return None
    return len(strings)


def load_lexicon_entries(ctx: Context, unit, name) -> int:
    from sefaria.model.lexicon import LexiconEntry, LexiconEntrySubClassMapping

    lid = ctx.ids.get("lexicon", name)
    lexicon_row = ctx.execute("SELECT work_id FROM lexicon WHERE lexicon_id = %s", (lid,))
    if not lexicon_row:
        ctx.problem("lexicon_not_loaded", name, None, entity="lexicon_entry")
        return 0
    node = ctx.options.extra["lexicon_nodes"].get(name)
    node_id = structure_id = work_id = None
    node_order = 0
    if node is not None:
        work_title, path, node_order = node
        node_id = ctx.ids.get("node", node_map_key(work_title, path))
        st = ctx.execute("SELECT structure_id FROM node WHERE node_id = %s", (node_id,)) if node_id else None
        if not st:
            node_id = None
            ctx.problem("dictionary_node_not_loaded", name, work_title, entity="lexicon_entry", severity="info")
        else:
            structure_id = st[0][0]
        work_id = ctx.ids.get("work", work_title)
    cls = LexiconEntrySubClassMapping.lexicon_class_map.get(name)
    if cls is None and node_id is not None:
        ctx.problem("no_renderer_class", name, "segments counted with the base LexiconEntry", entity="lexicon_entry")
    cls = cls or LexiconEntry

    # existing chunks by address, reused so a rerun keeps chunk ids
    old = {}
    if node_id is not None:
        for addr, chunk_id in ctx.execute(
            "SELECT address_numbers, chunk_id FROM placement WHERE node_id = %s", (node_id,)
        ):
            old[tuple(addr)] = chunk_id
    ctx.execute("DELETE FROM lexicon_entry WHERE lexicon_id = %s", (lid,))
    if node_id is not None:
        ctx.execute("DELETE FROM placement WHERE node_id = %s", (node_id,))

    docs = ctx.mongo.lexicon_entry.find({"parent_lexicon": name}).sort([("rid", 1), ("_id", 1)])
    entries, placements, new_chunks = [], [], []
    seen_hw = set()
    position = 0
    seq = 0
    last_rid = None
    for d in docs:
        hw = d.get("headword")
        ekey = f"{name}|{d['_id']}"
        if not isinstance(hw, str):
            ctx.problem("entry_without_headword", ekey, repr(hw), entity="lexicon_entry")
            continue
        eid = ctx.ids.get_or_create("lexicon_entry", ekey)
        content = {k: v for k, v in d.items() if k not in ENTRY_NOT_IN_CONTENT}
        if not hw.strip():
            # kept (word lookup may still reach it by id) but it cannot be a ref target
            ctx.problem("entry_with_empty_headword", ekey, repr(hw), entity="lexicon_entry", severity="warning")
            entries.append((eid, lid, hw, None, None, None, Json(content)))
            continue
        if node_id is None:
            entries.append((eid, lid, hw, None, None, None, Json(content)))
            continue
        rid = d.get("rid")
        if rid is None:
            ctx.problem("entry_without_rid", hw, "placed after the rid-ordered entries", entity="lexicon_entry")
        elif last_rid is not None and rid == last_rid:
            ctx.problem("duplicate_rid", hw, rid, entity="lexicon_entry")
        last_rid = rid
        if hw in seen_hw:
            ctx.problem("duplicate_headword", hw, "entry kept without a chunk", entity="lexicon_entry")
            entries.append((eid, lid, hw, None, None, None, Json(content)))
            continue
        if re.search(r"[0-9.]", hw):  # the dictionary ref regex: headword = \S[^0-9.]*
            ctx.problem(
                "headword_not_ref_safe",
                hw,
                "digits or '.' do not parse in a dictionary ref",
                entity="lexicon_entry",
                severity="warning",
            )
        seen_hw.add(hw)
        n = entry_segments(ctx, cls, d, hw)
        if n is None:
            n = 1
        if n == 0:
            ctx.problem("entry_renders_no_segments", hw, None, entity="lexicon_entry")
            entries.append((eid, lid, hw, None, None, None, Json(content)))
            continue
        position += 1
        first = None
        for s in range(1, n + 1):
            seq += 1
            addr = (position, s)
            cid = old.pop(addr, None)
            if cid is None:
                cid = ("new", len(new_chunks))
                new_chunks.append(cid)
            placements.append([cid, structure_id, node_id, [position, s], ordinal(node_order + 1, seq)])
            if s == 1:
                first = cid
        entries.append([eid, lid, hw, first, hw, n, Json(content)])
        if n > 1:
            ctx.stat("multi_segment_entries")
    new_ids = ctx.ids.allocate("chunk", len(new_chunks))
    mapping = dict(zip(new_chunks, new_ids))

    def real(c):
        return mapping[c] if isinstance(c, tuple) else c

    chunk_rows = [(i, work_id) for i in new_ids]
    ctx.copy("chunk", ["chunk_id", "work_id"], chunk_rows)
    ctx.copy(
        "placement",
        ["chunk_id", "structure_id", "node_id", "address_numbers", "ordinal"],
        ((real(p[0]), p[1], p[2], p[3], p[4]) for p in placements),
    )
    ctx.copy(
        "lexicon_entry",
        ["lexicon_entry_id", "lexicon_id", "headword", "first_chunk_id", "ref_headword", "segment_count", "content"],
        ((e[0], e[1], e[2], real(e[3]) if e[3] is not None else None, e[4], e[5], e[6]) for e in entries),
    )
    if old:
        ctx.execute("DELETE FROM chunk WHERE chunk_id = ANY(%s)", (list(old.values()),))
    if node_id is not None:
        check_dictionary_words(ctx, name, node_id, [e[2] for e in entries if e[3] is not None])
    ctx.stat("lexicon_entries", len(entries))
    ctx.stat("lexicon_chunks", len(placements))
    return len(entries) + len(placements) + len(chunk_rows)


def _strip_marks(text: str) -> str:
    import unicodedata

    return "".join(ch for ch in unicodedata.normalize("NFD", text) if not unicodedata.combining(ch))


def derive_headword_map(headwords: list[str], letters: list[str], prefix: str) -> list[list[str]]:
    """The headword map as far as it follows from the entries in position order: per letter (in the stored map's
    letter order), the entry whose headword is the bare letter, else the first entry from the previous letter's
    entry on whose headword starts with the letter (niqqud ignored). It matches the stored map of 5 of the 9
    lexicons; see docs/text-data-model/complete-model.md, Decided 51."""
    out, start = [], 0
    for letter in letters:
        if letter in headwords:
            found = headwords.index(letter)
        else:
            bare = _strip_marks(letter)
            found = next((i for i in range(start, len(headwords)) if _strip_marks(headwords[i]).startswith(bare)), None)
        out.append([letter, f"{prefix}{headwords[found]}" if found is not None else None])
        start = found if found is not None else start
    return out


def check_dictionary_words(ctx: Context, lexicon: str, node_id: int, headwords: list[str]):
    """Stored and checked (owner ruling 2026-11-27): firstWord, lastWord and headwordMap are kept as Mongo has them;
    an info problem records each that the entry order does not give."""
    stored = ctx.execute(
        "SELECT headword_map, first_word, last_word FROM dictionary_node WHERE node_id = %s", (node_id,)
    )
    if not stored:
        return
    headword_map, first_word, last_word = stored[0]
    if isinstance(headword_map, str):
        import json

        headword_map = json.loads(headword_map)
    for field, value, derived in (
        ("firstWord", first_word, headwords[0] if headwords else None),
        ("lastWord", last_word, headwords[-1] if headwords else None),
    ):
        if value != derived:
            ctx.problem(
                f"{'first' if field == 'firstWord' else 'last'}_word_differs_from_entries",
                lexicon,
                {"stored": value, "derived": derived},
                entity="dictionary_node",
                severity="info",
            )
    if headword_map:
        prefix = headword_map[0][1].rsplit(", ", 1)[0] + ", "
        derived = derive_headword_map(headwords, [letter for letter, _ in headword_map], prefix)
        differing = [{"letter": s[0], "stored": s[1], "derived": d[1]} for s, d in zip(headword_map, derived) if s != d]
        if differing:
            ctx.problem(
                "headword_map_differs_from_entries",
                lexicon,
                {"letters": len(headword_map), "differing": differing},
                entity="dictionary_node",
                severity="info",
            )


# --------------------------------------------------------------------------------------------------------------------


def load(ctx: Context):
    titles = scope_titles(ctx)
    ctx.options.extra.setdefault("linker_slugs", None)

    def ensure_globals():
        if ctx.options.extra.get("linker_slugs") is None:
            ctx.options.extra["linker_slugs"] = {r[0] for r in ctx.execute("SELECT slug FROM linker_term")}
        if ctx.options.extra.get("lexicon_ids") is None:
            ctx.options.extra["lexicon_ids"] = dict(ctx.execute("SELECT name, lexicon_id FROM lexicon"))
        if ctx.options.extra.get("lexicon_nodes") is None:
            ctx.options.extra["lexicon_nodes"] = lexicon_dictionary_nodes(ctx)
        ctx.conn.rollback()

    globals_units = [
        ("linker_terms", load_linker_terms),
        ("lexicons", load_lexicons),
        ("category_match_templates", load_category_match_templates),
    ]
    fns = dict(globals_units)
    ctx.run_units(((k, None) for k, _ in globals_units), lambda c, k, p: fns[k](c, k, p), total=3, label="global units")
    ensure_globals()
    ctx.run_units(((f"work:{t}", t) for t in titles), load_work, total=len(titles), label="works")
    lexicons = [r[0] for r in ctx.execute("SELECT name FROM lexicon ORDER BY lexicon_id")]
    ctx.conn.rollback()
    if not is_full_run(ctx):
        wanted = set(titles)
        lexicons = [lx for lx in lexicons if (ctx.options.extra["lexicon_nodes"].get(lx) or (None,))[0] in wanted]
    ctx.run_units(
        ((f"entries:{lx}", lx) for lx in lexicons), load_lexicon_entries, total=len(lexicons), label="lexicons"
    )
    if not ctx.options.validate_only:
        ctx.reset_sequences(
            ["structure", "node", "lexicon", "lexicon_entry", "chunk", "placement", "title", "match_template"]
        )


def reconcile(ctx: Context) -> list[dict]:
    m = ctx.mongo
    titles = scope_titles(ctx)
    n_alt = 0
    n_leaf = 0
    n_children = 0
    n_schema_nodes = 0
    for idx in m.index.find({"title": {"$in": titles}}, {"schema": 1, "alt_structs": 1}):
        n_schema_nodes += len(walk_schema("x", idx.get("schema") or {}))
        for root in (idx.get("alt_structs") or {}).values():
            n_alt += 1
            stack = [root]
            while stack:
                x = stack.pop()
                if x.get("nodeType") == "ArrayMapNode":
                    n_leaf += 1
                    if x.get("depth") in (1, 2):
                        n_children += sum(1 for r in x.get("refs") or [] if r != "")
                else:
                    stack.extend(x.get("nodes") or [])
    lex_names = [
        r[0]
        for r in ctx.execute(
            "SELECT substr(unit, 9) FROM text_model_migration.checkpoint WHERE domain = 'structures' "
            "AND unit LIKE 'entries:%%' AND status = 'done'"
        )
    ]
    ctx.conn.rollback()
    return [
        {
            "table": "structure (default)",
            "mongo": len(titles),
            "pg": ctx.table_count("structure", "WHERE is_canonical"),
        },
        {
            "table": "structure (alternative)",
            "mongo": n_alt,
            "pg": ctx.table_count("structure", "WHERE NOT is_canonical"),
        },
        {
            "table": "node (default structures)",
            "mongo": n_schema_nodes,
            "pg": ctx.table_count(
                "node", "WHERE structure_id IN (SELECT structure_id FROM structure WHERE is_canonical)"
            ),
        },
        {
            "table": "node kind reference (alt leaves + their numbered children)",
            "mongo": n_leaf + n_children,
            "pg": ctx.table_count("node", "WHERE kind = 'reference'"),
            "note": "77 empty-string items are not rows",
        },
        {"table": "jagged_array_node", "mongo": None, "pg": ctx.table_count("jagged_array_node")},
        {"table": "node_level", "mongo": None, "pg": ctx.table_count("node_level")},
        {"table": "dictionary_node", "mongo": None, "pg": ctx.table_count("dictionary_node")},
        {"table": "linker_term", "mongo": m.non_unique_terms.count_documents({}), "pg": ctx.table_count("linker_term")},
        {"table": "lexicon", "mongo": m.lexicon.count_documents({}), "pg": ctx.table_count("lexicon")},
        {
            "table": "lexicon_entry",
            "mongo": m.lexicon_entry.count_documents({"parent_lexicon": {"$in": lex_names}}),
            "pg": ctx.table_count("lexicon_entry"),
            "note": "entries of the lexicons in scope",
        },
        {
            "table": "lexicon_entry with a chunk",
            "mongo": None,
            "pg": ctx.table_count("lexicon_entry", "WHERE first_chunk_id IS NOT NULL"),
        },
        {
            "table": "dictionary chunks (= sum of segment_count)",
            "mongo": (ctx.execute("SELECT coalesce(sum(segment_count),0) FROM lexicon_entry") or [[0]])[0][0],
            "pg": ctx.table_count("placement", "WHERE node_id IN (SELECT node_id FROM dictionary_node)"),
        },
        {"table": "match_template", "mongo": None, "pg": ctx.table_count("match_template")},
        {"table": "ref_context_mutation", "mongo": None, "pg": ctx.table_count("ref_context_mutation")},
    ]
