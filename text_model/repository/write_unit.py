"""The unit of work of a write to the text model on Postgres (step 4, writes; complete-model.md Decided 58).

Every logical write (an `Index` save or delete, a `Version` save or delete, a `TextChunk` save, a `VersionState`
save, a history record, a schema helper) runs inside one `write_unit()`: one transaction on one connection, holding
the rows it writes and every derived row it must keep right (the work's stored version state, the availability table's
rows for the works it touched, alternative-structure ranges, the stored rendering
`chunk_edition_html`, citation targets, ordinals). Nested `write_unit()` calls join the outermost one, so a schema helper that saves
an index and then moves text is still one transaction.

While a unit is open on a thread, the read face of the text model (`library_docs._connection()`, which every
repository reader and the address resolver use) reads through the unit's connection, so whatever the write path reads
back (the library rebuilding an index document, the resolver parsing an alternative-structure ref) sees the rows the
unit has written and not yet committed.

Locks (the concurrency design, schema-reference.md section 9 "Write path"):

* `lock_work(work_id)`: `SELECT ... FROM work ... FOR UPDATE`, taken before any row of a work's structure, placements,
  chunk-editions or editions is written. Two writers of the same work are serialised for the whole unit, so
  ordinals, placements (no unique key on `(node_id, address_numbers)`), chunk creation at an address and the
  history chain cannot interleave.
* `lock_name(kind, name)`: a transaction-scoped advisory lock on a name that has no row yet (a new work's title,
  an edition key), so two creators of the same name are serialised; the unique keys (`edition.edition_key`,
  `work.title`, `id_map (entity, key)`) are the last line.
* anchors keep the loader's advisory lock (`refs.AnchorWriter`), shared with every anchor writer.

Problems found while writing (a string kept as raw HTML, content the schema does not name, stale char offsets) are
recorded in `text_model_migration.problem` with domain `write`, after the unit commits (a rolled-back unit leaves no
record), on a separate autocommit connection.
"""

from __future__ import annotations

import contextlib
import json
import threading
import time

import psycopg2
import psycopg2.extras
import structlog

logger = structlog.get_logger(__name__)

_local = threading.local()

PROBLEM_DOMAIN = "write"
# (label, seconds writing, seconds of derived data, seconds committing, stats) of the last units of this process
TIMINGS: list = []


class WriteUnit:
    """One open transaction of the write path and what has to happen before and after its commit."""

    def __init__(self, conn):
        self.conn = conn
        self.problems: list[tuple] = []
        self.before_commit: list = []  # callables run once, in order, before the commit (derived data)
        self.after_commit: list = []  # callables run after a successful commit (cache clearing)
        self.on_rollback: list = []  # callables run after a rollback (in-process caches restored)
        self.touched_works: dict[int, str] = {}  # work_id -> title: works whose derived state must be rebuilt
        self.view_dirty = False  # text_availability_node must be refreshed (text, placements, editions changed)
        self.locked_works: set[int] = set()
        self.label = ""
        self.stats: dict[str, int] = {}

    # ---- SQL ------------------------------------------------------------------------------------------------------

    def execute(self, sql, params=None):
        with self.conn.cursor() as cur:
            cur.execute(sql, params)
            if cur.description:
                return cur.fetchall()
            return None

    def execute_values(self, sql, rows, template=None, fetch=False):
        if not rows:
            return [] if fetch else 0
        with self.conn.cursor() as cur:
            out = psycopg2.extras.execute_values(cur, sql, rows, template=template, page_size=5000, fetch=fetch)
        return out if fetch else len(rows)

    def copy(self, table, columns, rows) -> int:
        from text_model.migration.base import copy_rows

        rows = list(rows)
        if not rows:
            return 0
        with self.conn.cursor() as cur:
            return copy_rows(cur, table, columns, rows)

    def stat(self, name, n=1):
        self.stats[name] = self.stats.get(name, 0) + n

    # ---- locks ----------------------------------------------------------------------------------------------------

    def lock_work(self, work_id):
        if work_id is None or work_id in self.locked_works:
            return
        self.execute("SELECT 1 FROM work WHERE work_id = %s FOR UPDATE", (work_id,))
        self.locked_works.add(work_id)

    def lock_name(self, kind, name):
        self.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"text_model_write:{kind}:{name}",))

    # ---- derived data and problems --------------------------------------------------------------------------------

    def touch_work(self, work_id, title, view=True):
        """The work's derived state (work_availability_state) must be rebuilt before the commit; `view`: its
        placements or chunk-editions changed, so text_availability_node is stale too."""
        if work_id is not None:
            self.touched_works[work_id] = title
        self.view_dirty = self.view_dirty or view

    def problem(self, code, key=None, detail=None, entity=None, severity="warning", unit=None):
        if detail is not None and not isinstance(detail, str):
            detail = json.dumps(detail, ensure_ascii=False, default=str)
        if detail is not None and len(detail) > 4000:
            detail = detail[:4000] + "...[truncated]"
        self.problems.append((PROBLEM_DOMAIN, unit or self.label or "*", entity, None if key is None else str(key),
                              code, severity, detail))  # fmt: skip


_DATABASE = {}


def _database_settings():
    """The text model's DATABASES entry as it was when this module was first imported (at the library's boot, by the
    read face): pytest-django later renames the entry's NAME in place for database tests."""
    if not _DATABASE:
        from django.conf import settings

        from text_model.db_settings import TEXT_MODEL_DB_ALIAS

        _DATABASE.update(settings.DATABASES[TEXT_MODEL_DB_ALIAS])
    return _DATABASE


def connect():
    """A new psycopg2 connection to the text model database as DATABASES names it, like the read face's
    (`library_docs._connection`): never a test copy (pytest-django renames Django's connection for the alias inside
    database tests, and the write path must write the database the face reads)."""
    db = _database_settings()
    params = {
        "dbname": db["NAME"],
        "user": db.get("USER") or None,
        "password": db.get("PASSWORD") or None,
        "host": db.get("HOST") or None,
        "port": db.get("PORT") or None,
        "application_name": "sefaria-text-model-writer",
    }
    return psycopg2.connect(**{k: v for k, v in params.items() if v is not None})


def _writer_connection():
    """A read-write connection of this thread for the write path (reused between units; never autocommit)."""
    conn = getattr(_local, "writer", None)
    if conn is None or conn.closed:
        from text_model.repository.library_docs import FACE_SESSION_OPTIONS

        conn = connect()
        with conn.cursor() as cur:
            for opt in FACE_SESSION_OPTIONS.split("-c "):
                opt = opt.strip()
                if opt:
                    name, value = opt.split("=", 1)
                    cur.execute(f"SET {name} = %s", (value,))
        conn.commit()
        _local.writer = conn
    return conn


def current() -> WriteUnit | None:
    """The unit open on this thread, or None."""
    stack = getattr(_local, "stack", None)
    return stack[0] if stack else None


def face_connection_override():
    """The connection the read face must use on this thread (the open unit's), or None."""
    unit = current()
    return unit.conn if unit is not None else None


def _write_problems(problems):
    if not problems:
        return
    conn = getattr(_local, "problem_conn", None)
    if conn is None or conn.closed:
        conn = connect()
        conn.autocommit = True
        _local.problem_conn = conn
    with conn.cursor() as cur:
        psycopg2.extras.execute_values(
            cur,
            "INSERT INTO text_model_migration.problem (domain, unit, entity, key, code, severity, detail) VALUES %s",
            problems,
        )


def clear_repository_caches():
    """Per-process caches of the repository that hold structure (layouts, node rows), and what the active
    `shared_lookups` has read: dropped after any write that may have changed them, and after a rollback."""
    from text_model.repository import addresses, links, text_content

    text_content.clear_layouts()
    addresses.clear_node_rows()
    addresses.clear_shared_lookups()
    links.clear_type_slugs()


@contextlib.contextmanager
def write_unit(label: str = ""):
    """Open (or join) the unit of work of this thread. The outermost exit runs the derived-data steps, commits, then
    records the problems and clears the caches; an exception rolls everything back."""
    stack = getattr(_local, "stack", None)
    if stack:
        stack.append(stack[0])
        try:
            yield stack[0]
        finally:
            stack.pop()
        return
    conn = _writer_connection()
    unit = WriteUnit(conn)
    unit.label = label
    _local.stack = [unit]
    started = time.perf_counter()
    try:
        unit.execute("SET CONSTRAINTS ALL DEFERRED")
        yield unit
        written = time.perf_counter()
        _finish(unit)
        derived = time.perf_counter()
        unit.execute("SET CONSTRAINTS ALL IMMEDIATE")
        conn.commit()
        TIMINGS.append((label, written - started, derived - written, time.perf_counter() - derived, dict(unit.stats)))
        del TIMINGS[:-200]
    except BaseException:
        try:
            conn.rollback()
        except Exception:  # noqa: BLE001 -- a broken connection is replaced on the next unit
            _local.writer = None
        _local.stack = []
        clear_repository_caches()
        for fn in unit.on_rollback:
            try:
                fn()
            except Exception:  # noqa: BLE001 -- restoring caches must not hide the original error
                logger.exception("write_unit: on_rollback step failed")
        raise
    finally:
        _local.stack = []
    clear_repository_caches()
    try:
        _write_problems(unit.problems)
    except Exception:  # noqa: BLE001 -- the write is committed; a lost problem row is logged, never raised
        logger.exception("write_unit: could not record problems", count=len(unit.problems))
    for fn in unit.after_commit:
        fn()


def _finish(unit: WriteUnit):
    """Before the commit: the steps the writes registered, then the derived availability of every touched work."""
    done = 0
    while done < len(unit.before_commit):
        unit.before_commit[done]()
        done += 1
    if unit.touched_works:
        from text_model.repository import write_derived

        write_derived.refresh_availability(unit)
