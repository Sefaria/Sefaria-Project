"""Pure helpers of the links read path (text_model/repository/links.py); the face itself is proved by the parity
suites."""

import random
from decimal import Decimal

import pytest

from text_model.markup import parse
from text_model.migration.offsets import plain_to_html_offsets
from text_model.repository.links import End, LinkReader, LinkRow, number, plain_to_html

SAMPLES = [
    "abc <b>def</b> ghi",
    "<b>dh.</b> body text <i>more</i>&amp; end",
    'x<sup class="footnote-marker">1</sup><i class="footnote">note here</i> after',
    "plain only text",
    "<big>ב</big>ראשית <small>(א)</small> ברא",
    "a<br>b<br/>c &nbsp;d",
]


@pytest.mark.parametrize("html", SAMPLES)
def test_plain_to_html_matches_the_reference_inverse(html):
    plain = parse(html).plain_text
    rng = random.Random(html)
    for _ in range(25):
        a = rng.randint(0, len(plain))
        b = rng.randint(a, len(plain))
        assert plain_to_html(html, plain, 0, a, b) == plain_to_html_offsets(html, plain, 0, a, b)


def test_plain_to_html_refuses_another_plain_text():
    assert plain_to_html("<b>abc</b>", "xyz", 0, 0, 1) is None


@pytest.mark.parametrize(("value", "expected"), [(Decimal("9"), 9), (Decimal("9.0"), 9.0), (Decimal("0.25"), 0.25)])
def test_number_keeps_the_stored_type(value, expected):
    out = number(value)
    assert out == expected and type(out) is type(expected)


def _end(pos, langs, expanded, ref):
    e = End(pos, 1, None, "chunk", None, None, None, None, None, None, 1, None)
    e.langs, e.expanded, e.ref = langs, expanded, ref
    return e


def test_document_shape():
    row = LinkRow(7, None, True, "add_links_from_text", Decimal("3"), True, {"data-order": 1}, None)
    row.ends = [_end(1, ["he"], ["B 1:1"], "B 1:1"), _end(0, ["he", "en"], ["A 1:1"], "A 1:1")]
    doc = LinkReader.document(row)
    assert doc == {
        "_id": 7,
        "refs": ["A 1:1", "B 1:1"],
        "type": "",
        "auto": True,
        "generated_by": "add_links_from_text",
        "source_text_oid": None,
        "expandedRefs0": ["A 1:1"],
        "expandedRefs1": ["B 1:1"],
        "availableLangs": [["he", "en"], ["he"]],
        "inline_citation": True,
        "inline_reference": {"data-order": 1},
        "score": 3,
    }
