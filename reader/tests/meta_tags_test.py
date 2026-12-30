"""
Tests for the {% meta_title %} and {% meta_desc %} template tags.
"""

from html import unescape

import pytest
from django.template import Context, Template
from django.utils.safestring import mark_safe

from reader.views import _meta_desc_from_segment

TAGS_PER_BLOCK = 3  # regular, OpenGraph and Twitter


def _render(tag, body, **context):
    template = Template("{% load i18n sefaria_tags %}{% " + tag + " %}" + body + "{% end" + tag + " %}")
    return template.render(Context(context))


@pytest.mark.parametrize("tag", ["meta_title", "meta_desc"])
@pytest.mark.parametrize(
    "raw, escaped",
    [
        ("Adonoy's Name", "Adonoy&#x27;s Name"),
        ("Law & Order", "Law &amp; Order"),
        ('רמב"ם', "רמב&quot;ם"),
    ],
)
class TestMetaTagEscaping:
    def _assert_escaped_once(self, html, raw, escaped):
        assert html.count(escaped) == TAGS_PER_BLOCK
        assert raw not in html
        assert escaped.replace("&", "&amp;") not in html

    def test_variable(self, tag, raw, escaped):
        """Django has already escaped a variable by the time the tag sees it."""
        self._assert_escaped_once(_render(tag, "{{ value|striptags }}", value=raw), raw, escaped)

    def test_literal_text(self, tag, raw, escaped):
        """Django escapes neither template text nor {% blocktrans %} text, so the tag must."""
        self._assert_escaped_once(_render(tag, "{% blocktrans %}" + raw + "{% endblocktrans %}"), raw, escaped)

    def test_literal_text_around_variable(self, tag, raw, escaped):
        html = _render(tag, "\n" + raw + " | {{ value }}\n", value=raw)
        assert html.count(f"{escaped} | {escaped}") == TAGS_PER_BLOCK


@pytest.mark.parametrize("tag", ["meta_title", "meta_desc"])
@pytest.mark.parametrize("wrap", [str, mark_safe])
def test_markup_cannot_break_out_of_the_tag(tag, wrap):
    html = _render(tag, "{{ value }}", value=wrap('"/></title><script>alert(1)</script>'))
    assert "<script>" not in html
    assert html.count("&quot;/&gt;&lt;/title&gt;&lt;script&gt;") == TAGS_PER_BLOCK


def test_segment_text_is_escaped_once_on_the_page():
    """Text pages clean the segment's HTML first, which must not add a layer of escaping."""
    segment = "<b>Adonoy's</b> Law &amp; Name & rest&nbsp;of it"
    html = _render("meta_desc", "{{ desc|striptags }}", desc=_meta_desc_from_segment(segment))
    assert html.count("Adonoy&#x27;s Law &amp; Name &amp; rest\xa0of...") == TAGS_PER_BLOCK
    assert "&amp;amp;" not in html


def test_segment_text_in_escaped_angle_brackets_is_kept():
    """`&lt;to Moses&gt;` is text, so the template's striptags must not take it for a tag."""
    desc = _meta_desc_from_segment("He said &lt;to Moses&gt; go up now")
    html = _render("meta_desc", "{{ desc|striptags }}", desc=desc)
    assert html.count("He said &lt;to Moses&gt; go up...") == TAGS_PER_BLOCK


def test_segment_description_is_cut_at_a_whole_word():
    desc = unescape(_meta_desc_from_segment("word & " * 60))
    assert len(desc) <= 163
    assert desc.endswith((" word...", " &..."))
