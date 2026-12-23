r"""List the alt-structure entries whose English title string does not work as a ref.

For every leaf of every alternative structure (read-only Mongo, Sefaria's `Index`/`Ref` classes) the ref string a user
or a link would write is `<book title>, <entry title>` (Sefaria's `node.full_title("en")`). The entry's own source ref
is its `wholeRef`. The entry is listed when the string does not parse (`does_not_parse`) or parses to a place other
than the source ref (`parses_elsewhere`), with a cause category. Writes
`docs/text-data-model/reports/alt_struct_title_problems.md` and `.csv`.

Usage (from the repo root):
    DJANGO_SETTINGS_MODULE=sefaria.settings ./venv/bin/python scripts/relational_text_model/alt_struct_title_problems.py
"""

import csv
import os
import re
import sys
from collections import Counter, defaultdict

import django

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
sys.path.insert(0, ROOT)
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "sefaria.settings")
django.setup()

from sefaria.model import Ref, library  # noqa: E402
from sefaria.system.database import db  # noqa: E402

REPORTS = os.path.join(ROOT, "docs", "text-data-model", "reports")
JT_LABEL = re.compile(r"^Chapter \d+ \d+[a-d]$")


def category(en: str, he: str, siblings_same_title: int, node) -> str:
    """The first matching cause."""
    if en != en.strip():
        return "title_surrounding_whitespace"
    if ":" in en:
        return "title_contains_colon"
    if re.fullmatch(r"\d+", en) and not re.fullmatch(r"[\d\s]+", he or ""):
        return "english_title_is_a_bare_number"
    if JT_LABEL.match(en):
        return "jerusalem_talmud_chapter_label"
    if re.fullmatch(r"Chapter \d+", en):
        return "chapter_title_resolves_to_the_base_text_chapter"
    if re.match(r"^\d+\.?\s", en):
        return "title_starts_with_a_number_prefix"
    if re.fullmatch(r"\d+", en):
        return "bare_number_both_languages"
    if siblings_same_title > 1:
        return "sibling_entries_share_the_title"
    if getattr(node, "depth", 0) == 2:
        return "depth_2_leaf_title_resolves_to_the_node"
    return "title_matches_a_different_node"


def leaves(index):
    """(struct name, position path, node, sibling count with the same English title) of every leaf."""
    out = []

    def visit(name, node, path, siblings):
        if getattr(node, "wholeRef", None) and getattr(node, "has_titles", lambda: True)():
            out.append((name, path, node, siblings))
        counts = Counter(c.get_primary_title("en") for c in getattr(node, "children", None) or [])
        for i, c in enumerate(getattr(node, "children", None) or []):
            visit(name, c, (*path, i), counts[c.get_primary_title("en")])

    for name, root in index.get_alt_structures().items():
        visit(name, root, (), 1)
    return out


def main():
    rows, examined = [], Counter()
    titles = [d["title"] for d in db.index.find({"alt_structs": {"$exists": True}}, {"title": 1}).sort("_id", 1)]
    for t in titles:
        try:
            index = library.get_index(t)
        except Exception as exc:
            print("skip", t, exc, file=sys.stderr)
            continue
        for name, path, node, siblings in leaves(index):
            try:
                en = node.full_title("en")
                en_title = node.get_primary_title("en")
                he_title = node.get_primary_title("he")
            except Exception:
                continue
            examined["leaves"] += 1
            source = node.wholeRef
            try:
                got, want = Ref(en), Ref(source)
                parsed = got.normal()
                if parsed == want.normal():
                    continue
                same_place = (
                    got.contains(want)
                    and want.contains(got)
                    or (
                        got.contains(want)
                        and {r.normal() for r in got.all_segment_refs()}
                        == {r.normal() for r in want.all_segment_refs()}
                    )
                )
                outcome = "same_place_other_form" if same_place else "parses_elsewhere"
            except Exception as exc:
                parsed, outcome = f"{type(exc).__name__}: {str(exc)[:120]}", "does_not_parse"
            rows.append(
                {
                    "work": t,
                    "alt_structure": name,
                    "path": "/".join(map(str, path)),
                    "title_en_repr": repr(en_title),
                    "title_he": he_title,
                    "source_ref": source,
                    "parses_to": parsed,
                    "outcome": outcome,
                    "category": "same_place_other_form"
                    if outcome == "same_place_other_form"
                    else category(en_title, he_title, siblings, node),
                }
            )
    with open(os.path.join(REPORTS, "alt_struct_title_problems.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    write_md(rows, examined)


def write_md(rows, examined):
    by_cat = defaultdict(list)
    for r in rows:
        by_cat[r["category"]].append(r)
    lines = [
        "# Alt-structure entry titles that do not work as refs",
        "",
        "Generated by `scripts/relational_text_model/alt_struct_title_problems.py` (read-only Mongo, Sefaria's `Ref`).",
        'The ref string of a leaf is `<book title>, <entry title>` (`node.full_title("en")`); the entry\'s source ref is',
        "its `wholeRef`. Listed: leaves whose string does not parse or parses to another place. Every row is in the",
        "`.csv` beside this file (English title shown with `repr`, so hidden characters are visible).",
        "",
        f"Leaves examined: {examined['leaves']:,}. Listed: {len(rows):,} "
        f"({sum(r['outcome'] == 'parses_elsewhere' for r in rows):,} parse elsewhere, "
        f"{sum(r['outcome'] == 'does_not_parse' for r in rows):,} do not parse, "
        f"{sum(r['outcome'] == 'same_place_other_form' for r in rows):,} parse to the same place in another form: "
        "not a problem, listed for completeness).",
        "",
        "| Cause | Entries | Parse elsewhere | Do not parse | Same place, other form | Works |",
        "|---|---:|---:|---:|---:|---|",
    ]
    for cat, items in sorted(by_cat.items(), key=lambda kv: -len(kv[1])):
        works = Counter(r["work"] for r in items)
        top = ", ".join(f"{w} ({n})" for w, n in works.most_common(4)) + (" ..." if len(works) > 4 else "")
        lines.append(
            f"| `{cat}` | {len(items):,} | {sum(r['outcome'] == 'parses_elsewhere' for r in items):,} "
            f"| {sum(r['outcome'] == 'does_not_parse' for r in items):,} "
            f"| {sum(r['outcome'] == 'same_place_other_form' for r in items):,} | {top} |"
        )
    lines.append("")
    for cat, items in sorted(by_cat.items(), key=lambda kv: -len(kv[1])):
        lines += [
            f"## `{cat}`",
            "",
            "| Work | Structure | Path | English title | Hebrew title | Source ref | Parses to |",
            "|---|---|---|---|---|---|---|",
        ]
        for r in items[:6]:
            lines.append(
                f"| {r['work']} | {r['alt_structure']} | {r['path']} | `{r['title_en_repr']}` | {r['title_he']} "
                f"| {r['source_ref']} | {r['parses_to']} |"
            )
        lines.append("")
    with open(os.path.join(REPORTS, "alt_struct_title_problems.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


if __name__ == "__main__":
    main()
