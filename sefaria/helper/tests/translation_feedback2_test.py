"""
Translation feedback POC, "Comment Only" track: LLM response parsing and sanitizing (pure), and the
create/accept/reject/reopen flow against a synthetic text with a footnote.
"""
from unittest.mock import patch

import pytest

from sefaria.helper.llm.translation_feedback2 import assess, build_prompt, clean_rewrite, parse_response
from sefaria.helper.translation_feedback import get_segment_texts
from sefaria.helper.translation_feedback2 import (
    accept_feedback,
    create_feedback,
    reject_feedback,
    reopen_feedback,
)
from sefaria.model import Index, Version, VersionSet
from sefaria.model.translation_feedback2 import (
    STATUS_ACCEPTED,
    STATUS_NEW,
    STATUS_REJECTED,
    TranslationFeedback2,
    TranslationFeedback2Set,
)
from sefaria.system.database import db
from sefaria.system.exceptions import InputError

TITLE = "Translation Feedback Comment Test Book"
EN_VTITLE = "Translation Feedback Comment Test [en]"
HE_VTITLE = "Translation Feedback Comment Test Source"
SEGMENT_EN = ('And God saw the <b>light</b>, that it was good<sup class="footnote-marker">1</sup>'
              '<i class="footnote">Or: pleasant.</i>; and the light was good.')
REWRITE = ('And God saw the <b>light</b>, that it was good<sup class="footnote-marker">1</sup>'
           '<i class="footnote">Or: pleasant.</i>; and God divided the light.')
SEGMENT_HE = "וַיַּרְא אֱלֹהִים אֶת־הָאוֹר כִּי־טוֹב"
COMMENT = "The second half repeats itself; the Hebrew says God divided the light."


def _reply(assessment="1", note="Right: the end is a repeat.", rewrite=REWRITE):
    return f"<assessment>{assessment}</assessment>\n<note>{note}</note>\n<rewrite>{rewrite}</rewrite>"


class TestParseResponse:
    def test_full_reply(self):
        assert parse_response(_reply(), SEGMENT_EN) == ("1", "Right: the end is a repeat.", REWRITE)

    def test_tolerates_prose_around_the_tags(self):
        assessment, note, rewrite = parse_response("Here you go:\n" + _reply("2") + "\nThanks", SEGMENT_EN)
        assert (assessment, rewrite) == ("2", REWRITE)

    def test_unchanged_rewrite_is_the_segment(self):
        rewrite = SEGMENT_EN.replace("; and", ";\n  and")  # whitespace only
        assert parse_response(_reply("4", rewrite=rewrite), SEGMENT_EN)[2] == SEGMENT_EN

    def test_quote_style_only_rewrite_is_the_segment(self):
        segment = "He said, \u201cLet there be light.\u201d"
        assert parse_response(_reply("4", rewrite='He said, "Let there be light."'), segment)[2] == segment

    def test_real_change_keeps_curly_quotes_elsewhere(self):
        segment = "He said, \u201cLet there be light,\u201d and the king\u2019s light was."
        rewrite = 'He said, "Let there be lights," and the king\'s light was.'
        expected = "He said, \u201cLet there be lights,\u201d and the king\u2019s light was."
        assert parse_response(_reply("2", rewrite=rewrite), segment)[2] == expected

    def test_real_change_keeps_curly_single_quotes(self):
        segment = "He said: \u2018Let there be light.\u2019 The king\u2019s light."
        rewrite = "He said: 'Let there be lights.' The king's light."
        expected = "He said: \u2018Let there be lights.\u2019 The king\u2019s light."
        assert parse_response(_reply("2", rewrite=rewrite), segment)[2] == expected

    def test_missing_rewrite_keeps_score_and_says_so(self):
        assessment, note, rewrite = parse_response("<assessment>3</assessment><note>Not an error.</note>", SEGMENT_EN)
        assert (assessment, rewrite) == ("3", None)
        assert note == "Not an error. (No rewrite was returned.)"

    def test_garbage(self):
        assessment, note, rewrite = parse_response("I cannot help with that.", SEGMENT_EN)
        assert (assessment, rewrite) == ("?", None) and note.startswith("Could not parse")
        assert parse_response("<assessment>C</assessment>", SEGMENT_EN)[0] == "?"


class TestCleanRewrite:
    def test_strips_disallowed_markup(self):
        rewrite, problem = clean_rewrite('Fine <script>alert(1)</script><b onclick="x()">text</b>', "old")
        assert problem is None
        assert "<script" not in rewrite and "onclick" not in rewrite and "<b>text</b>" in rewrite

    def test_keeps_footnotes(self):
        assert clean_rewrite(REWRITE, SEGMENT_EN) == (REWRITE, None)

    def test_too_long(self):
        assert clean_rewrite("x" * 40000, SEGMENT_EN) == (None, "The rewrite was too long to store.")


def _setup_text():
    try:
        Index().load({"title": TITLE}).delete()
    except Exception:
        pass
    idx = Index({
        "title": TITLE,
        "categories": ["Liturgy"],
        "schema": {
            "titles": [
                {"lang": "en", "text": TITLE, "primary": True},
                {"lang": "he", "text": "ספר בדיקת הערות תרגום", "primary": True},
            ],
            "nodeType": "JaggedArrayNode",
            "depth": 2,
            "sectionNames": ["Chapter", "Paragraph"],
            "addressTypes": ["Integer", "Integer"],
            "key": TITLE,
        },
    }).save()
    Version({"language": "he", "actualLanguage": "he", "direction": "rtl", "title": TITLE, "versionTitle": HE_VTITLE,
             "versionSource": "http://example.com", "isPrimary": True, "isSource": True,
             "chapter": [[SEGMENT_HE]]}).save()
    Version({"language": "en", "actualLanguage": "en", "direction": "ltr", "title": TITLE, "versionTitle": EN_VTITLE,
             "versionSource": "http://example.com", "isPrimary": False, "isSource": False,
             "chapter": [[SEGMENT_EN]]}).save()
    return idx


@pytest.fixture
def synthetic_text():
    idx = _setup_text()
    yield idx
    TranslationFeedback2Set({"ref": {"$regex": "^" + TITLE}}).delete()
    for v in VersionSet({"title": TITLE}):
        v.delete()
    idx.delete()
    db.history.delete_many({"ref": {"$regex": "^" + TITLE}})


def _payload(**overrides):
    data = {"ref": f"{TITLE} 1:1", "versionTitle": EN_VTITLE, "actualLanguage": "en", "comment": COMMENT}
    data.update(overrides)
    return data


def _segment():
    return Version().load({"title": TITLE, "versionTitle": EN_VTITLE}).chapter[0][0]


def test_segment_api_gives_plain_text_for_copy(synthetic_text):
    texts = get_segment_texts(f"{TITLE} 1:1", EN_VTITLE, "en")
    assert texts["plain"] == "And God saw the light, that it was good; and the light was good."
    assert texts["html"] == SEGMENT_EN and texts["direction"] == "ltr"  # footnote kept for the reader-style view


def test_create_validates(synthetic_text):
    with pytest.raises(InputError):
        create_feedback(_payload(comment="   "), run_assessment=False)
    with pytest.raises(InputError):  # primary version
        create_feedback(_payload(versionTitle=HE_VTITLE, actualLanguage="he"), run_assessment=False)
    with pytest.raises(InputError):  # not a segment
        create_feedback(_payload(ref=f"{TITLE} 1"), run_assessment=False)
    with pytest.raises(InputError):
        create_feedback(_payload(comment="x" * 5001), run_assessment=False)


def test_create_stores_html_snapshot(synthetic_text):
    fb = create_feedback(_payload(), user_id=3, run_assessment=False)
    loaded = TranslationFeedback2().load_by_id(fb._id)
    assert loaded.segment_text == SEGMENT_EN  # markup and footnote kept for the rewrite
    assert (loaded.comment, loaded.user_id, loaded.status, loaded.llm_assessment) == (COMMENT, 3, STATUS_NEW, None)


def test_prompt_has_html_translation_and_comment(synthetic_text):
    prompt = build_prompt(create_feedback(_payload(), run_assessment=False))
    assert "<current_translation>\n" + SEGMENT_EN + "\n</current_translation>" in prompt
    assert "<reader_comment>\n" + COMMENT + "\n</reader_comment>" in prompt
    assert SEGMENT_HE in prompt


def test_assess_without_api_key(synthetic_text):
    fb = create_feedback(_payload(), run_assessment=False)
    with patch.dict("os.environ", {"ANTHROPIC_API_KEY": "", "DEV_ANTHROPIC_API_KEY": ""}), \
         patch("django.conf.settings.ANTHROPIC_API_KEY", None, create=True), \
         patch("django.conf.settings.DEV_ANTHROPIC_API_KEY", None, create=True):
        assessment, note, rewrite = assess(fb)
    assert (assessment, rewrite) == ("?", None) and note.startswith("LLM unavailable")


def _assessed(**attrs):
    fb = create_feedback(_payload(), run_assessment=False)
    fb.llm_assessment = attrs.get("assessment", "1")
    fb.llm_rewrite = attrs.get("rewrite", REWRITE)
    fb.save()
    return fb


def test_accept_writes_rewrite_with_history(synthetic_text):
    fb = _assessed()
    feedback, new_text = accept_feedback(str(fb._id), 9)
    assert new_text == REWRITE and _segment() == REWRITE  # footnote and markup survive
    loaded = TranslationFeedback2().load_by_id(fb._id)
    assert (loaded.status, loaded.decided_by) == (STATUS_ACCEPTED, 9)
    assert db.history.find_one({"ref": f"{TITLE} 1:1", "method": "Translation Feedback"})
    with pytest.raises(InputError):
        accept_feedback(str(fb._id), 9)  # already accepted
    with pytest.raises(InputError):
        reopen_feedback(str(fb._id))


def test_accept_refuses_without_change_or_after_text_changed(synthetic_text):
    unchanged = _assessed(assessment="4", rewrite=SEGMENT_EN)
    with pytest.raises(InputError, match="did not propose"):
        accept_feedback(str(unchanged._id), 9)
    fb = _assessed()
    other = _assessed(rewrite=REWRITE.replace("divided", "separated"))
    accept_feedback(str(fb._id), 9)
    with pytest.raises(InputError, match="changed since"):
        accept_feedback(str(other._id), 9)


def test_reject_and_reopen(synthetic_text):
    fb = _assessed()
    with patch("sefaria.tracker.modify_text") as modify_text:
        rejected = reject_feedback(str(fb._id), 4)
        modify_text.assert_not_called()
    assert (rejected.status, rejected.decided_by) == (STATUS_REJECTED, 4)
    with pytest.raises(InputError, match="reopen it first"):
        accept_feedback(str(fb._id), 4)
    reopened = reopen_feedback(str(fb._id))
    assert (reopened.status, reopened.decided_by) == (STATUS_NEW, None)
    assert _segment() == SEGMENT_EN
