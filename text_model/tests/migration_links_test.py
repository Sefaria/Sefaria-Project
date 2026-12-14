"""Unit tests of the links loader on synthetic links: the link-type merge mapping, `auto` coercion, every problem code,
end details (charLevelData, essay links), batch duplicates, offset conversion, the COPY rows of a batch, and the
database-level pieces (duplicate detection and deletion, the anchor writer's lock and adoption of anchors another
process created).

The pure parts need no database and no Mongo; the last tests use the `cursor` fixture (a rolled-back transaction)."""

import threading

import psycopg2
import pytest

from text_model.migration import links
from text_model.migration.base import IdMap, Json, copy_rows
from text_model.migration.links import (
    EditionLookup,
    EndInfo,
    Flagger,
    Scope,
    build_details,
    classify_batch,
    coerce_auto,
    dedupe_prepared,
    merge_link_type,
    prepare_link,
    write_batch,
)
from text_model.migration.refs import ANCHOR_LOCK_SQL, AnchorWriter, Resolved
from text_model.tests.migration_helpers import FakeCtx

OID = "4e42e1731c81c4cf8a4148d4"

# ---------------------------------------------------------------------------------------------------------------------
# link types: the 27 spellings of the doc (section 5) and where each goes
# ---------------------------------------------------------------------------------------------------------------------

DOC_MAPPING = {
    "": None,
    "none": None,
    "ein mishpat / ner mitsvah": "ein mishpat / ner mitsvah",
    "ein mishpat": "ein mishpat / ner mitsvah",
    "quotation": "quotation",
    "quotation_auto": "quotation",
    "quotation_auto_tanakh": "quotation",
    "related": "related",
    "related passage": "related",
    "super_commentary": "super_commentary",
    "super commentary": "super_commentary",
    "commentary": "commentary",
    "reference": "reference",
    "mesorat hashas": "mesorat hashas",
    "targum": "targum",
    "sifrei mitzvot": "sifrei mitzvot",
    "midrash": "midrash",
    "essay": "essay",
    "mishnah in talmud": "mishnah in talmud",
    "dibur_hamatchil": "dibur_hamatchil",
    "allusion": "allusion",
    "liturgy": "liturgy",
    "ellucidation": "ellucidation",
    "parshanut": "parshanut",
    "explication": "explication",
    "summary": "summary",
    "law": "law",
}


def test_the_27_spellings_map_to_20_values_plus_null():
    assert len(DOC_MAPPING) == 27
    for raw, expected in DOC_MAPPING.items():
        assert merge_link_type(raw)[0] == expected, raw
    assert len(set(v for v in DOC_MAPPING.values() if v is not None)) == 20
    assert set(links.KEPT_LINK_TYPES) == set(v for v in DOC_MAPPING.values() if v is not None)


@pytest.mark.parametrize(
    "raw,slug,status",
    [
        ("", None, "null"),
        ("none", None, "null"),
        ("ein mishpat", "ein mishpat / ner mitsvah", "merged"),
        ("commentary", "commentary", "kept"),
        ("Commentary", "commentary", "normalized"),
        (" quotation_auto ", "quotation", "normalized"),
        ("brand new type", "brand new type", "unknown"),
        (None, None, "bad_type"),
        (5, None, "bad_type"),
    ],
)
def test_link_type_statuses(raw, slug, status):
    assert merge_link_type(raw) == (slug, status)


@pytest.mark.parametrize(
    "value,expected,status",
    [
        (True, True, "ok"),
        (False, False, "ok"),
        ("True", True, "coerced"),
        ("true", True, "coerced"),
        ("False", False, "coerced"),
        (1, True, "coerced"),
        (0, False, "coerced"),
        (None, False, "ok"),
        (2, False, "bad"),
        ("yes", False, "bad"),
        ([], False, "bad"),
    ],
)
def test_auto_coercion(value, expected, status):
    assert coerce_auto(value) == (expected, status)


# ---------------------------------------------------------------------------------------------------------------------
# helpers for building links
# ---------------------------------------------------------------------------------------------------------------------


def chunk_end(ref, chunk_id, work_id=1):
    return EndInfo(
        ref, work_id=work_id, kind="chunk", chunk_id=chunk_id, structure_id=10, ordinal_lo=chunk_id, ordinal_hi=chunk_id
    )


def range_end(ref, start, end, work_id=1):
    return EndInfo(
        ref,
        work_id=work_id,
        kind="range",
        structure_id=10,
        start_chunk_id=start,
        end_chunk_id=end,
        ordinal_lo=start,
        ordinal_hi=end,
    )


def editions():
    versions = {
        ("Genesis", "Miqra", "he"): "a" * 24,
        ("Rashi on Genesis", "Rashi ed", "he"): "b" * 24,
        ("Fox", "Fox 1995", "en"): "c" * 24,
    }
    return EditionLookup(
        {"a" * 24: 11, "b" * 24: 12, "c" * 24: 13, OID: 14}, versions, {1: "Genesis", 2: "Rashi on Genesis", 3: "Fox"}
    )


def doc(**kw):
    d = {"_id": "6" * 24, "refs": ["Genesis 1:1", "Rashi on Genesis 1:1:1"], "type": "commentary", "auto": True}
    d.update(kw)
    return d


def prep(d, ends=None, ctx=None):
    ctx = ctx or FakeCtx()
    flag = Flagger(ctx)
    ends = ends or [chunk_end(d["refs"][0], 100, 1), chunk_end(d["refs"][1], 200, 2)]
    return prepare_link(d, ends, flag, editions(), ctx), ctx


# ---------------------------------------------------------------------------------------------------------------------
# prepare_link: mappings and every problem code
# ---------------------------------------------------------------------------------------------------------------------


def test_a_plain_link_has_no_problems():
    p, ctx = prep(doc(generated_by="add_commentary_links", score=3.5, inline_citation=True))
    assert ctx.problems == []
    assert (p.link_type, p.is_auto_generated, p.generated_by, p.score, p.is_inline_citation) == (
        "commentary",
        True,
        "add_commentary_links",
        3.5,
        True,
    )
    assert p.details == [None, None] and p.inline_marker is None and p.found_in_edition_id is None


def test_merged_types_are_counted_not_flagged():
    p, ctx = prep(doc(type="quotation_auto_tanakh"))
    assert p.link_type == "quotation" and ctx.problems == []
    assert ctx.stats["type:'quotation_auto_tanakh'->'quotation'"] == 1
    p, ctx = prep(doc(type=""))
    assert p.link_type is None and ctx.problems == []


def test_unknown_link_type_is_flagged_and_kept():
    p, ctx = prep(doc(type="wholly new"))
    assert p.link_type == "wholly new"
    assert ctx.codes() == {"unknown_link_type": 1}


def test_bad_and_normalized_link_types():
    p, ctx = prep(doc(type=7))
    assert p.link_type is None and ctx.codes() == {"bad_link_type": 1}
    p, ctx = prep(doc(type="Commentary"))
    assert p.link_type == "commentary" and ctx.codes() == {"link_type_normalized": 1}


def test_unknown_fields_are_flagged_and_the_link_is_still_prepared():
    p, ctx = prep(doc(mystery=1))
    assert p is not None and ctx.codes() == {"unknown_field": 1}


def test_decided_not_migrated_fields_are_known():
    p, ctx = prep(
        doc(
            expandedRefs0=["x"],
            expandedRefs1=["y"],
            availableLangs=[[], []],
            anchorText="dh",
            is_first_comment=True,
            first_comment_indexes=["a", "b"],
            first_comment_section_ref="x 1",
        )
    )
    assert ctx.problems == [] and ctx.stats["anchor_text_dropped"] == 1


def test_highlighted_words_are_flagged_when_present():
    _, ctx = prep(doc(highlightedWords=["x"]))
    assert ctx.codes() == {"highlighted_words_dropped": 1}
    _, ctx = prep(doc(highlightedWords=[]))
    assert ctx.problems == []


def test_auto_values():
    p, ctx = prep(doc(auto="True"))
    assert p.is_auto_generated is True and ctx.codes() == {"auto_coerced": 1}
    p, ctx = prep(doc(auto=0))
    assert p.is_auto_generated is False and ctx.codes() == {"auto_coerced": 1}
    p, ctx = prep(doc(auto="maybe"))
    assert p.is_auto_generated is False and ctx.codes() == {"bad_auto_value": 1}


def test_generated_by_and_score_and_inline_citation_and_reference():
    p, ctx = prep(doc(generated_by=5))
    assert p.generated_by is None and ctx.codes() == {"bad_generated_by": 1}
    p, ctx = prep(doc(generated_by=None))
    assert p.generated_by is None and ctx.problems == []
    p, ctx = prep(doc(score=float("nan")))
    assert p.score is None and ctx.codes() == {"bad_score": 1}
    p, ctx = prep(doc(score="high"))
    assert p.score is None and ctx.codes() == {"bad_score": 1}
    p, ctx = prep(doc(inline_citation="yes"))
    assert p.is_inline_citation is False and ctx.codes() == {"bad_inline_citation": 1}
    p, ctx = prep(doc(inline_citation=False))
    assert p.is_inline_citation is False and ctx.problems == []
    p, ctx = prep(doc(inline_reference={"data-commentator": "Rashi", "data-order": 1}))
    assert p.inline_marker == {"data-commentator": "Rashi", "data-order": 1} and ctx.problems == []
    p, ctx = prep(doc(inline_reference="Notes by Someone"))
    assert p.inline_marker == "Notes by Someone" and ctx.problems == []
    p, ctx = prep(doc(inline_reference=[1]))
    assert p.inline_marker is None and ctx.codes() == {"bad_inline_reference": 1}


def test_found_in_edition_from_objectid_string_null_and_problems():
    from bson import ObjectId

    p, ctx = prep(doc(source_text_oid=OID))
    assert p.found_in_edition_id == 14 and ctx.problems == []
    p, ctx = prep(doc(source_text_oid=ObjectId(OID)))
    assert p.found_in_edition_id == 14 and ctx.problems == []
    p, ctx = prep(doc(source_text_oid=None))
    assert p.found_in_edition_id is None and ctx.problems == []
    p, ctx = prep(doc(source_text_oid="f" * 24))
    assert p.found_in_edition_id is None and ctx.codes() == {"source_edition_not_found": 1}
    p, ctx = prep(doc(source_text_oid="not an id"))
    assert p.found_in_edition_id is None and ctx.codes() == {"bad_source_text_oid": 1}


def test_self_links_are_migrated_and_flagged_as_info():
    d = doc(refs=["Genesis 1:1", "Genesis 1:1"])
    p, ctx = prep(d, [chunk_end("Genesis 1:1", 100), chunk_end("Genesis 1:1", 100)])
    assert p is not None and ctx.codes() == {"self_link": 1}
    assert ctx.problems[0][4] == "info"
    # two different refs that resolve to the same target count too
    d = doc(refs=["Genesis 1", "Genesis 1:1-31"])
    p, ctx = prep(d, [range_end("Genesis 1", 1, 31), range_end("Genesis 1:1-31", 1, 31)])
    assert ctx.codes() == {"self_link": 1}


# ---------------------------------------------------------------------------------------------------------------------
# end details
# ---------------------------------------------------------------------------------------------------------------------


CLD = [
    {"startWord": 1, "endWord": 4, "versionTitle": "Miqra", "language": "he"},
    {"startChar": 157, "endChar": 212, "versionTitle": "Rashi ed", "language": "he"},
]


def test_char_level_data_gives_edition_offsets_and_units():
    p, ctx = prep(doc(charLevelData=CLD, score=34.5, generated_by="quotation_finder"))
    assert ctx.problems == []
    d0, d1 = p.details
    assert (d0.edition_id, d0.start_offset, d0.end_offset, d0.offset_unit) == (11, 1, 4, "word")
    assert (d1.edition_id, d1.start_offset, d1.end_offset, d1.offset_unit) == (12, 157, 212, "char")
    assert d0.edition_selector is None and d0.display_text_en is None


@pytest.mark.parametrize(
    "value",
    [
        "x",
        [CLD[0]],
        [CLD[0], "x"],
        [CLD[0], {**CLD[1], "startChar": "157"}],
        [CLD[0], {**CLD[1], "endChar": -1}],
        [CLD[0], {**CLD[1], "startWord": 1}],
        [CLD[0], {"versionTitle": "Rashi ed", "language": "he"}],
    ],
)
def test_bad_char_level_data_is_flagged(value):
    p, ctx = prep(doc(charLevelData=value))
    assert "bad_char_level_data" in ctx.codes()
    assert p is not None  # the link itself is kept, only the detail rows are lost


def test_char_level_edition_not_found():
    cld = [dict(CLD[0], versionTitle="Unknown ed"), CLD[1]]
    p, ctx = prep(doc(charLevelData=cld))
    assert ctx.codes() == {"char_level_edition_not_found": 1}
    assert p.details[0].edition_id is None and p.details[0].offset_unit == "word"


ESSAY = {
    "type": "essay",
    "refs": ["Genesis 10:12-11:32", "Fox 2"],
    "versions": [{"title": "ALL"}, {"title": "Fox 1995", "language": "en"}],
    "displayedText": [{"en": "Genesis", "he": "בראשית"}, {"en": "Concluding", "he": "הערה"}],
}


def test_essay_links_give_selector_display_text_and_edition():
    p, ctx = prep(doc(**ESSAY), [chunk_end("Genesis 10:12", 100, 1), chunk_end("Fox 2", 300, 3)])
    assert ctx.problems == []
    d0, d1 = p.details
    assert (d0.edition_selector, d0.edition_id, d0.display_text_en, d0.display_text_he) == (
        "ALL",
        None,
        "Genesis",
        "בראשית",
    )
    assert (d1.edition_selector, d1.edition_id, d1.display_text_en) == ("Fox 1995", 13, "Concluding")
    assert d1.offset_unit is None and d1.start_offset is None


def test_essay_none_selector_and_unresolved_title():
    e = dict(ESSAY, versions=[{"title": "NONE"}, {"title": "No such edition", "language": "en"}])
    p, ctx = prep(doc(**e), [chunk_end("a", 100, 1), chunk_end("Fox 2", 300, 3)])
    assert [d.edition_selector for d in p.details] == ["NONE", "No such edition"]
    assert ctx.codes() == {"essay_version_unresolved": 1}


@pytest.mark.parametrize("bad", [{"versions": [{"title": "ALL"}]}, {"displayedText": "x"}, {"versions": None}])
def test_bad_essay_fields(bad):
    p, ctx = prep(doc(**dict(ESSAY, **bad)), [chunk_end("a", 100, 1), chunk_end("Fox 2", 300, 3)])
    assert "bad_essay_fields" in ctx.codes() and p.details == [None, None]


def test_essay_without_language_resolves_a_unique_title():
    e = dict(ESSAY, versions=[{"title": "ALL"}, {"title": "Fox 1995"}])
    p, ctx = prep(doc(**e), [chunk_end("a", 100, 1), chunk_end("Fox 2", 300, 3)])
    assert p.details[1].edition_id == 13 and ctx.problems == []


def test_build_details_without_editions_lookup():
    ctx = FakeCtx()
    d = build_details(doc(charLevelData=CLD), [chunk_end("a", 1), chunk_end("b", 2)], Flagger(ctx), None, "k")
    assert d[0].offset_unit == "word" and d[0].edition_id is None


# ---------------------------------------------------------------------------------------------------------------------
# a batch: bad documents, unresolved ends, scope, duplicates
# ---------------------------------------------------------------------------------------------------------------------


def infos_for(*ends):
    return {e.ref: e for e in ends}


def test_bad_documents_and_unresolved_ends_are_flagged_and_not_loaded():
    ctx = FakeCtx()
    good = chunk_end("Genesis 1:1", 1)
    gone = EndInfo("Genesis 1:99", work_id=1, kind="unresolved", reason="segment_has_no_text")
    bad = EndInfo("Nope 1", kind="unresolved", reason="ref_does_not_parse: InputError")
    docs = [
        doc(_id="1" * 24, refs=["Genesis 1:1", "Genesis 1:99"]),
        doc(_id="2" * 24, refs=["Nope 1", "Genesis 1:1"]),
        doc(_id="3" * 24, refs=["Genesis 1:1"]),
        doc(_id="4" * 24, refs="Genesis 1:1"),
        doc(_id="5" * 24, refs=["Genesis 1:1", 5]),
        doc(_id="6" * 24, refs=["Genesis 1:1", "Genesis 1:1"]),
    ]
    out = classify_batch(ctx, Scope(True, [], set(), None), docs, infos_for(good, gone, bad), editions(), Flagger(ctx))
    assert [p.mongo_id for p in out] == ["6" * 24]
    assert ctx.codes() == {"link_end_unresolved": 2, "link_bad_document": 3, "self_link": 1}
    assert ctx.stats["links_skipped_end:segment_has_no_text"] == 1
    assert ctx.stats["links_skipped_end:ref_does_not_parse"] == 1
    unresolved = [p for p in ctx.problems if p[0] == "link_end_unresolved"]
    assert unresolved[0][4] == "error" and "segment_has_no_text" in str(unresolved[0][2])


def test_subset_scope_keeps_links_with_an_end_in_the_works():
    ctx = FakeCtx()
    a, b, c = chunk_end("A 1", 1, work_id=1), chunk_end("B 1", 2, work_id=2), chunk_end("C 1", 3, work_id=3)
    docs = [doc(_id="1" * 24, refs=["A 1", "B 1"]), doc(_id="2" * 24, refs=["B 1", "C 1"])]
    out = classify_batch(ctx, Scope(False, ["A"], {1}, {}), docs, infos_for(a, b, c), editions(), Flagger(ctx))
    assert [p.mongo_id for p in out] == ["1" * 24]
    assert ctx.stats["links_out_of_scope"] == 1


def test_batch_duplicates_keep_the_preferred_link():
    ctx = FakeCtx()
    flag = Flagger(ctx)
    a, b = chunk_end("A 1", 1), chunk_end("B 1", 2)
    sec = range_end("B 1-2", 2, 3)
    mk = lambda i, **kw: prepare_link(doc(_id=str(i) * 24, **kw), [a, b], flag, editions(), ctx)  # noqa: E731
    auto_typed = mk(1, auto=True)
    manual_untyped = mk(2, auto=False, type="")
    manual_typed = mk(3, auto=False)
    other = prepare_link(doc(_id="4" * 24), [a, sec], flag, editions(), ctx)
    ctx.problems.clear()
    kept = dedupe_prepared([auto_typed, manual_untyped, manual_typed, other], flag)
    assert [p.mongo_id for p in kept] == ["3" * 24, "4" * 24]
    assert ctx.codes() == {"duplicate_link_dropped": 2}
    assert ctx.problems[0][2]["kept"] == "3" * 24
    # the same targets in the other order are the same pair
    rev = prepare_link(doc(_id="5" * 24, auto=False), [b, a], flag, editions(), ctx)
    assert len(dedupe_prepared([manual_typed, rev], flag)) == 1


# ---------------------------------------------------------------------------------------------------------------------
# offsets
# ---------------------------------------------------------------------------------------------------------------------


def end_with_char_offsets(start, end, ctx, flag):
    cld = [CLD[0], {"startChar": start, "endChar": end, "versionTitle": "Rashi ed", "language": "he"}]
    p = prepare_link(doc(charLevelData=cld), [chunk_end("a", 1, 1), chunk_end("b", 2, 2)], flag, editions(), ctx)
    ctx.problems.clear()
    return p


def fetch_of(entry):
    return lambda ctx_, pairs: {(2, 12): entry} if entry is not None else {}


def test_char_offsets_of_a_plain_string_are_kept():
    ctx = FakeCtx()
    flag = Flagger(ctx)
    p = end_with_char_offsets(3, 8, ctx, flag)
    links.convert_char_offsets(ctx, [p], flag, fetch_of(("ok", "plain text here", "plain text here", 0)))
    assert (p.details[1].start_offset, p.details[1].end_offset) == (3, 8)
    assert ctx.stats["char_offsets_plain_equal"] == 1 and ctx.problems == []


def test_html_offsets_are_converted_to_plain_text_offsets():
    ctx = FakeCtx()
    flag = Flagger(ctx)
    p = end_with_char_offsets(10, 12, ctx, flag)  # "cd" in "<b>ab</b> cd ef"
    links.convert_char_offsets(ctx, [p], flag, fetch_of(("ok", "<b>ab</b> cd ef", "ab cd ef", 0)))
    assert (p.details[1].start_offset, p.details[1].end_offset) == (3, 5)
    assert ctx.codes() == {"char_offsets_converted": 1}


def test_char_offsets_that_cannot_be_converted_are_kept_and_flagged():
    ctx = FakeCtx()
    flag = Flagger(ctx)
    html = "<b>ab</b> cd ef"
    plain = "ab cd ef"
    for start, end, code in [(10, 99, "char_offsets_out_of_range"), (1, 4, "char_offsets_inside_markup")]:
        p = end_with_char_offsets(start, end, ctx, flag)
        links.convert_char_offsets(ctx, [p], flag, fetch_of(("ok", html, plain, 0)))
        assert ctx.codes() == {code: 1}, code
        assert (p.details[1].start_offset, p.details[1].end_offset) == (start, end)
        ctx.problems.clear()
    # a plain string shorter than the offsets: the string was edited after the link was written
    p = end_with_char_offsets(3, 80, ctx, flag)
    links.convert_char_offsets(ctx, [p], flag, fetch_of(("ok", "short", "short", 0)))
    assert ctx.codes() == {"char_offsets_out_of_range": 1}
    ctx.problems.clear()
    p = end_with_char_offsets(3, 8, ctx, flag)
    links.convert_char_offsets(ctx, [p], flag, fetch_of(("multi_string", None, None, 0)))
    assert ctx.codes() == {"char_offsets_multi_string": 1}
    ctx.problems.clear()
    links.convert_char_offsets(ctx, [p], flag, fetch_of(None))
    assert ctx.codes() == {"char_level_text_missing": 1}
    assert (p.details[1].start_offset, p.details[1].end_offset) == (3, 8)


# ---------------------------------------------------------------------------------------------------------------------
# the rows of a batch
# ---------------------------------------------------------------------------------------------------------------------


class RecordingCtx(FakeCtx):
    def __init__(self):
        super().__init__()
        self.copied = {}
        self.conn = self

    def copy(self, table, columns, rows):
        self.copied[table] = (columns, list(rows))
        return len(self.copied[table][1])

    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeAnchors:
    key_and_row = staticmethod(AnchorWriter.key_and_row)

    def __init__(self, ctx):
        pass

    def get_or_create_many(self, resolved):
        return [500 + (r.start_chunk_id or 0) for r in resolved]


def test_batch_rows(monkeypatch):
    ctx = RecordingCtx()
    monkeypatch.setattr(links, "AnchorWriter", FakeAnchors)
    monkeypatch.setattr(
        links, "copy_rows", lambda cur, table, cols, rows, n=0: ctx.copied.setdefault(table, (cols, list(rows)))
    )
    flag = Flagger(ctx)
    p1 = prepare_link(
        doc(_id="1" * 24, inline_reference={"data-order": 1}, charLevelData=CLD, score=2.5, source_text_oid=OID),
        [chunk_end("Genesis 1:1", 100, 1), range_end("Rashi on Genesis 1:1-2", 7, 8, 2)],
        flag,
        editions(),
        ctx,
    )
    p2 = prepare_link(
        doc(_id="2" * 24, type="", auto="True"), [chunk_end("a", 3), chunk_end("b", 4)], flag, editions(), ctx
    )
    n = write_batch(ctx, [p1, p2], {"commentary": 7})
    assert n == 2
    cols, link_rows = ctx.copied["link"]
    assert cols == links.LINK_COLUMNS
    assert link_rows[0][1:] == (7, True, None, 2.5, False, link_rows[0][6], None, 14)
    assert isinstance(link_rows[0][6], Json) and link_rows[0][6].value == {"data-order": 1}
    assert link_rows[1][1:] == (None, True, None, None, False, None, None, None)
    ends = ctx.copied["link_end"][1]
    assert [(e[2], e[4], e[5]) for e in ends] == [(0, None, 100), (1, 507, None), (0, None, 3), (1, None, 4)]
    assert len({e[0] for e in ends}) == 4 and ends[0][1] == ends[1][1] == link_rows[0][0]
    details = ctx.copied["link_end_detail"][1]
    assert [(d[0], d[1], d[2], d[3], d[4]) for d in details] == [
        (ends[0][0], 11, 1, 4, "word"),
        (ends[1][0], 12, 157, 212, "char"),
    ]
    assert ctx.copied[links.LINK_SOURCE][1] == [(link_rows[0][0], "1" * 24), (link_rows[1][0], "2" * 24)]
    assert ctx.stats["anchor_ends"] == 1 and ctx.stats["chunk_ends"] == 3


def test_ref_cache_row_roundtrip():
    r = Resolved(
        "range",
        "Genesis 1:1-3",
        work_id=1,
        structure_id=2,
        start_chunk_id=3,
        end_chunk_id=5,
        ordinal_lo=30,
        ordinal_hi=50,
    )
    info = links.info_from_resolved("Genesis 1:1-3", r)
    assert links.link_ref_row(info)[:3] == ("Genesis 1:1-3", 1, "range")
    assert EndInfo(*links.link_ref_row(info)).target_key() == "r:2:3:5"
    node = Resolved("node", "Foo", work_id=1, structure_id=2, node_id=9)
    assert links.info_from_resolved("Foo", node).target_key() == "n:9"
    sheet = links.info_from_resolved("Sheet 5", Resolved("sheet", "Sheet 5", sheet_id=5))
    assert (sheet.kind, sheet.reason, sheet.ok) == ("unresolved", "sheet_ref", False)
    assert chunk_end("x", 4).target_key() == "c4"


def test_make_scope_builds_a_prefix_query():
    ctx = FakeCtx()
    ctx.options.titles = ["Pirkei Avot", "Rashi on Genesis"]
    ctx.options.extra["scope_titles"] = ["Pirkei Avot", "Rashi on Genesis"]
    ctx.ids.maps["work"] = {"Pirkei Avot": 5, "Rashi on Genesis": 6}
    scope = links.make_scope(ctx)
    assert not scope.full and scope.work_ids == {5, 6}
    rx = scope.query["$or"][0]["refs.0"]["$regex"]
    import re

    assert (
        re.match(rx, "Pirkei Avot 1:1")
        and re.match(rx, "Rashi on Genesis 1:1:1")
        and not re.match(rx, "Pirkei Avotx 1")
    )


# ---------------------------------------------------------------------------------------------------------------------
# database: duplicates, deletion, the anchor writer's lock
# ---------------------------------------------------------------------------------------------------------------------


@pytest.fixture
def deferred(cursor):
    cursor.execute("SET CONSTRAINTS ALL DEFERRED")
    cursor.execute("CREATE SCHEMA IF NOT EXISTS text_model_migration")
    cursor.execute(links.SIDE_SQL)
    cursor.execute("ALTER TABLE link_end DISABLE TRIGGER link_end_unique_targets")
    return cursor


def add_link(cur, link_id, targets, auto=False, type_id=None, mongo_id=None):
    cur.execute(
        "INSERT INTO link (link_id, is_auto_generated, link_type_id) VALUES (%s, %s, %s)", (link_id, auto, type_id)
    )
    for pos, t in enumerate(targets):
        chunk, anchor = (t, None) if isinstance(t, int) else (None, t[1])
        cur.execute(
            "INSERT INTO link_end (link_id, position, chunk_id, anchor_id) VALUES (%s, %s, %s, %s)",
            (link_id, pos, chunk, anchor),
        )
    cur.execute(
        f"INSERT INTO {links.LINK_SOURCE} (link_id, mongo_id) VALUES (%s, %s)", (link_id, mongo_id or f"m{link_id}")
    )


def test_duplicate_groups_keep_one_and_delete_the_rest(deferred):
    cur = deferred
    cur.execute("INSERT INTO link_type (slug) VALUES ('t-dup-test') RETURNING link_type_id")
    tid = cur.fetchone()[0]
    base = 2_000_000_000
    add_link(cur, base + 1, [900001, 900002], auto=True, type_id=tid)
    add_link(cur, base + 2, [900002, 900001], auto=False, type_id=None)
    add_link(cur, base + 3, [900001, 900002], auto=False, type_id=tid)
    add_link(cur, base + 4, [900001, 900003], auto=True)
    cur.execute(links.DUPLICATES_SQL)
    rows = [r for r in cur.fetchall() if r[0] in range(base, base + 10)]
    assert sorted((r[0], r[1], r[2], r[3]) for r in rows) == [
        (base + 1, f"m{base + 1}", base + 3, f"m{base + 3}"),
        (base + 2, f"m{base + 2}", base + 3, f"m{base + 3}"),
    ]
    links.delete_links(cur, [base + 1, base + 2])
    cur.execute("SELECT link_id FROM link WHERE link_id BETWEEN %s AND %s ORDER BY 1", (base, base + 10))
    assert [r[0] for r in cur.fetchall()] == [base + 3, base + 4]
    cur.execute(f"SELECT count(*) FROM {links.LINK_SOURCE} WHERE link_id BETWEEN %s AND %s", (base, base + 10))
    assert cur.fetchone()[0] == 2
    cur.execute("SELECT count(*) FROM link_end WHERE link_id IN (%s, %s)", (base + 1, base + 2))
    assert cur.fetchone()[0] == 0


def test_the_link_uniqueness_trigger_still_rejects_duplicates_when_enabled(cursor):
    base = 2_000_000_100
    cursor.execute("SET CONSTRAINTS ALL DEFERRED")
    for lid in (base + 1, base + 2):
        cursor.execute("INSERT INTO link (link_id) VALUES (%s)", (lid,))
        for pos, chunk in enumerate((900011, 900012)):
            cursor.execute("INSERT INTO link_end (link_id, position, chunk_id) VALUES (%s, %s, %s)", (lid, pos, chunk))
    with pytest.raises(psycopg2.errors.UniqueViolation):
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")


class DbCtx:
    """The parts of Context that AnchorWriter uses, over the test cursor's connection."""

    def __init__(self, conn):
        self.conn = conn
        self.ids = IdMap(conn, {})
        self.stats = {}

    def copy(self, table, columns, rows):
        with self.conn.cursor() as cur:
            return copy_rows(cur, table, columns, rows)


def range_resolution(structure, start, end):
    return Resolved(
        "range",
        structure_id=structure,
        start_chunk_id=start,
        end_chunk_id=end,
        ordinal_lo=start * 10,
        ordinal_hi=end * 10,
    )


@pytest.fixture
def anchor_ctx(deferred):
    deferred.execute("CREATE SCHEMA IF NOT EXISTS text_model_migration")
    deferred.execute("DELETE FROM text_model_migration.id_map WHERE entity = 'anchor' AND key LIKE 'r:999%'")
    return DbCtx(deferred.connection)


def test_anchor_writer_takes_the_advisory_lock_and_writes_once(anchor_ctx, cursor):
    writer = AnchorWriter(anchor_ctx)
    r = range_resolution(999001, 5, 9)
    ids = writer.get_or_create_many([r, r, range_resolution(999001, 5, 9)])
    assert ids[0] == ids[1] == ids[2]
    cursor.execute("SELECT count(*) FROM anchor WHERE structure_id = 999001")
    assert cursor.fetchone()[0] == 1
    cursor.execute("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND pid = pg_backend_pid()")
    assert cursor.fetchone()[0] >= 1
    # the lock is the shared one: another session cannot take it while this transaction is open
    other = psycopg2.connect(cursor.connection.dsn)
    try:
        with other.cursor() as oc:
            oc.execute("SELECT pg_try_advisory_xact_lock(hashtext('text_model_anchor_writer'))")
            assert oc.fetchone()[0] is False
    finally:
        other.rollback()
        other.close()
    assert writer.get_or_create(r) == ids[0]


def test_anchor_writer_adopts_an_anchor_another_process_created(anchor_ctx, cursor):
    """The id map cache of this process is stale: another writer has created the anchor (and its id-map row) since."""
    writer = AnchorWriter(anchor_ctx)
    anchor_ctx.ids.load("anchor")  # the cache is loaded now, before the other writer's row exists
    cursor.execute(
        "INSERT INTO anchor (kind, structure_id, start_chunk_id, end_chunk_id, ordinal_range) "
        "VALUES ('range', 999002, 1, 2, int8range(10, 20, '[]')) RETURNING anchor_id"
    )
    other_id = cursor.fetchone()[0]
    cursor.execute(
        "INSERT INTO text_model_migration.id_map (entity, key, id) VALUES ('anchor', 'r:999002:1:2', %s) "
        "ON CONFLICT (entity, key) DO UPDATE SET id = EXCLUDED.id",
        (other_id,),
    )
    r = range_resolution(999002, 1, 2)
    assert writer.get_or_create_many([r]) == [other_id]
    assert writer.get_or_create(r) == other_id
    cursor.execute("SELECT count(*) FROM anchor WHERE structure_id = 999002")
    assert cursor.fetchone()[0] == 1


def test_anchor_writer_adopts_by_natural_key_when_the_id_map_lags(anchor_ctx, cursor):
    """Another process's anchor row is committed but its id-map row is not visible yet: the anchor table decides."""
    writer = AnchorWriter(anchor_ctx)
    cursor.execute(
        "INSERT INTO anchor (kind, structure_id, start_chunk_id, end_chunk_id, ordinal_range) "
        "VALUES ('section', 999003, 3, 4, int8range(30, 40, '[]')) RETURNING anchor_id"
    )
    existing = cursor.fetchone()[0]
    r = range_resolution(999003, 3, 4)
    assert writer.get_or_create_many([r]) == [existing]
    node = Resolved("node", structure_id=999003, node_id=424242)
    first = writer.get_or_create(node)
    assert writer.get_or_create_many([node]) == [first]
    cursor.execute("SELECT count(*) FROM anchor WHERE structure_id = 999003")
    assert cursor.fetchone()[0] == 2


def test_the_anchor_lock_serialises_two_writers():
    """Two real sessions: the second blocks until the first transaction ends."""
    from text_model.tests.conftest import _connect

    a, b = _connect(), _connect()
    try:
        with a.cursor() as ca:
            ca.execute(ANCHOR_LOCK_SQL)
        got = []

        def second():
            with b.cursor() as cb:
                cb.execute(ANCHOR_LOCK_SQL)
                got.append(True)
            b.rollback()

        t = threading.Thread(target=second)
        t.start()
        t.join(timeout=0.5)
        assert t.is_alive() and not got
        a.rollback()
        t.join(timeout=5)
        assert got == [True]
    except psycopg2.OperationalError:
        pytest.skip("text_model database not reachable")
    finally:
        a.rollback()
        b.rollback()
        a.close()
        b.close()


# ---------------------------------------------------------------------------------------------------------------------
# passages, address aliases, parasha term anchors (small units, with a stand-in Mongo and resolver)
# ---------------------------------------------------------------------------------------------------------------------


class FakeCursorDocs(list):
    def sort(self, *a, **k):
        return self


class FakeCollection:
    def __init__(self, docs):
        self.docs = docs

    def find(self, *a, **k):
        return FakeCursorDocs(self.docs)


class FakeMongo:
    def __init__(self, **collections):
        for name, docs in collections.items():
            setattr(self, name, FakeCollection(docs))


class FakeResolver:
    def __init__(self, table):
        self.table = table

    def resolve(self, ref):
        return self.table.get(ref) or Resolved("unresolved", ref, "segment_has_no_text")


class UnitCtx(RecordingCtx):
    def __init__(self, mongo, table, linker_slugs=("mishnah",)):
        super().__init__()
        self.mongo = mongo
        self.options.extra["resolver"] = FakeResolver(table)
        self.linker_slugs = linker_slugs
        self.executed = []
        self.ids.maps["work"] = {"Zohar": 1, "Genesis": 2}
        self.ids.maps["term"] = {"Bereshit": 77}

    def execute(self, sql, params=None):
        self.executed.append((sql.split()[0] + " " + sql.split()[2], params))
        if sql.startswith("SELECT slug FROM linker_term"):
            return [(s,) for s in self.linker_slugs]
        return None

    def execute_values(self, sql, rows, template=None):
        self.copied["execute_values"] = list(rows)
        return len(rows)


class StubAnchors:
    def __init__(self, ctx):
        pass

    def get_or_create(self, r):
        return 900 + (r.start_chunk_id or r.node_id or 0) * 100 + (r.end_chunk_id or 0)


def resolved_range(a, b, work=2):
    return Resolved("range", work_id=work, structure_id=5, start_chunk_id=a, end_chunk_id=b, ordinal_lo=a, ordinal_hi=b)


FULL = Scope(True, [], set(), None)


def test_passages_chunks_become_one_segment_anchors_and_problems_are_coded(monkeypatch):
    monkeypatch.setattr(links, "AnchorWriter", StubAnchors)
    table = {
        "Genesis 1:1": Resolved("chunk", work_id=2, structure_id=5, chunk_id=11, ordinal_lo=11, ordinal_hi=11),
        "Genesis 1:1-3": resolved_range(11, 13),
        "Genesis 1:1-3 again": resolved_range(11, 13),
    }
    docs = [
        {"_id": "a" * 24, "full_ref": "Genesis 1:1", "type": "Sugya", "source": "Steinsaltz", "ref_list": ["x"]},
        {
            "_id": "b" * 24,
            "full_ref": "Genesis 1:1-3",
            "type": "Mishnah",
            "source": "S",
            "ref_list": [],
            "match_templates": [
                {"term_slugs": ["mishnah"]},
                {"term_slugs": ["nope"]},
                "bad",
                {"term_slugs": ["mishnah"], "scope": "x"},
            ],
        },
        {
            "_id": "c" * 24,
            "full_ref": "Genesis 1:1-3 again",
            "type": "odd",
            "source": "S",
            "ref_list": [],
            "same_as": ["q"],
            "extra": 1,
        },
        {"_id": "d" * 24, "full_ref": "Genesis 9:9", "type": "Sugya", "source": "S", "ref_list": []},
    ]
    ctx = UnitCtx(FakeMongo(passage=docs), table)
    n = links.load_passages(ctx, "passages", FULL)
    assert n == 2
    passages = ctx.copied["passage"][1]
    assert [(p[1], p[2], p[3]) for p in passages] == [(2011, "Sugya", "Steinsaltz"), (2013, "Mishnah", "S")]
    assert ctx.copied["match_template"][1] == [(passages[1][0], 0, None, ["mishnah"])]
    assert ctx.codes() == {
        "passage_unknown_linker_term": 1,
        "passage_bad_match_template": 2,
        "passage_unknown_type": 1,
        "passage_same_as_dropped": 1,
        "unknown_field": 1,
        "passage_duplicate_anchor": 1,
        "passage_unresolved": 1,
    }


def test_address_aliases_per_work_and_problem_codes():
    table = {"Zohar 1:1": resolved_range(1, 1, 1), "Genesis 1:1": resolved_range(1, 1, 2)}
    docs = [
        {"_id": "1", "index_title": "Zohar", "data": {"mapping": {"Zohar.1.1": "Zohar 1:1", "Zohar.1.2": "Nowhere 9"}}},
        {"_id": "2", "index_title": "Not a work", "data": {"mapping": {"a": "b"}}},
        {"_id": "3", "index_title": "Genesis", "data": {"mapping": {"a": 5}}},
        {"_id": "4", "index_title": "Genesis", "data": {"mapping": {"G.1": "Genesis 1:1-2"}, "other": 1}, "stray": 1},
    ]
    ctx = UnitCtx(FakeMongo(legacy_ref_data=docs), table)
    n = links.load_aliases(ctx, "address_aliases", FULL)
    assert n == 3
    assert ctx.copied["address_alias"][1] == [(2, "G.1", "Genesis 1:1-2")]  # last copy wins in the stand-in
    assert ctx.codes() == {
        "alias_target_unresolved": 1,
        "alias_work_not_migrated": 1,
        "alias_bad_mapping": 1,
        "unknown_field": 2,
    }


def test_term_anchors(monkeypatch):
    monkeypatch.setattr(links, "AnchorWriter", StubAnchors)
    table = {"Genesis 1:1-6:8": resolved_range(10, 20), "Genesis 6:9-11:32": resolved_range(21, 30)}
    docs = [
        {"name": "Bereshit", "ref": "Genesis 1:1-6:8"},
        {"name": "Unknown term", "ref": "Genesis 6:9-11:32"},
        {"name": "Bereshit", "ref": "Genesis 99:1"},
    ]
    ctx = UnitCtx(FakeMongo(term=docs), table)
    n = links.load_term_anchors(ctx, "parasha_terms", None)
    assert n == 1 and ctx.copied["execute_values"] == [(77, 1920)]
    assert ctx.codes() == {"term_not_loaded": 1, "term_ref_unresolved": 1}


# --- check_text_model_links: the expected rule `char_offsets_converted_to_plain_text` ------------------------------


def _pg(start, end, unit="char", edition=1095):
    return (edition, start, end, unit, None, None, None)


def test_compare_details_psalms_99_end_only_conversion_is_the_expected_rule():
    """Psalms 99:1-9 / Siddur Edot HaMizrach, Kabbalat Shabbat 6: 22 characters of tags before the end offset."""
    from text_model.migration.links_compare import compare_details

    mongo = {
        0: {"edition_id": 1494, "start": 0, "end": 77, "unit": "word"},
        1: {"edition_id": 1095, "start": 0, "end": 82, "unit": "char"},
    }
    assert compare_details(mongo, {0: _pg(0, 77, "word", 1494), 1: _pg(0, 60)}) is None  # expected rule, not a diff
    assert compare_details(mongo, {0: _pg(0, 77, "word", 1494), 1: _pg(0, 82)}) is True  # unchanged


def test_compare_details_start_and_end_conversion_and_real_differences():
    from text_model.migration.links_compare import compare_details

    mongo = {1: {"edition_id": 385, "start": 33, "end": 88, "unit": "char"}}
    assert compare_details(mongo, {1: _pg(33, 84, edition=385)}) is None
    assert compare_details(mongo, {1: _pg(26, 81, edition=385)}) is None
    # a real difference: an offset that grew, another edition, another unit, a missing end
    assert compare_details(mongo, {1: _pg(33, 90, edition=385)}) is False
    assert compare_details(mongo, {1: _pg(33, 84, edition=386)}) is False
    assert compare_details(mongo, {1: _pg(33, 84, "word", 385)}) is False
    assert compare_details(mongo, {}) is False
    # a word-offset end must match exactly
    assert (
        compare_details({0: {"edition_id": 1, "start": 0, "end": 7, "unit": "word"}}, {0: _pg(0, 6, "word", 1)})
        is False
    )
