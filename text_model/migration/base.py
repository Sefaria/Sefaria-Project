"""Framework for the Mongo -> Postgres loaders of the relational text model.

A domain is a module `text_model.migration.<name>` exposing `load(ctx)`; optionally `reconcile(ctx)` (rows for the
report), `truncate(ctx)` (what `--truncate` empties), `ID_ENTITIES` (id-map entities `--reset-ids` forgets) and
`DESCRIPTION`. The management command
`load_text_model` builds one `Context` and calls the domains in order.

What the framework gives a domain:

* `ctx.mongo`: the Sefaria Mongo database (`sefaria.system.database.db`) behind a read-only wrapper: only find,
  find_one, count_documents, estimated_document_count, distinct and aggregate (without `$out`/`$merge`) are allowed.
  Records marked `unreleased` are left out of every read: Postgres cannot hide them.
* `ctx.conn`: a psycopg2 connection to the `text_model` alias (settings from Django, so env-configured), used for
  model rows; one transaction per unit of work.
* `ctx.ids`: stable id maps (Mongo key -> integer id) persisted in `text_model_migration.id_map`; ids are drawn from
  the table's own identity sequence, so sequences never fall behind explicit ids.
* `ctx.problem(...)`: the problem log (`text_model_migration.problem`), written on a separate autocommit connection
  so problems survive a rolled-back unit.
* `ctx.run_units(...)`: per-unit transactions, checkpoints (`text_model_migration.checkpoint`), `--resume`, a
  catch-all exception handler (traceback recorded as problem `unit_failed`, unit marked failed, next unit runs; the
  failures are collected in `ctx.failed_units` and make the command list them and exit non-zero),
  `--validate-only` (constraints checked immediately, then rolled back) and periodic progress lines.
* `ctx.copy(...)`: fast COPY of rows into a table.
* `ctx.sampler`: the `--sample N --drop-after-batch` mechanism for huge collections (see `BatchSampler`).
"""

from __future__ import annotations

import io
import json
import math
import sys
import time
import traceback
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import psycopg2
import psycopg2.extras

SIDE_SCHEMA = "text_model_migration"

SIDE_TABLES_SQL = f"""
CREATE SCHEMA IF NOT EXISTS {SIDE_SCHEMA};
CREATE TABLE IF NOT EXISTS {SIDE_SCHEMA}.id_map (
    entity text NOT NULL,
    key text NOT NULL,
    id bigint NOT NULL,
    PRIMARY KEY (entity, key)
);
CREATE INDEX IF NOT EXISTS id_map_entity_id_idx ON {SIDE_SCHEMA}.id_map (entity, id);
CREATE TABLE IF NOT EXISTS {SIDE_SCHEMA}.run (
    run_id bigserial PRIMARY KEY,
    domains text NOT NULL,
    options jsonb,
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    status text
);
CREATE TABLE IF NOT EXISTS {SIDE_SCHEMA}.problem (
    problem_id bigserial PRIMARY KEY,
    run_id bigint,
    domain text NOT NULL,
    unit text NOT NULL,
    entity text,
    key text,
    code text NOT NULL,
    severity text NOT NULL DEFAULT 'error',
    detail text,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS problem_domain_unit_idx ON {SIDE_SCHEMA}.problem (domain, unit);
CREATE INDEX IF NOT EXISTS problem_code_idx ON {SIDE_SCHEMA}.problem (domain, code);
CREATE TABLE IF NOT EXISTS {SIDE_SCHEMA}.checkpoint (
    domain text NOT NULL,
    unit text NOT NULL,
    status text NOT NULL,
    rows bigint,
    seconds numeric,
    run_id bigint,
    detail text,
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (domain, unit)
);
CREATE TABLE IF NOT EXISTS {SIDE_SCHEMA}.sample_state (
    domain text NOT NULL,
    stream text NOT NULL,
    seen bigint NOT NULL DEFAULT 0,
    kept bigint NOT NULL DEFAULT 0,
    dropped bigint NOT NULL DEFAULT 0,
    PRIMARY KEY (domain, stream)
);
CREATE TABLE IF NOT EXISTS {SIDE_SCHEMA}.edition_dh_pair (
    public_id text NOT NULL,
    edition_id integer NOT NULL,
    dh_close text NOT NULL,
    dh_separator text NOT NULL,
    n integer NOT NULL,
    PRIMARY KEY (public_id, dh_close, dh_separator)
);
"""

SEVERITIES = ("error", "warning", "info")

# The problem code of a unit of work that raised (whatever the exception: a constraint violation, an SQL error, a
# bug). It is the only code that means "this unit's rows were NOT written"; the end-of-run summary, the load report
# and the command's exit status are driven by it.
UNIT_FAILED = "unit_failed"
EXIT_UNIT_FAILED = 3


class FrameworkError(Exception):
    """A failure of the framework itself (not a data problem): makes the command exit non-zero."""


# --------------------------------------------------------------------------------------------------------------------
# Mongo, read-only
# --------------------------------------------------------------------------------------------------------------------

_READ_METHODS = {"find", "find_one", "count_documents", "estimated_document_count", "distinct", "aggregate", "name"}

# Collections whose documents may carry `unreleased: True` (sefaria/model/abstract.py, `has_release_flag`). Postgres has
# no such flag, so a loaded record would be public: every read of the loaders leaves unreleased records out.
RELEASE_FLAG_COLLECTIONS = {"category", "index", "texts", "links", "history"}
RELEASED = {"unreleased": {"$ne": True}}


def released(query=None) -> dict:
    return {"$and": [query, RELEASED]} if query else RELEASED


class ReadOnlyCollection:
    def __init__(self, collection, released_only=False):
        self._c = collection
        self._released_only = released_only

    def __getattr__(self, name):
        if name not in _READ_METHODS:
            raise FrameworkError(f"Mongo is read-only for the loaders: {self._c.name}.{name} is not allowed")
        if name == "aggregate":
            return self._aggregate
        method = getattr(self._c, name)
        if not self._released_only or name == "name":
            return method
        if name == "estimated_document_count":
            return lambda: method() - self._c.count_documents({"unreleased": True})
        if name == "distinct":
            return lambda key, query=None, *args, **kwargs: method(key, released(query), *args, **kwargs)
        return lambda query=None, *args, **kwargs: method(released(query), *args, **kwargs)

    def _aggregate(self, pipeline, *args, **kwargs):
        for stage in pipeline:
            if "$out" in stage or "$merge" in stage:
                raise FrameworkError("Mongo is read-only for the loaders: $out/$merge are not allowed")
        if self._released_only:
            pipeline = [{"$match": RELEASED}, *pipeline]
        return self._c.aggregate(pipeline, *args, **kwargs)


class ReadOnlyMongo:
    def __init__(self, db):
        self._db = db

    def __getitem__(self, name) -> ReadOnlyCollection:
        return ReadOnlyCollection(self._db[name], released_only=name in RELEASE_FLAG_COLLECTIONS)

    def __getattr__(self, name) -> ReadOnlyCollection:
        if name.startswith("_"):
            raise AttributeError(name)
        return self[name]


# --------------------------------------------------------------------------------------------------------------------
# COPY
# --------------------------------------------------------------------------------------------------------------------


def _copy_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace("\t", "\\t").replace("\n", "\\n").replace("\r", "\\r")


def _array_element(v) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "t" if v else "f"
    if isinstance(v, (int, float, Decimal)):
        return str(v)
    s = str(v).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{s}"'


class Range:
    """An int8range value [lower, upper] (both inclusive)."""

    def __init__(self, lower: int, upper: int):
        self.lower, self.upper = lower, upper


def copy_value(v) -> str:
    """One value in COPY text format."""
    if v is None:
        return "\\N"
    if isinstance(v, bool):
        return "t" if v else "f"
    if isinstance(v, (int, Decimal)):
        return str(v)
    if isinstance(v, float):
        if math.isnan(v) or math.isinf(v):
            raise ValueError(f"non-finite float {v!r}")
        return repr(v)
    if isinstance(v, (list, tuple)):
        return _copy_escape("{" + ",".join(_array_element(x) for x in v) + "}")
    if isinstance(v, dict) or isinstance(v, Json):
        payload = v.value if isinstance(v, Json) else v
        return _copy_escape(json.dumps(payload, ensure_ascii=False, default=_json_default))
    if isinstance(v, Range):
        return f"[{v.lower},{v.upper}]"
    if isinstance(v, datetime):
        return v.isoformat() if v.tzinfo else v.isoformat() + "+00:00"  # Mongo datetimes are naive UTC
    if isinstance(v, date):
        return v.isoformat()
    return _copy_escape(str(v))


class Json:
    """Wrap a value (list, str, ...) to be written as jsonb."""

    def __init__(self, value):
        self.value = value


def _json_default(o):
    if isinstance(o, (datetime, date)):
        return o.isoformat()
    if isinstance(o, Decimal):
        return float(o)
    return str(o)


def copy_rows(cursor, table: str, columns: list[str], rows: Iterable[tuple], batch_size: int = 50000) -> int:
    """COPY rows into `table`. Returns the number of rows written."""
    n = 0
    buf = io.StringIO()
    in_buf = 0
    sql = f"COPY {table} ({', '.join(columns)}) FROM STDIN"
    for row in rows:
        if len(row) != len(columns):
            raise FrameworkError(f"COPY {table}: row has {len(row)} values for {len(columns)} columns")
        buf.write("\t".join(copy_value(v) for v in row))
        buf.write("\n")
        in_buf += 1
        if in_buf >= batch_size:
            buf.seek(0)
            cursor.copy_expert(sql, buf)
            n += in_buf
            buf = io.StringIO()
            in_buf = 0
    if in_buf:
        buf.seek(0)
        cursor.copy_expert(sql, buf)
        n += in_buf
    return n


# --------------------------------------------------------------------------------------------------------------------
# Id maps
# --------------------------------------------------------------------------------------------------------------------


class IdMap:
    """Mongo key -> integer id, persisted in text_model_migration.id_map, written in the unit's transaction.

    `entity` names the table whose identity sequence supplies new ids (e.g. "work", "node"). Keys are strings chosen
    by the domain (documented in schema-reference.md, "Loader decisions"). Entities are loaded into memory on first
    use; for very large entities use `lookup_many` instead of `load`."""

    def __init__(self, conn, id_columns: dict[str, str]):
        self.conn = conn
        self.id_columns = id_columns
        self._cache: dict[str, dict[str, int]] = {}
        self._pending: list[tuple[str, str, int]] = []

    def load(self, entity: str) -> dict[str, int]:
        if entity not in self._cache:
            with self.conn.cursor() as cur:
                cur.execute(f"SELECT key, id FROM {SIDE_SCHEMA}.id_map WHERE entity = %s", (entity,))
                self._cache[entity] = dict(cur.fetchall())
        return self._cache[entity]

    def get(self, entity: str, key: str) -> int | None:
        return self.load(entity).get(key)

    def allocate(self, table: str, n: int) -> list[int]:
        """`n` fresh ids from the identity sequence of `table`."""
        if n <= 0:
            return []
        column = self.id_columns.get(table, f"{table}_id")
        with self.conn.cursor() as cur:
            cur.execute("SELECT pg_get_serial_sequence(%s, %s)", (table, column))
            seq = cur.fetchone()[0]
            if seq is None:
                raise FrameworkError(f"{table}.{column} has no identity sequence")
            cur.execute("SELECT nextval(%s)", (seq,))
            first = cur.fetchone()[0]
            if n > 1:
                cur.execute("SELECT setval(%s, %s)", (seq, first + n - 1))
        return list(range(first, first + n))

    def get_or_create(self, entity: str, key: str, table: str | None = None) -> int:
        m = self.load(entity)
        if key in m:
            return m[key]
        new_id = self.allocate(table or entity, 1)[0]
        m[key] = new_id
        self._pending.append((entity, key, new_id))
        return new_id

    def get_or_create_many(self, entity: str, keys: list[str], table: str | None = None) -> dict[str, int]:
        m = self.load(entity)
        missing = [k for k in dict.fromkeys(keys) if k not in m]
        for k, i in zip(missing, self.allocate(table or entity, len(missing))):
            m[k] = i
            self._pending.append((entity, k, i))
        return {k: m[k] for k in keys}

    def flush(self):
        """Persist new keys (inside the current transaction)."""
        if not self._pending:
            return
        with self.conn.cursor() as cur:
            psycopg2.extras.execute_values(
                cur,
                f"INSERT INTO {SIDE_SCHEMA}.id_map (entity, key, id) VALUES %s "
                "ON CONFLICT (entity, key) DO UPDATE SET id = EXCLUDED.id",
                self._pending,
                page_size=10000,
            )
        self._pending = []

    def discard_pending(self):
        for entity, key, _ in self._pending:
            self._cache.get(entity, {}).pop(key, None)
        self._pending = []

    def forget(self, entity: str):
        self._cache.pop(entity, None)


# --------------------------------------------------------------------------------------------------------------------
# Sampling for huge collections
# --------------------------------------------------------------------------------------------------------------------


class BatchSampler:
    """`--sample N --drop-after-batch`: every batch is transformed and inserted (so CHECKs, foreign keys and the
    deferred triggers see every row and problems are flagged), verified with `SET CONSTRAINTS ALL IMMEDIATE`, and then
    all but the first N rows of the stream (counted across batches and across resumed runs) are deleted again before
    the batch commits. The database ends with N sampled rows per stream while the problem log covers everything.

    Usage inside a unit (the loader decides what a "row key" is and how to delete it, including dependent rows):

        keys = [...]                     # keys of the rows inserted for this batch, in stream order
        ctx.sampler.verify_and_trim(cur, "webpage", keys, delete_fn)   # delete_fn(cur, keys_to_drop)

    Without `--sample`, `verify_and_trim` only counts the rows (nothing is dropped)."""

    def __init__(self, ctx: Context, sample: int | None, drop_after_batch: bool):
        self.ctx = ctx
        self.sample = sample
        self.drop = bool(drop_after_batch and sample is not None)

    def _state(self, cur, stream):
        cur.execute(
            f"INSERT INTO {SIDE_SCHEMA}.sample_state (domain, stream) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (self.ctx.domain, stream),
        )
        cur.execute(
            f"SELECT seen, kept, dropped FROM {SIDE_SCHEMA}.sample_state WHERE domain = %s AND stream = %s FOR UPDATE",
            (self.ctx.domain, stream),
        )
        return cur.fetchone()

    def verify_and_trim(self, cur, stream: str, keys: list, delete_fn: Callable[[Any, list], None]) -> list:
        """Verify the batch and drop the rows beyond the sample. Returns the keys that were dropped."""
        cur.execute("SET CONSTRAINTS ALL IMMEDIATE")
        cur.execute("SET CONSTRAINTS ALL DEFERRED")
        seen, kept, dropped = self._state(cur, stream)
        if self.drop:
            room = max(0, self.sample - kept)
            keep, drop = keys[:room], keys[room:]
        else:
            keep, drop = keys, []
        if drop:
            delete_fn(cur, drop)
            cur.execute("SET CONSTRAINTS ALL IMMEDIATE")
            cur.execute("SET CONSTRAINTS ALL DEFERRED")
        cur.execute(
            f"UPDATE {SIDE_SCHEMA}.sample_state SET seen = seen + %s, kept = kept + %s, dropped = dropped + %s "
            "WHERE domain = %s AND stream = %s",
            (len(keys), len(keep), len(drop), self.ctx.domain, stream),
        )
        return drop

    def reset(self, cur, stream: str | None = None):
        if stream is None:
            cur.execute(f"DELETE FROM {SIDE_SCHEMA}.sample_state WHERE domain = %s", (self.ctx.domain,))
        else:
            cur.execute(
                f"DELETE FROM {SIDE_SCHEMA}.sample_state WHERE domain = %s AND stream = %s", (self.ctx.domain, stream)
            )


def failure_banner(failed: list[tuple[str, str, str]], limit: int = 50) -> list[str]:
    """Lines announcing failed units, for the end-of-run summary (empty when nothing failed)."""
    if not failed:
        return []
    lines = [
        "!" * 100,
        f"!!! {len(failed)} UNIT(S) FAILED: their rows were NOT written and the old data (if any) is still in place.",
    ]
    for domain, unit, error in failed[:limit]:
        lines.append(f"!!!   [{domain}] {unit}: {error[:250]}")
    if len(failed) > limit:
        lines.append(f"!!!   ... and {len(failed) - limit} more")
    lines += [
        f"!!! Details: SELECT * FROM {SIDE_SCHEMA}.problem WHERE code = '{UNIT_FAILED}';",
        "!!! Fix the cause and rerun with --resume (done units are skipped, failed units retried).",
        "!" * 100,
    ]
    return lines


# --------------------------------------------------------------------------------------------------------------------
# Options and context
# --------------------------------------------------------------------------------------------------------------------


@dataclass
class Options:
    domains: list[str] = field(default_factory=list)
    titles: list[str] | None = None
    limit: int | None = None
    truncate: bool = False
    batch_size: int = 50000
    resume: bool = False
    validate_only: bool = False
    strict: bool = False
    sample: int | None = None
    drop_after_batch: bool = False
    report_dir: str | None = None
    log_every: float = 30.0
    reset_ids: bool = False
    markup: bool = True
    extra: dict = field(default_factory=dict)


@dataclass
class UnitResult:
    rows: int = 0


ID_COLUMNS = {
    "linker_term": "slug",
    "term_translation": "name",
}


def connect_text_model():
    """A fresh psycopg2 connection to the `text_model` alias, from Django's settings (env-configured)."""
    from django.db import connections

    sd = connections["text_model"].settings_dict
    kwargs = {"dbname": sd["NAME"], "user": sd.get("USER"), "password": sd.get("PASSWORD")}
    if sd.get("HOST"):
        kwargs["host"] = sd["HOST"]
    if sd.get("PORT"):
        kwargs["port"] = sd["PORT"]
    kwargs.update(sd.get("OPTIONS") or {})
    conn = psycopg2.connect(**{k: v for k, v in kwargs.items() if v not in (None, "")})
    return conn


class Context:
    def __init__(self, options: Options, mongo=None, conn=None, problem_conn=None, out=None):
        if mongo is None:
            from sefaria.system.database import db

            mongo = db
        self.mongo = mongo if isinstance(mongo, ReadOnlyMongo) else ReadOnlyMongo(mongo)
        self.options = options
        self.out = out or sys.stdout
        self.conn = conn or connect_text_model()
        self.problem_conn = problem_conn or connect_text_model()
        self.problem_conn.autocommit = True
        self.ids = IdMap(self.conn, ID_COLUMNS)
        self.domain = ""
        self.unit = "*"
        self.run_id = None
        self.sampler = BatchSampler(self, options.sample, options.drop_after_batch)
        self.stats: dict[str, Counter] = {}
        self.timings: dict[str, float] = {}
        self._problem_buffer: list[tuple] = []
        self.unit_counts: dict = {}
        self.framework_errors: list[str] = []
        self.failed_units: list[tuple[str, str, str]] = []  # (domain, unit, error) of this run
        self.ensure_side_tables()

    @property
    def pg(self):
        """Alias of `conn` (the topics loader's name for the model connection)."""
        return self.conn

    # ---- setup -------------------------------------------------------------------------------------------------

    def ensure_side_tables(self):
        with self.problem_conn.cursor() as cur:
            cur.execute(SIDE_TABLES_SQL)

    def start_run(self):
        with self.problem_conn.cursor() as cur:
            opts = {k: v for k, v in self.options.__dict__.items() if k != "extra"}
            cur.execute(
                f"INSERT INTO {SIDE_SCHEMA}.run (domains, options) VALUES (%s, %s) RETURNING run_id",
                (",".join(self.options.domains), json.dumps(opts, default=str)),
            )
            self.run_id = cur.fetchone()[0]

    def finish_run(self, status: str):
        with self.problem_conn.cursor() as cur:
            cur.execute(
                f"UPDATE {SIDE_SCHEMA}.run SET finished_at = now(), status = %s WHERE run_id = %s",
                (status, self.run_id),
            )

    # ---- logging -----------------------------------------------------------------------------------------------

    def log(self, msg: str):
        stamp = time.strftime("%H:%M:%S")
        print(f"[{stamp}] [{self.domain or 'load'}] {msg}", file=self.out, flush=True)

    def stat(self, name: str, n: int = 1):
        self.stats.setdefault(self.domain, Counter())[name] += n

    # ---- problems ----------------------------------------------------------------------------------------------

    def problem(
        self, code: str, key: str | None = None, detail: Any = None, entity: str | None = None, severity: str = "error"
    ):
        """Record a problem. Buffered and written at the end of the unit (also when the unit fails)."""
        if severity not in SEVERITIES:
            raise FrameworkError(f"unknown severity {severity!r}")
        if detail is not None and not isinstance(detail, str):
            detail = json.dumps(detail, ensure_ascii=False, default=str)
        if detail is not None and len(detail) > 4000:
            detail = detail[:4000] + "...[truncated]"
        self._problem_buffer.append(
            (self.run_id, self.domain, self.unit, entity, None if key is None else str(key), code, severity, detail)
        )
        if len(self._problem_buffer) >= 5000:
            self.flush_problems()

    def flush_problems(self):
        if not self._problem_buffer:
            return
        with self.problem_conn.cursor() as cur:
            psycopg2.extras.execute_values(
                cur,
                f"INSERT INTO {SIDE_SCHEMA}.problem (run_id, domain, unit, entity, key, code, severity, detail) "
                "VALUES %s",
                self._problem_buffer,
                page_size=5000,
            )
        self._problem_buffer = []

    def note_failure(self, unit: str, error: str, entity: str | None = None):
        """A failure a loader handled itself (e.g. one work inside a unit that went on with the others): recorded
        as problem `unit_failed` and listed with the failed units, so the run cannot look successful."""
        self.problem(UNIT_FAILED, unit, error[-3500:], entity=entity)
        self.failed_units.append((self.domain, unit, error.strip().splitlines()[-1][:500] if error.strip() else ""))

    def clear_problems(self, unit: str):
        with self.problem_conn.cursor() as cur:
            cur.execute(f"DELETE FROM {SIDE_SCHEMA}.problem WHERE domain = %s AND unit = %s", (self.domain, unit))

    def check_known_fields(self, doc: dict, known: Iterable[str], entity: str, key: str) -> list[str]:
        """Closed-set check: every key of `doc` not in `known` (and not `_id`) is recorded as problem
        `unknown_field`. Returns the unknown keys."""
        known = set(known)
        unknown = [k for k in doc if k != "_id" and k not in known]
        for k in unknown:
            self.problem("unknown_field", key, {"field": k, "value": repr(doc[k])[:200]}, entity=entity)
        return unknown

    # ---- checkpoints and units ---------------------------------------------------------------------------------

    def done_units(self) -> set[str]:
        with self.problem_conn.cursor() as cur:
            cur.execute(
                f"SELECT unit FROM {SIDE_SCHEMA}.checkpoint WHERE domain = %s AND status = 'done'", (self.domain,)
            )
            return {r[0] for r in cur.fetchall()}

    def set_checkpoint(
        self, unit: str, status: str, rows: int | None = None, seconds: float | None = None, detail: str | None = None
    ):
        with self.problem_conn.cursor() as cur:
            cur.execute(
                f"""INSERT INTO {SIDE_SCHEMA}.checkpoint (domain, unit, status, rows, seconds, run_id, detail)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (domain, unit) DO UPDATE SET status = EXCLUDED.status, rows = EXCLUDED.rows,
                      seconds = EXCLUDED.seconds, run_id = EXCLUDED.run_id, detail = EXCLUDED.detail,
                      updated_at = now()""",
                (self.domain, unit, status, rows, seconds, self.run_id, detail),
            )

    def clear_checkpoints(self, domain: str):
        with self.problem_conn.cursor() as cur:
            cur.execute(f"DELETE FROM {SIDE_SCHEMA}.checkpoint WHERE domain = %s", (domain,))

    def run_units(
        self,
        units: Iterable[tuple[str, Any]],
        fn: Callable[[Context, str, Any], int | None],
        total: int | None = None,
        label: str = "units",
    ) -> Counter:
        """Run `fn(ctx, unit_key, payload)` once per unit, each in its own transaction.

        * `--resume`: units whose checkpoint is `done` are skipped.
        * A unit that raises is rolled back, its traceback recorded as problem `unit_failed`, its checkpoint set to
          `failed`, and the next unit runs.
        * `--validate-only`: deferred constraints are checked (`SET CONSTRAINTS ALL IMMEDIATE`) and the unit is
          rolled back; problems are kept.
        * The return value of `fn` is the number of rows written (for progress and checkpoints).
        """
        done = self.done_units() if self.options.resume else set()
        progress = Progress(self, total, label)
        result = Counter()
        for unit_key, payload in units:
            unit_key = str(unit_key)
            if unit_key in done:
                result["skipped_done"] += 1
                progress.tick(0, skipped=True)
                continue
            self.unit = unit_key
            self.clear_problems(unit_key)
            started = time.time()
            rows = 0
            self.unit_counts = {}  # a unit may record source counts here; kept as JSON in checkpoint.detail
            try:
                with self.conn.cursor() as cur:
                    cur.execute("SET CONSTRAINTS ALL DEFERRED")
                rows = fn(self, unit_key, payload) or 0
                self.ids.flush()
                if self.options.validate_only:
                    with self.conn.cursor() as cur:
                        cur.execute("SET CONSTRAINTS ALL IMMEDIATE")
                    self.conn.rollback()
                    self.ids.discard_pending()
                    status = "validated"
                else:
                    self.conn.commit()
                    status = "done"
                result[status] += 1
                self.flush_problems()
                detail = json.dumps(self.unit_counts) if self.unit_counts else None
                self.set_checkpoint(unit_key, status, rows, time.time() - started, detail)
            except Exception as exc:  # the catch-all per-unit handler
                try:
                    self.conn.rollback()
                except Exception:
                    self.conn = connect_text_model()
                    self.ids.conn = self.conn
                self.ids.discard_pending()
                tb = traceback.format_exc()
                first_line = str(exc).strip().splitlines()[0] if str(exc).strip() else ""
                error = f"{type(exc).__name__}: {first_line}"
                self.problem(UNIT_FAILED, unit_key, tb[-3500:], entity=label)
                self.flush_problems()
                self.set_checkpoint(unit_key, "failed", 0, time.time() - started, f"{type(exc).__name__}: {exc}"[:500])
                self.failed_units.append((self.domain, unit_key, error[:500]))
                result["failed"] += 1
                self.log(f"FAILED UNIT {unit_key}: {error[:300]} (its rows were not written; problem {UNIT_FAILED})")
                rows = 0
            finally:
                self.unit = "*"
            progress.tick(rows)
        progress.finish()
        return result

    # ---- helpers -----------------------------------------------------------------------------------------------

    def copy(self, table: str, columns: list[str], rows: Iterable[tuple]) -> int:
        with self.conn.cursor() as cur:
            n = copy_rows(cur, table, columns, rows, self.options.batch_size)
        self.stat(f"rows:{table}", n)
        return n

    def execute(self, sql: str, params=None):
        with self.conn.cursor() as cur:
            cur.execute(sql, params)
            if cur.description:
                return cur.fetchall()
            return None

    def execute_values(self, sql: str, rows: list[tuple], template: str | None = None) -> int:
        if not rows:
            return 0
        with self.conn.cursor() as cur:
            psycopg2.extras.execute_values(cur, sql, rows, template=template, page_size=5000)
        return len(rows)

    def reset_sequences(self, tables: Iterable[str]):
        """Move each identity sequence to at least max(id) (ids are drawn from the sequences, so this is a safety
        net for explicit ids written by other means)."""
        with self.conn.cursor() as cur:
            for table in tables:
                column = ID_COLUMNS.get(table, f"{table}_id")
                cur.execute("SELECT pg_get_serial_sequence(%s, %s)", (table, column))
                seq = cur.fetchone()[0]
                if not seq:
                    continue
                cur.execute(
                    f"SELECT setval(%s, GREATEST((SELECT COALESCE(max({column}), 0) FROM {table}), "
                    f"(SELECT last_value FROM {seq}), 1))",
                    (seq,),
                )
        self.conn.commit()

    def table_count(self, table: str, where: str = "", params=None) -> int:
        with self.conn.cursor() as cur:
            cur.execute(f"SELECT count(*) FROM {table} {where}", params)
            n = cur.fetchone()[0]
        self.conn.rollback()
        return n

    def close(self):
        self.flush_problems()
        for c in (self.conn, self.problem_conn):
            try:
                c.close()
            except Exception:
                pass


class Progress:
    """Periodic progress lines (units done / total, rows, rate) for pod logs."""

    def __init__(self, ctx: Context, total: int | None, label: str):
        self.ctx, self.total, self.label = ctx, total, label
        self.done = 0
        self.rows = 0
        self.started = self.last = time.time()

    def tick(self, rows: int, skipped: bool = False):
        self.done += 1
        self.rows += rows
        now = time.time()
        if now - self.last >= self.ctx.options.log_every:
            self.last = now
            self._line()

    def _line(self, final: bool = False):
        elapsed = max(time.time() - self.started, 1e-6)
        total = f"/{self.total}" if self.total is not None else ""
        eta = ""
        if self.total and self.done and not final:
            eta = f", eta {((self.total - self.done) * elapsed / self.done) / 60:.1f} min"
        self.ctx.log(
            f"{'done: ' if final else ''}{self.done}{total} {self.label}, {self.rows:,} rows, "
            f"{self.rows / elapsed:,.0f} rows/s, {elapsed / 60:.1f} min{eta}"
        )

    def finish(self):
        self._line(final=True)


def chunked(seq: list, n: int):
    for i in range(0, len(seq), n):
        yield seq[i : i + n]
