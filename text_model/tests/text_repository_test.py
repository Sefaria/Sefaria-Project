"""The pure parts of the text read path (domains `version`, `text`, `availability`): array shapes, address
conversion, projections, version order. No database is needed; the parity suites cover the queries."""

import re

import pytest

from text_model.repository import text_content, versions
from text_model.repository.availability import count_array
from text_model.repository.mongo_face import matches


def test_build_jagged_pads_gaps_like_mongo():
    items = [((0, 0), "a"), ((0, 2), "c"), ((2, 1), "x")]
    assert text_content.build_jagged(items, 2) == [["a", "", "c"], [], ["", "x"]]


def test_build_jagged_depth_one_and_start():
    assert text_content.build_jagged([((1,), "b"), ((3,), "d")], 1) == ["", "b", "", "d"]
    # a slice starting at top-level position 5: positions are relative to it
    assert text_content.build_jagged([((5, 0), "a"), ((6, 1), "b")], 2, start=5) == [["a"], ["", "b"]]


def test_build_jagged_has_no_trailing_placeholders():
    # Mongo arrays can end in empty placeholders; the stored text has none (complete-model.md 4.1)
    assert text_content.build_jagged([((0, 0), "a")], 2) == [["a"]]


def test_count_array_pads_with_zero():
    assert count_array([((0, 1), 2), ((1, 0), 1)], 2) == [[0, 2], [1]]


OFFSETS = {"2": [0, 10, 25]}  # Zohar-style: the numbering of each section continues the previous one


@pytest.mark.parametrize(
    ("address", "raw"),
    [((1, 1), (0, 0)), ((2, 11), (1, 0)), ((3, 27), (2, 1))],
)
def test_raw_indices_subtract_offsets(address, raw):
    assert text_content.raw_indices(address, OFFSETS) == raw
    assert text_content.displayed_number(raw[:1], raw[1], OFFSETS) == address[1]


def test_raw_indices_without_offsets():
    assert text_content.raw_indices((3, 5), None) == (2, 4)


def test_projection_slice_of_part_projection():
    proj = {"title": 1, "_id": 0, "chapter.Bereshit": {"$slice": [2, 3]}, "chapter.hacky_dummy_key": 1}
    assert versions.projection_slice(proj) == (("Bereshit",), 2, 3)
    assert versions.projection_slice({"title": 1, "chapter": 1}) == ((), 0, None)
    assert versions.projection_slice({"title": 1}) is None


def test_pgdoc_builds_chapter_only_when_read():
    calls = []
    doc = versions.PgDoc(title="Genesis")
    doc.lazy_chapter = lambda: calls.append(1) or [["a"]]
    assert "chapter" not in doc and not calls
    assert doc.get("chapter") == [["a"]]
    assert doc["chapter"] == [["a"]] and calls == [1]


def _row(title, priority, primary, public_id="0" * 24):
    from bson import ObjectId

    doc = versions.PgDoc(_id=ObjectId(public_id), versionTitle=title)
    return versions.VersionRow(doc, 1, 1, None, priority, primary, title)


def test_decided_version_order():
    rows = [_row("B", 1, False), _row("A", 1, False), _row("Z", 1, True), _row("C", None, True), _row("D", 2, False)]
    assert [r.edition_title for r in sorted(rows, key=versions.order_key)] == ["D", "Z", "A", "B", "C"]


def test_mongo_tie_order_is_by_id():
    rows = [_row("A", 1, True, "b" * 24), _row("B", 1, False, "a" * 24)]
    with versions.mongo_tie_order():
        assert [r.edition_title for r in sorted(rows, key=versions.order_key)] == ["B", "A"]
    assert [r.edition_title for r in sorted(rows, key=versions.order_key)] == ["A", "B"]


def test_compiled_regex_condition():
    # Ref.condition_query(actual_lang=...) sends a compiled pattern as the value
    assert matches({"versionTitle": "Foo [fr]"}, {"versionTitle": re.compile(r"\[fr\]$")})
    assert not matches({"versionTitle": "Foo"}, {"versionTitle": re.compile(r"\[fr\]$")})


# ---- strings where a section belongs (Decided 54) ----------------------------------------------------------------


def test_build_jagged_places_a_string_where_a_section_belongs():
    # Keter Malkhut, edition "Tikkun Midot HaNefesh": strings one level above the node's segments, as MongoDB holds them
    assert text_content.build_jagged([((0,), "a"), ((2,), "c")], 2) == ["a", [], "c"]
    # next to sections of segments of the same edition, and in a slice
    assert text_content.build_jagged([((0,), "a"), ((1, 1), "b")], 2) == ["a", ["", "b"]]
    assert text_content.build_jagged([((5,), "a"), ((6, 0), "b")], 2, start=5) == ["a", ["b"]]


def test_raw_indices_stop_at_the_padding_of_a_section_level_string():
    # stored at the node's depth with 0 below its own level (refs.SECTION_STRING_PAD): its array position is shorter
    assert text_content.raw_indices((4, 0), None) == (3,)
    assert text_content.raw_indices((2, 11, 0), OFFSETS) == (1, 0)


def test_count_array_section_level_string_counts_only_without_text_below():
    # MongoDB's JaggedIntArray._add treats a number met by a list as an empty list
    assert count_array([((0,), 1), ((0, 0), 1), ((0, 1), 1)], 2) == [[1, 1]]
    assert count_array([((0, 0), 1), ((0,), 1)], 2) == [[1]]  # either order
    assert count_array([((0,), 2), ((1, 0), 1)], 2) == [2, [1]]  # alone: the count stays at the section


# ---- linker spans on dash-form dibbur hamatchil strings (Decided 54) ---------------------------------------------


def _chunk(*spans):
    from sefaria.model.marked_up_text_chunk import MarkedUpTextChunk

    return MarkedUpTextChunk(
        {
            "ref": "Rashi on Berakhot 2a:1:2",
            "versionTitle": "Vilna Edition",
            "language": "he",
            "spans": [{"charRange": list(r), "text": t, "type": "citation", "ref": "Berakhot 3a:4"} for r, t in spans],
        }
    )


MONGO = "עד סוף - שליש הלילה כדמפרש בגמרא ומשם"  # what MongoDB holds: `dh - body`
RENDERED = "<b>עד סוף</b> - שליש הלילה כדמפרש בגמרא ומשם"  # Postgres: the split DH renders bold (Decided 50)


def _span(text, source=MONGO):
    start = source.index(text)
    return (start, start + len(text)), text


def test_spans_after_the_dibbur_hamatchil_are_rebased_and_keep_mongo_offsets():
    chunk = _chunk(_span("בגמרא"))
    mongo = chunk.apply_spans_to_text(MONGO)
    assert chunk.apply_spans_to_text(RENDERED) == RENDERED  # MongoDB's guard drops the link on the bold rendering
    out = text_content.apply_linker_spans(chunk, RENDERED)
    assert out == "<b>עד סוף</b>" + mongo[len("עד סוף") :]
    assert f"data-range={MONGO.index('בגמרא')}-" in out  # the anchor shows MongoDB's offsets


def test_spans_inside_the_dibbur_hamatchil_are_wrapped_inside_the_bold():
    chunk = _chunk(_span("סוף"), _span("שליש"))
    out = text_content.apply_linker_spans(chunk, RENDERED)
    mongo = chunk.apply_spans_to_text(MONGO)
    assert out.startswith("<b>עד <a ") and out.replace("<b>", "", 1).replace("</b>", "", 1) == mongo


def test_a_span_across_the_end_of_the_dibbur_hamatchil_is_applied_as_mongo_applies_it():
    chunk = _chunk(_span("עד סוף - שליש"), _span("בגמרא"))
    assert text_content.apply_linker_spans(chunk, RENDERED) == chunk.apply_spans_to_text(MONGO)


def test_stale_spans_stay_unapplied():
    chunk = _chunk(((0, 5), "something else"))
    assert text_content.apply_linker_spans(chunk, RENDERED) == RENDERED


def test_a_bold_dibbur_hamatchil_with_a_dash_separator_is_not_rebased():
    # MongoDB already holds `<b>dh</b> - body`: its spans count that string, which the rendering equals
    chunk = _chunk(_span("בגמרא", RENDERED))
    assert text_content.apply_linker_spans(chunk, RENDERED) == chunk.apply_spans_to_text(RENDERED)
    assert "<a " in text_content.apply_linker_spans(chunk, RENDERED)


def test_strings_without_a_dash_dibbur_hamatchil_use_mongos_method():
    html = "<b>א.</b> בגמרא"
    chunk = _chunk(_span("בגמרא", html))
    assert text_content.apply_linker_spans(chunk, html) == chunk.apply_spans_to_text(html)
