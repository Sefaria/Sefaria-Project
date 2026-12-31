"""The loader framework against the real text_model database: per-unit transactions, the catch-all handler,
checkpoints and --resume, --validate-only, COPY round trip, the read-only Mongo wrapper and the
--sample/--drop-after-batch sampler. Uses temporary tables and its own domain name; leaves nothing behind."""

import psycopg2
import pytest

from text_model.migration.base import (
    SIDE_SCHEMA,
    Context,
    FrameworkError,
    Json,
    Options,
    Range,
    ReadOnlyMongo,
    copy_rows,
    failure_banner,
)
from text_model.tests.conftest import _connect

DOMAIN = "framework_unit_test"


class _FakeCollection:
    name = "c"

    def find(self, *a, **k):
        return []

    def insert_one(self, *a, **k):  # pragma: no cover - must never be reached
        raise AssertionError("write reached Mongo")


@pytest.fixture
def ctx(applied_migrations):
    try:
        conn, pconn = _connect(), _connect()
    except psycopg2.OperationalError as error:  # pragma: no cover
        pytest.skip(str(error))
    c = Context(Options(log_every=3600), mongo={"c": _FakeCollection()}, conn=conn, problem_conn=pconn)
    c.domain = DOMAIN
    with conn.cursor() as cur:
        cur.execute("CREATE TEMP TABLE fw_t (k integer PRIMARY KEY, v text) ON COMMIT PRESERVE ROWS")
    conn.commit()
    yield c
    with pconn.cursor() as cur:
        for t in ("problem", "checkpoint", "sample_state"):
            cur.execute(f"DELETE FROM {SIDE_SCHEMA}.{t} WHERE domain = %s", (DOMAIN,))
    c.close()


def _rows(ctx):
    with ctx.conn.cursor() as cur:
        cur.execute("SELECT k FROM fw_t ORDER BY k")
        out = [r[0] for r in cur.fetchall()]
    ctx.conn.rollback()
    return out


def _unit(ctx, key, payload):
    if payload == "boom":
        with ctx.conn.cursor() as cur:
            cur.execute("INSERT INTO fw_t VALUES (99, 'half-written')")
        raise ValueError("bad data")
    return ctx.copy("fw_t", ["k", "v"], [(payload, "a\tb\nc")])


def test_units_failure_resume_and_validate_only(ctx):
    res = ctx.run_units([("u1", 1), ("u2", "boom"), ("u3", 3)], _unit, total=3)
    assert res["done"] == 2 and res["failed"] == 1
    assert _rows(ctx) == [1, 3]  # the failed unit was rolled back, the next one ran
    with ctx.problem_conn.cursor() as cur:
        cur.execute(f"SELECT unit, code FROM {SIDE_SCHEMA}.problem WHERE domain = %s", (DOMAIN,))
        assert cur.fetchall() == [("u2", "unit_failed")]
        cur.execute(f"SELECT unit, status FROM {SIDE_SCHEMA}.checkpoint WHERE domain = %s ORDER BY unit", (DOMAIN,))
        assert cur.fetchall() == [("u1", "done"), ("u2", "failed"), ("u3", "done")]
    # --resume: done units are skipped, the failed one is retried
    ctx.options.resume = True
    res = ctx.run_units([("u1", 1), ("u2", 2), ("u3", 3)], _unit, total=3)
    assert res["skipped_done"] == 2 and res["done"] == 1
    assert _rows(ctx) == [1, 2, 3]
    # --validate-only: transforms and checks run, nothing is kept
    ctx.options.resume, ctx.options.validate_only = False, True
    res = ctx.run_units([("u4", 4)], _unit, total=1)
    assert res["validated"] == 1 and _rows(ctx) == [1, 2, 3]
    with ctx.conn.cursor() as cur:
        cur.execute("SELECT v FROM fw_t WHERE k = 1")
        assert cur.fetchone()[0] == "a\tb\nc"
    ctx.conn.rollback()


def _boom_unit(ctx, key, payload):
    if payload == "integrity":
        with ctx.conn.cursor() as cur:
            cur.execute("INSERT INTO fw_t VALUES (1, 'a'), (1, 'b')")  # unique violation
    raise psycopg2.errors.AmbiguousColumn('column reference "dh_close" is ambiguous')


def test_failed_unit_is_collected_with_one_distinct_code(ctx):
    """Every kind of exception (SQL error, constraint violation) is the same `unit_failed` problem and is collected
    in ctx.failed_units; units that ran fine are not."""
    res = ctx.run_units([("ok", 1), ("dh_pairs", "sql"), ("dup", "integrity"), ("last", 5)], _unit_or_boom, total=4)
    assert res["failed"] == 2 and res["done"] == 2
    assert [(d, u) for d, u, _ in ctx.failed_units] == [(DOMAIN, "dh_pairs"), (DOMAIN, "dup")]
    assert "ambiguous" in ctx.failed_units[0][2]
    with ctx.problem_conn.cursor() as cur:
        cur.execute(
            f"SELECT unit, code, severity FROM {SIDE_SCHEMA}.problem WHERE domain = %s ORDER BY unit", (DOMAIN,)
        )
        assert cur.fetchall() == [("dh_pairs", "unit_failed", "error"), ("dup", "unit_failed", "error")]
    # a successful retry of a failed unit leaves no failed checkpoint
    ctx.failed_units.clear()
    ctx.options.resume = True
    ctx.run_units([("dh_pairs", 7)], _unit_or_boom)
    assert ctx.failed_units == []
    with ctx.problem_conn.cursor() as cur:
        cur.execute(f"SELECT status FROM {SIDE_SCHEMA}.checkpoint WHERE domain = %s AND unit = 'dh_pairs'", (DOMAIN,))
        assert cur.fetchone() == ("done",)


def _unit_or_boom(ctx, key, payload):
    return _boom_unit(ctx, key, payload) if payload in ("sql", "integrity") else _unit(ctx, key, payload)


def test_note_failure_counts_as_a_failed_unit(ctx):
    ctx.unit = "work_texts"
    ctx.note_failure("work_transform:Genesis", "Traceback ...\nValueError: bad schema")
    assert ctx.failed_units == [(DOMAIN, "work_transform:Genesis", "ValueError: bad schema")]
    ctx.flush_problems()
    with ctx.problem_conn.cursor() as cur:
        cur.execute(f"SELECT code FROM {SIDE_SCHEMA}.problem WHERE domain = %s", (DOMAIN,))
        assert cur.fetchall() == [("unit_failed",)]


def test_failure_banner_lists_failed_units():
    assert failure_banner([]) == []
    text = "\n".join(failure_banner([("texts", "dh_pairs", "AmbiguousColumn: ambiguous")]))
    assert "1 UNIT(S) FAILED" in text and "[texts] dh_pairs: AmbiguousColumn" in text and "--resume" in text


def test_report_says_failed_units_at_the_top(ctx, tmp_path):
    import types

    from text_model.migration.report import write_report

    ctx.run_units([("dh_pairs", "sql")], _unit_or_boom)
    ctx.options.report_dir = str(tmp_path)
    path = write_report(ctx, DOMAIN, types.SimpleNamespace())
    lines = open(path, encoding="utf-8").read().splitlines()
    top = "\n".join(lines[:8])
    assert "FAILED UNITS: 1" in top and "INCOMPLETE" in top and "`dh_pairs` (this run)" in top
    # a clean domain has no banner
    ctx.failed_units.clear()
    ctx.clear_checkpoints(DOMAIN)
    path = write_report(ctx, DOMAIN, types.SimpleNamespace())
    assert "FAILED UNITS" not in open(path, encoding="utf-8").read()


@pytest.mark.parametrize("fail", [True, False])
def test_command_exits_non_zero_when_a_unit_failed(ctx, monkeypatch, capsys, fail):
    """load_text_model keeps running the other units, lists the failure and exits 3; a clean run exits 0."""
    from django.core.management import call_command

    from text_model.management.commands import load_text_model as command

    def fake_run_domains(c):
        c.domain = DOMAIN
        c.run_units([("good", 1), ("dh_pairs", "sql" if fail else 2), ("after", 3)], _unit_or_boom, total=3)
        return {}

    monkeypatch.setattr(command, "Context", lambda options, out=None: ctx)
    monkeypatch.setattr(command, "run_domains", fake_run_domains)
    monkeypatch.setattr(ctx, "close", lambda: None)  # the fixture closes it
    monkeypatch.setattr(ctx, "start_run", lambda: setattr(ctx, "run_id", None))
    monkeypatch.setattr(ctx, "finish_run", lambda status: None)
    argv = ["--domain", "works", "--report-dir", "-"]
    if fail:
        with pytest.raises(SystemExit) as excinfo:
            call_command("load_text_model", *argv)
        assert excinfo.value.code == 3
        assert "1 UNIT(S) FAILED" in capsys.readouterr().err
        assert _rows(ctx) == [1, 3]  # the units around the failure still ran
    else:
        call_command("load_text_model", *argv)


def test_copy_round_trip_of_awkward_values(ctx):
    with ctx.conn.cursor() as cur:
        cur.execute("CREATE TEMP TABLE fw_c (t text, a text[], i integer[], j jsonb, r int8range, b boolean)")
        values = (
            'x\\y\t"z"\r\n',
            ['q"uote', "back\\slash", None, "tab\there"],
            [1, 2],
            Json(["א", {"k": "\n"}]),
            Range(5, 9),
            False,
        )
        copy_rows(cur, "fw_c", ["t", "a", "i", "j", "r", "b"], [values])
        cur.execute("SELECT t, a, i, j, lower(r), upper(r), b FROM fw_c")
        t, a, i, j, lo, hi, b = cur.fetchone()
    ctx.conn.rollback()
    assert t == values[0] and a == values[1] and i == [1, 2] and j == ["א", {"k": "\n"}]
    assert (lo, hi) == (5, 10) and b is False


def test_sampler_keeps_n_and_counts_everything(ctx):
    ctx.options.sample = 5
    ctx.sampler.sample, ctx.sampler.drop = 5, True

    def delete(cur, keys):
        cur.execute("DELETE FROM fw_t WHERE k = ANY(%s)", (keys,))

    def batch_unit(c, key, keys):
        c.copy("fw_t", ["k", "v"], [(k, None) for k in keys])
        with c.conn.cursor() as cur:
            c.sampler.verify_and_trim(cur, "stream", keys, delete)
        return len(keys)

    ctx.run_units([("b1", [10, 11, 12, 13]), ("b2", [14, 15, 16, 17]), ("b3", [18, 19])], batch_unit)
    assert _rows(ctx) == [10, 11, 12, 13, 14]
    with ctx.problem_conn.cursor() as cur:
        cur.execute(f"SELECT seen, kept, dropped FROM {SIDE_SCHEMA}.sample_state WHERE domain = %s", (DOMAIN,))
        assert cur.fetchone() == (10, 5, 5)


def test_mongo_is_read_only():
    m = ReadOnlyMongo({"c": _FakeCollection()})
    assert m["c"].find() == []
    with pytest.raises(FrameworkError):
        m["c"].insert_one({})
    with pytest.raises(FrameworkError):
        m["c"].aggregate([{"$out": "x"}])


def test_loaders_leave_unreleased_records_out():
    """Postgres has no `unreleased` flag: a loaded unreleased record would be public."""
    import mongomock

    db = mongomock.MongoClient().db
    for name in ("texts", "topics"):
        db[name].insert_many([{"title": "A"}, {"title": "B", "unreleased": True}])
    m = ReadOnlyMongo(db)
    assert [d["title"] for d in m.texts.find()] == ["A"]
    assert [d["title"] for d in m["texts"].find({"title": {"$in": ["A", "B"]}}, {"title": 1})] == ["A"]
    assert m.texts.find_one({"title": "B"}) is None
    assert m.texts.count_documents({}) == m.texts.estimated_document_count() == 1
    assert m.texts.distinct("title") == ["A"]
    assert [d["title"] for d in m.texts.aggregate([{"$project": {"title": 1}}])] == ["A"]
    assert m.topics.count_documents({}) == 2  # a collection without the flag is read as it is
