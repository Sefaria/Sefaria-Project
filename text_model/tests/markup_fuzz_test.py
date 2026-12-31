"""Property tests: parse() never raises and render(parse(s)) == s for arbitrary strings; constants sanity."""

import random

from text_model.markup import EditionRules, parse, render
from text_model.markup.constants import KNOWN_ATTRIBUTES, KNOWN_TAGS

FRAGMENTS = [
    "text",
    " ",
    "א",
    "בְּ",
    "&amp;",
    "&nbsp;",
    "&",
    "&bogus;",
    "&#x3E;",
    "<",
    ">",
    "<b>",
    "</b>",
    "<i>",
    "</i>",
    "<strong>",
    "</strong>",
    "<small>",
    "</small>",
    "<big>",
    "</big>",
    "<u>",
    "</u>",
    "<sup>",
    "</sup>",
    "<sub>",
    "</sub>",
    "<br>",
    "<br/>",
    "<span>",
    "</span>",
    '<span class="font1">',
    '<span dir="rtl">',
    '<span class="poetry indentAll">',
    "<span class=''>",
    "<a>",
    "</a>",
    '<a class="refLink" data-ref="X 1" href="/X.1">',
    '<i data-commentator="R" data-order="1"></i>',
    '<i data-overlay="V" data-value="2a"></i>',
    '<i class="instruction">',
    '<sup class="footnote-marker">',
    '<i class="footnote">',
    '<sup class="endFootnote">',
    "<sup class='footnote-marker'>",
    '<img src="x" alt="y">',
    "<foo>",
    "</foo>",
    "<b class=x>",
    "<!-- c -->",
    "<b",
    "\n",
    "<B>",
    "</B>",
    "</b >",
    '"',
    "'",
]


def test_fuzz_never_raises_and_always_round_trips():
    rng = random.Random(20260101)
    for _ in range(20000):
        html = "".join(rng.choice(FRAGMENTS) for _ in range(rng.randint(0, 12)))
        for cand in (False, True):
            p = parse(html, is_commentary_candidate=cand)
            assert render(p) == html, html
            if p.raw_html is not None:
                assert p.raw_html_reason and not (p.styles or p.footnotes or p.markers)
            else:
                n = len(p.plain_text)
                assert all(0 <= s.char_start <= s.char_end <= n for s in p.styles + p.markers)


def test_fuzz_dh_candidates_round_trip():
    rng = random.Random(7)
    for _ in range(5000):
        tail = "".join(rng.choice(FRAGMENTS) for _ in range(rng.randint(0, 6)))
        close = rng.choice([".", ":", "", " ", ". "])
        sep = rng.choice([" ", "", "<br>", "  "])
        html = f"<b>{rng.choice(['x', 'אבג', 'a &amp; b'])}{close}</b>{sep}{tail}"
        rules = EditionRules(close, sep)
        p = parse(html, is_commentary_candidate=True, edition_rules=rules)
        assert render(p, edition_rules=rules) == html


def test_non_string_inputs_do_not_raise():
    for bad in (None, 5, b"x", ["a"]):
        p = parse(bad)
        assert p.raw_html_reason == "parser_error"


def test_deep_nesting_does_not_raise():
    html = "<i>" * 5000 + "x" + "</i>" * 5000
    p = parse(html)
    assert render(p) == html
    note = 'a<sup class="footnote-marker">1</sup><i class="footnote">' * 800 + "z" + "</i>" * 800
    assert render(parse(note)) == note


def test_constants_cover_the_sanitiser_allow_list():
    assert {"i", "b", "br", "u", "strong", "em", "big", "small", "img", "sup", "sub", "span", "a"} == KNOWN_TAGS
    assert set(KNOWN_ATTRIBUTES) <= KNOWN_TAGS


def test_census_processes_a_version_without_mongo():
    from text_model.markup.census import Stats, build_report, process_version

    doc = {
        "title": "T",
        "versionTitle": "V",
        "language": "he",
        "chapter": [["<b>א.</b> ב<br>", "plain", "", "x</b>"], ["<i>q</i> &nbsp;"]],
    }
    st = Stats(3)
    process_version(doc, {"isSegmentLevelDiburHamatchil": True}, st)
    assert st.c["strings"] == 4 and st.c["dh_split"] == 1 and st.fallback["stray_close_tag"] == 1 and not st.failures
    assert "stray_close_tag" in build_report(st)
