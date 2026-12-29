"""Text availability (domain `availability`): what MongoDB's `vstate` documents hold, computed from the relational
tables (complete-model.md section 7: `vstate` is not migrated; per-segment availability comes from CHUNK_EDITION and
PLACEMENT, the hand-set completeness flags from WORK).

A state document has today's shape (`VersionState`):

* `content`: per jagged-array leaf, `_en` / `_he` / `_all` with `availableTexts` (the number of versions with text
  at each segment, per legacy language bucket, which equals the edition's direction), `availableCounts`,
  `percentAvailable`, `textComplete`, `completenessPercent`, `shape`...; per structure node the aggregates. The
  numbers are computed by VersionState's own code (`_content_node_visitor`, `_aggregate_structure_state`) from
  per-segment counts read here, so only the counting differs from Mongo: Mongo summed each version's mask of its
  stored array; here a segment counts the editions with a CHUNK_EDITION row there.
* `flags`: WORK.is_complete_he / is_complete_en (heComplete / enComplete) and WORK.editorial_flags.
* `first_section_ref`: the section of the first placement with text, in schema order.
* `linksCount` is links data (the links domain stays on MongoDB): `VersionState` computes it from the link set when
  it is read, never stored here.

Counting is one statement per work over its placements (`segment_counts`); see `docs/text-data-model/
schema-reference.md` ("Availability: computed, materialised, or in memory") for the choice and its measurements.
"""

from __future__ import annotations

import json
from collections import defaultdict

from text_model.repository import library_docs, text_content
from text_model.repository.addresses import shared
from text_model.repository.mongo_face import (
    Collection,
    Cursor,
    UnsupportedQuery,
    _query_fields,
    _sort_key,
    matches,
)

_COUNTS_SQL = """
SELECT p.node_id, p.address_numbers,
       count(*) FILTER (WHERE e.direction = 'ltr'), count(*) FILTER (WHERE e.direction = 'rtl')
FROM placement p JOIN chunk_edition ce ON ce.chunk_id = p.chunk_id JOIN edition e ON e.edition_id = ce.edition_id
WHERE p.node_id = ANY(%s)
GROUP BY p.node_id, p.address_numbers
"""


_MATERIALISED_SQL = """
SELECT node_id, addresses, ltr_editions, rtl_editions FROM text_availability_node WHERE node_id = ANY(%s)
"""

# Where per-segment counts come from: "materialised" (the text_availability_node table, migrations 0009 and 0019; the
# default) or "computed" (aggregate placements x chunk-editions on every read). Both give the same rows; the second is
# kept for measuring (schema-reference.md, "Availability") and as the statement the table is made of.
COUNT_SOURCE = "materialised"

# The rows of text_availability_node as derived from the base tables ({where}: nothing, or a filter on p.node_id).
_NODE_ROWS_SQL = """
SELECT node_id,
       array_agg(address_numbers ORDER BY address_numbers) AS addresses,
       array_agg(ltr_editions ORDER BY address_numbers) AS ltr_editions,
       array_agg(rtl_editions ORDER BY address_numbers) AS rtl_editions
FROM (
    SELECT p.node_id, p.address_numbers,
           count(*) FILTER (WHERE e.direction = 'ltr')::integer AS ltr_editions,
           count(*) FILTER (WHERE e.direction = 'rtl')::integer AS rtl_editions
    FROM placement p
    JOIN jagged_array_node j ON j.node_id = p.node_id
    JOIN chunk_edition ce ON ce.chunk_id = p.chunk_id
    JOIN edition e ON e.edition_id = ce.edition_id
    {where}
    GROUP BY p.node_id, p.address_numbers
) segments
GROUP BY node_id
"""
_NODE_ROWS_INSERT = "INSERT INTO text_availability_node (node_id, addresses, ltr_editions, rtl_editions) "
# nodes whose stored row is not what the base tables give now (a missing or a superfluous row included)
_NODE_ROWS_DIFFER_SQL = f"""
WITH derived AS ({_NODE_ROWS_SQL.format(where="")}),
     stored AS (SELECT node_id, addresses, ltr_editions, rtl_editions FROM text_availability_node)
SELECT DISTINCT node_id FROM (
    (SELECT * FROM derived EXCEPT SELECT * FROM stored) UNION ALL (SELECT * FROM stored EXCEPT SELECT * FROM derived)
) differing ORDER BY node_id
"""


def rebuild_node_rows(execute, work_ids=None) -> None:
    """Rewrite text_availability_node from the base tables: the rows of the jagged-array nodes of the works `work_ids`
    (what a write does, inside its unit), or every row (None: what a load does at the end of its run). `execute(sql,
    params)` runs a statement on the caller's connection; the caller commits. 2 statements either way (+ 1 for the
    node ids of the works)."""
    if work_ids is None:
        execute("DELETE FROM text_availability_node", None)
        execute(_NODE_ROWS_INSERT + _NODE_ROWS_SQL.format(where=""), None)
        return
    nodes = "SELECT n.node_id FROM node n JOIN structure s ON s.structure_id = n.structure_id WHERE s.work_id = ANY(%s)"
    execute(f"DELETE FROM text_availability_node WHERE node_id IN ({nodes})", (list(work_ids),))
    execute(
        _NODE_ROWS_INSERT + _NODE_ROWS_SQL.format(where=f"WHERE p.node_id IN ({nodes})"),
        (list(work_ids),),
    )


def node_rows_differing(reader) -> list[int]:
    """Node ids whose row in text_availability_node is not what the base tables give now (empty when it is right)."""
    return [node_id for (node_id,) in reader.fetch(_NODE_ROWS_DIFFER_SQL)]


def _count_source(source):
    """`source`, else "computed" while a write unit is open on this thread (its writes reach the table only when the
    unit rewrites its rows, before the commit: text_model.repository.write_derived), else COUNT_SOURCE."""
    if source:
        return source
    from text_model.repository.write_unit import current

    return "computed" if current() is not None else COUNT_SOURCE


def segment_counts(reader, node_ids, source=None) -> dict:
    """{node_id: [(address, ltr editions, rtl editions)]} for the jagged-array nodes `node_ids`: 1 statement."""
    out = defaultdict(list)
    if not node_ids:
        return out
    if _count_source(source) == "computed":
        for node_id, address, ltr, rtl in reader.fetch(_COUNTS_SQL, (list(node_ids),)):
            out[node_id].append((tuple(address), ltr, rtl))
        return out
    for node_id, addresses, ltr, rtl in reader.fetch(_MATERIALISED_SQL, (list(node_ids),)):
        out[node_id] = [(tuple(a), l, r) for a, l, r in zip(addresses, ltr, rtl)]
    return out


def count_array(items, depth: int):
    """A JaggedIntArray store from (raw position, count) items with count > 0: 0 at empty segments, [] above.

    An item shorter than `depth` is a string where a section belongs (Decided 54; `raw_indices` stops at its 0 padding). MongoDB sums the versions' masks
    with `JaggedIntArray._add`, which treats a number met by a list as an empty list: such a string counts at its
    position only when no version has text below it. Both orders of the items give that result."""
    root: list = []
    for raw, count in items:
        cur = root
        for level, pos in enumerate(raw):
            last = level == len(raw) - 1
            while len(cur) <= pos:
                cur.append(0 if level == depth - 1 else [])
            if last:
                if not (isinstance(cur[pos], list) and cur[pos]):  # text below it wins
                    cur[pos] = count
            else:
                if not isinstance(cur[pos], list):  # a section-level count met by text below it
                    cur[pos] = []
                cur = cur[pos]
    return root


class NodeCounts:
    """Per-bucket count arrays of a work's jagged-array leaves, keyed by schema key path."""

    def __init__(self, layout, counts):
        self.arrays = {}
        for node in layout.jagged_nodes():
            rows = counts.get(node.node_id, [])
            raw = [(text_content.raw_indices(a, node.offsets), ltr, rtl) for a, ltr, rtl in rows]
            self.arrays[node.path] = {
                "en": count_array([(r, ltr) for r, ltr, _ in raw if ltr], node.depth),
                "he": count_array([(r, rtl) for r, _, rtl in raw if rtl], node.depth),
            }

    def array(self, snode, lang):
        """The count array of the schema node `snode` for the bucket `lang`."""
        entry = self.arrays.get(tuple(snode.version_address()))
        return [] if entry is None else entry[lang]


# ---------------------------------------------------------------------------------------------------------------------
# state documents
# ---------------------------------------------------------------------------------------------------------------------

_WORKS_SQL = """
SELECT w.work_id, w.title, w.is_complete_he, w.is_complete_en, w.editorial_flags FROM work w {where}
"""

# The same, with the work's stored state (work_availability_state, derived data, Decided 57) when it has one.
_WORKS_WITH_STATE_SQL = """
SELECT w.work_id, w.title, w.is_complete_he, w.is_complete_en, w.editorial_flags,
       s.work_id IS NOT NULL, s.content, s.first_section_ref
FROM work w LEFT JOIN work_availability_state s ON s.work_id = w.work_id {where}
"""

# Read the stored state documents (the default) or compute every one from the view on each read (as before Decided
# 56; kept for measuring, and as what the stored rows are checked against).
STATE_SOURCE = "stored"
# Works whose state was computed on a read because they had no stored row (the stored rows were not refreshed after a
# load that added them): counted, for the consistency check and the tests.
COMPUTED_ON_READ: dict = {}


def _flags(he, en, editorial):
    flags = {}
    if he is not None:
        flags["heComplete"] = he
    if en is not None:
        flags["enComplete"] = en
    if editorial:
        flags.update(json.loads(editorial) if isinstance(editorial, str) else editorial)
    return flags


def _work_rows(reader, titles, with_state=False):
    """(work_id, title, he, en, editorial[, has stored state, content, first_section_ref]) rows: 1 statement; inside
    `addresses.shared_lookups` none for a work read before (the content is shared: see `_own_dicts`)."""
    sql = _WORKS_WITH_STATE_SQL if with_state else _WORKS_SQL
    if titles is None:
        return reader.fetch(sql.format(where=""))
    sql = sql.format(where="WHERE w.title = ANY(%s)")
    lookups = shared()
    if lookups is None:
        return reader.fetch(sql, (list(titles),))
    known, titles = lookups["works"], list(dict.fromkeys(titles))
    missing = [title for title in titles if (title, with_state) not in known]
    if missing:
        read = {row[1]: row for row in reader.fetch(sql, (missing,))}
        known.update({(title, with_state): read.get(title) for title in missing})
    return [row for title in titles if (row := known[(title, with_state)]) is not None]


def _own_dicts(value):
    """A state document whose dicts are the caller's own (a VersionState changes its content's dicts when it is
    refreshed). The count arrays in it are shared: they are read, never changed (JaggedIntArray over them only counts),
    and copying those of a long book for every node of its alternative structure took longer than the rest."""
    return {k: _own_dicts(v) if isinstance(v, dict) else v for k, v in value.items()}


def _needed(projection):
    """(top-level fields wanted, content key paths wanted or None for the whole content)."""
    if projection is None:
        return None, None
    if not isinstance(projection, dict) or any(v not in (1, True) for v in projection.values()):
        raise UnsupportedQuery(f"vstate projection {projection!r} is not supported on Postgres (inclusion only)")
    top = {k.split(".")[0] for k in projection}
    content_paths = []
    for k in projection:
        parts = k.split(".")
        if parts[0] == "content":
            if len(parts) == 1:
                return top, None
            content_paths.append(parts[1:])
    return top, content_paths


def _project(doc, projection):
    if projection is None:
        return doc

    def pick(value, paths):
        if any(len(p) == 0 for p in paths):
            return value
        if not isinstance(value, dict):
            return value
        out = {}
        groups = defaultdict(list)
        for p in paths:
            groups[p[0]].append(p[1:])
        for key, sub in groups.items():
            if key in value:
                out[key] = pick(value[key], sub)
        return out

    return pick(doc, [k.split(".") for k in projection] + [["_id"]])


# A source of state documents used instead of Postgres while a parity-suite oracle is active (sefaria/tests/parity/
# oracles.py: MongoDB's stored state); an object with `documents(query, projection)` and `toc_lookup()`. Empty in the
# application.
STATE_OVERRIDE: list = []


def state_documents(titles=None, projection=None, query=None) -> list[dict]:
    """State documents of the works named `titles` (all works when None), restricted to what `projection` asks for.

    The content and first section of a work are its stored row in `work_availability_state` (derived data, built by
    VersionState's own code from `text_availability_node`; Decided 57): 1 statement for the works and their rows. A
    work without a row (the rows were not rebuilt after a load) is computed from the view, as before Decided 57: only
    the content nodes a projection names are counted (one statement per work), and `first_section_ref` is one
    statement per work when the content is not built anyway."""
    from sefaria.model import library
    from sefaria.model.version_state import postgres_state_content

    reader = library_docs.Reader()
    top, content_paths = _needed(projection)
    wants_content = top is None or "content" in top
    wants_first = top is None or "first_section_ref" in top
    use_stored = STATE_SOURCE == "stored" and (wants_content or wants_first)
    docs = []
    for work_id, title, he, en, editorial, *stored in _work_rows(reader, titles, with_state=use_stored):
        doc = {"_id": library_docs.synthetic_id("vstate", work_id), "title": title, "flags": _flags(he, en, editorial)}
        if query and not matches(doc, {k: v for k, v in query.items() if k in ("title", "flags", "_id")}):
            continue
        if wants_content or wants_first:
            try:
                index = library.get_index(title)
            except Exception:  # noqa: BLE001 -- a work the library does not load has no state (as no Index in Mongo)
                continue
            if stored and stored[0]:
                if wants_content:
                    doc["content"] = stored[1]
                if wants_first:
                    doc["first_section_ref"] = stored[2]
                projected = _project(doc, projection)
                docs.append(projected if shared() is None else _own_dicts(projected))
                continue
            if use_stored:
                COMPUTED_ON_READ[title] = COMPUTED_ON_READ.get(title, 0) + 1
            layout = text_content.work_layout(reader, work_id)
            if wants_content:
                content, first = postgres_state_content(reader, index, layout, content_paths, wants_first)
                doc["content"] = content
                if wants_first:
                    doc["first_section_ref"] = first
            else:
                doc["first_section_ref"] = first_section_refs(reader, [(title, work_id)]).get(title)
        docs.append(_project(doc, projection))
    sheet = library_docs.SHEET_INDEX["title"]
    if titles is None or sheet in titles:
        # the code-level Sheet index (no work row, sheets stay in MongoDB): the state of a text without versions
        doc = {"_id": library_docs.synthetic_id("vstate", "Sheet"), "title": sheet, "flags": {}}
        if not query or matches(doc, {k: v for k, v in query.items() if k in ("title", "flags", "_id")}):
            if top is None or "content" in top or "first_section_ref" in top:
                from sefaria.model.version_state import empty_state_content

                doc["content"] = empty_state_content(library.get_index(sheet))
                doc["first_section_ref"] = None
            docs.append(_project(doc, projection))
    return docs


# ---------------------------------------------------------------------------------------------------------------------
# stored state documents: build, write, check (derived data, Decided 57)
# ---------------------------------------------------------------------------------------------------------------------

_STATE_UPSERT_SQL = """
INSERT INTO work_availability_state (work_id, content, first_section_ref, computed_at)
SELECT * FROM unnest(%s::int[], %s::json[], %s::text[], %s::timestamptz[])
ON CONFLICT (work_id) DO UPDATE
SET content = excluded.content, first_section_ref = excluded.first_section_ref, computed_at = excluded.computed_at
"""


def computed_state(reader, work_id, title, lib=None) -> tuple[dict, str | None] | None:
    """(content, first_section_ref) of a work computed from `text_availability_node` with VersionState's own code, or
    None for a work the library does not load (it has no state, as without an Index in MongoDB)."""
    from sefaria.model.version_state import postgres_state_content

    if lib is None:
        from sefaria.model import library as lib
    try:
        index = lib.get_index(title)
    except Exception:  # noqa: BLE001 -- as state_documents
        return None
    return postgres_state_content(reader, index, text_content.work_layout(reader, work_id), None, True)


def _work_ids(reader, titles):
    if titles is None:
        return reader.fetch("SELECT work_id, title FROM work ORDER BY work_id")
    return reader.fetch("SELECT work_id, title FROM work WHERE title = ANY(%s) ORDER BY work_id", (list(titles),))


def rebuild_stored_states(reader, write_connection, titles=None, batch=200, log=None) -> dict:
    """Recompute the state of the works named `titles` (every work when None) from the view and write it to
    `work_availability_state` (rows of works that are gone go with them: ON DELETE CASCADE). Run after every refresh
    of `text_availability_node` (migration-runbook.md). Returns counters."""
    import datetime

    works = _work_ids(reader, titles)
    now = datetime.datetime.now(datetime.UTC)
    counts = {"works": len(works), "written": 0, "no_index": 0}
    pending = []

    def flush():
        if not pending:
            return
        with write_connection.cursor() as cur:
            cur.execute(_STATE_UPSERT_SQL, tuple(map(list, zip(*pending))))
        write_connection.commit()
        counts["written"] += len(pending)
        pending.clear()
        if log:
            log(f"stored states: {counts['written']:,} / {len(works):,}")

    without_index = []
    for work_id, title in works:
        found = computed_state(reader, work_id, title)
        if found is None:
            counts["no_index"] += 1
            without_index.append(work_id)
            continue
        content, first = found
        pending.append((work_id, json.dumps(content, ensure_ascii=False), first, now))
        if len(pending) >= batch:
            flush()
    flush()
    if without_index:  # no state, as state_documents serves none
        with write_connection.cursor() as cur:
            cur.execute("DELETE FROM work_availability_state WHERE work_id = ANY(%s)", (without_index,))
        write_connection.commit()
    return counts


def _normal(value):
    """The JSON form of a value (tuples as lists, keys as strings), so a computed state compares with a stored one."""
    return json.loads(json.dumps(value))


def check_stored_states(reader, titles=None) -> list[tuple]:
    """Stored state against the state recomputed from the view now, per work: [(title, what differs)], where what
    differs is `missing` (no stored row), `content`, `first_section_ref`, or `stale` (a row for a work the library
    does not load). Empty when every stored row is what the view gives today."""
    stored = {
        wid: (content, first)
        for wid, content, first in reader.fetch(
            "SELECT work_id, content, first_section_ref FROM work_availability_state"
        )
    }
    out = []
    for work_id, title in _work_ids(reader, titles):
        found = computed_state(reader, work_id, title)
        if found is None:
            if work_id in stored:
                out.append((title, "stale"))
            continue
        if work_id not in stored:
            out.append((title, "missing"))
            continue
        content, first = found
        if _normal(content) != stored[work_id][0]:
            out.append((title, "content"))
        if first != stored[work_id][1]:
            out.append((title, "first_section_ref"))
    return out


# ---------------------------------------------------------------------------------------------------------------------
# first sections (the TOC's lookup)
# ---------------------------------------------------------------------------------------------------------------------

# The first placed segment with text of each work under a jagged-array node of its canonical structure (a string
# placed where a section belongs, Decided 54, is not a segment; a placement whose text was removed by a write and is
# kept for the chunk's history, Decided 58, has no chunk-edition and is skipped), with the schema key path of its node
# (the root's key left out) and the node's offsets.
_FIRST_PLACEMENTS_SQL = """
WITH RECURSIVE first AS (
    SELECT s.work_id, f.node_id, f.address_numbers
    FROM structure s
    CROSS JOIN LATERAL (
        SELECT p.node_id, p.address_numbers FROM placement p
        WHERE p.structure_id = s.structure_id
          AND EXISTS (SELECT 1 FROM jagged_array_node j WHERE j.node_id = p.node_id)
          AND 0 <> ALL(p.address_numbers)
          AND EXISTS (SELECT 1 FROM chunk_edition ce WHERE ce.chunk_id = p.chunk_id)
        ORDER BY p.ordinal LIMIT 1
    ) f
    WHERE s.is_canonical {where}
), up AS (
    SELECT f.work_id, n.node_id, n.parent_id, n.node_key, 0 AS lvl FROM first f JOIN node n ON n.node_id = f.node_id
  UNION ALL
    SELECT up.work_id, n.node_id, n.parent_id, n.node_key, up.lvl + 1 FROM up JOIN node n ON n.node_id = up.parent_id
)
SELECT f.work_id, f.address_numbers, j.index_offsets_by_depth,
       (SELECT array_agg(up.node_key ORDER BY up.lvl DESC) FROM up WHERE up.work_id = f.work_id
          AND up.parent_id IS NOT NULL)
FROM first f JOIN jagged_array_node j ON j.node_id = f.node_id
"""


def first_placements(reader, work_ids=None) -> dict:
    """{work_id: (key path, address, offsets)} of each work's first segment with text: 1 statement."""
    if work_ids is None:
        rows = reader.fetch(_FIRST_PLACEMENTS_SQL.format(where=""))
    else:
        rows = reader.fetch(_FIRST_PLACEMENTS_SQL.format(where="AND s.work_id = ANY(%s)"), (list(work_ids),))
    out = {}
    for work_id, address, offsets, keys in rows:
        if isinstance(offsets, str):
            offsets = json.loads(offsets)
        out[work_id] = (tuple(keys or ()), tuple(address), offsets or None)
    return out


def first_section_ref_from(index, key_path, address, offsets):
    """VersionState._first_section_ref for a first segment: the section ref (the leaf itself for a depth-1 leaf), in
    normal form."""
    from sefaria.model.text import Ref

    leaf = index.nodes
    for key in key_path:
        leaf = next(c for c in leaf.children if c.key == key)
    raw = text_content.raw_indices(address, offsets)
    d = leaf.ref()._core_dict()
    d["toSections"] = d["sections"] = [s + 1 for s in raw[:-1]] if leaf.depth != 1 else []
    return Ref(_obj=d).normal()


def first_section_refs(reader, works, lib=None) -> dict:
    """{title: first_section_ref} for (title, work_id) pairs (None for a work without text): 1 statement."""
    if lib is None:
        from sefaria.model import library as lib
    found = first_placements(reader, [w for _, w in works])
    out = {}
    for title, work_id in works:
        hit = found.get(work_id)
        if hit is None:
            out[title] = None
            continue
        try:
            out[title] = first_section_ref_from(lib.get_index(title), *hit)
        except Exception:  # noqa: BLE001 -- the TOC skips a work whose ref cannot be built, as with a bad vstate
            out[title] = None
    return out


def toc_lookup(lib=None) -> dict:
    """What TocTree reads from every vstate document: {title: {first_section_ref, heComplete, enComplete}}: 2
    statements."""
    if STATE_OVERRIDE:
        return STATE_OVERRIDE[-1].toc_lookup()
    reader = library_docs.Reader()
    if STATE_SOURCE != "stored":
        works = _work_rows(reader, None)
        refs = first_section_refs(reader, [(title, work_id) for work_id, title, *_ in works], lib)
        return {
            title: {"first_section_ref": refs.get(title), "heComplete": bool(he), "enComplete": bool(en)}
            for _work_id, title, he, en, _ in works
        }
    # The first section of each work is in its stored state (work_availability_state, Decided 57: VersionState's own
    # first_section_ref, kept by every write and checked by `refresh_text_availability --check`), as MongoDB's
    # TocTree reads it from the stored vstate documents. Computed from the placements (one statement over every
    # structure: 2 s for the library) only for a work without a stored row.
    works = reader.fetch(_TOC_WORKS_SQL)
    missing = [(title, work_id) for work_id, title, _he, _en, stored, _first in works if not stored]
    computed = first_section_refs(reader, missing, lib) if missing else {}
    return {
        title: {
            "first_section_ref": first if stored else computed.get(title),
            "heComplete": bool(he),
            "enComplete": bool(en),
        }
        for _work_id, title, he, en, stored, first in works
    }


_TOC_WORKS_SQL = """
SELECT w.work_id, w.title, w.is_complete_he, w.is_complete_en, s.work_id IS NOT NULL, s.first_section_ref
FROM work w LEFT JOIN work_availability_state s ON s.work_id = w.work_id
"""


# ---------------------------------------------------------------------------------------------------------------------
# the read-only collection stand-in
# ---------------------------------------------------------------------------------------------------------------------


class VstateCursor(Cursor):
    def _materialize(self, with_trees=True):
        if self._docs is None:
            docs = self._collection.find_documents(self._query, self._proj)
            for field, direction in reversed(self._sort):
                docs = sorted(docs, key=_sort_key(field), reverse=direction == -1)
            docs = docs[self._skip :]
            if self._limit:
                docs = docs[: self._limit]
            self._docs = docs
        return self._docs

    def distinct(self, field):
        if field == "title":
            return [d["title"] for d in self._collection.find_documents(self._query, {"title": 1})]
        return super().distinct(field)


class VstateCollection(Collection):
    def __init__(self):
        super().__init__("vstate")

    def find(self, query=None, projection=None):
        return VstateCursor(self, query, projection)

    def find_documents(self, query, projection=None, with_trees=True):
        query = query or {}
        if STATE_OVERRIDE:
            return STATE_OVERRIDE[-1].documents(query, projection)
        if not isinstance(query, dict) or set(_query_fields(query)) - {"title", "flags", "_id"}:
            raise UnsupportedQuery(f"vstate query {query!r} is not supported on Postgres")
        cond = query.get("title")
        titles = None
        if isinstance(cond, str):
            titles = [cond]
        elif isinstance(cond, dict) and set(cond) == {"$in"}:
            titles = list(cond["$in"])
        return state_documents(titles, projection, query)
