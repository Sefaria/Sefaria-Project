"""Links: per work, why `LinkSet(Ref(<work>)).count()` differs between MongoDB and Postgres (the library-wide parity
fingerprints compare it as `linksCount` and the links recount).

For every work, the Postgres count (one statement) is compared with MongoDB's count now (its own LinkSet query on
`expandedRefs0/1`). Where they differ, the two sets of links are compared and every link in the difference is
classified; a link that fits no class is listed as `unexplained_*` and is NOT counted in the expectation, so the parity
rule `links_count_decided_differences` (sefaria/tests/parity/expected_rules.py) then fails for that work. Classes:

* `dropped` (MongoDB only): not loaded by ruling (problem log `link_end_unresolved`, `link_bad_document`,
  `duplicate_link_dropped`).
* `expanded_refs` (either side): the link's stored `expandedRefs` differ from the segments Postgres serves for its ends
  (`reports/links_expanded_refs.csv`, links_expanded_refs_census.py), so MongoDB's regex and Postgres's chunks disagree
  about the work.
* `stored_ref_alias` (Postgres only): no stored ref of the link matches the work's own pattern: an end names the work by
  another title or spelling (`To Heal a Fractured World; ... (Hebrew)`, `Pardes Rimonim`); Postgres resolved it.
* `bare_title_pattern` (Postgres only): MongoDB's `Ref(<work>).regex()` matches only the bare title (no continuation
  pattern), so MongoDB finds none of the work's links (Animadversions by Elias Levita on Sefer HaShorashim).

    ./venv/bin/python scripts/relational_text_model/link_count_expectations.py \
        --census docs/text-data-model/reports/links_expanded_refs.csv \
        --out sefaria/tests/parity/expected_link_counts.json
"""

import argparse
import csv
import json
import re
from collections import Counter

import django

django.setup()

from bson import ObjectId  # noqa: E402

from sefaria.model import Ref, library  # noqa: E402
from sefaria.system.database import db  # noqa: E402
from text_model.repository.library_docs import _connection  # noqa: E402
from text_model.repository.links import LinkReader  # noqa: E402

DROPPED = ("link_end_unresolved", "link_bad_document", "duplicate_link_dropped")


def mongo_query(oref):
    rl = oref.regex(as_list=True)
    return {"$or": [{"expandedRefs0": {"$regex": r}} for r in rl] + [{"expandedRefs1": {"$regex": r}} for r in rl]}


def classify(title, oref, reader, conn, dropped, census):
    pg_count = reader.count_for_ref(oref)
    query = mongo_query(oref)
    mongo_count = db.links.count_documents(query)
    if mongo_count == pg_count:
        return None
    mongo_ids = {str(d["_id"]) for d in db.links.find(query, {"_id": 1})}
    with conn.cursor() as cur:
        cur.execute(
            "SELECT mongo_id FROM text_model_migration.link_source WHERE link_id = ANY(%s)",
            (list(reader.hits_for_ref(oref)),),
        )
        pg_ids = {m for (m,) in cur.fetchall()}
    bare = all(r.endswith("$") for r in oref.regex(as_list=True))
    pattern = re.compile(oref.regex())
    entry = Counter()
    for mid in mongo_ids - pg_ids:
        if mid in dropped:
            entry["dropped"] += 1
        elif mid in census:
            entry["mongo_only:expanded_refs"] += 1
        else:
            entry["unexplained_mongo_only"] += 1
    pg_only = list(pg_ids - mongo_ids)
    docs = {str(d["_id"]): d for d in db.links.find({"_id": {"$in": [ObjectId(x) for x in pg_only]}}, {"refs": 1})}
    for mid in pg_only:
        refs = docs.get(mid, {}).get("refs") or []
        if mid in census:
            entry["pg_only:expanded_refs"] += 1
        elif bare:
            entry["pg_only:bare_title_pattern"] += 1
        elif refs and not any(pattern.match(r) for r in refs):
            entry["pg_only:stored_ref_alias"] += 1
        else:
            entry["unexplained_pg_only"] += 1
    return {
        "mongo_now": mongo_count,
        "pg": pg_count,
        "dropped": entry["dropped"],
        "mongo_only": entry["mongo_only:expanded_refs"],
        "pg_only": sum(v for k, v in entry.items() if k.startswith("pg_only:")),
        "classes": dict(entry),
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--census", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--titles", help="'|'-separated work titles (default: the whole library)")
    args = p.parse_args()
    conn = _connection()
    with conn.cursor() as cur:
        cur.execute(
            "SELECT DISTINCT key FROM text_model_migration.problem WHERE domain = 'links' AND code = ANY(%s)",
            (list(DROPPED),),
        )
        dropped = {k for (k,) in cur.fetchall()}
    census = set()
    with open(args.census, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if int(row["pg_not_stored"] or 0) or int(row["stored_not_pg"] or 0):
                census.add(row["mongo_id"])
    reader = LinkReader(conn)
    titles = args.titles.split("|") if args.titles else [i.title for i in library.all_index_records()]
    out = {}
    totals = Counter()
    for n, title in enumerate(titles):
        try:
            entry = classify(title, Ref(title), reader, conn, dropped, census)
        except Exception as e:  # noqa: BLE001 -- listed (e.g. the code-level Sheet index), never explained
            out[title] = {"error": f"{type(e).__name__}: {e}"[:200]}
            continue
        if entry is not None:
            out[title] = entry
            totals.update(entry["classes"])
        if n % 500 == 0:
            print(n, title, dict(totals), flush=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=0, sort_keys=True)
    print(f"{len(out)} works differ or fail; {dict(totals)}")


if __name__ == "__main__":
    main()
