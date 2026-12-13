"""Text availability: MongoDB's stored version state against Postgres, classified (step 4, domain `availability`).

For every jagged-array leaf of every index (or `--titles`), three per-segment count arrays (`availableTexts`) per
language bucket (en / he):

* stored: the `vstate` document in MongoDB (what the site serves today);
* recount: the same VersionState computation run now over the versions in MongoDB (nothing is saved);
* pg: the counts Postgres serves (text_model.repository.availability, from placements and chunk-editions).

Each leaf is classified:

* `identical`: stored == pg;
* `stale_stored_state`: stored != recount and recount == pg: MongoDB's stored state is out of date with its own text;
  Postgres has the truth;
* `placeholder_shape`: recount != pg, but they are equal once trailing zero positions and empty sections are
  dropped: positions that hold only empty placeholders in some version (not migrated, complete-model.md 4.1) are
  counted as zeros by MongoDB and do not exist in Postgres;
* `whitespace_counted`: as above after also reading positions whose only text is whitespace as empty (MongoDB's mask
  counts a whitespace-only string as text; it was not migrated);
* `placeholder_wrong_depth`: as `placeholder_shape`, for an empty placeholder at another depth than the node's
  segments (an empty list where a segment belongs, an empty string where a section belongs: Ein Ayah, Lishkat
  HaSofer, Beur HaRe'em on Midrash Lekach Tov): MongoDB's mask gives that position a 0 or an empty list in the other
  shape; equal once every 0 and empty list is read as "nothing here". No text is involved;
* `stale_and_placeholder`: stored != recount, and recount and pg differ only as in the classes above;
* `different`: anything else (a loader loss or a bug; listed with examples).

Read-only on both stores (every MongoDB write is blocked). Run with the default (MongoDB) backend:

    ./venv/bin/python scripts/relational_text_model/check_availability.py --report docs/text-data-model/reports/availability_check.md
    ./venv/bin/python scripts/relational_text_model/check_availability.py --titles "Genesis,Berakhot"
"""

import argparse
import copy
import json
import sys
import time
from collections import Counter, defaultdict

import django

django.setup()

from sefaria.datatype.jagged_array import JaggedTextArray  # noqa: E402
from sefaria.model import IndexSet, VersionSet, library  # noqa: E402
from sefaria.model.tests.parity_harness import read_only  # noqa: E402
from sefaria.model.version_state import VersionState, postgres_state_content  # noqa: E402
from sefaria.system.database import db  # noqa: E402
from text_model.repository import library_docs, text_content  # noqa: E402

LANGS = ("en", "he")


def strip_trailing(a):
    if isinstance(a, list):
        items = [strip_trailing(x) for x in a]
        while items and items[-1] in (0, []):
            items.pop()
        return items
    return a


def mongo_recount(index):
    """VersionState's own computation over the versions in MongoDB, without loading or saving a state document."""
    vs = VersionState.__new__(VersionState)
    vs.index = index
    vs._versions = {lang: list(VersionSet({"title": index.title, "language": lang})) for lang in LANGS}
    vs.flags = {}
    vs.is_new_state = False
    content = index.nodes.create_content(lambda n: {})
    vs.content = index.nodes.visit_content(vs._content_node_visitor, content)
    return vs


def whitespace_counts(index, leaf):
    """{lang: Counter(raw position -> number of versions whose string there is whitespace only)}: MongoDB's mask
    counts such a string as text; it was not migrated."""
    out = {}
    for lang in LANGS:
        blank = Counter()
        for v in VersionSet({"title": index.title, "language": lang}):
            try:
                arr = JaggedTextArray(v.content_node(leaf))
            except Exception:  # noqa: BLE001 -- a version without this node
                continue
            for pos, s in arr.flatten_to_array_with_indices():
                if isinstance(s, str) and s and not s.strip():
                    blank[tuple(p - 1 for p in pos)] += 1  # the helper counts from 1
        out[lang] = blank
    return out


def nothing_here(a):
    """A count array with every 0 and every empty list read as "nothing here" (then trailing ones dropped)."""
    if isinstance(a, list):
        items = [nothing_here(x) for x in a]
        while items and items[-1] == []:
            items.pop()
        return items
    return [] if a in (0, None) else a


def subtract_counts(a, blank, prefix=()):
    if isinstance(a, list):
        return [subtract_counts(x, blank, (*prefix, i)) for i, x in enumerate(a)]
    return a - blank.get(prefix, 0)


def leaves(index):
    return [n for n in index.nodes.get_leaf_nodes() if not n.is_virtual]


def check_index(title, counts, examples, details):
    index = library.get_index(title)
    stored_doc = db.vstate.find_one({"title": title}) or {}
    stored_vs = VersionState.__new__(VersionState)
    stored_vs.index = index
    stored_vs.content = stored_doc.get("content", {})
    recount = mongo_recount(index)
    reader = library_docs.Reader()
    work = reader.fetch("SELECT work_id FROM work WHERE title = %s", (title,))
    if not work:
        counts["work_missing_in_pg"] += 1
        return
    layout = text_content.work_layout(reader, work[0][0])
    pg_content, pg_first = postgres_state_content(reader, index, layout, None, True)
    pg_vs = VersionState.__new__(VersionState)
    pg_vs.index = index
    pg_vs.content = pg_content
    stored_first = stored_doc.get("first_section_ref")
    if stored_first != pg_first:
        counts["first_section_ref_differs"] += 1
        examples["first_section_ref_differs"].append(f"{title}: stored {stored_first!r} pg {pg_first!r}")
    for leaf in leaves(index):
        for lang in LANGS:
            key = f"_{lang}"
            try:
                stored = stored_vs.content_node(leaf)[key]["availableTexts"]
            except Exception:  # noqa: BLE001
                stored = None
            mongo = recount.content_node(leaf)[key]["availableTexts"]
            pg = pg_vs.content_node(leaf)[key]["availableTexts"]
            name = f"{leaf.full_title('en')} [{lang}]"
            if stored == pg:
                counts["identical"] += 1
                continue
            stale = stored != mongo
            if mongo == pg:
                cls = "stale_stored_state"
            elif strip_trailing(mongo) == strip_trailing(pg):
                cls = "stale_and_placeholder" if stale else "placeholder_shape"
            else:
                blanks = whitespace_counts(index, leaf)[lang]
                if blanks and strip_trailing(subtract_counts(mongo, blanks)) == strip_trailing(pg):
                    cls = "stale_and_placeholder" if stale else "whitespace_counted"
                elif nothing_here(mongo) == nothing_here(pg):
                    cls = "stale_and_placeholder" if stale else "placeholder_wrong_depth"
                else:
                    cls = "different"
            counts[cls] += 1
            if len(examples[cls]) < 12:
                examples[cls].append(name)
            if cls in ("stale_stored_state", "stale_and_placeholder", "different"):
                details.append(
                    {
                        "leaf": name,
                        "class": cls,
                        "stored": stored,
                        "recount": mongo,
                        "pg": pg,
                    }
                )


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--titles", help="comma-separated index titles (default: every index)")
    parser.add_argument("--report", help="write a markdown report here")
    parser.add_argument("--details", help="write the non-identical leaves (JSON lines) here")
    args = parser.parse_args()
    titles = args.titles.split(",") if args.titles else sorted(i.title for i in IndexSet() if i.title != "Sheet")
    counts, examples, details = Counter(), defaultdict(list), []
    started = time.time()
    with read_only():
        for n, title in enumerate(titles, 1):
            try:
                check_index(title, counts, examples, details)
            except Exception as e:  # noqa: BLE001 -- one bad index must not stop the pass
                counts["check_failed"] += 1
                examples["check_failed"].append(f"{title}: {type(e).__name__}: {str(e)[:200]}")
            if n % 200 == 0:
                print(f"{n}/{len(titles)} {dict(counts)}", file=sys.stderr, flush=True)
    lines = [
        "# Availability check: MongoDB's stored version state against Postgres",
        "",
        f"Generated {time.strftime('%Y-%m-%d %H:%M')} by `scripts/relational_text_model/check_availability.py` in "
        f"{(time.time() - started) / 60:.1f} min over {len(titles)} indexes; one row per jagged-array leaf and "
        "language bucket (en / he). Classes are explained in the script's docstring.",
        "",
        "| Class | Leaves x buckets | Examples |",
        "|---|---:|---|",
    ]
    for cls, n in counts.most_common():
        ex = "<br>".join(e.replace("|", "/") for e in examples.get(cls, [])[:8])
        lines.append(f"| `{cls}` | {n:,} | {ex} |")
    text = "\n".join(lines) + "\n"
    print(text)
    if args.report:
        with open(args.report, "w", encoding="utf-8") as f:
            f.write(text)
    if args.details:
        with open(args.details, "w", encoding="utf-8") as f:
            for d in details:
                f.write(json.dumps(d, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
