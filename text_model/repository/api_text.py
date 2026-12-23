"""Reads of the text endpoints of `/api/tm/` (text_model/api/text.py; contract: docs/text-data-model/new-apis.md).

Everything here returns rows, never a Mongo-shaped version document or jagged array:

* `locate`: a Sefaria `Ref` as (work, node, displayed address range). The node comes from the work's canonical
  structure kept per process (`text_content.work_layout`), so a warm read costs no statement for it;
* `cells`: the placements of the range with the editions that have text at each (1 statement). It answers three
  questions at once: which segments exist, which versions have text here, and which version fills a gap;
* `html`: the stored rendering (`chunk_edition_html`) of chosen (chunk, edition) pairs (1 statement; a pair without a
  stored row is rendered from its pieces, as every text read does);
* `neighbours`: the sections with text before and after an address range, in reading order (1 statement);
* `linker_chunks`: the linker's spans of the segments (MongoDB `marked_up_text_chunks`, which stays there, Decided
  27) in ONE query for all the segments and versions of the answer.
"""

from __future__ import annotations

from dataclasses import dataclass

from text_model.repository import text_content, versions
from text_model.repository.text_content import MAX_INT

# ---------------------------------------------------------------------------------------------------------------------
# versions of a work
# ---------------------------------------------------------------------------------------------------------------------


def work_versions(reader, title: str) -> list:
    """The work's versions (`versions.VersionRow`) in the decided version order: 1 statement."""
    return sorted(versions.version_rows(reader, titles=[title]), key=versions.order_key)


_WORK_ID_SQL = "SELECT work_id FROM work WHERE title = %s"


def work_id_of(reader, title: str, rows=None) -> int | None:
    """The work's id: from its version rows when there are any, else 1 statement."""
    if rows:
        return rows[0].work_id
    found = reader.fetch(_WORK_ID_SQL, (title,))
    return found[0][0] if found else None


# ---------------------------------------------------------------------------------------------------------------------
# a ref as an address
# ---------------------------------------------------------------------------------------------------------------------


@dataclass
class Location:
    """Where a ref's text is: a jagged-array node of the canonical structure and a range of displayed addresses in it
    (`lo`/`hi` None: the whole node). `section_lo`/`section_hi` bound the display sections the ref starts and ends
    in."""

    work_id: int
    structure_id: int | None
    node_id: int
    depth: int
    lo: tuple | None
    hi: tuple | None
    section_lo: tuple
    section_hi: tuple


def _displayed(sections, offsets) -> tuple:
    return versions._displayed(tuple(s - 1 for s in sections), offsets)


def locate(reader, oref, work_id: int) -> Location | None:
    """The location of a ref on a jagged-array node; None for any other node (a schema node with children, a
    dictionary or its entry, whose text is the lexicon's, a node the stored structure lacks)."""
    from sefaria.model.schema import JaggedArrayNode

    node = oref.index_node
    layout = text_content.work_layout(reader, work_id)
    if not isinstance(node, JaggedArrayNode):
        return None
    stored = layout.node_for_path(node.version_address())
    if stored is None or stored.kind != "jagged_array":
        return None
    depth = node.depth
    sections, to_sections = list(oref.sections), list(oref.toSections)
    lo = _displayed(sections, stored.offsets) if sections else None
    hi = _displayed(to_sections, stored.offsets) if sections else None
    if hi is not None:
        hi = (*hi, *(MAX_INT,) * (depth - len(hi)))
    # the display sections the ref starts and ends in: what "previous" and "next" are counted from
    section_lo = _displayed(sections[: depth - 1], stored.offsets)
    section_hi = _displayed(to_sections[: depth - 1], stored.offsets)
    section_hi = (*section_hi, *(MAX_INT,) * (depth - len(section_hi)))
    return Location(work_id, layout.structure_id, stored.node_id, depth, lo, hi, section_lo, section_hi)


# ---------------------------------------------------------------------------------------------------------------------
# the segments of a range and the editions with text at each
# ---------------------------------------------------------------------------------------------------------------------

# The placement range scan (placement_node_address) drives; chunk_edition's primary key is read once per placement
# for its editions (an index-only probe). A string placed where a section belongs (address padded with 0, Decided 54)
# is no segment.
_CELLS_SQL = """
SELECT p.address_numbers, p.chunk_id, array_agg(ce.edition_id)
FROM placement p JOIN chunk_edition ce ON ce.chunk_id = p.chunk_id
WHERE p.node_id = %s {range} AND 0 <> ALL(p.address_numbers)
GROUP BY p.ordinal, p.address_numbers, p.chunk_id
ORDER BY p.ordinal
"""


def cells(reader, location: Location) -> list:
    """[(displayed address, chunk_id, [edition_id])] of the location in reading order: 1 statement."""
    if location.lo is None:
        rows = reader.fetch(_CELLS_SQL.format(range=""), (location.node_id,))
    else:
        rows = reader.fetch(
            _CELLS_SQL.format(range=text_content._RANGE_SQL),
            (location.node_id, list(location.lo), list(location.hi)),
        )
    return [(tuple(address), chunk_id, editions) for address, chunk_id, editions in rows]


# Which of the editions have text anywhere in a node: per edition, placements are probed in address order until one
# has it (chunk_edition's primary key), so an edition that covers the node's start costs one probe. Measured on
# Genesis (1,533 placements, 56 editions): 2.5 ms, against 5.5 ms for SELECT DISTINCT over the join (48,000 rows).
# OFFSET 0 keeps the inner subquery a per-edition probe.
_NODE_EDITIONS_SQL = """
SELECT e.edition_id FROM unnest(%s::int[]) AS e(edition_id)
WHERE EXISTS (
    SELECT 1 FROM placement p
    WHERE p.node_id = %s AND EXISTS (
        SELECT 1 FROM chunk_edition ce WHERE ce.chunk_id = p.chunk_id AND ce.edition_id = e.edition_id)
    OFFSET 0)
"""


def editions_in_node(reader, node_id: int, edition_ids) -> set:
    """The editions among `edition_ids` with text anywhere in the node: 1 statement."""
    if not edition_ids:
        return set()
    return {e for (e,) in reader.fetch(_NODE_EDITIONS_SQL, (list(edition_ids), node_id))}


_HTML_SQL = """
SELECT h.chunk_id, h.edition_id, h.html FROM chunk_edition_html h
WHERE (h.chunk_id, h.edition_id) IN (SELECT * FROM unnest(%s::int[], %s::int[]))
"""
_PIECES_SQL = """
SELECT ce.chunk_id, ce.edition_id, ce.string_ids, ce.string_separator FROM chunk_edition ce
WHERE (ce.chunk_id, ce.edition_id) IN (SELECT * FROM unnest(%s::int[], %s::int[]))
"""


def html(reader, pairs, rules_by_edition) -> dict:
    """{(chunk_id, edition_id): html} of the pairs, from the stored rendering: 1 statement. A pair with no stored row
    is rendered from its pieces (`text_plain`'s rule: a missing row costs speed, never content)."""
    pairs = sorted(set(pairs))
    if not pairs:
        return {}
    args = ([c for c, _ in pairs], [e for _, e in pairs])
    out = {(c, e): h for c, e, h in reader.fetch(_HTML_SQL, args)}
    missing = [p for p in pairs if p not in out]
    if missing:
        from text_model.repository import text_plain

        rows = reader.fetch(_PIECES_SQL, ([c for c, _ in missing], [e for _, e in missing]))
        text_plain.MISSES += len(rows)
        rendered = text_content.render_cells(
            reader, [(sids, sep, rules_by_edition.get(e)) for _c, e, sids, sep in rows]
        )
        for (c, e, _s, _sep), one in zip(rows, rendered):
            out[(c, e)] = one
    return out


# ---------------------------------------------------------------------------------------------------------------------
# the sections with text before and after
# ---------------------------------------------------------------------------------------------------------------------

# Within the node, the placement index (node_id, address_numbers) gives the nearest address outside the sections; the
# node's own first and last ordinal then bound the search in the other nodes of the structure, in reading order
# (placement_structure_ordinal). Each branch is one index probe.
_NEIGHBOURS_SQL = """
(SELECT 'next' AS side, p.node_id, p.address_numbers FROM placement p
 WHERE p.node_id = %(node)s AND p.address_numbers > %(hi)s AND 0 <> ALL(p.address_numbers)
 ORDER BY p.address_numbers LIMIT 1)
UNION ALL
(SELECT 'prev', p.node_id, p.address_numbers FROM placement p
 WHERE p.node_id = %(node)s AND p.address_numbers < %(lo)s AND 0 <> ALL(p.address_numbers)
 ORDER BY p.address_numbers DESC LIMIT 1)
UNION ALL
(SELECT 'next_node', p.node_id, p.address_numbers FROM placement p
 WHERE p.structure_id = %(structure)s AND 0 <> ALL(p.address_numbers) AND p.ordinal > (
     SELECT q.ordinal FROM placement q WHERE q.node_id = %(node)s ORDER BY q.address_numbers DESC LIMIT 1)
 ORDER BY p.ordinal LIMIT 1)
UNION ALL
(SELECT 'prev_node', p.node_id, p.address_numbers FROM placement p
 WHERE p.structure_id = %(structure)s AND 0 <> ALL(p.address_numbers) AND p.ordinal < (
     SELECT q.ordinal FROM placement q WHERE q.node_id = %(node)s ORDER BY q.address_numbers LIMIT 1)
 ORDER BY p.ordinal DESC LIMIT 1)
"""


def neighbours(reader, location: Location) -> dict:
    """{"next": (node_id, address), "prev": (node_id, address)} (a side is absent at the end of the book): the first
    placement after the last display section of the location and the last one before its first, in reading order
    across the nodes of the structure. 1 statement."""
    rows = reader.fetch(
        _NEIGHBOURS_SQL,
        {
            "node": location.node_id,
            "structure": location.structure_id,
            "lo": list(location.section_lo),
            "hi": list(location.section_hi),
        },
    )
    found = {side: (node_id, tuple(address)) for side, node_id, address in rows}
    out = {}
    for side in ("next", "prev"):
        hit = found.get(side) or found.get(side + "_node")
        if hit:
            out[side] = hit
    return out


_FIRST_SQL = """
SELECT p.node_id, p.address_numbers FROM unnest(%s::int[]) WITH ORDINALITY n(node_id, i)
CROSS JOIN LATERAL (
    SELECT q.node_id, q.address_numbers FROM placement q
    WHERE q.node_id = n.node_id AND 0 <> ALL(q.address_numbers) {range}
    ORDER BY q.address_numbers LIMIT 1
) p
ORDER BY n.i LIMIT 1
"""


def first_placement(reader, node_ids, lo=None, hi=None):
    """(node_id, address) of the first placement of the nodes, taken in the order given (reading order), within
    `lo`..`hi` when given; None when none has text. 1 statement, one index probe per node."""
    if not node_ids:
        return None
    if lo is None:
        rows = reader.fetch(_FIRST_SQL.format(range=""), (list(node_ids),))
    else:
        rows = reader.fetch(
            _FIRST_SQL.format(range="AND q.address_numbers >= %s AND q.address_numbers <= %s"),
            (list(node_ids), list(lo), list(hi)),
        )
    return (rows[0][0], tuple(rows[0][1])) if rows else None


# ---------------------------------------------------------------------------------------------------------------------
# every version's text of a range (the translations list), and of many refs (bulk)
# ---------------------------------------------------------------------------------------------------------------------

_EDITIONS_TEXT_SQL = """
SELECT ce.edition_id, p.address_numbers, h.html,
       CASE WHEN h.html IS NULL THEN ce.string_ids END, CASE WHEN h.html IS NULL THEN ce.string_separator END
FROM placement p JOIN chunk_edition ce ON ce.chunk_id = p.chunk_id
LEFT JOIN chunk_edition_html h ON h.chunk_id = ce.chunk_id AND h.edition_id = ce.edition_id
WHERE p.node_id = %s {range} AND ce.edition_id = ANY(%s) AND 0 <> ALL(p.address_numbers)
ORDER BY p.ordinal
"""


def editions_text(reader, location: Location, edition_ids, rules_by_edition) -> dict:
    """{edition_id: [(address, html)]} of the location in reading order for the editions: 1 statement."""
    if not edition_ids:
        return {}
    if location.lo is None:
        rows = reader.fetch(_EDITIONS_TEXT_SQL.format(range=""), (location.node_id, list(edition_ids)))
    else:
        rows = reader.fetch(
            _EDITIONS_TEXT_SQL.format(range=text_content._RANGE_SQL),
            (location.node_id, list(location.lo), list(location.hi), list(edition_ids)),
        )
    out: dict = {}
    missing = []
    for edition_id, address, one, string_ids, separator in rows:
        items = out.setdefault(edition_id, [])
        if one is None:
            missing.append((items, len(items), string_ids, separator, rules_by_edition.get(edition_id)))
        items.append((tuple(address), one))
    if missing:
        rendered = text_content.render_cells(reader, [(sids, sep, rules) for _i, _n, sids, sep, rules in missing])
        for (items, n, *_rest), one in zip(missing, rendered):
            items[n] = (items[n][0], one)
    return out


# ---------------------------------------------------------------------------------------------------------------------
# the linker's spans (MongoDB)
# ---------------------------------------------------------------------------------------------------------------------


def linker_chunks(refs, version_titles) -> dict:
    """{(ref, versionTitle, language): MarkedUpTextChunk} for the segment refs in the versions named: ONE MongoDB
    query on the index (ref, versionTitle, language), where the old texts endpoint ran one per segment and
    version."""
    if not refs or not version_titles:
        return {}
    from sefaria.model.marked_up_text_chunk import MarkedUpTextChunk
    from sefaria.system.database import db

    query = {"ref": {"$in": list(refs)}, "versionTitle": {"$in": list(version_titles)}}
    out = {}
    for doc in db.marked_up_text_chunks.find(query):
        out[(doc["ref"], doc["versionTitle"], doc.get("language"))] = MarkedUpTextChunk(doc)
    return out


# ---------------------------------------------------------------------------------------------------------------------
# the translations page of a language
# ---------------------------------------------------------------------------------------------------------------------


_STORED_FIRST_SQL = "SELECT work_id, first_section_ref FROM work_availability_state WHERE work_id = ANY(%s)"


def first_sections(reader, works) -> dict:
    """{title: first section ref} of (title, work_id) pairs, as the old endpoint reads it from each work's version
    state: the stored state (`work_availability_state`, Decided 57, the one TocTree reads), computed from the
    placements only for a work without a stored row. 1 statement (2 when some work has no row).

    Computing every one (`availability.first_section_refs`, one statement over the placements of each work) took
    1.9 s for the 6,225 works with a Hebrew version, the stored rows 0.1 s."""
    from text_model.repository import availability

    if availability.STATE_SOURCE != "stored":
        return availability.first_section_refs(reader, works)
    stored = dict(reader.fetch(_STORED_FIRST_SQL, ([work_id for _, work_id in works],)))
    missing = [(title, work_id) for title, work_id in works if work_id not in stored]
    out = {title: stored[work_id] for title, work_id in works if work_id in stored}
    if missing:
        out.update(availability.first_section_refs(reader, missing))
    return out


def translation_rows(reader, lang: str) -> list:
    """(work title, version title, language family, first section ref of the work) of the versions in `lang` (of
    works complete in English only, when `lang` is "en"), in the order the old endpoint lists them: the index's
    `order`, then the version's priority, highest first. 2 statements: the versions (EDITION_WORK, EDITION, WORK) and
    the first section with text of their works. The index's fields are the library's."""
    from sefaria.model import library

    rows = reader.fetch(
        versions._TRANSLATIONS_SQL.format(complete="AND w.is_complete_en" if lang == "en" else ""), (lang,)
    )
    refs = first_sections(reader, list({(title, work_id) for work_id, title, *_ in rows}))
    by_mongo_id = versions._tie_order[-1] == "mongo_id"
    out = []
    for _work_id, title, priority, vtitle, direction, language, family, public_id in rows:
        legacy = "he" if direction == "rtl" else "en"
        try:
            order = getattr(library.get_index(title), "order", None) or []
        except Exception:  # noqa: BLE001 -- a work with no index record: listed nowhere
            order = []
        first = order[0] if order else None
        second = order[1] if len(order) > 1 else None
        p = versions._number(priority)
        key = (first is not None, first or 0, second is not None, second or 0, p is None, -(p or 0))
        tie = (title, public_id if by_mongo_id else vtitle)
        out.append((key, tie, (title, vtitle, versions._language_family(language, family, legacy), refs.get(title))))
    out.sort(key=lambda item: item[1])
    out.sort(key=lambda item: item[0])
    return [row for _, _, row in out]


# ---------------------------------------------------------------------------------------------------------------------
# a random segment
# ---------------------------------------------------------------------------------------------------------------------

_ADDRESS_COUNTS_SQL = (
    "SELECT node_id, array_length(addresses, 1) FROM text_availability_node "
    "WHERE node_id = ANY(%s) AND array_length(addresses, 1) > 0 ORDER BY node_id"
)
_ADDRESS_AT_SQL = "SELECT addresses[%s:%s] FROM text_availability_node WHERE node_id = %s"


def random_address(reader, work_id: int, choose):
    """(node id, displayed address) of one address with text of a work, every address as likely as any other, or
    None when the work has no text on a jagged-array node: 2 statements on `text_availability_node` (the stored list
    of the addresses with text of each node; no scan of placements, no ORDER BY random()). `choose(n)` picks a
    number below n."""
    layout = text_content.work_layout(reader, work_id)
    node_ids = [node.node_id for node in layout.jagged_nodes()]
    counts = reader.fetch(_ADDRESS_COUNTS_SQL, (node_ids,)) if node_ids else []
    total = sum(n for _, n in counts)
    if not total:
        return None
    at = choose(total)
    for node_id, n in counts:
        if at < n:
            found = reader.fetch(_ADDRESS_AT_SQL, (at + 1, at + 1, node_id))
            address = found[0][0][0] if found and found[0][0] else None
            return (node_id, tuple(address)) if address else None
        at -= n
    return None
