"""
Translation feedback POC, "Comment Only" track: the pure helpers in sefaria.model.translation_feedback2
(plain text for the dialog's Copy button, and the HTML diff the dashboard shows for the LLM rewrite).
"""
from sefaria.model.translation_feedback2 import TranslationFeedback2, html_diff, html_tokens, plain_text

FOOTNOTED = ('In the beginning<sup class="footnote-marker">1</sup><i class="footnote">A <b>note</b></i> '
             'God created &amp; <b>made</b>.')


class TestPlainText:
    def test_strips_footnotes_tags_and_entities(self):
        assert plain_text(FOOTNOTED) == "In the beginning God created & made."

    def test_empty_and_non_string(self):
        assert plain_text("") == ""
        assert plain_text(None) == ""
        assert plain_text(["a"]) == ""

    def test_collapses_whitespace(self):
        assert plain_text("  And\nGod <i>saw</i>  the light ") == "And God saw the light"


class TestHtmlDiff:
    def test_identical_is_unchanged(self):
        assert html_diff(FOOTNOTED, FOOTNOTED) == FOOTNOTED

    def test_word_change_inside_markup(self):
        out = html_diff("And God saw the <b>light</b>, that it was good.",
                        "And God saw the <b>radiance</b>, that it was good.")
        assert out == ('And God saw the <b><del class="tf2Del">light</del><ins class="tf2Ins">radiance</ins></b>,'
                       ' that it was good.')

    def test_never_wraps_tags_and_keeps_new_markup_only(self):
        out = html_diff(FOOTNOTED, "In the beginning God created &amp; <b>formed</b>.")
        # the removed footnote's markup is gone, its words show as deleted text
        assert '<i class="footnote">' not in out and "<sup" not in out
        assert '<del class="tf2Del">note</del>' in out
        assert '<b><del class="tf2Del">made</del><ins class="tf2Ins">formed</ins></b>' in out
        # every tag in the result comes from the new segment, plus our own ins/del
        tags = [t for t in html_tokens(out) if t.startswith("<") and not t.startswith(("<ins", "</ins", "<del", "</del"))]
        assert tags == ["<b>", "</b>"]

    def test_added_footnote_markup_is_kept(self):
        out = html_diff("He went out.", 'He went out<sup class="footnote-marker">1</sup><i class="footnote">to the field</i>.')
        assert '<sup class="footnote-marker"><ins class="tf2Ins">1</ins></sup>' in out
        assert '<i class="footnote"><ins class="tf2Ins">to the field</ins></i>' in out

    def test_whitespace_only_changes_are_not_marked(self):
        assert html_diff("a b", "a  b") == "a  b"
        assert html_diff("a  b", "a b") == "a b"


class TestHasRewrite:
    def _fb(self, segment, rewrite):
        return TranslationFeedback2({"ref": "Genesis 1:1", "version_title": "V", "language": "en", "comment": "c",
                                     "created": 1, "status": "new", "segment_text": segment, "llm_rewrite": rewrite})

    def test_change_counts(self):
        assert self._fb("In the beginning", "At the beginning").has_rewrite()

    def test_none_or_whitespace_only_does_not(self):
        assert not self._fb("In the beginning", None).has_rewrite()
        assert not self._fb("In the beginning", "In  the\nbeginning ").has_rewrite()

    def test_quote_style_only_does_not(self):
        assert not self._fb("\u201cLight\u201d, he said", '"Light", he said').has_rewrite()
