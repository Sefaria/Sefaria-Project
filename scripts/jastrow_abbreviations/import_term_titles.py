"""
Step 2. Add the reviewed abbreviations as English titles on NonUniqueTerms.

Reads the mapping CSV from build_term_mapping.py (rows with include=y) and adds each abbreviation to its
term through the linker editor helper, which normalizes the title, clears the term cache in this process
and records the edit in the linker editor history (so the same edits can later be replayed on prod).

Dry run by default. Run it on the cauldron web pod, not over a port-forward. Afterwards, rebuild the
resolvers and restart the web and tasks pods: other processes keep the old titles in memory.

Usage:
  python import_term_titles.py --mapping mapping.csv                      # print the plan
  python import_term_titles.py --mapping mapping.csv --apply --uid 123 --log added.json
  python import_term_titles.py --undo added.json --apply                   # remove exactly what was added
"""

import argparse
import json
import os
import sys

import django

django.setup()

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import linker_key, read_reviewed_rows  # noqa: E402

from sefaria.helper.linker_editor import (  # noqa: E402
    _normalize_non_unique_term_title,
    add_non_unique_term_titles,
)
from sefaria.model import library  # noqa: E402
from sefaria.model.schema import NonUniqueTerm  # noqa: E402


def plan_additions(by_slug: dict[str, list[str]]) -> dict[str, list[str]]:
    plan = {}
    for slug, abbreviations in sorted(by_slug.items()):
        term = NonUniqueTerm.init(slug)
        if term is None:
            raise ValueError(f"No NonUniqueTerm with slug {slug!r}")
        existing = {linker_key(t) for t in term.get_titles("en") or []}
        new_titles = []
        for abbreviation in abbreviations:
            title = _normalize_non_unique_term_title(abbreviation, "en")
            if title and linker_key(title) not in existing:
                existing.add(linker_key(title))
                new_titles.append(title)
        if new_titles:
            plan[slug] = new_titles
    return plan


def undo(log_path: str, apply: bool) -> None:
    with open(log_path, encoding="utf-8") as fin:
        added = json.load(fin)
    for slug, titles in added.items():
        print(f"{slug}: remove {titles}")
        if apply:
            term = NonUniqueTerm.init(slug)
            for title in titles:
                term.remove_title(title, "en")
            term.save()
            library.refresh_non_unique_term_in_cache(slug)
    print("removed" if apply else "dry run: nothing removed (pass --apply)")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--mapping", help="reviewed CSV from build_term_mapping.py")
    parser.add_argument("--apply", action="store_true", help="write to the DB (default: dry run)")
    parser.add_argument("--uid", type=int, help="staff user id recorded in the linker editor history")
    parser.add_argument("--log", default="jastrow_titles_added.json", help="where to record what was added")
    parser.add_argument("--undo", metavar="LOG", help="remove the titles listed in a log from a previous --apply")
    args = parser.parse_args()

    if args.undo:
        undo(args.undo, args.apply)
        return
    if not args.mapping:
        parser.error("--mapping is required")

    plan = plan_additions(read_reviewed_rows(args.mapping))
    for slug, titles in plan.items():
        print(f"{slug} ({NonUniqueTerm.init(slug).get_primary_title('en')}): + {titles}")
    print(f"{sum(map(len, plan.values()))} new titles on {len(plan)} terms")

    if not args.apply:
        print("dry run: nothing written (pass --apply --uid <id>)")
        return
    if args.uid is None:
        parser.error("--apply needs --uid for the linker editor history")

    added = {}
    for slug, titles in plan.items():
        add_non_unique_term_titles(slug, [{"lang": "en", "text": t} for t in titles], args.uid)
        added[slug] = titles
        # Write as we go so a crash still leaves an accurate undo log.
        with open(args.log, "w", encoding="utf-8") as fout:
            json.dump(added, fout, ensure_ascii=False, indent=1)
    print(f"done; undo log: {args.log}")
    print("next: rebuild resolvers (enqueue_rebuild_linker_resolvers(['en'])) and restart web + tasks pods")


if __name__ == "__main__":
    main()
