"""Link writes on Postgres (step 4, writes, second half; complete-model.md Decided 61).

`Link.save` and `Link.delete` write LINK, LINK_END, LINK_END_DETAIL and ANCHOR inside a write unit. A saved link gets
exactly the rows a loaded one gets, because the save runs the loader's own functions on the one document
(`text_model.migration.links`: `prepare_link`, `build_details`, `convert_char_offsets`, the link types), with the
write path's resolver (`write_text.WriteRefResolver`: placements with text only).

What differs from the loader, and why:

* **An end at one segment without text gets a chunk** placed there without text (`_segment_without_text`): MongoDB
  links a commentary to a base segment before the base text exists, and the link must be found when the text comes.
  The loader skips such links (there is no text to load a chunk from).
* **Any other end that cannot be stored is refused** (`InputError`), where the loader skips the link and logs it: a
  range, section or node without any text has no chunks to span (complete-model.md section 5).
* **The link keeps its id on an update**: its ends are rewritten, the LINK row is updated.
* **Anchors are found or created one key at a time**, by the id map key and then by the natural key, under the
  loader's advisory lock (`refs.AnchorWriter`'s lock and keys), without loading the whole anchor id map (185,000
  keys) for one link.
* **Two links with the same two targets** are refused by the database (`link_end_unique_targets`). The save checks it
  at once, inside a savepoint, and raises `DuplicateRecordError`, so a caller that catches the error and carries on
  (the autolinkers do) still has its transaction.
* A link written here has no MongoDB source: no `text_model_migration.link_source` row.
"""

from __future__ import annotations

import psycopg2
import psycopg2.errors
from psycopg2.extras import Json, NumericRange

ANCHOR_COLUMNS = "anchor_id, kind, structure_id, start_chunk_id, end_chunk_id, ordinal_range, node_id"


class _Editions:
    """`links.EditionLookup` for one link, read from Postgres: a version's Mongo id is EDITION_WORK.public_id; a
    version named by (work, versionTitle, legacy language) is the edition of that title in the work, of that
    direction when a language is given (the legacy language bucket is the edition's direction)."""

    def __init__(self, unit):
        self.unit = unit
        self.recovered: dict = {}

    def for_public_id(self, oid: str):
        rows = self.unit.execute("SELECT edition_id FROM edition_work WHERE public_id = %s", (oid,))
        return rows[0][0] if rows else None

    def for_version(self, work_id, version_title, language):
        if work_id is None or not isinstance(version_title, str):
            return None
        rows = self.unit.execute(
            "SELECT e.edition_id, e.direction FROM edition_work ew JOIN edition e ON e.edition_id = ew.edition_id "
            "WHERE ew.work_id = %s AND e.title = %s",
            (work_id, version_title),
        )
        if language:
            direction = "rtl" if language == "he" else "ltr"
            rows = [r for r in rows if r[1] == direction]
        return rows[0][0] if len(rows) == 1 else None


def _anchor_id(unit, ctx, resolved) -> int | None:
    """The anchor of a range, section or node end: found by its id-map key, else by its natural key, else created."""
    from text_model.migration.refs import ANCHOR_LOCK_SQL, AnchorWriter

    key, row = AnchorWriter.key_and_row(resolved)
    if key is None:
        return None
    unit.execute(ANCHOR_LOCK_SQL)
    found = unit.execute(
        "SELECT a.anchor_id FROM text_model_migration.id_map m JOIN anchor a ON a.anchor_id = m.id "
        "WHERE m.entity = 'anchor' AND m.key = %s",
        (key,),
    )
    if found:
        return found[0][0]
    kind, structure_id, start_chunk, end_chunk, ordinal_range, node_id = row
    if node_id is not None:
        found = unit.execute("SELECT min(anchor_id) FROM anchor WHERE node_id = %s", (node_id,))
    else:
        found = unit.execute(
            "SELECT min(anchor_id) FROM anchor WHERE structure_id = %s AND start_chunk_id = %s AND end_chunk_id = %s "
            "AND node_id IS NULL",
            (structure_id, start_chunk, end_chunk),
        )
    anchor_id = found[0][0] if found else None
    if anchor_id is None:
        anchor_id = ctx.ids.allocate("anchor", 1)[0]
        if ordinal_range is not None and not isinstance(ordinal_range, NumericRange):
            ordinal_range = NumericRange(ordinal_range.lower, ordinal_range.upper, "[]")
        unit.execute(
            f"INSERT INTO anchor ({ANCHOR_COLUMNS}) VALUES (%s, %s, %s, %s, %s, %s::int8range, %s)",
            (anchor_id, kind, structure_id, start_chunk, end_chunk, ordinal_range, node_id),
        )
        unit.stat("anchors_created")
    unit.execute(
        "INSERT INTO text_model_migration.id_map (entity, key, id) VALUES ('anchor', %s, %s) "
        "ON CONFLICT (entity, key) DO UPDATE SET id = EXCLUDED.id",
        (key, anchor_id),
    )
    return anchor_id


def _segment_without_text(unit, ctx, resolved):
    """A link end at one segment that has no text in any edition (a commentary link written before its base text):
    the end points at the segment's chunk, which is the chunk of the placement a write vacated there, or a new chunk
    placed there without text (a vacated placement from the start: `write_text` gives it the text when it comes, and
    readers that mean "with text" join CHUNK_EDITION). Returns the resolution as a chunk, or unchanged when the
    address cannot be placed."""
    import dataclasses

    from text_model.repository.write_text import renumber_nodes

    if resolved.node_id is None or resolved.structure_id is None or not resolved.sections:
        return resolved
    address = list(resolved.sections)
    unit.lock_work(resolved.work_id)
    found = unit.execute(
        "SELECT chunk_id, ordinal FROM placement WHERE node_id = %s AND address_numbers = %s::integer[]",
        (resolved.node_id, address),
    )
    if found:
        chunk_id = found[0][0]
    else:
        chunk_id = ctx.ids.allocate("chunk", 1)[0]
        unit.execute("INSERT INTO chunk (chunk_id, work_id) VALUES (%s, %s)", (chunk_id, resolved.work_id))
        unit.execute(
            "INSERT INTO placement (chunk_id, structure_id, node_id, address_numbers, ordinal) "
            "VALUES (%s, %s, %s, %s::integer[], 0)",
            (chunk_id, resolved.structure_id, resolved.node_id, address),
        )
        renumber_nodes(unit, resolved.structure_id, [resolved.node_id])
        unit.stat("placements_without_text_created")
    return dataclasses.replace(resolved, kind="chunk", reason=None, chunk_id=chunk_id)


def _prepare(unit, ctx, doc):
    """The loader's Prepared link of the document, its two ends resolved; raises InputError for an end that cannot be
    stored."""
    from sefaria.system.exceptions import InputError
    from text_model.migration import links as loader
    from text_model.repository.write_text import WriteRefResolver

    resolver = WriteRefResolver(ctx)
    infos = []
    for tref in doc["refs"]:
        resolved = resolver.resolve(tref)
        if resolved.reason == "segment_has_no_text":
            resolved = _segment_without_text(unit, ctx, resolved)
        info = loader.info_from_resolved(tref, resolved)
        if not info.ok:
            raise InputError(f"A link to {tref!r} cannot be stored: {info.reason or info.kind}")
        infos.append(info)
    flag = loader.Flagger(ctx)
    prepared = loader.prepare_link(doc, infos, flag, _Editions(unit), ctx)
    loader.convert_char_offsets(ctx, [prepared], flag)
    return prepared


def save_link(link, is_new: bool) -> int:
    """`Link.save` on Postgres. Returns the link id (also set on the object by the caller)."""
    from sefaria.system.exceptions import DuplicateRecordError
    from text_model.migration import links as loader
    from text_model.repository.write_loader import DocMongo, WriteContext
    from text_model.repository.write_unit import write_unit

    doc = {k: v for k, v in link._saveable_attrs().items() if k != "_id"}
    link_id = None if is_new else int(link._id)
    doc["_id"] = "new" if link_id is None else link_id
    with write_unit("link") as unit:
        ctx = WriteContext(unit, DocMongo(), [], domain="links")
        unit.execute("SAVEPOINT link_write")
        try:
            prepared = _prepare(unit, ctx, doc)
            with unit.conn.cursor() as cur:
                type_ids = loader.ensure_link_types(cur, [prepared.link_type])
            anchor_ids = [
                None if end.kind == "chunk" else _anchor_id(unit, ctx, end.resolved()) for end in prepared.ends
            ]
            values = (
                type_ids.get(prepared.link_type) if prepared.link_type is not None else None,
                prepared.is_auto_generated,
                prepared.generated_by,
                prepared.score,
                prepared.is_inline_citation,
                None if prepared.inline_marker is None else Json(prepared.inline_marker),
                prepared.found_in_edition_id,
            )
            if link_id is None:
                link_id = ctx.ids.allocate("link", 1)[0]
                unit.execute(
                    "INSERT INTO link (link_id, link_type_id, is_auto_generated, generated_by, score, "
                    "is_inline_citation, inline_marker, found_in_edition_id) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                    (link_id, *values),
                )
            else:
                updated = unit.execute(
                    "UPDATE link SET link_type_id = %s, is_auto_generated = %s, generated_by = %s, score = %s, "
                    "is_inline_citation = %s, inline_marker = %s, found_in_edition_id = %s WHERE link_id = %s "
                    "RETURNING link_id",
                    (*values, link_id),
                )
                if not updated:
                    msg = f"Link {link_id} does not exist"
                    raise ValueError(msg)
                unit.execute(
                    "DELETE FROM link_end_detail WHERE link_end_id IN (SELECT link_end_id FROM link_end "
                    "WHERE link_id = %s)",
                    (link_id,),
                )
                unit.execute("DELETE FROM link_end WHERE link_id = %s", (link_id,))
            end_ids = ctx.ids.allocate("link_end", 2)
            for pos, end in enumerate(prepared.ends):
                unit.execute(
                    "INSERT INTO link_end (link_end_id, link_id, position, role, anchor_id, chunk_id) "
                    "VALUES (%s, %s, %s, NULL, %s, %s)",
                    (end_ids[pos], link_id, pos, anchor_ids[pos], end.chunk_id if end.kind == "chunk" else None),
                )
            for pos, d in enumerate(prepared.details):
                if d is None:
                    continue
                unit.execute(
                    "INSERT INTO link_end_detail (link_end_id, edition_id, start_offset, end_offset, offset_unit, "
                    "edition_selector, display_text_en, display_text_he, offsets_not_converted) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (end_ids[pos], d.edition_id, d.start_offset, d.end_offset, d.offset_unit, d.edition_selector,
                     d.display_text_en, d.display_text_he, d.offsets_not_converted),
                )  # fmt: skip
            if any(d is not None for d in prepared.details):
                # char offsets as served, derived data stored with the detail (served_offsets.py, Decided 65)
                from text_model.repository import served_offsets

                served_offsets.refresh(unit, link_ids=[link_id])
            # the same-targets check now, not at the commit: a duplicate is this save's error
            unit.execute("SET CONSTRAINTS link_end_unique_targets IMMEDIATE")
            unit.execute("SET CONSTRAINTS link_end_unique_targets DEFERRED")
        except psycopg2.errors.UniqueViolation as exc:
            unit.execute("ROLLBACK TO SAVEPOINT link_write")
            refs = doc.get("refs")
            raise DuplicateRecordError(f"Link already exists {refs[0]} - {refs[1]}. Try editing instead.") from exc
        except BaseException:
            try:
                unit.execute("ROLLBACK TO SAVEPOINT link_write")
            except psycopg2.Error:
                pass  # the unit's own rollback follows
            raise
        unit.execute("RELEASE SAVEPOINT link_write")
        unit.stat("links_written")
    return link_id


def delete_link(link_id: int) -> None:
    """`Link.delete` on Postgres: the link, its ends and their details. Anchors stay (other rows share them)."""
    delete_links([link_id])


def delete_links(link_ids) -> int:
    from text_model.migration import links as loader
    from text_model.repository.write_unit import write_unit

    ids = [int(i) for i in link_ids]
    if not ids:
        return 0
    with write_unit("link_delete") as unit:
        with unit.conn.cursor() as cur:
            loader.delete_links(cur, ids)
        unit.stat("links_deleted", len(ids))
    return len(ids)
