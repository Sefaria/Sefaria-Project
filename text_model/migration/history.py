"""Legacy history (`history` collection) -> CHUNK_EDITION_HISTORY (text rows) and CHANGE_LOG (everything else).

Units: `text_history` and `change_log`, each rewriting its whole table (history is imported once, before any write
on the new model, so the tables hold only legacy rows at migration time).

Text rows (`add text`, `edit text`, `revert text`): the ref resolves to one chunk and the version (index title,
versionTitle, he/en bucket) to its edition; `string_ids` is null (legacy), `legacy_revert_patch` keeps the patch,
`diff_html` is dropped (complete-model.md section 4.3). Rows of one chunk-edition are chained: each row is valid from
its date until the next row's date; the last row has a null `valid_to`. A ref that is not a single segment with text,
or a version that is not migrated, is reported and not imported (the table needs a chunk and an edition).

Other rows: `rev_type` "<operation> <entity>" gives `operation` (add, edit, delete; revert -> edit, publish -> add)
and `entity_type`; `entity_key` is the legacy key (ref, title, headword, category path, or the history id);
`old_values` / `new_values` are Mongo `old` / `new`; any other field of the document is kept under
`new_values._legacy` so nothing is lost.
"""

from __future__ import annotations

from text_model.migration.base import Context, Json
from text_model.migration.refs import RefResolver

DESCRIPTION = "legacy history: chunk_edition_history and change_log"
TEXT_REV_TYPES = {"add text": "add", "edit text": "edit", "revert text": "revert"}
OPERATIONS = {
    "add": "add",
    "edit": "edit",
    "delete": "delete",
    "revert": "edit",
    "publish": "add",
    "unpublish": "delete",
    "remove": "delete",
    "create": "add",
    "update": "edit",
}
BASE_FIELDS = {"_id", "rev_type", "user", "date", "method", "old", "new"}


def truncate(ctx: Context):
    ctx.execute("DELETE FROM chunk_edition_history")
    ctx.execute("DELETE FROM change_log")


def load_text_history(ctx: Context, unit, payload) -> int:
    resolver = RefResolver(ctx)
    version_cache = {}
    rows = []
    for h in ctx.mongo.history.find({"rev_type": {"$in": list(TEXT_REV_TYPES)}}).sort([("date", 1), ("_id", 1)]):
        hid = str(h["_id"])
        r = resolver.resolve(h.get("ref"))
        if r.kind != "chunk":
            ctx.problem(
                "history_ref_not_a_segment",
                hid,
                {"ref": h.get("ref"), "kind": r.kind, "reason": r.reason},
                entity="chunk_edition_history",
                severity="warning",
            )
            continue
        title = ctx.execute("SELECT title FROM work WHERE work_id = %s", (r.work_id,))[0][0]
        vkey = (title, h.get("version"), h.get("language"))
        if vkey not in version_cache:
            v = ctx.mongo.texts.find_one(
                {"title": title, "versionTitle": h.get("version"), "language": h.get("language")}, {"_id": 1}
            )
            e = ctx.execute("SELECT edition_id FROM edition_work WHERE public_id = %s", (str(v["_id"]),)) if v else None
            version_cache[vkey] = e[0][0] if e else None
        eid = version_cache[vkey]
        if eid is None:
            ctx.problem(
                "history_version_not_migrated",
                hid,
                {"version": h.get("version"), "language": h.get("language")},
                entity="chunk_edition_history",
                severity="warning",
            )
            continue
        if not h.get("date"):
            ctx.problem("history_without_date", hid, None, entity="chunk_edition_history")
            continue
        extra = set(h) - BASE_FIELDS - {"ref", "version", "language", "message", "revert_patch", "diff_html"}
        if extra:
            ctx.problem("unknown_field", hid, {"fields": sorted(extra)}, entity="history")
        rows.append(
            [
                r.chunk_id,
                eid,
                h["date"],
                None,
                h.get("user"),
                TEXT_REV_TYPES[h["rev_type"]],
                h.get("method"),
                h.get("message"),
                h.get("revert_patch"),
            ]
        )
    # chain validity per chunk-edition
    last = {}
    for row in rows:
        k = (row[0], row[1])
        if k in last:
            last[k][3] = row[2]
        last[k] = row
    ctx.execute("DELETE FROM chunk_edition_history")
    return ctx.copy(
        "chunk_edition_history",
        [
            "chunk_id",
            "edition_id",
            "valid_from",
            "valid_to",
            "user_id",
            "operation",
            "change_method",
            "message",
            "legacy_revert_patch",
        ],
        [tuple(r) for r in rows],
    )


def entity_key(h):
    for k in ("ref", "title"):
        if isinstance(h.get(k), str):
            return h[k]
    for src in (h.get("new"), h.get("old")):
        if isinstance(src, dict):
            for k in ("headword", "title", "name", "slug"):
                if isinstance(src.get(k), str):
                    return src[k]
            if isinstance(src.get("path"), list):
                return "/".join(map(str, src["path"]))
    return str(h["_id"])


CHANGE_LOG_COLUMNS = [
    "entity_type",
    "entity_key",
    "user_id",
    "changed_at",
    "operation",
    "change_method",
    "old_values",
    "new_values",
]


def change_log_row(h, problem=None):
    """The CHANGE_LOG row (in CHANGE_LOG_COLUMNS order) of one history document that is not a text change, or None
    (reported through `problem(code, key, detail)`). Shared by the loader and the write path (`History.save` on
    Postgres)."""
    hid = str(h.get("_id"))
    rt = h.get("rev_type")
    if not isinstance(rt, str) or " " not in rt:
        if problem:
            problem("history_unknown_rev_type", hid, repr(rt))
        return None
    op_word, entity = rt.split(" ", 1)
    op = OPERATIONS.get(op_word)
    if op is None:
        if problem:
            problem("history_unknown_operation", hid, rt)
        return None
    if not h.get("date"):
        if problem:
            problem("history_without_date", hid, None)
        return None
    new_values = h.get("new")
    legacy = {k: v for k, v in h.items() if k not in BASE_FIELDS}
    if legacy or op_word != op:
        new_values = (
            dict(new_values)
            if isinstance(new_values, dict)
            else ({"value": new_values} if new_values is not None else {})
        )
        new_values["_legacy"] = {**legacy, "rev_type": rt}
    return (
        entity.replace("_", " "),
        entity_key(h),
        h.get("user"),
        h["date"],
        op,
        h.get("method"),
        Json(h.get("old")) if h.get("old") is not None else None,
        Json(new_values) if new_values is not None else None,
    )


def load_change_log(ctx: Context, unit, payload) -> int:
    rows = []
    for h in ctx.mongo.history.find({"rev_type": {"$nin": list(TEXT_REV_TYPES)}}).sort([("date", 1), ("_id", 1)]):
        row = change_log_row(h, lambda code, key, detail: ctx.problem(code, key, detail, entity="change_log"))
        if row is not None:
            rows.append(row)
    ctx.execute("DELETE FROM change_log")
    return ctx.copy("change_log", CHANGE_LOG_COLUMNS, rows)


def load(ctx: Context):
    units = {"text_history": load_text_history, "change_log": load_change_log}
    ctx.run_units(((k, None) for k in units), lambda c, k, p: units[k](c, k, p), total=2, label="units")


def reconcile(ctx: Context) -> list[dict]:
    m = ctx.mongo
    return [
        {
            "table": "chunk_edition_history",
            "mongo": m.history.count_documents({"rev_type": {"$in": list(TEXT_REV_TYPES)}}),
            "pg": ctx.table_count("chunk_edition_history"),
            "note": "rows whose ref or version does not resolve are reported, not imported",
        },
        {
            "table": "change_log",
            "mongo": m.history.count_documents({"rev_type": {"$nin": list(TEXT_REV_TYPES)}}),
            "pg": ctx.table_count("change_log"),
        },
    ]
