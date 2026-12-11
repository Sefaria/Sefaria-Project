"""
Step 1 (read-only). Map each abbreviation in Ezra Brand's Jastrow list to a NonUniqueTerm.

Input: the abbreviation -> expansion JSON extracted from bekiut.com/jastrow/abbreviations (MIT license).
Output: a CSV to review by hand. For each row:
  status     match | multiple | none | already  (already = the term already has this abbreviation)
  slug       pre-filled for single matches; fill or fix by hand for the others
  include    pre-filled "y" for single matches that are not already present; edit as needed
  collision  other terms that already carry this abbreviation as a title (ambiguity risk)

Only terms used in some book's or alt structure's match templates are candidates, and Roman numerals are
skipped. Most of the ~1,000 rows are grammatical or bibliographic ("a." -> and) and come out as "none"; ignore them.

Usage:
  python scripts/jastrow_abbreviations/build_term_mapping.py --input bekiut_jastrow_abbrevs.json --out mapping.csv
"""

import argparse
import csv
import json
import os
import re
import sys

import django

django.setup()

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import linker_key, match_key  # noqa: E402

from sefaria.helper.linker_editor import _normalize_non_unique_term_title  # noqa: E402
from sefaria.model.schema import NonUniqueTermSet  # noqa: E402
from sefaria.system.database import db  # noqa: E402

# Expansions often carry a prefix the term title lacks, or the reverse.
PREFIXES = ("midrash ", "tractate ", "massekhet ", "sefer ", "masechet ")


ROMAN_OR_NUMBER = re.compile(r"^(?:[ivxlcdm]+|\d+)\.?$", re.IGNORECASE)


def slugs_used_in_match_templates() -> set[str]:
    """Slugs of terms that some book node or alt-struct node uses in a match template."""
    used = set()

    def walk(obj):
        if isinstance(obj, dict):
            for template in obj.get("match_templates", []) or []:
                used.update(template.get("term_slugs", []))
            for value in obj.values():
                walk(value)
        elif isinstance(obj, list):
            for value in obj:
                walk(value)

    for index in db.index.find({}, {"schema": 1, "alt_structs": 1, "match_templates": 1}):
        walk(index)
    for category in db.category.find({"match_templates": {"$exists": True}}, {"match_templates": 1}):
        walk(category)
    return used


def expansion_variants(expansion: str) -> list[str]:
    key = match_key(expansion)
    variants = [key]
    for prefix in PREFIXES:
        if key.startswith(prefix):
            variants.append(key[len(prefix) :])
        else:
            variants.append(prefix + key)
    return variants


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    with open(args.input, encoding="utf-8") as fin:
        abbreviations = {k: v for k, v in json.load(fin).items() if not k.startswith("//")}

    used = slugs_used_in_match_templates()
    title_index: dict[str, set[str]] = {}  # match key -> slugs
    term_titles: dict[str, set[str]] = {}  # slug -> en titles as the linker keys them
    primary: dict[str, str] = {}
    for term in NonUniqueTermSet():
        if term.slug not in used:  # e.g. number words and topic-like terms that name no book
            continue
        titles = term.get_titles("en") or []
        primary[term.slug] = term.get_primary_title("en") or ""
        term_titles[term.slug] = {linker_key(t) for t in titles}
        for title in titles:
            title_index.setdefault(match_key(title), set()).add(term.slug)

    rows = []
    for abbreviation, expansion in abbreviations.items():
        if not expansion or ROMAN_OR_NUMBER.match(abbreviation.strip()):
            continue
        normalized = _normalize_non_unique_term_title(abbreviation, "en")
        abbr_key = match_key(normalized)
        slugs = set()
        for variant in expansion_variants(expansion):
            slugs |= title_index.get(variant, set())
        slugs = sorted(slugs)
        collision = sorted(title_index.get(abbr_key, set()) - set(slugs))
        already = [s for s in slugs if linker_key(normalized) in term_titles[s]]
        if already:
            status = "already"
        elif len(slugs) == 1:
            status = "match"
        elif slugs:
            status = "multiple"
        else:
            status = "none"
        rows.append(
            {
                "abbreviation": abbreviation,
                "normalized_title": normalized,
                "expansion": expansion,
                "status": status,
                "candidate_slugs": "|".join(slugs),
                "candidate_primary_titles": "|".join(primary[s] for s in slugs),
                "collision": "|".join(collision),
                "slug": slugs[0] if status == "match" else "",
                # Lowercase entries are ordinary English words ("proselyte" -> convert), not citations.
                "include": "y" if status == "match" and not collision and abbreviation[:1].isupper() else "",
                "notes": "",
            }
        )

    order = {"match": 0, "multiple": 1, "already": 2, "none": 3}
    rows.sort(key=lambda r: (order[r["status"]], r["expansion"].lower()))
    with open(args.out, "w", newline="", encoding="utf-8") as fout:
        writer = csv.DictWriter(fout, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    counts = {s: sum(r["status"] == s for r in rows) for s in order}
    print(f"{len(rows)} abbreviations -> {args.out}")
    print(", ".join(f"{s}: {n}" for s, n in counts.items()))
    print(
        f"pre-included: {sum(r['include'] == 'y' for r in rows)}; with collisions: {sum(bool(r['collision']) for r in rows)}"
    )


if __name__ == "__main__":
    main()
