"""Text writes on Postgres: a version's content, as `Version.save` and `TextChunk.save` hold it, written as chunks,
placements, chunk-editions and strings with their markup (step 4, slice 8d; complete-model.md Decided 58).

The client keeps posting HTML. A save is a diff of the version's content (the Mongo-shaped `chapter`) against what
Postgres holds for that edition, cell by cell (a cell is one segment of one edition: a CHUNK_EDITION); only cells
whose HTML changed are written:

* **Parsing** is the loader's: the version's content is walked with `texts.version_segments` (the loader's problems
  are recorded: content under a key the schema does not name, content deeper than the node's depth, ...), each new
  string goes through `strings.StringBatch` with the loader's candidacy (`texts.node_candidacy`, the stored
  `dh_candidate_index` decisions) and the dibbur hamatchil pair in force (`dh_candidates.dh_rules`). A string that
  does not round-trip is stored as `raw_html` and recorded in the problem log (`fallback_<reason>`, domain `write`),
  silently for the user (owner ruling).
* **Strings are immutable.** A changed cell gets new STRING rows; the chunk-edition is repointed. The old strings
  stay for the history (a hidden `baseline` history row keeps the state before the first tracked edit of a cell
  whose state no history row holds yet: text loaded from MongoDB, or an untracked save).
* **Shape.** A segment that gets text where no edition had any gets a chunk and a placement (the chunk of a vacated
  placement at that address is reused); its node's ordinals are renumbered by the loader's rule and the structure's
  anchor ranges follow. A cell emptied (`""`, or trimmed) loses its chunk-edition; when no edition has text at the
  address any more, the placement is removed with its chunk, unless something still names the chunk (its history,
  a link, a citation), in which case the placement stays, vacated (no chunk-edition), so the chunk keeps its ref.
* **Derived, in the same unit**: citation targets of the new strings (`refnodes.resolve_citation_targets`), the
  `chunk_edition_html` (the stored rendering reads serve, Decided 65), positions into the old
  strings (link ends' and topic-link targets' character offsets: moved when the marked words occur exactly once in
  the new text, else recorded as stale; never deleted), and the work's availability (`write_derived`).
"""

from __future__ import annotations

import copy
from collections import Counter, defaultdict
from contextvars import ContextVar

from text_model.migration import refnodes, structures
from text_model.migration.dh_candidates import DASH_DH_SPLIT, dh_rules
from text_model.migration.refs import SEGMENT_PLACEMENT, RefResolver
from text_model.migration.schema_walk import node_map_key, walk_schema
from text_model.migration.strings import StringBatch
from text_model.migration.texts import node_candidacy, shown_address, version_segments
from text_model.repository import served_offsets, write_history
from text_model.repository.write_library import delete_unreferenced_chunks, refresh_anchor_ranges
from text_model.repository.write_loader import DocMongo, WriteContext

# The text changes of the unit, for the history the tracker records after the save (log_text): {(chunk_id,
# edition_id): string_ids now ([] when the cell was emptied)}.
_PENDING: ContextVar = ContextVar("text_model_pending_text_changes", default=None)


class WriteRefResolver(RefResolver):
    """The loader's resolver, reading placements with text only: a placement a write vacated (kept for its chunk's
    history) is not a segment with text, which is what the loader's placements always are."""

    def placements(self, node_id: int) -> dict:
        if node_id in self._nodes:
            self._nodes.move_to_end(node_id)
            return self._nodes[node_id]
        with self.ctx.conn.cursor() as cur:
            cur.execute(
                "SELECT address_numbers, chunk_id, ordinal, structure_id FROM placement p WHERE node_id = %s "
                f"AND {SEGMENT_PLACEMENT.replace('placement.', 'p.')} "
                "AND EXISTS (SELECT 1 FROM chunk_edition ce WHERE ce.chunk_id = p.chunk_id) ORDER BY ordinal",
                (node_id,),
            )
            rows = cur.fetchall()
        m, order = {}, []
        for addr, chunk, ordv, sid in rows:
            m[tuple(addr)] = (chunk, ordv)
            order.append((tuple(addr), chunk, ordv))
            self._node_structure[node_id] = sid
        self._nodes[node_id] = m
        self._sorted[node_id] = order
        return m


class _Quiet(WriteContext):
    """A context whose problems are dropped (walking the content as it was before the save)."""

    def problem(self, *args, **kwargs):
        pass


class WorkText:
    """What the text writes of one work need: its schema walk, node ids, structure, candidacy and the dibbur hamatchil
    rules per edition."""

    def __init__(self, unit, title, work_id, index=None):
        from sefaria.model import library

        self.unit = unit
        self.title = title
        self.work_id = work_id
        self.index = index or library.get_index(title)
        self.ctx = WriteContext(unit, DocMongo(), [title], domain="text")
        self.nodes = walk_schema(title, self.index.nodes.serialize())
        self.ja = [n for n in self.nodes if n.kind == "jagged_array" and n.duplicate_of is None]
        self.node_id = {n.path: self.ctx.ids.get("node", node_map_key(title, n.path)) for n in self.ja}
        missing = [p for p, i in self.node_id.items() if i is None]
        if missing:
            raise RuntimeError(f"{title}: nodes {missing[:5]} have no rows (save the index first)")
        self.by_id = {self.node_id[n.path]: n for n in self.ja}
        rows = unit.execute("SELECT structure_id FROM structure WHERE work_id = %s AND is_canonical", (work_id,))
        self.structure_id = rows[0][0]
        cand = unit.execute(
            "SELECT is_candidate, is_dash_candidate FROM text_model_migration.dh_candidate_index WHERE title = %s",
            (title,),
        ) if _has_candidate_table(unit) else []  # fmt: skip
        widened = bool(cand and cand[0][0])
        dash_work = bool(DASH_DH_SPLIT and cand and cand[0][1])
        work_flagged = any(n.raw.get("isSegmentLevelDiburHamatchil") in (True, "true", "True") for n in self.ja)
        self.candidacy = {self.node_id[n.path]: node_candidacy(n, widened, dash_work, work_flagged) for n in self.ja}
        self.rules = {e: r for (e, _w), r in dh_rules(unit.execute, "ew.work_id = %s", (work_id,)).items()}

    def segments(self, chapter, vkey, quiet=False) -> dict:
        """{node_id: {displayed address: html}} of a version's content (the loader's walk and addresses)."""
        ctx = _Quiet(self.unit, DocMongo(), [self.title]) if quiet else self.ctx
        stats = Counter()
        out = {}
        for path, cells in version_segments(ctx, self.nodes, chapter, vkey, stats).items():
            n = next((x for x in self.ja if x.path == path), None)
            if n is None:
                continue
            nid = self.node_id[path]
            depth = n.raw.get("depth")
            offsets = n.raw.get("index_offsets_by_depth")
            node_cells = {}
            for addr, html in cells.items():
                shown, shallow = shown_address(ctx, offsets, depth, addr, f"{self.title}|{path}")
                node_cells[tuple(shown)] = (html, shallow)
            out[nid] = node_cells
        for nid in self.by_id:
            out.setdefault(nid, {})
        return out


def _has_candidate_table(unit) -> bool:
    return bool(unit.execute("SELECT to_regclass('text_model_migration.dh_candidate_index') IS NOT NULL")[0][0])


# ---------------------------------------------------------------------------------------------------------------------
# reading what an edition holds now
# ---------------------------------------------------------------------------------------------------------------------


def current_cells(unit, wt: WorkText, edition_id, node_ids) -> dict:
    """{(node_id, address): (chunk_id, string_ids, separator)} of the edition in the nodes."""
    rows = unit.execute(
        """SELECT p.node_id, p.address_numbers, p.chunk_id, ce.string_ids, ce.string_separator
           FROM placement p JOIN chunk_edition ce ON ce.chunk_id = p.chunk_id AND ce.edition_id = %s
           WHERE p.node_id = ANY(%s)""",
        (edition_id, list(node_ids)),
    )
    return {(n, tuple(a)): (c, list(s), sep) for n, a, c, s, sep in rows}


def render_strings(unit, cells, rules) -> dict:
    """{key: html} for {key: (string_ids, separator)} rendered with `rules` (what a read returns)."""
    from text_model.repository import library_docs, text_content

    keys = list(cells)
    htmls = text_content.render_cells(library_docs.Reader(unit.conn), [(cells[k][0], cells[k][1], rules) for k in keys])
    return dict(zip(keys, htmls))


# ---------------------------------------------------------------------------------------------------------------------
# writing an edition's content
# ---------------------------------------------------------------------------------------------------------------------


def write_content(unit, wt: WorkText, edition_id, chapter, vkey, old_chapter=None, node_ids=None, prefix=()) -> dict:
    """Write the content `chapter` of one edition of the work (only the jagged-array nodes `node_ids` when given, and
    in them only the addresses that start with the displayed `prefix`: a TextChunk save of one section).
    `old_chapter`: the content as it was read before the change (saves rendering the stored strings). Returns
    counters."""
    node_ids = list(node_ids) if node_ids is not None else list(wt.by_id)
    prefix = tuple(prefix or ())
    new = wt.segments(chapter, vkey)
    if prefix:
        new = {n: {a: v for a, v in cells.items() if a[: len(prefix)] == prefix} for n, cells in new.items()}
    cur = current_cells(unit, wt, edition_id, node_ids)
    if prefix:
        cur = {k: v for k, v in cur.items() if k[1][: len(prefix)] == prefix}
    rules = wt.rules.get(edition_id)
    if old_chapter is not None:
        old_seg = wt.segments(old_chapter, vkey, quiet=True)
        old_html = {
            (n, a): h for n in node_ids for a, (h, _s) in old_seg.get(n, {}).items() if a[: len(prefix)] == prefix
        }
        # what was read must be what is stored: a cell read but not stored (or the reverse) is rendered instead
        stale = [k for k in cur if k not in old_html] + [k for k in old_html if k not in cur]
        if stale:
            old_html.update(render_strings(unit, {k: cur[k][1:] for k in stale if k in cur}, rules))
            for k in stale:
                if k not in cur:
                    old_html.pop(k, None)
    else:
        old_html = render_strings(unit, {k: v[1:] for k, v in cur.items()}, rules)
    new_cells = {(n, a): v for n in node_ids for a, v in new.get(n, {}).items()}
    changed = [k for k, (h, _s) in new_cells.items() if old_html.get(k) != h]
    removed = [k for k in cur if k not in new_cells]
    if not changed and not removed:
        return {"changed": 0, "removed": 0}
    return write_cells(unit, wt, edition_id, {k: new_cells[k] for k in changed}, removed, cur)


def write_cells(unit, wt: WorkText, edition_id, cells, removed, cur) -> dict:
    """Write the cells `cells` ({(node_id, address): (html, shallow)}) of one edition and empty the cells `removed`;
    `cur` is what the edition held there before (current_cells)."""
    title = wt.title
    rules = wt.rules.get(edition_id)
    nodes = sorted({n for n, _a in cells} | {n for n, _a in removed})
    placed = {
        (n, tuple(a)): c
        for n, a, c in unit.execute(
            "SELECT node_id, address_numbers, chunk_id FROM placement WHERE node_id = ANY(%s)", (nodes,)
        )
    }
    # the state before the change, for the history (a hidden baseline row where no history row holds it)
    write_history.ensure_baselines(
        unit, [(cur[k][0], edition_id, cur[k][1]) for k in list(cells) + list(removed) if k in cur]
    )
    batch = StringBatch(wt.ctx)
    slots, new_places, parsed_by_key = {}, [], {}
    for key, (html, shallow) in cells.items():
        node_id, address = key
        is_dh, is_dash = wt.candidacy[node_id]
        n = wt.by_id[node_id]
        slot = batch.add(
            html,
            candidate=is_dh and not shallow,
            dash=is_dash and not shallow,
            rules=rules,
            key=f"{title}|{n.path}|{'.'.join(map(str, address))}|e{edition_id}",
        )
        slots[key] = slot
        parsed_by_key[key] = batch.top[slot][0]
        if key not in placed:
            new_places.append(key)
    slot_ids = batch.write()
    new_chunks = wt.ctx.ids.allocate("chunk", len(new_places))
    for key, chunk_id in zip(new_places, new_chunks):
        placed[key] = chunk_id
    unit.copy("chunk", ["chunk_id", "work_id"], [(c, wt.work_id) for c in new_chunks])
    unit.copy(
        "placement",
        ["chunk_id", "structure_id", "node_id", "address_numbers", "ordinal"],
        [(placed[k], wt.structure_id, k[0], list(k[1]), 0) for k in new_places],
    )
    rows = [(placed[k], edition_id, [slot_ids[s]]) for k, s in slots.items()]
    unit.execute_values(
        "INSERT INTO chunk_edition (chunk_id, edition_id, string_ids) VALUES %s ON CONFLICT (chunk_id, edition_id) "
        "DO UPDATE SET string_ids = EXCLUDED.string_ids, string_separator = NULL",
        rows,
        template="(%s, %s, %s::integer[])",
    )
    if removed:
        unit.execute_values(
            "DELETE FROM chunk_edition ce USING (VALUES %s) AS v(c, e) WHERE ce.chunk_id = v.c AND ce.edition_id = v.e",
            [(cur[k][0], edition_id) for k in removed],
        )
    pending = _PENDING.get()
    if pending is not None:
        for k, s in slots.items():
            pending[(placed[k], edition_id)] = [slot_ids[s]]
        for k in removed:
            pending[(cur[k][0], edition_id)] = []
    new_string_ids = [slot_ids[s] for s in slots.values()]
    _resolve_citations(wt, new_string_ids)
    _write_rendered(unit, [(placed[k], edition_id, parsed_by_key[k]) for k in slots], rules)
    moved, stale = relocate_positions(
        unit, [(placed[k], edition_id, cur[k][1], [slot_ids[slots[k]]]) for k in slots if k in cur]
        + [(cur[k][0], edition_id, cur[k][1], []) for k in removed]
    )  # fmt: skip
    # the offsets as served count in the rendered string of these cells (served_offsets.py, Decided 65)
    served_offsets.refresh(unit, chunk_ids=[placed[k] for k in slots] + [cur[k][0] for k in removed])
    _vacate(unit, [cur[k][0] for k in removed])
    if new_places:
        renumber_nodes(unit, wt.structure_id, sorted({k[0] for k in new_places}))
    unit.touch_work(wt.work_id, title, view=True)
    unit.stat("cells_written", len(cells))
    unit.stat("cells_emptied", len(removed))
    return {"changed": len(cells), "removed": len(removed), "new_chunks": len(new_places),
            "positions_moved": moved, "positions_stale": stale}  # fmt: skip


def _resolve_citations(wt: WorkText, string_ids):
    if not string_ids:
        return
    rows = wt.unit.execute(
        """WITH RECURSIVE s(id) AS (SELECT unnest(%s::int[])
             UNION SELECT f.body_string_id FROM string_footnote f JOIN s ON f.string_id = s.id
             WHERE f.body_string_id IS NOT NULL)
           SELECT m.string_marker_id, m.marker_data->>'ref' FROM string_marker m JOIN s ON m.string_id = s.id
           WHERE m.kind = 'citation'""",
        (list(string_ids),),
    )
    if rows:
        wt.ctx.options.extra.setdefault("resolver", WriteRefResolver(wt.ctx))
        refnodes.resolve_citation_targets(wt.ctx, rows)
        wt.ctx.ids.flush()


def _write_rendered(unit, items, rules):
    """`chunk_edition_html`, the stored rendering text reads serve (Decided 65): the rendered string of each written
    cell, in the unit. Removed cells lose their row with their chunk-edition (ON DELETE CASCADE)."""
    from text_model.markup import render
    from text_model.repository import text_plain

    if not items:
        return
    unit.execute_values(text_plain._STORE_SQL, [(c, e, render(p, edition_rules=rules)) for c, e, p in items])


def rerender_edition(unit, work_id, edition_id) -> int:
    """Rewrite the stored rendering of every chunk-edition of one edition in one work from its pieces, with the
    dibbur hamatchil pair now in force (after the pair changed: a version that moved to another edition)."""
    from text_model.repository import library_docs, text_plain

    _count, diffs = text_plain.differences(library_docs.Reader(unit.conn), work_id, [edition_id])
    unit.execute_values(text_plain._STORE_SQL, [(c, e, rendered) for c, e, _stored, rendered in diffs])
    unit.stat("rendered_rewritten", len(diffs))
    return len(diffs)


def _vacate(unit, chunk_ids):
    """Chunks of emptied cells: when no edition has text there any more, the placement goes with the chunk, unless
    something else names the chunk (its history, a link, a citation): then the placement stays, vacated."""
    if not chunk_ids:
        return
    empty = [r[0] for r in unit.execute(
        "SELECT c FROM unnest(%s::int[]) c WHERE NOT EXISTS (SELECT 1 FROM chunk_edition ce WHERE ce.chunk_id = c)",
        (list(chunk_ids),))]  # fmt: skip
    if not empty:
        return
    from text_model.repository.write_library import CHUNK_REFERENCES

    others = [(t, c) for t, c in CHUNK_REFERENCES if t != "placement"]
    conds = " AND ".join(f"NOT EXISTS (SELECT 1 FROM {t} r WHERE r.{c} = x)" for t, c in others)
    free = [r[0] for r in unit.execute(f"SELECT x FROM unnest(%s::int[]) x WHERE {conds}", (empty,))]
    if free:
        unit.execute("DELETE FROM placement WHERE chunk_id = ANY(%s)", (free,))
        delete_unreferenced_chunks(unit, free)
    unit.stat("placements_removed", len(free))
    unit.stat("placements_vacated", len(empty) - len(free))


def renumber_nodes(unit, structure_id, node_ids):
    """Ordinals of the nodes by the loader's rule (`structures.ordinal`), and the anchor ranges of the structure."""
    from text_model.repository.write_library import _preorder

    order = _preorder(unit, structure_id)
    unit.execute_values(
        """UPDATE placement p SET ordinal = (v.o::bigint << %d) + r.rank * %d
           FROM (VALUES %%s) AS v(n, o),
                (SELECT placement_id, row_number() OVER (PARTITION BY node_id ORDER BY address_numbers) AS rank
                   FROM placement WHERE node_id = ANY(ARRAY[%s]::int[])) r
           WHERE p.node_id = v.n AND r.placement_id = p.placement_id
             AND p.ordinal <> (v.o::bigint << %d) + r.rank * %d"""
        % (structures.ORDINAL_NODE_SHIFT, structures.ORDINAL_STEP, ",".join(str(int(n)) for n in node_ids),
           structures.ORDINAL_NODE_SHIFT, structures.ORDINAL_STEP),
        [(n, order[n] + 1) for n in node_ids],
        template="(%s::integer, %s::integer)",
    )  # fmt: skip
    refresh_anchor_ranges(unit, structure_id)


# ---------------------------------------------------------------------------------------------------------------------
# positions into a string (owner ruling: move when found exactly once, else flag stale, never delete)
# ---------------------------------------------------------------------------------------------------------------------


def _plain(unit, string_ids):
    """The plain text of a cell (its strings' `plain_text`, the body after a split dibbur hamatchil, joined)."""
    if not string_ids:
        return ""
    rows = dict(unit.execute("SELECT string_id, plain_text FROM string WHERE string_id = ANY(%s)", (list(string_ids),)))
    return "".join(rows.get(s, "") for s in string_ids)


def _relocate(old_text, new_text, start, end, unit_kind="char"):
    """(new start, new end) of the marked words of `old_text` in `new_text` when they occur exactly once, else None."""
    if unit_kind == "word":
        old_words, new_words = old_text.split(), new_text.split()
        if start is None or end is None or start < 0 or end >= len(old_words) or start > end:
            return None
        marked = old_words[start : end + 1]
        hits = [i for i in range(len(new_words) - len(marked) + 1) if new_words[i : i + len(marked)] == marked]
        return (hits[0], hits[0] + len(marked) - 1) if len(hits) == 1 else None
    if start is None or end is None or start < 0 or end > len(old_text) or start >= end:
        return None
    marked = old_text[start:end]
    first = new_text.find(marked)
    if first < 0 or new_text.find(marked, first + 1) >= 0:
        return None
    return first, first + len(marked)


def relocate_positions(unit, changes) -> tuple[int, int]:
    """Offsets into the old strings of changed cells ((chunk, edition, old string ids, new string ids)): link-end
    details (char or word offsets into the plain text) and topic-link / resource targets (char offsets into the plain
    text). Moved when the marked words occur exactly once in the new text; otherwise kept as they are and marked
    stale: the row's `offsets_stale` (Decided 60) and a problem (`char_offsets_stale_after_edit`, domain `write`).
    A stale row stays stale (its offsets point into a text that is gone) until something re-anchors it. Offsets the loader kept unconverted (MongoDB's
    HTML offsets) are marked stale whenever their text changes. Returns (moved, stale)."""
    moved = stale = 0
    for chunk_id, edition_id, old_ids, new_ids in changes:
        if old_ids == new_ids:
            continue
        details = unit.execute(
            """SELECT d.link_end_id, d.start_offset, d.end_offset, coalesce(d.offset_unit, 'char'),
                      d.offsets_not_converted, d.offsets_stale
               FROM link_end_detail d JOIN link_end le ON le.link_end_id = d.link_end_id
               WHERE le.chunk_id = %s AND d.edition_id = %s AND d.start_offset IS NOT NULL""",
            (chunk_id, edition_id),
        )
        targets = unit.execute(
            """SELECT resource_target_id, start_offset, end_offset, offsets_stale FROM resource_target
               WHERE chunk_id = %s AND edition_id = %s AND start_offset IS NOT NULL""",
            (chunk_id, edition_id),
        )
        if not details and not targets:
            continue
        old_text, new_text = _plain(unit, old_ids), _plain(unit, new_ids)
        for link_end_id, start, end, kind, not_converted, was_stale in details:
            # offsets already stale point into a text that is gone: they cannot be found again from this edit
            hit = None if not_converted or was_stale else _relocate(old_text, new_text, start, end, kind)
            if hit is None:
                stale += 1
                unit.execute("UPDATE link_end_detail SET offsets_stale = true WHERE link_end_id = %s", (link_end_id,))
                unit.problem("char_offsets_stale_after_edit", f"link_end:{link_end_id}",
                             {"chunk_id": chunk_id, "edition_id": edition_id, "start": start, "end": end,
                              "unit": kind, "old_string_ids": old_ids, "new_string_ids": new_ids},
                             entity="link_end_detail", severity="warning")  # fmt: skip
            elif hit != (start, end):
                moved += 1
                unit.execute("UPDATE link_end_detail SET start_offset = %s, end_offset = %s WHERE link_end_id = %s",
                             (hit[0], hit[1], link_end_id))  # fmt: skip
        for target_id, start, end, was_stale in targets:
            hit = None if was_stale else _relocate(old_text, new_text, start, end)
            if hit is None:
                stale += 1
                unit.execute("UPDATE resource_target SET offsets_stale = true WHERE resource_target_id = %s",
                             (target_id,))  # fmt: skip
                unit.problem("char_offsets_stale_after_edit", f"resource_target:{target_id}",
                             {"chunk_id": chunk_id, "edition_id": edition_id, "start": start, "end": end,
                              "old_string_ids": old_ids, "new_string_ids": new_ids},
                             entity="resource_target", severity="warning")  # fmt: skip
            elif hit != (start, end):
                moved += 1
                unit.execute("UPDATE resource_target SET start_offset = %s, end_offset = %s "
                             "WHERE resource_target_id = %s", (hit[0], hit[1], target_id))  # fmt: skip
    unit.stat("positions_moved", moved)
    unit.stat("positions_stale", stale)
    return moved, stale


# ---------------------------------------------------------------------------------------------------------------------
# whole editions
# ---------------------------------------------------------------------------------------------------------------------


def delete_edition_text(unit, work_id, edition_id):
    """Every cell of one edition in one work emptied (a version deleted)."""
    rows = unit.execute(
        """SELECT ce.chunk_id, ce.string_ids FROM chunk_edition ce JOIN chunk c ON c.chunk_id = ce.chunk_id
           WHERE c.work_id = %s AND ce.edition_id = %s""",
        (work_id, edition_id),
    )
    if not rows:
        return
    chunk_ids = [c for c, _s in rows]
    write_history.ensure_baselines(unit, [(c, edition_id, list(s)) for c, s in rows])
    unit.execute("DELETE FROM chunk_edition WHERE edition_id = %s AND chunk_id = ANY(%s)", (edition_id, chunk_ids))
    relocate_positions(unit, [(c, edition_id, list(s), []) for c, s in rows])
    served_offsets.refresh(unit, chunk_ids=chunk_ids)
    _vacate(unit, chunk_ids)


def merge_chunks(unit, work_id, node_id, groups):
    """A node made shallower: see write_library._merge_downsized. `groups`: {new address: [(placement_id, chunk_id)]
    in address order}. Each edition's text of a group becomes one string, its parts joined with a space as
    `JaggedArray._downsize` joins them (missing parts as empty strings); the group's first chunk keeps it."""
    from sefaria.model import library

    title = unit.execute("SELECT title FROM work WHERE work_id = %s", (work_id,))[0][0]
    cells = unit.execute(
        """SELECT p.chunk_id, p.address_numbers, ce.edition_id, ce.string_ids, ce.string_separator
           FROM placement p JOIN chunk_edition ce ON ce.chunk_id = p.chunk_id WHERE p.node_id = %s""",
        (node_id,),
    )
    rules = {e: r for (e, _w), r in dh_rules(unit.execute, "ew.work_id = %s", (work_id,)).items()}
    htmls = {}
    for c, a, e, s, sep in cells:
        htmls[(c, e)] = (list(a), render_strings(unit, {0: (list(s), sep)}, rules.get(e))[0])
    by_chunk = defaultdict(dict)
    for (c, e), (a, h) in htmls.items():
        by_chunk[c][e] = (a, h)
    merged = {}  # (first chunk, edition) -> html
    keep, drop = [], []
    for new_address, members in groups.items():
        first = members[0][1]
        keep.append((members[0][0], list(new_address)))
        drop.extend(c for _p, c in members[1:])
        editions = {e for _p, c in members for e in by_chunk.get(c, {})}
        for e in editions:
            parts = {tuple(by_chunk[c][e][0]): by_chunk[c][e][1] for _p, c in members if e in by_chunk.get(c, {})}
            last = max(a[-1] for a in parts)
            prefix = next(iter(parts))[:-1]
            merged[(first, e)] = " ".join(parts.get((*prefix, i), "") for i in range(1, last + 1))
    unit.execute_values(
        "UPDATE placement SET address_numbers = v.a FROM (VALUES %s) AS v(p, a) WHERE placement_id = v.p",
        keep,
        template="(%s::integer, %s::integer[])",
    )
    if drop:
        write_history.archive_chunk_history(unit, drop)
        unit.execute("DELETE FROM chunk_edition WHERE chunk_id = ANY(%s)", (drop,))
        unit.execute("DELETE FROM placement WHERE chunk_id = ANY(%s)", (drop,))
        delete_unreferenced_chunks(unit, drop)
    wt = WorkText(unit, title, work_id, library.get_index(title))
    by_edition = defaultdict(dict)
    for (c, e), h in merged.items():
        by_edition[e][c] = h
    addr_rows = dict(unit.execute("SELECT chunk_id, address_numbers FROM placement WHERE node_id = %s", (node_id,)))
    for e, chunk_html in by_edition.items():
        cur = current_cells(unit, wt, e, [node_id])
        changed = {}
        for c, h in chunk_html.items():
            key = (node_id, tuple(addr_rows[c]))
            if not h.strip():
                continue
            if cur.get(key) is None or render_strings(unit, {0: cur[key][1:]}, rules.get(e))[0] != h:
                changed[key] = (h, False)
        if changed:
            write_cells(unit, wt, e, changed, [], cur)


__all__ = ["WorkText", "WriteRefResolver", "copy", "delete_edition_text", "write_content"]
