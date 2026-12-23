"""Shared machinery of the external-resource loaders (`resources`, `ref_topic_links`).

* `Flagger`: the problem log with a cap on stored rows per code and EXACT per-unit counts. Counts live in
  `ctx.unit_counts["problems"]` (stored as JSON in the unit's checkpoint, so they survive `--drop-after-batch` and
  resumed runs and are summed in the report); only the first `cap` rows of a code per run reach
  `text_model_migration.problem`.
* `FastResolver`: `refs.RefResolver` with a bisect range lookup (the base class scans a node's placements linearly).
* `TargetResolver`: ref string -> `Target` (chunk / anchor / sheet / unresolved), cached, with the anchors of a batch
  created together under the shared anchor lock.
* `AnchorFactory`: ANCHOR rows for a batch. Anchors are shared with the links loader, which runs concurrently in
  another process, so creation follows one protocol: look the keys up in `id_map` (entity `anchor`) and in `anchor`;
  for the missing ones take `pg_advisory_xact_lock(hashtext('text_model_anchor_writer'))` (held until the unit's
  commit), look again, and only then allocate ids and insert. A key is never trusted from memory across units unless
  it was seen in the database.
* helpers: Mongo streams in `_id` order with resume cursors, title prefilters, text cleaning.
"""

from __future__ import annotations

import json
import re
from bisect import bisect_left, bisect_right
from collections import OrderedDict

from text_model.migration.base import SIDE_SCHEMA, Context, Range
from text_model.migration.refs import MAX_INT, RefResolver, Resolved

ANCHOR_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtext('text_model_anchor_writer'))"
PROBLEM_CAP = 1500  # stored problem rows per code per run; counts are always exact


# --------------------------------------------------------------------------------------------------------------------
# Problems
# --------------------------------------------------------------------------------------------------------------------


class Flagger:
    """`flag(code, key, detail, entity, severity)`: exact counts per unit, capped stored rows per code."""

    def __init__(self, ctx, cap: int = PROBLEM_CAP):
        self.ctx = ctx
        self.cap = cap
        self.stored: dict[str, int] = {}

    def counts(self) -> dict:
        uc = getattr(self.ctx, "unit_counts", None)
        if uc is None:
            uc = {}
            self.ctx.unit_counts = uc
        return uc.setdefault("problems", {})

    def __call__(self, code, key=None, detail=None, entity=None, severity="error"):
        c = self.counts()
        c[code] = c.get(code, 0) + 1
        n = self.stored.get(code, 0)
        if n < self.cap:
            self.stored[code] = n + 1
            self.ctx.problem(code, key, detail, entity=entity, severity=severity)

    def check_fields(self, doc: dict, known, entity: str, key: str) -> list[str]:
        """Closed-set check: every key not in `known` is problem `unknown_field`."""
        unknown = [k for k in doc if k != "_id" and k not in known]
        for k in unknown:
            self(
                "unknown_field",
                key,
                {"field": k, "value": repr(doc[k])[:200]},
                entity=entity,
            )
        return unknown

    def unexpected_type(self, entity, key, field, value, expected):
        self(
            "unexpected_type",
            key,
            {"field": field, "expected": expected, "got": type(value).__name__, "value": repr(value)[:120]},
            entity=entity,
        )


def count(ctx, name: str, n: int = 1):
    """Exact per-unit counter (summed over units in the report)."""
    uc = getattr(ctx, "unit_counts", None)
    if uc is None:
        uc = {}
        ctx.unit_counts = uc
    c = uc.setdefault("counts", {})
    c[name] = c.get(name, 0) + n


def clean_text(P: Flagger, entity: str, key: str, field: str, value):
    """A text value for a `text` column: NUL characters (rejected by Postgres) are removed and flagged."""
    if isinstance(value, str) and "\x00" in value:
        P("nul_char_removed", key, {"field": field}, entity=entity, severity="warning")
        return value.replace("\x00", "")
    return value


# --------------------------------------------------------------------------------------------------------------------
# Ref resolution
# --------------------------------------------------------------------------------------------------------------------


class FastResolver(RefResolver):
    """RefResolver whose range lookup is a bisect when a node's addresses are in ordinal order (they are for every
    node of the library today); otherwise the base class's linear scan is used."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._fast: dict[int, tuple] = {}

    def _span(self, node_id, lo: tuple, hi: tuple):
        self.placements(node_id)
        order = self._sorted[node_id]
        ent = self._fast.get(node_id)
        if ent is None or ent[0] is not order:
            addrs = [p[0] for p in order]
            ent = (order, addrs, all(addrs[i] <= addrs[i + 1] for i in range(len(addrs) - 1)))
            self._fast[node_id] = ent
            if len(self._fast) > self.cache_nodes:
                self._fast.pop(next(iter(self._fast)))
        _, addrs, monotone = ent
        if not monotone:
            return super()._span(node_id, lo, hi)
        first = bisect_left(addrs, lo)
        last = bisect_right(addrs, hi) - 1
        if first > last:
            return None
        return order[first], order[last]


# A Target is a tuple:
#   ("chunk", chunk_id, work_id)
#   ("anchor", key, spec, work_id)   spec = (kind, structure_id, start_chunk_id, end_chunk_id, ordinal_lo, ordinal_hi, node_id)
#   ("sheet", sheet_id, sheet_node_number)
#   ("unresolved", reason, work_id)


class TargetResolver:
    """Resolves ref strings with a bounded cache. `ensure_anchors(targets)` turns the anchor targets of a batch into
    anchor ids (see AnchorFactory)."""

    def __init__(self, ctx: Context, cache_size: int = 1_500_000):
        self.ctx = ctx
        self.resolver = FastResolver(ctx)
        self.cache: dict = {}
        self.cache_size = cache_size
        self.anchors = AnchorFactory(ctx)
        self.hits = self.misses = 0

    def resolve(self, tref):
        key = tref if isinstance(tref, str) else ("#nonstr", repr(tref))
        t = self.cache.get(key)
        if t is not None:
            self.hits += 1
            return t
        self.misses += 1
        t = self._resolve(tref)
        if len(self.cache) >= self.cache_size:
            for k in list(self.cache)[: self.cache_size // 4]:
                del self.cache[k]
        self.cache[key] = t
        return t

    def _resolve(self, tref):
        r: Resolved = self.resolver.resolve(tref)
        return target_of(r)

    def ensure_anchors(self, targets) -> dict:
        """anchor key -> anchor_id for every ("anchor", key, spec) in `targets` (an iterable of Targets)."""
        specs = {}
        for t in targets:
            if t[0] == "anchor":
                specs[t[1]] = t[2]
        return self.anchors.ensure(specs)


def target_of(r: Resolved):
    """Mirrors refs.AnchorWriter: a whole node is an anchor keyed `n:<node>`, a range or section `r:<structure>:<start>:<end>`."""
    if r.kind == "chunk":
        return ("chunk", r.chunk_id, r.work_id)
    if r.kind == "sheet":
        return ("sheet", r.sheet_id, r.sheet_node_number)
    if r.kind == "node" and r.node_id is not None:
        return ("anchor", f"n:{r.node_id}", ("node", r.structure_id, None, None, None, None, r.node_id), r.work_id)
    if r.kind in ("range", "section") and r.start_chunk_id is not None:
        key = f"r:{r.structure_id}:{r.start_chunk_id}:{r.end_chunk_id}"
        spec = (r.kind, r.structure_id, r.start_chunk_id, r.end_chunk_id, r.ordinal_lo, r.ordinal_hi, None)
        return ("anchor", key, spec, r.work_id)
    return ("unresolved", r.reason or "unresolved", r.work_id)


def reason_code(reason: str | None) -> str:
    """A stable, short problem-code suffix from a resolver reason ("ref_does_not_parse: InputError" -> the part before
    the colon)."""
    code = (reason or "unresolved").split(":")[0].strip().replace(" ", "_")
    return code[4:] if code.startswith("ref_") else code


class AnchorFactory:
    def __init__(self, ctx: Context, memory: int = 2_000_000):
        self.ctx = ctx
        self.verified: dict[str, int] = {}
        self.memory = memory
        self.created_this_unit: dict[str, int] = {}

    def begin_unit(self):
        self.created_this_unit = {}
        self._unit = getattr(self.ctx, "unit", None)

    _unit = None

    def _sync_unit(self):
        """Anchors created in an earlier unit are only trusted after a database lookup (that unit may have been
        rolled back: validate-only, or a failure)."""
        if getattr(self.ctx, "unit", None) != self._unit:
            self.begin_unit()

    def _lookup(self, cur, keys):
        """keys -> {key: anchor_id} for keys in id_map whose anchor row exists."""
        if not keys:
            return {}
        cur.execute(
            f"SELECT key, id FROM {SIDE_SCHEMA}.id_map WHERE entity = 'anchor' AND key = ANY(%s)", (list(keys),)
        )
        mapped = dict(cur.fetchall())
        self._mapped_missing = {}
        if not mapped:
            return {}
        cur.execute("SELECT anchor_id FROM anchor WHERE anchor_id = ANY(%s)", (list(mapped.values()),))
        existing = {r[0] for r in cur.fetchall()}
        found = {k: i for k, i in mapped.items() if i in existing}
        self._mapped_missing = {k: i for k, i in mapped.items() if i not in existing}
        return found

    def _adopt_natural(self, cur, keys) -> dict:
        """Anchors that exist without an id-map row (found by natural key: node, or structure and chunks, like
        refs.AnchorWriter does): adopted, and written to the id map."""
        import psycopg2.extras

        found = {}
        node_keys = {int(k[2:]): k for k in keys if k.startswith("n:")}
        if node_keys:
            cur.execute(
                "SELECT min(anchor_id), node_id FROM anchor WHERE node_id = ANY(%s) GROUP BY node_id",
                (list(node_keys),),
            )
            for aid, node_id in cur.fetchall():
                found[node_keys[node_id]] = aid
        range_keys = [k for k in keys if k.startswith("r:")]
        if range_keys:
            values = []
            for k in range_keys:
                _, structure, start, end = k.split(":")
                values.append((k, int(structure), int(start), int(end)))
            rows = psycopg2.extras.execute_values(
                cur,
                "SELECT v.k, min(a.anchor_id) FROM (VALUES %s) AS v(k, s, c1, c2) JOIN anchor a "
                "ON a.structure_id = v.s AND a.start_chunk_id = v.c1 AND a.end_chunk_id = v.c2 "
                "AND a.node_id IS NULL GROUP BY v.k",
                values,
                template="(%s, %s::integer, %s::integer, %s::integer)",
                fetch=True,
                page_size=2000,
            )
            for k, aid in rows:
                found[k] = aid
        if found:
            psycopg2.extras.execute_values(
                cur,
                f"INSERT INTO {SIDE_SCHEMA}.id_map (entity, key, id) VALUES %s "
                "ON CONFLICT (entity, key) DO UPDATE SET id = EXCLUDED.id",
                [("anchor", k, a) for k, a in found.items()],
                page_size=5000,
            )
        return found

    def ensure(self, specs: dict) -> dict:
        self._sync_unit()
        out = {}
        need = []
        for k in specs:
            a = self.verified.get(k)
            if a is None:
                a = self.created_this_unit.get(k)
            if a is None:
                need.append(k)
            else:
                out[k] = a
        if not need:
            return out
        with self.ctx.conn.cursor() as cur:
            found = self._lookup(cur, need)
            self.verified.update(found)
            out.update(found)
            missing = [k for k in need if k not in found]
            if missing:
                cur.execute(ANCHOR_LOCK_SQL)
                found2 = self._lookup(cur, missing)  # created by another process while we waited
                self.verified.update(found2)
                out.update(found2)
                adopted = self._adopt_natural(cur, [k for k in missing if k not in found2])
                self.verified.update(adopted)
                out.update(adopted)
                found2 = {**found2, **adopted}
                stale = dict(self._mapped_missing)  # id_map ids whose anchor row is gone: reuse the id
                missing = [k for k in missing if k not in found2]
                if missing:
                    fresh = [k for k in missing if k not in stale]
                    ids = iter(self.ctx.ids.allocate("anchor", len(fresh)))
                    rows, idrows = [], []
                    for k in missing:
                        aid = stale[k] if k in stale else next(ids)
                        kind, structure_id, s, e, lo, hi, node_id = specs[k]
                        rows.append(
                            (
                                aid,
                                kind,
                                structure_id,
                                s,
                                e,
                                None if lo is None else Range(lo, hi),
                                node_id,
                            )
                        )
                        idrows.append(("anchor", k, aid))
                        out[k] = aid
                        self.created_this_unit[k] = aid
                    self.ctx.copy(
                        "anchor",
                        [
                            "anchor_id",
                            "kind",
                            "structure_id",
                            "start_chunk_id",
                            "end_chunk_id",
                            "ordinal_range",
                            "node_id",
                        ],
                        rows,
                    )
                    import psycopg2.extras

                    psycopg2.extras.execute_values(
                        cur,
                        f"INSERT INTO {SIDE_SCHEMA}.id_map (entity, key, id) VALUES %s "
                        "ON CONFLICT (entity, key) DO UPDATE SET id = EXCLUDED.id",
                        idrows,
                        page_size=5000,
                    )
        if len(self.verified) > self.memory:
            self.verified.clear()
        return out

    def drop_unreferenced_new(self, cur):
        self._sync_unit()
        """Sample mode: anchors created in this unit that no resource_target (kept row) uses are removed again, with
        their id-map rows. Safe: they were created under the anchor lock in this still-open transaction, so no other
        process can have seen or used them."""
        if not self.created_this_unit:
            return 0
        ids = list(self.created_this_unit.values())
        cur.execute(
            "DELETE FROM anchor a WHERE a.anchor_id = ANY(%s) AND NOT EXISTS "
            "(SELECT 1 FROM resource_target rt WHERE rt.anchor_id = a.anchor_id) RETURNING a.anchor_id",
            (ids,),
        )
        gone = {r[0] for r in cur.fetchall()}
        if gone:
            keys = [k for k, i in self.created_this_unit.items() if i in gone]
            cur.execute(f"DELETE FROM {SIDE_SCHEMA}.id_map WHERE entity = 'anchor' AND key = ANY(%s)", (keys,))
            for k in keys:
                self.created_this_unit.pop(k, None)
        return len(gone)


# --------------------------------------------------------------------------------------------------------------------
# resource_target rows
# --------------------------------------------------------------------------------------------------------------------

TARGET_COLUMNS = [
    "external_resource_id",
    "resource_kind",
    "position",
    "chunk_id",
    "anchor_id",
    "sheet_id",
    "sheet_node_number",
    "unresolved_ref",
    "edition_id",
    "start_offset",
    "end_offset",
    "matched_text",
    "start_seconds",
    "end_seconds",
    "role",
]


def target_row(rid, resource_kind, position, target, anchor_ids, tref, **extra):
    """One resource_target row tuple (TARGET_COLUMNS order) for a Target of a resource of `resource_kind` (a copy of
    its `external_resource.kind`). Unresolved refs keep the ref string."""
    kind = target[0]
    chunk = anchor = sheet = node = unres = None
    if kind == "chunk":
        chunk = target[1]
    elif kind == "anchor":
        anchor = anchor_ids[target[1]]
    elif kind == "sheet":
        sheet, node = target[1], target[2]
        if sheet > MAX_INT or (node is not None and node > MAX_INT):
            unres, sheet, node = tref, None, None
    else:
        unres = tref if isinstance(tref, str) else str(tref)
    return (
        rid,
        resource_kind,
        position,
        chunk,
        anchor,
        sheet,
        node,
        unres,
        extra.get("edition_id"),
        extra.get("start_offset"),
        extra.get("end_offset"),
        extra.get("matched_text"),
        extra.get("start_seconds"),
        extra.get("end_seconds"),
        extra.get("role"),
    )


def sheet_too_large(target) -> bool:
    return target[0] == "sheet" and (target[1] > MAX_INT or (target[2] is not None and target[2] > MAX_INT))


# --------------------------------------------------------------------------------------------------------------------
# Mongo streams
# --------------------------------------------------------------------------------------------------------------------


def title_prefix_query(field: str, titles: list[str] | None):
    """A Mongo filter on a ref-string field limited to refs of the given index titles (`--titles`), or {}."""
    if not titles:
        return {}
    pat = "^(?:" + "|".join(re.escape(t) for t in titles) + ")(?: |,|$)"
    return {field: {"$regex": pat}}


def id_key(oid) -> str:
    """A sortable unit key part for a Mongo _id (ObjectIds sort after strings in Mongo)."""
    return ("o:" if not isinstance(oid, str) else "s:") + str(oid)


def after_clause(last_key: str | None):
    """Mongo filter on _id for 'strictly after the unit key `last_key`' (see id_key)."""
    if not last_key:
        return {}
    kind, _, val = last_key.partition(":")
    if kind == "o":
        from bson import ObjectId

        return {"_id": {"$gt": ObjectId(val)}}
    # string ids sort before ObjectIds: the rest of the strings, then every ObjectId
    return {"$or": [{"_id": {"$gt": val}}, {"_id": {"$type": "objectId"}}]}


def batches(cursor, size: int):
    batch = []
    for doc in cursor:
        batch.append(doc)
        if len(batch) >= size:
            yield batch
            batch = []
    if batch:
        yield batch


def last_done_unit(ctx, prefix: str) -> str | None:
    """The key part (after `prefix:`) of the last completed unit of a stream, for `--resume`."""
    with ctx.problem_conn.cursor() as cur:
        cur.execute(
            f"SELECT unit FROM {SIDE_SCHEMA}.checkpoint WHERE domain = %s AND status = 'done' AND unit LIKE %s "
            "ORDER BY updated_at DESC, unit DESC",
            (ctx.domain, prefix + ":%"),
        )
        units = [r[0][len(prefix) + 1 :] for r in cur.fetchall()]
    if not units:
        return None
    return max(units, key=_unit_sort_key)


def _unit_sort_key(k: str):
    kind, _, val = k.partition(":")
    return (1 if kind == "o" else 0, val)


def stream_units(ctx, collection, prefix, query, batch_docs, projection=None, limit=None, key_of=id_key):
    """Yields (unit_key, [docs]) in _id order; with `--resume` starts after the last completed unit."""
    q = dict(query or {})
    if ctx.options.resume:
        last = last_done_unit(ctx, prefix)
        if last:
            q = {"$and": [q, after_clause(last)]} if q else after_clause(last)
    cur = ctx.mongo[collection].find(q, projection) if projection else ctx.mongo[collection].find(q)
    cur = cur.sort("_id", 1)
    if limit:
        cur = cur.limit(limit)
    for batch in batches(cur, batch_docs):
        yield f"{prefix}:{key_of(batch[-1]['_id'])}", batch


def to_json(value):
    return json.dumps(value, ensure_ascii=False, default=str)


class LRU(OrderedDict):
    def __init__(self, maxsize):
        super().__init__()
        self.maxsize = maxsize

    def put(self, k, v):
        self[k] = v
        self.move_to_end(k)
        if len(self) > self.maxsize:
            self.popitem(last=False)


# --------------------------------------------------------------------------------------------------------------------
# Report sections: totals of the full pass (from the checkpoints) next to what stayed in the database
# --------------------------------------------------------------------------------------------------------------------


def detail_totals(ctx, domain: str):
    """-> (counts, problem counts, seconds per unit prefix) summed over the units of a domain."""
    counts, problems, seconds = {}, {}, {}
    with ctx.problem_conn.cursor() as cur:
        cur.execute(
            f"SELECT unit, detail, seconds FROM {SIDE_SCHEMA}.checkpoint WHERE domain = %s AND status IN ('done', 'validated')",
            (domain,),
        )
        for unit, detail, secs in cur.fetchall():
            prefix = unit.split(":")[0]
            seconds[prefix] = seconds.get(prefix, 0) + float(secs or 0)
            if not detail:
                continue
            try:
                d = json.loads(detail)
            except ValueError:
                continue
            for k, v in (d.get("counts") or {}).items():
                counts[k] = counts.get(k, 0) + v
            for k, v in (d.get("problems") or {}).items():
                problems[k] = problems.get(k, 0) + v
    return counts, problems, seconds


def detail_totals_report(ctx, domain: str) -> list[str]:
    import os

    counts, problems, seconds = detail_totals(ctx, domain)
    lines = ["## Full pass vs kept sample", ""]
    with ctx.problem_conn.cursor() as cur:
        cur.execute(f"SELECT stream, seen, kept, dropped FROM {SIDE_SCHEMA}.sample_state WHERE domain = %s", (domain,))
        streams = cur.fetchall()
    if streams:
        lines += [
            "| Stream | Rows processed (full pass) | Kept in the database | Dropped after verification |",
            "|---|---:|---:|---:|",
        ]
        for s, seen, kept, dropped in streams:
            lines.append(f"| {s} | {seen:,} | {kept:,} | {dropped:,} |")
        lines.append("")
    if counts:
        lines += [
            "Counters summed over all units of the full pass (exact; not affected by dropping rows):",
            "",
            "| Counter | Total |",
            "|---|---:|",
        ]
        for k, v in sorted(counts.items()):
            lines.append(f"| {k} | {v:,} |")
        lines.append("")
        if "documents" in counts:
            lines += [
                "`documents` counts the Mongo documents of EVERY stream of the domain together (webpages and long-URL "
                "webpages, websites, manuscripts, manuscript pages, media, guides, notes). It is not a webpage count: "
                "the webpages are the `webpage` line of the table above (documents read = rows processed there + "
                f"`duplicate_skipped` = {counts.get('duplicate_skipped', 0):,}).",
                "",
            ]
    if seconds:
        lines += ["| Unit stream | Seconds in units |", "|---|---:|"]
        for k, v in sorted(seconds.items()):
            lines.append(f"| {k} | {v:,.0f} |")
        lines.append("")
    if problems:
        with ctx.problem_conn.cursor() as cur:
            cur.execute(f"SELECT code, count(*) FROM {SIDE_SCHEMA}.problem WHERE domain = %s GROUP BY code", (domain,))
            stored = dict(cur.fetchall())
        lines += [
            "## Exact problem counts of the full pass",
            "",
            f"Stored rows in `{SIDE_SCHEMA}.problem` are capped at {PROBLEM_CAP} per code and run; these counts are exact.",
            "",
            "| Code | Exact count | Rows stored |",
            "|---|---:|---:|",
        ]
        for k, v in sorted(problems.items(), key=lambda kv: -kv[1]):
            lines.append(f"| `{k}` | {v:,} | {stored.get(k, 0):,} |")
        lines.append("")
    report_dir = ctx.options.report_dir or ""
    from text_model.migration.report import DEFAULT_REPORT_DIR

    notes = os.path.join(report_dir if report_dir not in ("", "-") else DEFAULT_REPORT_DIR, f"load_{domain}_notes.md")
    if os.path.exists(notes):
        with open(notes, encoding="utf-8") as f:
            lines += ["", f.read().rstrip(), ""]
    return lines
