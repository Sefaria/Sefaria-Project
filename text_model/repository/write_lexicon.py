"""Lexicon writes on Postgres (step 4, writes, second half; complete-model.md Decided 63).

`Lexicon` and `LexiconEntry` (and its per-lexicon subclasses) saves and deletes write LEXICON and LEXICON_ENTRY, and
the chunks and placements of an entry under its lexicon's dictionary node, inside a write unit. A saved entry gets
the rows a loaded one gets: the loader's rules of `structures.load_lexicon_entries` (what goes into `content`, when
an entry has chunks, the segment count from the entry's own renderer `as_strings()`, the ordinal rule) and of
`structures.load_lexicons` (the lexicon's `metadata`, its work by `index_title`). `WordForm` stays on MongoDB.

What differs from the loader, and why:

* **Position.** The loader places a lexicon's entries in `rid` order, and `rid` is not stored (nor `prev_hw` /
  `next_hw`, which the face derives from the positions). A new entry is placed right after the entry its `prev_hw`
  names, else right before the entry its `next_hw` names, else at the end; the entries after it move one position on
  (their chunks keep their ids, so whatever points at them follows), and the node's ordinals are renumbered. Saving
  `prev_hw` / `next_hw` on an existing entry changes nothing (they are derived).
* **A headword change keeps the entry's chunks**: the entry's refs name the new headword and everything that points
  at its chunks (links, resource targets) follows by key; the MongoDB cascade that rewrites ref strings is not needed
  for them.
* **The segment count follows the content**: an edit that changes how many segments the entry renders to adds
  chunks at the end of the entry or removes the last ones (Decided 25: placements = `segment_count` =
  `len(as_strings())`). A removed segment's chunk is deleted when nothing names it; when something does (a link, a
  resource target), its placement stays and the problem `dictionary_segment_kept_for_reference` is recorded.
* **Delete** removes the entry's placements and chunks and closes the gap in the positions; an entry whose chunks are
  named by a link or a resource is refused (`InputError`): Postgres cannot keep a link to a segment that is gone,
  where MongoDB keeps the link's ref string.
* A headword another chunked entry of the lexicon already uses (the unique `(lexicon_id, ref_headword)`): kept
  without chunks, as at load (`duplicate_headword`). The class refuses it before that for lexicons rendered as text.
"""

from __future__ import annotations

from psycopg2.extras import Json


def _dumps(o):
    import json

    return json.dumps(o, ensure_ascii=False, default=str)


def _json(value):
    return None if value is None else Json(value, dumps=_dumps)


def _context(unit):
    from text_model.repository.write_loader import DocMongo, WriteContext

    return WriteContext(unit, DocMongo(), [], domain="lexicon")


def _int_id(record):
    _id = getattr(record, "_id", None)
    if _id is None or isinstance(_id, int):
        return _id
    if isinstance(_id, str) and _id.isdigit():
        return int(_id)
    msg = f"{type(record).__name__} id {_id!r} is not a Postgres id"
    raise ValueError(msg)


# ---------------------------------------------------------------------------------------------------------------------
# lexicons
# ---------------------------------------------------------------------------------------------------------------------


def save_lexicon(lexicon, is_new) -> int:
    """`Lexicon.save` on Postgres: LEXICON (name, work by `index_title`, every other field in `metadata`), as
    `structures.load_lexicons` writes it. The edition the entries are served under (`edition_id`) is kept on an
    update; a new lexicon gets the edition of its `version_title` in its work when there is one."""
    from text_model.repository.write_unit import write_unit

    doc = {k: v for k, v in lexicon._saveable_attrs().items() if k != "_id"}
    lid = None if is_new else _int_id(lexicon)
    name = doc.get("name")
    meta = {k: v for k, v in doc.items() if k != "name"}
    with write_unit(f"lexicon:{name}") as unit:
        ctx = _context(unit)
        it = doc.get("index_title")
        work_id = None
        if it is not None:
            rows = unit.execute("SELECT work_id FROM work WHERE title = %s", (it,))
            work_id = rows[0][0] if rows else None
            if work_id is None:
                ctx.problem("lexicon_index_missing", name, it, entity="lexicon")
        if lid is None:
            lid = ctx.ids.get_or_create("lexicon", name)
            edition_id = None
            if work_id is not None and doc.get("version_title"):
                rows = unit.execute(
                    "SELECT e.edition_id FROM edition e JOIN edition_work ew USING (edition_id) "
                    "WHERE ew.work_id = %s AND e.title = %s",
                    (work_id, doc["version_title"]),
                )
                edition_id = rows[0][0] if len(rows) == 1 else None
            unit.execute(
                "INSERT INTO lexicon (lexicon_id, name, work_id, edition_id, metadata) VALUES (%s, %s, %s, %s, %s)",
                (lid, name, work_id, edition_id, _json(meta)),
            )
        else:
            old = unit.execute("SELECT name FROM lexicon WHERE lexicon_id = %s", (lid,))
            if not old:
                msg = f"lexicon {lid} does not exist"
                raise ValueError(msg)
            unit.execute(
                "UPDATE lexicon SET name = %s, work_id = %s, metadata = %s WHERE lexicon_id = %s",
                (name, work_id, _json(meta), lid),
            )
            if old[0][0] != name:
                unit.execute(
                    "UPDATE text_model_migration.id_map SET key = %s WHERE entity = 'lexicon' AND key = %s",
                    (name, old[0][0]),
                )
        ctx.finish()
    return lid


def delete_lexicon(lid) -> None:
    """`Lexicon.delete` on Postgres: the lexicon and its entries (their chunks and placements). MongoDB deletes only
    the lexicon document and leaves its entries; on Postgres an entry cannot outlive its lexicon (foreign key), and
    a lexicon a dictionary node names cannot be deleted (`InputError`)."""
    from sefaria.system.exceptions import InputError
    from text_model.repository.write_unit import write_unit

    with write_unit("lexicon_delete") as unit:
        if unit.execute("SELECT 1 FROM dictionary_node WHERE lexicon_id = %s LIMIT 1", (int(lid),)):
            raise InputError("The lexicon cannot be deleted: a dictionary node of an index still names it")
        for (eid,) in unit.execute("SELECT lexicon_entry_id FROM lexicon_entry WHERE lexicon_id = %s", (int(lid),)):
            _delete_entry(unit, eid)
        name = unit.execute("DELETE FROM lexicon WHERE lexicon_id = %s RETURNING name", (int(lid),))
        if name:
            unit.execute("DELETE FROM text_model_migration.id_map WHERE entity = 'lexicon' AND key = %s",
                         (name[0][0],))  # fmt: skip


# ---------------------------------------------------------------------------------------------------------------------
# entries
# ---------------------------------------------------------------------------------------------------------------------


class _Dictionary:
    """The lexicon of an entry and its dictionary node (None for a lexicon without one: Strong's, Halachic
    Terminology)."""

    def __init__(self, unit, name):
        from sefaria.system.exceptions import InputError

        rows = unit.execute("SELECT lexicon_id FROM lexicon WHERE name = %s", (name,))
        if not rows:
            raise InputError(f"Lexicon {name!r} does not exist")
        self.lexicon_id = rows[0][0]
        node = unit.execute(
            "SELECT d.node_id, n.structure_id, s.work_id FROM dictionary_node d JOIN node n USING (node_id) "
            "JOIN structure s ON s.structure_id = n.structure_id WHERE d.lexicon_id = %s",
            (self.lexicon_id,),
        )
        self.node_id, self.structure_id, self.work_id = node[0] if node else (None, None, None)
        if self.work_id is not None:
            unit.lock_work(self.work_id)  # positions and ordinals of the node: one writer at a time


def _position(unit, node_id, chunk_id):
    rows = unit.execute(
        "SELECT address_numbers[1] FROM placement WHERE node_id = %s AND chunk_id = %s", (node_id, chunk_id)
    )
    return rows[0][0] if rows else None


def _position_of_headword(unit, d, headword):
    rows = unit.execute(
        "SELECT p.address_numbers[1] FROM lexicon_entry e JOIN placement p ON p.chunk_id = e.first_chunk_id "
        "WHERE e.lexicon_id = %s AND e.ref_headword = %s",
        (d.lexicon_id, headword),
    )
    return rows[0][0] if rows else None


def _new_position(unit, d, doc):
    """Right after the entry `prev_hw` names, else right before the one `next_hw` names, else at the end."""
    prev_hw, next_hw = doc.get("prev_hw"), doc.get("next_hw")
    if isinstance(prev_hw, str):
        pos = _position_of_headword(unit, d, prev_hw)
        if pos is not None:
            return pos + 1
    if isinstance(next_hw, str):
        pos = _position_of_headword(unit, d, next_hw)
        if pos is not None:
            return pos
    rows = unit.execute("SELECT coalesce(max(address_numbers[1]), 0) FROM placement WHERE node_id = %s", (d.node_id,))
    return rows[0][0] + 1


def _shift(unit, node_id, from_position, delta):
    """Positions >= `from_position` move by `delta` (their chunks keep their ids)."""
    unit.execute(
        "UPDATE placement SET address_numbers = array_prepend(address_numbers[1] + %s, address_numbers[2:]) "
        "WHERE node_id = %s AND address_numbers[1] >= %s",
        (delta, node_id, from_position),
    )


def _referenced(unit, chunk_ids) -> set:
    """Chunks something other than their placement and their entry names (links, resources, citations, ...)."""
    from text_model.repository.write_library import CHUNK_REFERENCES

    out = set()
    for table, col in CHUNK_REFERENCES:
        if table in ("placement", "lexicon_entry"):
            continue
        out |= {r[0] for r in unit.execute(f"SELECT DISTINCT {col} FROM {table} WHERE {col} = ANY(%s)",
                                            (list(chunk_ids),))}  # fmt: skip
    return out


def _add_segments(unit, ctx, d, position, first_segment, last_segment):
    """New chunks placed at (position, first_segment..last_segment); returns their ids in order."""
    n = last_segment - first_segment + 1
    if n <= 0:
        return []
    ids = ctx.ids.allocate("chunk", n)
    unit.copy("chunk", ["chunk_id", "work_id"], [(c, d.work_id) for c in ids])
    unit.copy(
        "placement",
        ["chunk_id", "structure_id", "node_id", "address_numbers", "ordinal"],
        [(c, d.structure_id, d.node_id, [position, s], 0) for c, s in zip(ids, range(first_segment, last_segment + 1))],
    )
    return ids


def _remove_segments(unit, d, position, after_segment, key, keep_referenced=True):
    """The placements of (position, s > after_segment) and their chunks; a chunk something else names keeps its
    placement (recorded) when `keep_referenced`. Returns the number of placements left beyond `after_segment`."""
    from text_model.repository.write_library import delete_unreferenced_chunks

    rows = unit.execute(
        "SELECT placement_id, chunk_id FROM placement WHERE node_id = %s AND address_numbers[1] = %s "
        "AND address_numbers[2] > %s",
        (d.node_id, position, after_segment),
    )
    if not rows:
        return 0
    held = _referenced(unit, [c for _p, c in rows]) if keep_referenced else set()
    gone = [(p, c) for p, c in rows if c not in held]
    unit.execute("DELETE FROM placement WHERE placement_id = ANY(%s)", ([p for p, _c in gone],))
    delete_unreferenced_chunks(unit, [c for _p, c in gone])
    if held:
        unit.problem("dictionary_segment_kept_for_reference", key, {"chunks": sorted(held)}, entity="lexicon_entry")
    return len(held)


def save_entry(entry, is_new) -> int:
    """`LexiconEntry.save` on Postgres. Returns the lexicon_entry_id."""
    from sefaria.system.exceptions import InputError
    from text_model.migration.structures import ENTRY_NOT_IN_CONTENT
    from text_model.repository.write_text import renumber_nodes
    from text_model.repository.write_unit import write_unit

    doc = {k: v for k, v in entry._saveable_attrs().items() if k != "_id"}
    eid = None if is_new else _int_id(entry)
    headword = doc.get("headword")
    if not isinstance(headword, str):
        raise InputError(f"A lexicon entry needs a string headword, not {headword!r}")
    content = {k: v for k, v in doc.items() if k not in ENTRY_NOT_IN_CONTENT}
    with write_unit(f"lexicon_entry:{doc.get('parent_lexicon')}") as unit:
        ctx = _context(unit)
        d = _Dictionary(unit, doc.get("parent_lexicon"))
        key = f"{doc.get('parent_lexicon')}|{headword}"
        current = None
        if eid is not None:
            rows = unit.execute(
                "SELECT lexicon_id, first_chunk_id, segment_count FROM lexicon_entry WHERE lexicon_entry_id = %s",
                (eid,),
            )
            if not rows:
                msg = f"lexicon entry {eid} does not exist"
                raise ValueError(msg)
            current = rows[0]
        # the loader's rule for an entry with chunks: a dictionary node, a non-empty headword no other entry uses,
        # and at least one rendered segment
        n = None
        if d.node_id is not None and headword.strip():
            taken = unit.execute(
                "SELECT 1 FROM lexicon_entry WHERE lexicon_id = %s AND ref_headword = %s "
                "AND lexicon_entry_id IS DISTINCT FROM %s",
                (d.lexicon_id, headword, eid),
            )
            if taken:
                ctx.problem("duplicate_headword", headword, "entry kept without a chunk", entity="lexicon_entry")
            else:
                from sefaria.model.lexicon import LexiconEntry, LexiconEntrySubClassMapping
                from text_model.migration.structures import entry_segments

                # the renderer class the loader counts with: the lexicon's own, else the base class
                cls = LexiconEntrySubClassMapping.lexicon_class_map.get(doc.get("parent_lexicon")) or LexiconEntry
                n = entry_segments(ctx, cls, dict(doc), headword)
                if n is None:
                    n = 1  # as at load: the renderer failed (recorded), one segment
                if n == 0:
                    ctx.problem("entry_renders_no_segments", headword, None, entity="lexicon_entry")
                    n = None
        elif not headword.strip():
            ctx.problem("entry_with_empty_headword", key, repr(headword), entity="lexicon_entry", severity="warning")
        first_chunk = current[1] if current else None
        moved = False
        if first_chunk is not None and current[0] != d.lexicon_id:
            raise InputError("A lexicon entry cannot move to another lexicon")
        if n is not None:
            if first_chunk is not None:
                position = _position(unit, d.node_id, first_chunk)
                old_n = current[2] or 1
                if n > old_n:
                    _add_segments(unit, ctx, d, position, old_n + 1, n)
                    moved = True
                elif n < old_n:
                    _remove_segments(unit, d, position, n, key)
                    moved = True
            else:
                position = _new_position(unit, d, doc)
                _shift(unit, d.node_id, position, 1)
                first_chunk = _add_segments(unit, ctx, d, position, 1, n)[0]
                moved = True
            row = (d.lexicon_id, headword, first_chunk, headword, n, _json(content))
        else:
            if first_chunk is not None:
                position = _position(unit, d.node_id, first_chunk)
                unit.execute("UPDATE lexicon_entry SET first_chunk_id = NULL, ref_headword = NULL, segment_count = NULL "
                             "WHERE lexicon_entry_id = %s", (eid,))  # fmt: skip
                left = _remove_segments(unit, d, position, 0, key)
                if not left:
                    _shift(unit, d.node_id, position + 1, -1)
                moved = True
            row = (d.lexicon_id, headword, None, None, None, _json(content))
        if eid is None:
            eid = ctx.ids.allocate("lexicon_entry", 1)[0]
            unit.execute(
                "INSERT INTO lexicon_entry (lexicon_entry_id, lexicon_id, headword, first_chunk_id, ref_headword, "
                "segment_count, content) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (eid, *row),
            )
        else:
            unit.execute(
                "UPDATE lexicon_entry SET lexicon_id = %s, headword = %s, first_chunk_id = %s, ref_headword = %s, "
                "segment_count = %s, content = %s WHERE lexicon_entry_id = %s",
                (*row, eid),
            )
        if moved:
            renumber_nodes(unit, d.structure_id, [d.node_id])
        unit.stat("lexicon_entries_written")
    return eid


def _delete_entry(unit, eid):
    from sefaria.system.exceptions import InputError
    from text_model.repository.write_library import delete_unreferenced_chunks

    rows = unit.execute(
        "SELECT e.first_chunk_id, l.name FROM lexicon_entry e JOIN lexicon l USING (lexicon_id) "
        "WHERE e.lexicon_entry_id = %s",
        (eid,),
    )
    if not rows:
        return False
    first_chunk, name = rows[0]
    node = None
    if first_chunk is not None:
        d = _Dictionary(unit, name)
        node = d
        position = _position(unit, d.node_id, first_chunk)
        chunks = [r[0] for r in unit.execute(
            "SELECT chunk_id FROM placement WHERE node_id = %s AND address_numbers[1] = %s", (d.node_id, position))]  # fmt: skip
        held = _referenced(unit, chunks)
        if held:
            raise InputError(
                f"The entry cannot be deleted: {len(held)} of its segments are named by links or resources "
                "(Postgres keeps no link to a segment that is gone)"
            )
        unit.execute("UPDATE lexicon_entry SET first_chunk_id = NULL, ref_headword = NULL, segment_count = NULL "
                     "WHERE lexicon_entry_id = %s", (eid,))  # fmt: skip
        unit.execute("DELETE FROM placement WHERE node_id = %s AND address_numbers[1] = %s", (d.node_id, position))
        delete_unreferenced_chunks(unit, chunks)
        _shift(unit, d.node_id, position + 1, -1)
    unit.execute("DELETE FROM lexicon_entry WHERE lexicon_entry_id = %s", (eid,))
    return node


def delete_entry(eid) -> None:
    """`LexiconEntry.delete` on Postgres."""
    from text_model.repository.write_text import renumber_nodes
    from text_model.repository.write_unit import write_unit

    with write_unit("lexicon_entry_delete") as unit:
        d = _delete_entry(unit, int(eid))
        if d:
            renumber_nodes(unit, d.structure_id, [d.node_id])
