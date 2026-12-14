"""Derived data the write path keeps right inside its unit of work (complete-model.md Decided 58; schema-reference.md
section 9, "Write path: derived data").

* `work_availability_state` (Decided 57): the stored VersionState document of every work the unit touched is
  recomputed with VersionState's own code from per-segment counts read from the base tables through the unit's
  connection (the view's own statement, `availability._COUNTS_SQL`), so it is right at commit whatever the view holds.
* `text_availability_node` (Decided 53 and 59): a table since migration 0019. The unit rewrites the rows of the
  jagged-array nodes of the works whose placements or chunk-editions it changed
  (`availability.rebuild_node_rows`), so the table is right at commit. (As a materialised view it could only be
  refreshed whole: 13 s on the local library inside every text write, measured 2026-11-28.)
"""

from __future__ import annotations

import datetime
import json


class _FreshIndexes:
    """`get_index` from the rows the unit wrote (the face reads through the unit's connection), not from the library's
    cache: a schema helper's in-memory Index is half-changed while its unit runs. Falls back to the library for a
    title the face cannot build."""

    def __init__(self, library):
        self.library = library

    def get_index(self, title):
        from sefaria.model.text import Index

        found = Index().load({"title": title})
        return found if found is not None else self.library.get_index(title)


def refresh_availability(unit):
    """Recompute the stored state of every work the unit touched, and rewrite their rows of text_availability_node
    when text moved."""
    from sefaria.model import library
    from text_model.repository import availability, library_docs
    from text_model.repository.text_content import clear_layouts

    clear_layouts()
    reader = library_docs.Reader(unit.conn)
    now = datetime.datetime.now(datetime.UTC)
    rows, without = [], []
    for work_id, title in unit.touched_works.items():
        exists = unit.execute("SELECT title FROM work WHERE work_id = %s", (work_id,))
        if not exists:
            continue  # deleted with the unit: its state row went with it (ON DELETE CASCADE)
        title = exists[0][0]
        found = availability.computed_state(reader, work_id, title, _FreshIndexes(library))
        if found is None:
            without.append(work_id)
            continue
        content, first = found
        rows.append((work_id, json.dumps(content, ensure_ascii=False), first, now))
    if rows:
        unit.execute(availability._STATE_UPSERT_SQL, tuple(map(list, zip(*rows))))
    if without:
        unit.execute("DELETE FROM work_availability_state WHERE work_id = ANY(%s)", (without,))
    unit.stat("states_rewritten", len(rows))
    if unit.view_dirty and unit.touched_works:
        availability.rebuild_node_rows(lambda sql, params: unit.execute(sql, params), list(unit.touched_works))
        unit.stat("availability_node_rows_rewritten")
    unit.touched_works.clear()
    unit.view_dirty = False
