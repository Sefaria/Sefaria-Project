# ruff: noqa: C408, UP004
"""
Regenerate a segment-level mapping between the two Sefaria editions of the Tosefta
(Lieberman -> Vilna).  READ-ONLY: this script only reads Version/Index documents from
Mongo.  It saves nothing, posts no links and writes only the CSV files named below.

Based on the original (years-old) ``CompareBreaks`` / ``map_tosefta`` code by the owner.
``CompareBreaks`` is kept as written (plus the raw-string regex fix and an optional
diff timeout).  What changed:

* Index titles are now ``Tosefta X`` (Vilna) and ``Tosefta X (Lieberman)``; the pairs are
  enumerated from the library instead of being hard-coded.
* Chapter correspondence is data driven: for each Lieberman chapter we find the Vilna
  chapter(s) whose text overlaps it (character n-gram containment), instead of the
  hard-coded Shabbat special case.  One chapter <-> several chapters (and a chapter whose
  halves belong to two chapters) fall out of the same rule.
* Text is normalised before diffing (HTML, nikud, punctuation, the two marker characters).
* Every row gets a quality score.

Usage (from the repo root):
    DJANGO_SETTINGS_MODULE=sefaria.settings ./venv/bin/python scripts/relational_text_model/tosefta_mapping.py \
        [--only Shabbat Eruvin ...] [--out CSV] [--chapters-out CSV]
"""

import argparse
import csv
import html
import os
import re
import sys
import unicodedata
from collections import defaultdict

import diff_match_patch as dmp

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
DEFAULT_OUT = os.path.join(REPO, "docs/text-data-model/reports/tosefta_mapping_regenerated.csv")
DEFAULT_CHAPTERS_OUT = os.path.join(REPO, "docs/text-data-model/reports/tosefta_mapping_chapters.csv")

DIFF_TIMEOUT = 5.0  # owner used dmp's default (1s); larger chapters can need more


class CompareBreaks(object):
    def __init__(self, a, b, markers=["α", "β"]):  # noqa: B006 (kept as the owner wrote it)
        # a, b: lists of strings (sections
        # markers: pair of chars that aren't contained in the strings
        assert all(x not in y for x in markers for y in a + b), "markers should not be in text"
        assert len(markers) == 2 and markers[0] != markers[1], "markers should be two different charts"
        self.a = a
        self.b = b
        self._marker_a = markers[0]
        self._marker_b = markers[1]

    def insert_break_marks(self):
        # returns the a list with markers of b division.
        # e.g. for a = ['foo bar', 'foo bar', 'foo bar'], b = ['foo bar foo', 'bar foo bar']
        # returns ['β1βfoo bar', 'foo β2βbar', 'foo bar']
        a_text = self._marker_a.join(self.a)
        b_text = self._marker_b.join(self.b)
        differ = dmp.diff_match_patch()
        differ.Diff_Timeout = DIFF_TIMEOUT
        compared = differ.diff_main(a_text, b_text)
        a = []
        for status, word in compared:
            if status < 1:
                a.append(word)
            for _ in range(word.count(self._marker_b)):
                a.append(self._marker_b)
        a = "".join(a)
        a = re.sub(f"{self._marker_b} *{self._marker_a}", f"{self._marker_a}{self._marker_b}", a)
        z = zip(
            [f"{self._marker_b}{i + 1}{self._marker_b}" for i in range(len(a.split(self._marker_b)))],
            a.split(self._marker_b),
        )
        a = "".join([x for y in z for x in y])
        a = a.split(self._marker_a)
        return a

    def create_mapping(self):
        # returns dict with a indexes (starting by 1) as keys and set of indexes in b as values
        # e.g. for a = ['foo bar', 'foo bar', 'foo bar'], b = ['foo bar foo', 'bar foo bar']
        # returns {1: {1}, 2: {1, 2}, 3:{2}}
        map = {}  # noqa: A001
        b = 1
        for i, section in enumerate(self.insert_break_marks(), 1):
            map[i] = set()
            if not section.startswith(self._marker_b):
                map[i].add(int(b))
            for b in re.findall(rf"{self._marker_b}(\d+){self._marker_b}", section):
                map[i].add(int(b))
        return map


# ----------------------------------------------------------------------------------------
# text normalisation
# ----------------------------------------------------------------------------------------
_TAG = re.compile(r"<.*?>", re.S)
_NIKUD = re.compile("[֑-ׇ]")
_MARKERS = "αβ"
# Lieberman prints Erfurt chapter-start marks inside the text ("פ ג בכי ע" = chapter 3 in Erfurt MS).  They are
# apparatus, not text, and (when left in) pull the start of the mapped Vilna range one segment too early.
_ERFURT_MARK = re.compile(r"\bפי?\s+\S{1,3}\s+בכי\s+ע\b")


def normalize(text):
    """HTML, entities, nikud/cantillation, punctuation and marker chars removed; whitespace collapsed."""
    if not text:
        return ""
    text = html.unescape(_TAG.sub(" ", text))
    text = _NIKUD.sub("", text)
    text = text.replace("־", " ")  # maqaf
    out = []
    for ch in text:
        cat = unicodedata.category(ch)
        if ch in _MARKERS:
            out.append(" ")
        elif cat[0] in "LN":
            out.append(ch)
        else:
            out.append(" ")
    return re.sub(r"\s+", " ", _ERFURT_MARK.sub(" ", "".join(out))).strip()


# ----------------------------------------------------------------------------------------
# data access (read only)
# ----------------------------------------------------------------------------------------
def enumerate_pairs():
    """Return [(masechet, vilna_title, lieberman_title)] from the library."""
    from sefaria.model import IndexSet

    lieb = [
        i.title
        for i in IndexSet(
            {"categories.0": "Tosefta", "categories.1": "Lieberman Edition", "categories.2": {"$ne": "Commentary"}}
        )
    ]
    vilna = [
        i.title
        for i in IndexSet(
            {"categories.0": "Tosefta", "categories.1": "Vilna Edition", "categories.2": {"$ne": "Commentary"}}
        )
    ]

    def key(t):  # titles differ in apostrophes/spelling in a few places (e.g. "Ta'anit" vs "Taanit")
        return re.sub(r"[^a-z]", "", t.lower().replace("kattan", "katan"))

    vby = {key(t): t for t in vilna}
    pairs = []
    for lt in sorted(lieb):
        m = re.fullmatch(r"Tosefta (.+) \(Lieberman\)", lt)
        assert m, lt
        vt = vby.get(key("Tosefta " + m.group(1)))
        assert vt, f"no Vilna index for {lt}"
        pairs.append((m.group(1), vt, lt))
    return pairs


def primary_he_version(title):
    """Return (versionTitle, chapters list) for the primary (else first) Hebrew version of an index."""
    from sefaria.model import VersionSet

    versions = list(VersionSet({"title": title, "language": "he"}))
    assert versions, f"no Hebrew version for {title}"
    versions.sort(
        key=lambda v: (
            not getattr(v, "isPrimary", False),
            getattr(v, "priority", None) is None,
            getattr(v, "priority", 0) or 0,
        )
    )
    v = versions[0]
    return v.versionTitle, v.chapter


def flatten_chapter(chapter):
    """A chapter node -> list of segment strings (depth-2 text; deeper lists flattened)."""
    if chapter is None:
        return []
    if isinstance(chapter, str):
        return [chapter]
    out = []
    for x in chapter:
        out.extend(flatten_chapter(x) if isinstance(x, list) else [x or ""])
    return out


def chapter_segments(chapters):
    """{chapter number (1-based): [raw segment strings]} skipping chapters that are entirely empty."""
    res = {}
    for i, ch in enumerate(chapters, 1):
        segs = flatten_chapter(ch)
        if any(s and s.strip() for s in segs):
            res[i] = segs
    return res


# ----------------------------------------------------------------------------------------
# chapter correspondence
# ----------------------------------------------------------------------------------------
NGRAM = 6
MIN_L_CONTAINMENT = 0.15  # fraction of the Lieberman chapter found in a Vilna chapter
MIN_V_CONTAINMENT = 0.30  # ... or fraction of the Vilna chapter found in the Lieberman chapter
MIN_BEST = 0.10  # best containment below this: no corresponding chapter


def ngrams(norm_texts):
    s = "".join(norm_texts).replace(" ", "")
    return {s[i : i + NGRAM] for i in range(len(s) - NGRAM + 1)}


def chapter_windows(lieb, vilna):
    """
    lieb, vilna: {chapter: [normalised segments]}.
    Returns {lieb chapter: dict(window=[vilna chapters] , best=(vch, cL, cV))} using containment of
    character n-grams; the window is the contiguous run of Vilna chapters around the best match that
    each pass one of the two containment thresholds.  Empty window = no corresponding chapter.
    """
    lg = {c: ngrams(t) for c, t in lieb.items()}
    vg = {c: ngrams(t) for c, t in vilna.items()}
    vchs = sorted(vilna)
    res = {}
    for lc, ls in lg.items():
        scores = {}
        for vc in vchs:
            vs = vg[vc]
            if not ls or not vs:
                scores[vc] = (0.0, 0.0)
                continue
            inter = len(ls & vs)
            scores[vc] = (inter / len(ls), inter / len(vs))
        if not scores:
            res[lc] = dict(window=[], best=None, scores=scores)
            continue
        best = max(vchs, key=lambda v: scores[v][0] + scores[v][1])
        if scores[best][0] < MIN_BEST:
            res[lc] = dict(window=[], best=(best,) + scores[best], scores=scores)
            continue
        ok = lambda v: scores[v][0] >= MIN_L_CONTAINMENT or scores[v][1] >= MIN_V_CONTAINMENT  # noqa: E731
        window = [best]
        i = vchs.index(best)
        j = i - 1
        while j >= 0 and ok(vchs[j]) and vchs[j] == window[0] - 1:
            window.insert(0, vchs[j])
            j -= 1
        j = i + 1
        while j < len(vchs) and ok(vchs[j]) and vchs[j] == window[-1] + 1:
            window.append(vchs[j])
            j += 1
        res[lc] = dict(window=window, best=(best,) + scores[best], scores=scores)
    return res


# ----------------------------------------------------------------------------------------
# scoring
# ----------------------------------------------------------------------------------------
_differ = dmp.diff_match_patch()
_differ.Diff_Timeout = 1.0


MIN_RUN = 4  # equal runs shorter than this (chars) are chance matches and are not counted


def match_chars(a, b):
    """Number of characters of a that sit in common runs (>= MIN_RUN) of a character diff of a and b.

    No diff_cleanupSemantic here: it deletes an equality that is smaller than the edits around it, so a
    Lieberman segment that is embedded in a much longer Vilna segment would score 0.
    """
    if not a or not b:
        return 0
    d = _differ.diff_main(a, b)
    return sum(len(t) for op, t in d if op == 0 and len(t) >= MIN_RUN)


def score_pair(a, b):
    """(ratio, l_coverage, v_coverage) between two normalised strings."""
    m = match_chars(a, b)
    if not a or not b:
        return 0.0, 0.0, 0.0
    return 2 * m / (len(a) + len(b)), m / len(a), m / len(b)


# ----------------------------------------------------------------------------------------
# main mapping
# ----------------------------------------------------------------------------------------
def fmt_vilna(vtitle, flat, idxs):
    """flat: list of (chapter, seg index 1-based); idxs: sorted 1-based indexes into flat."""
    lo, hi = flat[min(idxs) - 1], flat[max(idxs) - 1]
    if lo == hi:
        return f"{vtitle} {lo[0]}:{lo[1]}"
    if lo[0] == hi[0]:
        return f"{vtitle} {lo[0]}:{lo[1]}-{hi[1]}"
    return f"{vtitle} {lo[0]}:{lo[1]}-{hi[0]}:{hi[1]}"


def add_group_scores(rows, lieb_norm, vilna_norm):
    """
    Many Vilna segments are coarser than Lieberman's, so one Vilna segment is often the target of several
    Lieberman segments and the per-row ratio is depressed by the extra text.  Group consecutive rows whose
    Vilna spans overlap and score the concatenated Lieberman text of the group against the union of their
    Vilna spans: this is the fairer alignment-quality measure (``group_score``).
    """
    vflat = [(c, k) for c in sorted(vilna_norm) for k in range(1, len(vilna_norm[c]) + 1)]
    pos = {ck: i for i, ck in enumerate(vflat)}
    groups = []
    for r in rows:
        if r["_vlo"] is None:
            continue
        lo, hi = pos[r["_vlo"]], pos[r["_vhi"]]
        if groups and lo <= groups[-1]["hi"]:
            g = groups[-1]
            g["lo"], g["hi"] = min(g["lo"], lo), max(g["hi"], hi)
            g["rows"].append(r)
        else:
            groups.append(dict(lo=lo, hi=hi, rows=[r]))
    for g in groups:
        ltxt = " ".join(
            lieb_norm[int(r["lieberman_ref"].rsplit(" ", 1)[1].split(":")[0])][
                int(r["lieberman_ref"].rsplit(":", 1)[1]) - 1
            ]
            for r in g["rows"]
        )
        vtxt = " ".join(vilna_norm[c][k - 1] for c, k in vflat[g["lo"] : g["hi"] + 1])
        gs = round(score_pair(ltxt, vtxt)[0], 4)
        for r in g["rows"]:
            r["group_score"] = gs
            r["group_size"] = len(g["rows"])


def map_tosefta(masechet, vtitle, ltitle):
    """Lieberman -> Vilna for one tractate. Returns (rows, chapter_rows, info)."""
    lver, lchaps = primary_he_version(ltitle)
    vver, vchaps = primary_he_version(vtitle)
    lraw, vraw = chapter_segments(lchaps), chapter_segments(vchaps)
    lnorm = {c: [normalize(s) for s in segs] for c, segs in lraw.items()}
    vnorm = {c: [normalize(s) for s in segs] for c, segs in vraw.items()}
    windows = chapter_windows(lnorm, vnorm)

    rows, chapter_rows = [], []
    for lc in sorted(lraw):
        w = windows[lc]
        window = w["window"]
        best = w["best"]
        chapter_rows.append(
            dict(
                masechet=masechet,
                lieberman_chapter=lc,
                lieberman_segments=len(lraw[lc]),
                vilna_window="-".join(map(str, (window[0], window[-1])))
                if len(window) > 1
                else (str(window[0]) if window else ""),
                best_vilna_chapter=best[0] if best else "",
                best_l_containment=round(best[1], 3) if best else "",
                best_v_containment=round(best[2], 3) if best else "",
            )
        )
        lsegs = lnorm[lc]
        if not window:
            for k, raw in enumerate(lraw[lc], 1):
                rows.append(
                    dict(
                        masechet=masechet,
                        lieberman_ref=f"{ltitle} {lc}:{k}",
                        vilna_ref="",
                        score="",
                        l_coverage="",
                        v_coverage="",
                        n_vilna_segments=0,
                        status="empty_segment" if not lsegs[k - 1] else "unmapped",
                        flag="no_corresponding_vilna_chapter" if lsegs[k - 1] else "",
                        vilna_window="",
                        _vlo=None,
                        _vhi=None,
                    )
                )
            continue
        flat, vtexts = [], []
        for vc in window:
            for k, t in enumerate(vnorm[vc], 1):
                flat.append((vc, k))
                vtexts.append(t)
        mapping = CompareBreaks(lsegs, vtexts).create_mapping()
        for k in range(1, len(lsegs) + 1):
            idxs = sorted(mapping[k])
            ltxt = lsegs[k - 1]
            ref = f"{ltitle} {lc}:{k}"
            wtxt = "-".join(map(str, (window[0], window[-1]))) if len(window) > 1 else str(window[0])
            if not ltxt:
                rows.append(
                    dict(
                        masechet=masechet,
                        lieberman_ref=ref,
                        vilna_ref="",
                        score="",
                        l_coverage="",
                        v_coverage="",
                        n_vilna_segments=0,
                        status="empty_segment",
                        flag="",
                        vilna_window=wtxt,
                        _vlo=None,
                        _vhi=None,
                    )
                )
                continue
            vtxt = " ".join(vtexts[i - 1] for i in range(min(idxs), max(idxs) + 1))
            ratio, lcov, vcov = score_pair(ltxt, vtxt)
            n = max(idxs) - min(idxs) + 1
            flag = ""
            if lcov < 0.25:
                flag = "low_support"
            rows.append(
                dict(
                    masechet=masechet,
                    lieberman_ref=ref,
                    vilna_ref=fmt_vilna(vtitle, flat, idxs),
                    score=round(ratio, 4),
                    l_coverage=round(lcov, 4),
                    v_coverage=round(vcov, 4),
                    n_vilna_segments=n,
                    status="one_to_one" if n == 1 else "range",
                    flag=flag,
                    vilna_window=wtxt,
                    _vlo=flat[min(idxs) - 1],
                    _vhi=flat[max(idxs) - 1],
                )
            )
    add_group_scores(rows, lieb_norm=lnorm, vilna_norm=vnorm)
    info = dict(
        masechet=masechet,
        vilna_title=vtitle,
        lieberman_title=ltitle,
        vilna_version=vver,
        lieberman_version=lver,
        n_lieberman_chapters=len(lraw),
        n_vilna_chapters=len(vraw),
        vilna_nonempty={c: [i for i, t in enumerate(ts, 1) if t] for c, ts in vnorm.items()},
    )
    return rows, chapter_rows, info


CSV_FIELDS = [
    "lieberman_ref",
    "vilna_ref_or_range",
    "quality_score",
    "group_score",
    "group_size",
    "l_coverage",
    "v_coverage",
    "n_vilna_segments",
    "status",
    "flag",
    "vilna_chapter_window",
    "masechet",
]


def write_csv(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fp:
        w = csv.DictWriter(fp, fieldnames=CSV_FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow(
                {
                    "lieberman_ref": r["lieberman_ref"],
                    "vilna_ref_or_range": r["vilna_ref"],
                    "quality_score": r["score"],
                    "group_score": r.get("group_score", ""),
                    "group_size": r.get("group_size", ""),
                    "l_coverage": r["l_coverage"],
                    "v_coverage": r["v_coverage"],
                    "n_vilna_segments": r["n_vilna_segments"],
                    "status": r["status"],
                    "flag": r["flag"],
                    "vilna_chapter_window": r["vilna_window"],
                    "masechet": r["masechet"],
                }
            )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", help="restrict to these masechet names (e.g. Shabbat 'Bava Kamma')")
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--chapters-out", default=DEFAULT_CHAPTERS_OUT)
    ap.add_argument("--info-json", help="optional path for per-tractate info (versions, non-empty Vilna segments)")
    args = ap.parse_args()

    import django

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "sefaria.settings")
    sys.path.insert(0, REPO)
    django.setup()

    pairs = enumerate_pairs()
    print(f"{len(pairs)} Lieberman/Vilna pairs", file=sys.stderr)
    all_rows, all_chapters, infos = [], [], []
    for masechet, vtitle, ltitle in pairs:
        if args.only and masechet not in args.only:
            continue
        rows, chap_rows, info = map_tosefta(masechet, vtitle, ltitle)
        print(
            f"{masechet}: {len(rows)} Lieberman segments; versions L='{info['lieberman_version']}' V='{info['vilna_version']}'",
            file=sys.stderr,
        )
        all_rows += rows
        all_chapters += chap_rows
        infos.append(info)
    write_csv(args.out, all_rows)
    os.makedirs(os.path.dirname(args.chapters_out), exist_ok=True)
    with open(args.chapters_out, "w", encoding="utf-8", newline="") as fp:
        w = csv.DictWriter(fp, fieldnames=list(all_chapters[0].keys()))
        w.writeheader()
        w.writerows(all_chapters)
    if args.info_json:
        import json

        with open(args.info_json, "w", encoding="utf-8") as fp:
            json.dump(infos, fp, ensure_ascii=False)
    print(f"wrote {args.out}", file=sys.stderr)


if __name__ == "__main__":
    main()
