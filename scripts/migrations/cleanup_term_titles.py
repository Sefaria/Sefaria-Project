"""
Clean up NonUniqueTerm titles so each term keeps one title per linker lookup key.

The linker normalizes input text (get_linker_normalizer: unidecode, html, double-space, and for Hebrew maqaf and
cantillation) and then matches titles case-insensitively. So "Shulḥan Arukh", "Shulhan Arukh" and "SHULHAN ARUKH" are
one lookup key, and a title the normalizer would change (e.g. "Joël", "הגהות הגרי״ב") can never match as written.

For each term and language, titles are grouped by casefold(normalize(title)) and each group is reduced to:
  - the primary title, unchanged, if it is in the group. If the primary isn't in normalized form, the best-cased
    normalized variant is also kept as an alt title, so the term stays matchable.
  - otherwise one title, in normalized form, chosen by casing:
      1. not ALL CAPS (unless every variant is)                  "Shmot" over "SHMOT"
      2. first letter uppercase                                  "Vayikra" over "vaYikra"
      3. more words starting with an uppercase letter            "Lech L'cha" over "Lech l'Cha"
      4. most uppercase letters                                  "Rosh HaShana" over "Rosh Hashana"
      5. earliest in the term's title list
    A title that is already in normalized form is preferred over all of these, so it's kept as is.

Dry run by default; pass --apply to save.

Usage:
    ./run scripts/migrations/cleanup_term_titles.py            # dry run
    ./run scripts/migrations/cleanup_term_titles.py --apply
"""

import argparse
from collections import defaultdict

import django

django.setup()

from sefaria.model.linker.linker_entity_recognizer import get_linker_normalizer  # noqa: E402
from sefaria.model.linker.match_template import normalize_title_key  # noqa: E402
from sefaria.model.schema import NonUniqueTermSet  # noqa: E402

# a dropped title's attrs we don't silently lose: report them so they can be checked by hand
REPORTED_ATTRS = ("transliteration", "disambiguation", "presentation", "fromTerm")

_normalizers = {}


def normalize(text: str, lang: str) -> str:
    if lang not in _normalizers:
        _normalizers[lang] = get_linker_normalizer(lang)
    return _normalizers[lang].normalize(text).strip()


def is_all_caps(text: str) -> bool:
    cased = [c for c in text if c.isupper() or c.islower()]
    return len(cased) > 1 and all(c.isupper() for c in cased)


def first_letter_is_upper(text: str) -> bool:
    return next((c.isupper() for c in text if c.isalpha()), False)


def casing_rank(i: int, text: str) -> tuple:
    return (
        is_all_caps(text),
        not first_letter_is_upper(text),
        -sum(first_letter_is_upper(word) for word in text.split()),
        -sum(c.isupper() for c in text),
        i,
    )


def cleanup_titles(titles: list[dict]) -> tuple[list[dict], list[str]]:
    """
    @return: (new titles list, human-readable list of changes)
    """
    groups = defaultdict(list)
    for i, title in enumerate(titles):
        norm = normalize(title["text"], title["lang"])
        groups[(title["lang"], normalize_title_key(norm))].append((i, title, norm))

    out = []  # (sort position, title dict)
    changes = []
    for members in groups.values():
        primary = next(((i, t, n) for i, t, n in members if t.get("primary")), None)
        # prefer a title that's already normalized, so it is kept as is rather than rewritten
        best_i, best, best_norm = min(members, key=lambda m: (m[1]["text"] != m[2], *casing_rank(m[0], m[2])))
        normalized_best = {**{k: v for k, v in best.items() if k != "primary"}, "text": best_norm}
        kept_best = True
        if primary is not None:
            primary_i, primary_title, primary_norm = primary
            out.append((primary_i, dict(primary_title)))
            if primary_title["text"] != primary_norm:
                # the primary isn't matchable as written: keep a normalized alt right after it
                out.append((primary_i + 0.5, normalized_best))
            else:
                kept_best = False
        else:
            out.append((best_i, normalized_best))

        if kept_best and best.get("primary"):
            changes.append(f"add {best_norm!r} (normalized copy of primary {best['text']!r})")
        elif kept_best and best["text"] != best_norm:
            changes.append(f"normalize {best['text']!r} -> {best_norm!r}")
        for i, title, _ in members:
            if title.get("primary") or (kept_best and i == best_i):
                continue
            lost = {a: title[a] for a in REPORTED_ATTRS if a in title}
            lost_str = f"  [dropped title had attrs {lost}]" if lost else ""
            changes.append(f"drop {title['text']!r}{lost_str}")

    return [title for _, title in sorted(out, key=lambda x: x[0])], changes


def main(apply: bool):
    n_terms = 0
    n_before = n_after = 0
    for term in NonUniqueTermSet():
        new_titles, changes = cleanup_titles(term.titles)
        n_before += len(term.titles)
        n_after += len(new_titles)
        if new_titles == term.titles:
            continue
        n_terms += 1
        for change in changes:
            print(f"{term.slug}: {change}")
        if apply:
            term.set_titles(new_titles)
            term.save()
    verb = "Updated" if apply else "Would update"
    print(f"\n{verb} {n_terms} terms. Titles: {n_before} -> {n_after} ({n_before - n_after} removed).")
    if not apply:
        print("Dry run. Pass --apply to save.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="save changes (default is a dry run)")
    main(parser.parse_args().apply)
