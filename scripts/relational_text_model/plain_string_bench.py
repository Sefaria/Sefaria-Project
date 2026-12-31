"""Benchmark: text reads on MongoDB, on Postgres with strings rendered from their pieces, and on Postgres with the
MongoDB strings stored whole (`chunk_edition_html`, experiment; docs/text-data-model/reports/
plain_string_read_experiment.md).

One process per mode (the library is built from the store the mode reads at import time):

    ./venv/bin/python scripts/relational_text_model/plain_string_bench.py run --mode mongo    --out m.json
    ./venv/bin/python scripts/relational_text_model/plain_string_bench.py run --mode pg       --out p.json
    ./venv/bin/python scripts/relational_text_model/plain_string_bench.py run --mode pg_plain --out q.json
    ./venv/bin/python scripts/relational_text_model/plain_string_bench.py report m.json p.json q.json [...]

Per case: the first call in the process ("cold": process caches empty, database caches not flushed), then `--runs`
warm calls (median, min, max), the statements / rows / database time of one warm call, a hash of the result (to
check that the modes return the same thing), and, in the Postgres modes, a cProfile run split into database,
rendering, piece assembly, array assembly and everything else.

Levels: `repo` (the store alone: pymongo with the projection a Version load uses; the repository functions of
text_model on Postgres), `chunk` (TextChunk(...).text), `api` (Django test client, full middleware stack).
"""

import argparse
import cProfile
import hashlib
import json
import os
import pstats
import statistics
import sys
import time

MODES = {
    # the stored strings are now the stored rendering, read by default (TEXT_RENDERED_CACHE, Decided 65): `pg` turns
    # it off (every string rendered from its pieces), `pg_plain` leaves it on
    "mongo": {"TEXT_STORAGE_BACKEND": "mongo", "TEXT_RENDERED_CACHE": "1"},
    "pg": {"TEXT_STORAGE_BACKEND": "postgres", "TEXT_RENDERED_CACHE": "0"},
    "pg_plain": {"TEXT_STORAGE_BACKEND": "postgres", "TEXT_RENDERED_CACHE": "1"},
}

# name, tref, direction, version title (None: every version of that direction, merged)
CHUNK_CASES = [
    ("verse", "Genesis 1:1", "rtl", "Miqra according to the Masorah"),
    ("chapter, primary", "Genesis 1", "rtl", "Miqra according to the Masorah"),
    ("chapter, merged (12 rtl versions)", "Genesis 1", "rtl", None),
    ("Berakhot 2a", "Berakhot 2a", "rtl", "William Davidson Edition - Vocalized Aramaic"),
    (
        "Rashi on Genesis 1",
        "Rashi on Genesis 1",
        "rtl",
        "Pentateuch with Rashi's commentary by M. Rosenbaum and A.M. Silbermann, 1929-1934",
    ),
    ("Mishnah Berurah 1", "Mishnah Berurah 1", "rtl", "Wikitext"),
    ("Zohar section", "Zohar, Lech Lecha 1", "rtl", "Vocalized Zohar, Israel 2013"),
    ("whole Genesis", "Genesis", "rtl", "Miqra according to the Masorah"),
    ("whole Berakhot, one edition", "Berakhot", "ltr", "William Davidson Edition - English"),
]

RN = "version=primary&version=translation&fill_in_missing_segments=1&return_format=wrap_all_entities"
API_CASES = [
    ("v1 Genesis.1 (Mobile)", "/api/texts/Genesis.1?context=1&commentary=0&stripItags=1"),
    ("v3 Genesis.1 (Reader Next)", f"/api/v3/texts/Genesis.1?{RN}"),
    ("v3 Rashi_on_Genesis.1 (Reader Next)", f"/api/v3/texts/Rashi_on_Genesis.1?{RN}"),
    ("v3 Berakhot.2a (Mobile)", "/api/v3/texts/Berakhot.2a?version=translation&return_format=strip_only_footnotes"),
]
WARMUP_CHUNK = ("Exodus 3", "rtl", "Miqra according to the Masorah")
WARMUP_API = f"/api/v3/texts/Exodus.3?{RN}"

# Round 1 of the read-performance work (reports/read_performance_round1.md): availability, navigation, version list
# and links.
STATE_CASES = ["Genesis", "Berakhot", "Rashi on Genesis", "Mishnah Berurah"]
NAV_CASES = [  # (name, tref, with a VersionState passed as the v3 adapter does)
    ("next+prev Genesis 1", "Genesis 1", False),
    ("next+prev Genesis 1, one VersionState", "Genesis 1", True),
    ("next+prev Berakhot 2a, one VersionState", "Berakhot 2a", True),
]
EXTRA_API_CASES = [("versions Genesis", "/api/texts/versions/Genesis")]
LINK_REFS = ["Genesis 1:1", "Genesis 1", "Berakhot 2a", "Genesis"]
LINK_TEXT_REFS = ["Genesis 1:1", "Berakhot 2a", "Genesis 1"]  # /api/links with_text=1
SLOW_LINK_CASES = {"Genesis"}  # whole-book link reads: fewer warm runs (--slow-runs)


# ---------------------------------------------------------------------------------------------------------------------
# meters
# ---------------------------------------------------------------------------------------------------------------------


class Meter:
    def __init__(self):
        self.reset()

    def reset(self):
        self.pg_s = self.mongo_s = 0.0
        self.pg_n = self.pg_rows = self.mongo_n = self.mongo_docs = 0

    def snapshot(self):
        return {
            "pg_ms": self.pg_s * 1000,
            "pg_statements": self.pg_n,
            "pg_rows": self.pg_rows,
            "mongo_ms": self.mongo_s * 1000,
            "mongo_commands": self.mongo_n,
            "mongo_docs": self.mongo_docs,
        }


METER = Meter()


def install_mongo_listener():
    """Before the client exists (sefaria.system.database creates it on import)."""
    from pymongo import monitoring

    class Listener(monitoring.CommandListener):
        def started(self, event):
            pass

        def succeeded(self, event):
            METER.mongo_s += event.duration_micros / 1e6
            METER.mongo_n += 1
            cursor = event.reply.get("cursor") if hasattr(event.reply, "get") else None
            if cursor:
                METER.mongo_docs += len(cursor.get("firstBatch") or cursor.get("nextBatch") or [])

        def failed(self, event):
            METER.mongo_s += event.duration_micros / 1e6
            METER.mongo_n += 1

    monitoring.register(Listener())


def install_pg_meters():
    from django.db import connections

    from text_model.repository import library_docs

    original = library_docs.Reader.fetch

    def fetch(self, sql, params=()):
        t = time.perf_counter()
        rows = original(self, sql, params)
        METER.pg_s += time.perf_counter() - t
        METER.pg_n += 1
        METER.pg_rows += len(rows)
        return rows

    library_docs.Reader.fetch = fetch

    from text_model.repository import addresses

    original_resolver = addresses.AddressResolver._fetch

    def resolver_fetch(self, sql, params):
        t = time.perf_counter()
        rows = original_resolver(self, sql, params)
        METER.pg_s += time.perf_counter() - t
        METER.pg_n += 1
        METER.pg_rows += len(rows)
        return rows

    addresses.AddressResolver._fetch = resolver_fetch

    def wrapper(execute, sql, params, many, context):
        t = time.perf_counter()
        try:
            return execute(sql, params, many, context)
        finally:
            METER.pg_s += time.perf_counter() - t
            METER.pg_n += 1
            rc = getattr(context["cursor"].cursor, "rowcount", 0)
            METER.pg_rows += max(rc or 0, 0)

    for alias in connections:
        connections[alias].execute_wrappers.append(wrapper)


# ---------------------------------------------------------------------------------------------------------------------
# profile breakdown
# ---------------------------------------------------------------------------------------------------------------------


def _ct(stats, file_suffix, func, callers_from=None):
    total = 0.0
    for (file, _line, name), (_cc, _nc, _tt, ct, callers) in stats.stats.items():
        if name != func or not file.endswith(file_suffix):
            continue
        if callers_from is None:
            total += ct
        else:
            for (cfile, _cl, cname), edge in callers.items():
                if (cfile.endswith(callers_from[0])) and cname in callers_from[1]:
                    total += edge[3]
    return total


def breakdown(fn):
    """Profile one call: {category: ms} (profiled times, inflated by the profiler)."""
    METER.reset()
    prof = cProfile.Profile()
    t = time.perf_counter()
    prof.enable()
    fn()
    prof.disable()
    total = time.perf_counter() - t
    meter = METER.snapshot()
    st = pstats.Stats(prof)
    me = os.path.basename(__file__)
    fetch_all = _ct(st, me, "fetch")
    fetch_in_pieces = _ct(st, me, "fetch", ("text_content.py", {"load_parsed", "_batched"}))
    render = _ct(st, "markup/renderer.py", "render")
    load_parsed = _ct(st, "text_content.py", "load_parsed")
    render_cells = _ct(st, "text_content.py", "render_cells")
    pieces = (load_parsed - fetch_in_pieces) + max(render_cells - load_parsed - render, 0)
    arrays = (
        _ct(st, "text_content.py", "build_jagged")
        + _ct(st, "text_content.py", "raw_indices")
        + _ct(st, "text_plain.py", "_group")
    )
    dj = meter["pg_ms"] / 1000 - fetch_all  # statements run outside the text model Reader (Django connections)
    mongo = meter["mongo_ms"] / 1000
    out = {
        "total": total,
        "pg_sql": fetch_all + max(dj, 0),
        "mongo": mongo,
        "render": render,
        "pieces_assembly": pieces,
        "array_assembly": arrays,
    }
    out["rest"] = total - sum(v for k, v in out.items() if k != "total")
    return {k: v * 1000 for k, v in out.items()}


# ---------------------------------------------------------------------------------------------------------------------
# cases
# ---------------------------------------------------------------------------------------------------------------------


def _plain(value):
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


def digest(value) -> str:
    text = json.dumps(_plain(value), ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.md5(text.encode()).hexdigest()[:12]


def chunk_case(tref, direction, vtitle):
    from sefaria.model import Ref
    from sefaria.model.text import TextChunk

    def run():
        oref = Ref(tref)
        if vtitle is None:
            return TextChunk(oref, direction=direction, merge_versions=True).text
        return TextChunk(oref, direction=direction, vtitle=vtitle).text

    return run


def api_case(client, url):
    def run():
        resp = client.get(url)
        if resp.status_code != 200:
            raise RuntimeError(f"{url}: {resp.status_code} {resp.content[:200]!r}")
        body = json.loads(resp.content)
        return body

    return run


def state_case(title):
    from sefaria.model.version_state import VersionState

    def run():
        vs = VersionState(title)
        return {"content": vs.content, "first": getattr(vs, "first_section_ref", None)}

    return run


def nav_case(tref, with_state):
    """next and previous section of a ref, from a fresh Ref object (the Ref cache keeps `_next` / `_prev`)."""
    from sefaria.model import Ref
    from sefaria.model.version_state import StateNode

    def run():
        oref = Ref(tref)
        oref._next = oref._prev = None
        vstate = StateNode(oref.index.title).versionState if with_state else None
        nxt, prev = oref.next_section_ref(vstate=vstate), oref.prev_section_ref(vstate=vstate)
        oref._next = oref._prev = None
        return [nxt.normal() if nxt else None, prev.normal() if prev else None]

    return run


def linkset_case(tref):
    from sefaria.model import LinkSet, Ref

    def run():
        return sorted((tuple(link.refs), getattr(link, "type", ""), link.generated_by) for link in LinkSet(Ref(tref)))

    return run


def link_api_cases():
    """(name, url) of the link endpoints measured for every ref of LINK_REFS."""
    out = []
    for tref in LINK_REFS:
        url_ref = tref.replace(" ", "_")
        out.append((f"/api/links {tref}", f"/api/links/{url_ref}?with_text=0&with_sheet_links=1"))
        out.append((f"/api/related {tref}", f"/api/related/{url_ref}"))
        out.append((f"/api/link-summary {tref}", f"/api/link-summary/{url_ref}"))
    for tref in LINK_TEXT_REFS:
        out.append((f"/api/links {tref} with_text=1", f"/api/links/{tref.replace(' ', '_')}?with_text=1"))
    return out


def _target(tref, direction, vtitle):
    """What the repository functions need for a case, computed once, outside the timings (Postgres)."""
    from sefaria.model import Ref
    from text_model.repository import library_docs, text_content

    reader = library_docs.Reader()
    oref = Ref(tref)
    if not oref.is_book_level() and not hasattr(oref.index_node, "depth"):
        oref = oref.default_child_ref()
    title = oref.index.title
    (work_id,) = reader.fetch("SELECT work_id FROM work WHERE title = %s", (title,))[0]
    where = "AND e.title = %s" if vtitle else ""
    params = (work_id, direction, vtitle) if vtitle else (work_id, direction)
    editions = [
        e
        for (e,) in reader.fetch(
            "SELECT ew.edition_id FROM edition_work ew JOIN edition e USING (edition_id) "
            f"WHERE ew.work_id = %s AND e.direction = %s {where}",
            params,
        )
    ]
    layout = text_content.work_layout(reader, work_id)
    if oref.is_book_level():
        return {"work_id": work_id, "structure_id": layout.structure_id, "editions": editions}
    node = layout.node_for_path(tuple(oref.index_node.address()[1:]))
    if oref.is_book_level() or not oref.sections:
        lo = hi = None
    else:
        depth = node.depth
        lo = tuple(oref.sections)
        hi = (*oref.toSections, *(text_content.MAX_INT,) * (depth - len(oref.toSections)))
    return {"work_id": work_id, "node_id": node.node_id, "lo": lo, "hi": hi, "editions": editions}


def repo_cases_pg(tref, direction, vtitle):
    from text_model.repository import library_docs, text_plain

    t = _target(tref, direction, vtitle)
    reader = library_docs.Reader()
    if "structure_id" in t:
        return {
            "pieces+render": lambda: text_plain.structure_rendered(
                reader, t["work_id"], t["structure_id"], t["editions"]
            ),
            "plain": lambda: text_plain.structure_plain(reader, t["structure_id"], t["editions"]),
        }
    cases = {
        "pieces+render": lambda: text_plain.section_rendered(
            reader, t["work_id"], t["node_id"], t["editions"], t["lo"], t["hi"]
        ),
        "pieces+render, 1 statement": lambda: text_plain.section_rendered_one_statement(
            reader, t["work_id"], t["node_id"], t["editions"], t["lo"], t["hi"]
        ),
        "plain": lambda: text_plain.section_plain(reader, t["node_id"], t["editions"], t["lo"], t["hi"]),
    }
    if t["lo"] is not None and len(t["lo"]) == len(t["hi"]) - 1:  # a section of segments
        cases["plain, aggregated in SQL"] = lambda: text_plain.section_plain_aggregated(
            reader, t["node_id"], t["editions"], t["lo"], t["hi"]
        )
    return cases


def repo_cases_mongo(tref, direction, vtitle):
    from sefaria.model import Ref
    from sefaria.system.database import db

    oref = Ref(tref)
    if not oref.is_book_level() and not hasattr(oref.index_node, "depth"):
        oref = oref.default_child_ref()
    proj = oref.part_projection()
    query = {"title": oref.index.title, "direction": direction}
    if vtitle:
        query["versionTitle"] = vtitle
    return {"find with part_projection": lambda: list(db.texts.find(query, proj))}


# ---------------------------------------------------------------------------------------------------------------------
# run
# ---------------------------------------------------------------------------------------------------------------------


def measure(fn, runs, profile):
    METER.reset()
    t = time.perf_counter()
    result = fn()
    cold = (time.perf_counter() - t) * 1000
    cold_meter = METER.snapshot()
    warm = []
    meter = None
    for _ in range(runs):
        METER.reset()
        t = time.perf_counter()
        fn()
        warm.append((time.perf_counter() - t) * 1000)
        meter = METER.snapshot()
    out = {
        "cold_ms": cold,
        "cold_meter": cold_meter,
        "warm_ms": warm,
        "median_ms": statistics.median(warm),
        "min_ms": min(warm),
        "max_ms": max(warm),
        "meter": meter,
        "hash": digest(result),
    }
    if profile:
        out["profile_ms"] = breakdown(fn)
    return out


def environment():
    import subprocess

    load = os.getloadavg()
    active = subprocess.run(
        [
            "psql",
            "-d",
            "sefaria_text_model",
            "-Atc",
            "SELECT count(*) FROM pg_stat_activity WHERE state = 'active' AND pid <> pg_backend_pid()",
        ],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    return {"load": load, "pg_active": active, "at": time.strftime("%Y-%m-%d %H:%M:%S")}


def cmd_run(args):
    os.environ.update(MODES[args.mode])
    install_mongo_listener()
    import django

    django.setup()
    from django.conf import settings

    settings.TEXT_STORAGE_BACKEND = MODES[args.mode]["TEXT_STORAGE_BACKEND"]
    from django.test import Client

    from sefaria.model import library  # builds the library before any timing

    if args.mode != "mongo":
        install_pg_meters()
        if args.no_parallel:  # a session setting of the face's connection, tried as a statement-level change
            from text_model.repository import library_docs

            with library_docs._connection().cursor() as cur:
                cur.execute("SET max_parallel_workers_per_gather = 0")
    else:
        from django.db import connections  # noqa: F401

    pg = args.mode != "mongo"
    client = Client(HTTP_HOST="localhost")
    env_before = environment()
    # global lazy state (table of contents, term caches): not part of any case
    library.get_toc_tree()  # built at server start in production; get_links reads its collections
    chunk_case(*WARMUP_CHUNK)()
    api_case(client, WARMUP_API)()

    label = args.mode + ("_noparallel" if args.no_parallel else "") + (f"_{args.label}" if args.label else "")
    results = {"mode": label, "env_before": env_before, "repo": {}, "chunk": {}, "api": {}}
    only = set(args.levels.split(","))
    for name, tref, direction, vtitle in CHUNK_CASES:
        if "repo" in only:
            cases = repo_cases_pg(tref, direction, vtitle) if pg else repo_cases_mongo(tref, direction, vtitle)
            for method, fn in cases.items():
                results["repo"][f"{name} | {method}"] = measure(fn, args.runs, pg and args.profile)
                print(args.mode, "repo", name, method, f"{results['repo'][f'{name} | {method}']['median_ms']:.2f}")
        if "chunk" in only:
            results["chunk"][name] = measure(chunk_case(tref, direction, vtitle), args.runs, pg and args.profile)
            print(args.mode, "chunk", name, f"{results['chunk'][name]['median_ms']:.2f}", flush=True)
    if "api" in only:
        for name, url in API_CASES + EXTRA_API_CASES:
            results["api"][name] = measure(api_case(client, url), args.runs, pg and args.profile)
            print(args.mode, "api", name, f"{results['api'][name]['median_ms']:.2f}", flush=True)
    if "state" in only:
        results["state"] = {}
        for title in STATE_CASES:
            results["state"][title] = measure(state_case(title), args.runs, pg and args.profile)
            print(args.mode, "state", title, f"{results['state'][title]['median_ms']:.2f}", flush=True)
        for name, tref, with_state in NAV_CASES:
            results["state"][name] = measure(nav_case(tref, with_state), args.runs, pg and args.profile)
            print(args.mode, "state", name, f"{results['state'][name]['median_ms']:.2f}", flush=True)
    if "links" in only:
        results["links"] = {}
        cases = [(f"LinkSet {t}", t, linkset_case(t)) for t in LINK_REFS]
        cases += [(name, url.split("/")[3].split("?")[0], api_case(client, url)) for name, url in link_api_cases()]
        for name, tref, fn in cases:
            if args.only_case and args.only_case not in name:
                continue
            plain_ref = tref.replace("_", " ")
            slow = plain_ref in SLOW_LINK_CASES or ("with_text=1" in name and plain_ref == "Genesis 1")
            runs = args.slow_runs if slow else args.link_runs
            try:
                results["links"][name] = measure(fn, runs, False)
            except Exception as e:  # noqa: BLE001 -- one failing case must not lose the others
                print(args.mode, "links", name, "FAILED", repr(e)[:200], flush=True)
                continue
            print(args.mode, "links", name, f"{results['links'][name]['median_ms']:.1f}", flush=True)
    results["env_after"] = environment()
    with open(args.out, "w") as f:
        json.dump(results, f, indent=1)


# ---------------------------------------------------------------------------------------------------------------------
# report
# ---------------------------------------------------------------------------------------------------------------------


def _merge(files):
    """{mode: [result dicts]} (one per process run)."""
    by_mode = {}
    for path in files:
        with open(path) as f:
            r = json.load(f)
        by_mode.setdefault(r["mode"], []).append(r)
    return by_mode


def _cell(runs, level, key):
    vals = [r[level][key] for r in runs if key in r.get(level, {})]
    if not vals:
        return None
    warm = [v["median_ms"] for v in vals]
    allwarm = [x for v in vals for x in v["warm_ms"]]
    cold = [v["cold_ms"] for v in vals]
    return {
        "warm": statistics.median(allwarm),
        "warm_lo": min(allwarm),
        "warm_hi": max(allwarm),
        "run_medians": warm,
        "cold": statistics.median(cold),
        "cold_lo": min(cold),
        "cold_hi": max(cold),
        "meter": vals[-1]["meter"],
        "hash": {v["hash"] for v in vals},
        "profile": vals[-1].get("profile_ms"),
    }


def cmd_report(args):
    by_mode = _merge(args.files)
    modes = list(by_mode)  # in the order the files were given
    out = []
    for level in ("repo", "chunk", "api", "state", "links"):
        keys = []
        for m in modes:
            for r in by_mode[m]:
                keys += [k for k in r.get(level, {}) if k not in keys]
        if not keys:
            continue
        out.append(f"\n### {level}\n")
        case_cols = "| Case | Method " if level == "repo" else "| Case "
        out.append(
            case_cols + "| Mode | warm median ms (min-max) | cold median ms (min-max) | stmts | rows | DB ms | hash |"
        )
        out.append("|---" * (2 if level == "repo" else 1) + "|---|---:|---:|---:|---:|---:|---|")
        for k in keys:
            for m in modes:
                c = _cell(by_mode[m], level, k)
                if c is None:
                    continue
                mt = c["meter"]
                stm = (
                    f"{mt['pg_statements']}+{mt['mongo_commands']}m"
                    if mt["mongo_commands"]
                    else f"{mt['pg_statements']}"
                )
                rows = mt["pg_rows"] + mt["mongo_docs"]
                dbms = mt["pg_ms"] + mt["mongo_ms"]
                out.append(
                    f"| {k} | {m} | {c['warm']:.2f} ({c['warm_lo']:.2f}-{c['warm_hi']:.2f}) | "
                    f"{c['cold']:.1f} ({c['cold_lo']:.1f}-{c['cold_hi']:.1f}) | {stm} | {rows} | {dbms:.2f} | "
                    f"{','.join(sorted(c['hash']))} |"
                )
        prof_rows = []
        for k in keys:
            for m in modes[1:] if modes[:1] == ["mongo"] else modes:
                if m not in by_mode:
                    continue
                c = _cell(by_mode[m], level, k)
                if c is None or not c["profile"]:
                    continue
                p = c["profile"]
                prof_rows.append(
                    f"| {k} | {m} | {p['total']:.1f} | {p['pg_sql']:.1f} | {p['mongo']:.1f} | {p['render']:.1f} | "
                    f"{p['pieces_assembly']:.1f} | {p['array_assembly']:.1f} | {p['rest']:.1f} |"
                )
        if prof_rows:
            out.append(f"\nProfiled ({level}; cProfile inflates Python time):\n")
            out.append(
                case_cols + "| Mode | total | PG SQL | Mongo | render | pieces assembly | array assembly | rest |"
            )
            out.append("|---" * (2 if level == "repo" else 1) + "|---|---:|---:|---:|---:|---:|---:|---:|")
            out += prof_rows
    for m in modes:
        for r in by_mode[m]:
            out.append(f"\n{m}: before {r['env_before']}, after {r['env_after']}")
    print("\n".join(out))


# ---------------------------------------------------------------------------------------------------------------------
# buffers: the same reads with shared buffers evicted, warm, and after pg_prewarm (Postgres only)
# ---------------------------------------------------------------------------------------------------------------------

# A relation no read touches, prewarmed into shared buffers to evict everything else ("cold" buffers; the operating
# system's page cache is not flushed, so "cold" reads come from the OS cache, not from disk). The links loader's ref
# cache, which nothing reads after the load (migration-runbook.md).
EVICT_RELATION = "text_model_migration.link_ref"


class BufferMeter:
    """While on, every statement of the face is first run as EXPLAIN (ANALYZE, BUFFERS): shared buffer hits and reads
    are summed (the EXPLAIN run is the measured one; the statement itself then runs on warmer buffers)."""

    def __init__(self):
        self.on = False
        self.reset()

    def reset(self):
        self.hit = self.read = self.statements = 0
        self.exec_ms = 0.0
        self.by_statement = []

    def explain(self, connection, sql, params):
        with connection.cursor() as cur:
            cur.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql, params)
            (plan,) = cur.fetchone()
        top = (plan if isinstance(plan, list) else json.loads(plan))[0]
        node = top["Plan"]
        hit, read = node.get("Shared Hit Blocks", 0), node.get("Shared Read Blocks", 0)
        self.hit += hit
        self.read += read
        self.statements += 1
        self.exec_ms += top.get("Execution Time", 0.0)
        self.by_statement.append((" ".join(sql.split())[:70], hit, read, round(top.get("Execution Time", 0.0), 2)))


BUFFERS = BufferMeter()


def install_buffer_meter():
    from text_model.repository import addresses, library_docs

    fetch, resolver_fetch = library_docs.Reader.fetch, addresses.AddressResolver._fetch

    def metered_fetch(self, sql, params=()):
        if BUFFERS.on:
            BUFFERS.explain(self.connection, sql, params)
        return fetch(self, sql, params)

    def metered_resolver_fetch(self, sql, params):
        if BUFFERS.on:
            BUFFERS.explain(self.connection, sql, params)
        return resolver_fetch(self, sql, params)

    library_docs.Reader.fetch = metered_fetch
    addresses.AddressResolver._fetch = metered_resolver_fetch


BUFFER_CASES = [
    ("chunk", "chapter, primary (Genesis 1)", lambda c: chunk_case(*CHUNK_CASES[1][1:])),
    ("chunk", "chapter, merged (Genesis 1)", lambda c: chunk_case(*CHUNK_CASES[2][1:])),
    ("chunk", "Berakhot 2a", lambda c: chunk_case(*CHUNK_CASES[3][1:])),
    ("chunk", "whole Genesis", lambda c: chunk_case(*CHUNK_CASES[7][1:])),
    ("chunk", "whole Berakhot, English", lambda c: chunk_case(*CHUNK_CASES[8][1:])),
    ("state", "VersionState Genesis", lambda c: state_case("Genesis")),
    ("state", "VersionState Berakhot", lambda c: state_case("Berakhot")),
    ("api", "v3 Genesis.1 (Reader Next)", lambda c: api_case(c, API_CASES[1][1])),
    ("api", "v3 Berakhot.2a (Mobile)", lambda c: api_case(c, API_CASES[3][1])),
    ("links", "LinkSet Genesis 1:1", lambda c: linkset_case("Genesis 1:1")),
    ("links", "LinkSet Genesis 1", lambda c: linkset_case("Genesis 1")),
    ("links", "LinkSet Berakhot 2a", lambda c: linkset_case("Berakhot 2a")),
    ("links", "LinkSet Genesis", lambda c: linkset_case("Genesis")),
    ("links", "/api/links Genesis 1:1 with_text=1", lambda c: api_case(c, "/api/links/Genesis_1:1?with_text=1")),
]

# What "prewarmed" loads per level: pg_prewarm 'read' (every block into the operating system's cache), then 'buffer'
# (into shared buffers) for the relations under BUFFER_PREWARM_MAX_MB. The default 128 MB of shared buffers cannot
# hold the links working set (link_end + link + their indexes: about 1.3 GB), whatever is prewarmed.
_TEXT_RELATIONS = [
    "placement",
    "placement_node_address",
    "placement_structure_ordinal",
    "chunk_edition",
    "chunk_edition_pkey",
    "string_pkey",
    "string_style",
    "string_style_string_id_342867d2",
    "string_marker",
    "string_footnote",
]
_STATE_RELATIONS = ["text_availability_node", "work", "edition_work", "edition", "node", "jagged_array_node"]
PREWARM = {
    "chunk": _TEXT_RELATIONS,
    "state": _STATE_RELATIONS,
    "api": _TEXT_RELATIONS + _STATE_RELATIONS,
    "links": [
        "link",
        "link_pkey",
        "link_end",
        "link_end_chunk_id_2c895829",
        "link_end_anchor_id_b268455f",
        "link_end_link_position_key",
        "anchor",
        "anchor_pkey",
        "anchor_structure_ordinal_gist",
        "link_end_detail",
        "placement",
        "placement_pkey",
        "placement_chunk_id_2650950f",
        "placement_structure_ordinal",
        "chunk_edition_pkey",
        "node",
        "link_type",
    ],
}
BUFFER_PREWARM_MAX_MB = 32


def cmd_buffers(args):
    os.environ.update(MODES[args.mode])
    import django

    django.setup()
    from django.conf import settings

    settings.TEXT_STORAGE_BACKEND = MODES[args.mode]["TEXT_STORAGE_BACKEND"]
    import psycopg2
    from django.test import Client

    from sefaria.model import library  # builds the library before any timing

    install_buffer_meter()
    db = settings.DATABASES["text_model"]
    rw = psycopg2.connect(dbname=db["NAME"], host=db.get("HOST") or None, port=db.get("PORT") or None)
    rw.autocommit = True
    with rw.cursor() as cur:
        cur.execute("SELECT setting::bigint FROM pg_settings WHERE name = 'shared_buffers'")
        (shared_blocks,) = cur.fetchone()

    def evict():
        with rw.cursor() as cur:
            cur.execute("SELECT pg_prewarm(%s::regclass, 'buffer', 'main', 0, %s)", (EVICT_RELATION, shared_blocks))

    def prewarm(level):
        done = []
        with rw.cursor() as cur:
            for name in PREWARM[level]:
                cur.execute("SELECT to_regclass(%s), pg_relation_size(to_regclass(%s))", (name, name))
                oid, size = cur.fetchone()
                if oid is None:
                    continue
                cur.execute("SELECT pg_prewarm(%s::regclass, 'read')", (name,))
                mode = "read"
                if size <= BUFFER_PREWARM_MAX_MB * 2**20:
                    cur.execute("SELECT pg_prewarm(%s::regclass, 'buffer')", (name,))
                    mode = "read+buffer"
                done.append((name, round(size / 2**20, 1), mode))
        return done

    client = Client(HTTP_HOST="localhost")
    library.get_toc_tree()
    chunk_case(*WARMUP_CHUNK)()
    api_case(client, WARMUP_API)()
    results = {"mode": args.mode + (f"_{args.label}" if args.label else ""), "env_before": environment(), "cases": {}}
    only = set(args.levels.split(","))
    for level, name, make in BUFFER_CASES:
        if level not in only or (args.only_case and args.only_case not in name):
            continue
        fn = make(client)
        fn()  # Python-level caches of the case (layouts, Ref objects) are not what is measured here
        out = {}
        for state in ("cold", "warm", "prewarmed"):
            if state == "cold":
                evict()
            elif state == "prewarmed":
                out["prewarmed_relations"] = prewarm(level)
            t = time.perf_counter()
            fn()
            ms = (time.perf_counter() - t) * 1000
            if state == "cold":
                evict()
            BUFFERS.reset()
            BUFFERS.on = True
            try:
                fn()
            finally:
                BUFFERS.on = False
            out[state] = {
                "ms": ms,
                "statements": BUFFERS.statements,
                "shared_hit": BUFFERS.hit,
                "shared_read": BUFFERS.read,
                "explain_exec_ms": BUFFERS.exec_ms,
                "top_statements": sorted(BUFFERS.by_statement, key=lambda s: -(s[1] + s[2]))[:5],
            }
            print(args.mode, name, state, f"{ms:.1f} ms", f"hit {BUFFERS.hit} read {BUFFERS.read}", flush=True)
        results["cases"][name] = out
    results["env_after"] = environment()
    with open(args.out, "w") as f:
        json.dump(results, f, indent=1)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    r = sub.add_parser("run")
    r.add_argument("--mode", choices=list(MODES), required=True)
    r.add_argument("--runs", type=int, default=15)
    r.add_argument("--levels", default="repo,chunk,api")
    r.add_argument("--no-profile", dest="profile", action="store_false")
    r.add_argument("--out", required=True)
    r.add_argument("--no-parallel", action="store_true", help="SET max_parallel_workers_per_gather = 0 on the face")
    r.add_argument("--link-runs", type=int, default=5, help="warm runs of a link case")
    r.add_argument("--slow-runs", type=int, default=2, help="warm runs of a whole-book or Genesis 1 with_text case")
    r.add_argument("--only-case", default="", help="links level: only the cases whose name contains this")
    r.add_argument("--label", default="", help="suffix of the mode label in the output (e.g. a round step)")
    b = sub.add_parser("buffers", help="cold / warm / prewarmed timings and EXPLAIN (ANALYZE, BUFFERS) counts")
    b.add_argument("--mode", choices=[m for m in MODES if m != "mongo"], default="pg")
    b.add_argument("--levels", default="chunk,state,api,links")
    b.add_argument("--only-case", default="")
    b.add_argument("--label", default="")
    b.add_argument("--out", required=True)
    rep = sub.add_parser("report")
    rep.add_argument("files", nargs="+")
    args = ap.parse_args()
    if args.command == "run":
        cmd_run(args)
    elif args.command == "buffers":
        cmd_buffers(args)
    else:
        cmd_report(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
