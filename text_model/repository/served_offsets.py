"""Character offsets as the API serves them, stored (complete-model.md Decided 65).

LINK_END_DETAIL and RESOURCE_TARGET hold character offsets into `STRING.plain_text` (Decided 46). MongoDB's documents
(`charLevelData`) hold offsets into the segment's HTML string, so the read path converted every offset on every read:
the string's pieces read, rendered, and parsed again with a mark at every position (`links.plain_to_html`,
`topics.OffsetMap`); a topic page with 3,000 marked sources spent 80% of its time there
(docs/text-data-model/reports/read_performance_round2.md). The converted values are derived data, stored next to
their source and checked against their derivation:

* `link_end_detail.html_start_offset` / `html_end_offset`: what `LinkReader` serves as `startChar` / `endChar` for a
  char-offset end on a chunk in an edition whose offsets were converted at load;
* `resource_target.html_start_offset` / `html_end_offset` / `html_matched_text`: what `TopicLinkReader` serves as
  `charLevelData.startChar` / `endChar` / `text` for a target on a chunk with offsets and matched text
  (`html_matched_text` is null when the served text is `matched_text` itself).

A row whose `html_start_offset` is null has not been derived: the readers convert it on read, as before (it costs
speed, never content). The derivation is the readers' own conversion code (`LinkReader._offsets_to_html`,
`TopicLinkReader._strings` + `topics.served_char`), run here over rows instead of documents.

Kept by the write path, in the unit of work (`refresh`): a link save (its ends), a ref-topic link save (its target),
every text write (the rows that point at a chunk whose text changed), a version that moves to another edition.
`manage.py check_served_offsets` recomputes every row and compares; `--repair` rewrites what differs or is missing
(the end of a `links`, `ref_topic_links`, `texts` or `markup` load: see the runbook).
"""

from __future__ import annotations

_LINK_ROWS_SQL = """
SELECT d.link_end_id, e.chunk_id, d.edition_id, c.work_id, d.start_offset, d.end_offset, d.html_start_offset,
       d.html_end_offset
FROM link_end_detail d JOIN link_end e ON e.link_end_id = d.link_end_id JOIN chunk c ON c.chunk_id = e.chunk_id
WHERE d.offset_unit = 'char' AND d.edition_id IS NOT NULL AND NOT d.offsets_not_converted
  AND d.start_offset IS NOT NULL AND d.end_offset IS NOT NULL {where}
"""
_TARGET_ROWS_SQL = """
SELECT rt.resource_target_id, rt.chunk_id, rt.edition_id, c.work_id, rt.start_offset, rt.end_offset, rt.matched_text,
       rt.html_start_offset, rt.html_end_offset, rt.html_matched_text
FROM resource_target rt JOIN chunk c ON c.chunk_id = rt.chunk_id
WHERE rt.start_offset IS NOT NULL AND rt.matched_text IS NOT NULL {where}
"""
_LINK_UPDATE_SQL = """
UPDATE link_end_detail d SET html_start_offset = v.s, html_end_offset = v.e
FROM (VALUES %s) AS v(id, s, e) WHERE d.link_end_id = v.id
"""
_TARGET_UPDATE_SQL = """
UPDATE resource_target rt SET html_start_offset = v.s, html_end_offset = v.e, html_matched_text = v.t
FROM (VALUES %s) AS v(id, s, e, t) WHERE rt.resource_target_id = v.id
"""
BATCH = 5000  # rows derived per round (their strings are read and parsed together)


def link_differences(reader, where="", params=()) -> list[tuple]:
    """[(link_end_id, stored (start, end), derived (start, end))] for the link-end details selected by `where` (a
    condition on `d`, `e`, `c`) whose stored served offsets are missing or differ from the conversion."""
    from text_model.repository.links import LinkReader

    rows = reader.fetch(_LINK_ROWS_SQL.format(where=where), params)
    links = LinkReader(reader.connection)
    out = []
    for i in range(0, len(rows), BATCH):
        batch = rows[i : i + BATCH]
        served = [{"startChar": start, "endChar": end} for _id, _c, _e, _w, start, end, _hs, _he in batch]
        links._offsets_to_html([(d, r[1], r[2], r[3]) for d, r in zip(served, batch)])
        for d, (end_id, _c, _e, _w, _s, _en, stored_start, stored_end) in zip(served, batch):
            derived = (d["startChar"], d["endChar"])
            if derived != (stored_start, stored_end):
                out.append((end_id, (stored_start, stored_end), derived))
    return out


def target_differences(reader, where="", params=()) -> list[tuple]:
    """[(resource_target_id, stored (start, end, text), derived (start, end, text))] for the targets selected by
    `where` (a condition on `rt`, `c`) whose stored served values are missing or differ from the conversion; the
    text is None when it is `matched_text` itself."""
    from text_model.repository.topics import TopicLinkReader, served_char

    rows = reader.fetch(_TARGET_ROWS_SQL.format(where=where), params)
    topics = TopicLinkReader(reader)
    out = []
    for i in range(0, len(rows), BATCH):
        batch = rows[i : i + BATCH]
        strings = topics._strings({(r[1], r[2], r[3]) for r in batch})
        for target_id, chunk, edition, _w, start, end, matched, stored_start, stored_end, stored_text in batch:
            new_start, new_end, text = served_char(strings.get((chunk, edition)), start, end, matched)
            derived = (new_start, new_end, None if text == matched else text)
            if derived != (stored_start, stored_end, stored_text):
                out.append((target_id, (stored_start, stored_end, stored_text), derived))
    return out


def store_links(execute_values, differences) -> int:
    rows = [(end_id, derived[0], derived[1]) for end_id, _stored, derived in differences]
    if rows:
        execute_values(_LINK_UPDATE_SQL, rows, "(%s::integer, %s::integer, %s::integer)")
    return len(rows)


def store_targets(execute_values, differences) -> int:
    rows = [(target_id, *derived) for target_id, _stored, derived in differences]
    if rows:
        execute_values(_TARGET_UPDATE_SQL, rows, "(%s::integer, %s::integer, %s::integer, %s::text)")
    return len(rows)


def refresh(unit, chunk_ids=None, link_ids=None, resource_ids=None, work_id=None) -> int:
    """Inside a unit of work: rewrite the stored served offsets of the link-end details and targets that point at
    `chunk_ids` (their text changed) or at a chunk of the work `work_id` (its editions changed), belong to the links
    `link_ids` or to the external resources `resource_ids`.
    Reads through the unit's connection, so the conversion sees the strings the unit wrote. While a parity oracle
    replaces the renderer the rows are cleared instead (the readers then convert on read)."""
    from text_model.repository import library_docs, text_content

    reader = library_docs.Reader(unit.conn)
    selections = []
    if chunk_ids:
        ids = sorted(set(chunk_ids))
        selections.append(("AND e.chunk_id = ANY(%s)", "AND rt.chunk_id = ANY(%s)", (ids,)))
    if work_id is not None:
        selections.append(("AND c.work_id = %s", "AND c.work_id = %s", (work_id,)))
    if link_ids:
        selections.append(("AND e.link_id = ANY(%s)", None, (sorted(set(link_ids)),)))
    if resource_ids:
        selections.append((None, "AND rt.external_resource_id = ANY(%s)", (sorted(set(resource_ids)),)))
    written = 0

    def execute_values(sql, rows, template):
        unit.execute_values(sql, rows, template=template)

    for link_where, target_where, params in selections:
        if text_content.RENDER_OVERRIDE:
            if link_where:
                unit.execute(
                    "UPDATE link_end_detail d SET html_start_offset = NULL, html_end_offset = NULL FROM link_end e "
                    "JOIN chunk c ON c.chunk_id = e.chunk_id "
                    f"WHERE e.link_end_id = d.link_end_id AND d.html_start_offset IS NOT NULL {link_where}",
                    params,
                )
            if target_where:
                unit.execute(
                    "UPDATE resource_target rt SET html_start_offset = NULL, html_end_offset = NULL, "
                    "html_matched_text = NULL FROM chunk c "
                    f"WHERE c.chunk_id = rt.chunk_id AND rt.html_start_offset IS NOT NULL {target_where}",
                    params,
                )
            continue
        if link_where:
            written += store_links(execute_values, link_differences(reader, link_where, params))
        if target_where:
            written += store_targets(execute_values, target_differences(reader, target_where, params))
    if written:
        unit.stat("served_offsets_rewritten", written)
    return written
