"""`/api/tm/links/<ref>/summary` and `/api/tm/links/<ref>` against the old `/api/links/<ref>`, both asked in this
process on Postgres.

The truth is the old endpoint's row list, taken through what reader-next computes from it (the functions below are
its `linkCountsBySegment`, `dedupeLinks`, `linkSummary` counting, `filterLinks` and `sortLinks`): the new answers must
give the same numbers, the same links in the same order, and the same text as `/api/v3/texts` gives for a link's
section.

One decided difference is taken into account, not hidden (`_swapped`): the old read decides which end of a link is
the anchor by a string prefix test, so for `Genesis 1` a link from `Genesis 12:3` (stored first) to `Genesis 1:5` is
served anchored in chapter 12, where no reader sees it. The new read anchors it at the end that lies in the ref.
"""

import functools
from collections import Counter

import pytest

# book types of reader-next/fixtures/api/manifest.json, plus the edge cases
SECTIONS = [
    "Genesis 1",  # Torah chapter, 11,800 links
    "Berakhot 2a",  # Talmud daf
    "Psalms 23",
    "Mishnah Berakhot 1",
    "Rashi on Genesis 1:1",  # commentary, depth 3
    "Shulchan Arukh, Orach Chayim 1",  # alt structures
    "Mishneh Torah, Foundations of the Torah 1",
    "Pesach Haggadah, Kadesh",  # complex schema
    "Siddur Ashkenaz, Weekday, Shacharit, Preparatory Prayers, Modeh Ani",
    "Zohar, Bereshit 1",
    "Jastrow, אַבָּא I",  # dictionary entry
    "Zohar, Bereshit 1",
    "Onkelos Genesis 1",
    "Tosafot on Berakhot 2a",
    "Bereshit Rabbah 1",
    "Genesis 1:30-2:3",  # spanning
    "Genesis 1:1",  # a segment
    "Sefer HaChinukh 1",
    "Steinsaltz on Berakhot 2a",  # a bound commentary: the base text's links are shown on it too
]
LISTS = [
    # (ref asked, name, category, sort)
    ("Genesis 1:1", "Rashi", "Commentary", "en"),
    ("Genesis 1:1", "Commentary", None, "en"),
    ("Genesis 1:1", "Commentary", None, "he"),
    ("Genesis 1:1", "Midrash", None, "en"),
    ("Genesis 1:1", "Rashi", "Quoting Commentary", "en"),
    ("Genesis 1:1-3", "Talmud", None, "he"),
    ("Genesis 1", "Targum", None, "en"),
    ("Berakhot 2a:1", "Tosafot", "Commentary", "en"),
    ("Berakhot 2a:1", "Tanakh", None, "en"),
    ("Berakhot 2a", "Halakhah", None, "he"),
    ("Psalms 23:1", "Liturgy", None, "en"),
    ("Mishnah Berakhot 1:1", "Bartenura", "Commentary", "en"),
    ("Shulchan Arukh, Orach Chayim 1:1", "Mishnah Berurah", "Commentary", "en"),
    ("Rashi on Genesis 1:1:1", "Tanakh", None, "en"),
    ("Pesach Haggadah, Kadesh 2", "Tanakh", None, "en"),
    ("Genesis 1:1", "Reference", None, "en"),  # dictionary entries
]


def _url(ref):
    return ref.replace(" ", "_")


@functools.cache
def _refs(tref):
    """(segment refs of the ref, its section ref for the old read)."""
    from sefaria.model import Ref

    oref = Ref(tref)
    return tuple(r.normal() for r in oref.all_segment_refs()), oref.index.title


_OLD = {}


def old_links(api, tref):
    if tref not in _OLD:
        status, body = api.get(f"/api/links/{_url(tref)}", with_text=0)
        assert status == 200 and isinstance(body, list), body
        _OLD[tref] = body
    return _OLD[tref]


def _book_key(link):
    return (link["category"], link["collectiveTitle"]["en"], link["collectiveTitle"]["he"], link["index_title"])


def _swapped(link, segments):
    """A row the old read anchored at the wrong end (see the module docstring), as the row it should have been: the
    anchor is its `sourceRef`, the source its `anchorRef`. None when the link does not belong to the ref at all."""
    from sefaria.model import Ref
    from text_model.repository.api_links import _book

    source = Ref(link["sourceRef"])
    depth = getattr(source.index_node, "depth", None)
    if depth is None or len(source.sections) != depth:
        return None
    covered = [r.normal() for r in source.all_segment_refs()]
    if not set(covered) & segments:
        return None
    book = _book(Ref(link["anchorRef"]).index, link["type"])
    return {
        **link,
        "anchorRef": link["sourceRef"],
        "anchorRefExpanded": covered,
        "sourceRef": link["anchorRef"],
        "category": book.category,
        "collectiveTitle": {"en": book.collective_en, "he": book.collective_he},
        "index_title": book.index_title,
        "swapped": True,
    }


def rows_of(api, tref):
    """The old rows of the section, with the wrongly anchored ones turned round."""
    segments = set(_refs(tref)[0])
    rows = []
    for link in old_links(api, tref):
        if set(link["anchorRefExpanded"]) & segments:
            rows.append(link)
        else:
            turned = _swapped(link, segments)
            if turned is not None:
                rows.append(turned)
    return rows


def expected_summary(rows, segments):
    """reader-next on the old rows: per segment and book, the deduped count (linkSummary), whether any leads to English,
    and the count by link id (linkCountsBySegment); per book the deduped count of the whole ref."""
    cells, dots, totals, has_en = Counter(), Counter(), Counter(), {}
    seen = set()
    unknown = set()  # cells whose English flag the old rows cannot say (a turned row)
    for link in rows:
        if link["type"] == "essay":
            continue
        book = _book_key(link)
        key = (link["anchorRef"], link["sourceRef"], link["type"])
        repeated = key in seen
        seen.add(key)
        if not repeated:
            totals[book] += 1
        for segment in dict.fromkeys(link["anchorRefExpanded"]):
            if segment not in segments:
                continue
            dots[(segment, book)] += 1
            if not repeated:
                cells[(segment, book)] += 1
                if link.get("swapped"):
                    unknown.add((segment, book))
                has_en[(segment, book)] = has_en.get((segment, book), False) or link["sourceHasEn"]
    return cells, dots, totals, has_en, unknown


@pytest.mark.parametrize("tref", SECTIONS)
def test_summary_counts_equal_the_old_rows(api, tref):
    status, new = api.get(f"/api/tm/links/{_url(tref)}/summary")
    assert status == 200, new
    segments, title = _refs(tref)
    assert new["segments"] == list(segments)
    assert new["book"] == title
    cells, dots, totals, has_en, unknown = expected_summary(rows_of(api, tref), set(segments))

    def book_key(b):
        return (b["category"], b["collectiveTitle"]["en"], b["collectiveTitle"]["he"], b["indexTitle"])

    books = [book_key(b) for b in new["books"]]
    assert len(set(books)) == len(books)
    new_cells = {(new["segments"][c[0]], books[c[1]]): c[2] for c in new["cells"]}
    new_dots = {(new["segments"][c[0]], books[c[1]]): (c[4] if len(c) > 4 else c[2]) for c in new["cells"]}
    assert new_cells == dict(cells)
    assert new_dots == dict(dots)
    new_has = {(new["segments"][c[0]], books[c[1]]): bool(c[3]) for c in new["cells"]}
    assert {k: v for k, v in new_has.items() if k not in unknown} == {
        k: v for k, v in has_en.items() if k not in unknown
    }
    assert {book_key(b): b["count"] for b in new["books"]} == dict(totals)


@pytest.mark.parametrize("tref", ["Genesis 1", "Berakhot 2a"])
def test_summary_essays(api, tref):
    _status, new = api.get(f"/api/tm/links/{_url(tref)}/summary")
    old = [link for link in rows_of(api, tref) if link["type"] == "essay" and link.get("displayedText")]
    assert sorted((e["id"], e["sourceRef"], e["anchorRef"]) for e in new["essays"]) == sorted(
        (link["_id"], link["sourceRef"], link["anchorRef"]) for link in old
    )
    by_id = {link["_id"]: link for link in old}
    for essay in new["essays"]:
        assert essay["displayedText"] == by_id[essay["id"]]["displayedText"]
        assert essay["anchorVersion"] == by_id[essay["id"]]["anchorVersion"]
        assert essay["category"] == "Essay"


def expected_list(rows, selected, name, category, hebrew):
    """reader-next: linksForRefs (with dedupeLinks), withoutEssays, filterLinks, sortLinks."""
    wanted = set(selected)
    unique = {}
    for link in rows:
        if set(link["anchorRefExpanded"]) & wanted:
            unique[(link["anchorRef"], link["sourceRef"], link["type"])] = link
    kept = [
        link
        for link in unique.values()
        if link["type"] != "essay"
        and (not category or link["category"] == category)
        and name in (link["category"], link["collectiveTitle"]["en"])
    ]
    ref = "sourceHeRef" if hebrew else "sourceRef"

    def compare(a, b):
        if a["anchorVerse"] != b["anchorVerse"]:
            return a["anchorVerse"] - b["anchorVerse"]
        if a["index_title"] == b["index_title"]:
            return (a["commentaryNum"] > b["commentaryNum"]) - (a["commentaryNum"] < b["commentaryNum"])
        return (a[ref] > b[ref]) - (a[ref] < b[ref])

    return sorted(kept, key=functools.cmp_to_key(compare))


COMPARED = ("type", "category", "collectiveTitle", "anchorRef", "anchorRefExpanded", "anchorVerse", "sourceRef")
COMPARED_NOT_TURNED = ("sourceHeRef", "commentaryNum", "sourceHasEn")


@pytest.mark.parametrize("tref,name,category,sort", LISTS)
def test_list_equals_the_old_rows_filtered_and_sorted(api, tref, name, category, sort):
    from sefaria.model import Ref

    section = Ref(tref).section_ref().normal() if not Ref(tref).is_section_level() else tref
    params = {"name": name, "sort": sort, "limit": 1000}
    if category:
        params["category"] = category
    status, new = api.get(f"/api/tm/links/{_url(tref)}", **params)
    assert status == 200, new
    expected = expected_list(rows_of(api, section), _refs(tref)[0], name, category, sort == "he")
    assert new["total"] == len(expected)
    assert [row["id"] for row in new["links"]] == [link["_id"] for link in expected]
    for row, link in zip(new["links"], expected):
        for key in COMPARED:
            assert row[key] == link[key], (row["id"], key)
        assert row["indexTitle"] == link["index_title"]
        if not link.get("swapped"):
            for key in COMPARED_NOT_TURNED:
                assert row[key] == link[key], (row["id"], key)
        # the parts say what the ref says
        source = Ref(row["sourceRef"])
        assert row["source"]["book"] == source.index.title


def test_list_pages(api):
    _s, whole = api.get("/api/tm/links/Genesis_1:1", name="Commentary", limit=1000)
    _s, first = api.get("/api/tm/links/Genesis_1:1", name="Commentary")
    _s, second = api.get("/api/tm/links/Genesis_1:1", name="Commentary", offset=20, limit=5)
    assert first["total"] == second["total"] == whole["total"] > 25
    assert [r["id"] for r in first["links"]] == [r["id"] for r in whole["links"][:20]]
    assert [r["id"] for r in second["links"]] == [r["id"] for r in whole["links"][20:25]]
    _s, by_index = api.get("/api/tm/links/Genesis_1", index="Rashi on Genesis", limit=1000)
    assert by_index["total"] > 20 and {r["indexTitle"] for r in by_index["links"]} == {"Rashi on Genesis"}


def _sides_of_section(api, section, number):
    """What reader-next shows of segment `number` of a section answered by the old text API: `pickVersion`'s primary
    and translation of the versions returned."""
    status, body = api.get(
        f"/api/v3/texts/{_url(section)}",
        version=["primary", "translation"],
        fill_in_missing_segments=1,
        return_format="wrap_all_entities",
    )
    assert status == 200, body
    versions = body.get("versions", [])
    primary = next((v for v in versions if v.get("isPrimary")), None) or next(
        (v for v in versions if v.get("isSource")), None
    )
    translation = next((v for v in versions if not v.get("isPrimary")), None)
    out = {}
    for side, version in (("primary", primary), ("translation", translation)):
        text = version["text"] if version else []
        html = text[number - 1] if isinstance(text, list) and len(text) >= number else ""
        if html and isinstance(html, str):
            out[side] = {
                "versionTitle": version["versionTitle"],
                "lang": version["actualLanguage"],
                "dir": version["direction"],
                "parts": [html],
            }
    return out


@pytest.mark.parametrize(
    "tref,name,category",
    [
        ("Genesis 1:1", "Rashi", "Commentary"),
        ("Genesis 1:1", "Talmud", None),
        ("Genesis 1:1", "Midrash", None),
        ("Berakhot 2a:1", "Commentary", None),
        ("Berakhot 2a:1", "Tanakh", None),
        ("Mishnah Berakhot 1:1", "Talmud", None),
    ],
)
def test_list_text_is_the_text_of_the_old_text_api(api, tref, name, category):
    from sefaria.model import Ref

    params = {"name": name, "text": 1, "limit": 12}
    if category:
        params["category"] = category
    status, new = api.get(f"/api/tm/links/{_url(tref)}", **params)
    assert status == 200, new
    compared = 0
    for row in new["links"]:
        source = Ref(row["sourceRef"])
        depth = getattr(source.index_node, "depth", None)
        if source.is_range() or depth is None or depth < 2 or len(source.sections) != depth:
            continue  # ranges and sections are compared by reader-next's own equivalence test
        if getattr(source.index_node, "index_offsets_by_depth", None):
            continue
        assert row["source"]["sectionRef"] == source.section_ref().normal()
        assert row["text"] == _sides_of_section(api, source.section_ref().normal(), source.sections[-1]), row[
            "sourceRef"
        ]
        compared += 1
    assert compared >= 3


def test_errors(api):
    for path in ("/api/tm/links/No_Such_Book_1/summary", "/api/tm/links/No_Such_Book_1"):
        status, body = api.get(path)
        assert status == 404 and body["code"] == "not_found" and body["error"]
    status, body = api.get("/api/tm/links/Genesis_99/summary")
    assert status == 404 and body["code"] == "not_found"
    status, body = api.get("/api/tm/links/Genesis_1:1", limit="many")
    assert status == 400 and body["code"] == "bad_request"


def test_a_section_without_links_or_text_is_empty_not_an_error(api):
    # a section with text and no link of the kinds served; and a section with no text at all
    for tref in ("Sefer HaChinukh 700", "Rashi on Genesis 1:1:99"):
        status, body = api.get(f"/api/tm/links/{_url(tref)}/summary")
        if status == 404:
            continue  # the ref itself does not exist
        assert status == 200 and body["cells"] == [] and body["books"] == []
        status, body = api.get(f"/api/tm/links/{_url(tref)}", name="Commentary")
        assert status == 200 and body["total"] == 0 and body["links"] == []
