"""
Set the `nusach` attribute on siddur Index records (siddur personalization).

The books and their nusach come from SIDDUR_BOOKS in sefaria/helper/siddur.py, the one list of
siddurim. Content has confirmed those tags (2026-12-23). Run it in a one-off copy of a web pod, never
in a serving one: it loads the whole library beside gunicorn and can run the pod out of memory.

Every write goes through Index.save(), so validation runs and the save lifecycle refreshes
the TOC caches on every server. Never write the attribute to Mongo directly.

Books absent from the database are skipped with a message, not an error. Books already
carrying the wanted nusach are left alone.

Usage:
    python scripts/set_siddur_nusach.py            # report what would change
    python scripts/set_siddur_nusach.py --save     # save the changes
"""

import argparse
import os

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "sefaria.settings")
django.setup()

from sefaria.constants.model import NUSACH_KEYS  # noqa: E402
from sefaria.helper.siddur import SIDDUR_BOOKS  # noqa: E402
from sefaria.model import Index  # noqa: E402

# Book title -> nusach key, from the one dict of siddurim.
NUSACH_BY_BOOK = {title: entry["nusach"] for title, entry in SIDDUR_BOOKS.items()}


def set_nusachim(nusach_by_book, save=False, out=print):
    """Returns (changed, skipped) title lists."""
    changed, skipped = [], []
    for title, nusach in nusach_by_book.items():
        if nusach not in NUSACH_KEYS:
            raise ValueError(f"{title}: '{nusach}' is not one of {NUSACH_KEYS}")
        index = Index().load({"title": title})
        if index is None:
            out(f"skip: '{title}' is not in this database")
            skipped.append(title)
            continue
        current = getattr(index, "nusach", None)
        if current == nusach:
            out(f"ok: '{title}' already has nusach '{nusach}'")
            continue
        out(f"{'set' if save else 'would set'}: '{title}' nusach {current!r} -> '{nusach}'")
        if save:
            index.nusach = nusach
            index.save()
        changed.append(title)
    return changed, skipped


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--save", action="store_true", help="save the changes (default: report only)")
    args = parser.parse_args()
    set_nusachim(NUSACH_BY_BOOK, save=args.save)
