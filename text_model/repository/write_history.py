"""History on Postgres: CHUNK_EDITION_HISTORY for text, CHANGE_LOG for everything else (complete-model.md 4.3,
Decided 29 and 58), written by the write path and read back as MongoDB `history` documents by `History` /
`HistorySet` (`HistoryCollection`).

Writing:

* `History.save` of a text record (`rev_type` "<operation> text", what `log_text` builds per changed segment):
  the segment's chunk and the version's edition are resolved, the chunk-edition's open row (`valid_to` null) is
  closed and a row with the chunk-edition's current `string_ids` (`[]` when the text was emptied) opens. The
  operation is today's `rev_type` word (add, edit, revert); "None text" (modify_bulk_text without `type`) cannot be
  stored (CHECK add, edit, revert) and is stored as edit (expected difference `history_rev_type_none_text`).
  `diff_html` and `revert_patch` are not stored: they are computed from the two rows' strings when read.
* Everything else (`log_add`, `log_update`, `log_delete`, `log_version_metadata`): one CHANGE_LOG row, by the
  loader's own mapping (`migration.history.change_log_row`).
* A `baseline` row (change_method `baseline`, never shown) records a chunk-edition's state before the first tracked
  change that no row holds (text loaded from MongoDB, or changed by an untracked save), so every shown row has a
  predecessor to diff against and revert can return to it.
* When a work is deleted, its text history is kept (as MongoDB keeps it): each row becomes a CHANGE_LOG row of
  entity type `text` keyed by the segment's ref, its diff and revert patch computed before the strings go.

Reading: `HistoryCollection` rebuilds documents with today's fields (`ref`, `version`, `language`, `diff_html`,
`revert_patch`, `user`, `date`, `message`, `rev_type`, `method`; `revision` = the row id, which revert takes) and
evaluates the query with the face's matcher. A query on `ref` anchored by a title narrows the text rows to the works
with that title prefix; other queries read every text row (the legacy import is small; production volume unknown).
"""

from __future__ import annotations

import datetime
import json
import re
from collections import defaultdict

from bson import ObjectId

BASELINE = "baseline"
TEXT_OPERATIONS = {"add": "add", "edit": "edit", "revert": "revert"}


def _now(unit):
    return unit.execute("SELECT clock_timestamp()")[0][0]


# ---------------------------------------------------------------------------------------------------------------------
# writing
# ---------------------------------------------------------------------------------------------------------------------


def ensure_baselines(unit, cells):
    """For (chunk, edition, string_ids now) cells about to change: where the open history row does not hold the
    current strings (or there is none), close it and open a hidden baseline row with them."""
    cells = [c for c in cells if c[2] is not None]
    if not cells:
        return
    rows = unit.execute_values(
        """SELECT v.c, v.e, h.chunk_edition_history_id, h.string_ids
           FROM (VALUES %s) AS v(c, e) LEFT JOIN chunk_edition_history h
             ON h.chunk_id = v.c AND h.edition_id = v.e AND h.valid_to IS NULL""",
        [(c, e) for c, e, _s in cells],
        template="(%s::integer, %s::integer)",
        fetch=True,
    )
    open_rows = {(c, e): (hid, s) for c, e, hid, s in rows}
    now = _now(unit)
    for chunk_id, edition_id, string_ids in cells:
        hid, held = open_rows.get((chunk_id, edition_id), (None, None))
        if hid is not None and held is not None and list(held) == list(string_ids):
            continue
        if hid is not None:
            unit.execute("UPDATE chunk_edition_history SET valid_to = %s WHERE chunk_edition_history_id = %s",
                         (now, hid))  # fmt: skip
        unit.execute(
            """INSERT INTO chunk_edition_history (chunk_id, edition_id, string_ids, valid_from, operation,
                                                  change_method) VALUES (%s, %s, %s, %s, 'edit', %s)""",
            (chunk_id, edition_id, list(string_ids), now, BASELINE),
        )
        unit.stat("history_baselines")


def record_text_change(unit, chunk_id, edition_id, string_ids, user, operation, method, message):
    """Close the open row of the chunk-edition and open one for its current strings (one tracked change)."""
    now = _now(unit)
    unit.execute(
        "UPDATE chunk_edition_history SET valid_to = %s WHERE chunk_id = %s AND edition_id = %s AND valid_to IS NULL",
        (now, chunk_id, edition_id),
    )
    rows = unit.execute(
        """INSERT INTO chunk_edition_history (chunk_id, edition_id, string_ids, valid_from, user_id, operation,
                                              change_method, message)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING chunk_edition_history_id""",
        (chunk_id, edition_id, list(string_ids), now, user, operation, method, message),
    )
    return rows[0][0]


def _segment_target(unit, tref, version_title, language):
    """(chunk_id, edition_id, current string_ids) of a segment ref of a version (legacy he/en bucket), or None."""
    from sefaria.model.text import Ref
    from text_model.repository.addresses import AddressResolver

    try:
        oref = Ref(tref)
    except Exception:  # noqa: BLE001 -- a ref that no longer parses has no row to point at
        return None
    direction_cond = "e.direction = 'rtl'" if language == "he" else "e.direction IS DISTINCT FROM 'rtl'"
    edition = unit.execute(
        f"""SELECT e.edition_id FROM edition_work ew JOIN edition e USING (edition_id) JOIN work w USING (work_id)
            WHERE w.title = %s AND e.title = %s AND {direction_cond}""",
        (oref.index.title, version_title),
    )
    if not edition:
        return None
    addr = AddressResolver(unit.conn).resolve(oref)
    if not addr.placements or len(addr.placements) != 1:
        return None
    chunk_id = addr.placements[0].chunk_id
    edition_id = edition[0][0]
    cur = unit.execute("SELECT string_ids FROM chunk_edition WHERE chunk_id = %s AND edition_id = %s",
                       (chunk_id, edition_id))  # fmt: skip
    return chunk_id, edition_id, (list(cur[0][0]) if cur else [])


def save_history_document(doc: dict) -> int | None:
    """`History.save` on Postgres: a text record becomes a CHUNK_EDITION_HISTORY row, anything else a CHANGE_LOG row.
    Returns the row id (None when the text record names no segment with a row)."""
    from text_model.migration.history import CHANGE_LOG_COLUMNS, change_log_row
    from text_model.repository.write_unit import write_unit

    rev_type = doc.get("rev_type") or ""
    with write_unit(f"history:{rev_type}") as unit:
        if rev_type.endswith(" text") and doc.get("ref"):
            target = _segment_target(unit, doc["ref"], doc.get("version"), doc.get("language"))
            if target is None:
                unit.problem("history_segment_unresolved", doc.get("ref"),
                             {"version": doc.get("version"), "language": doc.get("language"), "rev_type": rev_type},
                             entity="chunk_edition_history")  # fmt: skip
                return None
            chunk_id, edition_id, string_ids = target
            word = rev_type.split(" ", 1)[0]
            operation = TEXT_OPERATIONS.get(word, "edit")
            if word not in TEXT_OPERATIONS:
                unit.problem("history_operation_stored_as_edit", doc.get("ref"), {"rev_type": rev_type},
                             entity="chunk_edition_history", severity="info")  # fmt: skip
            unit.lock_work(unit.execute("SELECT work_id FROM chunk WHERE chunk_id = %s", (chunk_id,))[0][0])
            return record_text_change(unit, chunk_id, edition_id, string_ids, doc.get("user"), operation,
                                      doc.get("method"), doc.get("message"))  # fmt: skip
        h = dict(doc)
        h.setdefault("_id", ObjectId())
        row = change_log_row(h, lambda code, key, detail: unit.problem(code, key, detail, entity="change_log"))
        if row is None:
            return None
        rows = unit.execute(
            f"INSERT INTO change_log ({', '.join(CHANGE_LOG_COLUMNS)}) VALUES ({', '.join(['%s'] * 8)}) "
            "RETURNING change_log_id",
            tuple(json.dumps(v.value, ensure_ascii=False, default=str) if hasattr(v, "value") else v for v in row),
        )
        return rows[0][0]


def delete_unreferenced_strings(unit, string_ids):
    """Delete strings (with their markup rows and footnote bodies) of a deleted work: nothing else names them."""
    from text_model.migration.strings import delete_strings

    if string_ids:
        delete_strings(unit, list(dict.fromkeys(string_ids)))


def archive_work_history(unit, work_id):
    """Before a work is deleted: its text history is archived (archive_chunk_history) for every chunk."""
    chunks = [r[0] for r in unit.execute("SELECT chunk_id FROM chunk WHERE work_id = %s", (work_id,))]
    archive_chunk_history(unit, chunks)


def history_chunk_refs(unit, work_id) -> dict:
    """{chunk_id: segment ref} of the chunks of the work that have text history, as the refs are now: taken before
    an index save rewrites the work's nodes, for `archive_chunk_history` of the nodes the save removes."""
    from text_model.repository.addresses import AddressResolver

    chunks = [r[0] for r in unit.execute(
        "SELECT DISTINCT h.chunk_id FROM chunk_edition_history h JOIN chunk c ON c.chunk_id = h.chunk_id "
        "WHERE c.work_id = %s", (work_id,))]  # fmt: skip
    return AddressResolver(unit.conn).chunk_refs(chunks) if chunks else {}


def archive_chunk_history(unit, chunk_ids, refs=None):
    """Chunks about to lose their placement for good (their work deleted, their node removed, merged into another
    chunk): their text history rows become CHANGE_LOG rows of entity type `text` keyed by the segment's ref (which
    cannot be derived without the placement), with the diff and revert patch computed now; the rows go, and so do the
    strings only they name. The history stays findable by ref, as MongoDB keeps it."""
    from text_model.migration.history import CHANGE_LOG_COLUMNS

    rows = unit.execute(
        "SELECT chunk_edition_history_id, string_ids FROM chunk_edition_history WHERE chunk_id = ANY(%s)",
        (list(chunk_ids),),
    )
    if not rows:
        return
    ids = [r[0] for r in rows]
    docs = text_documents(unit.conn, row_ids=ids, with_hidden=False, refs=refs)
    out = []
    for d in docs:
        values = {k: d.get(k) for k in ("version", "language", "diff_html", "revert_patch", "message", "revision")}
        values["_legacy"] = {"rev_type": d["rev_type"], "ref": d["ref"]}
        word = d["rev_type"].split(" ", 1)[0]
        out.append(("text", d["ref"] or "", d.get("user"), d["date"], word if word in ("add", "edit") else "edit",
                    d.get("method"), None, json.dumps(values, ensure_ascii=False, default=str)))  # fmt: skip
    unit.execute_values(f"INSERT INTO change_log ({', '.join(CHANGE_LOG_COLUMNS)}) VALUES %s", out)
    string_ids = [s for _hid, ids_ in rows if ids_ for s in ids_]
    unit.execute("DELETE FROM chunk_edition_history WHERE chunk_edition_history_id = ANY(%s)", (ids,))
    current = {
        s
        for (ids_,) in unit.execute("SELECT string_ids FROM chunk_edition WHERE chunk_id = ANY(%s)", (list(chunk_ids),))
        for s in ids_
    }
    delete_unreferenced_strings(unit, [s for s in string_ids if s not in current])
    unit.stat("history_rows_archived", len(out))


# ---------------------------------------------------------------------------------------------------------------------
# reading: MongoDB-shaped history documents
# ---------------------------------------------------------------------------------------------------------------------

_TEXT_ROWS_SQL = """
SELECT h.chunk_edition_history_id, h.chunk_id, h.edition_id, h.string_ids, h.valid_from, h.user_id, h.operation,
       h.change_method, h.message, h.legacy_revert_patch, e.title, e.direction, c.work_id
FROM chunk_edition_history h JOIN edition e ON e.edition_id = h.edition_id JOIN chunk c ON c.chunk_id = h.chunk_id
{where}
ORDER BY h.chunk_id, h.edition_id, h.valid_from, h.chunk_edition_history_id
"""


def _local_naive(ts):
    """MongoDB history dates are naive local times (`datetime.now()`)."""
    if ts is None:
        return None
    return ts.astimezone().replace(tzinfo=None) if ts.tzinfo else ts


def _render_ids(conn, rows_strings, rules_of):
    """{(work_id, edition_id, tuple(string_ids)): html}."""
    from text_model.repository import library_docs, text_content

    keys = list(dict.fromkeys(rows_strings))
    if not keys:
        return {}
    htmls = text_content.render_cells(
        library_docs.Reader(conn), [(list(ids), None, rules_of(w, e)) for w, e, ids in keys]
    )
    return dict(zip(keys, htmls))


def text_documents(conn, work_titles_like=None, row_ids=None, with_hidden=False, refs=None) -> list[dict]:
    """History documents of text rows: of the works whose title starts with one of `work_titles_like` (or that one of
    them goes on into), or the rows `row_ids`, or all. `refs`: {chunk_id: segment ref} to use instead of deriving them
    (a chunk whose node is being removed has no ref any more)."""
    from sefaria.model.history import diff_strings
    from text_model.migration.dh_candidates import dh_rules
    from text_model.repository.addresses import AddressResolver

    where, params = "", ()
    if row_ids is not None:
        # the rows asked for and every row of their chunk-editions (the predecessors the diffs need)
        where = """WHERE (h.chunk_id, h.edition_id) IN (SELECT chunk_id, edition_id FROM chunk_edition_history
                                                         WHERE chunk_edition_history_id = ANY(%s))"""
        params = (list(row_ids),)
    elif work_titles_like is not None:
        where = (
            "WHERE c.work_id IN (SELECT work_id FROM work WHERE "
            # the work's title starts with the prefix, or the prefix goes on into the work (`<title>, <node>`)
            + " OR ".join(["left(title, %s) = %s OR left(%s, length(title)) = title"] * len(work_titles_like))
            + ")"
        )
        params = tuple(x for t in work_titles_like for x in (len(t), t, t))
    with conn.cursor() as cur:
        cur.execute(_TEXT_ROWS_SQL.format(where=where), params)
        rows = cur.fetchall()
    if not rows:
        return []
    rules_cache = {}

    def rules_of(work_id, edition_id):
        if work_id not in rules_cache:

            def execute(sql, p):
                with conn.cursor() as c:
                    c.execute(sql, p)
                    return c.fetchall()

            rules_cache[work_id] = {e: r for (e, _w), r in dh_rules(execute, "ew.work_id = %s", (work_id,)).items()}
        return rules_cache[work_id].get(edition_id)

    wanted = {(r[12], r[2], tuple(r[3])) for r in rows if r[3] is not None}
    htmls = _render_ids(conn, wanted, rules_of)
    chunk_ids = list({r[1] for r in rows})
    known = {c: refs[c] for c in chunk_ids if refs and c in refs}
    refs = {**AddressResolver(conn).chunk_refs([c for c in chunk_ids if c not in known]), **known}
    docs = []
    prev_key, prev_html = None, None
    for (hid, chunk_id, edition_id, string_ids, valid_from, user, op, method, message, legacy_patch, vtitle,
         direction, work_id) in rows:  # fmt: skip
        key = (chunk_id, edition_id)
        if key != prev_key:
            prev_key, prev_html = key, None
        html = htmls.get((work_id, edition_id, tuple(string_ids))) if string_ids is not None else None
        if string_ids is not None and not string_ids:
            html = ""
        doc = None
        if method != BASELINE or with_hidden:
            doc = {
                "_id": ObjectId(f"{hid:024x}"[-24:]),
                "ref": refs.get(chunk_id),
                "version": vtitle,
                "language": "he" if direction == "rtl" else "en",
                "user": user,
                "date": _local_naive(valid_from),
                "message": message if message is not None else "",
                "rev_type": f"{op} text",
                "method": method,
                "revision": hid,
            }
            if string_ids is None:
                doc["revert_patch"] = legacy_patch
            elif html is not None:
                doc["diff_html"], doc["revert_patch"] = diff_strings(prev_html or "", html)
        if row_ids is None or hid in set(row_ids):
            if doc is not None:
                docs.append(doc)
        prev_html = html
    return docs


def change_log_documents(conn, entity_types=None) -> list[dict]:
    """History documents of CHANGE_LOG rows (as the loader's mapping wrote them; `_legacy` fields put back)."""
    where, params = "", ()
    if entity_types is not None:
        where, params = "WHERE entity_type = ANY(%s)", (list(entity_types),)
    with conn.cursor() as cur:
        cur.execute(
            f"""SELECT change_log_id, entity_type, entity_key, user_id, changed_at, operation, change_method,
                       old_values, new_values FROM change_log {where} ORDER BY changed_at, change_log_id""",
            params,
        )
        rows = cur.fetchall()
    docs = []
    for cid, etype, ekey, user, changed_at, op, method, old, new in rows:
        old = json.loads(old) if isinstance(old, str) else old
        new = json.loads(new) if isinstance(new, str) else new
        legacy = {}
        if isinstance(new, dict) and "_legacy" in new:
            new = dict(new)
            legacy = new.pop("_legacy") or {}
            if set(new) == {"value"}:
                new = new["value"]
            elif not new and etype != "text":
                new = None
        rev_type = legacy.pop("rev_type", None) or f"{op} {etype.replace(' ', '_')}"
        doc = {"_id": ObjectId(f"{(1 << 63) + cid:024x}"[-24:]), "rev_type": rev_type, "user": user,
               "date": _local_naive(changed_at)}  # fmt: skip
        if etype == "text":
            doc.update({k: v for k, v in (new or {}).items() if v is not None})
            doc.update(legacy)
        else:
            doc["old"] = old
            doc["new"] = new
            if method is not None:
                doc["method"] = method
            doc.update(legacy)
        docs.append(doc)
    return docs


_ANCHORED = re.compile(r"^\^((?:[^\\.^$*+?()\[\]{}|]|\\[ ,.:'\-])+)")


def _title_prefixes(query):
    """Literal title prefixes a `ref` condition pins (an equality, or a regex anchored by literal text), or None."""
    cond = query.get("ref")
    if isinstance(cond, str):
        return [cond.split(",")[0].rsplit(" ", 1)[0] if " " in cond else cond]
    if isinstance(cond, dict) and "$regex" in cond and isinstance(cond["$regex"], str):
        m = _ANCHORED.match(cond["$regex"])
        if m:
            return [re.sub(r"\\(.)", r"\1", m.group(1))]
    return None


def _wants(query, kind):
    rt = query.get("rev_type")
    values = [rt] if isinstance(rt, str) else (rt.get("$in") if isinstance(rt, dict) else None)
    if values is None:
        return True
    return any(isinstance(v, str) and v.endswith(" text") == (kind == "text") for v in values)


def _history_cursor_class():
    from text_model.repository.mongo_face import Cursor, _sort_key

    class _HistoryCursor(Cursor):
        """Sort, skip and limit as the face's cursor; projections may include or exclude fields (`get_activity`
        excludes `revert_patch`)."""

        def _materialize(self, with_trees=True):
            if self._docs is None:
                docs = self._collection.find_documents(self._query)
                for field, direction in reversed(self._sort):
                    docs = sorted(docs, key=_sort_key(field), reverse=direction == -1)
                docs = docs[self._skip :]
                if self._limit:
                    docs = docs[: self._limit]
                proj = self._proj or {}
                keep = {k for k, v in proj.items() if v}
                drop = {k for k, v in proj.items() if not v}
                if keep:
                    docs = [{k: v for k, v in d.items() if k in keep or k == "_id"} for d in docs]
                elif drop:
                    docs = [{k: v for k, v in d.items() if k not in drop} for d in docs]
                self._docs = docs
            return self._docs

    return _HistoryCursor


def HistoryCursor(collection, query, projection):  # noqa: N802 -- a class built lazily (import order)
    return _history_cursor_class()(collection, query, projection)


class HistoryCollection:
    """The `history` collection rebuilt from CHUNK_EDITION_HISTORY and CHANGE_LOG (read-only; History.save writes
    through save_history_document)."""

    name = "history"

    def find_documents(self, query, projection=None, with_trees=True):
        from text_model.repository import library_docs
        from text_model.repository.mongo_face import matches

        query = query or {}
        conn = library_docs._connection()
        docs = []
        if _wants(query, "text"):
            prefixes = _title_prefixes(query)
            docs.extend(text_documents(conn, work_titles_like=prefixes))
            docs.extend(change_log_documents(conn, ["text"]))
        if _wants(query, "other"):
            docs.extend(d for d in change_log_documents(conn) if not d["rev_type"].endswith(" text")
                        or "ref" not in d)  # fmt: skip
        return [d for d in docs if matches(d, query)]

    def find(self, query=None, projection=None):
        return HistoryCursor(self, query, projection)

    def find_one(self, query=None, projection=None):
        for d in self.find(query, projection).limit(1):
            return d
        return None

    def count_documents(self, query, **_kwargs):
        return len(self.find_documents(query))

    def distinct(self, field, query=None):
        return self.find(query).distinct(field)

    def _refuse(self, *_args, **_kwargs):
        from text_model.repository.mongo_face import PostgresWriteNotImplemented

        raise PostgresWriteNotImplemented("history is written through History.save on Postgres")

    insert_one = insert_many = replace_one = update_one = update_many = delete_one = delete_many = _refuse


def rename_title_in_logged_refs(old: str, new: str) -> int:
    """An index was renamed: the refs kept as text in CHANGE_LOG rows of links and notes (`refs`, `ref` of the old
    and new values) take the new title, as MongoDB's cascade rewrites them in `history`
    (process_index_title_change_in_history). Text history needs nothing: its rows name the chunk. Returns the number
    of rows changed."""
    from text_model.repository.write_unit import write_unit

    def renamed(value):
        if isinstance(value, str) and (value == old or value[: len(old) + 1] in (old + " ", old + ",")):
            return new + value[len(old) :]
        return value

    def fixed(values):
        if not isinstance(values, dict):
            return values, False
        out = dict(values)
        if isinstance(out.get("refs"), list):
            out["refs"] = [renamed(r) for r in out["refs"]]
        if "ref" in out:
            out["ref"] = renamed(out["ref"])
        return out, out != values

    changed = 0
    with write_unit(f"history-rename:{new}") as unit:
        rows = unit.execute(
            "SELECT change_log_id, old_values, new_values FROM change_log WHERE entity_type IN ('link', 'note') "
            "AND (strpos(old_values::text, %s) > 0 OR strpos(new_values::text, %s) > 0)",
            (old, old),
        )
        for row_id, old_values, new_values in rows:
            old_fixed, a = fixed(old_values)
            new_fixed, b = fixed(new_values)
            if a or b:
                unit.execute(
                    "UPDATE change_log SET old_values = %s::jsonb, new_values = %s::jsonb WHERE change_log_id = %s",
                    (None if old_fixed is None else json.dumps(old_fixed, ensure_ascii=False, default=str),
                     None if new_fixed is None else json.dumps(new_fixed, ensure_ascii=False, default=str), row_id),
                )  # fmt: skip
                changed += 1
        unit.stat("logged_refs_renamed", changed)
    return changed


# ---------------------------------------------------------------------------------------------------------------------
# revert
# ---------------------------------------------------------------------------------------------------------------------


def text_at_revision(tref, version, lang, revision):
    """The text of a segment of a version as history row `revision` (a CHUNK_EDITION_HISTORY id, the `revision` of
    the history documents) left it: that row's strings, rendered. A legacy row (no strings) is reached as MongoDB
    reaches it: revert patches applied from the current text back to it."""
    from diff_match_patch import diff_match_patch

    from text_model.repository import library_docs

    conn = library_docs._connection()
    with conn.cursor() as cur:
        cur.execute(
            "SELECT chunk_id, edition_id FROM chunk_edition_history WHERE chunk_edition_history_id = %s", (revision,)
        )
        row = cur.fetchone()
    if row is None:
        raise ValueError(f"no history row {revision}")
    docs = text_documents(conn, row_ids=[revision], with_hidden=True)
    chain = [d for d in text_documents_for_cell(conn, row) if d["revision"] >= revision]
    target = next((d for d in docs if d["revision"] == revision), None)
    if target is not None and "diff_html" in target:
        rendered = _row_html(conn, revision)
        if rendered is not None:
            return rendered
    dmp = diff_match_patch()
    from sefaria.constants.model import get_direction_from_legacy_lang
    from sefaria.model.text import Ref, TextChunk

    text = str(TextChunk(Ref(tref), direction=get_direction_from_legacy_lang(lang), vtitle=version).text)
    for d in sorted(chain, key=lambda x: x["revision"], reverse=True):
        if d["revision"] == revision:
            break
        if d.get("revert_patch"):
            text = dmp.patch_apply(dmp.patch_fromText(d["revert_patch"]), text)[0]
    return text


def text_documents_for_cell(conn, cell):
    with conn.cursor() as cur:
        cur.execute("SELECT chunk_edition_history_id FROM chunk_edition_history WHERE chunk_id = %s AND edition_id = %s",
                    cell)  # fmt: skip
        ids = [r[0] for r in cur.fetchall()]
    return text_documents(conn, row_ids=ids, with_hidden=True)


def _row_html(conn, revision):
    from text_model.migration.dh_candidates import dh_rules
    from text_model.repository import library_docs, text_content

    with conn.cursor() as cur:
        cur.execute(
            """SELECT h.string_ids, h.edition_id, c.work_id FROM chunk_edition_history h
               JOIN chunk c ON c.chunk_id = h.chunk_id WHERE h.chunk_edition_history_id = %s""",
            (revision,),
        )
        string_ids, edition_id, work_id = cur.fetchone()
    if string_ids is None:
        return None
    if not string_ids:
        return ""

    def execute(sql, p):
        with conn.cursor() as c:
            c.execute(sql, p)
            return c.fetchall()

    rules = {e: r for (e, _w), r in dh_rules(execute, "ew.work_id = %s", (work_id,)).items()}.get(edition_id)
    return text_content.render_cells(library_docs.Reader(conn), [(list(string_ids), None, rules)])[0]


__all__ = ["HistoryCollection", "datetime", "defaultdict", "save_history_document", "text_at_revision"]


def move_history(title, from_edition, to_edition, oref=None):
    """The text history of one work's chunks (all of them, or those `oref` covers) moves from one edition to another
    (merge_text_versions, split_text_section: what MongoDB did by rewriting `version` in its history documents). The
    moved open rows of chunks whose target edition already has an open row are closed first (one current row per
    chunk-edition)."""
    from text_model.repository.addresses import AddressResolver
    from text_model.repository.write_unit import write_unit

    if from_edition is None or to_edition is None or from_edition == to_edition:
        return
    with write_unit(f"history-move:{title}") as unit:
        (work_id,) = unit.execute("SELECT work_id FROM work WHERE title = %s", (title,))[0]
        unit.lock_work(work_id)
        if oref is None:
            chunks = [r[0] for r in unit.execute("SELECT chunk_id FROM chunk WHERE work_id = %s", (work_id,))]
        else:
            chunks = AddressResolver(unit.conn).resolve(oref).chunk_ids
        unit.execute(
            """UPDATE chunk_edition_history h SET valid_to = clock_timestamp()
               WHERE h.edition_id = %s AND h.chunk_id = ANY(%s) AND h.valid_to IS NULL
                 AND EXISTS (SELECT 1 FROM chunk_edition_history o WHERE o.chunk_id = h.chunk_id
                             AND o.edition_id = %s AND o.valid_to IS NULL)""",
            (from_edition, chunks, to_edition),
        )
        unit.execute(
            "UPDATE chunk_edition_history SET edition_id = %s WHERE edition_id = %s AND chunk_id = ANY(%s)",
            (to_edition, from_edition, chunks),
        )


def delete_sheet_publications(sheet_id, user_id) -> int:
    """`delete_sheet_publication` on Postgres: the CHANGE_LOG rows of the "publish sheet" records of this sheet by
    this user (MongoDB: `history.delete_many({user, sheet, rev_type: "publish sheet"})`). Returns the number."""
    from text_model.repository.write_unit import write_unit

    with write_unit("history:unpublish sheet") as unit:
        rows = unit.execute(
            "DELETE FROM change_log WHERE entity_type = 'sheet' AND user_id = %s "
            "AND new_values->'_legacy'->>'rev_type' = 'publish sheet' AND new_values->'_legacy'->>'sheet' = %s "
            "RETURNING change_log_id",
            (user_id, str(sheet_id)),
        )
        return len(rows or [])


def reassign_user(from_uid, into_uid) -> int:
    """`merge_user_accounts` on Postgres: the history of one user becomes another's (MongoDB:
    `history.update_many({user: from}, {$set: {user: into}})`): CHANGE_LOG and CHUNK_EDITION_HISTORY rows. Returns
    the number of rows."""
    from text_model.repository.write_unit import write_unit

    with write_unit("history:merge user") as unit:
        a = unit.execute("UPDATE change_log SET user_id = %s WHERE user_id = %s RETURNING 1", (into_uid, from_uid))
        b = unit.execute(
            "UPDATE chunk_edition_history SET user_id = %s WHERE user_id = %s RETURNING 1", (into_uid, from_uid)
        )
        return len(a or []) + len(b or [])
