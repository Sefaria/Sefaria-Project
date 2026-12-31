"""Step 5 of the relational text model experiment: times of Postgres against MongoDB
(docs/text-data-model/reports/step5_postgres_vs_mongo.md).

    TEXT_STORAGE_BACKEND=mongo    ./venv/bin/python scripts/relational_text_model/step5_bench.py reads --out m1.json
    TEXT_STORAGE_BACKEND=postgres ./venv/bin/python scripts/relational_text_model/step5_bench.py reads --out p1.json
    TEXT_STORAGE_BACKEND=postgres ./venv/bin/python scripts/relational_text_model/step5_bench.py writes --out w.json
    ./venv/bin/python scripts/relational_text_model/step5_bench.py sizes
    ./venv/bin/python scripts/relational_text_model/step5_bench.py report --mongo m1.json m2.json --postgres p1.json ...

`reads`: one process per store; per case one cold call (first call of the process, after one unrelated warm-up read)
and then warm calls -- the median is reported. Several files of one store are merged by the median of their medians.
`writes`: Postgres only (MongoDB is read-only on this machine); a fixture work of 50 chapters of 30 verses, removed
at the end. `sizes`: bytes on disk of each store.
"""

import argparse
import json
import os
import resource
import statistics
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

EXTRA_API = [
    ("index record Genesis (/api/v2/index)", "/api/v2/index/Genesis"),
    ("raw index record Genesis (/api/v2/raw/index)", "/api/v2/raw/index/Genesis"),
    ("index record Rashi on Genesis", "/api/v2/index/Rashi_on_Genesis"),
    ("table of contents (/api/index)", "/api/index"),
    ("shape Genesis (/api/shape)", "/api/shape/Genesis"),
    ("counts Genesis (/api/counts)", "/api/counts/Genesis"),
    ("preview Genesis (/api/preview)", "/api/preview/Genesis"),
    ("name completion 'Rashi' (/api/name)", "/api/name/Rashi"),
    ("name completion 'Genesis 1:1' (/api/name)", "/api/name/Genesis%201:1"),
    ("bulk text, 3 refs (/api/bulktext)", "/api/bulktext/Genesis%201:1%7CExodus%202:3%7CBerakhot%202a:1"),
    ("link summary Genesis.1 (/api/link-summary)", "/api/link-summary/Genesis.1"),
    ("topics of a ref (/api/ref-topic-links)", "/api/ref-topic-links/Genesis.1.1"),
    ("dictionary lookup (/api/words)", "/api/words/%D7%A9%D7%9C%D7%95%D7%9D"),
    ("v1 Berakhot.2a with commentary", "/api/texts/Berakhot.2a?context=1&commentary=1"),
    ("v3 Mishnah_Berakhot.1 all versions", "/api/v3/texts/Mishnah_Berakhot.1?version=all"),
    ("v3 Shulchan Arukh OC 1", "/api/v3/texts/Shulchan_Arukh,_Orach_Chayim.1?version=primary&version=translation"),
    ("category topic page (/api/topics/torah-portions)", "/api/topics/torah-portions?with_links=1&with_refs=1"),
    ("topic list (/api/topics)", "/api/topics?limit=1000"),
]
HTML = [("reader page /Genesis.1 (server-rendered)", "/Genesis.1"), ("book page /Genesis", "/Genesis")]


def html_case(client, url):
    def run():
        resp = client.get(url)
        if resp.status_code != 200:
            raise RuntimeError(f"{url}: {resp.status_code}")
        return len(resp.content)

    return run


def read_cases():
    import plain_string_bench as b
    import round2_bench as r2
    from django.test import Client

    client = Client(HTTP_HOST="localhost")
    out = [("text, model layer", n, f) for n, f in r2.cases() if n.startswith("TextChunk")]
    out += [("endpoints and other reads", n, f) for n, f in r2.cases() if not n.startswith("TextChunk")]
    for title in b.STATE_CASES:
        out.append(("availability and navigation", f"VersionState {title}", b.state_case(title)))
    for name, tref, with_state in b.NAV_CASES:
        out.append(("availability and navigation", name, b.nav_case(tref, with_state)))
    for name, url in EXTRA_API:
        out.append(("more endpoints", name, b.api_case(client, url)))
    for name, url in HTML:
        out.append(("pages", name, html_case(client, url)))
    return out


def rss_mb():
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return rss / (1024 * 1024) if sys.platform == "darwin" else rss / 1024


def cmd_reads(args):
    import round2_bench as r2

    boot, toc = r2.setup()
    import plain_string_bench as b
    from django.conf import settings
    from django.test import Client

    result = {
        "backend": settings.TEXT_STORAGE_BACKEND,
        "boot_s": boot,
        "toc_s": toc,
        "rss_after_boot_mb": rss_mb(),
        "load_before": os.getloadavg()[0],
        "cases": {},
    }
    b.chunk_case(*b.WARMUP_CHUNK)()
    b.api_case(Client(HTTP_HOST="localhost"), b.WARMUP_API)()
    for group, name, fn in read_cases():
        if args.only and not any(o in name for o in args.only.split(",")):
            continue
        try:
            m = r2.measure(fn, args.runs, args.slow_runs)
        except Exception as error:  # noqa: BLE001 -- one failing case must not lose the others
            print(f"{name}: FAILED {error!r}"[:300], flush=True)
            result["cases"][name] = {"group": group, "failed": repr(error)[:300]}
            continue
        m["group"] = group
        result["cases"][name] = m
        print(
            f"{name:52s} {m['median_ms']:9.2f} ms ({m['min_ms']:.2f}-{m['max_ms']:.2f}, n={m['runs']}, cold "
            f"{m['cold_ms']:.1f}) pg {m['pg_statements']} mongo {m['mongo_commands']} {m['hash']}",
            flush=True,
        )
    result["rss_end_mb"] = rss_mb()
    result["load_after"] = os.getloadavg()[0]
    if args.out:
        with open(args.out, "w") as f:
            json.dump(result, f, indent=1)


# ---------------------------------------------------------------------------------------------------------------------
# writes (Postgres only)
# ---------------------------------------------------------------------------------------------------------------------


def _timed(fn):
    t = time.perf_counter()
    fn()
    return (time.perf_counter() - t) * 1000


def _mongo_counts():
    """The exact document count of every collection (the proof that a MongoDB write run left nothing)."""
    from sefaria.system.database import db

    return {name: db[name].count_documents({}) for name in db.list_collection_names()}


def cmd_writes(args):
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "sefaria.settings")
    import django

    django.setup()
    from django.conf import settings

    on_mongo = settings.TEXT_STORAGE_BACKEND != "postgres"
    if on_mongo and not args.allow_mongo:
        sys.exit(
            "writes on MongoDB change the real database: pass --allow-mongo (fixture titles only, removed at the end)"
        )
    counts_before = _mongo_counts() if on_mongo else None
    from sefaria import model, tracker
    from sefaria.model.tests import write_path_support as s

    s.purge_all_wpchar_records()
    title, he_title = s.unique_titles("Bench")
    vt_he, vt_en = s.vtitle("Bench He"), s.vtitle("Bench En")
    uid = s.TEST_UID
    out = {}

    # The time inside the rebuilds of the shared caches (table of contents, topic table of contents) that a write
    # triggers: the same calls on both stores, reported apart from the write itself.
    rebuild = {"s": 0.0, "depth": 0}

    def apart(name):
        original = getattr(model.library, name)

        def wrapper(*a, **kw):
            rebuild["depth"] += 1
            t = time.perf_counter()
            try:
                return original(*a, **kw)
            finally:
                rebuild["depth"] -= 1
                if not rebuild["depth"]:
                    rebuild["s"] += time.perf_counter() - t

        setattr(model.library, name, wrapper)

    for method in ("rebuild_toc", "_rebuild_shared_cache_object", "recount_index_in_toc", "update_index_in_toc",
                   "delete_index_from_toc", "rebuild"):  # fmt: skip
        if hasattr(model.library, method):
            apart(method)

    def both(fn):
        rebuild["s"] = 0.0
        total = _timed(fn)
        return total, rebuild["s"] * 1000

    def one(name, fn):
        total, caches = both(fn)
        out[name] = {"ms": total, "rebuild_ms": caches, "runs": 1}
        print(f"{name:58s} {total:9.1f} ms, of which cache rebuilds {caches:9.1f}", flush=True)

    def many(name, fns):
        pairs = [both(f) for f in fns]
        times, caches = [a for a, _ in pairs], [b for _, b in pairs]
        own = [a - b for a, b in pairs]
        out[name] = {
            "ms": statistics.median(times), "rebuild_ms": statistics.median(caches), "own_ms": statistics.median(own),
            "own_min": min(own), "own_max": max(own), "runs": len(times),
        }  # fmt: skip
        print(f"{name:58s} {out[name]['ms']:9.1f} ms, of which cache rebuilds {out[name]['rebuild_ms']:9.1f} "
              f"(the write itself {min(own):.1f}-{max(own):.1f}, n={len(times)})", flush=True)  # fmt: skip

    try:
        one("create a work (Index.save, new)", lambda: s.make_simple_index(title, he_title))
        ch = lambda c, tag: [f"{tag} {c}:{v} lorem ipsum dolor sit amet" for v in range(1, 31)]  # noqa: E731
        many(
            "save a chapter of 30 verses, new version (modify_text)",
            [
                (
                    lambda c=c: tracker.modify_text(
                        uid, model.Ref(f"{title} {c}"), vt_he, "he", ch(c, "א"), direction="rtl"
                    )
                )
                for c in range(1, 51)
            ],
        )
        many(
            "save a chapter of 30 verses, second version",
            [
                (
                    lambda c=c: tracker.modify_text(
                        uid, model.Ref(f"{title} {c}"), vt_en, "en", ch(c, "en"), direction="ltr"
                    )
                )
                for c in range(1, 51)
            ],
        )
        many(
            "edit one verse (modify_text)",
            [
                (
                    lambda i=i: tracker.modify_text(
                        uid, model.Ref(f"{title} {i + 1}:3"), vt_en, "en", f"edited {i}", direction="ltr"
                    )
                )
                for i in range(20)
            ],
        )
        many(
            "rewrite a chapter, 3 verses changed",
            [
                (
                    lambda c=c: tracker.modify_text(
                        uid, model.Ref(f"{title} {c}"), vt_en, "en",
                        [f"again {c}:{v}" if v < 4 else f"en {c}:{v} lorem ipsum dolor sit amet" for v in range(1, 31)],
                        direction="ltr",
                    )
                )
                for c in range(21, 31)
            ],
        )  # fmt: skip
        links = []

        def add_link(i):
            links.append(
                tracker.add(
                    uid, model.Link, {"refs": [f"{title} {i + 1}:5", f"Genesis 1:{i + 1}"], "type": "reference"}
                )
            )

        many("add a link to Genesis (tracker.add Link)", [(lambda i=i: add_link(i)) for i in range(20)])
        many(
            "read the links of one fixture verse (LinkSet)",
            [(lambda i=i: list(model.LinkSet(model.Ref(f"{title} {i + 1}:5")))) for i in range(20)],
        )
        many(
            "delete a link (tracker.delete)",
            [(lambda link=link: tracker.delete(uid, model.Link, link._id)) for link in list(links)],
        )
        idx = model.library.get_index(title)

        def edit_index():
            idx.enDesc = f"description {time.time()}"
            idx.save()

        many("save the work's record, one attribute changed (Index.save)", [edit_index] * 5)
        new_title = title + " Renamed"

        def rename():
            i = model.library.get_index(title)
            i.set_title(new_title)
            i.save()

        one("rename the work (50 chapters, 2 versions)", rename)
        title = new_title
        one(
            "delete one version (Version.delete)",
            lambda: model.Version().load({"title": title, "versionTitle": vt_en}).delete(),
        )
        one("delete the work (Index.delete)", lambda: model.library.get_index(title).delete())
    finally:
        s.purge_all_wpchar_records()
        s.purge_profiles() if on_mongo else None
        print("leftovers:", {k: v for k, v in s.leftover_counts().items() if v})
        if on_mongo:
            after = _mongo_counts()
            print("collections whose document count changed:",
                  {k: (counts_before.get(k), after.get(k)) for k in sorted(set(counts_before) | set(after))
                   if counts_before.get(k) != after.get(k)})  # fmt: skip
    if args.out:
        with open(args.out, "w") as f:
            json.dump(out, f, indent=1)


# ---------------------------------------------------------------------------------------------------------------------
# sizes
# ---------------------------------------------------------------------------------------------------------------------


def cmd_sizes(args):
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "sefaria.settings")
    import django

    django.setup()
    from django.db import connections

    from sefaria.system.database import db

    out = {"mongo": {}, "postgres": {}}
    stats = db.command("dbstats")
    out["mongo"]["total"] = {"data": stats["dataSize"], "storage": stats["storageSize"], "indexes": stats["indexSize"]}
    for name in sorted(db.list_collection_names()):
        try:
            c = db.command("collstats", name)
        except Exception:  # noqa: BLE001, S112 -- a view has no stats
            continue
        out["mongo"][name] = {
            "data": c.get("size", 0), "storage": c.get("storageSize", 0), "indexes": c.get("totalIndexSize", 0),
            "count": c.get("count", 0),
        }  # fmt: skip
    with connections["text_model"].cursor() as cur:
        cur.execute("SELECT pg_database_size(current_database())")
        out["postgres"]["total"] = {"database": cur.fetchone()[0]}
        cur.execute(
            """SELECT c.relname, pg_table_size(c.oid), pg_indexes_size(c.oid), c.reltuples::bigint
                 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE c.relkind IN ('r', 'm', 'p') AND n.nspname NOT IN ('pg_catalog', 'information_schema')
                  AND NOT c.relispartition ORDER BY pg_total_relation_size(c.oid) DESC"""
        )
        for name, table, indexes, rows in cur.fetchall():
            out["postgres"][name] = {"table": table, "indexes": indexes, "rows": rows}
    mb = lambda n: f"{n / 1024 / 1024:,.0f}"  # noqa: E731
    t = out["mongo"]["total"]
    print(
        f"MongoDB: data {mb(t['data'])} MB uncompressed, {mb(t['storage'])} MB on disk, indexes {mb(t['indexes'])} MB"
    )
    for name, c in sorted(((k, v) for k, v in out["mongo"].items() if k != "total"), key=lambda kv: -kv[1]["storage"] - kv[1]["indexes"])[:args.top]:  # fmt: skip
        print(f"  {name:32s} {mb(c['storage']):>8s} MB + indexes {mb(c['indexes']):>7s} MB  {c['count']:>12,d} docs")
    print(f"Postgres: database {mb(out['postgres']['total']['database'])} MB")
    for name, c in [(k, v) for k, v in out["postgres"].items() if k != "total"][: args.top]:
        print(f"  {name:32s} {mb(c['table']):>8s} MB + indexes {mb(c['indexes']):>7s} MB  {c['rows']:>12,d} rows")
    if args.out:
        with open(args.out, "w") as f:
            json.dump(out, f, indent=1)


# ---------------------------------------------------------------------------------------------------------------------
# report
# ---------------------------------------------------------------------------------------------------------------------


def _merged(files, name, key):
    values = [f["cases"][name][key] for f in files if name in f["cases"] and key in f["cases"][name]]
    return statistics.median(values) if values else None


def _fmt(ms):
    if ms is None:
        return "failed"
    return f"{ms:,.0f}" if ms >= 100 else f"{ms:.1f}" if ms >= 10 else f"{ms:.2f}"


def cmd_report(args):
    mongo = [json.load(open(p)) for p in args.mongo]  # noqa: SIM115
    pg = [json.load(open(p)) for p in args.postgres]  # noqa: SIM115
    names = list(dict.fromkeys(n for f in mongo + pg for n in f["cases"]))
    group_of = {n: c.get("group", "") for f in mongo + pg for n, c in f["cases"].items()}
    ratios = []
    for group in dict.fromkeys(group_of[n] for n in names):
        print(f"\n### {group}\n")
        print("| Read | MongoDB, ms | Postgres, ms | Postgres / MongoDB | First call: MongoDB, Postgres, ms |")
        print("|---|---:|---:|---:|---:|")
        for name in (n for n in names if group_of[n] == group):
            m, p = _merged(mongo, name, "median_ms"), _merged(pg, name, "median_ms")
            cm, cp = _merged(mongo, name, "cold_ms"), _merged(pg, name, "cold_ms")
            ratio = f"{p / m:.2f}×" if m and p else ""
            if m and p:
                ratios.append((name, p / m))
            print(f"| {name} | {_fmt(m)} | {_fmt(p)} | {ratio} | {_fmt(cm)}, {_fmt(cp)} |")
    print("\n### Process\n")
    print("| | MongoDB | Postgres |")
    print("|---|---:|---:|")
    for label, key, unit in (
        ("Start (Django setup and the library), s", "boot_s", 1),
        ("Table of contents tree, s", "toc_s", 1),
        ("Memory after start, MB", "rss_after_boot_mb", 1),
        ("Memory at the end of the run, MB", "rss_end_mb", 1),
    ):
        a = statistics.median(f[key] for f in mongo) / unit
        b = statistics.median(f[key] for f in pg) / unit
        print(f"| {label} | {a:,.2f} | {b:,.2f} |")
    faster = sum(1 for _, r in ratios if r < 0.9)
    slower = sum(1 for _, r in ratios if r > 1.1)
    print(f"\n{len(ratios)} reads compared: Postgres faster (under 0.9×) in {faster}, slower (over 1.1×) in {slower}, "
          f"within 10% in {len(ratios) - faster - slower}; geometric mean of the ratio "
          f"{statistics.geometric_mean(r for _, r in ratios):.2f}×")  # fmt: skip


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("reads")
    r.add_argument("--out", default=None)
    r.add_argument("--runs", type=int, default=21)
    r.add_argument("--slow-runs", type=int, default=5)
    r.add_argument("--only", default=None)
    w = sub.add_parser("writes")
    w.add_argument("--out", default=None)
    w.add_argument("--allow-mongo", action="store_true")
    z = sub.add_parser("sizes")
    z.add_argument("--out", default=None)
    z.add_argument("--top", type=int, default=15)
    p = sub.add_parser("report")
    p.add_argument("--mongo", nargs="+", required=True)
    p.add_argument("--postgres", nargs="+", required=True)
    args = ap.parse_args()
    {"reads": cmd_reads, "writes": cmd_writes, "sizes": cmd_sizes, "report": cmd_report}[args.cmd](args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
