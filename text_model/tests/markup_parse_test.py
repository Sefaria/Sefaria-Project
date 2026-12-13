"""Unit tests for text_model.markup: styles, footnotes, markers, entities, dibbur hamatchil, fallbacks, round trip."""

import json

import pytest

from text_model.markup import EditionRules, parse, render
from text_model.markup import parser as parser_module


def rt(html, **kw):
    p = parse(html, **kw)
    assert render(p) == html
    return p


def styles(p):
    return [(s.style, s.char_start, s.char_end, s.depth) for s in p.styles]


# ---- plain text, entities -------------------------------------------------------------------------------------


def test_plain_and_empty():
    assert rt("").plain_text == ""
    p = rt("שָׁלוֹם עליכם")
    assert p.plain_text == "שָׁלוֹם עליכם" and not p.styles and p.raw_html is None


def test_offsets_are_code_points_with_combining_marks():
    html = "בְּרֵאשִׁית <b>x</b>"
    p = rt(html)
    assert p.plain_text == "בְּרֵאשִׁית x"
    s = p.styles[0]
    assert p.plain_text[s.char_start : s.char_end] == "x"


def test_canonical_entities_decode_without_rows():
    p = rt("a &amp; b &lt;c&gt;")
    assert p.plain_text == "a & b <c>" and not p.styles


@pytest.mark.parametrize(
    "html,plain,raw",
    [
        ("a&nbsp;b", "a b", "&nbsp;"),
        ("a&lrm;b", "a‎b", "&lrm;"),
        ("a&thinsp;b", "a b", "&thinsp;"),
        ("AT&T", "AT&T", "&"),
        ("a > b", "a > b", ">"),
        ("x < 5", "x < 5", "<"),
        ("&#x003E;", ">", "&#x003E;"),
        ("&#38;", "&", "&#38;"),
    ],
)
def test_raw_run_entities(html, plain, raw):
    p = rt(html)
    assert p.plain_text == plain
    runs = [s for s in p.styles if s.style == "raw_run"]
    assert len(runs) == 1 and runs[0].html_attrs_raw == raw
    assert p.plain_text[runs[0].char_start : runs[0].char_end] == plain[runs[0].char_start : runs[0].char_end]


def test_unknown_entity_is_flagged_and_kept():
    p = rt("a &bogus; b")
    assert any(f.code == "unknown_entity" for f in p.flags)


def test_literal_literal_literal_entity_text_amp_lt():
    p = rt("&amp;lt;")
    assert p.plain_text == "&lt;" and not p.styles


# ---- styles ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "html,style,tag_raw",
    [
        ("<b>x</b>", "bold", None),
        ("<strong>x</strong>", "bold", "strong"),
        ("<B>x</B>", "bold", "B"),
        ("<i>x</i>", "italic", None),
        ("<em>x</em>", "italic", "em"),
        ("<small>x</small>", "small", None),
        ("<big>x</big>", "big", None),
        ("<u>x</u>", "underline", None),
        ("<sup>x</sup>", "superscript", None),
        ("<sub>x</sub>", "subscript", None),
        ("<span>x</span>", "css_class", None),
        ('<span dir="rtl">x</span>', "direction", None),
        ('<a dir="rtl">x</a>', "direction", "a"),
        ('<span class="poetry indentAll">x</span>', "poetry_indent", None),
        ('<span class="poetry indentAllDouble">x</span>', "poetry_indent_double", None),
        ('<span class="it-text">x</span>', "it_text", None),
        ('<i class="instruction">x</i>', "instruction", None),
        ('<span class="mam-kq-q">x</span>', "css_class", None),
        ('<sup class="mystery">x</sup>', "css_class", "sup"),
    ],
)
def test_range_styles(html, style, tag_raw):
    p = rt(html)
    assert [(s.style, s.char_start, s.char_end, s.depth, s.tag_raw) for s in p.styles] == [(style, 0, 1, 0, tag_raw)]
    assert p.styles[0].html_attrs_raw is None


def test_bare_anchor_is_css_class_with_tag_raw():
    p = rt("<a>x</a>")
    assert (p.styles[0].style, p.styles[0].tag_raw, p.styles[0].html_attrs) == ("css_class", "a", None)


def test_style_attrs_payloads():
    assert rt('<span dir="ltr">x</span>').styles[0].html_attrs == {"dir": "ltr"}
    assert rt('<span class="font1">x</span>').styles[0].html_attrs == {"class": "font1"}
    assert rt("<span>x</span>").styles[0].html_attrs is None
    assert rt('<span class="poetry indentAll">x</span>').styles[0].html_attrs is None


def test_points_br_and_img():
    p = rt("a<br>b<br/>c<br />d")
    assert [(s.style, s.char_start, s.char_end, s.html_attrs_raw) for s in p.styles] == [
        ("line_break", 1, 1, None),
        ("line_break", 2, 2, "/"),
        ("line_break", 3, 3, " /"),
    ]
    p = rt('x<img alt="a &amp; b" class="image-in-text" src="data:image/png;base64,AAA">y')
    img = p.styles[0]
    assert img.style == "image" and img.char_start == img.char_end == 1
    assert img.html_attrs == {"alt": "a & b", "class": "image-in-text", "src": "data:image/png;base64,AAA"}
    assert img.html_attrs_raw is None
    assert rt('<img src="x.png">').styles[0].html_attrs == {"src": "x.png"}


def test_nesting_depth_and_equal_ranges():
    p = rt("<b><i>x</i></b>")
    assert styles(p) == [("bold", 0, 1, 0), ("italic", 0, 1, 1)]
    p = rt("<b></b><i></i>")
    assert styles(p) == [("bold", 0, 0, 0), ("italic", 0, 0, 0)]
    p = rt("<b><i></i></b>")
    assert styles(p) == [("bold", 0, 0, 0), ("italic", 0, 0, 1)]
    p = rt("<b>a</b><i>b</i><small>c<big>d</big>e</small>")
    assert [s.position for s in p.styles] == [0, 1, 2, 3]


def test_overlap_style_in_different_branches_keeps_order():
    p = rt("<small>a<br>b</small><br>c<b>d</b>")
    assert [(s.style, s.depth) for s in p.styles] == [("small", 0), ("line_break", 1), ("line_break", 0), ("bold", 0)]


def test_non_canonical_spelling_kept():
    for html in (
        "<b >x</b>",
        "<b/>x</b>",
        "<SPAN class='font1'>x</SPAN>",
        '<span  class = "font1">x</span>',
        "<span dir='rtl'>x</span>",
    ):
        p = rt(html)
        assert p.raw_html is None, html
        assert p.styles[0].html_attrs_raw is not None, html


def test_unclosed_tags():
    p = rt("a<i>b<b>c")
    assert [(s.style, s.is_unclosed, s.char_end) for s in p.styles] == [("italic", True, 3), ("bold", True, 3)]
    assert any(f.code == "unclosed_tag" for f in p.flags)


def test_unknown_class_is_flagged_but_a_css_class_row():
    p = rt('<span class="brand-new">x</span>')
    assert p.styles[0].style == "css_class" and p.styles[0].html_attrs == {"class": "brand-new"}
    assert [f for f in p.flags if f.code == "unknown_class"][0].detail == "brand-new"
    assert not [f for f in rt('<span class="font1">x</span>').flags if f.code == "unknown_class"]


def test_json_key_order_does_not_matter():
    p = parse('<img src="a" alt="b" class="c">')
    p.styles[0].html_attrs = dict(reversed(list(p.styles[0].html_attrs.items())))
    assert render(p) == parse('<img src="a" alt="b" class="c">').raw_html or p.styles[0].html_attrs_raw is not None
    assert (
        render(p) == '<img src="a" alt="b" class="c">'
    )  # kept via html_attrs_raw because the source order is not sorted


# ---- footnotes ------------------------------------------------------------------------------------------------


def test_footnote_pair():
    html = 'a<sup class="footnote-marker">1</sup><i class="footnote">note <b>bold</b></i> b'
    p = rt(html)
    assert p.plain_text == "a b" and not p.styles
    fn = p.footnotes[0]
    assert (fn.char_start, fn.marker_label, fn.html_attrs_raw, fn.depth) == (1, "1", None, 0)
    assert fn.body.plain_text == "note bold" and fn.body.styles[0].style == "bold"


def test_footnote_label_forms():
    for label in ("*", "א)", "(3)", "iv,2", "", "a &amp; b"):
        p = rt(f'x<sup class="footnote-marker">{label}</sup><i class="footnote">n</i>')
        assert p.footnotes[0].marker_label == label.replace("&amp;", "&")


def test_footnote_marker_only_and_body_only_and_whitespace_between():
    p = rt('a<sup class="footnote-marker">1</sup> b')
    assert p.footnotes[0].body is None and p.footnotes[0].marker_label == "1"
    p = rt('a<i class="footnote">only body</i>')
    assert p.footnotes[0].marker_label is None and p.footnotes[0].body.plain_text == "only body"
    p = rt('a<sup class="footnote-marker">1</sup> <i class="footnote">n</i>')
    assert len(p.footnotes) == 2 and p.plain_text == "a "


def test_end_footnote():
    p = rt('a<sup class="endFootnote">12</sup>b')
    fn = p.footnotes[0]
    assert fn.body is None and fn.marker_label == "12" and fn.html_attrs_raw == ' class="endFootnote"'


def test_footnote_empty_body_and_nested_footnote_and_nested_italic():
    p = rt('a<sup class="footnote-marker">1</sup><i class="footnote"></i>')
    assert p.footnotes[0].body.plain_text == ""
    p = rt(
        'a<sup class="footnote-marker">1</sup><i class="footnote">x<sup class="footnote-marker">2</sup><i class="footnote">in</i>y</i>'
    )
    assert p.footnotes[0].body.footnotes[0].body.plain_text == "in"
    p = rt('a<sup class="footnote-marker">1</sup><i class="footnote"><i>it</i> rest</i>b')
    assert p.footnotes[0].body.plain_text == "it rest" and p.plain_text == "ab"


def test_footnote_inside_other_markup_has_depth():
    p = rt('<b>a<sup class="footnote-marker">1</sup><i class="footnote">n</i>b</b>')
    assert (p.footnotes[0].depth, p.footnotes[0].char_start) == (1, 1)


def test_footnote_non_canonical_attributes_use_json():
    p = rt("a<sup class='footnote-marker'>1</sup><i class='footnote'>n</i>")
    assert json.loads(p.footnotes[0].html_attrs_raw) == {"i": " class='footnote'", "sup": " class='footnote-marker'"}
    p = rt("a<sup class='footnote-marker'>1</sup><i class=\"footnote\">n</i>")
    assert json.loads(p.footnotes[0].html_attrs_raw) == {"sup": " class='footnote-marker'"}


def test_footnote_body_with_bad_markup_falls_back_alone():
    p = rt('a<sup class="footnote-marker">1</sup><i class="footnote">x</b>y</i>b')
    assert p.raw_html is None
    assert p.footnotes[0].body.raw_html == "x</b>y" and p.footnotes[0].body.raw_html_reason == "stray_close_tag"


# ---- markers --------------------------------------------------------------------------------------------------


def test_commentator_marker_point():
    p = rt('a<i data-commentator="Rashi" data-label="⚬" data-order="3"></i>b')
    m = p.markers[0]
    assert (m.kind, m.char_start, m.char_end) == ("commentator", 1, 1)
    assert m.marker_data == {"commentator": "Rashi", "label": "⚬", "order": "3"} and m.html_attrs_raw is None
    p = rt('<i data-commentator="Rashi" data-order="3"></i>')
    assert p.markers[0].marker_data == {"commentator": "Rashi", "order": "3"}
    p = rt('<i data-order="3" data-commentator="Rashi"></i>')  # non-alphabetical source order is kept raw
    assert p.markers[0].html_attrs_raw == ' data-order="3" data-commentator="Rashi"'


def test_page_break_marker():
    p = rt('a<i data-overlay="Vilna Pages" data-value="2b"></i>b')
    assert p.markers[0].kind == "page_break"
    assert p.markers[0].marker_data == {"overlay": "Vilna Pages", "value": "2b"}


def test_citation_marker_range_with_nesting():
    html = '<a class="refLink" data-ref="Genesis 1:1" href="/Genesis.1.1">see <i>it</i></a>'
    p = rt(html)
    m = p.markers[0]
    assert (m.kind, m.char_start, m.char_end) == ("citation", 0, 6)
    assert m.marker_data == {"class": "refLink", "ref": "Genesis 1:1", "href": "/Genesis.1.1"}
    assert m.target_chunk_id is None and m.target_anchor_id is None
    assert p.styles[0].depth == 1
    p = rt(
        '<a class="refLink" data-ref="X" data-scroll-link="true" data-ven="1" data-vhe="2" href="/x" dir="rtl">t</a>'
    )
    assert set(p.markers[0].marker_data) == {"class", "ref", "scroll_link", "ven", "vhe", "href", "dir"}


# ---- dibbur hamatchil -----------------------------------------------------------------------------------------


def test_dh_default_pair_split_and_offsets_count_the_body():
    html = "<b>אבל.</b> body <i>it</i>"
    p = rt(html, is_commentary_candidate=True)
    assert p.dibbur_hamatchil == "אבל" and p.plain_text == "body it"
    assert (p.dh_close, p.dh_separator) == (".", " ")
    assert styles(p) == [("italic", 5, 7, 0)]


def test_dh_only_when_candidate():
    p = rt("<b>אבל.</b> body")
    assert p.dibbur_hamatchil is None and p.styles[0].style == "bold"


@pytest.mark.parametrize(
    "html",
    [
        "<b>x</b> body",  # close "." missing
        " <b>x.</b> body",  # whitespace before the bold
        "<strong>x.</strong> body",
        "<b>x.</b>body",  # separator missing
        "<b>x.</b>",  # whole string is the bold run
        "<b><small>x</small>.</b> body",  # markup inside the bold
        "<b>x&nbsp;.</b> body",  # non-canonical entity inside the bold
        "<b>.</b> body",  # empty dibbur hamatchil
        "x - body",  # unbolded dash form
        "<b>x.</b> <b>y</b> z",  # later bold stays a style (this one splits, see next test)
    ][:-1],
)
def test_dh_stays_unsplit(html):
    p = rt(html, is_commentary_candidate=True)
    assert p.dibbur_hamatchil is None and p.raw_html is None


def test_dh_later_bold_stays_a_style_and_entities_in_dh():
    p = rt("<b>x &amp; y.</b> <b>y</b> z", is_commentary_candidate=True)
    assert p.dibbur_hamatchil == "x & y" and [s.style for s in p.styles] == ["bold"]


@pytest.mark.parametrize(
    "close,sep,html",
    [
        (":", " ", "<b>x:</b> body"),
        ("", " ", "<b>x</b> body"),
        (" ", "", "<b>x </b>body"),
        (".", "<br>", "<b>x.</b><br>body"),
        ("", "", "<b>x</b>"),
        (", ", "  ", "<b>x, </b>  body"),
    ],
)
def test_dh_edition_pairs(close, sep, html):
    rules = EditionRules(close, sep)
    p = rt(html, is_commentary_candidate=True, edition_rules=rules)
    assert p.dibbur_hamatchil == "x"
    assert render(p, edition_rules=rules) == html
    assert parse(html, is_commentary_candidate=True).dibbur_hamatchil is None  # default pair does not fit


def test_dh_partial_rules_use_default_for_none():
    p = rt("<b>x:</b> body", is_commentary_candidate=True, edition_rules=EditionRules(dibbur_hamatchil_close=":"))
    assert p.dibbur_hamatchil == "x"


def test_dh_body_that_cannot_parse_leaves_string_unsplit_or_fallback():
    p = rt("<b>x.</b> a</i>", is_commentary_candidate=True)
    assert p.raw_html == "<b>x.</b> a</i>" and p.dibbur_hamatchil is None


def test_dh_footnote_in_body():
    p = rt('<b>x.</b> y<sup class="footnote-marker">1</sup><i class="footnote">n</i>', is_commentary_candidate=True)
    assert p.dibbur_hamatchil == "x" and p.footnotes[0].char_start == 1


# ---- fallbacks (one per reason) ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "html,reason",
    [
        ("a <the folio> b", "unknown_tag"),
        ('<b class="x">y</b>', "unknown_attribute"),
        ('<span style="font-size:1px">y</span>', "unknown_attribute"),
        ("<span dir>y</span>", "unknown_attribute"),
        ('<span class="a" class="b">y</span>', "unknown_attribute"),
        ('<i data-value="x">y</i>', "unsupported_attribute_combination"),
        ('<span class="a" dir="rtl">y</span>', "unsupported_attribute_combination"),
        ('<a href="http://x">y</a>', "unsupported_attribute_combination"),
        ('<span class="">y</span>', "empty_class"),
        ("<i class='footnote\"'>y</i>", "footnote_variant"),
        ('<sup class="footnotes">1</sup>', "footnote_variant"),
        ("a <b c", "malformed_tag"),
        ("a </ b>", "malformed_tag"),
        ('<span class="x"y=>y</span>', "bad_attributes"),
        ("<b>x</b >", "nonstandard_close_tag"),
        ("<b>x</i>", "stray_close_tag"),
        ("x</b>", "stray_close_tag"),
        ("<b><i>x</b></i>", "misnested_close_tag"),
        ('<sup class="footnote-marker">1</sup><i class="footnote">open', "unclosed_footnote"),
        ('<sup class="footnote-marker"><b>1</b></sup>', "footnote_label_markup"),
        ('<sup class="footnote-marker">1', "footnote_label_markup"),
        ('<sup class="footnote-marker">&nbsp;</sup>', "footnote_label_entities"),
        ('<a class="refLink" data-ref="x">open', "unclosed_marker"),
        ('<A class="refLink" data-ref="x">t</A>', "marker_tag_case"),
        ('<i class="footnote">x</I>', "nonstandard_close_tag"),
    ],
)
def test_fallback_reasons(html, reason):
    p = parse(html)
    assert p.raw_html == html and p.raw_html_reason == reason
    assert render(p) == html
    assert any(f.code == "fallback_" + reason for f in p.flags)
    assert not p.styles and not p.footnotes and not p.markers
    assert p.dibbur_hamatchil is None


def test_fallback_unknown_tag_and_attribute_flags():
    assert any(f.code == "unknown_tag" and f.detail == "folio" for f in parse("<folio>x").flags)
    assert any(f.code == "unknown_attribute" for f in parse('<b class="x">y</b>').flags)


def test_fallback_plain_text_is_tag_stripped():
    assert parse("a <i>b</b> &amp; c").plain_text == "a b & c"


def test_parser_error_never_raises(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("boom")

    monkeypatch.setattr(parser_module, "_parse_markup", boom)
    p = parse("<b>x</b>")
    assert p.raw_html == "<b>x</b>" and p.raw_html_reason == "parser_error"
    assert any(f.code == "fallback_parser_error" and "boom" in f.detail for f in p.flags)
    assert parse(None).raw_html_reason == "parser_error"  # even a non-string input


def test_roundtrip_mismatch_is_detected(monkeypatch):
    real = parser_module._from_state

    def wrong(st, flags):
        p = real(st, flags)
        p.plain_text += "!"
        return p

    monkeypatch.setattr(parser_module, "_from_state", wrong)
    p = parse("<b>x</b>")
    assert p.raw_html == "<b>x</b>" and p.raw_html_reason == "roundtrip_mismatch"


# ---- mixed real-world shapes ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "html",
    [
        "<big><strong>x</strong></big> y<br>z",
        '<small><i>a</i> <span dir="rtl">ב</span></small>',
        "<i>a</i><i>b</i><br><br>c",
        'a<sup class="footnote-marker">1</sup><i class="footnote"><a class="refLink" data-ref="G 1" href="/G.1">G</a> x</i>',
        "text <u>u</u> <sub>s</sub> <sup>p</sup>",
        "<b>a</b>&nbsp;<b>b</b>&nbsp;",
        "&nbsp;<b>a</b>",
        "<b>a&nbsp;</b>",
        "<i><br></i><br>",
        "<span><span>a</span></span>",
    ],
)
def test_assorted_round_trips(html):
    p = rt(html)
    assert p.raw_html is None


def test_dh_pair_helper():
    from text_model.markup import dh_pair

    assert dh_pair("<b>x.</b> y") == (".", " ")
    assert dh_pair("<b>x </b>y") == (" ", "")
    assert dh_pair("<b>x:</b><br>y") == (":", "<br>")
    assert dh_pair("<b><i>x</i></b> y") is None
    assert dh_pair("y <b>x</b>") is None
