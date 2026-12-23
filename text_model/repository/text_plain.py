"""The stored rendering of text: `chunk_edition_html` holds, per chunk-edition, the HTML string that rendering its
STRING rows and their markup gives, and text reads serve it instead of rendering on every read
(complete-model.md Decided 65; measurements in docs/text-data-model/reports/read_performance_round2.md).

Derived data, stored and checked against its derivation:

* written by every text write for the cells it changes (`write_text._write_rendered`), re-rendered for a work's
  edition when the dibbur hamatchil rules in force for it change (`write_versions.move_work_edition`), deleted and
  moved with its chunk-edition (the foreign key cascades);
* `manage.py check_rendered_text` renders every chunk-edition from its pieces and compares (`--repair` rewrites the
  rows that differ or are missing; the end of a `texts` or `markup` load runs it for the works loaded);
* a chunk-edition without a row is rendered from its pieces on read (`MISSES` counts them), so a missing row costs
  speed, never content. A row that differs from its rendering is what the check finds.

Works, nodes, chunks, placements and editions are read exactly as in `text_content`; only the strings differ.
`settings.TEXT_RENDERED_CACHE` (environment variable `TEXT_RENDERED_CACHE`, default on) switches the read path:
off, every string is rendered from its pieces (`text_content.render_node_rows`), which is also what happens while a
parity oracle replaces the renderer (`text_content.RENDER_OVERRIDE`).

Levels:

* face level (`node_html`, `structure_html`, `cells_html`): what `versions.SliceLoader`, `versions.version_chapter`
  and the bulk read of linked sections call; the shape of `text_content.render_node_rows`, 1 statement (plus the
  piece statements for rows that are missing);
* the check (`differences`, `store`);
* repository level (`section_*`, `structure_*`): the strings of an address range or a whole structure for given
  editions, by each method, so the methods can be timed head to head without the model classes in between (the
  measurements of reports/plain_string_read_experiment.md, where the table began as an experiment).

Every function takes a `Reader` (text_model.repository.library_docs) so statements are counted.
"""

from __future__ import annotations

from collections import defaultdict

from text_model.repository import text_content

# chunk-editions served by rendering because their row was missing (this process)
MISSES = 0


def enabled() -> bool:
    """Is text read from the stored rendering? Not while a parity oracle replaces the renderer: the stored strings
    are the application's rendering."""
    from django.conf import settings

    return bool(getattr(settings, "TEXT_RENDERED_CACHE", True)) and not text_content.RENDER_OVERRIDE


# ---------------------------------------------------------------------------------------------------------------------
# face level: the shape of text_content.render_node_rows
# ---------------------------------------------------------------------------------------------------------------------

# The placement range scan (placement_node_address, or placement_structure_ordinal for a structure) drives the join;
# each placement probes chunk_edition's primary key (chunk_id, edition_id) once per requested edition, and the stored
# rendering's by the same key. The chunk-edition's strings travel only when it has no stored rendering.
_CACHED_SQL = """
SELECT p.node_id, p.address_numbers, ce.edition_id, h.html,
       CASE WHEN h.html IS NULL THEN ce.string_ids END, CASE WHEN h.html IS NULL THEN ce.string_separator END
FROM placement p JOIN chunk_edition ce ON ce.chunk_id = p.chunk_id
LEFT JOIN chunk_edition_html h ON h.chunk_id = ce.chunk_id AND h.edition_id = ce.edition_id
WHERE {where}
ORDER BY p.ordinal
"""
_NODE_CACHED_SQL = _CACHED_SQL.format(where="p.node_id = ANY(%s) AND ce.edition_id = ANY(%s) {range}")
_STRUCTURE_CACHED_SQL = _CACHED_SQL.format(where="p.structure_id = %s AND ce.edition_id = ANY(%s)")


def _served(reader, rows, rules_by_edition) -> dict:
    """{(node_id, edition_id): [(address, html)]} for rows of _CACHED_SQL: the stored rendering, and the rendering
    of the pieces for a chunk-edition without one."""
    global MISSES  # noqa: PLW0603 -- a counter for measuring
    out = defaultdict(list)
    missing = []
    for node_id, address, edition_id, html, string_ids, separator in rows:
        items = out[(node_id, edition_id)]
        if html is None:
            missing.append((items, len(items), string_ids, separator, rules_by_edition.get(edition_id)))
        items.append((tuple(address), html))
    if missing:
        MISSES += len(missing)
        htmls = text_content.render_cells(reader, [(sids, sep, rules) for _i, _n, sids, sep, rules in missing])
        for (items, n, *_rest), html in zip(missing, htmls):
            items[n] = (items[n][0], html)
    return out


def node_html(reader, node_ids, edition_ids, lo=None, hi=None, rules_by_edition=None) -> dict:
    """{(node_id, edition_id): [(address, html)]}: what text_content.render_node_rows returns for node_cells, only
    addresses between `lo` and `hi` when given. 1 statement when every chunk-edition has its stored rendering."""
    if lo is None:
        rows = reader.fetch(_NODE_CACHED_SQL.format(range=""), (list(node_ids), list(edition_ids)))
    else:
        rows = reader.fetch(
            _NODE_CACHED_SQL.format(range=text_content._RANGE_SQL),
            (list(node_ids), list(edition_ids), list(lo), list(hi)),
        )
    return _served(reader, rows, rules_by_edition or {})


def structure_html(reader, structure_id, edition_ids, rules_by_edition=None) -> dict:
    """{(node_id, edition_id): [(address, html)]} of a whole structure: render_node_rows of structure_cells."""
    rows = reader.fetch(_STRUCTURE_CACHED_SQL, (structure_id, list(edition_ids)))
    return _served(reader, rows, rules_by_edition or {})


_CELLS_SQL = """
SELECT h.chunk_id, h.edition_id, h.html FROM chunk_edition_html h
WHERE (h.chunk_id, h.edition_id) IN (SELECT * FROM unnest(%s::int[], %s::int[]))
"""


def cells_html(reader, cells) -> list[str]:
    """HTML of each cell, a (chunk_id, edition_id, string_ids, string_separator, EditionRules) tuple: what
    text_content.render_cells returns for the last three. 1 statement, plus the pieces of the cells without a row."""
    global MISSES  # noqa: PLW0603 -- a counter for measuring
    if not cells:
        return []
    pairs = sorted({(c, e) for c, e, *_ in cells})
    stored = {(c, e): html for c, e, html in reader.fetch(_CELLS_SQL, ([c for c, _ in pairs], [e for _, e in pairs]))}
    out = [stored.get((c, e)) for c, e, *_ in cells]
    missing = [i for i, html in enumerate(out) if html is None]
    if missing:
        MISSES += len(missing)
        for i, html in zip(missing, text_content.render_cells(reader, [cells[i][2:] for i in missing])):
            out[i] = html
    return out


# ---------------------------------------------------------------------------------------------------------------------
# the check: every chunk-edition's stored rendering against its derivation
# ---------------------------------------------------------------------------------------------------------------------

_WORK_ROWS_SQL = """
SELECT ce.chunk_id, ce.edition_id, ce.string_ids, ce.string_separator, h.html
FROM chunk c JOIN chunk_edition ce ON ce.chunk_id = c.chunk_id
LEFT JOIN chunk_edition_html h ON h.chunk_id = ce.chunk_id AND h.edition_id = ce.edition_id
WHERE c.work_id = %s {editions}
"""
_STRING_BATCH = 2000  # strings read per load_parsed call (its markup reads are batched by 1,000)


def differences(reader, work_id, edition_ids=None) -> tuple[int, list]:
    """(number of chunk-editions of the work, [(chunk_id, edition_id, stored html or None, rendered html)] for those
    whose stored rendering is missing or differs from what `markup.render` gives for their strings with the dibbur
    hamatchil pair in force). The renderer itself, never an oracle's replacement."""
    from text_model.markup import render

    if edition_ids is None:
        rows = reader.fetch(_WORK_ROWS_SQL.format(editions=""), (work_id,))
    else:
        rows = reader.fetch(_WORK_ROWS_SQL.format(editions="AND ce.edition_id = ANY(%s)"), (work_id, list(edition_ids)))
    if not rows:
        return 0, []
    rules = text_content.rules_for(reader, work_id, sorted({r[1] for r in rows}))
    ids = list(dict.fromkeys(s for r in rows for s in r[2]))
    parsed = {}
    for i in range(0, len(ids), _STRING_BATCH):
        parsed.update(text_content.load_parsed(reader, ids[i : i + _STRING_BATCH]))
    out = []
    for chunk_id, edition_id, string_ids, separator, stored in rows:
        rule = rules.get(edition_id)
        rendered = (separator or "").join(render(parsed[s], edition_rules=rule) for s in string_ids if s in parsed)
        if rendered != stored:
            out.append((chunk_id, edition_id, stored, rendered))
    return len(rows), out


_STORE_SQL = (
    "INSERT INTO chunk_edition_html (chunk_id, edition_id, html) VALUES %s ON CONFLICT (chunk_id, edition_id) "
    "DO UPDATE SET html = EXCLUDED.html"
)


def store(cursor, rows) -> int:
    """Upsert (chunk_id, edition_id, html) rows on a psycopg2 cursor (the caller commits)."""
    import psycopg2.extras

    rows = list(rows)
    if rows:
        psycopg2.extras.execute_values(cursor, _STORE_SQL, rows, page_size=2000)
    return len(rows)


# ---------------------------------------------------------------------------------------------------------------------
# repository level: one address range (or a whole structure) for given editions, by method
# ---------------------------------------------------------------------------------------------------------------------


# The stored rendering alone (no chunk_edition probe, so a missing row is a missing string): the floor measured in
# reports/plain_string_read_experiment.md.
_NODE_HTML_SQL = """
SELECT p.node_id, p.address_numbers, h.edition_id, h.html
FROM placement p JOIN chunk_edition_html h ON h.chunk_id = p.chunk_id
WHERE p.node_id = ANY(%s) AND h.edition_id = ANY(%s) {range}
ORDER BY p.ordinal
"""
_STRUCTURE_HTML_SQL = """
SELECT p.node_id, p.address_numbers, h.edition_id, h.html
FROM placement p JOIN chunk_edition_html h ON h.chunk_id = p.chunk_id
WHERE p.structure_id = %s AND h.edition_id = ANY(%s)
ORDER BY p.ordinal
"""


def _group(rows) -> dict:
    out = defaultdict(list)
    for node_id, address, edition_id, html in rows:
        out[(node_id, edition_id)].append((tuple(address), html))
    return out


def section_plain(reader, node_id, edition_ids, lo, hi) -> dict:
    """{(node_id, edition_id): [(address, html)]} from the stored rendering alone. 1 statement."""
    return _group(
        reader.fetch(
            _NODE_HTML_SQL.format(range=text_content._RANGE_SQL), ([node_id], list(edition_ids), list(lo), list(hi))
        )
    )


def section_rendered(reader, work_id, node_id, edition_ids, lo, hi) -> dict:
    """The same from STRING and its markup, rendered (what the face does today): the edition rules (1 statement),
    the cells (1), the strings and their markup (4 per level of footnote nesting)."""
    rules = text_content.rules_for(reader, work_id, edition_ids)
    rows = text_content.node_cells(reader, [node_id], edition_ids, lo, hi)
    return text_content.render_node_rows(reader, rows, rules)


def structure_plain(reader, structure_id, edition_ids) -> dict:
    return _group(reader.fetch(_STRUCTURE_HTML_SQL, (structure_id, list(edition_ids))))


def structure_rendered(reader, work_id, structure_id, edition_ids) -> dict:
    rules = text_content.rules_for(reader, work_id, edition_ids)
    rows = text_content.structure_cells(reader, structure_id, edition_ids)
    return text_content.render_node_rows(reader, rows, rules)


# One statement for the pieces: the cells, their string and its style / marker / footnote rows aggregated per string
# on the server (correlated subqueries on the string_id indexes). Every chunk-edition holds one string in the loaded
# data (text_content.render_cells); footnote bodies, strings of their own, are read afterwards only when there are any.
_PIECES_ONE_SQL = """
SELECT p.node_id, p.address_numbers, ce.edition_id, s.string_id, s.plain_text, s.dibbur_hamatchil, s.raw_html,
  CASE WHEN s.raw_html IS NULL THEN (
    SELECT json_agg(json_build_array(char_start, char_end, position, depth, style, html_attrs, tag_raw,
                                     html_attrs_raw, is_unclosed) ORDER BY position)
    FROM string_style st WHERE st.string_id = s.string_id) END,
  CASE WHEN s.raw_html IS NULL THEN (
    SELECT json_agg(json_build_array(char_start, char_end, position, depth, kind, marker_data, html_attrs_raw,
                                     target_chunk_id, target_anchor_id) ORDER BY position)
    FROM string_marker sm WHERE sm.string_id = s.string_id) END,
  CASE WHEN s.raw_html IS NULL THEN (
    SELECT json_agg(json_build_array(char_start, position, depth, marker_label, html_attrs_raw, body_string_id)
                    ORDER BY position)
    FROM string_footnote sf WHERE sf.string_id = s.string_id) END
FROM placement p JOIN chunk_edition ce ON ce.chunk_id = p.chunk_id
JOIN string s ON s.string_id = ce.string_ids[1]
WHERE p.node_id = %s AND ce.edition_id = ANY(%s) AND p.address_numbers >= %s AND p.address_numbers <= %s
ORDER BY p.ordinal
"""


def section_rendered_one_statement(reader, work_id, node_id, edition_ids, lo, hi) -> dict:
    """`section_rendered` with the strings and their markup in the cells' statement (2 statements: rules, cells;
    plus 4 per level of footnote bodies when a footnote has one). Same output."""
    from text_model.markup import FootnoteRow, MarkerRow, ParsedString, StyleRow, render

    rules = text_content.rules_for(reader, work_id, edition_ids)
    rows = reader.fetch(_PIECES_ONE_SQL, (node_id, list(edition_ids), list(lo), list(hi)))
    parsed, attach = [], []
    for _n, _a, _e, _sid, plain, dh, raw, styles, markers, footnotes in rows:
        ps = ParsedString(plain_text=plain, dibbur_hamatchil=dh, raw_html=raw)
        if styles:
            ps.styles = [StyleRow(*r) for r in styles]
        if markers:
            ps.markers = [MarkerRow(*r) for r in markers]
        for cs, pos, depth, label, attrs_raw, body_id in footnotes or ():
            fn = FootnoteRow(char_start=cs, position=pos, depth=depth, marker_label=label, html_attrs_raw=attrs_raw)
            ps.footnotes.append(fn)
            if body_id is not None:
                attach.append((fn, body_id))
        parsed.append(ps)
    if attach:
        bodies = text_content.load_parsed(reader, [b for _, b in attach])
        for fn, body_id in attach:
            fn.body = bodies.get(body_id)
    out = defaultdict(list)
    for (node_id_, address, edition_id, *_rest), ps in zip(rows, parsed):
        out[(node_id_, edition_id)].append((tuple(address), render(ps, edition_rules=rules.get(edition_id))))
    return out


# Server-side aggregation in address order: one row per edition with its strings and their last address component,
# for a section of segments (the shape a section read returns). The floor for a section read: no per-row tuples.
_SECTION_AGG_SQL = """
SELECT h.edition_id, array_agg(p.address_numbers[cardinality(p.address_numbers)] ORDER BY p.ordinal),
       array_agg(h.html ORDER BY p.ordinal)
FROM placement p JOIN chunk_edition_html h ON h.chunk_id = p.chunk_id
WHERE p.node_id = %s AND h.edition_id = ANY(%s) AND p.address_numbers >= %s AND p.address_numbers <= %s
GROUP BY h.edition_id
"""


def section_plain_aggregated(reader, node_id, edition_ids, lo, hi, first=1) -> dict:
    """{edition_id: [html, ...]} of one section of segments: position i holds segment `first + i`, gaps padded with
    "" (as Mongo pads). 1 statement, one row per edition."""
    out = {}
    for edition_id, numbers, htmls in reader.fetch(_SECTION_AGG_SQL, (node_id, list(edition_ids), list(lo), list(hi))):
        arr = [""] * (numbers[-1] - first + 1) if numbers else []
        for n, html in zip(numbers, htmls):
            arr[n - first] = html
        out[edition_id] = arr
    return out
