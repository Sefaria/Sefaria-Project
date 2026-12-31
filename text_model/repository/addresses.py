"""Addresses: between a Sefaria `Ref` and the relational address (work, structure, node, placements, chunks, anchors).

This is the inverse of what the loaders stored (`text_model.migration.texts`, `.structures`, `.refnodes`,
`.refs.RefResolver`), with the same rules and helpers:

* A schema node is found by its position path from the root of its structure (`node.position` is the index among the
  Mongo `nodes`, so it is Sefaria's `parent.children` order; it also covers DictionaryNodes and duplicate keys, which
  have no usable `node_key`). The canonical structure is the work's schema; an alternative structure is found by name.
* `PLACEMENT.address_numbers` are the displayed numbers (Decided 37). Sefaria's `Ref.sections` are array positions,
  so they go through `refs.displayed` with the node's stored `index_offsets_by_depth`, exactly as the loader did.
* Empty segments have no chunk (complete-model 4.1): a ref resolves to the placements that exist inside it, possibly
  none. Sefaria's `all_segment_refs()` also lists empty segments; filter those out before comparing. A string placed
  where a section belongs (its address padded with 0, Decided 54) is no ref's text: never resolved.
* Dictionary refs (`Jastrow, א ² 1`) go through `LEXICON_ENTRY.ref_headword`; the entry's segments are placed under the
  dictionary node at (entry position, segment number).

Ref -> address (`AddressResolver.resolve`, `resolve_many`): 2 queries for one ref (node path, then placements; 3 for a
dictionary ref, whose entry is looked up first), at most 3 for any number of refs. Chunk -> ref (`chunk_refs`): 2
queries (placements, then the nodes with their ancestors, titles and address types), plus 1 when dictionary chunks are
among them; anchors add 1 (`anchor_refs`); `alt_refs` takes 3, `alt_node_addresses` 2 (both read a reference node's
target node and written addresses, Decided 52). No caching: every call queries.
In bulk, a node (or structure) with more than WHOLE_NODE_THRESHOLD requests is read once and cut in Python.

The ref strings are built from Postgres rows only (work title, node or term titles, NODE_LEVEL address types formatted
by Sefaria's AddressType classes) in Sefaria's English normal form, including the Talmud whole-daf range form.
"""

from __future__ import annotations

import contextlib
import contextvars
import re
from bisect import bisect_left, bisect_right
from collections import defaultdict
from dataclasses import dataclass, field

from text_model.migration.refs import MAX_INT, displayed
from text_model.repository import write_unit

SEGMENT, SECTION, RANGE, NODE, UNRESOLVED = "segment", "section", "range", "node", "unresolved"


@dataclass(frozen=True)
class Placement:
    chunk_id: int
    node_id: int
    address: tuple
    ordinal: int
    structure_id: int | None = None


@dataclass(frozen=True)
class RefAddress:
    """What a ref covers. `placements` are in reading order (ordinal); empty when the ref has no text."""

    tref: str
    kind: str  # segment | section | range | node | unresolved
    work_id: int | None = None
    structure_id: int | None = None
    node_id: int | None = None
    placements: tuple = ()
    reason: str | None = None

    @property
    def ok(self) -> bool:
        return self.kind != UNRESOLVED

    @property
    def chunk_ids(self) -> list[int]:
        return [p.chunk_id for p in self.placements]

    @property
    def start_chunk_id(self) -> int | None:
        return self.placements[0].chunk_id if self.placements else None

    @property
    def end_chunk_id(self) -> int | None:
        return self.placements[-1].chunk_id if self.placements else None

    @property
    def ordinal_range(self) -> tuple[int, int] | None:
        return (self.placements[0].ordinal, self.placements[-1].ordinal) if self.placements else None


@dataclass(frozen=True)
class AltPosition:
    """A reference node of an alternative structure that contains a chunk, with the ref Sefaria parses for it."""

    node_id: int
    tref: str
    depth: int  # 0 for a child of the structure root


@dataclass
class _Request:
    tref: str
    kind: str
    title: str | None = None
    struct_name: str | None = None
    path: tuple = ()
    lo: tuple | None = None
    hi: tuple | None = None
    subtree: bool = False
    headword: str | None = None
    seg_lo: int | None = None
    seg_hi: int | None = None
    reason: str | None = None
    found: dict = field(default_factory=dict)


# ---- formatting ----------------------------------------------------------------------------------------------------


def _section_str(address_types, level: int, number: int) -> str:
    from sefaria.model.schema import AddressType

    at = address_types[level] if level < len(address_types) else "Integer"
    return AddressType.to_str_by_address_type(at, "en", number)


def format_ref(title: str, address_types, sections, to_sections=None) -> str:
    """Sefaria's English normal form (`Ref.normal()`) of displayed `sections`..`to_sections` under a node whose full
    title is `title`: `Genesis 1:1-5`, `Genesis 1:5-2:3`, `Berakhot 2a:3-2b:4`, and whole dafs as `Berakhot 2-3`."""
    sections = list(sections)
    to_sections = sections if to_sections is None else list(to_sections)
    if not sections:
        return title
    out = title + " " + ":".join(_section_str(address_types, i, n) for i, n in enumerate(sections))
    is_range = False
    for i in range(len(sections)):
        if sections[i] != to_sections[i]:
            is_range = True
            out += "-" + ":".join(
                _section_str(address_types, i + j, to_sections[i + j]) for j in range(len(to_sections) - i)
            )
            break
    if is_range:
        from sefaria.model.schema import AddressTalmud, AddressType

        level = len(sections) - 1
        at = address_types[level] if level < len(address_types) else "Integer"
        if hasattr(AddressType.to_class_by_address_type(at), "normal_range") and (
            sections[-1] % 2 == 1 and to_sections[-1] % 2 == 0
        ):
            # AddressTalmud.normal_range: a range from an amud aleph to an amud bet drops the amudim
            amud = re.compile(f"{AddressTalmud.amud_patterns['en']}$")
            start_daf = amud.sub("", format_ref(title, address_types, sections))
            end_daf = amud.sub("", format_ref(title, address_types, to_sections))
            if start_daf == end_daf:
                return start_daf
            return f"{start_daf}-{re.search('-(.+)$', amud.sub('', out)).group(1)}"
    return out


def node_positions(node) -> tuple:
    """Position path of a Sefaria schema node from its root (index among `parent.children` at each level)."""
    out = []
    n = node
    while getattr(n, "parent", None) is not None:
        out.append(next(i for i, c in enumerate(n.parent.children) if c is n))
        n = n.parent
    return tuple(reversed(out))


def _path_text(values) -> str:
    return "/".join(str(v) for v in values)


# ---- offsets (Decided 37) ------------------------------------------------------------------------------------------
# The offsets are stored on `jagged_array_node.index_offsets_by_depth`; the rebuild below is a consistency check (the
# loader records `index_offsets_rebuild_differs` when it disagrees with the stored value).


def rebuild_index_offsets_by_depth(addresses, depths) -> dict:
    """`index_offsets_by_depth` for the levels `depths` (1-based, as the keys) of a node, from its placed displayed
    addresses (a check of the stored value, Decided 37): the offset of a section is the first placed number in it minus 1. A section with no
    placement continues the numbering of the section before it (its offset is that section's last placed number), or
    gets 0 when it is the first. Levels not in `depths` have no offset."""
    depths = sorted({int(d) for d in depths})
    addresses = sorted(tuple(a) for a in addresses)
    if not depths or not addresses:
        return {}
    max_level = max(depths)
    offsets = {}  # (level, raw outer prefix) -> offset
    stats = {}  # (level, raw outer prefix) -> (first, last) displayed number
    raw = [() for _ in addresses]
    for level in range(max_level):
        groups = defaultdict(list)
        for i, a in enumerate(addresses):
            if level < len(a):
                groups[raw[i]].append(a[level])
        for prefix, nums in groups.items():
            stats[(level, prefix)] = (min(nums), max(nums))
            if level + 1 in depths:
                offsets[(level, prefix)] = min(nums) - 1
        for i, a in enumerate(addresses):
            if level < len(a):
                raw[i] = (*raw[i], a[level] - 1 - offsets.get((level, raw[i]), 0))

    def build(level, prefix):
        """The nested list (or int at level 0) of offsets of `level` under raw `prefix`."""
        if len(prefix) == level:
            if (level, prefix) in offsets:
                return offsets[(level, prefix)]
            return None
        # a list indexed by the raw number at len(prefix)
        children = sorted({r[len(prefix)] for r in raw if r[: len(prefix)] == prefix and len(r) > len(prefix)})
        if not children:
            return []
        out = []
        for idx in range(children[-1] + 1):
            sub = (*prefix, idx)
            value = build(level, sub)
            if value is None:
                if len(sub) == level:
                    previous = [p for p in range(idx) if (level, (*prefix, p)) in stats]
                    value = stats[(level, (*prefix, previous[-1]))][1] if previous else 0
                else:
                    value = []
            out.append(value)
        return out

    return {str(d): build(d - 1, ()) for d in depths}


# ---- SQL -----------------------------------------------------------------------------------------------------------

_PATH_SQL = """
WITH RECURSIVE inp AS (
    SELECT * FROM unnest(%s::int[], %s::text[], %s::text[], %s::text[]) AS t(k, title, struct_name, path)
), walk AS (
    SELECT i.k, w.work_id, s.structure_id, n.node_id, n.kind, 0 AS lvl,
           CASE WHEN i.path = '' THEN '{}'::int[] ELSE string_to_array(i.path, '/')::int[] END AS pos
    FROM inp i
    JOIN work w ON w.title = i.title
    JOIN structure s ON s.work_id = w.work_id
         AND (CASE WHEN i.struct_name IS NULL THEN s.is_canonical ELSE s.name = i.struct_name END)
    JOIN node n ON n.structure_id = s.structure_id AND n.parent_id IS NULL
  UNION ALL
    SELECT wk.k, wk.work_id, wk.structure_id, c.node_id, c.kind, wk.lvl + 1, wk.pos
    FROM walk wk JOIN node c ON c.parent_id = wk.node_id AND c.position = wk.pos[wk.lvl + 1]
    WHERE wk.lvl < cardinality(wk.pos)
)
SELECT DISTINCT ON (k) k, work_id, structure_id, node_id, kind, lvl = cardinality(pos)
FROM walk ORDER BY k, lvl DESC
"""

_PLACEMENTS_SQL = """
WITH RECURSIVE inp AS MATERIALIZED (
    SELECT k, node_id, sub,
           CASE WHEN lo IS NULL THEN NULL ELSE string_to_array(lo, '/')::int[] END AS lo,
           CASE WHEN hi IS NULL THEN NULL ELSE string_to_array(hi, '/')::int[] END AS hi
    FROM unnest(%s::int[], %s::int[], %s::text[], %s::text[], %s::bool[]) AS t(k, node_id, lo, hi, sub)
), tree AS (
    SELECT k, node_id FROM inp
  UNION ALL
    SELECT t.k, c.node_id FROM tree t JOIN inp i ON i.k = t.k AND i.sub JOIN node c ON c.parent_id = t.node_id
)
SELECT t.k, p.chunk_id, p.node_id, p.address_numbers, p.ordinal
FROM tree t JOIN inp i ON i.k = t.k JOIN placement p ON p.node_id = t.node_id
WHERE (i.lo IS NULL OR p.address_numbers >= i.lo) AND (i.hi IS NULL OR p.address_numbers <= i.hi)
  AND 0 <> ALL(p.address_numbers)
ORDER BY t.k, p.ordinal
"""

# The entry a dictionary ref names: its position under the dictionary node.
_ENTRIES_SQL = """
SELECT i.k, p0.address_numbers[1]
FROM unnest(%s::int[], %s::int[], %s::text[]) AS i(k, node_id, headword)
JOIN dictionary_node d ON d.node_id = i.node_id
JOIN lexicon_entry le ON le.lexicon_id = d.lexicon_id AND le.ref_headword = i.headword
JOIN placement p0 ON p0.chunk_id = le.first_chunk_id AND p0.node_id = i.node_id
"""

_CHUNK_PLACEMENTS_SQL = """
SELECT p.chunk_id, p.node_id, p.address_numbers, p.ordinal, p.structure_id
FROM placement p JOIN structure s ON s.structure_id = p.structure_id AND s.is_canonical
WHERE p.chunk_id = ANY(%s)
"""

# A node with its ancestors: what a full title and an address string need.
_NODES_SQL = """
WITH RECURSIVE up AS (
    SELECT node_id, parent_id FROM node WHERE node_id = ANY(%s)
  UNION
    -- LATERAL: one primary-key probe per parent; a plain join was hashed over the whole node table at every level
    SELECT n.node_id, n.parent_id FROM up CROSS JOIN LATERAL (
        SELECT n.node_id, n.parent_id FROM node n WHERE n.node_id = up.parent_id
    ) n
)
SELECT n.node_id, n.parent_id, n.position, n.kind, n.is_default, w.title,
       coalesce((SELECT t.title_text FROM title t WHERE t.node_id = n.node_id AND t.language = 'en' AND t.is_primary
                 ORDER BY t.title_id LIMIT 1),
                (SELECT t.title_text FROM title t WHERE t.term_id = n.term_id AND t.language = 'en' AND t.is_primary
                 ORDER BY t.title_id LIMIT 1)),
       (SELECT array_agg(nl.address_type ORDER BY nl.level) FROM node_level nl WHERE nl.node_id = n.node_id),
       r.address_number, r.child_address_type
FROM (SELECT DISTINCT node_id FROM up) u
JOIN node n ON n.node_id = u.node_id
JOIN structure s ON s.structure_id = n.structure_id
JOIN work w ON w.work_id = s.work_id
LEFT JOIN reference_node r ON r.node_id = n.node_id
"""

# The entries at (dictionary node, position) pairs: a range scan of placement (node_id, address_numbers) per pair
# (migration 0010). Before that index a scan per entry was slow and more than a few pairs read every entry of the
# dictionaries instead (490,000 buffer hits for the links of Genesis 1:1, which name a few hundred entries).
_HEADWORDS_SQL = """
SELECT i.node_id, h.pos, h.ref_headword
FROM unnest(%s::int[], %s::int[]) AS i(node_id, pos)
CROSS JOIN LATERAL (
    -- OFFSET 0 keeps the subquery a per-pair probe: flattened, it was planned as a merge of every lexicon entry
    SELECT p0.address_numbers[1] AS pos, le.ref_headword
    FROM placement p0 JOIN lexicon_entry le ON le.first_chunk_id = p0.chunk_id
    WHERE p0.node_id = i.node_id AND p0.address_numbers >= ARRAY[i.pos] AND p0.address_numbers < ARRAY[i.pos + 1]
    OFFSET 0
) h
"""

_ANCHORS_SQL = """
SELECT a.anchor_id, a.kind, a.node_id, a.start_chunk_id, a.end_chunk_id
FROM anchor a WHERE a.anchor_id = ANY(%s)
"""

# Reference nodes: the target node and written addresses (the data, Decided 52), and the address of the resolved
# range's end chunk in the target node, which extends the written end where a ruling widened the range (start-only
# items, named sections).
_ALT_ENTRY_COLUMNS = """
r.node_id, r.target_node_id, r.start_address, r.end_address,
(SELECT pe.address_numbers FROM placement pe WHERE pe.chunk_id = r.end_chunk_id AND pe.node_id = r.target_node_id)
"""
_ALT_NODES_SQL = f"""
SELECT {_ALT_ENTRY_COLUMNS}
FROM node n JOIN reference_node r ON r.node_id = n.node_id
WHERE n.structure_id = %s
"""

_ALT_BOUNDS_SQL = f"""
SELECT {_ALT_ENTRY_COLUMNS}
FROM reference_node r
WHERE r.node_id = ANY(%s)
"""

# Rows of _NODES_SQL by node id, kept per process (see AddressResolver._namer); cleared when it grows past the size.
_NODE_ROWS: dict = {}
NODE_CACHE_SIZE = 200_000


def clear_node_rows():
    _NODE_ROWS.clear()


# More requests than this on one node (or structure) fetch the node once and are cut in Python: without an index on
# (node_id, address_numbers) every request scans the node's placements, so N requests on a big node cost N scans.
WHOLE_NODE_THRESHOLD = 4


def _default_connection():
    from django.db import connections

    from text_model.db_settings import TEXT_MODEL_DB_ALIAS

    return connections[TEXT_MODEL_DB_ALIAS]


# What was read so far while `shared_lookups` is active ({kind: {key: value}}, the kinds of SHARED_LOOKUPS), else None.
_SHARED: contextvars.ContextVar = contextvars.ContextVar("text_model_shared_lookups", default=None)


# addresses: {Ref: RefAddress} (AddressResolver.resolve_many); hits: the resources that point into a ref
# (topics.TargetHits); versions, editions: the version rows of a work and the editions with text at a place
# (versions.version_rows, editions_with_text); works: a work's stored availability (availability._work_rows)
SHARED_LOOKUPS = ("addresses", "hits", "versions", "editions", "works")


def shared() -> dict | None:
    """The lookups shared in this scope, or None: outside a scope, and while a write unit is open on this thread (its
    reads see rows that are not committed, and change as it writes)."""
    return None if write_unit.current() is not None else _SHARED.get()


def clear_shared_lookups():
    """Forget what the active scope has read: after every write unit (write_unit.clear_repository_caches)."""
    for lookups in (_SHARED.get() or {}).values():
        lookups.clear()


@contextlib.contextmanager
def shared_lookups():
    """While active (one read request that asks the same things several times: `/api/related`, the old text endpoints),
    what SHARED_LOOKUPS names is read once. A write made inside through a write unit is seen: nothing is shared while
    the unit is open, and what was read before it is forgotten when it ends. Writes of other threads and processes
    are not: a scope lasts one request."""
    # nested: the outer one stays
    token = _SHARED.set({name: {} for name in SHARED_LOOKUPS}) if _SHARED.get() is None else None
    try:
        yield
    finally:
        if token is not None:
            _SHARED.reset(token)


class AddressResolver:
    """Maps between Sefaria refs and the relational address. `connection` is any DB-API connection to the text model
    database (a psycopg2 connection, or Django's `connections["text_model"]`, the default). `queries` counts the SQL
    statements run, for measuring."""

    def __init__(self, connection=None):
        self.connection = connection if connection is not None else _default_connection()
        self.queries = 0

    def _fetch(self, sql, params) -> list:
        self.queries += 1
        with self.connection.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall()

    # ---- Ref -> address ----------------------------------------------------------------------------------------

    def resolve(self, oref) -> RefAddress:
        """The address of one Sefaria `Ref`: 2 queries (3 for a dictionary ref)."""
        return self.resolve_many([oref])[0]

    def resolve_many(self, orefs) -> list[RefAddress]:
        """Addresses of many refs, in input order: at most 3 queries in all (node paths, dictionary entries,
        placements), however many refs; none for a ref resolved before inside `shared_lookups`."""
        lookups = shared()
        if lookups is None:
            return self._resolve_many(orefs)
        known, orefs = lookups["addresses"], list(orefs)
        missing = [o for o in dict.fromkeys(orefs) if o not in known]
        if missing:
            known.update(zip(missing, self._resolve_many(missing), strict=True))
        return [known[o] for o in orefs]

    def _resolve_many(self, orefs) -> list[RefAddress]:
        requests = [self._request(o) for o in orefs]
        live = [r for r in requests if r.reason is None]
        self._find_nodes(live)
        live = [r for r in live if r.reason is None]
        self._dictionary_bounds([r for r in live if r.headword is not None])
        live = [r for r in live if r.reason is None]
        placements = self._placements(live)
        out = []
        for r in requests:
            if r.reason is not None:
                out.append(
                    RefAddress(
                        r.tref,
                        UNRESOLVED,
                        r.found.get("work_id"),
                        r.found.get("structure_id"),
                        r.found.get("node_id"),
                        reason=r.reason,
                    )
                )
                continue
            out.append(
                RefAddress(
                    r.tref,
                    r.kind,
                    r.found["work_id"],
                    r.found["structure_id"],
                    r.found["node_id"],
                    tuple(placements.get(id(r), ())),
                )
            )
        return out

    def _request(self, oref) -> _Request:
        from sefaria.model.schema import DictionaryEntryNode, JaggedArrayNode, SchemaNode

        try:
            tref = oref.normal()
        except Exception:
            tref = getattr(oref, "tref", repr(oref))
        node = oref.index_node
        title = oref.index.title
        if isinstance(node, DictionaryEntryNode):
            sections, to_sections = list(oref.sections), list(oref.toSections)
            kind = SECTION if not sections else (SEGMENT if sections == to_sections else RANGE)
            return _Request(
                tref,
                kind,
                title,
                path=node_positions(node.parent),
                headword=node.word,
                seg_lo=sections[0] if sections else None,
                seg_hi=to_sections[0] if to_sections else None,
            )
        if oref.is_range() and oref.starting_ref().index_node is not oref.ending_ref().index_node:
            return _Request(tref, UNRESOLVED, title, reason="cross_node_range")
        if isinstance(node, JaggedArrayNode):
            depth = node.depth
            sections, to_sections = tuple(oref.sections), tuple(oref.toSections)
            if not sections:
                return _Request(tref, NODE, title, path=node_positions(node), subtree=True)
            offsets = getattr(node, "index_offsets_by_depth", None)
            lo = displayed(sections, offsets)
            hi = displayed(to_sections, offsets)
            if sections == to_sections:
                kind = SEGMENT if len(sections) == depth else SECTION
            else:
                kind = RANGE
            return _Request(tref, kind, title, path=node_positions(node), lo=lo, hi=hi + (MAX_INT,) * (depth - len(hi)))
        if isinstance(node, SchemaNode) or getattr(node, "children", None):
            return _Request(tref, NODE, title, path=node_positions(node), subtree=True)
        return _Request(tref, UNRESOLVED, title, reason=f"unsupported_node_{type(node).__name__}")

    def _find_nodes(self, requests):
        """Fills `found` (work, structure, node) of each request; sets `reason` when the work or node is missing."""
        if not requests:
            return
        keys = list(range(len(requests)))
        rows = self._fetch(
            _PATH_SQL,
            (
                keys,
                [r.title for r in requests],
                [r.struct_name for r in requests],
                [_path_text(r.path) for r in requests],
            ),
        )
        by_key = {k: (work_id, sid, nid, kind, complete) for k, work_id, sid, nid, kind, complete in rows}
        for k, r in enumerate(requests):
            hit = by_key.get(k)
            if hit is None:
                r.reason = "work_not_found"
                continue
            work_id, sid, nid, kind, complete = hit
            r.found = {"work_id": work_id, "structure_id": sid, "node_id": nid if complete else None}
            if not complete:
                r.reason = "node_not_found"
            elif r.headword is not None and kind != "dictionary":
                r.reason = "not_a_dictionary_node"

    def _placements(self, requests) -> dict:
        """id(request) -> placements. A node with more than WHOLE_NODE_THRESHOLD range requests is read once and cut
        here (placements of a node are in address order, so by bisection)."""
        if not requests:
            return {}
        groups = defaultdict(list)
        for r in requests:
            groups[(r.found["node_id"], r.subtree)].append(r)
        inputs, targets = [], []
        for (node_id, subtree), rs in groups.items():
            if not subtree and len(rs) > WHOLE_NODE_THRESHOLD:
                inputs.append((node_id, None, None, False))
                targets.append(rs)
            else:
                for r in rs:
                    inputs.append((node_id, r.lo, r.hi, subtree))
                    targets.append(r)
        rows = self._fetch(
            _PLACEMENTS_SQL,
            (
                list(range(len(inputs))),
                [i[0] for i in inputs],
                [None if i[1] is None else _path_text(i[1]) for i in inputs],
                [None if i[2] is None else _path_text(i[2]) for i in inputs],
                [i[3] for i in inputs],
            ),
        )
        by_key = defaultdict(list)
        for k, chunk_id, node_id, address, ordinal in rows:
            by_key[k].append(Placement(chunk_id, node_id, tuple(address), ordinal))
        out = {}
        for k, target in enumerate(targets):
            found = by_key.get(k, [])
            if not isinstance(target, list):
                out[id(target)] = found
                continue
            addresses = [p.address for p in found]
            in_order = all(a < b for a, b in zip(addresses, addresses[1:]))
            for r in target:
                if in_order:
                    out[id(r)] = found[bisect_left(addresses, r.lo) : bisect_right(addresses, r.hi)]
                else:
                    out[id(r)] = [p for p in found if r.lo <= p.address <= r.hi]
        return out

    def _dictionary_bounds(self, requests):
        """Turns dictionary requests into address ranges under the dictionary node: (entry position, segments)."""
        if not requests:
            return
        rows = self._fetch(
            _ENTRIES_SQL,
            (list(range(len(requests))), [r.found["node_id"] for r in requests], [r.headword for r in requests]),
        )
        positions = dict(rows)
        for k, r in enumerate(requests):
            if k not in positions:
                r.reason = "dictionary_entry_not_found"
                continue
            r.lo = (positions[k], r.seg_lo or 1)
            r.hi = (positions[k], r.seg_hi if r.seg_hi is not None else MAX_INT)

    def find_nodes(self, items) -> list[int | None]:
        """Node ids for (work title, alt structure name or None for the schema, position path) items: 1 query."""
        requests = [_Request("", NODE, title, struct_name=name, path=tuple(path)) for title, name, path in items]
        self._find_nodes(requests)
        return [r.found.get("node_id") if r.reason is None else None for r in requests]

    # ---- chunk / anchor -> ref ---------------------------------------------------------------------------------

    def chunk_refs(self, chunk_ids) -> dict[int, str | None]:
        """Normal-form segment ref of each chunk (its placement in the canonical structure), None for an unknown
        chunk: 2 queries, 3 when dictionary chunks are among them."""
        chunk_ids = list(dict.fromkeys(chunk_ids))
        placed = self._chunk_placements(chunk_ids)
        names = self._namer([p.node_id for p in placed.values()])
        names.load_headwords([(p.node_id, p.address[0]) for p in placed.values()])
        return {c: (names.segment(placed[c]) if c in placed else None) for c in chunk_ids}

    def chunk_ref(self, chunk_id: int) -> str | None:
        return self.chunk_refs([chunk_id])[chunk_id]

    def range_ref(self, start_chunk_id: int, end_chunk_id: int) -> str | None:
        """Normal form of the segment range from one chunk to another (same node)."""
        placed = self._chunk_placements([start_chunk_id, end_chunk_id])
        if start_chunk_id not in placed or end_chunk_id not in placed:
            return None
        names = self._namer([placed[start_chunk_id].node_id, placed[end_chunk_id].node_id])
        names.load_headwords([(p.node_id, p.address[0]) for p in placed.values()])
        return names.range(placed[start_chunk_id], placed[end_chunk_id])

    def anchor_refs(self, anchor_ids) -> dict[int, str | None]:
        """Ref string of each anchor: a whole node, a section (the common address of its first and last chunk), or a
        segment range. 3 queries (4 with dictionary chunks). An anchor does not record whether a range began and ended
        on whole sections, so `Genesis 1-2` comes back as `Genesis 1:1-2:25`; ranges are clamped to text (complete-model
        4.1), so the ends are the first and last segment with text."""
        rows = self._fetch(_ANCHORS_SQL, (list(anchor_ids),))
        chunks = [c for _, _, _, s, e in rows for c in (s, e) if c is not None]
        placed = self._chunk_placements(chunks)
        names = self._namer([p.node_id for p in placed.values()] + [n for _, _, n, _, _ in rows if n is not None])
        names.load_headwords([(p.node_id, p.address[0]) for p in placed.values()])
        out = dict.fromkeys(anchor_ids)
        for anchor_id, kind, node_id, start, end in rows:
            if kind == "node":
                out[anchor_id] = names.full_title(node_id)
            elif start in placed and end in placed:
                a, b = placed[start], placed[end]
                out[anchor_id] = names.section(a, b) if kind == "section" else names.range(a, b)
        return out

    def refs_for(self, chunk_ids, anchors) -> tuple[dict, dict]:
        """(chunk_id -> segment ref, anchor_id -> ref) in one pass, for anchors already read as (anchor_id, kind,
        node_id, start_chunk_id, end_chunk_id) rows: 2 queries for any number (3 with dictionary chunks). Same forms
        as `chunk_refs` and `anchor_refs`."""
        chunk_ids = list(dict.fromkeys(chunk_ids))
        anchors = list(anchors)
        wanted = chunk_ids + [c for _, _, _, s, e in anchors for c in (s, e) if c is not None]
        placed = self._chunk_placements(list(dict.fromkeys(wanted)))
        names = self._namer([p.node_id for p in placed.values()] + [n for _, _, n, _, _ in anchors if n is not None])
        names.load_headwords([(p.node_id, p.address[0]) for p in placed.values()])
        chunks = {c: (names.segment(placed[c]) if c in placed else None) for c in chunk_ids}
        out = {}
        for anchor_id, kind, node_id, start, end in anchors:
            if kind == "node":
                out[anchor_id] = names.full_title(node_id)
            elif start in placed and end in placed:
                a, b = placed[start], placed[end]
                out[anchor_id] = names.section(a, b) if kind == "section" else names.range(a, b)
            else:
                out[anchor_id] = None
        return chunks, out

    def _chunk_placements(self, chunk_ids) -> dict[int, Placement]:
        if not chunk_ids:
            return {}
        rows = self._fetch(_CHUNK_PLACEMENTS_SQL, (list(chunk_ids),))
        return {c: Placement(c, n, tuple(a), o, sid) for c, n, a, o, sid in rows}

    def _namer(self, node_ids) -> _Namer:
        """A namer for the nodes and their ancestors. Their rows are kept per process (`_NODE_ROWS`; nodes are library
        metadata, which the Postgres face does not write: a later write slice must drop the entries it changes, as for
        `text_content.work_layout`): 1 statement for the nodes not read before, none when all were."""
        node_ids = list(dict.fromkeys(n for n in node_ids if n is not None))
        missing = [n for n in node_ids if n not in _NODE_ROWS]
        if missing:
            if len(_NODE_ROWS) > NODE_CACHE_SIZE:
                _NODE_ROWS.clear()
            for row in self._fetch(_NODES_SQL, (missing,)):
                _NODE_ROWS[row[0]] = row
        rows, seen = [], set()
        for n in node_ids:
            while n is not None and n not in seen and n in _NODE_ROWS:
                seen.add(n)
                rows.append(_NODE_ROWS[n])
                n = _NODE_ROWS[n][1]
        return _Namer(self, rows)

    # ---- alternative structures --------------------------------------------------------------------------------

    @staticmethod
    def _alt_bounds(start, end, resolved_end) -> tuple | None:
        """(low, high) addresses a reference node covers in its target node: its written addresses, the end padded so
        that every deeper address under it is inside, and extended to the resolved end chunk where a ruling widened
        the range. None for a whole node."""
        if start is None:
            return None
        high = (*end, *(MAX_INT,) * 8)
        if resolved_end is not None and tuple(resolved_end) > high:
            high = tuple(resolved_end)
        return tuple(start), high

    def alt_refs(self, chunk_ids, structure_id: int) -> dict[int, list[AltPosition]]:
        """For each chunk, the reference nodes of the alternative structure `structure_id` that contain it (outermost
        first), each with the ref Sefaria parses for it (`Genesis, Bereshit`, `Genesis, Bereshit 2`). A node contains
        a chunk placed in its target node between its addresses (`_alt_bounds`), or anywhere under a whole target node.
        Chunk placements, the structure's reference nodes, then their names and the chunks' ancestors: 3 queries."""
        chunk_ids = list(dict.fromkeys(chunk_ids))
        placed = self._chunk_placements(chunk_ids)
        alt_rows = self._fetch(_ALT_NODES_SQL, (structure_id,))
        names = self._namer([r[0] for r in alt_rows] + [p.node_id for p in placed.values()])
        entries = [(node_id, target, self._alt_bounds(s, e, r)) for node_id, target, s, e, r in alt_rows]
        out = {}
        for c in chunk_ids:
            p = placed.get(c)
            hits = []
            if p is not None:
                ancestors = set(names.ancestors(p.node_id))
                for node_id, target, bounds in entries:
                    if bounds is None:
                        inside = target in ancestors
                    else:
                        inside = target == p.node_id and bounds[0] <= p.address <= bounds[1]
                    if inside:
                        hits.append(AltPosition(node_id, names.alt_ref(node_id), names.depth(node_id) - 1))
            out[c] = sorted(hits, key=lambda h: (h.depth, h.node_id))
        return out

    def alt_node_addresses(self, node_ids) -> dict[int, tuple]:
        """Placements a reference node covers: those of its target node between its addresses (`_alt_bounds`), or the
        whole target node; empty when that has no text. 2 queries for any number of nodes."""
        requests, owners = [], []
        for node_id, target, start, end, resolved_end in self._fetch(_ALT_BOUNDS_SQL, (list(node_ids),)):
            bounds = self._alt_bounds(start, end, resolved_end)
            r = _Request("", NODE if bounds is None else RANGE, subtree=bounds is None)
            r.found = {"node_id": target}
            if bounds is not None:
                r.lo, r.hi = bounds
            requests.append(r)
            owners.append(node_id)
        placements = self._placements(requests)
        out = dict.fromkeys(node_ids, ())
        for node_id, r in zip(owners, requests):
            out[node_id] = tuple(placements.get(id(r), ()))
        return out

    # ---- index_offsets_by_depth --------------------------------------------------------------------------------

    def index_offsets_by_depth(self, node_id: int) -> dict | None:
        """The stored `index_offsets_by_depth` of a jagged-array node, exactly as MongoDB has it (Decided 37), or None
        when the node has none: 1 query."""
        rows = self._fetch("SELECT index_offsets_by_depth FROM jagged_array_node WHERE node_id = %s", (node_id,))
        return rows[0][0] if rows else None


class _Namer:
    """Builds ref strings from node rows (a node and all its ancestors)."""

    def __init__(self, resolver: AddressResolver, rows):
        self.resolver = resolver
        self.nodes = {}
        for node_id, parent_id, position, kind, is_default, work_title, title, levels, number, child_type in rows:
            self.nodes[node_id] = {
                "parent": parent_id,
                "position": position,
                "kind": kind,
                "default": is_default,
                "work": work_title,
                "title": title or "",
                "levels": list(levels or []),
                "number": number,
                "child_type": child_type,
            }
        self.headwords = {}
        self._full = {}

    def load_headwords(self, pairs):
        pairs = [(n, pos) for n, pos in pairs if self.nodes.get(n, {}).get("kind") == "dictionary"]
        if not pairs:
            return
        pairs = list(dict.fromkeys(pairs))
        rows = self.resolver._fetch(_HEADWORDS_SQL, ([n for n, _ in pairs], [p for _, p in pairs]))
        for node_id, pos, headword in rows:
            self.headwords[(node_id, pos)] = headword

    def ancestors(self, node_id):
        n = node_id
        while n is not None:
            yield n
            n = self.nodes[n]["parent"]

    def depth(self, node_id) -> int:
        return sum(1 for _ in self.ancestors(node_id)) - 1

    def full_title(self, node_id) -> str:
        """Sefaria's `SchemaNode.full_title("en")`: a root is the work title, a default node takes its parent's."""
        if node_id not in self._full:
            n = self.nodes[node_id]
            if n["parent"] is None:
                value = n["work"]
            elif n["default"]:
                value = self.full_title(n["parent"])
            else:
                value = f"{self.full_title(n['parent'])}, {n['title']}"
            self._full[node_id] = value
        return self._full[node_id]

    def _entry(self, p: Placement) -> str:
        return f"{self.full_title(p.node_id)}, {self.headwords.get((p.node_id, p.address[0]), '?')}"

    def segment(self, p: Placement) -> str:
        n = self.nodes[p.node_id]
        if n["kind"] == "dictionary":
            return f"{self._entry(p)} {p.address[1]}"
        return format_ref(self.full_title(p.node_id), n["levels"], p.address)

    def range(self, a: Placement, b: Placement) -> str | None:
        if a.node_id != b.node_id:
            return None
        n = self.nodes[a.node_id]
        if n["kind"] == "dictionary":
            if a.address[0] != b.address[0]:
                return None
            if a.address == b.address:
                return self.segment(a)
            return f"{self._entry(a)} {a.address[1]}-{b.address[1]}"
        return format_ref(self.full_title(a.node_id), n["levels"], a.address, b.address)

    def section(self, a: Placement, b: Placement) -> str | None:
        """The section both placements are in (the longest common address prefix, one level above segments at most)."""
        if a.node_id != b.node_id:
            return None
        n = self.nodes[a.node_id]
        if n["kind"] == "dictionary":
            return self._entry(a) if a.address[0] == b.address[0] else None
        common = []
        for x, y in zip(a.address[:-1], b.address[:-1]):
            if x != y:
                break
            common.append(x)
        return format_ref(self.full_title(a.node_id), n["levels"], common)

    def alt_ref(self, node_id) -> str:
        """The ref Sefaria parses for an alternative-structure node: its full title, or for a numbered child of a
        leaf, the leaf's full title and the child's position (Sefaria's `ArrayMapNode.get_ref_from_sections` is
        positional: it ignores `address_number`) in the leaf's address type, as digits where that type cannot parse
        its own label (Aliyah: "Second")."""
        from sefaria.model.schema import AddressType

        n = self.nodes[node_id]
        parent = self.nodes.get(n["parent"]) if n["parent"] is not None else None
        if parent is not None and parent["child_type"] and n["number"] is not None:
            at, number = parent["child_type"], n["position"] + 1
            label = _section_str([at], 0, number)
            try:
                parses = AddressType.to_class_by_address_type(at).toNumber("en", label) == number
            except Exception:
                parses = False
            return f"{self.full_title(n['parent'])} {label if parses else number}"
        return self.full_title(node_id)


# ---- module-level convenience (Django's `text_model` connection) ---------------------------------------------------


def resolve_ref(oref) -> RefAddress:
    return AddressResolver().resolve(oref)


def resolve_refs(orefs) -> list[RefAddress]:
    return AddressResolver().resolve_many(orefs)


def chunk_refs(chunk_ids) -> dict[int, str | None]:
    return AddressResolver().chunk_refs(chunk_ids)
