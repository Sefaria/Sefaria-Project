"""Benchmark of read performance round 2 (docs/text-data-model/reports/step5_postgres_vs_mongo.md): the reads the
round worked on, on MongoDB and on Postgres, one process per store.

    TEXT_STORAGE_BACKEND=mongo    ./venv/bin/python scripts/relational_text_model/round2_bench.py run --out m.json
    TEXT_STORAGE_BACKEND=postgres ./venv/bin/python scripts/relational_text_model/round2_bench.py run --out p.json
    ./venv/bin/python scripts/relational_text_model/round2_bench.py report m.json before.json after.json
    TEXT_STORAGE_BACKEND=postgres ./venv/bin/python scripts/relational_text_model/round2_bench.py boot   # one boot

Per case: one cold call, then `--runs` warm calls for a call under about a second and `--slow-runs` for a longer one
(decided by the cold call): median, min, max, the statements / MongoDB commands of the last warm call and a hash of
the result. `--only <substring>` selects cases; `--profile <substring>` prints a cProfile of one warm call instead.
"""

import argparse
import cProfile
import json
import os
import pstats
import statistics
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

TOPIC_MOBILE = "with_links=1&annotate_links=1&with_refs=1&group_related=1&with_indexes=1"


def cases():
    import plain_string_bench as b
    from django.test import Client

    client = Client(HTTP_HOST="localhost")
    out = []
    for name, tref, direction, vtitle in b.CHUNK_CASES:
        out.append((f"TextChunk {name}", b.chunk_case(tref, direction, vtitle)))
    for name, url in b.API_CASES + b.EXTRA_API_CASES:
        out.append((name, b.api_case(client, url)))
    out.append(("versions Berakhot", b.api_case(client, "/api/texts/versions/Berakhot")))
    for tref in ("Genesis 1:1", "Genesis 1", "Berakhot 2a"):
        out.append((f"LinkSet {tref}", b.linkset_case(tref)))
    for tref in ("Genesis.1", "Berakhot.2a"):
        out.append((f"/api/links/{tref}", b.api_case(client, f"/api/links/{tref}?with_text=0&with_sheet_links=1")))
        out.append((f"/api/related/{tref}", b.api_case(client, f"/api/related/{tref}")))
    out.append(("/api/links/Berakhot.2a with_text=1", b.api_case(client, "/api/links/Berakhot.2a?with_text=1")))
    for slug in ("moses", "shabbat"):
        out.append((f"/api/topics/{slug} mobile", b.api_case(client, f"/api/topics/{slug}?{TOPIC_MOBILE}")))
        out.append((f"get_topic {slug} with_links with_refs", topic_case(slug)))
    out.append(("get_topics_for_ref Genesis 1", topics_for_ref_case("Genesis 1")))
    return out


def topics_for_ref_case(tref):
    def run():
        from sefaria.helper.topic import get_topics_for_ref

        return get_topics_for_ref(tref, annotate=True)

    return run


def topic_case(slug):
    def run():
        from sefaria.helper.topic import get_topic

        return get_topic(
            True,
            slug,
            "english",
            with_links=True,
            annotate_links=True,
            with_refs=True,
            group_related=True,
            ref_link_type_filters=set(),
        )

    return run


def statement_log():
    """From now on, every statement of the text model face: [(ms, rows, the start of its SQL)]."""
    from text_model.repository import addresses, library_docs

    log = []

    def timed(original):
        def fetch(self, sql, params=()):
            t = time.perf_counter()
            rows = original(self, sql, params)
            log.append(((time.perf_counter() - t) * 1000, len(rows), " ".join(sql.split())[:110]))
            return rows

        return fetch

    library_docs.Reader.fetch = timed(library_docs.Reader.fetch)
    addresses.AddressResolver._fetch = timed(addresses.AddressResolver._fetch)
    return log


def measure(fn, runs, slow_runs):
    import plain_string_bench as b

    t = time.perf_counter()
    value = fn()
    cold = time.perf_counter() - t
    n = runs if cold < 1.0 else slow_runs
    times = []
    for _ in range(n):
        b.METER.reset()
        t = time.perf_counter()
        value = fn()
        times.append(time.perf_counter() - t)
    meter = b.METER.snapshot()
    return {
        "cold_ms": cold * 1000,
        "median_ms": statistics.median(times) * 1000,
        "min_ms": min(times) * 1000,
        "max_ms": max(times) * 1000,
        "runs": n,
        "pg_statements": meter["pg_statements"],
        "pg_ms": meter["pg_ms"],
        "mongo_commands": meter["mongo_commands"],
        "hash": b.digest(value),
    }


def setup():
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "sefaria.settings")
    import plain_string_bench as b

    b.install_mongo_listener()
    t = time.perf_counter()
    import django

    django.setup()
    from sefaria.model import library

    boot = time.perf_counter() - t
    t = time.perf_counter()
    library.get_toc_tree()  # built at server start in production
    toc = time.perf_counter() - t
    b.install_pg_meters()
    return boot, toc


def run(args):
    boot, toc = setup()
    import plain_string_bench as b
    from django.conf import settings

    result = {
        "backend": settings.TEXT_STORAGE_BACKEND,
        "label": args.label,
        "boot_s": boot,
        "toc_s": toc,
        "load_before": os.getloadavg()[0],
        "cases": {},
    }
    b.chunk_case(*b.WARMUP_CHUNK)()
    from django.test import Client

    b.api_case(Client(HTTP_HOST="localhost"), b.WARMUP_API)()
    for name, fn in cases():
        if args.only and not any(o in name for o in args.only.split(",")):
            continue
        if args.statements:
            fn()
            fn()
            log = statement_log()
            calls = []
            for _ in range(15):  # the median of each statement over 15 warm calls
                del log[:]
                fn()
                calls.append(list(log))
            total = 0.0
            for i, (_ms, n_rows, sql) in enumerate(calls[0]):
                ms = statistics.median(c[i][0] for c in calls if len(c) == len(calls[0]))
                total += ms
                print(f"{ms:8.2f} ms {n_rows:7d} rows  {sql}")
            print(f"{name}: {len(calls[0])} statements, {total:.1f} ms")
            continue
        if args.profile:
            fn()
            fn()
            prof = cProfile.Profile()
            prof.enable()
            fn()
            prof.disable()
            pstats.Stats(prof).sort_stats(args.sort).print_stats(args.top)
            continue
        try:
            m = measure(fn, args.runs, args.slow_runs)
        except Exception as error:  # noqa: BLE001 -- one failing case must not lose the others
            print(f"{name}: FAILED {error!r}", flush=True)
            continue
        result["cases"][name] = m
        print(
            f"{name:48s} {m['median_ms']:9.2f} ms  ({m['min_ms']:.2f}-{m['max_ms']:.2f}, n={m['runs']}, cold "
            f"{m['cold_ms']:.1f})  pg {m['pg_statements']} st {m['pg_ms']:.1f} ms  mongo {m['mongo_commands']}  "
            f"{m['hash']}",
            flush=True,
        )
    result["load_after"] = os.getloadavg()[0]
    if args.out:
        with open(args.out, "w") as f:
            json.dump(result, f, indent=1)


def report(args):
    files = [json.load(open(p)) for p in args.files]  # noqa: SIM115
    names = list(dict.fromkeys(n for f in files for n in f["cases"]))
    print("| Read | " + " | ".join(f.get("label") or f["backend"] for f in files) + " |")
    print("|---|" + "---:|" * len(files))
    for name in names:
        cells = []
        for f in files:
            m = f["cases"].get(name)
            cells.append(f"{m['median_ms']:.2f} · {m['pg_statements']}+{m['mongo_commands']}m" if m else "")
        print(f"| {name} | " + " | ".join(cells) + " |")
    print(
        "| boot, then table of contents (s) | "
        + " | ".join(f"{f['boot_s']:.2f}, {f['toc_s']:.2f}" for f in files)
        + " |"
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--out", default=None)
    r.add_argument("--label", default=None)
    r.add_argument("--runs", type=int, default=21)
    r.add_argument("--slow-runs", type=int, default=5)
    r.add_argument("--only", default=None)
    r.add_argument("--profile", action="store_true")
    r.add_argument("--statements", action="store_true", help="print each statement of one warm call")
    r.add_argument("--top", type=int, default=45)
    r.add_argument("--sort", default="cumulative")
    p = sub.add_parser("report")
    p.add_argument("files", nargs="+")
    sub.add_parser("boot")
    args = ap.parse_args()
    if args.cmd == "run":
        run(args)
    elif args.cmd == "report":
        report(args)
    else:
        boot, toc = setup()
        print(f"{boot:.2f} {toc:.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
