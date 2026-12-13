"""Fill and verify `chunk_edition_html` (experiment, docs/text-data-model/reports/plain_string_read_experiment.md).

DO NOT RUN `fill` ANY MORE: since read performance round 2 (complete-model.md Decided 65) the table holds the
rendering of each chunk-edition and text reads serve it; this script writes MongoDB's strings, which differ from the
rendering for every dash-form dibbur hamatchil (169,014 rows). The table is filled and repaired by `manage.py
check_rendered_text --repair`. Kept as the record of how the experiment was filled; `fill` refuses to run unless
`--i-know-this-overwrites-the-rendering` is given.

Every row is a MongoDB segment string, byte for byte, under the chunk-edition the texts loader placed it in. The
mapping from a Mongo position to (chunk, edition) is the loader's own: `walk_schema` for the nodes and their content
paths, `walk_ja` for the strings it keeps (non-blank, segment level or where a section belongs), `offset_for` for the
displayed address, the loader's id map for node ids, EDITION_WORK.public_id for the edition. MongoDB is read through
the loaders' read-only proxy.

    ./venv/bin/python scripts/relational_text_model/plain_string_fill.py fill                 # every work
    ./venv/bin/python scripts/relational_text_model/plain_string_fill.py fill --titles "Genesis,Berakhot"
    ./venv/bin/python scripts/relational_text_model/plain_string_fill.py verify --titles-benchmark

`fill` replaces the rows of each work in its own transaction (COPY), one work after the other, with a short pause
every `--pause-every` rows so the machine stays usable. `verify` reads MongoDB again and compares each kept string
with the row the read path finds for it (placement by node and address, then the side table by edition).
"""

import argparse
import io
import sys
import time
from collections import Counter

import django

django.setup()

import psycopg2  # noqa: E402
from django.conf import settings  # noqa: E402

from sefaria.system.database import db as mongo_db  # noqa: E402
from text_model.db_settings import TEXT_MODEL_DB_ALIAS  # noqa: E402
from text_model.migration.base import SIDE_SCHEMA, ReadOnlyMongo  # noqa: E402
from text_model.migration.refs import SECTION_STRING_PAD  # noqa: E402
from text_model.migration.schema_walk import node_map_key, walk_schema  # noqa: E402
from text_model.migration.texts import content_at, offset_for, walk_ja  # noqa: E402
from text_model.migration.works import SKIPPED_INDEXES  # noqa: E402

BENCHMARK_TITLES = [
    "Genesis",
    "Berakhot",
    "Rashi on Genesis",
    "Zohar",
    "Shulchan Arukh, Orach Chayim",
    "Mishnah Berurah",
    "Tosafot on Berakhot",
    "Kaf HaChayim on Shulchan Arukh, Orach Chayim",
]


class _Quiet:
    """The loader helpers report problems to their context; the fill only needs their mapping."""

    def problem(self, *args, **kwargs):
        pass


def connect():
    db = settings.DATABASES[TEXT_MODEL_DB_ALIAS]
    params = {
        "dbname": db["NAME"],
        "user": db.get("USER") or None,
        "password": db.get("PASSWORD") or None,
        "host": db.get("HOST") or None,
        "port": db.get("PORT") or None,
        "application_name": "plain-string-experiment-fill",
    }
    return psycopg2.connect(**{k: v for k, v in params.items() if v is not None})


def mongo_segments(mongo, title, editions):
    """(node path, displayed address, edition_id, html) of every string the texts loader keeps for `title`, plus
    counters (versions without an edition, blank strings skipped)."""
    stats = Counter()
    quiet = _Quiet()
    idx = mongo.index.find_one({"title": title}, {"schema": 1})
    if idx is None:
        return [], stats
    nodes = [
        n for n in walk_schema(title, idx.get("schema") or {}) if n.kind == "jagged_array" and n.duplicate_of is None
    ]
    out = []
    for v in mongo.texts.find({"title": title}, {"chapter": 1}).sort("_id", 1):  # the loader's order
        eid = editions.get(str(v["_id"]))
        if eid is None:
            stats["version_without_edition_work"] += 1
            continue
        chapter = v.get("chapter")
        if chapter is None:
            continue
        for n in nodes:
            part = content_at(chapter, n.content_path) if n.content_path else chapter
            depth = n.raw.get("depth")
            if not isinstance(part, list) or not isinstance(depth, int) or depth < 1:
                continue
            found = []
            walk_ja(quiet, part, depth, (), found, title, stats)
            offsets = n.raw.get("index_offsets_by_depth")
            for addr, html in found:
                shown = tuple(
                    addr[lv] + 1 + offset_for(quiet, offsets, lv, addr[:lv], title) for lv in range(len(addr))
                )
                # a string where a section belongs is placed padded to the node's depth (Decided 54)
                shown += (SECTION_STRING_PAD,) * (depth - len(shown))
                out.append((n.path, shown, eid, html))
    return out, stats


def work_context(cur, title):
    """(work_id, {public_id: edition_id}, {node path: node_id}) from the loader's id map and EDITION_WORK."""
    cur.execute(f"SELECT id FROM {SIDE_SCHEMA}.id_map WHERE entity = 'work' AND key = %s", (title,))
    row = cur.fetchone()
    if row is None:
        return None, {}, {}
    work_id = row[0]
    cur.execute("SELECT public_id, edition_id FROM edition_work WHERE work_id = %s", (work_id,))
    editions = dict(cur.fetchall())
    prefix = node_map_key(title, "")
    cur.execute(
        f"SELECT key, id FROM {SIDE_SCHEMA}.id_map WHERE entity = 'node' AND left(key, %s) = %s",
        (len(prefix), prefix),
    )
    nodes = {key[len(prefix) :]: nid for key, nid in cur.fetchall()}
    return work_id, editions, nodes


def _copy_text(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\t", "\\t").replace("\n", "\\n").replace("\r", "\\r")


def fill_work(conn, mongo, title) -> Counter:
    c = Counter()
    with conn.cursor() as cur:
        work_id, editions, node_ids = work_context(cur, title)
        if work_id is None:
            c["work_not_loaded"] += 1
            return c
        segments, stats = mongo_segments(mongo, title, editions)
        c.update({k: v for k, v in stats.items() if k in ("version_without_edition_work", "whitespace_only_strings")})
        nids = sorted(set(node_ids.values()))
        cur.execute(
            "SELECT p.node_id, p.address_numbers, p.chunk_id, ce.edition_id FROM placement p "
            "JOIN chunk_edition ce ON ce.chunk_id = p.chunk_id WHERE p.node_id = ANY(%s)",
            (nids,),
        )
        chunk_of, existing = {}, set()
        for nid, addr, cid, eid in cur.fetchall():
            chunk_of[(nid, tuple(addr))] = cid
            existing.add((cid, eid))
        rows = {}
        for path, shown, eid, html in segments:
            cid = chunk_of.get((node_ids.get(path), shown))
            if cid is None or (cid, eid) not in existing:
                c["mongo_string_without_chunk_edition"] += 1
                continue
            if (cid, eid) in rows:
                c["duplicate_mongo_string"] += 1  # the loader keeps the last one, by Mongo id, as here
            rows[(cid, eid)] = html
        c["chunk_edition_without_mongo_string"] += len(existing - set(rows))
        cur.execute("DELETE FROM chunk_edition_html WHERE chunk_id = ANY(%s)", (sorted({k[0] for k in existing}),))
        buf = io.StringIO()
        for (cid, eid), html in rows.items():
            buf.write(f"{cid}\t{eid}\t{_copy_text(html)}\n")
        buf.seek(0)
        cur.copy_expert("COPY chunk_edition_html (chunk_id, edition_id, html) FROM STDIN", buf)
        c["rows"] += len(rows)
    conn.commit()
    return c


def all_titles(cur):
    cur.execute("SELECT title FROM work ORDER BY work_id")
    return [t for (t,) in cur.fetchall() if t not in SKIPPED_INDEXES]


def cmd_fill(args):
    mongo = ReadOnlyMongo(mongo_db)
    conn = connect()
    with conn.cursor() as cur:
        titles = args.titles or all_titles(cur)
    conn.commit()
    total = Counter()
    t0 = time.time()
    since_pause = 0
    for i, title in enumerate(titles, 1):
        c = fill_work(conn, mongo, title)
        total.update(c)
        since_pause += c["rows"]
        if since_pause >= args.pause_every:
            time.sleep(args.pause)
            since_pause = 0
        if i % 200 == 0 or i == len(titles):
            el = time.time() - t0
            print(f"{i}/{len(titles)} works, {total['rows']:,} rows, {el:.0f} s, {dict(total)}", flush=True)
    with conn.cursor() as cur:
        cur.execute("ANALYZE chunk_edition_html")
    conn.commit()
    print(f"done in {time.time() - t0:.0f} s: {dict(total)}")


def cmd_verify(args):
    """For each title: every string the loader keeps from MongoDB has exactly one row, found the way the read path
    finds it, with identical text; and every chunk-edition of the work has a row."""
    mongo = ReadOnlyMongo(mongo_db)
    conn = connect()
    conn.set_session(readonly=True, autocommit=True)
    titles = args.titles or BENCHMARK_TITLES
    ok = True
    print("| Work | Mongo strings kept | rows found | identical | missing | different | chunk-editions without row |")
    print("|---|---:|---:|---:|---:|---:|---:|")
    for title in titles:
        with conn.cursor() as cur:
            _work_id, editions, node_ids = work_context(cur, title)
            segments, _stats = mongo_segments(mongo, title, editions)
            cur.execute(
                "SELECT p.node_id, p.address_numbers, h.edition_id, h.html FROM placement p "
                "JOIN chunk_edition_html h ON h.chunk_id = p.chunk_id WHERE p.node_id = ANY(%s)",
                (sorted(set(node_ids.values())),),
            )
            found = Counter()
            stored = {}
            for nid, addr, eid, html in cur.fetchall():
                key = (nid, tuple(addr), eid)
                found[key] += 1
                stored[key] = html
            cur.execute(
                "SELECT count(*) FROM placement p JOIN chunk_edition ce ON ce.chunk_id = p.chunk_id "
                "LEFT JOIN chunk_edition_html h ON h.chunk_id = ce.chunk_id AND h.edition_id = ce.edition_id "
                "WHERE p.node_id = ANY(%s) AND h.chunk_id IS NULL",
                (sorted(set(node_ids.values())),),
            )
            without_row = cur.fetchone()[0]
        c = Counter()
        for path, shown, eid, html in segments:
            key = (node_ids.get(path), shown, eid)
            if found.get(key, 0) != 1:
                c["missing" if not found.get(key) else "duplicate"] += 1
            elif stored[key].encode("utf-8") != html.encode("utf-8"):
                c["different"] += 1
            else:
                c["identical"] += 1
        good = c["identical"] == len(segments) and not without_row
        ok = ok and good
        print(
            f"| {title} | {len(segments):,} | {sum(found.values()):,} | {c['identical']:,} | {c['missing']:,} | "
            f"{c['different']:,} | {without_row:,} |"
        )
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["fill", "verify"])
    ap.add_argument("--titles", type=lambda s: [t.strip() for t in s.split(",") if t.strip()])
    ap.add_argument("--titles-benchmark", action="store_true", help="the benchmark works")
    ap.add_argument("--pause-every", type=int, default=50_000, help="rows between pauses (fill)")
    ap.add_argument("--pause", type=float, default=0.2, help="seconds per pause (fill)")
    ap.add_argument("--i-know-this-overwrites-the-rendering", action="store_true", dest="overwrite_rendering")
    args = ap.parse_args()
    if args.command == "fill" and not args.overwrite_rendering:
        ap.error("fill would overwrite the stored rendering with MongoDB's strings (see the module docstring)")
    if args.titles_benchmark:
        args.titles = BENCHMARK_TITLES
    if args.command == "fill":
        cmd_fill(args)
        return 0
    return cmd_verify(args)


if __name__ == "__main__":
    sys.exit(main())
