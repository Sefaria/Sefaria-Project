"""Links: MongoDB's stored `expandedRefs0/1` against the expansion of the link's own refs, and against Postgres.

`LinkSet(ref)` on MongoDB finds a link through `expandedRefs0/1` (the segment refs of each end, stored when the link
was saved); Postgres finds it through the end's chunk or anchor (the stated range). When the stored list is not the
expansion of the stated ref, the two answer differently. For every link end this script compares three sets of
segment refs:

* stored: `expandedRefs<i>` of the MongoDB document;
* expansion: `Ref(refs[i]).all_segment_refs()` computed now by Sefaria on MongoDB (the definition `Link._set_expanded_refs`
  uses);
* pg: the segments Postgres serves for the end: the refs of the chunks of the end's chunk, or of every placement inside
  its anchor (the end found through `text_model_migration.link_source`, the loader's link id -> Mongo `_id` map).

and counts, by direction, the ends and the (link, segment) lookups that differ:

* `stored_missing`: segments in the expansion that the stored list lacks (MongoDB does not return the link for them);
* `stored_extra`: segments in the stored list that are not in the expansion;
* `pg_not_stored`: segments Postgres serves the link for that MongoDB does not (lookups that gain the link);
* `stored_not_pg`: segments MongoDB serves the link for that Postgres does not (lookups that lose it; mostly segments
  without text, which have no chunk).

Read-only on both stores. Run with the default (MongoDB) backend:

    ./venv/bin/python scripts/relational_text_model/links_expanded_refs_census.py \
        --csv docs/text-data-model/reports/links_expanded_refs.csv --report docs/text-data-model/reports/links_expanded_refs.md
    ./venv/bin/python scripts/relational_text_model/links_expanded_refs_census.py --limit 20000   # a quick look
"""

import argparse
import csv
import json
import sys
import time
from collections import Counter

import django

django.setup()

from django.db import connections  # noqa: E402

from sefaria.model import Ref  # noqa: E402
from sefaria.system.database import db  # noqa: E402
from text_model.db_settings import TEXT_MODEL_DB_ALIAS  # noqa: E402
from text_model.repository.addresses import AddressResolver  # noqa: E402

EXAMPLES = 12


class Expander:
    """Segment refs of a ref string as Sefaria computes them now (cached per string)."""

    def __init__(self):
        self.cache = {}
        self.errors = Counter()

    def __call__(self, tref):
        if tref in self.cache:
            return self.cache[tref]
        try:
            oref = Ref(tref)
            if oref.is_segment_level() and not oref.is_range():
                value = (oref.normal(),)
            else:
                value = tuple(r.normal() for r in oref.all_segment_refs())
        except Exception as e:  # noqa: BLE001 -- an unparseable ref has no expansion; counted
            self.errors[type(e).__name__] += 1
            value = None
        if len(self.cache) > 400_000:
            self.cache.clear()
        self.cache[tref] = value
        return value


PG_ENDS_SQL = """
SELECT s.mongo_id, e.position, e.chunk_id, a.kind, a.structure_id, lower(a.ordinal_range), upper(a.ordinal_range) - 1,
       a.node_id
FROM text_model_migration.link_source s
JOIN link_end e ON e.link_id = s.link_id
LEFT JOIN anchor a ON a.anchor_id = e.anchor_id
WHERE s.mongo_id = ANY(%s)
"""

ANCHOR_CHUNKS_SQL = """
SELECT p.chunk_id FROM placement p
WHERE p.structure_id = %s AND p.ordinal BETWEEN %s AND %s AND 0 <> ALL(p.address_numbers) ORDER BY p.ordinal
"""

NODE_CHUNKS_SQL = """
WITH RECURSIVE t AS (SELECT %s::int AS node_id UNION ALL SELECT n.node_id FROM node n JOIN t ON n.parent_id = t.node_id)
SELECT p.chunk_id, p.ordinal FROM t JOIN placement p ON p.node_id = t.node_id WHERE 0 <> ALL(p.address_numbers)
"""


_NODE_CHUNKS = {}


def pg_segments(conn, resolver, items):
    """{(mongo_id, pos): tuple of segment refs Postgres serves the end for} for (mongo_id, pos) items."""
    out = {}
    ids = list({m for m, _ in items})
    with conn.cursor() as cur:
        cur.execute(PG_ENDS_SQL, (ids,))
        rows = cur.fetchall()
    chunks_of = {}
    with conn.cursor() as cur:
        for mongo_id, pos, chunk_id, kind, structure_id, lo, hi, node_id in rows:
            if (mongo_id, pos) not in items:
                continue
            if chunk_id is not None:
                chunks_of[(mongo_id, pos)] = [chunk_id]
            elif kind == "node":
                if node_id not in _NODE_CHUNKS:
                    cur.execute(NODE_CHUNKS_SQL, (node_id,))
                    _NODE_CHUNKS[node_id] = [c for c, _ in sorted(cur.fetchall(), key=lambda r: r[1])]
                chunks_of[(mongo_id, pos)] = _NODE_CHUNKS[node_id]
            else:
                cur.execute(ANCHOR_CHUNKS_SQL, (structure_id, lo, hi))
                chunks_of[(mongo_id, pos)] = [c for (c,) in cur.fetchall()]
    names = resolver.chunk_refs([c for cs in chunks_of.values() for c in cs])
    for key, cs in chunks_of.items():
        out[key] = tuple(names[c] for c in cs)
    return out


def run(limit, csv_path, log_every):
    conn = connections[TEXT_MODEL_DB_ALIAS]
    resolver = AddressResolver(conn)
    expand = Expander()
    dropped = set()
    with conn.cursor() as cur:
        cur.execute(
            "SELECT key, code FROM text_model_migration.problem WHERE domain = 'links' "
            "AND code IN ('link_end_unresolved', 'duplicate_link_dropped', 'link_bad_document')"
        )
        for key, _code in cur.fetchall():
            dropped.add(key)
    counts = Counter()
    lookups = Counter()
    examples = {k: [] for k in ("stored_missing", "stored_extra", "pg_not_stored", "stored_not_pg", "no_expansion")}
    writer = None
    fh = None
    if csv_path:
        fh = open(csv_path, "w", newline="", encoding="utf-8")
        writer = csv.writer(fh)
        writer.writerow(
            [
                "mongo_id",
                "position",
                "ref",
                "stored",
                "expansion",
                "pg",
                "stored_missing",
                "stored_extra",
                "pg_not_stored",
                "stored_not_pg",
                "examples",
            ]
        )
    started = time.time()
    last = started
    pending = {}  # (mongo_id, pos) -> (ref, stored, expansion)

    def flush():
        if not pending:
            return
        pg = pg_segments(conn, resolver, set(pending))
        for (mongo_id, pos), (tref, stored, expansion) in pending.items():
            served = pg.get((mongo_id, pos))
            s_set, e_set = set(stored), set(expansion or ())
            p_set = set(served or ())
            missing = e_set - s_set if expansion is not None else set()
            extra = s_set - e_set if expansion is not None else set()
            pg_not_stored = p_set - s_set
            stored_not_pg = s_set - p_set if served is not None else set()
            for name, value in (
                ("stored_missing", missing),
                ("stored_extra", extra),
                ("pg_not_stored", pg_not_stored),
                ("stored_not_pg", stored_not_pg),
            ):
                if value:
                    counts[f"ends_{name}"] += 1
                    lookups[name] += len(value)
                    if len(examples[name]) < EXAMPLES:
                        examples[name].append((mongo_id, pos, tref, sorted(value)[:5], len(value)))
            if served is None:
                counts["ends_not_in_pg"] += 1
            if writer and (missing or extra or pg_not_stored or stored_not_pg):
                writer.writerow(
                    [
                        mongo_id,
                        pos,
                        tref,
                        len(stored),
                        "" if expansion is None else len(expansion),
                        "" if served is None else len(served),
                        len(missing),
                        len(extra),
                        len(pg_not_stored),
                        len(stored_not_pg),
                        json.dumps(
                            {
                                "stored_missing": sorted(missing)[:3],
                                "stored_extra": sorted(extra)[:3],
                                "pg_not_stored": sorted(pg_not_stored)[:3],
                                "stored_not_pg": sorted(stored_not_pg)[:3],
                            },
                            ensure_ascii=False,
                        ),
                    ]
                )
        pending.clear()
        conn.rollback()

    cursor = db.links.find({}, {"refs": 1, "expandedRefs0": 1, "expandedRefs1": 1}, batch_size=2000).sort("_id", 1)
    if limit:
        cursor = cursor.limit(limit)
    for doc in cursor:
        counts["links"] += 1
        mongo_id = str(doc["_id"])
        refs = doc.get("refs")
        if mongo_id in dropped:
            counts["links_not_loaded"] += 1
            continue
        if not (isinstance(refs, list) and len(refs) == 2):
            counts["links_bad_refs"] += 1
            continue
        link_differs = False
        for pos in (0, 1):
            tref = refs[pos]
            stored = tuple(doc.get(f"expandedRefs{pos}") or ())
            counts["ends"] += 1
            if stored == (tref,):
                counts["ends_single_segment_stored"] += 1
            expansion = expand(tref)
            if expansion is None:
                counts["ends_no_expansion"] += 1
                if len(examples["no_expansion"]) < EXAMPLES:
                    examples["no_expansion"].append((mongo_id, pos, tref, list(stored)[:3], len(stored)))
            trivial = expansion == stored == (tref,)
            if trivial:
                continue
            # a range, section or node end, or a difference: compare with Postgres too
            counts["ends_compared_with_pg"] += 1
            if expansion != stored:
                link_differs = True
            pending[(mongo_id, pos)] = (tref, stored, expansion)
        if link_differs:
            counts["links_stored_differs_from_expansion"] += 1
        if len(pending) >= 3000:
            flush()
        if time.time() - last > log_every:
            last = time.time()
            rate = counts["links"] / (last - started)
            print(f"{counts['links']:,} links, {rate:,.0f}/s, {dict(lookups)}", flush=True)
    flush()
    if fh:
        fh.close()
    return counts, lookups, examples, expand.errors, time.time() - started


def render(counts, lookups, examples, errors, seconds) -> str:
    lines = [
        "# Links: stored `expandedRefs` vs the expansion of the refs vs Postgres",
        "",
        f"Generated by `scripts/relational_text_model/links_expanded_refs_census.py` in {seconds / 60:.1f} min. "
        "Read-only on both stores.",
        "",
        "| Counter | Value |",
        "|---|---:|",
    ]
    for k, v in sorted(counts.items()):
        lines.append(f"| `{k}` | {v:,} |")
    lines += ["", "(link, segment) lookups that differ:", "", "| Direction | Lookups |", "|---|---:|"]
    for k in ("stored_missing", "stored_extra", "pg_not_stored", "stored_not_pg"):
        lines.append(f"| `{k}` | {lookups.get(k, 0):,} |")
    if errors:
        lines += ["", "Refs that do not parse now: " + ", ".join(f"{k} {v:,}" for k, v in errors.most_common())]
    for k, ex in examples.items():
        if ex:
            lines += ["", f"### `{k}` examples", ""]
            for mongo_id, pos, tref, sample, n in ex:
                lines.append(f"* `{mongo_id}` end {pos} `{tref}`: {n:,} ({', '.join(map(str, sample))})")
    return "\n".join(lines) + "\n"


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--csv")
    p.add_argument("--report")
    p.add_argument("--log-every", type=float, default=60)
    args = p.parse_args()
    counts, lookups, examples, errors, seconds = run(args.limit, args.csv, args.log_every)
    text = render(counts, lookups, examples, errors, seconds)
    if args.report:
        with open(args.report, "w", encoding="utf-8") as f:
            f.write(text)
    sys.stdout.write(text)


if __name__ == "__main__":
    main()
