"""REFERENCE_NODE rows (alternative-structure entries) and inline-citation targets, both of which need every chunk to
exist (run after `texts`).

Units: one per work with alt structures (`work:<title>`), then `citations` (STRING_MARKER citation targets).

An entry is what the editor wrote (owner ruling of 2026-11-27, complete-model.md Decided 52): the node the ref names
(`target_node_id`) and the displayed `start_address` / `end_address` at the depth the ref was written (`Psalms 1-41`
is [1]..[41], `Genesis 1:1-6:8` is [1, 1]..[6, 8]; null for a whole node). The chunk range (`start_chunk_id`,
`end_chunk_id`) is the derived, resolved part: the first and last chunk with text inside the addresses, null when the
range has no text (problem `alt_range_without_text`, info; those entries are rows like any other). Ref text is not
stored: the face formats the addresses.

Per ArrayMapNode (complete-model.md section 3):
* depth 0: one reference node over `wholeRef`; `has_base_section_list` = `includeSections` (the string "true"
  coerced and counted).
* depth 1 and 2: the leaf is a reference node over `wholeRef` with `child_address_type` = its address type; each
  `refs` item is a child reference node with an explicit `address_number` (from `addresses`, `startingAddress` and
  `skipped_addresses`, the table of contents' rule); empty items have no row but consume their number.
* depth 2 (61 leaves, Likkutei Torah / Torah Ohr): items are start points only (owner ruling 2026-11-26). Each item's
  addresses are its written segment (start = end); its resolved range runs from that address up to, not including,
  the next item's start address, the last one to the leaf's end address. Leaves whose items exceed the leaf are
  flagged (`alt_start_only_items_exceed_leaf`) and every such leaf is listed (`alt_start_only_leaf`).
* Named sections (owner ruling 2026-11-26, rule `FIRST_SEGMENT_SECTION_LEAVES`): when every depth-0 leaf of one alt
  structure that points into a depth-2 schema node is a single segment ref to the FIRST segment of a top-level section
  (`X n:1`), each leaf names a different section, there are at least `NAMED_MIN_LEAVES` of them and they name at least
  `NAMED_MIN_COVERAGE` of the node's sections, each leaf's resolved range ends at its section's last chunk. Its
  addresses stay the written segment ([n, 1]); each widened group is flagged `alt_first_segment_leaves_cover_section`.
  Any other leaf in the group (a later segment, a section, a range) disqualifies it. Deeper nodes are excluded: there a
  first segment is a comment under a lower level (Tosafot Rabbi Akiva Eiger on Mishnah, depth 3, one leaf per comment).
* Check (info, `alt_addresses_differ_from_range`): every entry's stored chunk range against the range its addresses
  resolve to; `category` says whether one of the two rulings above explains it (`start_only_item`,
  `named_section_widened`) or not (`unexplained`).
* `referenceableSections: [false]` on a leaf sets `referenceability = 'false'` on its numbered children (structures).
"""

from __future__ import annotations

from bisect import bisect_right

from text_model.migration.base import Context, Json
from text_model.migration.refs import MAX_INT, SEGMENT_PLACEMENT, AnchorWriter, RefResolver
from text_model.migration.schema_walk import alt_node_map_key
from text_model.migration.works import as_bool, is_full_run, scope_titles

FIRST_SEGMENT_SECTION_LEAVES = True  # owner ruling 2026-11-26; False keeps first-segment leaves one chunk long
NAMED_MIN_LEAVES = 2
NAMED_MIN_COVERAGE = 0.8
# a ref that parses to a node but has no chunk inside it: stored with its addresses and no chunk range
NO_TEXT_REASONS = ("range_has_no_text", "segment_has_no_text", "node_has_no_text")
PAD = (MAX_INT,) * 8  # appended to an end address: every deeper address under it compares below

DESCRIPTION = "reference nodes (alt-structure entries) and inline citation targets"
# rewritten on a rerun: VACUUM (ANALYZE) at the end of the run (text_model.migration)
REWRITTEN_TABLES = ["reference_node", "string_marker"]
COLUMNS = [
    "node_id",
    "target_structure_id",
    "start_chunk_id",
    "end_chunk_id",
    "target_node_id",
    "address_number",
    "child_address_type",
    "has_base_section_list",
    "section_names",
    "child_numbering",
    "start_address",
    "end_address",
]
START, END, TARGET_NODE, START_ADDRESS, END_ADDRESS = 2, 3, 4, 10, 11  # row positions
NUMBERING_FIELDS = ("startingAddress", "addresses", "skipped_addresses")
DEPTH0_FIELDS = ("startingAddress", "addressTypes")  # a leaf without items (Decided 54)

SUBTREE_SQL = """
WITH RECURSIVE t AS (SELECT %s::int AS node_id UNION ALL SELECT n.node_id FROM node n JOIN t ON n.parent_id = t.node_id)
SELECT node_id FROM t
"""
# the first and the last chunk under some nodes (the node_id index, then a top-1 sort of those nodes' placements)
SUBTREE_RANGE_SQL = f"""
(SELECT chunk_id, ordinal FROM placement WHERE node_id = ANY(%(nodes)s) AND {SEGMENT_PLACEMENT} ORDER BY ordinal LIMIT 1)
UNION ALL
(SELECT chunk_id, ordinal FROM placement WHERE node_id = ANY(%(nodes)s) AND {SEGMENT_PLACEMENT}
 ORDER BY ordinal DESC LIMIT 1)
"""


def truncate(ctx: Context):
    ctx.execute("DELETE FROM reference_node")
    ctx.execute(
        "UPDATE string_marker SET target_chunk_id = NULL, target_anchor_id = NULL "
        "WHERE target_chunk_id IS NOT NULL OR target_anchor_id IS NOT NULL"
    )


def address_number(ctx, raw, k, key):
    addresses = raw.get("addresses")
    if addresses:
        if k < len(addresses):
            return addresses[k]
        ctx.problem("alt_addresses_too_short", key, {"index": k, "addresses": len(addresses)}, entity="reference_node")
    number = k + 1
    start = raw.get("startingAddress")
    if start not in (None, "", False):
        try:
            from sefaria.model.schema import AddressType

            cls = AddressType.to_class_by_address_type((raw.get("addressTypes") or ["Integer"])[0])
            number = k + cls.toNumber("en", str(start))
        except Exception as exc:
            ctx.problem(
                "alt_starting_address_unparsed",
                key,
                {"startingAddress": start, "error": str(exc)},
                entity="reference_node",
            )
    skipped = raw.get("skipped_addresses")
    if skipped:
        number += bisect_right(sorted(skipped), number)
    return number


def target(ctx, resolver: RefResolver, tref, key, entity="reference_node"):
    """The entry a written ref names: its target node and written addresses, and its resolved chunk range (None when
    the range has no text). None when the ref names no node (problem `alt_ref_unresolved`)."""
    r = resolver.resolve(tref)
    if r.kind == "sheet" or r.node_id is None or (not r.ok and r.reason not in NO_TEXT_REASONS):
        ctx.problem("alt_ref_unresolved", key, {"ref": tref, "reason": r.reason}, entity=entity)
        return None
    start = r.chunk_id or r.start_chunk_id
    end = r.chunk_id or r.end_chunk_id
    lo, hi = r.ordinal_lo, r.ordinal_hi
    if r.ok and r.kind == "node" and start is None:
        # a whole schema node: its resolved range is the first and last chunk of its subtree
        nodes = [n for (n,) in ctx.execute(SUBTREE_SQL, (r.node_id,))]
        found = ctx.execute(SUBTREE_RANGE_SQL, {"nodes": nodes})
        if found:
            (start, lo), (end, hi) = found[0], found[-1]
    if start is None:
        ctx.problem(
            "alt_range_without_text",
            key,
            {"ref": tref, "reason": r.reason or "node_has_no_text"},
            entity=entity,
            severity="info",
        )
    return {
        "target_structure_id": r.structure_id,
        "target_node_id": r.node_id,
        "start_address": list(r.sections) if r.sections else None,
        "end_address": list(r.to_sections) if r.sections else None,
        "start": start,
        "end": end,
        "lo": lo,
        "hi": hi,
    }


def entry_row(node_id, t, number=None, child_type=None, has_list=False, section_names=None, numbering=None):
    return (
        node_id,
        t["target_structure_id"],
        t["start"],
        t["end"],
        t["target_node_id"],
        number,
        child_type,
        has_list,
        section_names,
        Json(numbering) if numbering is not None else None,
        t["start_address"],
        t["end_address"],
    )


def load_work(ctx: Context, unit, title) -> int:
    idx = ctx.mongo.index.find_one({"title": title}, {"alt_structs": 1})
    resolver = ctx.options.extra.setdefault("resolver", RefResolver(ctx))
    rows = []
    start_only = []
    start_only_rows = set()
    leaves0 = []  # depth-0 leaves: (struct_name, row index, key, wholeRef, target)

    def visit(struct_name, raw, positions):
        key = alt_node_map_key(title, struct_name, positions)
        nid = ctx.ids.get("node", key)
        if nid is None:
            ctx.problem("alt_node_not_loaded", key, "run structures first", entity="reference_node")
            return
        if raw.get("nodeType") != "ArrayMapNode":
            for i, c in enumerate(raw.get("nodes") or []):
                if isinstance(c, dict):
                    visit(struct_name, c, (*positions, i))
            return
        inc = raw.get("includeSections")
        has_list = bool(as_bool(ctx, inc, key, "includeSections", "reference_node")) if inc is not None else False
        depth = raw.get("depth")
        whole = raw.get("wholeRef")
        t = target(ctx, resolver, whole, key)
        child_type = None
        if depth in (1, 2):
            child_type = (raw.get("addressTypes") or [None])[0]
        # kept verbatim (owner ruling 2026-11-27): neither is derivable, and the clients read both
        section_names = raw.get("sectionNames")
        if section_names is not None and not (
            isinstance(section_names, list) and all(isinstance(x, str) for x in section_names)
        ):
            ctx.problem("unexpected_type", key, {"field": "sectionNames"}, entity="reference_node")
            section_names = None
        numbering = None
        if depth in (1, 2):
            numbering = {f: raw[f] for f in NUMBERING_FIELDS if f in raw} or None
        else:
            # a leaf without items: `startingAddress` and `addressTypes` are not vestigial (complete-model.md Decided
            # 54): `contents()` derives the leaf's `offset` from them, and passes `startingAddress` through when
            # `includeSections` expands the leaf to depth 1. Kept verbatim.
            numbering = {f: raw[f] for f in DEPTH0_FIELDS if f in raw} or None
        if t is not None:
            if depth not in (1, 2):
                leaves0.append((struct_name, len(rows), key, whole, t))
            rows.append(entry_row(nid, t, None, child_type, has_list, section_names, numbering))
        if depth not in (1, 2):
            return
        refs = raw.get("refs") or []
        items = []  # depth 2: (row index, target) in item order, to compute the resolved ranges
        exceeds = False
        for k, item in enumerate(refs):
            if item == "" or not isinstance(item, str):
                continue
            ckey = alt_node_map_key(title, struct_name, (*positions, k))
            cid = ctx.ids.get("node", ckey)
            if cid is None:
                ctx.problem("alt_node_not_loaded", ckey, None, entity="reference_node")
                continue
            ct = target(ctx, resolver, item, ckey)
            if ct is None:
                continue
            num = address_number(ctx, raw, k, ckey)
            if depth == 2:
                items.append((len(rows), ct))
            if (
                t is not None
                and t.get("lo") is not None
                and ct.get("lo") is not None
                and (ct["lo"] < t["lo"] or (ct.get("hi") or ct["lo"]) > t["hi"])
            ):
                exceeds = exceeds or depth == 2
                ctx.problem(
                    "alt_child_outside_leaf",
                    ckey,
                    {"leaf": whole, "child": item},
                    entity="reference_node",
                    severity="warning",
                )
            rows.append(entry_row(cid, ct, num))
        if items:
            start_only.append((key, whole, len(items)))
            start_only_rows.update(i for i, _ in items)
            set_start_only_ranges(ctx, resolver, rows, items, t, key, whole)
            if exceeds:
                ctx.problem(
                    "alt_start_only_items_exceed_leaf",
                    key,
                    {"wholeRef": whole},
                    entity="reference_node",
                    severity="warning",
                )

    for name, root in (idx.get("alt_structs") or {}).items():
        visit(name, root, ())
    for key, whole, n in start_only:
        ctx.problem(
            "alt_start_only_leaf",
            key,
            {
                "wholeRef": whole,
                "children": n,
                "note": "resolved ranges: from the item's address to the next item's start, the last to the leaf's end",
            },
            entity="reference_node",
            severity="info",
        )
    widened = widen_first_segment_leaves(ctx, rows, leaves0) if FIRST_SEGMENT_SECTION_LEAVES else set()
    check_ranges(ctx, resolver, title, rows, start_only_rows, widened)
    ctx.execute(
        "DELETE FROM reference_node WHERE node_id IN (SELECT node_id FROM node WHERE structure_id IN "
        "(SELECT structure_id FROM structure WHERE work_id = %s))",
        (ctx.ids.get("work", title),),
    )
    ctx.stat("reference_nodes", len(rows))
    ctx.stat("reference_nodes_without_text", sum(1 for r in rows if r[START] is None))
    ctx.stat("start_only_children", sum(n for _, _, n in start_only))
    return ctx.copy("reference_node", COLUMNS, rows) if rows else 0


def _span(resolver: RefResolver, node_id, lo: tuple, hi: tuple):
    """(first chunk, last chunk) with text between two addresses of a jagged-array node (inclusive; `hi` padded), or
    (None, None)."""
    span = resolver._span(node_id, tuple(lo), tuple(hi))
    return (span[0][1], span[1][1]) if span else (None, None)


def check_ranges(ctx: Context, resolver: RefResolver, title: str, rows: list, start_only_rows: set, widened: set):
    """Every entry's stored chunk range against the range its addresses resolve to (info problem
    `alt_addresses_differ_from_range`). Whole nodes are resolved by the same query that filled them: not checked."""
    differ = 0
    for i, row in enumerate(rows):
        if row[START_ADDRESS] is None:
            continue
        expected = _span(resolver, row[TARGET_NODE], row[START_ADDRESS], tuple(row[END_ADDRESS]) + PAD)
        if expected == (row[START], row[END]):
            continue
        differ += 1
        category = (
            "start_only_item" if i in start_only_rows else "named_section_widened" if i in widened else "unexplained"
        )
        ctx.problem(
            "alt_addresses_differ_from_range",
            f"{title}|node:{row[0]}",
            {
                "target_node_id": row[TARGET_NODE],
                "addresses": [row[START_ADDRESS], row[END_ADDRESS]],
                "stored_chunks": [row[START], row[END]],
                "addresses_resolve_to": list(expected),
                "category": category,
            },
            entity="reference_node",
            severity="info",
        )
        ctx.stat(f"alt_range_differs:{category}", 1)
    ctx.stat("alt_ranges_checked", sum(1 for r in rows if r[START_ADDRESS] is not None))


def widen_first_segment_leaves(ctx: Context, rows: list, leaves0: list) -> set:
    """Rule FIRST_SEGMENT_SECTION_LEAVES (see the module docstring): end a first-segment leaf at its section's end.
    Returns the row indices whose range was widened."""
    widened = set()
    by_struct = {}
    for struct_name, row_index, key, whole, t in leaves0:
        by_struct.setdefault((struct_name, t["target_structure_id"]), []).append((row_index, key, whole, t))
    for (struct_name, structure_id), leaves in by_struct.items():
        chunks = [t.get("start") for _, _, _, t in leaves if t.get("start") is not None and t["start"] == t.get("end")]
        place = {}
        if chunks:
            for cid, nid, addr in ctx.execute(
                "SELECT chunk_id, node_id, address_numbers FROM placement WHERE structure_id = %s AND chunk_id = ANY(%s)",
                (structure_id, chunks),
            ):
                place.setdefault(cid, []).append((nid, tuple(addr)))
        groups = {}  # schema node -> [(row index, section)] ; None marks a disqualifying leaf
        for row_index, _key, _whole, t in leaves:
            p = place.get(t.get("start")) if t.get("start") == t.get("end") else None
            if p and len(p) == 1 and len(p[0][1]) == 2 and p[0][1][-1] == 1:
                groups.setdefault(p[0][0], []).append((row_index, p[0][1][:-1]))
                continue
            nid = p[0][0] if p and len(p) == 1 else None
            if nid is None and t.get("start") is not None:
                found = ctx.execute(
                    "SELECT DISTINCT node_id FROM placement WHERE structure_id = %s AND chunk_id IN (%s, %s)",
                    (structure_id, t.get("start"), t.get("end")),
                )
                nid = found[0][0] if len(found) == 1 else None
            if nid is not None:
                groups.setdefault(nid, []).append(None)
        for nid, items in groups.items():
            if None in items or len(items) < NAMED_MIN_LEAVES:
                continue
            sections = [s for _, s in items]
            if len(set(sections)) != len(sections):
                continue
            ends = {
                tuple(sec): cid
                for sec, cid in ctx.execute(
                    "SELECT DISTINCT ON (sec) address_numbers[1:array_length(address_numbers, 1) - 1] AS sec, chunk_id "
                    f"FROM placement WHERE structure_id = %s AND node_id = %s AND {SEGMENT_PLACEMENT} ORDER BY sec, ordinal DESC",
                    (structure_id, nid),
                )
            }
            if len(sections) < NAMED_MIN_COVERAGE * len(ends):
                continue
            changed = 0
            for row_index, sec in items:
                end = ends.get(sec)
                row = list(rows[row_index])
                if end is not None and end != row[END]:
                    row[END] = end
                    rows[row_index] = tuple(row)
                    widened.add(row_index)
                    changed += 1
            ctx.problem(
                "alt_first_segment_leaves_cover_section",
                f"{leaves[0][1].rsplit('|', 1)[0]}|node:{nid}",
                {
                    "structure": struct_name,
                    "node_id": nid,
                    "leaves": len(items),
                    "sections_in_node": len(ends),
                    "ends_extended": changed,
                    "rule": "FIRST_SEGMENT_SECTION_LEAVES",
                    "note": "addresses = the written segment (the section's start); resolved end = the section's end",
                },
                entity="reference_node",
                severity="info",
            )
            ctx.stat("first_segment_leaves_widened", len(items))
            ctx.stat("first_segment_leaf_ends_extended", changed)
    return widened


def set_start_only_ranges(ctx: Context, resolver: RefResolver, rows: list, items: list, leaf, key: str, whole: str):
    """Depth-2 start-only leaves (owner ruling 2026-11-26): item k's resolved range holds the chunks from its own
    address up to, not including, item k+1's start address; the last item's up to the leaf's end address. The item's
    addresses stay its written segment. An item whose interval is empty because the next item starts at or before it
    keeps its own chunk (problem `alt_start_only_end_before_start`)."""
    for i, (row_index, t) in enumerate(items):
        row = list(rows[row_index])
        node_id, lo = t["target_node_id"], tuple(t["start_address"] or ())
        if i + 1 < len(items):
            nxt = items[i + 1][1]
            if nxt["target_node_id"] != node_id:
                ctx.problem(
                    "alt_start_only_next_item_in_other_node",
                    key,
                    {"wholeRef": whole, "item": i},
                    entity="reference_node",
                    severity="warning",
                )
                hi = PAD
            else:
                nxt_lo = tuple(nxt["start_address"] or ())
                resolver.placements(node_id)
                placed = [a for a, _c, _o in resolver._sorted[node_id] if lo <= a < nxt_lo]
                hi = placed[-1] if placed else None
        elif leaf is not None and leaf.get("end_address") and leaf["target_node_id"] == node_id:
            hi = tuple(leaf["end_address"]) + PAD
        else:
            hi = PAD
        start, end = _span(resolver, node_id, lo, hi) if hi is not None and lo else (None, None)
        if start is None and row[START] is not None:
            ctx.problem(
                "alt_start_only_end_before_start",
                key,
                {"wholeRef": whole, "item": i, "note": "end set to the start chunk"},
                entity="reference_node",
                severity="warning",
            )
            start, end = row[START], row[START]
        row[START], row[END] = start, end
        rows[row_index] = tuple(row)
    ctx.stat("start_only_ends_computed", len(items))


def load_citations(ctx: Context, unit, payload) -> int:
    """Inline citation markers: `marker_data.ref` (data-ref) resolved to target_chunk_id (one segment) or
    target_anchor_id (a range, section or node; the anchor is created and shared through the id map)."""
    ctx.execute(
        "UPDATE string_marker SET target_chunk_id = NULL, target_anchor_id = NULL WHERE kind = 'citation' "
        "AND (target_chunk_id IS NOT NULL OR target_anchor_id IS NOT NULL)"
    )
    rows = ctx.execute("SELECT string_marker_id, marker_data->>'ref' FROM string_marker WHERE kind = 'citation'")
    n = resolve_citation_targets(ctx, rows)
    ctx.stat("citations_resolved", n)
    ctx.stat("citations_total", len(rows))
    return n


def resolve_citation_targets(ctx: Context, rows) -> int:
    """Resolve and write the targets of citation markers given as (string_marker_id, data-ref) rows; returns how many
    resolved. Shared by `load_citations` and the write path (the citations of a string written by an edit)."""
    resolver = ctx.options.extra.setdefault("resolver", RefResolver(ctx))
    anchors = AnchorWriter(ctx)
    updates = []
    for mid, tref in rows:
        if not tref:
            ctx.problem("citation_without_ref", mid, None, entity="string_marker", severity="info")
            continue
        r = resolver.resolve(tref)
        if r.kind == "chunk":
            updates.append((mid, r.chunk_id, None))
        elif r.kind in ("range", "section", "node"):
            updates.append((mid, None, anchors.get_or_create(r)))
        else:
            ctx.problem(
                "citation_unresolved",
                mid,
                {"ref": tref, "reason": r.reason, "kind": r.kind},
                entity="string_marker",
                severity="warning",
            )
    if updates:
        ctx.execute_values(
            "UPDATE string_marker SET target_chunk_id = v.c, target_anchor_id = v.a "
            "FROM (VALUES %s) AS v(m, c, a) WHERE string_marker_id = v.m",
            updates,
            template="(%s::bigint, %s::integer, %s::integer)",
        )
    return len(updates)


LENGTHS_SQL = """
SELECT j.node_id, w.title, j.lengths, j.depth, j.index_offsets_by_depth IS NOT NULL,
       max(p.address_numbers[1]), count(DISTINCT p.address_numbers[1:2]), count(DISTINCT p.address_numbers[1:3]),
       count(p.chunk_id)
FROM jagged_array_node j
JOIN node n ON n.node_id = j.node_id
JOIN structure s ON s.structure_id = n.structure_id
JOIN work w ON w.work_id = s.work_id
LEFT JOIN placement p ON p.node_id = j.node_id AND 0 <> ALL(p.address_numbers)
     -- with text only: a placement a write vacated (kept for its chunk's ref) is not text of the node
     AND EXISTS (SELECT 1 FROM chunk_edition ce WHERE ce.chunk_id = p.chunk_id)
WHERE j.lengths IS NOT NULL {scope}
GROUP BY j.node_id, w.title
"""


def derived_lengths(depth, max_top, n2, n3):
    """Node lengths as the placements give them: the highest top-level address, then the number of distinct
    addresses at each deeper level (lengths[1] of a depth-2 node is its number of segments)."""
    return [max_top, n2, n3][:depth]


def lengths_category(lengths, derived, has_offsets, placed) -> str:
    if not placed:
        return "no_placements"
    if has_offsets:
        return "index_offsets"
    pairs = list(zip(lengths, derived))
    if any(d > stored for stored, d in pairs):
        return "text_beyond_declared" if all(d >= stored for stored, d in pairs) else "other"
    return "fewer_than_declared"


def check_lengths(ctx: Context, unit, titles) -> int:
    """Stored and checked (owner ruling 2026-11-27): JAGGED_ARRAY_NODE.lengths keeps Mongo's value; an info problem
    `lengths_differ_from_text` records every node whose placements give other numbers (report:
    reports/lengths_vs_text.md, scripts/relational_text_model/report_lengths_vs_text.py)."""
    scope, params = ("", ())
    if titles is not None:
        scope, params = "AND w.title = ANY(%s)", (list(titles),)
    differ = 0
    rows = ctx.execute(LENGTHS_SQL.format(scope=scope), params)
    for node_id, title, lengths, depth, has_offsets, max_top, n2, n3, placed in rows:
        lengths = list(lengths)
        derived = derived_lengths(depth, max_top, n2, n3)[: len(lengths)]
        if placed and derived == lengths:
            continue
        differ += 1
        ctx.problem(
            "lengths_differ_from_text",
            f"{title}|node:{node_id}",
            {
                "lengths": lengths,
                "derived": derived if placed else None,
                "category": lengths_category(lengths, derived, has_offsets, placed),
            },
            entity="jagged_array_node",
            severity="info",
        )
    ctx.stat("lengths_checked", len(rows))
    ctx.stat("lengths_differ_from_text", differ)
    return len(rows)


def load(ctx: Context):
    titles = scope_titles(ctx)
    with_alt = [
        d["title"]
        for d in ctx.mongo.index.find({"title": {"$in": titles}, "alt_structs": {"$exists": True}}, {"title": 1})
    ]
    ctx.run_units(((f"work:{t}", t) for t in with_alt), load_work, total=len(with_alt), label="works")
    ctx.run_units([("citations", None)], load_citations, total=1, label="citations")
    lengths_scope = None if is_full_run(ctx) else titles
    ctx.run_units([("lengths_check", lengths_scope)], check_lengths, total=1, label="lengths check")
    if not ctx.options.validate_only:
        ctx.reset_sequences(["anchor"])


def reconcile(ctx: Context) -> list[dict]:
    c = ctx.stats.get(ctx.domain, {})
    return [
        {
            "table": "reference_node",
            "mongo": ctx.table_count("node", "WHERE kind = 'reference'"),
            "pg": ctx.table_count("reference_node"),
            "note": "Mongo column = reference NODE rows written by structures",
        },
        {
            "table": "reference_node with a start and no end (0 expected)",
            "mongo": None,
            "pg": ctx.table_count("reference_node", "WHERE start_chunk_id IS NOT NULL AND end_chunk_id IS NULL"),
        },
        {
            "table": "reference_node whole-node targets (no addresses)",
            "mongo": None,
            "pg": ctx.table_count("reference_node", "WHERE start_address IS NULL"),
        },
        {
            "table": "reference_node whose range has no text (no chunks)",
            "mongo": None,
            "pg": ctx.table_count("reference_node", "WHERE start_chunk_id IS NULL"),
        },
        {
            "table": "citation markers with a target",
            "mongo": c.get("citations_total"),
            "pg": ctx.table_count(
                "string_marker",
                "WHERE kind = 'citation' AND (target_chunk_id IS NOT NULL OR target_anchor_id IS NOT NULL)",
            ),
        },
        {"table": "anchor", "mongo": None, "pg": ctx.table_count("anchor")},
    ]
