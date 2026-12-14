"""Resolving a legacy ref string to the new model: a chunk, a range (start chunk, end chunk, ordinal range), a whole
node, a sheet, or unresolved. For the loaders of later domains (links and anchors, external resources, ref-topic
links, calendars) and for this package's refnodes domain and round-trip check.

    resolver = RefResolver(ctx)
    r = resolver.resolve("Genesis 1:1-3")
    r.kind            # "chunk" | "range" | "section" | "node" | "sheet" | "unresolved"
    r.chunk_id        # for "chunk"
    r.start_chunk_id, r.end_chunk_id, r.ordinal_lo, r.ordinal_hi, r.structure_id   # for "range" / "section"
    r.node_id         # for "node" (and the node of a chunk or section)
    r.sheet_id, r.sheet_node_number                                                 # for "sheet"
    r.reason          # why it is unresolved (stable problem code)

    anchors = AnchorWriter(ctx)          # dedupes anchors by (structure, start, end) or node, through the id map
    anchor_id = anchors.get_or_create(r) # for "range", "section" and "node"

Parsing uses Sefaria's own `Ref` (the library, read from Mongo), so refs resolve exactly as today: alternative titles,
alt-structure titles and Talmud addresses all go through Sefaria. The address is then looked up in PLACEMENT by
(node_id, address_numbers), where address_numbers are Sefaria's `Ref.sections` (displayed numbers, Decided 37).
Dictionary refs (`Jastrow, א 1`) go through LEXICON_ENTRY.ref_headword.

A ref whose segment has no text in any version has no chunk (empty placeholders are not migrated): a single segment
gives `unresolved` with reason `segment_has_no_text`; a range is clamped to the chunks inside it, and is unresolved
(`range_has_no_text`) only when it contains none.
"""

from __future__ import annotations

import re
from collections import OrderedDict
from dataclasses import dataclass

import psycopg2.extras

from text_model.migration.base import Context, Range
from text_model.migration.schema_walk import node_map_key, structure_map_key

SHEET_RE = re.compile(r"^Sheet (\d+)(?:[:.](\d+))?$")
MAX_INT = 2**31 - 1
# A string that sits where a section belongs (MongoDB holds it one or more levels above the node's segments: Keter
# Malkhut) is placed at its own address padded to the node's depth with SECTION_STRING_PAD, a number no displayed
# address uses (displayed numbers start at 1), so every address of a node keeps one length (complete-model.md Decided
# 54). Such a placement is no ref's text: ref resolution, alt-structure ranges and the lengths check skip it.
SECTION_STRING_PAD = 0
SEGMENT_PLACEMENT = "0 <> ALL(placement.address_numbers)"  # SQL over `placement` (unaliased): not such a string


@dataclass
class Resolved:
    kind: str
    tref: str = ""
    reason: str | None = None
    work_id: int | None = None
    structure_id: int | None = None
    node_id: int | None = None
    chunk_id: int | None = None
    start_chunk_id: int | None = None
    end_chunk_id: int | None = None
    ordinal_lo: int | None = None
    ordinal_hi: int | None = None
    sheet_id: int | None = None
    sheet_node_number: int | None = None
    normal: str | None = None
    # a jagged-array ref's displayed address numbers as written (Ref.sections / toSections through the node's
    # offsets), whether or not it has text; None for a whole node, a dictionary or a cross-node ref
    sections: tuple | None = None
    to_sections: tuple | None = None

    @property
    def ok(self) -> bool:
        return self.kind != "unresolved"


def sefaria_node_path(node) -> str | None:
    """The id-map path of a Sefaria schema node (keys from the root; a DictionaryNode is '#pos<n>')."""
    parts = []
    n = node
    while n is not None:
        key = getattr(n, "key", None)
        if key is None:
            parent = getattr(n, "parent", None)
            if parent is None:
                return None
            key = f"#pos{parent.children.index(n)}"
        parts.append(key)
        n = getattr(n, "parent", None)
    return "/".join(reversed(parts))


def displayed(sections: tuple, offsets: dict | None) -> tuple:
    """Sefaria's `Ref.sections` count array positions (index + 1); PLACEMENT.address_numbers hold the displayed
    numbers, which add `index_offsets_by_depth` (Decided 37). The offset of level L is looked up with the raw indexes
    of the outer levels."""
    if not offsets:
        return sections
    out = []
    for level, num in enumerate(sections):
        o = offsets.get(str(level + 1))
        try:
            for i in sections[:level]:
                o = o[i - 1]
        except (IndexError, TypeError, KeyError):
            o = 0
        out.append(num + (o if isinstance(o, int) and not isinstance(o, bool) else 0))
    return tuple(out)


class RefResolver:
    def __init__(self, ctx: Context, cache_nodes: int = 2000):
        self.ctx = ctx
        self._nodes: OrderedDict[int, dict] = OrderedDict()  # node_id -> {address tuple: (chunk_id, ordinal)}
        self._sorted: dict[int, list] = {}
        self.cache_nodes = cache_nodes
        self._node_structure: dict[int, int] = {}

    # ---- placements -------------------------------------------------------------------------------------------

    def placements(self, node_id: int) -> dict:
        if node_id in self._nodes:
            self._nodes.move_to_end(node_id)
            return self._nodes[node_id]
        with self.ctx.conn.cursor() as cur:
            cur.execute(
                "SELECT address_numbers, chunk_id, ordinal, structure_id FROM placement WHERE node_id = %s "
                f"AND {SEGMENT_PLACEMENT} ORDER BY ordinal",
                (node_id,),
            )
            rows = cur.fetchall()
        m = {}
        order = []
        for addr, chunk, ordv, sid in rows:
            m[tuple(addr)] = (chunk, ordv)
            order.append((tuple(addr), chunk, ordv))
            self._node_structure[node_id] = sid
        self._nodes[node_id] = m
        self._sorted[node_id] = order
        if len(self._nodes) > self.cache_nodes:
            old, _ = self._nodes.popitem(last=False)
            self._sorted.pop(old, None)
        return m

    def invalidate(self, node_id: int | None = None):
        if node_id is None:
            self._nodes.clear()
            self._sorted.clear()
        else:
            self._nodes.pop(node_id, None)
            self._sorted.pop(node_id, None)

    def _span(self, node_id, lo: tuple, hi: tuple):
        """First and last placement with lo <= address <= hi (lexicographic, like Postgres arrays)."""
        self.placements(node_id)
        inside = [p for p in self._sorted[node_id] if lo <= p[0] <= hi]
        if not inside:
            return None
        return inside[0], inside[-1]

    # ---- resolving --------------------------------------------------------------------------------------------

    def resolve(self, tref) -> Resolved:
        if not isinstance(tref, str) or not tref.strip():
            return Resolved("unresolved", repr(tref), "not_a_string")
        m = SHEET_RE.match(tref.strip())
        if m:
            return Resolved(
                "sheet", tref, sheet_id=int(m.group(1)), sheet_node_number=int(m.group(2)) if m.group(2) else None
            )
        from sefaria.model import Ref

        try:
            oref = Ref(tref)
        except Exception as exc:
            return Resolved("unresolved", tref, f"ref_does_not_parse: {type(exc).__name__}")
        return self.resolve_oref(oref, tref)

    def node_id_for(self, title: str, node) -> int | None:
        path = sefaria_node_path(node)
        if path is None:
            return None
        return self.ctx.ids.get("node", node_map_key(title, path))

    def resolve_oref(self, oref, tref: str = "") -> Resolved:
        from sefaria.model.schema import DictionaryEntryNode, JaggedArrayNode

        title = oref.index.title
        work_id = self.ctx.ids.get("work", title)
        structure_id = self.ctx.ids.get("structure", structure_map_key(title, None))
        normal = None
        try:
            normal = oref.normal()
        except Exception:
            pass
        base = {"tref": tref, "work_id": work_id, "structure_id": structure_id, "normal": normal}
        if work_id is None:
            return Resolved("unresolved", reason="work_not_migrated", **base)
        node = oref.index_node
        if isinstance(node, DictionaryEntryNode):
            return self._resolve_dictionary(oref, node, base)
        if oref.is_range() and oref.starting_ref().index_node is not oref.ending_ref().index_node:
            start = self.resolve_oref(oref.starting_ref(), tref)
            end = self.resolve_oref(oref.ending_ref(), tref)
            if not start.ok or not end.ok:
                return Resolved("unresolved", reason="range_end_unresolved", **base)
            s_lo = start.chunk_id or start.start_chunk_id
            e_hi = end.chunk_id or end.end_chunk_id
            lo = start.ordinal_lo
            hi = end.ordinal_hi
            if lo is None or hi is None:
                return Resolved("unresolved", reason="cross_node_range_of_nodes", **base)
            return Resolved("range", start_chunk_id=s_lo, end_chunk_id=e_hi, ordinal_lo=lo, ordinal_hi=hi, **base)
        node_id = self.node_id_for(title, node)
        if node_id is None:
            return Resolved("unresolved", reason="node_not_migrated", **base)
        base["node_id"] = node_id
        if not isinstance(node, JaggedArrayNode):
            return Resolved("node", **base)
        depth = node.depth
        offsets = getattr(node, "index_offsets_by_depth", None)
        sections = displayed(tuple(oref.sections), offsets)
        to_sections = displayed(tuple(oref.toSections), offsets)
        if sections:
            base["sections"], base["to_sections"] = sections, to_sections
        if not sections:
            # whole jagged-array node
            span = self._span(node_id, (), (MAX_INT,) * depth)
            if span is None:
                return Resolved("unresolved", reason="node_has_no_text", **base)
            return Resolved(
                "node",
                start_chunk_id=span[0][1],
                end_chunk_id=span[1][1],
                ordinal_lo=span[0][2],
                ordinal_hi=span[1][2],
                **base,
            )
        if len(sections) == depth and sections == to_sections:
            hit = self.placements(node_id).get(sections)
            if hit is None:
                return Resolved("unresolved", reason="segment_has_no_text", **base)
            return Resolved("chunk", chunk_id=hit[0], ordinal_lo=hit[1], ordinal_hi=hit[1], **base)
        lo = sections
        hi = to_sections + (MAX_INT,) * (depth - len(to_sections))
        span = self._span(node_id, lo, hi)
        if span is None:
            return Resolved("unresolved", reason="range_has_no_text", **base)
        kind = "section" if (sections == to_sections and len(sections) < depth) else "range"
        if span[0][1] == span[1][1] and kind == "range":
            return Resolved("chunk", chunk_id=span[0][1], ordinal_lo=span[0][2], ordinal_hi=span[0][2], **base)
        return Resolved(
            kind,
            start_chunk_id=span[0][1],
            end_chunk_id=span[1][1],
            ordinal_lo=span[0][2],
            ordinal_hi=span[1][2],
            **base,
        )

    def _resolve_dictionary(self, oref, node, base) -> Resolved:
        lexicon = node.parent.lexiconName
        lid = self.ctx.ids.get("lexicon", lexicon)
        with self.ctx.conn.cursor() as cur:
            cur.execute(
                "SELECT first_chunk_id, segment_count FROM lexicon_entry WHERE lexicon_id = %s AND ref_headword = %s",
                (lid, node.word),
            )
            row = cur.fetchone()
        if row is None:
            return Resolved("unresolved", reason="dictionary_entry_not_migrated", **base)
        first_chunk, count = row
        node_id = self.node_id_for(oref.index.title, node.parent)
        base["node_id"] = node_id
        with self.ctx.conn.cursor() as cur:
            cur.execute("SELECT address_numbers[1] FROM placement WHERE chunk_id = %s", (first_chunk,))
            position = cur.fetchone()[0]
        sections = list(oref.sections)
        to_sections = list(oref.toSections)
        pl = self.placements(node_id)
        if not sections:
            first = pl.get((position, 1))
            last = pl.get((position, count))
            if count == 1:
                return Resolved("chunk", chunk_id=first[0], ordinal_lo=first[1], ordinal_hi=first[1], **base)
            return Resolved(
                "section",
                start_chunk_id=first[0],
                end_chunk_id=last[0],
                ordinal_lo=first[1],
                ordinal_hi=last[1],
                **base,
            )
        s, e = sections[0], (to_sections or sections)[0]
        a, b = pl.get((position, s)), pl.get((position, e))
        if a is None or b is None:
            return Resolved("unresolved", reason="dictionary_segment_out_of_range", **base)
        if a == b:
            return Resolved("chunk", chunk_id=a[0], ordinal_lo=a[1], ordinal_hi=a[1], **base)
        return Resolved("range", start_chunk_id=a[0], end_chunk_id=b[0], ordinal_lo=a[1], ordinal_hi=b[1], **base)


ANCHOR_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtext('text_model_anchor_writer'))"


class AnchorWriter:
    """Creates ANCHOR rows for ranges, sections and nodes, deduplicated through the id map (entity `anchor`, keys
    `r:<structure>:<start chunk>:<end chunk>` and `n:<node>`). Rows are written in the caller's transaction.

    Concurrent loaders (links, external resources, in separate processes) share this class. ANCHOR has no unique key
    over its natural key, so creation is serialised: before creating, a writer takes the transaction-scoped advisory
    lock `pg_advisory_xact_lock(hashtext('text_model_anchor_writer'))` (held to the end of the caller's
    transaction, which also flushes the id map) and then looks the key up again in the database, in the id map and
    in ANCHOR itself, because another process may have created it since this process cached the id map. Callers
    must therefore let the unit's transaction end with `ctx.ids.flush()` before the commit (`run_units` does)."""

    def __init__(self, ctx: Context):
        self.ctx = ctx
        self._verified: set[int] = set()

    # ---- keys -------------------------------------------------------------------------------------------------

    @staticmethod
    def key_and_row(r: Resolved):
        """(id-map key, ANCHOR row values after anchor_id) of a resolution, or (None, None) when it needs no anchor."""
        if r.kind == "node" and r.node_id is not None:
            return f"n:{r.node_id}", ("node", r.structure_id, None, None, None, r.node_id)
        if r.kind in ("range", "section") and r.start_chunk_id is not None:
            return (
                f"r:{r.structure_id}:{r.start_chunk_id}:{r.end_chunk_id}",
                (r.kind, r.structure_id, r.start_chunk_id, r.end_chunk_id, Range(r.ordinal_lo, r.ordinal_hi), None),
            )
        return None, None

    def _lock(self):
        with self.ctx.conn.cursor() as cur:
            cur.execute(ANCHOR_LOCK_SQL)

    def _adopt_from_database(self, keys_rows: dict) -> dict:
        """With the lock held: ids of anchors another process created (id map first, then the anchor table by natural
        key). Found ids are put in this process's id-map cache (and persisted at the unit's flush)."""
        found = {}
        keys = list(keys_rows)
        cache = self.ctx.ids.load("anchor")
        with self.ctx.conn.cursor() as cur:
            cur.execute(
                "SELECT key, id FROM text_model_migration.id_map WHERE entity = 'anchor' AND key = ANY(%s)", (keys,)
            )
            from_map = dict(cur.fetchall())
            if from_map:
                cur.execute(
                    "SELECT anchor_id FROM anchor WHERE anchor_id = ANY(%s)",
                    (list(from_map.values()),),
                )
                present = {row[0] for row in cur.fetchall()}
                for k, aid in from_map.items():
                    if aid in present:
                        found[k] = aid
            rest = [k for k in keys if k not in found]
            node_keys = {int(k[2:]): k for k in rest if k.startswith("n:")}
            if node_keys:
                cur.execute(
                    "SELECT min(anchor_id), node_id FROM anchor WHERE node_id = ANY(%s) GROUP BY node_id",
                    (list(node_keys),),
                )
                for aid, node_id in cur.fetchall():
                    found[node_keys[node_id]] = aid
            range_keys = [k for k in rest if k.startswith("r:")]
            if range_keys:
                values = []
                for k in range_keys:
                    _, structure, start, end = k.split(":")
                    values.append((k, int(structure), int(start), int(end)))
                matched = psycopg2.extras.execute_values(
                    cur,
                    "SELECT v.k, min(a.anchor_id) FROM (VALUES %s) AS v(k, s, c1, c2) JOIN anchor a "
                    "ON a.structure_id = v.s AND a.start_chunk_id = v.c1 AND a.end_chunk_id = v.c2 "
                    "AND a.node_id IS NULL GROUP BY v.k",
                    values,
                    template="(%s, %s::integer, %s::integer, %s::integer)",
                    fetch=True,
                    page_size=2000,
                )
                for k, aid in matched:
                    found[k] = aid
        for k, aid in found.items():
            if cache.get(k) != aid:
                cache[k] = aid
                self.ctx.ids._pending.append(("anchor", k, aid))
        return found

    # ---- public -----------------------------------------------------------------------------------------------

    def get_or_create(self, r: Resolved) -> int | None:
        key, row = self.key_and_row(r)
        if key is None:
            return None
        existing = self.ctx.ids.get("anchor", key)
        if existing is not None:
            if existing in self._verified:
                return existing
            with self.ctx.conn.cursor() as cur:
                cur.execute("SELECT 1 FROM anchor WHERE anchor_id = %s", (existing,))
                found = cur.fetchone()
            if found:
                self._verified.add(existing)
                return existing
            self._lock()
            aid = existing
        else:
            self._lock()
            adopted = self._adopt_from_database({key: row})
            if key in adopted:
                self._verified.add(adopted[key])
                return adopted[key]
            aid = self.ctx.ids.get_or_create("anchor", key)
        self.ctx.copy(
            "anchor",
            ["anchor_id", "kind", "structure_id", "start_chunk_id", "end_chunk_id", "ordinal_range", "node_id"],
            [(aid, *row)],
        )
        self._verified.add(aid)
        return aid

    def get_or_create_many(self, resolved: list[Resolved]) -> list[int | None]:
        """`get_or_create` for many resolutions at once (one lock, set-based lookups, one COPY). Returns the anchor id
        per input, in order (None where the resolution needs no anchor)."""
        keyed = [self.key_and_row(r) for r in resolved]
        rows_by_key = {k: row for k, row in keyed if k is not None}
        if not rows_by_key:
            return [None] * len(resolved)
        cache = self.ctx.ids.load("anchor")
        stale = [cache[k] for k in rows_by_key if k in cache and cache[k] not in self._verified]
        to_create = {k: row for k, row in rows_by_key.items() if k not in cache}
        if stale:
            with self.ctx.conn.cursor() as cur:
                cur.execute("SELECT anchor_id FROM anchor WHERE anchor_id = ANY(%s)", (stale,))
                present = {row[0] for row in cur.fetchall()}
            self._verified.update(present)
            for k, row in rows_by_key.items():
                if k in cache and cache[k] not in self._verified:
                    to_create[k] = row  # in the id map but the row is gone: written again under the same id
        if to_create:
            self._lock()
            adopted = self._adopt_from_database({k: v for k, v in to_create.items() if k not in cache})
            self._verified.update(adopted.values())
            create = {k: v for k, v in to_create.items() if k not in adopted}
            if create:
                self.ctx.ids.get_or_create_many("anchor", list(create))
                out = [(self.ctx.ids.get("anchor", k), *row) for k, row in create.items()]
                self.ctx.copy(
                    "anchor",
                    ["anchor_id", "kind", "structure_id", "start_chunk_id", "end_chunk_id", "ordinal_range", "node_id"],
                    out,
                )
                self._verified.update(o[0] for o in out)
        return [None if k is None else self.ctx.ids.get("anchor", k) for k, _ in keyed]
