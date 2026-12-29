"""
Translation feedback POC, subsegment demo: the pure split/splice helpers, and the feedback flows of
both tracks (OG suggestions and Comment Only) on a part of a synthetic segment.
"""
from unittest.mock import patch

import pytest

from sefaria.helper import translation_subsegments as ts
from sefaria.helper.llm.translation_feedback import build_prompt as og_prompt
from sefaria.helper.llm.translation_feedback2 import build_prompt as comment_prompt
from sefaria.helper.translation_feedback import accept_feedback, create_feedback, get_segment_texts
from sefaria.helper.translation_feedback2 import accept_feedback as accept_comment
from sefaria.helper.translation_feedback2 import create_feedback as create_comment
from sefaria.model import Index, Version, VersionSet
from sefaria.model.translation_feedback import TranslationFeedbackSet
from sefaria.model.translation_feedback2 import TranslationFeedback2Set
from sefaria.system.database import db
from sefaria.system.exceptions import InputError

# shaped like Bereshit Rabbah 5:1 in "The Sefaria Midrash Rabbah, 2022": a bold verse, <br> breaks, a footnote
BR_EN = ('<b>“God said: Let the water be gathered” (Genesis 1:9).</b> <br>“God said: Let the water…be gathered” – '
         'it is written: “At Your rebuke they fled” (Psalms 104:7). Rabbi Berekhya said: Let a set measure be '
         'established, as it says: “A plumb line [<i>kav</i>]<sup class="footnote-marker">1</sup><i class="footnote">'
         'A <i>kav</i> is used for measurement. It is a line.</i> will be extended” (Zechariah 1:16). <br>Rabbi Abba '
         'said: Let the water await Me. This is analogous to a king.')
BR_HE = ("וַיֹּאמֶר אֱלֹהִים יִקָּווּ הַמַּיִם, כְּתִיב <small>(תהלים קד, ז)</small>: מִן גַּעֲרָתְךָ יְנוּסוּן. "
         "רַבִּי בֶּרֶכְיָה אָמַר, יֵעָשֶׂה מִדָּה לַמַּיִם. רַבִּי אַבָּא אָמַר, יִקָּווּ לִי הַמַּיִם.")


class TestSplit:
    def test_pieces_join_back_and_never_cut_inside_markup(self):
        pieces = ts.sentence_pieces(BR_EN)
        assert "".join(pieces) == BR_EN
        for piece in pieces:  # every piece is balanced: no cut inside <b> or the footnote
            assert piece.count("<b>") == piece.count("</b>")
            assert piece.count("<i") == piece.count("</i>")
        assert pieces[0].startswith("<b>") and pieces[0].endswith("<br>")  # the bold verse up to its <br>

    def test_pair_has_equal_parts_on_both_sides(self):
        src, tr = ts.split_pair(BR_HE, BR_EN)
        assert len(src) == len(tr) == 3  # the Hebrew has 3 sentences
        assert "".join(src) == BR_HE and "".join(tr) == BR_EN

    def test_no_split_for_one_sentence(self):
        assert ts.split_pair("משפט אחד.", BR_EN) is None
        assert ts.split_pair(BR_HE, "One sentence.") is None

    def test_parts_are_capped(self):
        many = " ".join(f"Sentence {i}." for i in range(40))
        src, tr = ts.split_pair(many, many)
        assert len(src) == len(tr) == ts.MAX_PARTS
        assert ts.translation_parts(many, ts.MAX_PARTS) == tr

    def test_splice_keeps_the_other_parts_and_spacing(self):
        parts = ["One. ", "Two. ", "Three."]
        assert ts.splice("One. Two. Three.", parts, 1, " 2! ") == "One. 2! Three."
        with pytest.raises(ValueError):
            ts.splice("Something else", parts, 1, "x")


TITLE = "Translation Feedback Subsegment Test Book"
EN_VTITLE = "Translation Feedback Subsegment Test [en]"
HE_VTITLE = "Translation Feedback Subsegment Test Source"
SEG = f"{TITLE} 1:1"


@pytest.fixture
def demo_text():
    try:
        Index().load({"title": TITLE}).delete()
    except Exception:
        pass
    idx = Index({
        "title": TITLE,
        "categories": ["Liturgy"],
        "schema": {
            "titles": [{"lang": "en", "text": TITLE, "primary": True},
                       {"lang": "he", "text": "ספר בדיקת חלקי קטע", "primary": True}],
            "nodeType": "JaggedArrayNode", "depth": 2, "sectionNames": ["Chapter", "Paragraph"],
            "addressTypes": ["Integer", "Integer"], "key": TITLE,
        },
    }).save()
    Version({"language": "he", "actualLanguage": "he", "direction": "rtl", "title": TITLE, "versionTitle": HE_VTITLE,
             "versionSource": "http://example.com", "isPrimary": True, "isSource": True, "chapter": [[BR_HE]]}).save()
    Version({"language": "en", "actualLanguage": "en", "direction": "ltr", "title": TITLE, "versionTitle": EN_VTITLE,
             "versionSource": "http://example.com", "isPrimary": False, "isSource": False, "chapter": [[BR_EN]]}).save()
    with patch.object(ts, "SUBSEGMENT_DEMO", {(SEG, EN_VTITLE)}):
        yield idx
    TranslationFeedbackSet({"ref": {"$regex": "^" + TITLE}}).delete()
    TranslationFeedback2Set({"ref": {"$regex": "^" + TITLE}}).delete()
    for v in VersionSet({"title": TITLE}):
        v.delete()
    idx.delete()
    db.history.delete_many({"ref": {"$regex": "^" + TITLE}})


def _segment():
    return Version().load({"title": TITLE, "versionTitle": EN_VTITLE}).chapter[0][0]


def _payload(**overrides):
    data = {"ref": SEG, "versionTitle": EN_VTITLE, "actualLanguage": "en", "subsegment": {"index": 1, "count": 3}}
    data.update(overrides)
    return data


def test_segment_api_lists_parts_only_for_the_demo(demo_text):
    parts = get_segment_texts(SEG, EN_VTITLE, "en")["subsegments"]
    assert len(parts) == 3
    assert parts[1]["he"].startswith("רַבִּי בֶּרֶכְיָה")
    assert parts[1]["translation"].startswith("Rabbi Berekhya said")
    assert "kav is used" not in parts[1]["plain"] and '<i class="footnote">' in parts[1]["html"]
    with patch.object(ts, "SUBSEGMENT_DEMO", set()):
        assert "subsegments" not in get_segment_texts(SEG, EN_VTITLE, "en")


def test_og_suggestion_on_a_part_replaces_only_that_part(demo_text):
    with pytest.raises(InputError):  # wrong number of parts: the text changed under the dialog
        create_feedback(_payload(subsegment={"index": 1, "count": 4}, suggestion="x"), run_assessment=False)
    with patch.object(ts, "SUBSEGMENT_DEMO", set()), pytest.raises(InputError):
        create_feedback(_payload(suggestion="x"), run_assessment=False)

    fb = create_feedback(_payload(suggestion="New middle part.", comment="Clearer."), run_assessment=False)
    parts = ts.translation_parts(BR_EN, 3)
    assert (fb.subsegment_index, fb.subsegment_count, fb.subsegment_text) == (1, 3, parts[1])
    prompt = og_prompt(fb)
    assert "Part: 2 of 3 of this segment" in prompt
    assert "Rabbi Berekhya" in prompt and "Abba" not in prompt  # only this part's translation

    accept_feedback(str(fb._id), 9)
    assert _segment() == parts[0] + "New middle part. " + parts[2]


def test_og_unchanged_part_is_not_a_suggestion(demo_text):
    plain = get_segment_texts(SEG, EN_VTITLE, "en")["subsegments"][1]["translation"]
    fb = create_feedback(_payload(suggestion=plain, comment="Just a note."), run_assessment=False)
    assert fb.suggestion is None


def test_comment_on_a_part_rewrites_only_that_part(demo_text):
    fb = create_comment(_payload(comment="‘plumb line’ is obscure."), run_assessment=False)
    parts = ts.translation_parts(BR_EN, 3)
    assert fb.base_text() == parts[1]
    prompt = comment_prompt(fb)
    assert "Part: 2 of 3 of this segment" in prompt and parts[1].strip() in prompt and "Abba" not in prompt

    rewrite = parts[1].replace("A plumb line", "A measuring line")
    fb.llm_assessment, fb.llm_rewrite = "2", rewrite.strip()
    fb.save()
    assert fb.has_rewrite()
    accept_comment(str(fb._id), 9)
    assert _segment() == parts[0] + rewrite + parts[2]
    assert '<i class="footnote">' in _segment()  # the footnote in that part survives
