"""Verify that the edition grouping in edition_identity_decisions.csv keeps every meaningful version value.

Read-only on Mongo (projects the metadata of `texts`, never `chapter`).

For every version document the script derives, from the decisions CSV alone, the EDITION value and the
EDITION_WORK override of every metadata field (rule below), recombines them and compares with Mongo:

* Meaningful equality is asserted: the recombined value must equal the Mongo value after noise normalisation
  (`canon`). A failure is a lost meaningful value and makes the script exit non-zero.
* Exact (byte) differences that remain are the values deliberately normalised away. They are counted by field and
  by kind, with examples, so the loss is a reviewable list rather than zero by assertion.
* API-visible changes: the legacy APIs render a field as `getattr(version, field, "")` (`Ref.version_list`,
  `text_request_adapter`), so missing and "" look the same, null shows as null. The script counts per field the
  works whose rendered value changes.

Storage rule simulated (the proposal in reports/edition_identity_decisions.md):
* EDITION value of a field = the canonical value shared by MORE THAN HALF of the edition's works (a single-work
  edition: its own value), stored as the most common raw spelling of that canonical value; NULL when no value has
  a majority or the majority is blank. An edition never holds a value most of its works do not have.
* EDITION_WORK override: NULL (inherit) when the work's canonical value equals the edition's; the raw value when it
  differs; '' (explicit "no value", never filled from the edition) when the work is blank and the edition is not.
  Booleans have no '' so a blank boolean under a non-blank edition becomes false (counted).

Usage:
    ./venv/bin/python scripts/relational_text_model/verify_edition_decisions.py \
        [--csv docs/text-data-model/reports/edition_identity_decisions.csv] [--mongo mongodb://localhost:27017] \
        [--db sefaria] [--examples 3]
"""

import argparse
import collections
import csv
import html
import os
import re
import sys
import unicodedata
from urllib.parse import unquote, urlparse

from pymongo import MongoClient

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
DEFAULT_CSV = os.path.join(REPO, "docs", "text-data-model", "reports", "edition_identity_decisions.csv")


class _Missing:
    """The field is absent from the Mongo document."""

    def __repr__(self):
        return "<missing>"


MISSING = _Missing()
BLANK = ("<blank>",)

# Mongo field -> (EDITION column, has an EDITION_WORK override column in the approved schema, kind)
EDITION_FIELDS = {
    "versionSource": ("origin_url", True, "url"),
    "heversionSource": ("origin_url_he", False, "url"),
    "purchaseInformationURL": ("purchase_url", True, "url"),
    "purchaseInformationImage": ("purchase_image_url", True, "url"),
    "versionNotes": ("description", True, "text"),
    "versionNotesInHebrew": ("description_he", True, "text"),
    "license": ("license", False, "text"),
    "versionTitleInHebrew": ("title_he", False, "text"),
    "shortVersionTitle": ("short_title", False, "text"),
    "shortVersionTitleInHebrew": ("short_title_he", False, "text"),
    "digitizedBySefaria": ("is_digitized_by_sefaria", False, "bool"),
}
# fields that must be constant inside one edition (they are the edition's identity)
IDENTITY_FIELDS = ("versionTitle", "actualLanguage", "direction")
PER_WORK_FIELDS = ("status", "priority", "isPrimary", "isSource", "method", "hasManuallyWrappedRefs")
PROJECTION = dict.fromkeys(
    ["title", "language", "languageFamilyName", *EDITION_FIELDS, *IDENTITY_FIELDS, *PER_WORK_FIELDS], 1
)


def is_blank(x):
    return x is MISSING or x is None or (isinstance(x, str) and not x.strip())


def canon_text(s):
    s = unicodedata.normalize("NFKC", html.unescape(s))
    return " ".join(s.split()).casefold()


def canon_url(s):
    s = canon_text(s).strip("'\"")
    s = unquote(s)
    s = re.sub(r"^[a-z]+://", "", s)
    s = re.sub(r"^www\.", "", s)
    return s.rstrip("/")


def canon(x, kind):
    """Canonical form: equal canonical forms differ only by noise."""
    if is_blank(x):
        return BLANK
    if kind == "bool":
        return bool(x)
    if not isinstance(x, str):
        return x
    return canon_url(x) if kind == "url" else canon_text(x)


def form(x):
    if x is MISSING:
        return "missing"
    if x is None:
        return "null"
    if isinstance(x, str) and not x.strip():
        return "empty" if x == "" else "whitespace"
    return "value"


def api_render(x):
    """What getattr(version, field, "") puts in the legacy JSON."""
    return "" if x is MISSING else x


def noise_kind(raw, rec, kind):
    """Classify a difference that canon() treats as noise."""
    if is_blank(raw) and is_blank(rec):
        return f"blank_form:{form(raw)}->{form(rec)}"
    if isinstance(raw, bool) or isinstance(rec, bool) or kind == "bool":
        return f"bool:{form(raw)}->{rec!r}"
    if is_blank(raw):
        return f"blank_filled:{form(raw)}"
    a, b = str(raw), str(rec)
    if a.strip() == b.strip() or " ".join(a.split()) == " ".join(b.split()):
        return "whitespace"
    if html.unescape(a) == html.unescape(b):
        return "html_escaping"
    if a.casefold() == b.casefold():
        return "case"
    if kind == "url":
        return "url_form(scheme/www/slash/percent-encoding)"
    if unicodedata.normalize("NFKC", a) == unicodedata.normalize("NFKC", b):
        return "unicode_normalisation"
    return "other_noise(case+whitespace+escaping)"


def pick_edition_value(raws, kind):
    """Return (stored edition value or None, canonical edition value)."""
    by_canon = collections.defaultdict(list)
    for r in raws:
        by_canon[canon(r, kind)].append(r)
    best = sorted(by_canon.items(), key=lambda kv: (-len(kv[1]), kv[0] is BLANK, repr(kv[0])))[0]
    c, members = best
    if c is BLANK or (len(raws) > 1 and len(members) * 2 <= len(raws)):
        return None, BLANK
    spellings = collections.Counter(repr(m) for m in members)
    top = sorted(spellings.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
    return next(m for m in members if repr(m) == top), c


def load_language_codes():
    sys.path.insert(0, REPO)
    from sefaria.constants import model as constants  # noqa: PLC0415 - optional dependency on the repo package

    return constants.LANGUAGE_CODES


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--csv", default=DEFAULT_CSV)
    ap.add_argument("--mongo", default="mongodb://localhost:27017")
    ap.add_argument("--db", default="sefaria")
    ap.add_argument("--examples", type=int, default=3)
    args = ap.parse_args()

    rows = list(csv.DictReader(open(args.csv, newline="")))
    db = MongoClient(args.mongo)[args.db]
    docs = {str(d["_id"]): d for d in db.texts.find({}, PROJECTION)}
    index_titles = {d["title"] for d in db.index.find({}, {"title": 1})}
    lang_codes = load_language_codes()

    failures = []
    # 1. coverage: every Mongo version exactly once; orphans marked, not migrated
    ids = collections.Counter(r["version_id"] for r in rows)
    dup = [i for i, n in ids.items() if n > 1]
    missing = sorted(set(docs) - set(ids))
    extra = sorted(set(ids) - set(docs))
    orphan_rows = [r for r in rows if r["decision"] == "not_migrated"]
    wrong_orphans = [r["version_id"] for r in orphan_rows if docs.get(r["version_id"], {}).get("title") in index_titles]
    unmarked_orphans = [
        r["version_id"]
        for r in rows
        if r["decision"] != "not_migrated" and docs.get(r["version_id"], {}).get("title") not in index_titles
    ]
    for name, bad in [
        ("duplicate rows", dup),
        ("Mongo versions missing from CSV", missing),
        ("CSV rows not in Mongo", extra),
        ("orphan rows that have an index", wrong_orphans),
        ("orphans not marked", unmarked_orphans),
    ]:
        if bad:
            failures.append(f"{name}: {len(bad)} e.g. {bad[:3]}")
    for r in rows:
        d = docs.get(r["version_id"])
        if d and (d["title"], d["versionTitle"], d["language"]) != (r["index_title"], r["versionTitle"], r["language"]):
            failures.append(f"row does not match Mongo: {r['version_id']}")

    migrated = [r for r in rows if r["decision"] != "not_migrated" and r["version_id"] in docs]
    editions = collections.defaultdict(list)
    for r in migrated:
        editions[r["edition_group_key"]].append(docs[r["version_id"]])

    # 2. identity: constant per edition, one row per (edition, work), legacy key unchanged
    for key, vs in editions.items():
        for f in IDENTITY_FIELDS:
            if len({v.get(f) for v in vs}) > 1:
                failures.append(f"{f} varies inside edition {key!r}")
        if len({v["title"] for v in vs}) != len(vs):
            failures.append(f"work twice in edition {key!r}")
        for v in vs:
            if v["language"] != ("he" if v["direction"] == "rtl" else "en"):
                failures.append(f"language not derivable from direction: {v['_id']}")
    per_work_legacy = collections.Counter((v["title"], v["versionTitle"], v["language"]) for v in docs.values())
    if max(per_work_legacy.values()) > 1:
        failures.append("legacy key (title, versionTitle, language) not unique")

    # 3. edition-level fields
    stats = {}
    for field, (column, has_override_col, kind) in EDITION_FIELDS.items():
        s = stats[field] = {
            "column": column,
            "has_override_column": has_override_col,
            "overrides_value": 0,
            "overrides_explicit_none": 0,
            "editions_with_overrides": 0,
            "exact": 0,
            "normalised": collections.Counter(),
            "examples": collections.defaultdict(list),
            "api_visible_changes": 0,
        }
        for key, vs in editions.items():
            raws = [v.get(field, MISSING) for v in vs]
            ed_value, ed_canon = pick_edition_value(raws, kind)
            had = False
            for v, raw in zip(vs, raws):
                c = canon(raw, kind)
                if c == ed_canon:
                    override = None
                elif c is BLANK:
                    override = False if kind == "bool" else ""
                    s["overrides_explicit_none"] += 1
                    had = True
                else:
                    override = raw
                    s["overrides_value"] += 1
                    had = True
                rec = override if override is not None else ed_value
                rec = MISSING if rec is None or rec == "" else rec
                if canon(rec, kind) != c and not (kind == "bool" and c is BLANK and rec is False):
                    failures.append(f"LOST {field} on {v['_id']} ({v['title']}): {raw!r} -> {rec!r}")
                    continue
                if rec is raw or (type(rec) is type(raw) and rec == raw):
                    s["exact"] += 1
                    continue
                k = noise_kind(raw, rec, kind)
                s["normalised"][k] += 1
                if len(s["examples"][k]) < args.examples:
                    s["examples"][k].append(f"{v['title']} <{v['versionTitle']}>: {raw!r} -> {rec!r}")
                if api_render(raw) != api_render(rec):
                    s["api_visible_changes"] += 1
            s["editions_with_overrides"] += had

    # 4. languageFamilyName: derived from actualLanguage unless an override is stored
    lfn_overrides = []
    for vs in editions.values():
        for v in vs:
            derived = lang_codes.get(v["actualLanguage"]) or lang_codes[v["language"]]
            if v["languageFamilyName"] != derived:
                lfn_overrides.append(
                    f"{v['title']} <{v['versionTitle']}> {v['actualLanguage']}: "
                    f"stored {v['languageFamilyName']!r}, derived {derived!r}"
                )

    # 5. per-work fields (own EDITION_WORK columns)
    per_work = collections.Counter()
    for vs in editions.values():
        for v in vs:
            st = v.get("status", MISSING)
            is_locked = st == "locked"
            if st not in (MISSING, None, "locked"):
                failures.append(f"unexpected status {st!r} on {v['_id']}")
            if st is None:
                per_work["status null -> missing (is_locked false; API '' instead of null)"] += 1
            if is_locked != (st == "locked"):
                failures.append(f"LOST status on {v['_id']}")
            pr = v.get("priority", MISSING)
            if pr is not MISSING and not isinstance(pr, (int, float)):
                failures.append(f"non-numeric priority on {v['_id']}")
            for f in ("isPrimary", "isSource"):
                if not isinstance(v.get(f), bool):
                    failures.append(f"{f} not bool on {v['_id']}")

    # 6. source URL placement over multi-work editions and over raw (versionTitle, language) groups
    def url_shape(vs):
        vals = [canon(v.get("versionSource", MISSING), "url") for v in vs]
        real = [x for x in vals if x is not BLANK]
        if not real:
            return "no_url"
        cnt = collections.Counter(real)
        if len(cnt) == 1:
            return "one_url" if len(real) == len(vals) else "one_url_plus_blanks"
        if cnt.most_common(1)[0][1] * 2 > len(vals):
            return "dominant_url_plus_per_work_exceptions"
        if max(cnt.values()) == 1:
            return "every_work_own_url"
        return "mixed_no_majority"

    raw_groups = collections.defaultdict(list)
    for r in migrated:
        d = docs[r["version_id"]]
        raw_groups[(d["versionTitle"], d["actualLanguage"])].append(d)
    shape_ed = collections.Counter(url_shape(vs) for vs in editions.values() if len(vs) > 1)
    shape_raw = collections.Counter(url_shape(vs) for vs in raw_groups.values() if len(vs) > 1)
    works_by_shape = collections.Counter()
    for vs in editions.values():
        if len(vs) > 1:
            works_by_shape[url_shape(vs)] += len(vs)

    # report
    dec = collections.Counter(r["decision"] for r in rows)
    print(f"versions in Mongo: {len(docs)}; CSV rows: {len(rows)}; decisions: {dict(dec)}")
    print(
        f"(versionTitle, actualLanguage) groups: {len(raw_groups)} -> editions: {len(editions)} "
        f"(multi-work editions: {sum(len(vs) > 1 for vs in editions.values())})"
    )
    print()
    print("Edition-level fields: overrides needed and values normalised away")
    hdr = (
        "field",
        "column",
        "override col?",
        "value ovr",
        "explicit-none ovr",
        "editions w/ ovr",
        "exact",
        "normalised",
        "API-visible",
    )
    print(" | ".join(hdr))
    for field, s in stats.items():
        print(
            " | ".join(
                str(x)
                for x in (
                    field,
                    s["column"],
                    "yes" if s["has_override_column"] else "NO",
                    s["overrides_value"],
                    s["overrides_explicit_none"],
                    s["editions_with_overrides"],
                    s["exact"],
                    sum(s["normalised"].values()),
                    s["api_visible_changes"],
                )
            )
        )
    print()
    print("Normalised away (field / kind / count / examples):")
    for field, s in stats.items():
        for k, n in s["normalised"].most_common():
            print(f"  {field} / {k} / {n}")
            for e in s["examples"][k]:
                print(f"      e.g. {e}")
    print()
    print(f"languageFamilyName not derivable from actualLanguage (needs a stored value): {len(lfn_overrides)}")
    for e in lfn_overrides:
        print(f"  {e}")
    print("Per-work fields normalised:", dict(per_work) or "none")
    print()
    print("Source URL shape, multi-work editions:", dict(shape_ed.most_common()))
    print("  works in those editions by shape:", dict(works_by_shape.most_common()))
    print(
        "Source URL shape, multi-work (versionTitle, language) groups before splitting:", dict(shape_raw.most_common())
    )
    print()
    if failures:
        print(f"FAILED: {len(failures)} problems")
        for f in failures[:50]:
            print("  " + f)
        sys.exit(1)
    print(
        "OK: every meaningful value is recoverable from edition value + edition_work override; "
        "all exact differences are listed above as normalised noise."
    )


if __name__ == "__main__":
    main()
