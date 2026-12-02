"""
Set the `nusach` attribute on siddur Index records (siddur personalization, phase 1).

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
from sefaria.model import Index  # noqa: E402

# Book title -> nusach key. Only the four books named in the phase 1 plan are tagged;
# the nusach of every other siddur comes from the content team. Do not guess the rest.
NUSACH_BY_BOOK = {
    "The Koren Shalem Siddur; Ashkenaz": "ashkenaz",
    "Siddur Sefard": "sefard",
    "Siddur Edot HaMizrach": "edot",
    "Weekday Siddur Chabad": "chabad",
}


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
