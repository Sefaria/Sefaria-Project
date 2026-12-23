"""Domain 3: editions, edition_work, chunks, placements (default structure), chunk_edition, strings with their inline
markup (through `text_model.markup`).

Units:
* `editions`: every version's metadata (no text) streamed once; versions grouped into editions by the edition review
  CSV (read at run time, `--edition-review-csv`); `edition` upserted, `edition_work` rewritten for the works in scope;
  `lexicon.edition_id` set.
* `dh_pairs`: for every version of a work with a segment-level dibbur hamatchil node, the (close, separator) pair of
  each candidate string is counted (`text_model_migration.edition_dh_pair`); each edition gets its dominant pair
  (`edition.dibbur_hamatchil_close` / `_separator`, null when it is the library default "." and " "); a work whose own
  dominant pair differs from its edition's gets it as an override on `edition_work` (owner ruling 2026-11-26: the form
  is per book inside an edition).
* `work:<title>`: one per work: all versions of the work read from Mongo, the union of their non-empty segment
  addresses becomes the chunks (placed under the jagged-array nodes of the default structure with displayed
  addresses and ordinals), one STRING per version per segment, parsed into plain text and markup rows.

Chunk ids are reused on a rerun (by node and address), top-level string ids too (by chunk and edition); footnote
body strings get new ids. Orphan versions (title not an index) are not migrated (owner ruling) and are reported.
"""

from __future__ import annotations

import csv
import os
import time
from collections import Counter, defaultdict

from text_model.migration.base import SIDE_SCHEMA, Context
from text_model.migration.dh_candidates import (
    candidate_titles,
    dash_pair,
    dash_titles,
    dh_rules,
    load_candidate_indexes,
)
from text_model.migration.editions import (
    OVERRIDE_COLUMNS,
    REVIEWED_GROUPS_FILE,
    apply_owner_value_rules,
    edition_values,
    group_versions,
    read_decisions_csv,
    read_reviewed_groups,
)
from text_model.migration.refs import SECTION_STRING_PAD
from text_model.migration.schema_walk import node_map_key, structure_map_key, walk_schema
from text_model.migration.strings import MARKUP_AVAILABLE, EditionRules, StringBatch, delete_strings
from text_model.migration.structures import ordinal
from text_model.migration.works import SKIPPED_INDEXES, as_bool, is_full_run, scope_titles

DESCRIPTION = "editions, edition_work, chunks, placements, chunk_edition, strings and inline markup"
VERSION_FIELDS = {
    "title",
    "versionTitle",
    "language",
    "actualLanguage",
    "languageFamilyName",
    "direction",
    "isSource",
    "isPrimary",
    "license",
    "status",
    "versionSource",
    "versionTitleInHebrew",
    "versionNotes",
    "versionNotesInHebrew",
    "digitizedBySefaria",
    "priority",
    "shortVersionTitle",
    "shortVersionTitleInHebrew",
    "purchaseInformationImage",
    "purchaseInformationURL",
    "heversionSource",
    "hasManuallyWrappedRefs",
    "method",
    "chapter",
    # known and deliberately not migrated (complete-model.md section 4.1)
    "formatAsPoetry",
    "versionUrl",
    "extendedNotes",
    "extendedNotesHebrew",
}
EDITION_COLUMNS = [
    "edition_id",
    "edition_key",
    "title",
    "language",
    "direction",
    "language_family_name",
    *OVERRIDE_COLUMNS,
]
EDITION_WORK_COLUMNS = [
    "edition_id",
    "work_id",
    "public_id",
    "is_primary_edition",
    "priority",
    "is_locked",
    "is_original_language",
    "creation_method",
    "has_manual_citation_links",
    *OVERRIDE_COLUMNS,
]


def truncate(ctx: Context):
    for table in ("string_marker", "string_footnote", "string_style", "chunk_edition", "string"):
        ctx.execute(f"DELETE FROM {table}")
    ctx.execute(f"DELETE FROM {SIDE_SCHEMA}.edition_dh_pair")
    ctx.execute("UPDATE lexicon SET edition_id = NULL")
    ctx.execute("DELETE FROM edition_work")
    ctx.execute("DELETE FROM edition")
    ctx.execute("DELETE FROM placement WHERE node_id IN (SELECT node_id FROM jagged_array_node)")
    ctx.execute("DELETE FROM chunk c WHERE NOT EXISTS (SELECT 1 FROM placement p WHERE p.chunk_id = c.chunk_id)")


def write_override_report(ctx: Context, override_rows: list, owner_changes: list):
    """reports/edition_overrides.csv and .md: every per-book override (edition, work, field, edition value, work
    value), and the owner-approved value changes. Written for review; not read by the loader."""
    from text_model.migration.report import DEFAULT_REPORT_DIR

    report_dir = ctx.options.report_dir
    if report_dir == "-" or ctx.options.validate_only:
        return
    report_dir = report_dir or DEFAULT_REPORT_DIR
    os.makedirs(report_dir, exist_ok=True)
    with open(os.path.join(report_dir, "edition_overrides.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["edition", "work", "field", "edition_value", "work_value"])
        for row in sorted(override_rows, key=lambda r: (r[0], r[1], r[2])):
            w.writerow(["" if x is None else x for x in row])
    by_field = Counter(r[2] for r in override_rows)
    by_edition = Counter(r[0] for r in override_rows)
    explicit_none = Counter(r[2] for r in override_rows if r[4] == "")
    lines = [
        "# Edition overrides",
        "",
        f"Generated {time.strftime('%Y-%m-%d %H:%M:%S')} by the `texts` loader (editions unit). Every value a book "
        "holds that differs from its edition's value (EDITION_WORK override columns; NULL = inherit the edition's). "
        "`''` is an explicit \"no value\" (the book has none although the edition has one). Full list: "
        "[`edition_overrides.csv`](edition_overrides.csv) (edition key, work, field, edition value, work value).",
        "",
        f"{len(override_rows):,} overrides on {len(by_edition):,} editions.",
        "",
        "| Field | Overrides | of which explicit no value |",
        "|---|---:|---:|",
    ]
    for f_, n in by_field.most_common():
        lines.append(f"| `{f_}` | {n:,} | {explicit_none[f_]:,} |")
    lines += ["", "Editions with the most overrides:", "", "| Edition | Overrides |", "|---|---:|"]
    for k, n in by_edition.most_common(25):
        lines.append(f"| {k.replace('|', ' / ')} | {n:,} |")
    lines += [
        "",
        "## Owner-approved value changes",
        "",
        "Values deliberately changed by a named rule in `text_model/migration/editions.py` (owner ruling of "
        "2026-11-26).",
        "",
        "| Work | Version | Field | Old | New | Rule |",
        "|---|---|---|---|---|---|",
    ]
    for t, vt, field, old, new, rule in owner_changes:
        lines.append(f"| {t} | {vt} | {field} | {old} | {new} | `{rule}` |")
    with open(os.path.join(report_dir, "edition_overrides.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


# --------------------------------------------------------------------------------------------------------------------
# edition identity (rules in text_model/migration/editions.py)
# --------------------------------------------------------------------------------------------------------------------


def version_meta_checks(ctx: Context, v: dict):
    key = f"{v.get('title')}|{v.get('versionTitle')}|{v.get('language')}"
    ctx.check_known_fields(v, VERSION_FIELDS, "version", key)
    lang = v.get("language")
    if lang not in ("he", "en"):
        ctx.problem("bad_language_bucket", key, repr(lang), entity="version")
    d = v.get("direction")
    if lang in ("he", "en") and d in ("rtl", "ltr") and (lang == "he") != (d == "rtl"):
        ctx.problem(
            "language_bucket_differs_from_direction",
            key,
            {"language": lang, "direction": d},
            entity="version",
            severity="warning",
        )
    if not v.get("actualLanguage"):
        ctx.problem("version_without_actual_language", key, None, entity="version")
    status = v.get("status")
    if status not in (None, "locked"):
        ctx.problem("unknown_version_status", key, repr(status), entity="version")
    return key


def load_editions(ctx: Context, unit, titles) -> int:
    from sefaria.constants import model as sefaria_constants

    index_docs = {d["title"]: d for d in ctx.mongo.index.find({}, {"title": 1, "categories": 1, "collective_title": 1})}
    index_titles = set(index_docs) - SKIPPED_INDEXES
    versions = []
    owner_changes = []
    for v in ctx.mongo.texts.find({}, {"chapter": 0}).sort("_id", 1):
        key = version_meta_checks(ctx, v)
        if not isinstance(v.get("versionTitle"), str) or not v["versionTitle"]:
            ctx.problem("version_without_title", key, None, entity="version")
            continue
        if v.get("title") not in index_titles:
            ctx.problem(
                "orphan_version", key, "title is not an index: not migrated", entity="version", severity="warning"
            )
            continue
        for field, old, new, rule in apply_owner_value_rules(v):
            owner_changes.append((v["title"], v["versionTitle"], field, old, new, rule))
            ctx.problem(
                "owner_rule_value_changed",
                key,
                {"rule": rule, "field": field, "old": old, "new": new},
                entity="version",
                severity="info",
            )
        versions.append(v)
    reviewed = read_reviewed_groups()
    if reviewed is None:
        ctx.problem("edition_reviewed_groups_missing", REVIEWED_GROUPS_FILE, None, entity="edition")
    decisions = read_decisions_csv(ctx.options.extra.get("edition_decisions_csv"))
    editions = group_versions(
        versions,
        index_docs,
        reviewed,
        decisions,
        lambda code, k, d, sev: ctx.problem(code, k, d, entity="edition", severity=sev),
    )
    final = []
    for e in editions:
        seen_work = {}
        for v in e["versions"]:
            if v["title"] in seen_work:
                # one version per work in an edition: the later one becomes its own edition
                ctx.problem("two_versions_one_edition_one_work", e["key"], str(v["_id"]), entity="edition_work")
                final.append({**e, "key": f"{e['key']}|version={v['_id']}", "versions": [v]})
            else:
                seen_work[v["title"]] = v
        e["versions"] = list(seen_work.values())
        final.append(e)
    ids = ctx.ids.get_or_create_many("edition", [e["key"] for e in final])
    rows = []
    override_rows = []
    for e in final:
        vs = e["versions"]
        values, overrides = edition_values(vs)
        e["overrides"] = overrides
        directions = {v.get("direction") for v in vs}
        if len(directions) > 1:
            ctx.problem("edition_direction_varies", e["key"], sorted(map(str, directions)), entity="edition")
        direction = vs[0].get("direction")
        if direction not in ("rtl", "ltr"):
            ctx.problem("bad_direction", e["key"], repr(direction), entity="edition")
            direction = None
        lf = {v.get("languageFamilyName") for v in vs}
        derived = sefaria_constants.LANGUAGE_CODES.get(e["language"]) or sefaria_constants.LANGUAGE_CODES.get(
            vs[0].get("language")
        )
        lf_value = None
        if len(lf) > 1:
            ctx.problem("edition_language_family_varies", e["key"], sorted(map(str, lf)), entity="edition")
        stored = next(iter(lf))
        if stored is not None and stored != derived:
            lf_value = stored  # NULL = derived; stored only where Mongo disagrees with the derivation
            ctx.problem(
                "language_family_not_derivable",
                e["key"],
                {"stored": stored, "derived": derived},
                entity="edition",
                severity="info",
            )
        rows.append(
            (
                ids[e["key"]],
                e["key"],
                e["title"],
                e["language"],
                direction,
                lf_value,
                *[values.get(c) for c in OVERRIDE_COLUMNS],
            )
        )
        if len(vs) > 1 and e.get("basis") not in ("single_work",):
            ctx.stat(f"edition_basis:{e.get('basis')}")
        for v in vs:
            for col, val in overrides.get(str(v["_id"]), {}).items():
                override_rows.append((e["key"], v["title"], col, values.get(col), val))
    sets = ", ".join(f"{c} = EXCLUDED.{c}" for c in EDITION_COLUMNS[1:])
    ctx.execute_values(
        f"INSERT INTO edition ({', '.join(EDITION_COLUMNS)}) VALUES %s ON CONFLICT (edition_id) DO UPDATE SET {sets}",
        rows,
    )
    write_override_report(ctx, override_rows, owner_changes)
    ctx.stat("edition_overrides", len(override_rows))
    ctx.stat("owner_rule_changes", len(owner_changes))

    # edition_work for works in scope
    in_scope = set(titles)
    work_ids = {t: ctx.ids.get("work", t) for t in in_scope}
    ew_rows = []
    primaries = Counter()
    for e in final:
        eid = ids[e["key"]]
        for v in e["versions"]:
            t = v["title"]
            if t not in in_scope:
                continue
            key = f"{t}|{v['versionTitle']}|{v.get('language')}"
            prio = v.get("priority")
            if prio is not None and (isinstance(prio, bool) or not isinstance(prio, (int, float))):
                try:
                    prio = float(prio)
                    ctx.problem(
                        "coerced_priority", key, repr(v.get("priority")), entity="edition_work", severity="warning"
                    )
                except (TypeError, ValueError):
                    ctx.problem(
                        "unexpected_type", key, {"field": "priority", "value": repr(prio)}, entity="edition_work"
                    )
                    prio = None
            is_primary = bool(as_bool(ctx, v.get("isPrimary"), key, "isPrimary", "edition_work"))
            if is_primary:
                primaries[t] += 1
            ov = e["overrides"].get(str(v["_id"]), {})
            ew_rows.append(
                (
                    eid,
                    work_ids[t],
                    str(v["_id"]),
                    is_primary,
                    prio,
                    v.get("status") == "locked",
                    as_bool(ctx, v.get("isSource"), key, "isSource", "edition_work"),
                    v.get("method"),
                    as_bool(ctx, v.get("hasManuallyWrappedRefs"), key, "hasManuallyWrappedRefs", "edition_work"),
                    *[ov.get(c) for c in OVERRIDE_COLUMNS],
                )
            )
    with_versions = Counter(r[1] for r in ew_rows)
    for t in titles:
        if not with_versions[work_ids[t]]:
            ctx.problem("work_without_versions", t, None, entity="edition_work", severity="info")
        elif primaries[t] == 0:
            ctx.problem("work_without_primary_edition", t, None, entity="edition_work", severity="warning")
    wids = [w for w in work_ids.values() if w is not None]
    ctx.execute("DELETE FROM edition_work WHERE work_id = ANY(%s)", (wids,))
    ctx.copy("edition_work", EDITION_WORK_COLUMNS, ew_rows)
    if is_full_run(ctx):
        ctx.execute("DELETE FROM edition WHERE NOT (edition_id = ANY(%s))", ([r[0] for r in rows],))
    # lexicon.edition_id: the edition the entries are served under (version_title, version_lang)
    n_lex = 0
    for lid, meta in ctx.execute("SELECT lexicon_id, metadata FROM lexicon"):
        vt, vl = (meta or {}).get("version_title"), (meta or {}).get("version_lang")
        if not vt:
            continue
        found = ctx.execute(
            "SELECT edition_id FROM edition WHERE title = %s ORDER BY (language = %s) DESC, edition_id LIMIT 1",
            (vt, vl),
        )
        if found:
            eid = found[0][0]
        else:
            k = f"lexicon|{vt}|{vl}"
            eid = ctx.ids.get_or_create("edition", k)
            ctx.execute(
                "INSERT INTO edition (edition_id, edition_key, title, language, direction) VALUES (%s, %s, %s, %s, %s) "
                "ON CONFLICT (edition_id) DO UPDATE SET title = EXCLUDED.title",
                (eid, k, vt, vl or "en", "rtl" if vl == "he" else "ltr"),
            )
            ctx.problem(
                "lexicon_edition_created", vt, {"lexicon_id": lid, "language": vl}, entity="lexicon", severity="info"
            )
        ctx.execute("UPDATE lexicon SET edition_id = %s WHERE lexicon_id = %s", (eid, lid))
        n_lex += 1
    ctx.stat("editions", len(rows))
    ctx.stat("edition_work", len(ew_rows))
    ctx.options.extra["edition_rules"] = None
    return len(rows) + len(ew_rows) + n_lex


# --------------------------------------------------------------------------------------------------------------------
# dibbur hamatchil pairs per edition
# --------------------------------------------------------------------------------------------------------------------


def dh_nodes(schema_nodes):
    return [
        n
        for n in schema_nodes
        if n.kind == "jagged_array" and n.raw.get("isSegmentLevelDiburHamatchil") in (True, "true", "True")
    ]


def content_at(chapter, path):
    x = chapter
    for k in path:
        if not isinstance(x, dict):
            return None
        x = x.get(k)
        if x is None:
            return None
    return x


def iter_strings(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, list):
        for y in x:
            yield from iter_strings(y)


def load_dh_pairs(ctx: Context, unit, payload) -> int:
    from text_model.markup import dh_pair

    editions = dict(ctx.execute("SELECT public_id, edition_id FROM edition_work"))
    ctx.execute(f"DELETE FROM {SIDE_SCHEMA}.edition_dh_pair")
    rows = []
    n_candidates = 0
    for idx in ctx.mongo.index.find({}, {"title": 1, "schema": 1}):
        if idx["title"] in SKIPPED_INDEXES:
            continue
        schema_nodes = walk_schema(idx["title"], idx.get("schema") or {})
        nodes = dh_nodes(schema_nodes)
        is_dash = idx["title"] in (ctx.options.extra.get("dh_dash_titles") or set())
        if not nodes and (idx["title"] in (ctx.options.extra.get("dh_candidate_titles") or set()) or is_dash):
            nodes = [n for n in schema_nodes if n.kind == "jagged_array"]  # widened or dash candidate index
        if not nodes:
            continue
        paths = [n.content_path for n in nodes if n.duplicate_of is None]
        proj = (
            {"chapter": 1} if any(len(p) == 0 for p in paths) else {f"chapter.{p[0]}": 1 for p in paths}
        )  # top-level keys: nested paths collide
        proj["_id"] = 1
        for v in ctx.mongo.texts.find({"title": idx["title"]}, proj):
            pid = str(v["_id"])
            if pid not in editions:
                continue
            counts = Counter()
            for p in paths:
                for s in iter_strings(content_at(v.get("chapter"), p)):
                    if not s.strip():
                        continue
                    n_candidates += 1
                    pair = dh_pair(s)
                    if pair is None and is_dash:
                        pair = dash_pair(s)  # bucket D: the dash form competes for the edition's pair
                    if pair is not None:
                        counts[pair] += 1
            for (close, sep), n in counts.items():
                rows.append((pid, editions[pid], close, sep, n))
    ctx.copy(f"{SIDE_SCHEMA}.edition_dh_pair", ["public_id", "edition_id", "dh_close", "dh_separator", "n"], rows)
    # dominant pair per edition (ties: lexicographic), null when it is the library default
    from text_model.markup.constants import DEFAULT_DH_CLOSE, DEFAULT_DH_SEPARATOR

    ctx.execute("UPDATE edition SET dibbur_hamatchil_close = NULL, dibbur_hamatchil_separator = NULL")
    best = ctx.execute(
        f"""SELECT DISTINCT ON (edition_id) edition_id, dh_close, dh_separator, total FROM (
              SELECT edition_id, dh_close, dh_separator, sum(n) AS total FROM {SIDE_SCHEMA}.edition_dh_pair
              GROUP BY 1, 2, 3) t ORDER BY edition_id, total DESC, dh_close, dh_separator"""
    )
    non_default = [(c, s, e) for e, c, s, _ in best if (c, s) != (DEFAULT_DH_CLOSE, DEFAULT_DH_SEPARATOR)]
    if non_default:
        ctx.execute_values(
            "UPDATE edition SET dibbur_hamatchil_close = v.c, dibbur_hamatchil_separator = v.s "
            "FROM (VALUES %s) AS v(c, s, e) WHERE edition_id = v.e",
            non_default,
        )
    # per-book override (owner ruling 2026-11-26): a work whose own dominant pair differs from its edition's keeps it
    ctx.execute(
        "UPDATE edition_work SET dibbur_hamatchil_close = NULL, dibbur_hamatchil_separator = NULL "
        "WHERE dibbur_hamatchil_separator IS NOT NULL"
    )
    from text_model.markup.model import EditionRules as _Rules
    from text_model.markup.model import resolve_dh_pair

    book_best = ctx.execute(
        f"""SELECT DISTINCT ON (ew.edition_id, ew.work_id) ew.edition_id, ew.work_id, p.dh_close, p.dh_separator,
                   e.dibbur_hamatchil_close, e.dibbur_hamatchil_separator
              FROM {SIDE_SCHEMA}.edition_dh_pair p JOIN edition_work ew ON ew.public_id = p.public_id
              JOIN edition e ON e.edition_id = ew.edition_id
             GROUP BY 1, 2, 3, 4, 5, 6 ORDER BY ew.edition_id, ew.work_id, sum(p.n) DESC, p.dh_close, p.dh_separator"""
    )
    # same resolution as every reader (EditionRules.for_work, resolve_dh_pair): override only where it changes the pair
    overrides = [(e, w, c, s) for e, w, c, s, ec, es in book_best if (c, s) != resolve_dh_pair(_Rules.for_work(ec, es))]
    if overrides:
        ctx.execute_values(
            "UPDATE edition_work SET dibbur_hamatchil_close = v.c, dibbur_hamatchil_separator = v.s "
            "FROM (VALUES %s) AS v(e, w, c, s) WHERE edition_id = v.e AND work_id = v.w",
            [(e, w, c, s) for e, w, c, s in overrides],
            template="(%s::integer, %s::integer, %s::text, %s::text)",
        )
    ctx.stat("edition_works_with_dh_pair_override", len(overrides))
    ctx.stat("dh_candidate_strings_scanned", n_candidates)
    ctx.stat("editions_with_dh_pair", len(best))
    ctx.stat("editions_with_non_default_dh_pair", len(non_default))
    return len(rows)


# --------------------------------------------------------------------------------------------------------------------
# per work: chunks, placements, strings
# --------------------------------------------------------------------------------------------------------------------


def offset_for(ctx, offsets, level, raw_outer, key):
    if not offsets:
        return 0
    o = offsets.get(str(level + 1))
    if o is None:
        return 0
    try:
        for i in raw_outer:
            o = o[i]
        if isinstance(o, bool) or not isinstance(o, int):
            raise TypeError(repr(o)[:50])
        return o
    except (IndexError, TypeError, KeyError) as exc:
        ctx.problem(
            "index_offset_missing",
            key,
            {"level": level, "outer": list(raw_outer), "error": str(exc)},
            entity="placement",
        )
        return 0


def check_stored_offsets(ctx, offsets, addresses, key):
    """The stored `index_offsets_by_depth` (the node's own statement, Decided 37) against the offsets rebuilt from the
    placed displayed addresses. A difference is recorded, never fatal: the stored value is what the node says."""
    from text_model.repository.addresses import rebuild_index_offsets_by_depth

    if not isinstance(offsets, dict) or not offsets:
        return
    rebuilt = rebuild_index_offsets_by_depth(addresses, offsets.keys())
    if rebuilt != offsets:
        ctx.problem(
            "index_offsets_rebuild_differs",
            key,
            {"stored": repr(offsets)[:300], "rebuilt": repr(rebuilt)[:300], "placements": len(addresses)},
            entity="jagged_array_node",
            severity="info",
        )


def walk_ja(ctx, content, depth, prefix, out, key, stats):
    """Collect (raw index tuple, html) for non-empty strings at `depth`, and for strings that sit where a section
    belongs (an index tuple shorter than `depth`): those are kept as placements at their own address padded with 0
    (`refs.SECTION_STRING_PAD`, complete-model.md Decided 54), so whole-version reads give back the array MongoDB holds,
    while ref reads skip them as MongoDB's do."""
    for i, x in enumerate(content):
        addr = (*prefix, i)
        if isinstance(x, list):
            if len(addr) >= depth:
                if any(isinstance(s, str) and s.strip() for s in iter_strings(x)):
                    ctx.problem(
                        "content_deeper_than_depth", key, {"address": list(addr), "depth": depth}, entity="chunk"
                    )
                    stats["strings_too_deep"] += sum(1 for s in iter_strings(x) if s.strip())
                continue
            walk_ja(ctx, x, depth, addr, out, key, stats)
        elif isinstance(x, str):
            if not x.strip():
                stats["empty_placeholders" if x == "" else "whitespace_only_strings"] += 1
                continue
            if len(addr) != depth:
                ctx.problem(
                    "string_above_segment_level_kept",
                    key,
                    {"address": list(addr), "depth": depth, "text": x[:80]},
                    entity="chunk",
                    severity="info",
                )
                stats["strings_above_segment_level"] += 1
            out.append((addr, x))
        elif x is None or x == 0:
            stats["empty_placeholders"] += 1
        else:
            ctx.problem("non_string_segment", key, {"address": list(addr), "value": repr(x)[:80]}, entity="chunk")


def check_content_keys(ctx, chapter_part, node, key):
    """Keys in a version's content dict that no schema child uses: that content is not migrated."""
    if not isinstance(chapter_part, dict):
        return
    child_keys = {c.content_key for c in node.children}
    for k, v in chapter_part.items():
        if k not in child_keys:
            strings = (
                [s for s in iter_strings(v) if isinstance(s, str) and s.strip()] if not isinstance(v, dict) else []
            )
            # no ref reaches content under a key the schema does not name (it is visible only in a whole-version
            # download of today's document); the text is kept here, in full, for the report
            ctx.problem(
                "content_key_not_in_schema",
                key,
                {"key": k, "strings": len(strings) if not isinstance(v, dict) else -1, "text": strings},
                entity="chunk",
            )


def version_segments(ctx, nodes, chapter, vkey, stats) -> dict:
    """{node path: {raw index tuple: html}} of the non-empty strings of one version's `chapter`, walked over the
    schema `nodes` (schema_walk.walk_schema), with the problems the walk finds. Shared by `load_work_texts` (every
    version of a work) and the write path (the version being saved)."""
    segments = defaultdict(dict)
    for n in nodes:
        part = content_at(chapter, n.content_path) if n.content_path else chapter
        if n.kind == "schema" or (n.kind == "jagged_array" and n.children):
            if (
                part is not None
                and not isinstance(part, dict)
                and n.kind == "schema"
                and any(s.strip() for s in iter_strings(part))
            ):
                ctx.problem(
                    "content_shape_mismatch",
                    f"{vkey}|{n.path}",
                    {"expected": "dict", "got": type(part).__name__},
                    entity="chunk",
                )
            check_content_keys(ctx, part, n, f"{vkey}|{n.path}")
            if not (n.kind == "jagged_array" and isinstance(part, list)):
                continue
        if n.kind != "jagged_array" or part is None:
            continue
        if n.duplicate_of is not None:
            # A version's content is a dict: a key two sibling nodes share holds ONE content, which MongoDB serves
            # for both nodes and which is placed once, under the first node (read back by key path for both).
            ctx.problem(
                "duplicate_key_content_shared",
                f"{vkey}|{n.path}",
                {"key": n.duplicate_of, "placed_under": f"{n.parent_path}/{n.duplicate_of}"},
                entity="chunk",
                severity="info",
            )
            continue
        if isinstance(part, str):
            if part.strip():
                ctx.problem(
                    "string_above_segment_level",
                    f"{vkey}|{n.path}",
                    {"address": [], "text": part[:80]},
                    entity="chunk",
                )
            continue
        if not isinstance(part, list):
            ctx.problem(
                "content_shape_mismatch",
                f"{vkey}|{n.path}",
                {"expected": "list", "got": type(part).__name__},
                entity="chunk",
            )
            continue
        depth = n.raw.get("depth")
        if not isinstance(depth, int) or depth < 1:
            ctx.problem("bad_depth", f"{vkey}|{n.path}", repr(depth), entity="chunk")
            continue
        out = []
        walk_ja(ctx, part, depth, (), out, f"{vkey}|{n.path}", stats)
        bucket = segments[n.path]
        for addr, html in out:
            bucket[addr] = html
    return segments


def node_candidacy(n, widened_work: bool, dash_work: bool, work_flagged: bool) -> tuple[bool, bool]:
    """(dibbur hamatchil candidate, dash-form candidate) of the strings of jagged-array node `n`: flagged nodes, and
    every node of a bold-start commentary index (owner ruling 2026-11-26); the dash form is split in the index's
    candidate base of a bucket D index (owner ruling E). Shared with the write path."""
    flagged_node = n.raw.get("isSegmentLevelDiburHamatchil") in (True, "true", "True")
    return flagged_node or widened_work, dash_work and (flagged_node or not work_flagged)


def shown_address(ctx, offsets, depth, addr, key) -> tuple[list, bool]:
    """(displayed address, is a string where a section belongs) of raw index tuple `addr` in a node of `depth` with
    `offsets` (Decided 37). A string where a section belongs (Decided 54) is no segment and no candidate: its address
    at the node's depth gets 0 below its own level (0 is never a displayed number, and every address of a node keeps
    one length, which text_availability_node aggregates as one 2-d array). Shared with the write path."""
    shown = [addr[lv] + 1 + offset_for(ctx, offsets, lv, addr[:lv], key) for lv in range(len(addr))]
    shallow = len(addr) < depth
    if shallow:
        shown += [SECTION_STRING_PAD] * (depth - len(addr))
    return shown, shallow


def load_work_texts(ctx: Context, unit, title) -> int:
    work_id = ctx.ids.get("work", title)
    sid = ctx.ids.get("structure", structure_map_key(title, None))
    if not work_id or not sid or not ctx.execute("SELECT 1 FROM structure WHERE structure_id = %s", (sid,)):
        ctx.problem("structure_not_loaded", title, "run works and structures first", entity="chunk")
        return 0
    idx = ctx.mongo.index.find_one({"title": title}, {"schema": 1})
    nodes = walk_schema(title, idx.get("schema") or {})
    ja_nodes = [n for n in nodes if n.kind == "jagged_array"]
    node_ids = {n.path: ctx.ids.get("node", node_map_key(title, n.path)) for n in ja_nodes}
    missing_nodes = [p for p, i in node_ids.items() if i is None]
    if missing_nodes:
        ctx.problem("node_not_loaded", title, missing_nodes[:10], entity="chunk")
        return 0
    ew = dict(ctx.execute("SELECT public_id, edition_id FROM edition_work WHERE work_id = %s", (work_id,)))
    # the pair in force per edition for this work: override, then edition, then default (EditionRules.for_work)
    rules = (
        {e: r for (e, _w), r in dh_rules(ctx.execute, "ew.work_id = %s", (work_id,)).items()} if EditionRules else {}
    )

    stats = Counter()
    segments = defaultdict(dict)  # node path -> {raw addr: {edition_id: html}}
    n_versions = 0
    for v in ctx.mongo.texts.find({"title": title}).sort("_id", 1):
        pid = str(v["_id"])
        vkey = f"{title}|{v.get('versionTitle')}|{v.get('language')}"
        eid = ew.get(pid)
        if eid is None:
            ctx.problem("version_without_edition_work", vkey, "run the editions unit first", entity="chunk")
            continue
        n_versions += 1
        chapter = v.get("chapter")
        if chapter is None:
            ctx.problem("version_without_chapter", vkey, None, entity="chunk")
            continue
        for path, cells in version_segments(ctx, nodes, chapter, vkey, stats).items():
            bucket = segments[path]
            for addr, html in cells.items():
                bucket.setdefault(addr, {})[eid] = html

    # existing rows (rerun): chunk ids by (node, address), string ids by (chunk, edition)
    nid_list = list(node_ids.values())
    old_chunks = {
        (nid, tuple(a)): c
        for nid, a, c in ctx.execute(
            "SELECT node_id, address_numbers, chunk_id FROM placement WHERE node_id = ANY(%s)", (nid_list,)
        )
    }
    old_strings = {}
    old_string_ids = []
    if old_chunks:
        for c, e, sids in ctx.execute(
            "SELECT chunk_id, edition_id, string_ids FROM chunk_edition WHERE chunk_id = ANY(%s)",
            (list(old_chunks.values()),),
        ):
            old_string_ids.extend(sids)
            if len(sids) == 1:
                old_strings[(c, e)] = sids[0]
        ctx.execute("DELETE FROM chunk_edition WHERE chunk_id = ANY(%s)", (list(old_chunks.values()),))
        delete_strings(ctx, old_string_ids)
        ctx.execute("DELETE FROM placement WHERE node_id = ANY(%s)", (nid_list,))
        # the old rows are gone; their ids are reused below for the same (chunk, edition), so a rerun is identical
    batch = StringBatch(ctx, use_markup=ctx.options.markup)
    widened = ctx.options.extra.get("dh_candidate_titles") or set()
    dash_work = title in (ctx.options.extra.get("dh_dash_titles") or set())
    work_flagged = any(n.raw.get("isSegmentLevelDiburHamatchil") in (True, "true", "True") for n in ja_nodes)
    placements, chunk_editions, new_chunk_slots = [], [], []
    used_old = set()
    for n in ja_nodes:
        nid = node_ids[n.path]
        offsets = n.raw.get("index_offsets_by_depth")
        is_dh, is_dash = node_candidacy(n, title in widened, dash_work, work_flagged)
        seq = 0
        shown_addresses = []
        depth = n.raw.get("depth")
        placed = segments.get(n.path, {})
        for addr in sorted(placed):
            seq += 1
            shown, shallow = shown_address(ctx, offsets, depth, addr, f"{title}|{n.path}")
            if not shallow:
                shown_addresses.append(tuple(shown))
            if shallow and not any(len(a) > len(addr) and a[: len(addr)] == addr for a in placed):
                # MongoDB's availability counts such a string only where no version has text below it; the first
                # section of the table of contents (availability.first_placements) does not reproduce that case
                ctx.problem(
                    "string_above_segment_level_alone",
                    f"{title}|{n.path}",
                    {"address": shown},
                    entity="chunk",
                    severity="warning",
                )
            cid = old_chunks.get((nid, tuple(shown)))
            if cid is None:
                cid = ("new", len(new_chunk_slots))
                new_chunk_slots.append(cid)
            else:
                used_old.add(cid)
            placements.append((cid, sid, nid, shown, ordinal(n.order + 1, seq)))
            for eid, html in placed[addr].items():
                slot = batch.add(
                    html,
                    candidate=is_dh and not shallow,
                    dash=is_dash and not shallow,
                    rules=rules.get(eid),
                    key=f"{title}|{n.path}|{'.'.join(map(str, shown))}|e{eid}",
                    reuse_id=None if isinstance(cid, tuple) else old_strings.get((cid, eid)),
                )
                chunk_editions.append((cid, eid, slot))
        check_stored_offsets(ctx, offsets, shown_addresses, f"{title}|{n.path}")
    slot_ids = batch.write()
    new_ids = ctx.ids.allocate("chunk", len(new_chunk_slots))
    mapping = dict(zip(new_chunk_slots, new_ids))

    def real(c):
        return mapping[c] if isinstance(c, tuple) else c

    n_rows = batch.rows_written
    n_rows += ctx.copy("chunk", ["chunk_id", "work_id"], [(i, work_id) for i in new_ids])
    n_rows += ctx.copy(
        "placement",
        ["chunk_id", "structure_id", "node_id", "address_numbers", "ordinal"],
        ((real(p[0]), p[1], p[2], p[3], p[4]) for p in placements),
    )
    n_rows += ctx.copy(
        "chunk_edition",
        ["chunk_id", "edition_id", "string_ids"],
        ((real(c), e, [slot_ids[s]]) for c, e, s in chunk_editions),
    )
    stale = [c for c in old_chunks.values() if c not in used_old]
    if stale:
        ctx.execute("DELETE FROM chunk WHERE chunk_id = ANY(%s)", (stale,))
        ctx.problem("chunks_removed", title, len(stale), entity="chunk", severity="info")
    for k, v in stats.items():
        ctx.stat(k, v)
    ctx.stat("works")
    ctx.stat("versions", n_versions)
    ctx.stat("chunks", len(placements))
    ctx.stat("chunk_editions", len(chunk_editions))
    ctx.unit_counts.update(mongo_nonempty_segment_strings=len(chunk_editions), versions=n_versions)
    if not placements and n_versions:
        ctx.problem("work_without_text", title, None, entity="chunk", severity="info")
    return n_rows


# --------------------------------------------------------------------------------------------------------------------


def load(ctx: Context):
    titles = scope_titles(ctx)
    if not MARKUP_AVAILABLE and ctx.options.markup:
        ctx.problem(
            "markup_package_missing", "text_model.markup", "strings keep their HTML in raw_html", severity="warning"
        )
    ctx.run_units([("editions", titles)], load_editions, total=1, label="editions")
    if MARKUP_AVAILABLE and ctx.options.markup:
        ctx.run_units([("dh_candidates", None)], load_candidate_indexes, total=1, label="dh candidate indexes")
        ctx.options.extra["dh_candidate_titles"] = candidate_titles(ctx)
        ctx.options.extra["dh_dash_titles"] = dash_titles(ctx)
        ctx.run_units([("dh_pairs", None)], load_dh_pairs, total=1, label="dh pairs")
    ctx.run_units(((f"work:{t}", t) for t in titles), load_work_texts, total=len(titles), label="works")
    if not ctx.options.validate_only:
        ctx.reset_sequences(
            ["edition", "chunk", "placement", "string", "string_style", "string_footnote", "string_marker"]
        )


def source_count(ctx: Context, name: str) -> int:
    rows = ctx.execute(
        f"SELECT coalesce(sum((detail::jsonb ->> %s)::bigint), 0) FROM {SIDE_SCHEMA}.checkpoint "
        "WHERE domain = 'texts' AND unit LIKE 'work:%%' AND status = 'done' AND detail LIKE '{%%'",
        (name,),
    )
    ctx.conn.rollback()
    return rows[0][0]


def reconcile(ctx: Context) -> list[dict]:
    m = ctx.mongo
    titles = scope_titles(ctx)
    n_versions = m.texts.count_documents({"title": {"$in": titles}})
    rows = [
        {
            "table": "edition_work (versions)",
            "mongo": n_versions,
            "pg": ctx.table_count(
                "edition_work", "WHERE work_id IN (SELECT work_id FROM work WHERE title = ANY(%s))", (titles,)
            ),
        },
        {
            "table": "edition",
            "mongo": len(
                {
                    (d["versionTitle"], d.get("actualLanguage"))
                    for d in m.texts.find({}, {"versionTitle": 1, "actualLanguage": 1})
                }
            ),
            "pg": ctx.table_count("edition"),
            "note": "Mongo: distinct (versionTitle, actualLanguage) over all versions incl. orphans; PG adds splits",
        },
        {
            "table": "chunk (text, default structures)",
            "mongo": None,
            "pg": ctx.table_count("placement", "WHERE node_id IN (SELECT node_id FROM jagged_array_node)"),
        },
        {
            "table": "chunk_edition = non-empty segment strings",
            "mongo": source_count(ctx, "mongo_nonempty_segment_strings"),
            "pg": ctx.table_count("chunk_edition"),
            "note": "Mongo: non-empty segment strings of migrated versions, summed from the work checkpoints",
        },
        {"table": "string (top-level + footnote bodies)", "mongo": None, "pg": ctx.table_count("string")},
        {"table": "string with raw_html", "mongo": None, "pg": ctx.table_count("string", "WHERE raw_html IS NOT NULL")},
        {
            "table": "string split with dibbur_hamatchil",
            "mongo": None,
            "pg": ctx.table_count("string", "WHERE dibbur_hamatchil IS NOT NULL"),
        },
        {"table": "string_style", "mongo": None, "pg": ctx.table_count("string_style")},
        {"table": "string_footnote", "mongo": None, "pg": ctx.table_count("string_footnote")},
        {"table": "string_marker", "mongo": None, "pg": ctx.table_count("string_marker")},
    ]
    return rows


ID_ENTITIES = ["edition"]
# deleted and rewritten per work on a rerun: VACUUM (ANALYZE) at the end of the run (text_model.migration)
REWRITTEN_TABLES = [
    "string",
    "string_style",
    "string_footnote",
    "string_marker",
    "chunk_edition",
    "placement",
    "chunk",
    "edition_work",
    "edition",
]
