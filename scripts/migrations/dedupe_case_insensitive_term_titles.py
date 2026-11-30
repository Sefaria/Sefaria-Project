"""
Remove NonUniqueTerm titles that only differ from another title of the same term (same language) by case.

The linker matches titles case-insensitively, so e.g. "BaMidbar" and "Bamidbar" on the term `bamidbar` are now the
same key. Within each group of case-only variants we keep one title:
  1. prefer a title that is not ALL CAPS (unless every variant is)                  "Shmot" over "SHMOT"
  2. then prefer a title whose first letter is uppercase                             "Vayikra" over "vaYikra"
  3. then prefer more words that start with an uppercase letter                      "Lech L'cha" over "Lech l'Cha"
  4. then prefer the most uppercase letters                                          "BaMidbar" over "Bamidbar"
  5. then keep the earliest title in the term's list
If a dropped title was the primary title, the kept title becomes primary, unless --keep-primary is passed, in which
case the primary title always wins its group.

Dry run by default; pass --apply to save.

Usage:
    ./run scripts/migrations/dedupe_case_insensitive_term_titles.py            # dry run
    ./run scripts/migrations/dedupe_case_insensitive_term_titles.py --apply
"""

import argparse
from collections import defaultdict

import django

django.setup()

from sefaria.model.schema import NonUniqueTermSet  # noqa: E402

# a dropped title's attrs we don't silently lose: report them so they can be checked by hand
REPORTED_ATTRS = ("transliteration", "disambiguation", "presentation", "fromTerm")


def is_all_caps(text: str) -> bool:
    cased = [c for c in text if c.isupper() or c.islower()]
    return len(cased) > 1 and all(c.isupper() for c in cased)


def first_letter_is_upper(text: str) -> bool:
    return next((c.isupper() for c in text if c.isalpha()), False)


def rank(indexed_title: tuple[int, dict], keep_primary: bool = False) -> tuple:
    i, title = indexed_title
    text = title["text"]
    return (
        not (keep_primary and title.get("primary", False)),
        is_all_caps(text),
        not first_letter_is_upper(text),
        -sum(first_letter_is_upper(word) for word in text.split()),
        -sum(c.isupper() for c in text),
        i,
    )


def dedupe_titles(titles: list[dict], keep_primary: bool = False) -> tuple[list[dict], list[tuple[dict, dict]]]:
    """
    @return: (new titles list, list of (kept, dropped) pairs)
    """
    groups = defaultdict(list)
    for i, title in enumerate(titles):
        groups[(title["lang"], title["text"].casefold())].append((i, title))

    drop_indices = set()
    changes = []
    for members in groups.values():
        if len({t["text"] for _, t in members}) < 2:
            continue  # no case variants (exact duplicates are not this script's concern)
        keep_i, keep = min(members, key=lambda m: rank(m, keep_primary))
        for i, title in members:
            if i == keep_i or title["text"] == keep["text"]:
                continue
            drop_indices.add(i)
            changes.append((keep, title))

    new_titles = []
    for i, title in enumerate(titles):
        if i in drop_indices:
            continue
        new_titles.append(dict(title))
    for keep, dropped in changes:
        if dropped.get("primary"):
            for title in new_titles:
                if title["lang"] == keep["lang"] and title["text"] == keep["text"]:
                    title["primary"] = True
    return new_titles, changes


def main(apply: bool, keep_primary: bool):
    n_terms = n_dropped = 0
    for term in NonUniqueTermSet():
        new_titles, changes = dedupe_titles(term.titles, keep_primary)
        if not changes:
            continue
        n_terms += 1
        n_dropped += len(changes)
        for keep, dropped in changes:
            notes = []
            if dropped.get("primary"):
                notes.append("dropped title was primary; primary moves to kept title")
            lost = {a: dropped[a] for a in REPORTED_ATTRS if a in dropped and dropped.get(a) != keep.get(a)}
            if lost:
                notes.append(f"dropped title had differing attrs {lost}")
            note_str = f"  [{'; '.join(notes)}]" if notes else ""
            print(f"{term.slug} ({keep['lang']}): keep {keep['text']!r}, drop {dropped['text']!r}{note_str}")
        if apply:
            term.set_titles(new_titles)
            term.save()
    verb = "Updated" if apply else "Would update"
    print(f"\n{verb} {n_terms} terms, dropping {n_dropped} titles.")
    if not apply:
        print("Dry run. Pass --apply to save.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="save changes (default is a dry run)")
    parser.add_argument(
        "--keep-primary", action="store_true", help="never drop a primary title, even if a variant is better cased"
    )
    args = parser.parse_args()
    main(args.apply, args.keep_primary)
