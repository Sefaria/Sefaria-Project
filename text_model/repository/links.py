"""Links (domain `links`): what MongoDB's `links` documents hold, read from LINK, LINK_END, ANCHOR and LINK_END_DETAIL
(complete-model.md section 5).

How a ref finds its links. MongoDB matches the segment refs stored on each link (`expandedRefs0/1`, written when the
link was saved) against `Ref.regex()`. Here a link is found through what its end points at: a chunk among the ref's
chunks, a range or section anchor whose ordinal range overlaps the ref's (same structure), or a node anchor whose node
contains one of the ref's chunks. So the stated range is the truth: a link whose stored `expandedRefs` miss part of
its range is found for every segment of it (reports/links_expanded_refs.md counts how often that differs).

A link document is rebuilt in MongoDB's shape for the existing classes (`Link`, `LinkSet`, `get_links`):

* `refs`: the end's chunk as a segment ref, a section anchor as its section, a range anchor as the range between its
  first and last chunk (ranges are clamped to text, complete-model 4.1), a node anchor as the node's title; in the
  stored order (LINK_END.position).
* `expandedRefs0/1` (not stored): the segment refs of the chunks the end covers, in reading order.
* `availableLangs` (not stored): per end, `he` when every chunk of the end has text in a right-to-left edition, `en`
  when every chunk has text in a left-to-right one (the legacy language bucket is the edition's direction).
* `type`: the link type slug, `""` for none (Decided 43 merged the spellings). `auto`, `generated_by`, `score`,
  `inline_citation` (only when true), `inline_reference`.
* `source_text_oid`: the found-in edition as the Mongo id of its version in the citing work (EDITION_WORK.public_id).
* `charLevelData`: from LINK_END_DETAIL, the edition as `versionTitle`/`language`; character offsets count characters
  of the plain text (Decided 46); the positions in the rendered HTML string that MongoDB's documents hold are stored
  next to them as derived data (`html_start_offset` / `html_end_offset`, served_offsets.py, Decided 65) and
  converted here only for a row that has none. Offsets marked `offsets_not_converted` (MongoDB's HTML offsets the
  loader could not convert) are served as stored (Decided 57).
* `versions`/`displayedText` (essay links): the edition selector and display texts of LINK_END_DETAIL.
* `_id`: the integer link id (complete-model.md section 5, "Link ids").

Only the queries the code base sends are served: `LinkSet(ref)` (a `RefLinkQuery`), load by `_id`, and the
functions below that call sites use directly; any other query raises `UnsupportedQuery`, every write
`PostgresWriteNotImplemented`. Nothing here reads MongoDB.
"""

from __future__ import annotations

import re
from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from operator import itemgetter

from bson import ObjectId

from text_model.repository import library_docs
from text_model.repository.mongo_face import PostgresWriteNotImplemented, UnsupportedQuery

# A test-only hook (sefaria/tests/parity/link_oracle.py): while an object is pushed here, the documents and counts the
# face returns are passed through it, so a parity oracle can switch decided differences back to MongoDB's values.
# Empty in the application.
MONGO_FORMS: list = []

LANGS_CHECKED = ("he", "en")  # Link._set_available_langs order


class RefLinkQuery(dict):
    """The MongoDB query `LinkSet(ref)` sends (the `expandedRefs0/1` regex clauses), carrying the Ref it was built
    from, which is what the Postgres face reads."""

    def __init__(self, query: dict, oref):
        super().__init__(query)
        self.oref = oref


class RefClause(dict):
    """The MongoDB clause `Ref.ref_regex_query()` builds (an `$or` of `refs` regexes: a link with an end at the ref
    or below it), carrying the Ref, so the Postgres face can find the candidate links through the Ref's chunks."""

    def __init__(self, query: dict, oref):
        super().__init__(query)
        self.oref = oref


class LinksQuery(dict):
    """A MongoDB query of a call site that reads links through a function of this module on Postgres, carrying that
    function's arguments (the parity oracle runs the MongoDB query itself). As a `LinkSet` query, `kind` names the
    function: `starting_in_both` (`documents_starting_in_both(a, b)`)."""

    def __init__(self, query: dict, **params):
        super().__init__(query)
        self.params = params

    def documents(self) -> list[dict]:
        kind = self.params.get("kind")
        if kind == "starting_in_both":
            return documents_starting_in_both(self.params["a"], self.params["b"], mongo_query=self)
        if kind == "between_groups":
            reader = LinkReader()
            ids = link_ids_between_groups(self.params["a"], self.params["b"], self.params.get("positional", False))
            return _hooked_documents(self, reader.documents(reader.load(ids)))
        raise UnsupportedQuery(f"links query {kind!r} cannot be read as a LinkSet on Postgres")

    def count(self) -> int | None:
        """The number of links, without building them, where the function can say (None: count the documents)."""
        if self.params.get("kind") == "between_groups" and not MONGO_FORMS:
            return len(
                link_ids_between_groups(self.params["a"], self.params["b"], self.params.get("positional", False))
            )
        return None


# ---------------------------------------------------------------------------------------------------------------------
# rows
# ---------------------------------------------------------------------------------------------------------------------


@dataclass
class End:
    position: int
    chunk_id: int | None
    anchor_id: int | None
    kind: str  # chunk | range | section | node
    structure_id: int | None
    lo: int | None
    hi: int | None
    node_id: int | None
    start_chunk_id: int | None
    end_chunk_id: int | None
    work_id: int | None
    detail: tuple | None  # (edition_id, start, end, unit, selector, en, he)
    offsets_not_converted: bool = False  # the char offsets are MongoDB's HTML offsets, as stored (Decided 57)
    ref: str | None = None
    chunk_ids: list | None = None  # the chunks the end covers, in reading order
    expanded: list | None = None
    langs: list | None = None
    served: tuple | None = None  # (startChar, endChar) as served, stored (served_offsets.py); None: convert on read


@dataclass
class LinkRow:
    link_id: int
    type_slug: str | None
    auto: bool
    generated_by: str | None
    score: Decimal | None
    inline_citation: bool
    marker: object
    found_in_edition_id: int | None
    ends: list = field(default_factory=list)
    hit: frozenset = frozenset()  # positions the query matched
    found_in_public_id: str | None = None
    char_level: list | None = None  # [dict, dict] when the link has offsets


# The ends of a ref: chunks, range/section anchors overlapping its ordinal range, node anchors containing it.
_REF_HITS_SQL = """
WITH RECURSIVE up AS (
    SELECT unnest(%(nodes)s::int[]) AS node_id
  UNION
    SELECT n.parent_id FROM node n JOIN up ON n.node_id = up.node_id WHERE n.parent_id IS NOT NULL
), ranges AS MATERIALIZED (
    -- materialised: joined straight to link_end the planner overestimates the ends per anchor and scans `anchor`
    SELECT a.anchor_id FROM anchor a
    WHERE a.structure_id = %(s)s AND a.ordinal_range && int8range(%(lo)s, %(hi)s, '[]')
), hit AS (
    SELECT e.link_id, e.position, e.chunk_id, e.anchor_id FROM link_end e WHERE e.chunk_id = ANY(%(chunks)s)
  UNION
    SELECT e.link_id, e.position, e.chunk_id, e.anchor_id
    FROM ranges CROSS JOIN LATERAL (
        -- OFFSET 0 keeps this an index probe per anchor: as a plain join, the 196 anchors of Genesis 1 were merged with
        -- the index of every link end (587,000 rows read, 350 ms)
        SELECT le.link_id, le.position, le.chunk_id, le.anchor_id FROM link_end le
        WHERE le.anchor_id = ranges.anchor_id OFFSET 0
    ) e
  UNION
    SELECT e.link_id, e.position, e.chunk_id, e.anchor_id FROM anchor a JOIN link_end e ON e.anchor_id = a.anchor_id
    WHERE a.node_id IN (SELECT node_id FROM up)
)
"""
REF_LINKS_SQL = _REF_HITS_SQL + "SELECT link_id, array_agg(position) FROM hit GROUP BY link_id ORDER BY link_id"
REF_COUNT_SQL = _REF_HITS_SQL + "SELECT count(DISTINCT link_id) FROM hit"

# One row per link of a ref: the end found (the first of two) and the other one. Joined to the hits, so no link id goes
# back to the database, and slim: the type is an id (`LinkReader.type_slugs`), and what the anchors are is read once per
# anchor (ANCHORS_SQL), as hundreds of links may end at one. `{columns}` and `{joins}` add to the row.
_FOUND_LINKS_SQL = (
    _REF_HITS_SQL
    + """, picked AS MATERIALIZED (
    SELECT DISTINCT ON (link_id) link_id, position, chunk_id, anchor_id FROM hit ORDER BY link_id, position
)
SELECT p.link_id, l.link_type_id, p.position, p.chunk_id, p.anchor_id, s.chunk_id, s.anchor_id, {columns}
FROM picked p
JOIN link_end s ON s.link_id = p.link_id AND s.position = 1 - p.position
JOIN link l ON l.link_id = p.link_id
{joins}"""
)
CLIENT_LINKS_SQL = _FOUND_LINKS_SQL.format(columns="l.inline_marker", joins="")

ANCHORS_SQL = """
SELECT a.anchor_id, a.kind, a.structure_id, lower(a.ordinal_range), upper(a.ordinal_range) - 1, a.node_id,
       a.start_chunk_id, a.end_chunk_id, s.work_id
FROM anchor a JOIN structure s ON s.structure_id = a.structure_id
WHERE a.anchor_id = ANY(%s)
"""

LINK_TYPES_SQL = "SELECT link_type_id, slug FROM link_type"
# {link_type_id: slug}, kept per process: about 20 rows, a type is only ever added (`write_loader`), never renamed. An id
# not in it is read (`LinkReader.type_slugs`); dropped with the other caches after a write.
_TYPE_SLUGS: dict = {}


def clear_type_slugs():
    _TYPE_SLUGS.clear()


# Essay links: the edition selector and display texts of each end.
ESSAY_DETAILS_SQL = """
SELECT e.link_id, e.position, d.edition_selector, d.display_text_en, d.display_text_he
FROM link_end e JOIN link_end_detail d ON d.link_end_id = e.link_end_id
WHERE e.link_id = ANY(%s)
"""

LINK_ROWS_SQL = """
SELECT l.link_id, t.slug, l.is_auto_generated, l.generated_by, l.score, l.is_inline_citation, l.inline_marker,
       l.found_in_edition_id,
       e.position, e.chunk_id, e.anchor_id, a.kind, a.structure_id, lower(a.ordinal_range), upper(a.ordinal_range) - 1,
       a.node_id, a.start_chunk_id, a.end_chunk_id, s.work_id, coalesce(d.offsets_not_converted, false),
       d.html_start_offset, d.html_end_offset,
       d.edition_id, d.start_offset, d.end_offset, d.offset_unit, d.edition_selector, d.display_text_en,
       d.display_text_he
FROM link l
LEFT JOIN link_type t ON t.link_type_id = l.link_type_id
JOIN link_end e ON e.link_id = l.link_id
LEFT JOIN anchor a ON a.anchor_id = e.anchor_id
LEFT JOIN structure s ON s.structure_id = a.structure_id
LEFT JOIN link_end_detail d ON d.link_end_id = e.link_end_id
WHERE l.link_id = ANY(%s)
ORDER BY l.link_id, e.position
"""

# The chunks a range / section anchor covers (placements between its ordinals) and a node anchor (its subtree);
# placements of a string that sits where a section belongs (address padded with 0, Decided 54) are no segment.
ANCHOR_CHUNKS_SQL = """
SELECT a.anchor_id, p.chunk_id, p.ordinal
FROM anchor a JOIN LATERAL (
    -- an ordinal range scan of placement (structure_id, ordinal); `ordinal <@ ordinal_range` cannot use that index
    SELECT p.chunk_id, p.ordinal, p.address_numbers FROM placement p
    WHERE p.structure_id = a.structure_id AND p.ordinal BETWEEN lower(a.ordinal_range) AND upper(a.ordinal_range) - 1
) p ON TRUE
WHERE a.anchor_id = ANY(%(ranges)s) AND 0 <> ALL(p.address_numbers)
UNION ALL
SELECT * FROM (
    WITH RECURSIVE t AS (
        SELECT a.anchor_id, a.node_id FROM anchor a WHERE a.anchor_id = ANY(%(nodes)s)
      UNION ALL
        SELECT t.anchor_id, n.node_id FROM t JOIN node n ON n.parent_id = t.node_id
    )
    SELECT t.anchor_id, p.chunk_id, p.ordinal FROM t JOIN placement p ON p.node_id = t.node_id
    WHERE 0 <> ALL(p.address_numbers)
) sub
"""

# Per chunk: has it text in a right-to-left edition, in a left-to-right one.
CHUNK_DIRECTIONS_SQL = """
SELECT ce.chunk_id, bool_or(e.direction = 'rtl'), bool_or(e.direction = 'ltr')
FROM chunk_edition ce JOIN edition e ON e.edition_id = ce.edition_id
WHERE ce.chunk_id = ANY(%(c)s)
GROUP BY ce.chunk_id
"""
# A dictionary entry's text is the lexicon's edition: its segments have no CHUNK_EDITION rows (complete-model.md
# Decided 25), so only the chunks the statement above returned nothing for are asked. Asked for every chunk of a
# link read, the planner walked every placement of the dictionary nodes (129,000 rows, 11 ms) each time.
DICTIONARY_DIRECTIONS_SQL = """
SELECT p.chunk_id, bool_or(e.direction = 'rtl'), bool_or(e.direction = 'ltr')
FROM placement p JOIN dictionary_node d ON d.node_id = p.node_id JOIN lexicon x ON x.lexicon_id = d.lexicon_id
JOIN edition e ON e.edition_id = x.edition_id
WHERE p.chunk_id = ANY(%(c)s)
GROUP BY p.chunk_id
"""

# The span of a whole book: its canonical structure's first and last ordinal, and its root node.
BOOK_SPANS_SQL = """
SELECT w.title, s.structure_id,
       (SELECT min(p.ordinal) FROM placement p WHERE p.structure_id = s.structure_id),
       (SELECT max(p.ordinal) FROM placement p WHERE p.structure_id = s.structure_id),
       (SELECT n.node_id FROM node n WHERE n.structure_id = s.structure_id AND n.parent_id IS NULL)
FROM work w JOIN structure s ON s.work_id = w.work_id AND s.is_canonical
WHERE w.title = ANY(%s)
"""

# Ends whose stated ref starts in a span: see LinkReader.ends_starting_in.
ENDS_STARTING_IN_SQL = """
WITH RECURSIVE span AS MATERIALIZED (
    SELECT * FROM unnest(%(k)s::int[], %(s)s::int[], %(lo)s::bigint[], %(hi)s::bigint[], %(node)s::int[])
        AS t(k, s, lo, hi, node)
), sub AS (
    SELECT k, node AS node_id FROM span WHERE node IS NOT NULL
  UNION ALL
    SELECT sub.k, n.node_id FROM sub JOIN node n ON n.parent_id = sub.node_id
), hit AS (
    SELECT e.link_id, span.k, e.position
    FROM span JOIN placement p ON p.structure_id = span.s AND p.ordinal BETWEEN span.lo AND span.hi
    JOIN link_end e ON e.chunk_id = p.chunk_id
  UNION
    SELECT e.link_id, span.k, e.position
    FROM span JOIN anchor a ON a.structure_id = span.s AND a.ordinal_range && int8range(span.lo, span.hi, '[]')
         AND lower(a.ordinal_range) BETWEEN span.lo AND span.hi
    JOIN link_end e ON e.anchor_id = a.anchor_id
  UNION
    SELECT e.link_id, sub.k, e.position
    FROM sub JOIN anchor a ON a.node_id = sub.node_id JOIN link_end e ON e.anchor_id = a.anchor_id
)
SELECT hit.link_id, hit.k, hit.position FROM hit JOIN link l ON l.link_id = hit.link_id WHERE TRUE {extra}
"""

# The ordinal of each end's first chunk.
START_ORDINALS_SQL = """
SELECT e.link_id, e.position, coalesce(pl.ordinal, lower(a.ordinal_range), nd.ordinal)
FROM link_end e
LEFT JOIN anchor a ON a.anchor_id = e.anchor_id
LEFT JOIN LATERAL (
    SELECT min(p.ordinal) AS ordinal FROM placement p JOIN structure s ON s.structure_id = p.structure_id AND s.is_canonical
    WHERE p.chunk_id = e.chunk_id
) pl ON e.chunk_id IS NOT NULL
LEFT JOIN LATERAL (
    WITH RECURSIVE t AS (SELECT a.node_id AS node_id UNION ALL SELECT n.node_id FROM node n JOIN t ON n.parent_id = t.node_id)
    SELECT min(p2.ordinal) AS ordinal FROM t JOIN placement p2 ON p2.node_id = t.node_id
) nd ON a.kind = 'node'
WHERE e.link_id = ANY(%s)
"""

EDITIONS_SQL = "SELECT edition_id, title, direction FROM edition WHERE edition_id = ANY(%s)"
CHUNK_WORKS_SQL = "SELECT chunk_id, work_id FROM chunk WHERE chunk_id = ANY(%s)"
EDITION_WORKS_SQL = "SELECT edition_id, work_id, public_id FROM edition_work WHERE edition_id = ANY(%s)"
CHUNK_STRINGS_SQL = """
SELECT ce.chunk_id, ce.edition_id, ce.string_ids, ce.string_separator
FROM chunk_edition ce WHERE (ce.chunk_id, ce.edition_id) IN (SELECT * FROM unnest(%s::int[], %s::int[]))
"""


class LinkReader:
    """Reads links for the face and the call sites. `statements` counts the SQL statements run (with the address
    resolver's), for measuring."""

    def __init__(self, connection=None):
        from text_model.repository.addresses import AddressResolver

        self.reader = library_docs.Reader(connection)
        self.resolver = AddressResolver(self.reader.connection)

    @property
    def statements(self) -> int:
        return self.reader.statements + self.resolver.queries

    # ---- finding links ----------------------------------------------------------------------------------------

    def address(self, oref):
        """The RefAddress of `oref`; raises UnsupportedQuery when it cannot be resolved for a reason other than having
        no text (no placements)."""
        if oref.is_sheet():
            return None  # a sheet has no chunks; the 20 links to sheets were not loaded (owner ruling)
        addr = self.resolver.resolve(oref)
        if not addr.ok:
            raise UnsupportedQuery(f"links of {addr.tref!r}: the ref does not resolve on Postgres ({addr.reason})")
        return addr

    def _ref_params(self, addr):
        if addr is None or not addr.placements:
            return None
        ordinals = [p.ordinal for p in addr.placements]
        return {
            "nodes": sorted({p.node_id for p in addr.placements}),
            "chunks": addr.chunk_ids,
            "s": addr.structure_id,
            "lo": min(ordinals),
            "hi": max(ordinals),
        }

    def hits_for_ref(self, oref) -> dict[int, frozenset]:
        """{link_id: positions of the ends that lie in `oref`} in link id order: 3 statements."""
        return self._hits(self._ref_params(self.address(oref)))

    def _hits(self, params) -> dict[int, frozenset]:
        if params is None:
            return {}
        return {lid: frozenset(pos) for lid, pos in self.reader.fetch(REF_LINKS_SQL, params)}

    def count_for_ref(self, oref) -> int:
        params = self._ref_params(self.address(oref))
        if params is None:
            return 0
        return self.reader.fetch(REF_COUNT_SQL, params)[0][0]

    def rows_for_ref(self, oref) -> list[LinkRow]:
        hits = self.hits_for_ref(oref)
        rows = self.load(list(hits))
        for r in rows:
            r.hit = hits[r.link_id]
        return rows

    def client_links(self, oref, in_ref, shows_anchor, shows_source) -> list[tuple]:
        """The links of `oref` that `get_links` shows, in link id order, each as (link id, type, inline marker, ref of the
        anchor, segment refs of the anchor, ref of the source, whether the source has English text, essay details of the
        anchor's end and the source's, or None: see `essay_details`).

        `in_ref(segment ref)` is `get_links`'s test of an expanded ref: the anchor is end 0 when one of that end's
        expanded refs passes it, else end 1. `shows_anchor(ref)` and `shows_source(ref)` say whether it shows a link
        with that anchor or source. Everything about an end is worked out once per place, not per link, and the segments
        of a section or a whole book are read only for the links shown and the end that needs them (a link to a whole
        book was expanded into its thousands of segments and then not shown)."""
        addr = self.address(oref)
        params = self._ref_params(addr)
        rows = self.reader.fetch(CLIENT_LINKS_SQL, params) if params is not None else []
        if not rows:
            return []
        rows.sort(key=itemgetter(0))
        slugs = self.type_slugs(r[1] for r in rows)

        # an end is known by its place: its chunk id, or minus its anchor id
        links = []  # (link id, type, marker, place of end 0, place of end 1)
        found_first = set()  # places of ends 0 that lie in `oref`
        for link_id, type_id, position, chunk, anchor, other_chunk, other_anchor, marker in rows:
            found = chunk if chunk is not None else -anchor
            other = other_chunk if other_chunk is not None else -other_anchor
            if position == 0:
                found_first.add(found)
                links.append((link_id, slugs.get(type_id) or "", marker, found, other))
            else:
                links.append((link_id, slugs.get(type_id) or "", marker, other, found))
        places = {p for link in links for p in (link[3], link[4])}
        anchors = {-a.anchor_id: a for a in self.anchors([-p for p in places if p < 0])}
        names, anchor_names = self.resolver.refs_for(
            sorted({p for p in places if p > 0} | set(addr.chunk_ids)),
            [(a.anchor_id, a.kind, a.node_id, a.start_chunk_id, a.end_chunk_id) for a in anchors.values()],
        )
        refs = {p: names.get(p) if p > 0 else anchor_names.get(-p) for p in places}

        # is end 0 the anchor: from its own ref, or, for a range, a section or a node, from the chunks of `oref` it was
        # found through, without expanding it
        ordinals = sorted({p.ordinal for p in addr.placements})
        named = all(names.get(c) is not None and in_ref(names[c]) for c in addr.chunk_ids)
        title = oref.index.title
        first_is_anchor, undecided = {}, []
        for place in {link[3] for link in links}:
            ref = refs[place]
            if place > 0:
                first_is_anchor[place] = ref is not None and in_ref(ref)
            elif named and place in found_first and _covers_one(anchors[place], ordinals):
                first_is_anchor[place] = True
            elif ref is not None and not _same_start(ref, title):
                first_is_anchor[place] = False  # its segments are in a work of another title
            else:
                undecided.append(place)
        self._name_segments([anchors[p] for p in undecided], names)
        for place in undecided:
            first_is_anchor[place] = any(in_ref(t) for t in anchors[place].expanded)

        anchor_shown, source_shown, shown = {}, {}, []
        for link_id, slug, marker, first, second in links:
            position = 0 if first_is_anchor[first] else 1
            near, far = (second, first) if position else (first, second)
            if near not in anchor_shown:
                anchor_shown[near] = shows_anchor(refs[near])
            if not anchor_shown[near]:
                continue
            if far not in source_shown:
                source_shown[far] = shows_source(refs[far])
            if source_shown[far]:
                shown.append((link_id, slug, marker, near, far, position))
        near_places = {link[3] for link in shown}
        far_places = {link[4] for link in shown}
        self._fill_chunks([anchors[p] for p in near_places | far_places if p < 0])
        self._name_segments([anchors[p] for p in near_places if p < 0], names)
        expanded = {p: anchors[p].expanded if p < 0 else [refs[p]] for p in near_places}
        english, english_anchors = self.with_ltr_text(
            [p for p in far_places if p > 0], [anchors[p] for p in far_places if p < 0]
        )
        english.update(-a for a in english_anchors)
        essays = self.essay_details([link[0] for link in shown if link[1] == "essay"])
        out = []
        for link_id, slug, marker, near, far, position in shown:
            ends = essays.get(link_id)
            essay = (ends[position], ends[1 - position]) if ends else None
            out.append((link_id, slug, marker, refs[near], expanded[near], refs[far], far in english, essay))
        return out

    def type_slugs(self, type_ids) -> dict[int, str]:
        """{link_type_id: slug} of at least these types: no statement when this process has read them."""
        slugs = dict(_TYPE_SLUGS)  # a copy: another thread may clear the cache
        if not {t for t in type_ids if t is not None} <= slugs.keys():
            slugs = dict(self.reader.fetch(LINK_TYPES_SQL))
            _TYPE_SLUGS.update(slugs)
        return slugs

    def anchors(self, anchor_ids) -> list[End]:
        """The anchors as ends (of no link: position 0): 1 statement."""
        anchor_ids = sorted(anchor_ids)
        if not anchor_ids:
            return []
        return [
            End(0, None, anchor_id, kind, structure, lo, hi, node, start, end, work, None)
            for anchor_id, kind, structure, lo, hi, node, start, end, work in self.reader.fetch(
                ANCHORS_SQL, (anchor_ids,)
            )
        ]

    def essay_details(self, link_ids) -> dict[int, dict[int, tuple]]:
        """{link id: {position: (edition selector, English display text, Hebrew one)}} of the essay links that have a
        selector or an English text: 1 statement."""
        link_ids = list(link_ids)
        if not link_ids:
            return {}
        out = defaultdict(lambda: {0: (None, None, None), 1: (None, None, None)})
        for link_id, position, *detail in self.reader.fetch(ESSAY_DETAILS_SQL, (link_ids,)):
            out[link_id][position] = tuple(detail)
        return {i: ends for i, ends in out.items() if any(d[0] is not None or d[1] is not None for d in ends.values())}

    def with_ltr_text(self, chunks, anchors) -> tuple[set, set]:
        """(those of `chunks` with text in a left-to-right edition, the ids of those of `anchors` (ends whose `chunk_ids` are
        read) that have chunks, all of them with such text): the ends whose `availableLangs` holds `en`. 1 statement, 2 when
        dictionary entries are among them."""
        directions = self._directions({c for a in anchors for c in a.chunk_ids}.union(chunks))
        ltr = {c for c, (_rtl, has) in directions.items() if has}
        return ltr.intersection(chunks), {a.anchor_id for a in anchors if a.chunk_ids and ltr.issuperset(a.chunk_ids)}

    def _name_segments(self, ends, names):
        """`expanded` of these ends; `names` ({chunk_id: ref}) is added to."""
        if not ends:
            return
        self._fill_chunks(ends)
        missing = sorted({c for e in ends for c in e.chunk_ids if c not in names})
        if missing:
            names.update(self.resolver.refs_for(missing, [])[0])
        self._fill_expanded(ends, names)

    # ---- links whose stated ref starts in a ref (`Ref.ref_regex_query`, `Ref.regex()` on `refs`) -------------

    def spans(self, orefs) -> list[tuple]:
        """(structure_id, first ordinal, last ordinal, node_id or None) of each ref: the ordinals of its placements,
        and, for a whole book or a schema node, the node whose node anchors lie in it. A whole book takes 1 statement
        for all of them, other refs 2-3 (the address resolver)."""
        out = [None] * len(orefs)
        books = [(i, o) for i, o in enumerate(orefs) if o.is_book_level()]
        others = [(i, o) for i, o in enumerate(orefs) if not o.is_book_level()]
        if books:
            rows = self.reader.fetch(BOOK_SPANS_SQL, ([o.index.title for _, o in books],))
            by_title = {t: (s, lo, hi, n) for t, s, lo, hi, n in rows}
            for i, o in books:
                out[i] = by_title.get(o.index.title)
        if others:
            for (i, _o), addr in zip(others, self.resolver.resolve_many([o for _, o in others])):
                if not addr.ok:
                    raise UnsupportedQuery(
                        f"links of {addr.tref!r}: the ref does not resolve on Postgres ({addr.reason})"
                    )
                if addr.placements:
                    ordinals = [p.ordinal for p in addr.placements]
                    node = addr.node_id if addr.kind == "node" else None
                    out[i] = (addr.structure_id, min(ordinals), max(ordinals), node)
        return out

    def ends_starting_in(self, orefs, extra_where="") -> dict[int, dict[int, set]]:
        """{link_id: {i: positions of the ends whose stated ref starts in orefs[i]}}: an end on a chunk placed in the
        ref, a range or section anchor whose first ordinal is in it, a node anchor on a node below a whole book or
        schema-node ref. `extra_where` is a condition on `l` (the LINK row)."""
        spans = self.spans(list(orefs))
        keys = [i for i, s in enumerate(spans) if s is not None]
        if not keys:
            return {}
        params = {
            "k": keys,
            "s": [spans[i][0] for i in keys],
            "lo": [spans[i][1] for i in keys],
            "hi": [spans[i][2] for i in keys],
            "node": [spans[i][3] for i in keys],
        }
        out: dict[int, dict[int, set]] = {}
        for link_id, k, position in self.reader.fetch(ENDS_STARTING_IN_SQL.format(extra=extra_where), params):
            out.setdefault(link_id, {}).setdefault(k, set()).add(position)
        return out

    def start_ordinals(self, link_ids) -> dict[tuple, int]:
        """{(link_id, position): the ordinal of the end's first chunk} (reading order inside a work): 1 statement."""
        ids = list(link_ids)
        if not ids:
            return {}
        return {(lid, pos): o for lid, pos, o in self.reader.fetch(START_ORDINALS_SQL, (ids,))}

    # ---- loading ----------------------------------------------------------------------------------------------

    def load(self, link_ids) -> list[LinkRow]:
        """The links `link_ids` with both ends and their details, in link id order: 1 statement."""
        link_ids = list(link_ids)
        if not link_ids:
            return []
        rows: dict[int, LinkRow] = {}
        for (
            lid,
            slug,
            auto,
            gen,
            score,
            inline,
            marker,
            found,
            pos,
            chunk,
            anchor,
            kind,
            struct,
            lo,
            hi,
            node,
            a0,
            a1,
            work,
            not_converted,
            html_start,
            html_end,
            *detail,
        ) in self.reader.fetch(LINK_ROWS_SQL, (link_ids,)):
            row = rows.get(lid)
            if row is None:
                row = rows[lid] = LinkRow(lid, slug, auto, gen, score, inline, marker, found)
            row.ends.append(
                End(
                    pos,
                    chunk,
                    anchor,
                    "chunk" if chunk is not None else kind,
                    struct,
                    lo,
                    hi,
                    node,
                    a0,
                    a1,
                    work,
                    tuple(detail) if any(v is not None for v in detail) else None,
                    not_converted,
                    served=(html_start, html_end) if html_start is not None else None,
                )
            )
        return [rows[i] for i in sorted(rows)]

    def complete(self, rows, refs=True, expanded=True, langs=True, details=True):
        """Fill what the documents need, in bulk: end refs (2 statements), the chunks of anchors and their refs
        (2), per-chunk directions (1), found-in versions and detail editions (2), char offsets (3-6)."""
        ends = [e for r in rows for e in r.ends]
        if expanded or langs:
            self._fill_chunks(ends)
        chunk_ids = set()
        anchors = {}
        if refs:
            chunk_ids |= {e.chunk_id for e in ends if e.chunk_id is not None}
            for e in ends:
                if e.anchor_id is not None:
                    anchors[e.anchor_id] = (e.anchor_id, e.kind, e.node_id, e.start_chunk_id, e.end_chunk_id)
        if expanded:
            chunk_ids |= {c for e in ends for c in e.chunk_ids}
        if chunk_ids or anchors:
            chunk_names, anchor_names = self.resolver.refs_for(sorted(chunk_ids), anchors.values())
        else:
            chunk_names, anchor_names = {}, {}
        if refs:
            for e in ends:
                e.ref = chunk_names.get(e.chunk_id) if e.chunk_id is not None else anchor_names.get(e.anchor_id)
        if expanded:
            self._fill_expanded(ends, chunk_names)
        if langs:
            self._fill_langs(ends)
        if details:
            self._fill_found_in_and_details(rows)

    def _fill_chunks(self, ends):
        need = [e for e in ends if e.chunk_ids is None]
        ranges = sorted({e.anchor_id for e in need if e.anchor_id is not None and e.kind != "node"})
        nodes = sorted({e.anchor_id for e in need if e.kind == "node"})
        covered = defaultdict(list)
        if ranges or nodes:
            # ordered here: a sort of a whole book's placements in SQL spills to disk
            rows = self.reader.fetch(ANCHOR_CHUNKS_SQL, {"ranges": ranges, "nodes": nodes})
            for anchor_id, chunk_id, _ordinal in sorted(rows, key=lambda r: (r[0], r[2])):
                covered[anchor_id].append(chunk_id)
        for e in need:
            e.chunk_ids = [e.chunk_id] if e.chunk_id is not None else covered.get(e.anchor_id, [])

    @staticmethod
    def _fill_expanded(ends, chunk_names):
        """The segment refs of each end, computed once per anchor (hundreds of links may end at one section or book)."""
        by_anchor = {}
        for e in ends:
            if e.anchor_id is not None and e.anchor_id in by_anchor:
                e.expanded = by_anchor[e.anchor_id]
                continue
            e.expanded = [chunk_names[c] for c in e.chunk_ids if chunk_names.get(c) is not None]
            if e.anchor_id is not None:
                by_anchor[e.anchor_id] = e.expanded

    def _directions(self, chunks) -> dict[int, tuple]:
        """{chunk id: (has it text in a right-to-left edition, in a left-to-right one)} of the chunks with text."""
        chunks = sorted(chunks)
        directions = {}
        if chunks:
            directions = {c: (rtl, ltr) for c, rtl, ltr in self.reader.fetch(CHUNK_DIRECTIONS_SQL, {"c": chunks})}
            without_text = [c for c in chunks if c not in directions]
            if without_text:  # dictionary entries (and chunks without text in any edition)
                for c, rtl, ltr in self.reader.fetch(DICTIONARY_DIRECTIONS_SQL, {"c": without_text}):
                    directions[c] = (rtl, ltr)
        return directions

    def _fill_langs(self, ends):
        directions = self._directions({c for e in ends for c in e.chunk_ids})
        by_anchor = {}  # once per anchor, as in _fill_expanded
        for e in ends:
            if not e.chunk_ids:
                e.langs = []
                continue
            langs = by_anchor.get(e.anchor_id) if e.anchor_id is not None else None
            if langs is None:
                flags = [directions.get(c, (False, False)) for c in e.chunk_ids]
                have = {"he": all(f[0] for f in flags), "en": all(f[1] for f in flags)}
                langs = [lang for lang in LANGS_CHECKED if have[lang]]
                if e.anchor_id is not None:
                    by_anchor[e.anchor_id] = langs
            e.langs = langs

    def _fill_chunk_works(self, rows):
        """The work of each chunk end of these rows (LINK_ROWS_SQL leaves it out: joined there, a whole book's links
        hashed the whole `chunk` table): 1 statement."""
        need = sorted({e.chunk_id for r in rows for e in r.ends if e.chunk_id is not None and e.work_id is None})
        if not need:
            return
        works = dict(self.reader.fetch(CHUNK_WORKS_SQL, (need,)))
        for r in rows:
            for e in r.ends:
                if e.chunk_id is not None and e.work_id is None:
                    e.work_id = works.get(e.chunk_id)

    def _fill_found_in_and_details(self, rows):
        editions = {r.found_in_edition_id for r in rows if r.found_in_edition_id is not None}
        detail_editions = {
            e.detail[0] for r in rows for e in r.ends if e.detail is not None and e.detail[0] is not None
        }
        # the works of chunk ends are needed only by links with a found-in edition or char offsets
        self._fill_chunk_works(
            [r for r in rows if r.found_in_edition_id is not None or any(e.detail is not None for e in r.ends)]
        )
        if editions:
            by_edition = defaultdict(list)
            for edition_id, work_id, public_id in self.reader.fetch(EDITION_WORKS_SQL, (sorted(editions),)):
                by_edition[edition_id].append((work_id, public_id))
            for r in rows:
                if r.found_in_edition_id is None:
                    continue
                candidates = sorted(by_edition.get(r.found_in_edition_id, []), key=lambda x: x[1])
                works = {e.work_id for e in r.ends}
                in_link = [p for w, p in candidates if w in works]
                r.found_in_public_id = (in_link or [p for _, p in candidates] or [None])[0]
        if not detail_editions:
            return
        meta = {
            eid: (title, direction)
            for eid, title, direction in self.reader.fetch(EDITIONS_SQL, (sorted(detail_editions),))
        }
        from text_model.repository import text_content

        # the offsets as served are stored (served_offsets.py, Decided 65); a parity oracle that replaces the
        # renderer changes the string they count in, so it converts on read
        use_stored = not text_content.RENDER_OVERRIDE
        char_ends = []
        for r in rows:
            if not any(e.detail is not None and e.detail[3] is not None for e in r.ends):
                continue
            out = [None, None]
            for e in r.ends:
                if e.detail is None or e.detail[3] is None:
                    continue
                edition_id, start, end, unit, *_ = e.detail
                d = {}
                if unit == "char":
                    d["startChar"], d["endChar"] = start, end
                    # offsets the loader could not convert are MongoDB's own: served as stored (Decided 57)
                    if edition_id is not None and e.chunk_id is not None and not e.offsets_not_converted:
                        if use_stored and e.served is not None:
                            d["startChar"], d["endChar"] = e.served
                        else:
                            char_ends.append((d, e.chunk_id, edition_id, e.work_id))
                else:
                    d["startWord"], d["endWord"] = start, end
                if edition_id is not None:
                    title, direction = meta[edition_id]
                    d["versionTitle"] = title
                    d["language"] = "he" if direction == "rtl" else "en"
                out[e.position] = d
            r.char_level = out
        if char_ends:
            self._offsets_to_html(char_ends)

    def _offsets_to_html(self, items):
        """Char offsets stored against STRING.plain_text (Decided 46) back to positions in the rendered HTML string of
        the chunk in that edition (what MongoDB stored: offsets into the segment's HTML)."""
        from text_model.repository import text_content

        pairs = sorted({(c, ed) for _, c, ed, _ in items})
        cells = {
            (c, ed): (ids, sep)
            for c, ed, ids, sep in self.reader.fetch(
                CHUNK_STRINGS_SQL, ([c for c, _ in pairs], [ed for _, ed in pairs])
            )
        }
        parsed = text_content.load_parsed(self.reader, [s for ids, _ in cells.values() for s in ids])
        rules = {}
        for work_id in {w for _, _, _, w in items}:
            editions = sorted({ed for _, _, ed, w in items if w == work_id})
            for ed, rule in text_content.rules_for(self.reader, work_id, editions).items():
                rules[(work_id, ed)] = rule
        for d, chunk_id, edition_id, work_id in items:
            cell = cells.get((chunk_id, edition_id))
            if cell is None or len(cell[0]) != 1 or cell[0][0] not in parsed:
                continue  # no single string in that edition: the stored offsets are served as they are
            p = parsed[cell[0][0]]
            html, prefix = rendered_with_prefix(p, rules.get((work_id, edition_id)))
            converted = plain_to_html(html, p.plain_text, prefix, d["startChar"], d["endChar"])
            if converted is not None:
                d["startChar"], d["endChar"] = converted

    # ---- documents --------------------------------------------------------------------------------------------

    @staticmethod
    def document(row: LinkRow) -> dict:
        """The link in MongoDB's document shape (see the module docstring)."""
        ends = sorted(row.ends, key=lambda e: e.position)
        doc = {
            "_id": row.link_id,
            "refs": [e.ref for e in ends],
            "type": row.type_slug or "",
            "auto": bool(row.auto),
            "generated_by": row.generated_by,
            "source_text_oid": ObjectId(row.found_in_public_id) if row.found_in_public_id else None,
        }
        for e in ends:
            if e.expanded is not None:
                doc[f"expandedRefs{e.position}"] = list(e.expanded)
        if all(e.langs is not None for e in ends):
            doc["availableLangs"] = [list(e.langs) for e in ends]
        if row.inline_citation:
            doc["inline_citation"] = True
        if row.marker is not None:
            doc["inline_reference"] = row.marker
        if row.score is not None:
            doc["score"] = number(row.score)
        if row.char_level is not None:
            doc["charLevelData"] = [d if d is not None else {} for d in row.char_level]
        if any(e.detail is not None and (e.detail[4] is not None or e.detail[5] is not None) for e in ends):
            details = {e.position: e.detail for e in ends}
            versions, shown = [], []
            for pos in (0, 1):
                _eid, *_rest, selector, en, he = details.get(pos) or (None,) * 7
                versions.append({"title": selector, "language": "en"})
                shown.append({"en": en, "he": he})
            doc["versions"] = versions
            doc["displayedText"] = shown
        return doc

    def documents(self, rows) -> list[dict]:
        self.complete(rows)
        return [self.document(r) for r in rows]


# ---------------------------------------------------------------------------------------------------------------------
# the functions call sites use on Postgres instead of a MongoDB query on `refs`
# ---------------------------------------------------------------------------------------------------------------------


def _hooked_documents(query, docs, reconcile_only=False):
    for hook in MONGO_FORMS:
        docs = hook.documents(query, docs, reconcile_only=reconcile_only)
    return docs


def _covers_one(end: End, ordinals: list[int]) -> bool:
    """Does an anchor found through a ref hold one of the ref's placements (`ordinals`, sorted)? A node anchor was found
    through the node of one; a range or section may only lie in a gap between them."""
    if end.kind == "node":
        return True
    i = bisect_left(ordinals, end.lo)
    return i < len(ordinals) and ordinals[i] <= end.hi


def _same_start(a: str, b: str) -> bool:
    """Is one of the strings the start of the other?"""
    n = min(len(a), len(b))
    return a[:n] == b[:n]


# The first link, in the reading order of the dependant work's end, between two whole works (see first_link_between).
FIRST_BETWEEN_WORKS_SQL = """
WITH d AS MATERIALIZED (
    SELECT e.link_id, e.position, p.ordinal
    FROM work w JOIN structure s ON s.work_id = w.work_id AND s.is_canonical
    JOIN chunk ch ON ch.work_id = w.work_id
    JOIN placement p ON p.chunk_id = ch.chunk_id AND p.structure_id = s.structure_id
    JOIN link_end e ON e.chunk_id = ch.chunk_id
    WHERE w.title = %(d)s
  UNION ALL
    SELECT e.link_id, e.position, lower(a.ordinal_range)
    FROM work w JOIN structure s ON s.work_id = w.work_id AND s.is_canonical
    JOIN anchor a ON a.structure_id = s.structure_id AND a.kind <> 'node'
    JOIN link_end e ON e.anchor_id = a.anchor_id
    WHERE w.title = %(d)s
)
SELECT d.link_id
FROM d
JOIN link_end o ON o.link_id = d.link_id AND o.position <> d.position
LEFT JOIN chunk oc ON oc.chunk_id = o.chunk_id
LEFT JOIN anchor oa ON oa.anchor_id = o.anchor_id
LEFT JOIN structure os ON os.structure_id = oa.structure_id
JOIN link l ON l.link_id = d.link_id
WHERE coalesce(oc.work_id, os.work_id) = (SELECT work_id FROM work WHERE title = %(b)s) {extra}
ORDER BY d.ordinal, d.link_id
LIMIT 1
"""


def first_link_between(dependant_oref, base_oref, exclude_generated_by=None, mongo_query=None) -> dict | None:
    """`LinkSet.get_first_ref_in_linkset`: of the links with a stated ref in `dependant_oref` and one in `base_oref`
    (generated_by other than `exclude_generated_by`), the one whose end opposite the base end comes first in reading
    order (the same end MongoDB's `refs_from(base)` picks: refs[1] when it is in the base, else refs[0]); ties by link
    id. As a MongoDB document, or None."""
    reader = LinkReader()
    extra = ""
    if exclude_generated_by is not None:
        extra = "AND l.generated_by IS DISTINCT FROM " + _sql_literal(exclude_generated_by)
    if dependant_oref.is_book_level() and base_oref.is_book_level() and dependant_oref.index != base_oref.index:
        # two whole works: from the dependant work's ends (node anchors aside), 1 statement
        found = reader.reader.fetch(
            FIRST_BETWEEN_WORKS_SQL.format(extra=extra), {"d": dependant_oref.index.title, "b": base_oref.index.title}
        )
        docs = reader.documents(reader.load([found[0][0]])) if found else []
        docs = _hooked_documents(mongo_query, docs, reconcile_only=True)
        return docs[0] if docs else None
    hits = reader.ends_starting_in([dependant_oref, base_oref], extra)
    candidates = {lid: by_k for lid, by_k in hits.items() if 0 in by_k and 1 in by_k}
    starts = reader.start_ordinals(list(candidates))
    best = None
    for link_id, by_k in candidates.items():
        opposite = 0 if 1 in by_k[1] else 1
        start = starts.get((link_id, opposite))
        key = (start is None, start or 0, link_id)
        if best is None or key < best[0]:
            best = (key, link_id)
    docs = reader.documents(reader.load([best[1]])) if best else []
    docs = _hooked_documents(mongo_query, docs, reconcile_only=True)
    return docs[0] if docs else None


def _sql_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def first_comment_section_ref(commentary_title: str, base_title: str) -> str | None:
    """What MongoDB's `is_first_comment` links hold (`first_comment_section_ref`, set by scripts/run_base_text_links.py
    for commentaries on several base texts): the section of the commentary's end of `get_first_ref_in_linkset(base,
    commentary)`. Computed when asked (complete-model.md section 5: the flags are not migrated)."""
    from sefaria.model.text import Ref

    commentary = Ref(commentary_title)
    doc = first_link_between(commentary, Ref(base_title), exclude_generated_by="add_links_from_text")
    if doc is None:
        for hook in MONGO_FORMS:
            return hook.first_comment(commentary_title, base_title, None)
        return None
    ref = doc["refs"][0] if commentary.contains(Ref(doc["refs"][0])) else doc["refs"][1]
    section = Ref(ref).section_ref().normal()
    for hook in MONGO_FORMS:
        section = hook.first_comment(commentary_title, base_title, section)
    return section


def count_starting_in(oref) -> int:
    """The number of links with a stated ref in `oref` (`{"refs": {"$regex": <the ref's pattern>}}`)."""
    return len(LinkReader().ends_starting_in([oref]))


def has_inline_citation_starting_in(oref) -> bool:
    """Is there an inline-citation link with a stated ref in `oref` (`Ref.ref_regex_query()` with `inline_citation:
    true`, the v1 texts API's test before wrapping refs)?"""
    return bool(LinkReader().ends_starting_in([oref], "AND l.is_inline_citation"))


def documents_starting_in_both(oref_a, orefs_b, mongo_query=None) -> list[dict]:
    """The links with a stated ref in `oref_a` and one in any of `orefs_b` (the same end may be both, as with MongoDB's
    `$and` of two regexes on `refs`), as MongoDB documents in link id order."""
    reader = LinkReader()
    hits = reader.ends_starting_in([oref_a, *orefs_b])
    ids = [lid for lid, by_k in hits.items() if 0 in by_k and any(k > 0 for k in by_k)]
    docs = reader.documents(reader.load(sorted(ids)))
    return _hooked_documents(mongo_query, docs)


def link_ids_between_groups(orefs_a, orefs_b, positional=False) -> list[int]:
    """`get_category_category_linkset`: the ids of the links with a stated ref in one of `orefs_a` and one in one of
    `orefs_b` (MongoDB: an `$or` of the refs' patterns for each group, both on `refs`); `positional` (the two
    groups are the same category): the first ref in the first group and the second ref in the second
    (`refs.0` / `refs.1`). In link id order."""
    orefs_a, orefs_b = list(orefs_a), list(orefs_b)
    n = len(orefs_a)
    hits = LinkReader().ends_starting_in([*orefs_a, *orefs_b])
    out = []
    for link_id, by_k in hits.items():
        in_a = set().union(*(pos for k, pos in by_k.items() if k < n)) if any(k < n for k in by_k) else set()
        in_b = set().union(*(pos for k, pos in by_k.items() if k >= n)) if any(k >= n for k in by_k) else set()
        if (0 in in_a and 1 in in_b) if positional else (in_a and in_b):
            out.append(link_id)
    return sorted(out)


# Ends of each work whose ref is the work title followed by an address (`^<title> \d`): the end's first chunk is placed
# under the work's root or a chain of default nodes below it, and the end is not a whole node.
TITLE_LEVEL_ENDS_SQL = """
WITH RECURSIVE w AS (
    SELECT w.work_id, w.title, s.structure_id, n.node_id
    FROM work w JOIN structure s ON s.work_id = w.work_id AND s.is_canonical
    JOIN node n ON n.structure_id = s.structure_id AND n.parent_id IS NULL
    WHERE w.title = ANY(%(titles)s)
), lvl AS (
    SELECT title, node_id FROM w
  UNION ALL
    SELECT lvl.title, n.node_id FROM lvl JOIN node n ON n.parent_id = lvl.node_id AND n.is_default
), hit AS (
    SELECT DISTINCT e.link_id, lvl.title
    FROM lvl JOIN placement p ON p.node_id = lvl.node_id
    JOIN link_end e ON e.chunk_id = p.chunk_id
  UNION
    SELECT DISTINCT e.link_id, lvl.title
    FROM lvl JOIN placement p ON p.node_id = lvl.node_id
    JOIN anchor a ON a.start_chunk_id = p.chunk_id AND a.kind <> 'node'
    JOIN link_end e ON e.anchor_id = a.anchor_id
)
SELECT DISTINCT a.title, b.title, a.link_id
FROM hit a JOIN hit b ON b.link_id = a.link_id
WHERE a.title = ANY(%(a)s) AND b.title = ANY(%(b)s)
"""


def title_pair_counts(titles_a, titles_b) -> dict[tuple, int]:
    """`get_link_counts`: {(title a, title b): the number of links with a ref `^<a> \\d` and one `^<b> \\d`} (the
    same end may count for both when a == b). The MongoDB regexes are not escaped: a title whose own pattern does not
    match `<title> <digit>` (one with parentheses, for instance) counts nothing there, and nothing here. 1 statement."""
    ids = title_pair_link_ids(titles_a, titles_b)
    for hook in MONGO_FORMS:
        ids = hook.pair_link_ids(ids)
    return {pair: len(found) for pair, found in ids.items() if found}


def title_pair_link_ids(titles_a, titles_b) -> dict[tuple, set]:
    import re

    def self_matching(title):
        try:
            return re.match(rf"^{title} \d", f"{title} 1") is not None
        except re.error:
            return False

    a = [t for t in dict.fromkeys(titles_a) if self_matching(t)]
    b = [t for t in dict.fromkeys(titles_b) if self_matching(t)]
    out = {(ta, tb): set() for ta in titles_a for tb in titles_b}
    if not a or not b:
        return out
    reader = LinkReader()
    for ta, tb, link_id in reader.reader.fetch(
        TITLE_LEVEL_ENDS_SQL, {"titles": sorted(set(a) | set(b)), "a": a, "b": b}
    ):
        out[(ta, tb)].add(link_id)
    return out


def number(value: Decimal):
    """A NUMERIC as the int or float MongoDB stored (the loader kept the scale)."""
    if value == value.to_integral_value() and value.as_tuple().exponent >= 0:
        return int(value)
    return float(value)


# ---------------------------------------------------------------------------------------------------------------------
# char offsets: plain text -> rendered HTML
# ---------------------------------------------------------------------------------------------------------------------


def rendered_with_prefix(parsed, rules) -> tuple[str, int]:
    """(the HTML the text API serves for a string, the length of its dibbur-hamatchil prefix). While the parity
    oracle for dash-form dibbur hamatchil is on (text_content.RENDER_OVERRIDE), MongoDB's stored form."""
    from text_model.markup.renderer import _render_body, render
    from text_model.repository import text_content

    if text_content.RENDER_OVERRIDE:
        from text_model.migration.dh_candidates import source_html

        return source_html(parsed, rules)
    html = render(parsed, edition_rules=rules)
    if parsed.dibbur_hamatchil is None or parsed.raw_html is not None:
        return html, 0
    return html, len(html) - len(_render_body(parsed))


def outside_markup_positions(body: str) -> list[int]:
    """The positions of `body` (0..len) that `offsets.inside_markup` does not place inside a tag or an entity, in one
    pass (inside_markup searches backwards from each position, quadratic over a long string): a position is inside a
    tag when the last `<` before it comes after the last `>`, and inside an entity when the last `&` before it starts
    an entity that ends after it."""
    from text_model.markup.parser import _ENTITY_RE

    out = []
    in_tag = False
    entity_end = -1
    for q in range(len(body) + 1):
        if not in_tag and q >= entity_end:
            out.append(q)
        if q == len(body):
            break
        ch = body[q]
        if ch == "<":
            in_tag = True
        elif ch == ">":
            in_tag = False
        elif ch == "&":
            m = _ENTITY_RE.match(body, q)
            entity_end = m.end() if m else -1
    return out


_PUA_FIRST = 0xF0000  # supplementary private use area A: 65,534 marks, none of them in the library's text
_PUA_MARK = re.compile("[\U000f0000-\U000ffffd]")


def plain_to_html(html: str, plain: str, prefix: int, plain_start: int, plain_end: int):
    """HTML offsets for plain-text offsets [start, end) of `plain` (STRING.plain_text) in `html` (its rendering), or
    None. The inverse of the loader's conversion (text_model.migration.offsets.convert_offsets): one parse of `html`
    with a distinct mark at every position outside tags, entities and the dibbur-hamatchil prefix gives the plain
    offset of each such position. Of several HTML positions with the same plain offset (around tags) the start is the
    last (after opening tags) and the end the first one at or after it (before closing tags), as
    `offsets.plain_to_html_offsets` chooses."""
    from text_model.markup import parse

    if plain_start is None or plain_end is None or plain_start > plain_end:
        return None
    body = html[prefix:]
    positions = outside_markup_positions(body)
    if len(positions) > 65_000 or _PUA_MARK.search(body):
        return None
    marked = []
    last = 0
    for k, q in enumerate(positions):
        marked.append(body[last:q])
        marked.append(chr(_PUA_FIRST + k))
        last = q
    marked.append(body[last:])
    text = parse("".join(marked)).plain_text
    # the j-th mark left in the text has j marks before it: its plain offset is its index minus j
    mapping = {
        positions[ord(m.group()) - _PUA_FIRST] + prefix: m.start() - j for j, m in enumerate(_PUA_MARK.finditer(text))
    }
    if _PUA_MARK.sub("", text) != plain:
        return None
    starts = [q for q, p in mapping.items() if p == plain_start]
    ends = [q for q, p in mapping.items() if p == plain_end]
    if not starts or not ends:
        return None
    start = max(starts)
    after = [q for q in ends if q >= start]
    return start, (min(after) if after else min(ends))


# ---------------------------------------------------------------------------------------------------------------------
# the read-only stand-in for MongoDB's `links` collection
# ---------------------------------------------------------------------------------------------------------------------


_REF_FIELDS = ("refs", "refs.0", "refs.1", "expandedRefs0", "expandedRefs1")


def _ids_for_trefs(reader, trefs) -> set:
    """Ids of the links with an end overlapping any of the refs (a superset of every MongoDB match on them)."""
    from sefaria.model.text import Ref

    out = set()
    for tref in trefs:
        try:
            oref = Ref(tref)
        except Exception:  # noqa: BLE001, S112 -- MongoDB matches nothing for a string that is no ref
            continue
        out |= set(reader.hits_for_ref(oref))
    return out


def _ids_for_title_regex(reader, pattern) -> set | None:
    """Ids of the links with an end in a work a `refs` regex anchored by literal text can match (`^<title>...`: what
    the title cascades and the link helpers send): the works whose title the literal starts with, or that start with
    the literal. No such work: no links (a title that was deleted or renamed away). None when the pattern is not
    anchored by literal text."""
    m = re.match(r"\^((?:[^\\.^$*+?()\[\]{}|]|\\.)+)", pattern)
    if not m:
        return None
    literal = re.sub(r"\\(.)", r"\1", m.group(1))  # the escapes Ref.regex() and re.escape() write
    stem = literal.rstrip(" ,:.")
    if not stem:
        return None
    return {
        i
        for (i,) in reader.reader.fetch(
            """WITH w AS (SELECT work_id FROM work
                          WHERE left(%(t)s, length(title)) = title OR left(title, length(%(t)s)) = %(t)s)
               SELECT e.link_id FROM link_end e JOIN chunk c ON c.chunk_id = e.chunk_id JOIN w USING (work_id)
               UNION
               SELECT e.link_id FROM link_end e JOIN anchor a ON a.anchor_id = e.anchor_id
               JOIN structure s ON s.structure_id = a.structure_id JOIN w ON w.work_id = s.work_id""",
            {"t": stem},
        )
    }


def _candidate_ids(reader, query) -> set | None:
    """Link ids that can match `query`, from the conditions that name refs, ids, a generator or a found-in version
    (their intersection); None when the query has no such condition. The caller filters the documents with
    `_doc_matches`, so a superset is right."""
    if isinstance(query, RefClause):
        return set(reader.hits_for_ref(query.oref))
    found = []
    for key, cond in query.items():
        ids = None
        if key == "$and" and isinstance(cond, list):
            parts = [c for c in (_candidate_ids(reader, q) for q in cond) if c is not None]
            ids = set.intersection(*parts) if parts else None
        elif key == "$or" and isinstance(cond, list) and cond:
            parts = [_candidate_ids(reader, q) for q in cond]
            ids = set().union(*parts) if all(p is not None for p in parts) else None
        elif key == "_id":
            values = cond.get("$in") if isinstance(cond, dict) and set(cond) == {"$in"} else [cond]
            ids = {v for v in values if isinstance(v, int)}
        elif key in _REF_FIELDS:
            if isinstance(cond, str):
                ids = _ids_for_trefs(reader, [cond])
            elif isinstance(cond, list) and all(isinstance(v, str) for v in cond):
                parts = [_ids_for_trefs(reader, [v]) for v in cond]
                ids = set.intersection(*parts) if parts else set()
            elif isinstance(cond, dict) and set(cond) == {"$in"} and all(isinstance(v, str) for v in cond["$in"]):
                ids = _ids_for_trefs(reader, cond["$in"])
            elif isinstance(cond, dict) and set(cond) == {"$regex"} and isinstance(cond["$regex"], str):
                ids = _ids_for_title_regex(reader, cond["$regex"])
            elif isinstance(cond, dict) and set(cond) == {"$all"} and all(isinstance(v, str) for v in cond["$all"]):
                parts = [_ids_for_trefs(reader, [v]) for v in cond["$all"]]
                ids = set.intersection(*parts) if parts else set()
        elif key == "generated_by" and isinstance(cond, str):
            ids = {i for (i,) in reader.reader.fetch("SELECT link_id FROM link WHERE generated_by = %s", (cond,))}
        elif key == "source_text_oid" and cond is not None and not isinstance(cond, dict):
            ids = {
                i
                for (i,) in reader.reader.fetch(
                    "SELECT l.link_id FROM link l JOIN edition_work ew ON ew.edition_id = l.found_in_edition_id "
                    "WHERE ew.public_id = %s",
                    (str(cond),),
                )
            }
        if ids is not None:
            found.append(ids)
    return set.intersection(*found) if found else None


def _doc_matches(doc, query) -> bool:
    """MongoDB's conditions on a rebuilt link document (`mongo_face.matches`, plus `$and` and nested `$or`)."""
    from text_model.repository.mongo_face import matches

    for key, cond in query.items():
        if key == "$and":
            if not all(_doc_matches(doc, q) for q in cond):
                return False
        elif key == "$or":
            if not any(_doc_matches(doc, q) for q in cond):
                return False
        elif not matches(doc, {key: cond}):
            return False
    return True


def _is_every_link(query) -> bool:
    return isinstance(query, dict) and not query and type(query) is dict


def iter_link_documents(batch_size=20000, limit=None):
    """Every link as a MongoDB document, in link id order, `batch_size` at a time (the links export): no more than
    one batch is held."""
    reader = LinkReader()
    last, done = 0, 0
    while limit is None or done < limit:
        n = batch_size if limit is None else min(batch_size, limit - done)
        ids = [i for (i,) in reader.reader.fetch(
            "SELECT link_id FROM link WHERE link_id > %s ORDER BY link_id LIMIT %s", (last, n))]  # fmt: skip
        if not ids:
            return
        yield from reader.documents(reader.load(ids))
        last, done = ids[-1], done + len(ids)


class LinksCursor:
    def __init__(self, collection, query, projection):
        if projection is not None:
            raise UnsupportedQuery(f"projection {projection!r} on links is not supported on Postgres")
        self._collection = collection
        self._query = query
        self._skip = 0
        self._limit = 0
        self._docs = None

    def sort(self, *_args, **_kwargs):
        raise UnsupportedQuery("sorting links is not supported on Postgres (LinkSet has no order)")

    def skip(self, n):
        self._skip = n or 0
        return self

    def limit(self, n):
        self._limit = n or 0
        return self

    def hint(self, _index):
        raise UnsupportedQuery("index hints are not supported on Postgres")

    def _materialize(self):
        if self._docs is None:
            if _is_every_link(self._query) and self._limit:
                # a page of every link, in id order (`LinkSet(limit=..., page=...)`: the page rank job)
                reader = LinkReader()
                ids = [i for (i,) in reader.reader.fetch(
                    "SELECT link_id FROM link ORDER BY link_id OFFSET %s LIMIT %s", (self._skip, self._limit))]  # fmt: skip
                self._docs = _hooked_documents(self._query, reader.documents(reader.load(ids))) if ids else []
                return self._docs
            docs = self._collection.find_documents(self._query)[self._skip :]
            self._docs = docs[: self._limit] if self._limit else docs
        return self._docs

    def __iter__(self):
        return iter(self._materialize())

    def distinct(self, field):
        raise UnsupportedQuery(f"distinct({field!r}) on links is not supported on Postgres")


class LinksCollection:
    """`links` for `Link` / `LinkSet` when the domain is on Postgres: `LinkSet(ref)` queries and loads by `_id`."""

    name = "links"

    def find_documents(self, query) -> list[dict]:
        reader = LinkReader()
        if isinstance(query, RefLinkQuery):
            rows = reader.rows_for_ref(query.oref)
            docs = reader.documents(rows)
        elif isinstance(query, dict) and set(query) == {"_id"} and isinstance(query["_id"], int):
            docs = reader.documents(reader.load([query["_id"]]))
        elif isinstance(query, LinksQuery):
            return query.documents()  # already through the hook
        elif isinstance(query, dict) and query:
            # what the write path and the link helpers send: candidates through the refs (or the generator, the
            # found-in version, the ids) the query names, then MongoDB's own conditions on the rebuilt documents
            ids = _candidate_ids(reader, query)
            if ids is None:
                raise UnsupportedQuery(
                    f"links query {query!r} is not supported on Postgres: it names no ref, id, generator or source "
                    "version to find the links by"
                )
            docs = [d for d in reader.documents(reader.load(sorted(ids))) if _doc_matches(d, query)]
        else:
            raise UnsupportedQuery(
                f"links query {query!r} is not supported on Postgres (LinkSet(ref), load by id, a page of every link "
                "(`limit`), or the functions of text_model.repository.links)"
            )
        return _hooked_documents(query, docs)

    def find(self, query=None, projection=None):
        return LinksCursor(self, query, projection)

    def find_one(self, query=None, projection=None):
        for doc in self.find(query, projection).limit(1):
            return doc
        return None

    def count_documents(self, query, skip=0, limit=0, hint=None):
        if hint:
            raise UnsupportedQuery("index hints are not supported on Postgres")
        if isinstance(query, RefLinkQuery) and not skip and not limit and not MONGO_FORMS:
            return LinkReader().count_for_ref(query.oref)
        if _is_every_link(query) and not skip and not limit:
            return LinkReader().reader.fetch("SELECT count(*) FROM link")[0][0]
        if isinstance(query, LinksQuery) and not skip and not limit:
            counted = query.count()
            if counted is not None:
                return counted
        docs = self.find(query).skip(skip).limit(limit)
        return len(docs._materialize())

    def delete_many(self, query):
        """`LinkSet.delete(bulk_delete=True)`: the links the query finds, deleted in one unit."""
        from text_model.repository.write_links import delete_links

        return delete_links([d["_id"] for d in self.find_documents(query)])

    def _refuse(self, *_args, **_kwargs):
        raise PostgresWriteNotImplemented(
            "this write of links is not implemented on Postgres (Link.save, Link.delete and LinkSet.delete are)"
        )

    insert_one = insert_many = replace_one = update_one = update_many = delete_one = _refuse
    find_one_and_update = find_one_and_replace = find_one_and_delete = bulk_write = _refuse
