"""Index (work) writes on Postgres: create, update, rename and delete a work with its structures (step 4, slice 8a;
complete-model.md Decided 58).

An index save runs the loader's per-work units on the saved document (`write_loader`): `works.load_works`,
`works.load_base_texts`, `structures.load_work`, and `refnodes.load_work` when the work has alternative structures,
so the rows are exactly what a load of the same document produces. What the loader never had to do, and the write
path does here:

* **Renames follow by key.** The work keeps its id; the id-map keys that embed the title (work, structures, nodes,
  per-work edition keys) are re-keyed, and the title rows are rewritten. Versions, history, version state, links and
  topic links point at the work, its chunks and its editions by id, so nothing else is rewritten (the MongoDB
  cascades of `dependencies.py` for these domains are no-ops on Postgres).
* **Text follows its node.** Before the structure rows are rewritten, each jagged-array node's content path (the keys
  of the Mongo `chapter` dict) and its placements are noted; afterwards placements of a node that is still a
  jagged-array node at the same content path stay, placements whose content path was moved by a schema helper
  (`content_moves`) are re-pointed to the node now at the new path, a depth change re-addresses them
  (`readdress`), and the text of a node that is gone is deleted (its chunk-editions; the chunk is kept, unplaced,
  only while something still refers to it). Ordinals of the structure are then renumbered by the loader's rule
  (`structures.ordinal`: node order, then address order) and the ordinal ranges of the structure's anchors follow
  their start and end chunks.
* **Section names** a schema uses for the first time get their SECTION_NAME row (the vocabulary unit's rule).
* **Authors** (WORK_AUTHOR) are rewritten from the document's `authors` (topic slugs).
"""

from __future__ import annotations

import contextlib
from collections import defaultdict
from contextvars import ContextVar

from text_model.migration import refnodes, structures, works
from text_model.migration.schema_walk import node_map_key, structure_map_key, walk_schema
from text_model.repository.write_loader import DocMongo, WriteContext
from text_model.repository.write_unit import write_unit

# Tables whose rows name a chunk (foreign keys to chunk): a chunk with any of these is never deleted by a write.
CHUNK_REFERENCES = [
    ("placement", "chunk_id"),
    ("chunk_edition", "chunk_id"),
    ("chunk_edition_history", "chunk_id"),
    ("lexicon_entry", "first_chunk_id"),
    ("link_end", "chunk_id"),
    ("resource_target", "chunk_id"),
    ("string_marker", "target_chunk_id"),
    ("reference_node", "start_chunk_id"),
    ("reference_node", "end_chunk_id"),
    ("anchor", "start_chunk_id"),
    ("anchor", "end_chunk_id"),
    ("chunk_stat", "chunk_id"),
    ("calendar_entry", "chunk_id"),
    ("user_history", "start_chunk_id"),
    ("user_history", "end_chunk_id"),
    ("user_last_place", "chunk_id"),
]


def work_id_for(unit, title):
    rows = unit.execute("SELECT work_id FROM work WHERE title = %s", (title,))
    return rows[0][0] if rows else None


def delete_unreferenced_chunks(unit, chunk_ids) -> int:
    """Delete the chunks of `chunk_ids` nothing refers to any more; returns how many."""
    chunk_ids = list(dict.fromkeys(chunk_ids))
    if not chunk_ids:
        return 0
    conds = " AND ".join(f"NOT EXISTS (SELECT 1 FROM {t} r WHERE r.{c} = c.chunk_id)" for t, c in CHUNK_REFERENCES)
    rows = unit.execute(f"DELETE FROM chunk c WHERE c.chunk_id = ANY(%s) AND {conds} RETURNING chunk_id", (chunk_ids,))
    return len(rows or [])


# ---------------------------------------------------------------------------------------------------------------------
# structure snapshots: where each jagged-array node's text is
# ---------------------------------------------------------------------------------------------------------------------

_JAGGED_SQL = """
SELECT n.node_id, n.parent_id, n.node_key, n.kind, j.depth, s.structure_id
FROM structure s JOIN node n ON n.structure_id = s.structure_id LEFT JOIN jagged_array_node j ON j.node_id = n.node_id
WHERE s.work_id = %s AND s.is_canonical
"""


def content_paths(unit, work_id) -> dict:
    """{node_id: (content path, kind, depth, structure_id)} of the canonical structure: the content path is the keys
    below the root (the keys of a Mongo `chapter` dict), as `text_content.work_layout` builds it."""
    rows = unit.execute(_JAGGED_SQL, (work_id,))
    by_id = {r[0]: r for r in rows}
    out = {}

    def path(node_id):
        node = by_id[node_id]
        if node[1] is None:
            return ()
        return (*path(node[1]), node[2])

    for node_id, _parent, _key, kind, depth, sid in rows:
        out[node_id] = (path(node_id), kind, depth, sid)
    return out


def _flags_doc(unit, work_id, title):
    """The `vstate` document the works unit reads the hand-set flags from (kept as they are on an update)."""
    from text_model.repository.availability import _flags

    rows = unit.execute(
        "SELECT is_complete_he, is_complete_en, editorial_flags FROM work WHERE work_id = %s", (work_id,)
    )
    if not rows:
        return []
    return [{"title": title, "flags": _flags(*rows[0])}]


def _ensure_section_names(ctx, doc):
    """SECTION_NAME rows for section names this schema is the first to use (the vocabulary unit's row rule)."""
    names = []
    for n in works.iter_schema_nodes(doc.get("schema") or {}):
        if works.node_kind(n) == "jagged_array":
            for s in n.get("sectionNames") or []:
                if isinstance(s, str) and s not in names and ctx.ids.get("section_name", s) is None:
                    names.append(s)
    if not names:
        return
    term_names = {r[0] for r in ctx.execute("SELECT name FROM term")} | {
        r[0] for r in ctx.execute("SELECT name FROM term_translation")
    }
    ids = ctx.ids.get_or_create_many("section_name", names)
    ctx.execute_values(
        "INSERT INTO section_name (section_name_id, name, name_he, is_in_client_terms) VALUES %s "
        "ON CONFLICT (section_name_id) DO NOTHING",
        [works.section_name_row(ctx, s, ids[s], term_names) for s in names],
    )


def _rekey_title(unit, ctx, work_id, old_title, new_title, old_root_key, new_root_key):
    """A rename: the id-map keys that embed the title (work, structures, nodes, per-work editions) follow it."""
    side = "text_model_migration.id_map"
    unit.execute(f"UPDATE {side} SET key = %s WHERE entity = 'work' AND key = %s", (new_title, old_title))
    prefix = f"{old_title}|"
    for entity, key in unit.execute(
        f"SELECT entity, key FROM {side} WHERE entity IN ('structure', 'node') AND left(key, %s) = %s",
        (len(prefix), prefix),
    ):
        rest = key[len(prefix) :]
        if entity == "node" and not rest.startswith("@") and old_root_key is not None:
            if rest == old_root_key:
                rest = new_root_key
            elif rest.startswith(old_root_key + "/"):
                rest = new_root_key + rest[len(old_root_key) :]
        unit.execute(f"UPDATE {side} SET key = %s WHERE entity = %s AND key = %s", (f"{new_title}|{rest}", entity, key))
    # editions split per work carry the title in their key (editions.group_versions)
    for edition_id, key in unit.execute(
        "SELECT e.edition_id, e.edition_key FROM edition e JOIN edition_work ew USING (edition_id) "
        "WHERE ew.work_id = %s AND (e.edition_key LIKE %s OR e.edition_key LIKE %s)",
        (work_id, f"%|work={old_title}", "%|works=%"),
    ):
        new_key = key.replace(f"|work={old_title}", f"|work={new_title}")
        if "|works=" in new_key:
            head, members = new_key.split("|works=", 1)
            new_key = (
                head + "|works=" + "+".join(sorted(new_title if m == old_title else m for m in members.split("+")))
            )
        if new_key != key:
            unit.execute("UPDATE edition SET edition_key = %s WHERE edition_id = %s", (new_key, edition_id))
            unit.execute(f"UPDATE {side} SET key = %s WHERE entity = 'edition' AND key = %s", (new_key, key))
    ctx.ids.forget("work")
    ctx.ids.forget("structure")
    ctx.ids.forget("node")


def _write_authors(unit, work_id, doc):
    authors = doc.get("authors")
    old = [r[0] for r in unit.execute(
        "SELECT t.slug FROM work_author wa JOIN django_topics_topic t ON t.topic_id = wa.topic_id "
        "WHERE wa.work_id = %s ORDER BY wa.position", (work_id,))]  # fmt: skip
    new = [a for a in authors or [] if isinstance(a, str)]
    if old == new:
        return
    unit.execute("DELETE FROM work_author WHERE work_id = %s", (work_id,))
    ids = dict(unit.execute("SELECT slug, topic_id FROM django_topics_topic WHERE slug = ANY(%s)", (new,)) or [])
    rows, seen = [], set()
    for pos, slug in enumerate(new):
        tid = ids.get(slug)
        if tid is None:
            unit.problem("work_author_topic_missing", doc["title"], {"slug": slug}, entity="work_author")
            continue
        if tid in seen:
            continue
        seen.add(tid)
        rows.append((work_id, tid, pos))
    unit.copy("work_author", ["work_id", "topic_id", "position"], rows)


# ---------------------------------------------------------------------------------------------------------------------
# text that follows its node
# ---------------------------------------------------------------------------------------------------------------------


def _readdress(address, delta, in_place):
    if delta > 0:
        return [1] * delta + list(address) if in_place else list(address) + [1] * delta
    return list(address[:delta])


def _move_text(unit, work_id, before, after, content_moves, readdress, refs_before=None):
    """Placements follow their content path (see the module docstring). Returns True when any placement moved or
    went away (the structure's ordinals are then renumbered)."""
    changed = False
    by_path = {p: nid for nid, (p, kind, _d, _s) in after.items() if kind == "jagged_array"}
    for node_id, (path, kind, _depth, _sid) in before.items():
        if kind != "jagged_array":
            continue
        new_path = tuple(content_moves.get(path, path))
        target = by_path.get(new_path)
        rows = unit.execute("SELECT placement_id, chunk_id, address_numbers FROM placement WHERE node_id = %s",
                            (node_id,))  # fmt: skip
        if not rows:
            continue
        if target is None:
            parked = _PARKED.get()
            if parked is not None:
                # a helper places this text itself after the save (`place_parked_text`): it stays where it is
                parked[node_id] = path
                changed = True
                continue
            # the node's text is gone with the node (remove_branch): its chunk-editions, its placements, and the
            # chunks nothing else refers to
            _remove_text(unit, rows, refs_before)
            changed = True
            continue
        sid = after[target][3]
        if target != node_id:
            unit.execute("UPDATE placement SET node_id = %s, structure_id = %s WHERE node_id = %s",
                         (target, sid, node_id))  # fmt: skip
            changed = True
        how = readdress.get(new_path)
        if how is not None:
            delta, in_place = how
            changed = True
            if delta < 0:
                _merge_downsized(unit, work_id, target, rows, delta)
            else:
                unit.execute_values(
                    "UPDATE placement SET address_numbers = v.a FROM (VALUES %s) AS v(p, a) WHERE placement_id = v.p",
                    [(p, _readdress(a, delta, in_place)) for p, _c, a in rows],
                    template="(%s::integer, %s::integer[])",
                )
    return changed


def _remove_text(unit, rows, refs_before=None):
    """The text at the placements `rows` ((placement_id, chunk_id, address)) is gone with its node: its history is
    archived by ref, its chunk-editions and placements are deleted, and so are the chunks nothing else refers to."""
    from text_model.repository import write_history

    chunk_ids = [c for _p, c, _a in rows]
    write_history.archive_chunk_history(unit, chunk_ids, refs=refs_before)
    string_ids = [s for (ids,) in unit.execute(
        "SELECT string_ids FROM chunk_edition WHERE chunk_id = ANY(%s)", (chunk_ids,)) for s in ids]  # fmt: skip
    unit.execute("DELETE FROM chunk_edition WHERE chunk_id = ANY(%s)", (chunk_ids,))
    write_history.delete_unreferenced_strings(unit, string_ids)
    unit.execute("DELETE FROM placement WHERE placement_id = ANY(%s)", ([p for p, _c, _a in rows],))
    delete_unreferenced_chunks(unit, chunk_ids)
    # a chunk something still names stays, without text: offsets into it are served as stored again (Decided 65)
    from text_model.repository import served_offsets

    served_offsets.refresh(unit, chunk_ids=chunk_ids)
    unit.stat("placements_removed_with_node", len(rows))


_PARKED: ContextVar = ContextVar("text_model_parked_text", default=None)


@contextlib.contextmanager
def parked_text():
    """Within this block an index save leaves the text of a jagged-array node that is gone where it is (still placed
    at the node's row, which the save keeps or the caller must not rely on) instead of deleting it, and notes it in
    the yielded {node_id: old content path}: the helper then places it by its own rule (`place_parked_text`) in the
    same unit of work. Used by `migrate_to_complex_structure`, whose mapping moves sections, not whole nodes."""
    parked: dict = {}
    token = _PARKED.set(parked)
    try:
        yield parked
    finally:
        _PARKED.reset(token)


def place_parked_text(title, parked, moves, refs_before=None) -> dict:
    """Place the text an index save parked (`parked_text`), in the caller's unit of work. `moves`: a list of
    (old content path, address prefix, (first, last) of a range at the next level or None, new content path, new
    address prefix): a placement of the old node whose address starts with the prefix (and lies in the range) goes to
    the node at the new path, at the new prefix, then as many 1s as the new node is deeper, then the rest of its old
    address (a range is counted from 1), which is where MongoDB's copy of that section's text puts it. The chunks
    keep their identity, so the text, its history and whatever points at it (links, topic links, resources) follow.
    Parked text no move names is removed, as the text of a removed node is (MongoDB does not copy it). Returns
    {"moved": n, "removed": n}."""
    from sefaria.system.exceptions import InputError

    out = {"moved": 0, "removed": 0}
    with write_unit(f"index-place-text:{title}") as unit:
        work_id = work_id_for(unit, title)
        unit.lock_work(work_id)
        after = content_paths(unit, work_id)
        by_path = {p: (nid, depth, sid) for nid, (p, kind, depth, sid) in after.items() if kind == "jagged_array"}
        ordered = sorted(moves, key=lambda m: -len(m[1]))  # the most specific prefix first
        touched = set()
        for node_id, path in parked.items():
            rows = unit.execute(
                "SELECT placement_id, chunk_id, address_numbers FROM placement WHERE node_id = %s", (node_id,)
            )
            updates, left = [], []
            for pid, cid, address in rows:
                address = tuple(address)
                for old_path, prefix, span, new_path, new_prefix in ordered:
                    if tuple(old_path) != tuple(path) or address[: len(prefix)] != tuple(prefix):
                        continue
                    tail = address[len(prefix) :]
                    if span is not None:
                        if not tail or not span[0] <= tail[0] <= span[1]:
                            continue
                        tail = (tail[0] - span[0] + 1, *tail[1:])
                    if tuple(new_path) not in by_path:
                        raise InputError(
                            f"{title}: the mapping names no text node at {'/'.join(new_path) or 'the root'}"
                        )
                    target, depth, sid = by_path[tuple(new_path)]
                    pad = depth - len(new_prefix) - len(tail)
                    if pad < 0:
                        raise InputError(
                            f"{title}: text at {list(address)} is deeper than its place in the new structure "
                            f"({'/'.join(new_path)} {list(new_prefix)}, depth {depth})"
                        )
                    updates.append((pid, target, sid, [*new_prefix, *([1] * pad), *tail]))
                    touched.add(target)
                    break
                else:
                    left.append((pid, cid, list(address)))
            unit.execute_values(
                "UPDATE placement SET node_id = v.n, structure_id = v.s, address_numbers = v.a "
                "FROM (VALUES %s) AS v(p, n, s, a) WHERE placement_id = v.p",
                updates,
                template="(%s::integer, %s::integer, %s::integer, %s::integer[])",
            )
            out["moved"] += len(updates)
            if left:
                _remove_text(unit, left, refs_before)
                out["removed"] += len(left)
        twice = unit.execute(
            "SELECT node_id, address_numbers FROM placement WHERE node_id = ANY(%s) "
            "GROUP BY node_id, address_numbers HAVING count(*) > 1 LIMIT 1",
            (sorted(touched),),
        )
        if twice:
            raise InputError(f"{title}: the mapping puts two segments at the same place ({list(twice[0][1])})")
        renumber_structure(unit, work_id)
        unit.touch_work(work_id, title, view=True)
        unit.stat("placements_moved_by_mapping", out["moved"])
    return out


def _merge_downsized(unit, work_id, node_id, rows, delta):
    """A node made shallower (change_node_structure): the segments of each new segment are joined with a space, as
    `JaggedArray.resize` joins them. The first chunk of each group keeps its identity (and what refers to it); the
    others lose their placement and are deleted unless something still refers to them."""
    from text_model.repository import write_text

    groups = defaultdict(list)
    for p, c, a in sorted(rows, key=lambda r: list(r[2])):
        groups[tuple(_readdress(a, delta, False))].append((p, c))
    write_text.merge_chunks(unit, work_id, node_id, groups)


def renumber_structure(unit, work_id):
    """Ordinals of the canonical structure by the loader's rule (`structures.ordinal(node order + 1, rank)`, node
    order = pre-order position in the schema walk, rank = address order within the node), and the ordinal ranges
    of the structure's anchors from their start and end chunks."""
    layout = content_paths(unit, work_id)
    if not layout:
        return
    sid = next(iter(layout.values()))[3]
    order = _preorder(unit, sid)
    unit.execute_values(
        """UPDATE placement p SET ordinal = (v.o::bigint << %s) + r.rank * %s
           FROM (VALUES %%s) AS v(n, o),
                (SELECT placement_id, row_number() OVER (PARTITION BY node_id ORDER BY address_numbers) AS rank
                   FROM placement WHERE structure_id = %s) r
           WHERE p.node_id = v.n AND r.placement_id = p.placement_id
             AND p.ordinal <> (v.o::bigint << %s) + r.rank * %s"""
        % (structures.ORDINAL_NODE_SHIFT, structures.ORDINAL_STEP, sid, structures.ORDINAL_NODE_SHIFT,
           structures.ORDINAL_STEP),
        [(n, o + 1) for n, o in order.items()],
        template="(%s::integer, %s::integer)",
    )  # fmt: skip
    refresh_anchor_ranges(unit, sid)


def _preorder(unit, structure_id) -> dict:
    """{node_id: pre-order index} of a structure (the `order` of schema_walk.walk_schema)."""
    rows = unit.execute(
        "SELECT node_id, parent_id, position FROM node WHERE structure_id = %s ORDER BY parent_id NULLS FIRST, position",
        (structure_id,),
    )
    children = defaultdict(list)
    root = None
    for node_id, parent, _pos in rows:
        if parent is None:
            root = node_id
        else:
            children[parent].append(node_id)
    out = {}

    def visit(n):
        out[n] = len(out)
        for c in children.get(n, []):
            visit(c)

    if root is not None:
        visit(root)
    return out


def refresh_anchor_ranges(unit, structure_id):
    unit.execute(
        """UPDATE anchor a SET ordinal_range = int8range(ps.ordinal, pe.ordinal, '[]')
           FROM placement ps, placement pe
           WHERE a.structure_id = %s AND ps.chunk_id = a.start_chunk_id AND ps.structure_id = a.structure_id
             AND pe.chunk_id = a.end_chunk_id AND pe.structure_id = a.structure_id
             AND a.ordinal_range IS DISTINCT FROM int8range(ps.ordinal, pe.ordinal, '[]')""",
        (structure_id,),
    )


# ---------------------------------------------------------------------------------------------------------------------
# save
# ---------------------------------------------------------------------------------------------------------------------

_STRUCTURE_CHANGE: ContextVar = ContextVar("text_model_structure_change", default=None)


@contextlib.contextmanager
def structure_change(content_moves=None, readdress=None):
    """Within this block an index save moves text between content paths (`content_moves`: {old path: new path}) and
    re-addresses it (`readdress`: {content path: (depth delta, in place)}): what a schema helper changes."""
    token = _STRUCTURE_CHANGE.set((dict(content_moves or {}), dict(readdress or {})))
    try:
        yield
    finally:
        _STRUCTURE_CHANGE.reset(token)


def pending_structure_change():
    """(content_moves, readdress) of the enclosing `structure_change`, consumed by the first index save in it."""
    found = _STRUCTURE_CHANGE.get()
    if found is None:
        return {}, {}
    _STRUCTURE_CHANGE.set(({}, {}))
    return found


def save_index(index, doc: dict, old_title: str | None = None, content_moves=None, readdress=None):
    """Write the work of `doc` (the document `Index.save` would store in MongoDB) in one unit of work. `old_title`:
    the title before a rename. `content_moves` ({old content path: new content path}) and `readdress` ({content path:
    (depth delta, in place)}) come from the schema helpers (sefaria/helper/schema.py)."""
    from sefaria.model import library

    title = doc["title"]
    content_moves = dict(content_moves or {})
    readdress = dict(readdress or {})
    with write_unit(f"index:{title}") as unit:
        lookup = old_title or title
        work_id = work_id_for(unit, lookup)
        if work_id is None:
            unit.lock_name("work", title)
            work_id = work_id_for(unit, title)
        unit.lock_work(work_id)
        ctx = WriteContext(unit, DocMongo(), [title], domain="index")
        before = content_paths(unit, work_id) if work_id is not None else {}
        # the refs of the segments with history, while the nodes still name them (a removed node's history is
        # archived by ref after the nodes are rewritten: _move_text)
        from text_model.repository import write_history

        refs_before = write_history.history_chunk_refs(unit, work_id) if work_id is not None else {}
        if work_id is not None and old_title and old_title != title:
            old_root = unit.execute(
                "SELECT n.node_key FROM structure s JOIN node n ON n.structure_id = s.structure_id "
                "WHERE s.work_id = %s AND s.is_canonical AND n.parent_id IS NULL",
                (work_id,),
            )
            _rekey_title(unit, ctx, work_id, old_title, title, old_root[0][0] if old_root else None,
                         (doc.get("schema") or {}).get("key"))  # fmt: skip
        ctx.mongo = DocMongo(index=[doc], vstate=_flags_doc(unit, work_id, title) if work_id else [])
        _ensure_section_names(ctx, doc)
        from text_model.repository.write_terms import ensure_terms_of_index

        ensure_terms_of_index(unit, ctx, doc)  # a shared or collective title that was a term translation (Decided 63)
        works.load_works(ctx, "works", [title])
        work_id = ctx.ids.get("work", title)
        works.load_base_texts(ctx, "base_texts", [title])
        ctx.options.extra["linker_slugs"] = {r[0] for r in unit.execute("SELECT slug FROM linker_term")}
        ctx.options.extra["lexicon_ids"] = dict(unit.execute("SELECT name, lexicon_id FROM lexicon"))
        structures.load_work(ctx, "structures", title)
        after = content_paths(unit, work_id)
        if before and (before != after or content_moves or readdress):
            _move_text(unit, work_id, before, after, content_moves, readdress, refs_before)
            renumber_structure(unit, work_id)
            unit.touch_work(work_id, title, view=True)
        _write_authors(unit, work_id, doc)
        _register_in_library(unit, index, old_title)
        if doc.get("alt_structs"):
            from text_model.repository.write_text import WriteRefResolver

            ctx.options.extra["resolver"] = WriteRefResolver(ctx)
            refnodes.load_work(ctx, "refnodes", title)
        ctx.finish()
        unit.touch_work(work_id, title, view=bool(before) and before != after)
        unit.after_commit.append(lambda: library_cache_after_commit(work_id))
    return work_id


def library_cache_after_commit(work_id):
    from text_model.repository import write_unit

    write_unit.clear_repository_caches()


def _register_in_library(unit, index, old_title):
    """The library must know the saved index while the unit runs (refnodes and the state computation parse refs of
    it); notify refreshes it again from the committed rows after the commit. A rollback puts back what was cached."""
    from sefaria.model import library
    from sefaria.system.exceptions import BookNameError

    previous = {}
    for t in {index.title, old_title} - {None}:
        try:
            previous[t] = library.get_index(t)
        except BookNameError:
            previous[t] = None
    library.remove_index_record_from_cache(index, old_title=old_title, rebuild=False)
    library.add_index_record_to_cache(index, rebuild=False)

    def restore():
        try:
            library.remove_index_record_from_cache(index, rebuild=False)
        except Exception:  # noqa: BLE001
            pass
        for old in previous.values():
            if old is not None:
                library.add_index_record_to_cache(old, rebuild=False)

    unit.on_rollback.append(restore)


def rename_written_base_title(old: str, new: str) -> list[str]:
    """A base text was renamed: the title its dependants wrote for it (WORK_BASE_TEXT.written_title, kept only when
    it differs from the work's title) takes the new title. The link itself is by work id and needs nothing. Returns
    the titles of every dependant of the work: their cached Index records hold the old title."""
    with write_unit(f"base-title:{new}") as unit:
        unit.execute("UPDATE work_base_text SET written_title = %s WHERE written_title = %s", (new, old))
        rows = unit.execute(
            "SELECT DISTINCT d.title FROM work_base_text b JOIN work w ON w.work_id = b.base_work_id "
            "JOIN work d ON d.work_id = b.work_id WHERE w.title = %s",
            (new,),
        )
        return [r[0] for r in rows or []]


# ---------------------------------------------------------------------------------------------------------------------
# delete
# ---------------------------------------------------------------------------------------------------------------------


def delete_work(title, archive_history=True):
    """Delete a work and everything it owns in one unit of work (`Index.delete` on Postgres). The text history of the
    work is not deleted (as in MongoDB): its rows become CHANGE_LOG rows of entity type `text` keyed by the segment's
    ref (the ref cannot be derived once the work's placements are gone), with the diff and revert patch computed
    from the strings before they go. Links with an end in the work are deleted with it, and so are the ref-topic
    links whose target lies in it (MongoDB: process_index_delete_in_topic_links; Decided 62). The targets of
    webpages, manuscript pages, media, guides and notes into the work keep their refs as written, passages anchored in
    it are deleted, a lexicon of the work loses it and its entries their chunks, and a term's anchor into it is
    cleared (Decided 63); anything else still pointing into the work is refused."""
    from text_model.repository import write_history
    from text_model.repository.mongo_face import PostgresWriteNotImplemented

    with write_unit(f"index-delete:{title}") as unit:
        work_id = work_id_for(unit, title)
        if work_id is None:
            return
        unit.lock_work(work_id)
        chunks = [r[0] for r in unit.execute("SELECT chunk_id FROM chunk WHERE work_id = %s", (work_id,))]
        structures_ = [r[0] for r in unit.execute("SELECT structure_id FROM structure WHERE work_id = %s", (work_id,))]
        anchors = [r[0] for r in unit.execute("SELECT anchor_id FROM anchor WHERE structure_id = ANY(%s)",
                                              (structures_,))]  # fmt: skip
        # ref-topic links into the work go with it (normally deleted already, through the model, by the delete
        # notification's process_index_delete_in_topic_links)
        from text_model.repository.write_topics import delete_ref_links_into

        delete_ref_links_into(unit, chunks, anchors, title)
        # webpages, manuscript pages, media and guides into the work keep their refs as written; passages anchored in
        # it go with it (complete-model.md Decided 63)
        from text_model.repository.write_resources import delete_passages_into, detach_targets_into

        detach_targets_into(unit, chunks, anchors)
        delete_passages_into(unit, anchors)
        # a dictionary's work: its lexicon stays, as on MongoDB, without its work, and the entries without their
        # chunks (what a load gives a lexicon whose index is missing: `lexicon_index_missing`)
        unit.execute(
            "UPDATE lexicon_entry SET first_chunk_id = NULL, ref_headword = NULL, segment_count = NULL "
            "WHERE first_chunk_id = ANY(%s)",
            (chunks,),
        )
        unit.execute("UPDATE lexicon SET work_id = NULL WHERE work_id = %s", (work_id,))
        # a term whose `ref` points into the work loses it (MongoDB keeps a ref string that no longer parses)
        unit.execute("UPDATE term SET anchor_id = NULL WHERE anchor_id = ANY(%s)", (anchors,))
        held = unit.execute(
            """SELECT 'resource_target', count(*) FROM resource_target
                 WHERE chunk_id = ANY(%(c)s) OR anchor_id = ANY(%(a)s)
               UNION ALL SELECT 'passage', count(*) FROM passage WHERE anchor_id = ANY(%(a)s)""",
            {"c": chunks, "a": anchors},
        )
        held = {k: n for k, n in held if n}
        if held:
            raise PostgresWriteNotImplemented(
                f"Index.delete({title!r}): rows still point into the work after its topic links, resources and "
                f"passages were handled ({held})"
            )
        # links with an end in the work go with it (MongoDB: process_index_delete_in_links)
        from text_model.migration.links import delete_links

        link_ids = [r[0] for r in unit.execute(
            "SELECT DISTINCT link_id FROM link_end WHERE chunk_id = ANY(%(c)s) OR anchor_id = ANY(%(a)s)",
            {"c": chunks, "a": anchors})]  # fmt: skip
        if link_ids:
            with unit.conn.cursor() as cur:
                delete_links(cur, link_ids)
            unit.stat("links_deleted", len(link_ids))
        if archive_history:
            write_history.archive_work_history(unit, work_id)
        nodes = [r[0] for r in unit.execute("SELECT node_id FROM node WHERE structure_id = ANY(%s)", (structures_,))]
        # citations elsewhere that point into the work lose their resolved target (their written ref stays)
        unit.execute("UPDATE string_marker SET target_chunk_id = NULL WHERE target_chunk_id = ANY(%s)", (chunks,))
        unit.execute("UPDATE string_marker SET target_anchor_id = NULL WHERE target_anchor_id = ANY(%s)", (anchors,))
        unit.execute("DELETE FROM anchor WHERE anchor_id = ANY(%s)", (anchors,))
        string_ids = [s for (ids,) in unit.execute(
            "SELECT string_ids FROM chunk_edition WHERE chunk_id = ANY(%s)", (chunks,)) for s in ids]  # fmt: skip
        editions = [r[0] for r in unit.execute("SELECT edition_id FROM edition_work WHERE work_id = %s", (work_id,))]
        unit.execute("DELETE FROM chunk_edition WHERE chunk_id = ANY(%s)", (chunks,))
        write_history.delete_unreferenced_strings(unit, string_ids)
        unit.execute("DELETE FROM reference_node WHERE node_id = ANY(%s) OR target_node_id = ANY(%s)", (nodes, nodes))
        unit.execute("DELETE FROM placement WHERE structure_id = ANY(%s)", (structures_,))
        unit.execute("DELETE FROM chunk_stat WHERE chunk_id = ANY(%s)", (chunks,))
        unit.execute("DELETE FROM chunk WHERE chunk_id = ANY(%s)", (chunks,))
        for table in (
            "title",
            "match_template",
            "ref_context_mutation",
            "node_level",
            "schema_node",
            "jagged_array_node",
            "dictionary_node",
            "derived_jagged_array_node",
            "text_availability",
        ):
            unit.execute(f"DELETE FROM {table} WHERE node_id = ANY(%s)", (nodes,))  # fmt: skip
        unit.execute("UPDATE work SET default_structure_id = NULL WHERE work_id = %s", (work_id,))
        unit.execute("UPDATE node SET parent_id = NULL WHERE node_id = ANY(%s)", (nodes,))
        unit.execute("DELETE FROM node WHERE node_id = ANY(%s)", (nodes,))
        unit.execute("DELETE FROM structure WHERE work_id = %s", (work_id,))
        unit.execute("DELETE FROM edition_work WHERE work_id = %s", (work_id,))
        from text_model.repository import write_versions

        write_versions.delete_orphan_editions(unit, editions)
        for table, col in (
            ("title", "work_id"),
            ("work_author", "work_id"),
            ("address_alias", "work_id"),
            ("work_base_text", "work_id"),
            ("work_base_text", "base_work_id"),
        ):
            unit.execute(f"DELETE FROM {table} WHERE {col} = %s", (work_id,))  # fmt: skip
        unit.execute("UPDATE jagged_array_node SET ref_lookup_first_work_id = NULL WHERE ref_lookup_first_work_id = %s",
                     (work_id,))  # fmt: skip
        unit.execute("DELETE FROM work WHERE work_id = %s", (work_id,))
        unit.view_dirty = True
        unit.after_commit.append(lambda: library_cache_after_commit(work_id))


def default_structure_key(title):
    return structure_map_key(title, None)


def node_key(title, path):
    return node_map_key(title, path)


__all__ = ["delete_work", "save_index", "walk_schema"]


def write_state_flags(title, flags) -> int | None:
    """VersionState.save on Postgres: the hand-set flags on WORK (as the works loader reads them from `vstate`:
    heComplete, enComplete, the rest as editorial flags), and the work's stored state recomputed in the same unit."""
    from psycopg2.extras import Json

    from text_model.migration.works import VSTATE_COMPLETE_FLAGS

    with write_unit(f"vstate:{title}") as unit:
        work_id = work_id_for(unit, title)
        if work_id is None:
            return None
        unit.lock_work(work_id)
        he, en = flags.get("heComplete"), flags.get("enComplete")
        editorial = {k: v for k, v in flags.items() if k not in VSTATE_COMPLETE_FLAGS} or None
        unit.execute(
            "UPDATE work SET is_complete_he = %s, is_complete_en = %s, editorial_flags = %s WHERE work_id = %s",
            (he if isinstance(he, bool) else None, en if isinstance(en, bool) else None,
             Json(editorial) if editorial is not None else None, work_id),
        )  # fmt: skip
        unit.touch_work(work_id, title, view=False)
    return work_id
