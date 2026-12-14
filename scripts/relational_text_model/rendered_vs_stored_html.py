"""Which strings of `chunk_edition_html` (the plain-string experiment: MongoDB's original segment strings) differ from
what the read path renders from the pieces, and why (docs/text-data-model/reports/read_performance_round1.md, item
4b: what turning the side table into a cache of the rendered output would take). Read-only.

Since read performance round 2 (complete-model.md Decided 65) the table is that cache and `manage.py
check_rendered_text` is its check (and `--repair` its rewrite); this script stays for the classification of
differences it prints.

    ./venv/bin/python scripts/relational_text_model/rendered_vs_stored_html.py [--titles "A,B"] [--out <file.json>]

Per work: every chunk-edition with its side-table row, its strings rendered as `text_content.render_cells` does (the
edition rules in force for the work), compared with the stored string. A difference is classified:

* `dash_form_dibbur_hamatchil`: the stored string is what MongoDB held for a split dash-form dibbur hamatchil
  (`dh_candidates.source_html`), which the reader renders bold (Decided 50);
* `raw_html`: a string kept verbatim (`raw_html`) that still differs;
* `several_strings`: a chunk-edition of more than one string;
* `other`: anything else (examples are kept).
"""

import argparse
import json
import os
import sys
import time
from collections import Counter

ROWS_SQL = """
SELECT ce.edition_id, ce.string_ids, ce.string_separator, h.html
FROM chunk c JOIN chunk_edition ce ON ce.chunk_id = c.chunk_id
JOIN chunk_edition_html h ON h.chunk_id = ce.chunk_id AND h.edition_id = ce.edition_id
WHERE c.work_id = %s
"""
STRING_BATCH = 2000  # strings read per text_content.load_parsed call (its markup reads are batched by 1,000)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--titles", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--examples", type=int, default=30)
    args = ap.parse_args()
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "sefaria.settings")
    import django

    django.setup()
    from text_model.markup import render
    from text_model.migration.dh_candidates import source_html
    from text_model.repository import library_docs, text_content

    reader = library_docs.Reader()
    if args.titles:
        works = reader.fetch(
            "SELECT work_id, title FROM work WHERE title = ANY(%s)", ([t.strip() for t in args.titles.split(",")],)
        )
    else:
        works = reader.fetch("SELECT work_id, title FROM work ORDER BY work_id")
    counts, by_work, examples = Counter(), Counter(), []
    started = time.time()
    for n, (work_id, title) in enumerate(works, 1):
        rows = reader.fetch(ROWS_SQL, (work_id,))
        if not rows:
            continue
        rules = text_content.rules_for(reader, work_id, sorted({r[0] for r in rows}))
        ids = [sid for r in rows for sid in r[1]]
        parsed = {}
        for i in range(0, len(ids), STRING_BATCH):
            parsed.update(text_content.load_parsed(reader, ids[i : i + STRING_BATCH]))
        for edition, sids, sep, html, *_rest in rows:
            counts["chunk_editions"] += 1
            rule = rules.get(edition)
            if len(sids) != 1:
                rendered = (sep or "").join(render(parsed[s], edition_rules=rule) for s in sids if s in parsed)
                if rendered != html:
                    counts["several_strings"] += 1
                    by_work[title] += 1
                continue
            p = parsed.get(sids[0])
            if p is None:
                counts["string_missing"] += 1
                continue
            if render(p, edition_rules=rule) == html:
                counts["same"] += 1
                continue
            by_work[title] += 1
            if p.raw_html is not None:
                kind = "raw_html"
            elif p.dibbur_hamatchil is not None and source_html(p, rule)[0] == html:
                kind = "dash_form_dibbur_hamatchil"
            else:
                kind = "other"
            counts[kind] += 1
            if kind == "other" and len(examples) < args.examples:
                examples.append(
                    {
                        "work": title,
                        "edition_id": edition,
                        "stored": html[:300],
                        "rendered": render(p, edition_rules=rule)[:300],
                    }
                )
        if n % 200 == 0:
            print(f"{n}/{len(works)} works, {time.time() - started:.0f}s, {dict(counts)}", flush=True)
    result = {
        "counts": dict(counts),
        "works_with_differences": by_work.most_common(40),
        "examples": examples,
        "seconds": round(time.time() - started),
    }
    print(json.dumps(result["counts"], indent=1))
    if args.out:
        with open(args.out, "w") as f:
            json.dump(result, f, indent=1, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
