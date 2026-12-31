"""Text read from the relational tables (domain `text`): strings rendered back to the HTML MongoDB holds, and jagged
arrays of a node in the shape a Mongo version's `chapter` has there.

What is read, in order (complete-model.md 4.1, 4.2):

* the work's canonical structure (`WorkLayout`): its jagged-array nodes with their schema key path (the keys of the
  Mongo `chapter` dict), depth and stored `index_offsets_by_depth` (Decided 37);
* PLACEMENT rows of a node, optionally only a range of its top-level addresses (the part of the hot query that a
  `$slice` projection did in Mongo), joined to CHUNK_EDITION for the chosen editions;
* STRING rows and their STRING_STYLE / STRING_FOOTNOTE / STRING_MARKER rows (footnote bodies recursively), rendered
  with `text_model.markup.render` and the dibbur hamatchil pair in force for the (edition, work), resolved in the one
  fixed order (`EditionRules.for_work`, `resolve_dh_pair`).

Array shape. Placement addresses are displayed numbers; array positions subtract the node's offsets. Positions with
no CHUNK_EDITION row are padded the way Mongo pads (`""` at segment level, `[]` above it), up to the last position
with text. Empty placeholders were not migrated (complete-model.md 4.1, "Not migrated"), so a Mongo array that ended
in empty placeholders is longer than the one rebuilt here; the parity suites accept exactly that difference
(rule `empty_placeholders_not_stored`).

Every function takes a `Reader` (text_model.repository.library_docs) so statements are counted.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field

from text_model.markup import FootnoteRow, MarkerRow, ParsedString, StyleRow, render
from text_model.markup.model import EditionRules

# ---------------------------------------------------------------------------------------------------------------------
# strings
# ---------------------------------------------------------------------------------------------------------------------

_STRINGS_SQL = "SELECT string_id, plain_text, dibbur_hamatchil, raw_html FROM string WHERE string_id = ANY(%s)"
_STYLES_SQL = """SELECT string_id, char_start, char_end, position, depth, style, html_attrs, tag_raw, html_attrs_raw,
                        is_unclosed
                 FROM string_style WHERE string_id = ANY(%s) ORDER BY string_id, position"""
_MARKERS_SQL = """SELECT string_id, char_start, char_end, position, depth, kind, marker_data, html_attrs_raw,
                         target_chunk_id, target_anchor_id
                  FROM string_marker WHERE string_id = ANY(%s) ORDER BY string_id, position"""
_FOOTNOTES_SQL = """SELECT string_id, char_start, position, depth, marker_label, html_attrs_raw, body_string_id
                    FROM string_footnote WHERE string_id = ANY(%s) ORDER BY string_id, position"""


# Markup rows are read in batches of this many strings. Before migration 0012 the planner underestimated the distinct
# `string_id` values of the markup tables (string_style: 183,340 estimated against 1.5 million) and scanned the whole
# table for a long id list (2.3 s for 4,866 strings). With the corrected statistics `string_style` uses its index for
# the whole list (25 ms), but `string_marker` and `string_footnote` (540,000 rows each) still get a parallel
# sequential scan (20 to 30 ms each) where batches of 1,000 take 0.4 ms each: batching stays (schema-reference.md
# section 9, "Statistics of the markup tables").
MARKUP_BATCH = 1000


def _batched(reader, sql, ids):
    rows = []
    for i in range(0, len(ids), MARKUP_BATCH):
        rows.extend(reader.fetch(sql, (ids[i : i + MARKUP_BATCH],)))
    return rows


def load_parsed(reader, string_ids) -> dict:
    """string_id -> ParsedString rebuilt from its rows, footnote bodies attached recursively. 4 statements per level
    of footnote nesting (bodies are strings of their own)."""
    out: dict = {}
    attach = []
    pending = list(dict.fromkeys(string_ids))
    while pending:
        for sid, plain, dh, raw in reader.fetch(_STRINGS_SQL, (pending,)):
            out[sid] = ParsedString(plain_text=plain, dibbur_hamatchil=dh, raw_html=raw)
        # a string with raw_html renders it verbatim: its markup rows (there are none) need not be read
        structured = [s for s in pending if s in out and out[s].raw_html is None]
        if not structured:
            break
        for r in _batched(reader, _STYLES_SQL, structured):
            out[r[0]].styles.append(StyleRow(*r[1:]))
        for r in _batched(reader, _MARKERS_SQL, structured):
            out[r[0]].markers.append(MarkerRow(*r[1:]))
        bodies = []
        for sid, char_start, position, depth, label, attrs_raw, body_id in _batched(reader, _FOOTNOTES_SQL, structured):
            fn = FootnoteRow(
                char_start=char_start, position=position, depth=depth, marker_label=label, html_attrs_raw=attrs_raw
            )
            out[sid].footnotes.append(fn)
            if body_id is not None:
                attach.append((fn, body_id))
                bodies.append(body_id)
        pending = [b for b in dict.fromkeys(bodies) if b not in out]
    for fn, body_id in attach:
        fn.body = out.get(body_id)
    return out


# A renderer used instead of `render` while a parity-suite oracle is active (sefaria/tests/parity/oracles.py: dash-form
# dibbur hamatchil rendered as MongoDB stored it). Empty in the application.
RENDER_OVERRIDE: list = []


def render_cells(reader, cells) -> list[str]:
    """HTML of each cell, a (string_ids, string_separator, EditionRules) triple: the cell's strings rendered with the
    pair in force and joined by the separator (every chunk-edition holds one string in the loaded data)."""
    parsed = load_parsed(reader, [s for ids, _, _ in cells for s in ids])
    renderer = RENDER_OVERRIDE[-1] if RENDER_OVERRIDE else None
    out = []
    for ids, separator, rules in cells:
        if renderer is None:
            htmls = (render(parsed[s], edition_rules=rules) for s in ids if s in parsed)
        else:
            htmls = (renderer(parsed[s], rules) for s in ids if s in parsed)
        out.append((separator or "").join(htmls))
    return out


# ---------------------------------------------------------------------------------------------------------------------
# a work's canonical structure
# ---------------------------------------------------------------------------------------------------------------------


@dataclass
class LayoutNode:
    node_id: int
    path: tuple  # schema keys below the root: the keys of the Mongo `chapter` dict
    kind: str
    depth: int | None = None
    offsets: dict | None = None
    parent_id: int | None = None
    position: int = 0


@dataclass
class WorkLayout:
    work_id: int
    structure_id: int | None
    nodes: dict = field(default_factory=dict)  # node_id -> LayoutNode
    by_path: dict = field(default_factory=dict)  # key path -> node_id (jagged-array and schema nodes)
    children: dict = field(default_factory=dict)  # node_id -> [child node_id] in schema order
    root_id: int | None = None

    def jagged_nodes(self) -> list[LayoutNode]:
        return [n for n in self.nodes.values() if n.kind == "jagged_array"]

    def node_for_path(self, path) -> LayoutNode | None:
        node_id = self.by_path.get(tuple(path))
        return self.nodes.get(node_id) if node_id is not None else None


_LAYOUT_SQL = """
SELECT n.node_id, n.parent_id, n.position, n.node_key, n.kind, j.depth, j.index_offsets_by_depth, s.structure_id
FROM structure s JOIN node n ON n.structure_id = s.structure_id
LEFT JOIN jagged_array_node j ON j.node_id = n.node_id
WHERE s.work_id = %s AND s.is_canonical
ORDER BY n.parent_id NULLS FIRST, n.position
"""

_layouts: dict = {}
LAYOUT_CACHE_SIZE = 2000


def work_layout(reader, work_id: int) -> WorkLayout:
    """The canonical structure of a work: 1 statement, then kept per process (structures are library metadata, which
    the Postgres face does not write; a later write slice must drop the entry)."""
    hit = _layouts.get(work_id)
    if hit is not None:
        return hit
    import json

    layout = WorkLayout(work_id, None)
    rows = reader.fetch(_LAYOUT_SQL, (work_id,))
    keys = {}
    for node_id, parent_id, position, node_key, kind, depth, offsets, structure_id in rows:
        layout.structure_id = structure_id
        if isinstance(offsets, str):
            offsets = json.loads(offsets)
        layout.nodes[node_id] = LayoutNode(node_id, (), kind, depth, offsets or None, parent_id, position)
        # the loader suffixed a duplicate sibling key with "#<n>" (schema_walk); its content was not migrated
        keys[node_id] = node_key
        if parent_id is None:
            layout.root_id = node_id
        else:
            layout.children.setdefault(parent_id, []).append(node_id)

    def walk(node_id, path):
        node = layout.nodes[node_id]
        node.path = path
        if "#" not in (keys.get(node_id) or ""):
            layout.by_path.setdefault(path, node_id)
        for child in layout.children.get(node_id, []):
            walk(child, (*path, keys[child]))

    if layout.root_id is not None:
        walk(layout.root_id, ())
    if len(_layouts) >= LAYOUT_CACHE_SIZE:
        _layouts.clear()
    _layouts[work_id] = layout
    return layout


def clear_layouts():
    _layouts.clear()


# ---------------------------------------------------------------------------------------------------------------------
# addresses <-> array positions
# ---------------------------------------------------------------------------------------------------------------------


def _offset(offsets, level: int, raw_outer) -> int:
    if not offsets:
        return 0
    o = offsets.get(str(level + 1))
    if o is None:
        return 0
    try:
        for i in raw_outer:
            o = o[i]
    except (IndexError, TypeError, KeyError):
        return 0
    return o if isinstance(o, int) and not isinstance(o, bool) else 0


def raw_indices(address, offsets) -> tuple:
    """0-based array positions of a displayed address (Decided 37: displayed = position + 1 + offset). The 0 padding of
    a string placed where a section belongs (Decided 54) ends the address: its positions are shorter than the node's
    depth, as the string sits in the MongoDB array."""
    raw = []
    for level, number in enumerate(address):
        if number == 0:
            break
        raw.append(number - 1 - _offset(offsets, level, raw))
    return tuple(raw)


def displayed_number(raw_outer, raw_position: int, offsets) -> int:
    """The displayed number of array position `raw_position` at the level below `raw_outer`."""
    return raw_position + 1 + _offset(offsets, len(raw_outer), raw_outer)


# ---------------------------------------------------------------------------------------------------------------------
# jagged arrays
# ---------------------------------------------------------------------------------------------------------------------


def build_jagged(items, depth: int, start: int = 0):
    """A Mongo-shaped jagged array from (raw position tuple, html) items of one node: positions shifted by `start` at
    the top level, gaps padded with "" (segment level) and [] (above), each list as long as its last position with
    text. An item shorter than `depth` is a string where a section belongs (Decided 54) and takes that position, as in
    the MongoDB array; nothing is ever deeper than `depth`."""
    root: list = []
    for raw, html in items:
        cur = root
        top = raw[0] - start
        path = (top, *raw[1:])
        for level, pos in enumerate(path):
            last = level == len(path) - 1
            while len(cur) <= pos:
                cur.append("" if level == depth - 1 else [])
            if last:
                cur[pos] = html
            else:
                cur = cur[pos]
    return root


# ---------------------------------------------------------------------------------------------------------------------
# reading text of nodes
# ---------------------------------------------------------------------------------------------------------------------

_NODE_CELLS_SQL = """
SELECT p.node_id, p.address_numbers, ce.edition_id, ce.string_ids, ce.string_separator
FROM placement p JOIN chunk_edition ce ON ce.chunk_id = p.chunk_id
WHERE p.node_id = ANY(%s) AND ce.edition_id = ANY(%s) {range}
ORDER BY p.ordinal
"""
_RANGE_SQL = "AND p.address_numbers >= %s AND p.address_numbers <= %s"

_STRUCTURE_CELLS_SQL = """
SELECT p.node_id, p.address_numbers, ce.edition_id, ce.string_ids, ce.string_separator
FROM placement p JOIN chunk_edition ce ON ce.chunk_id = p.chunk_id
WHERE p.structure_id = %s AND ce.edition_id = ANY(%s)
ORDER BY p.ordinal
"""

MAX_INT = 2**31 - 1


def node_cells(reader, node_ids, edition_ids, lo=None, hi=None) -> list:
    """(node_id, address, edition_id, string_ids, separator) of the nodes for the editions, in reading order; only the
    addresses between `lo` and `hi` (displayed address prefixes, inclusive; None: the whole node). 1 statement."""
    if lo is None:
        return reader.fetch(_NODE_CELLS_SQL.format(range=""), (list(node_ids), list(edition_ids)))
    return reader.fetch(
        _NODE_CELLS_SQL.format(range=_RANGE_SQL), (list(node_ids), list(edition_ids), list(lo), list(hi))
    )


def structure_cells(reader, structure_id, edition_ids) -> list:
    return reader.fetch(_STRUCTURE_CELLS_SQL, (structure_id, list(edition_ids)))


def render_node_rows(reader, rows, rules_by_edition) -> dict:
    """{(node_id, edition_id): [(raw address, html)]} for rows of node_cells / structure_cells, rendered."""
    cells = [(sids, sep, rules_by_edition.get(eid)) for _nid, _addr, eid, sids, sep in rows]
    htmls = render_cells(reader, cells)
    out = defaultdict(list)
    for (node_id, address, edition_id, _s, _sep), html in zip(rows, htmls):
        out[(node_id, edition_id)].append((tuple(address), html))
    return out


# ---------------------------------------------------------------------------------------------------------------------
# linker spans on dash-form dibbur hamatchil strings
# ---------------------------------------------------------------------------------------------------------------------

# A string rendered from a split dash-form dibbur hamatchil (complete-model.md Decided 50, owner ruling E): the DH
# (plain text, no markup: `dh_candidates.dash_pair`) inside the added `<b>`...`</b>`, then the dash separator.
_DASH_RENDERED = re.compile(r"^<b>([^<>&]{1,80}?)</b>(\s*[-–—]\s)")
_OPEN, _CLOSE = len("<b>"), len("</b>")


def apply_linker_spans(chunk, html: str) -> str:
    """`chunk.apply_spans_to_text(html)` for text read from Postgres, where a split dash-form dibbur hamatchil renders
    bold (Decided 50). The linker's spans (`marked_up_text_chunks`, MongoDB) count characters of the string MongoDB
    holds, `dh - body`; the rendering is `<b>dh</b> - body`, so every span after the DH is 7 characters later and
    every span inside it 3. The spans are re-based by exactly those positions, from the stored pieces, and applied
    with MongoDB's own guard (the span's text must equal the source at its range) and its own `<a>` tags, whose
    `data-range` keeps MongoDB's offsets. A span that starts inside the DH and ends after it cannot be nested in the
    bold: it is applied as MongoDB applies it, over the plain DH (that string then renders without the bold, exactly
    as MongoDB serves it).

    A rendered `<b>dh</b> - body` can also be a bold DH with a dash separator that MongoDB already holds in that form
    (the stored rows do not say which: 1,003 split strings). The spans themselves decide: re-based only when some span
    matches the dash-form source and none matches the rendered string as it is; otherwise MongoDB's method applies
    unchanged (measured: 20,858 segments decided by the first case, 275 by the second, none by both)."""
    match = _DASH_RENDERED.match(html)
    if match is None:
        return chunk.apply_spans_to_text(html)
    dh = match.group(1)
    n = len(dh)
    source = dh + html[n + _OPEN + _CLOSE :]
    spans = [sp for sp in chunk.get_span_objects(reverse=True) if not (sp.deleted and not sp._debug)]

    def matches(text, sp):
        start, end = max(0, sp.char_range[0]), min(len(text), sp.char_range[1])
        return start < end and sp.text == text[start:end]

    if not any(matches(source, sp) for sp in spans) or any(matches(html, sp) for sp in spans):
        return chunk.apply_spans_to_text(html)
    # `mongo` is MongoDB's string as MarkedUpTextChunk.apply_spans_to_text edits it (its guard reads the edited
    # string); `out` is the same edits on the rendering. Spans come by start, last first, so every edit is at or after
    # the current start and the shift of the positions before it does not change.
    mongo, out, bold = source, html, True
    for sp in spans:
        start, end = max(0, sp.char_range[0]), min(len(mongo), sp.char_range[1])
        if start >= end or sp.text != mongo[start:end]:
            continue  # MongoDB's guard rejects it too
        wrapped = sp.wrap_span_in_a_tag()
        mongo = mongo[:start] + wrapped + mongo[end:]
        if not bold:
            out = out[:start] + wrapped + out[end:]
        elif start >= n:
            out = out[: start + _OPEN + _CLOSE] + wrapped + out[end + _OPEN + _CLOSE :]
        elif end <= n:
            out = out[: start + _OPEN] + wrapped + out[end + _OPEN :]
        else:  # across the end of the DH: it cannot nest in the bold; MongoDB's string has no bold there
            out = out[_OPEN : _OPEN + start] + wrapped + out[end + _OPEN + _CLOSE :]
            bold = False
    return out


def rules_for(reader, work_id: int, edition_ids) -> dict:
    """{edition_id: EditionRules} in force for the work (override, then edition): 1 statement."""
    rows = reader.fetch(
        """SELECT ew.edition_id, e.dibbur_hamatchil_close, e.dibbur_hamatchil_separator, ew.dibbur_hamatchil_close,
                  ew.dibbur_hamatchil_separator
           FROM edition_work ew JOIN edition e USING (edition_id) WHERE ew.work_id = %s AND ew.edition_id = ANY(%s)""",
        (work_id, list(edition_ids)),
    )
    return {e: EditionRules.for_work(ec, es, wc, ws) for e, ec, es, wc, ws in rows}
