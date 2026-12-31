"""Write docs/text-data-model/reports/dh_candidates_widened.md from the loaded database (read-only).

Run after `load_text_model --domain texts`: it reads `text_model_migration.dh_candidate_index` (the per-index
decision), the bucket CSV of the earlier survey (`reports/dh_candidate_indexes.csv`) and the loaded strings.
"""

import csv
import os
import time
from collections import Counter, defaultdict

import psycopg2

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
REPORTS = os.path.join(REPO, "docs", "text-data-model", "reports")


def main():
    cur = psycopg2.connect(dbname=os.environ.get("TEXT_MODEL_DB_NAME", "sefaria_text_model")).cursor()
    rows = list(csv.DictReader(open(os.path.join(REPORTS, "dh_candidate_indexes.csv"), encoding="utf-8")))
    by = defaultdict(list)
    for r in rows:
        by[r["index_title"]].append(r)
    bucket = {t: v[0]["index_bucket"] for t, v in by.items()}
    cur.execute(
        "SELECT title, is_flagged, commentary_reasons, strings, bold_start, dash_form, is_candidate, is_dash_candidate "
        "FROM text_model_migration.dh_candidate_index"
    )
    dec = {r[0]: r[1:] for r in cur.fetchall()}
    moved = sorted(t for t, d in dec.items() if d[5] and bucket.get(t) == "C")
    not_b = sorted(t for t, d in dec.items() if bucket.get(t) == "B" and not d[5])
    stay = Counter()
    stay_major = []
    for t, v in by.items():
        if bucket[t] != "C" or t in moved:
            continue
        seg = sum(int(r["segments_total"]) for r in v)
        bs = sum(int(r["bold_start"]) for r in v)
        dep = v[0]["dependence"]
        if bs / seg >= 0.5:
            stay["majority bold-start, not a commentary by index data"] += 1
            stay_major.append((t, dep, v[0]["categories"], seg, bs))
        elif dep.lower() == "commentary":
            stay["commentary, but bold-start is a minority (< 50%)"] += 1
        else:
            stay["not a commentary, bold-start a minority"] += 1
    cur.execute(
        """SELECT n.is_segment_level_dibbur_hamatchil, count(*) FILTER (WHERE s.dibbur_hamatchil IS NOT NULL)
           FROM chunk_edition ce JOIN placement p USING (chunk_id) JOIN node n ON n.node_id = p.node_id
           JOIN string s ON s.string_id = ce.string_ids[1] GROUP BY 1"""
    )
    split = dict(cur.fetchall())
    cur.execute(
        "SELECT count(*) FILTER (WHERE dibbur_hamatchil IS NOT NULL), count(*) FILTER (WHERE raw_html IS NOT "
        "NULL) FROM string"
    )
    total_split, raw = cur.fetchone()
    lines = [
        "# Dibbur hamatchil candidates, widened (owner rulings of 2026-11-26)",
        "",
        f"Generated {time.strftime('%Y-%m-%d %H:%M')} by `scripts/relational_text_model/report_dh_widened.py` from the "
        "loaded database. Rule and code: `text_model/migration/dh_candidates.py`; buckets as in "
        "[`dh_candidate_indexes.md`](dh_candidate_indexes.md).",
        "",
        "## Is a commentary: from the index",
        "",
        "An index counts as a commentary when its `dependence` is Commentary (any case), or its `base_text_titles` is "
        'not empty (not for Targum), or a category path element names commentary (contains "commentar", starts with '
        '"Rishonim on" / "Acharonim on", or is "Mefarshim"). Every bucket-B index already qualifies '
        f"({len(not_b)} bucket-B indexes would not).",
        "",
        f"### Bucket C indexes that move to B ({len(moved)})",
        "",
        "| Index | Why it is a commentary | Strings | Bold-start | Dash form |",
        "|---|---|---:|---:|---:|",
    ]
    for t in moved:
        d = dec[t]
        lines.append(f"| {t} | {', '.join(d[1])} | {d[2]:,} | {d[3]:,} | {d[4]:,} |")
    lines += ["", "### Bucket C indexes that stay in C", "", "| Reason | Indexes |", "|---|---:|"]
    for k, n in stay.most_common():
        lines.append(f"| {k} | {n:,} |")
    lines += [
        "",
        "The majority-bold ones that stay (no commentary signal in dependence, base texts or category; mostly "
        "Chasidut, Responsa, Musar and reference works whose bold opening is a heading or a quoted verse). Some carry "
        '"on Torah" in their title (Chasidut homilies: Mareh Yechezkel on Torah, Beit Yaakov on Torah, Chiddushei '
        "HaRim on Torah) and Midrash Lekach Tov on Ruth (no base_text_titles, unlike its siblings): the title is not "
        "used as evidence; these need an owner ruling if they should count.",
        "",
        "| Index | Dependence | Categories | Strings | Bold-start |",
        "|---|---|---|---:|---:|",
    ]
    for t, dep, cats, seg, bs in sorted(stay_major, key=lambda x: -x[3]):
        lines.append(f"| {t} | {dep} | {cats} | {seg:,} | {bs:,} |")
    cand = [t for t, d in dec.items() if d[5]]
    dash = [t for t, d in dec.items() if d[6]]
    lines += [
        "",
        "## Result after the reload",
        "",
        f"* Widened candidate indexes (bucket B, unflagged commentaries): {len(cand):,}, "
        f"{sum(dec[t][2] for t in cand):,} strings in scope.",
        f"* Bucket D (dash form split, `DASH_DH_SPLIT`): {len(dash):,} indexes, {sum(dec[t][4] for t in dash):,} "
        "dash-form strings in scope.",
        f"* Strings split with a dibbur hamatchil: {total_split:,} (flagged nodes {split.get(True, 0):,}, other "
        f"nodes {split.get(False, 0):,}); before the widening 802,978, all in flagged nodes. Strings kept as raw HTML: "
        f"{raw:,}.",
    ]
    with open(os.path.join(REPORTS, "dh_candidates_widened.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
