"""
Translation feedback POC, "Style 3" track: a comment plus an optional highlight. Highlight checks, the
LLM prompt, the flow on its own collection, and the /translation-feedback3 dashboard.
"""
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.test import RequestFactory

import reader.translation_feedback3_views as views
from sefaria.helper.llm.translation_feedback3 import TRACK, build_prompt
from sefaria.helper.translation_feedback3 import accept_feedback, create_feedback, reject_feedback
from sefaria.model import Index, Version, VersionSet
from sefaria.model.translation_feedback2 import TranslationFeedback2Set
from sefaria.model.translation_feedback3 import (
    TranslationFeedback3,
    TranslationFeedback3Set,
    highlight_context,
    highlight_html,
    marked_text,
    resolve_highlight,
)
from sefaria.system.database import db
from sefaria.system.exceptions import InputError

TITLE = "Translation Feedback Style3 Test Book"
EN_VTITLE = "Translation Feedback Style3 Test [en]"
HE_VTITLE = "Translation Feedback Style3 Test Source"
SEGMENT_EN = ('And God saw the <b>light</b>, that it was good<sup class="footnote-marker">1</sup>'
              '<i class="footnote">Or: pleasant.</i>; and the light was good.')
VISIBLE = "And God saw the light, that it was good1Or: pleasant.; and the light was good."
SEGMENT_HE = "וַיַּרְא אֱלֹהִים אֶת־הָאוֹר כִּי־טוֹב"


class TestHighlight:
    def test_resolve(self):
        start = VISIBLE.index("light")
        assert resolve_highlight({"start": start, "end": start + 5}, SEGMENT_EN) == {
            "highlight_start": start, "highlight_end": start + 5, "highlight_text": "light"}
        assert resolve_highlight(None, SEGMENT_EN) == {}

    @pytest.mark.parametrize("bad", [{"start": 5, "end": 5}, {"start": -1, "end": 3}, {"start": 0, "end": 999},
                                     {"start": "0", "end": 3}, {"start": 3, "end": 4}, "x"])
    def test_resolve_rejects(self, bad):
        with pytest.raises(InputError):
            resolve_highlight(bad, SEGMENT_EN)  # {3, 4} is a single space: nothing visible highlighted

    def test_highlight_html_marks_text_without_breaking_tags(self):
        start = VISIBLE.index("the light,")
        out = highlight_html(SEGMENT_EN, start, start + len("the light"))
        assert out.startswith('And God saw <mark class="tf3Highlight">the </mark><b><mark class="tf3Highlight">light</mark></b>, that')
        assert '<i class="footnote">Or: pleasant.</i>' in out
        assert highlight_html(SEGMENT_EN) == SEGMENT_EN

    def test_marked_text(self):
        start = VISIBLE.index("light")
        assert marked_text(SEGMENT_EN, start, start + 5).startswith("And God saw the \u27e6light\u27e7, that")


def _setup():
    try:
        Index().load({"title": TITLE}).delete()
    except Exception:
        pass
    idx = Index({
        "title": TITLE,
        "categories": ["Liturgy"],
        "schema": {
            "titles": [{"lang": "en", "text": TITLE, "primary": True},
                       {"lang": "he", "text": "ספר בדיקת סגנון שלוש", "primary": True}],
            "nodeType": "JaggedArrayNode", "depth": 2, "sectionNames": ["Chapter", "Paragraph"],
            "addressTypes": ["Integer", "Integer"], "key": TITLE,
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
def style3_text():
    idx = _setup()
    yield idx
    TranslationFeedback3Set({"ref": {"$regex": "^" + TITLE}}).delete()
    for v in VersionSet({"title": TITLE}):
        v.delete()
    idx.delete()
    db.history.delete_many({"ref": {"$regex": "^" + TITLE}})


def _payload(**overrides):
    start = VISIBLE.index("light")
    data = {"ref": f"{TITLE} 1:1", "versionTitle": EN_VTITLE, "actualLanguage": "en",
            "comment": "Should be 'radiance'.", "highlight": {"start": start, "end": start + 5}}
    data.update(overrides)
    return data


def test_create_stores_highlight_in_its_own_collection(style3_text):
    with pytest.raises(InputError):
        create_feedback(_payload(comment=" "), run_assessment=False)  # the comment is required
    fb = create_feedback(_payload(), user_id=4, run_assessment=False)
    loaded = TranslationFeedback3().load_by_id(fb._id)
    assert (loaded.highlight_text, loaded.highlight_end - loaded.highlight_start) == ("light", 5)
    assert TranslationFeedback2Set({"ref": fb.ref}).count() == 0  # not on the Comment Only dashboard
    plain = create_feedback(_payload(highlight=None, subsegment={"index": 0, "count": 2}), run_assessment=False)
    assert not plain.has_highlight() and not plain.is_subsegment()  # Style 3 ignores subsegments


def test_prompt_tells_the_model_what_was_highlighted(style3_text):
    prompt = build_prompt(create_feedback(_payload(), run_assessment=False))
    assert "<current_translation>\n" + SEGMENT_EN + "\n</current_translation>" in prompt
    assert "<highlighted_text>\nlight\n</highlighted_text>" in prompt
    assert "And God saw the \u27e6light\u27e7, that it was good" in prompt
    assert "highlighted" in TRACK.system_prompt and TRACK.collection == "translation_feedback3"
    no_highlight = build_prompt(create_feedback(_payload(highlight=None), run_assessment=False))
    assert "(nothing highlighted)" in no_highlight


def test_accept_and_reject(style3_text):
    fb = create_feedback(_payload(), run_assessment=False)
    fb.llm_assessment, fb.llm_rewrite = "1", SEGMENT_EN.replace("<b>light</b>", "<b>radiance</b>", 1)
    fb.save()
    accept_feedback(str(fb._id), 9)
    assert "<b>radiance</b>" in Version().load({"title": TITLE, "versionTitle": EN_VTITLE}).chapter[0][0]
    other = create_feedback(_payload(), run_assessment=False)
    assert reject_feedback(str(other._id), 9).status == "rejected"


def test_dashboard_shows_the_highlight(style3_text):
    fb = create_feedback(_payload(), user_id=5, run_assessment=False)
    fb.llm_assessment, fb.llm_rewrite, fb.llm_note = "2", SEGMENT_EN.replace("<b>light</b>", "<b>radiance</b>", 1), "Ok."
    fb.save()
    create_feedback(_payload(highlight=None, comment="<i>general</i>"), run_assessment=False)
    assert highlight_context(fb) == ("And God saw the ", "light", ", that it was good1Or: pleasant.; and the light was good.")

    request = RequestFactory().get("/translation-feedback3")
    request.user = SimpleNamespace(is_authenticated=True, id=7)
    with patch("sefaria.helper.llm.translation_feedback3.assess_stale_in_background"), \
         patch("reader.views.render_template", _render_plain):
        html = views.translation_feedback3_dashboard(request).content.decode()
    assert "Translation Feedback 3: Style 3" in html and "<th class=\"highlightHead\">Highlight<label" in html
    assert "And God saw the <mark>light</mark>, that it was good" in html
    assert "Nothing highlighted" in html and "&lt;i&gt;general&lt;/i&gt;" in html
    assert '<ins class="tf2Ins">radiance</ins>' in html
    assert 'fetch("/api/translation-feedback3/"' in html
    # TF3 layout: short date with the full time on hover, Source / Full segment switches (off), narrow score, full notes
    assert '<table id="tfTable" class="style3">' in html
    assert f'title="{views._format_time(fb.created)}">{views._format_time(fb.created)[:10]}</td>' in html
    assert 'id="tfShowSource"> Source</label>' in html and 'id="tfShowSegment"> Full segment</label>' in html
    assert 'id="tfShowSource" checked' not in html and 'id="tfShowSegment" checked' not in html
    assert '<div class="sourceText" dir="rtl" lang="he">' + SEGMENT_HE + "</div>" in html
    assert '>Show Source</button>' in html and '>Full Segment</button>' in html  # per-row links
    assert '<th class="highlightHead">Highlight' in html
    assert '<mark class="tf3Highlight">light</mark>' in html.split('class="segment readerStyle segmentFull"', 1)[1]
    assert "LLM <span class=\"nowrap\">Score" in html and "LLM Assessment" not in html
    assert '<div class="noteFull">Ok.</div>' in html and 'class="noteToggle"' not in html
    # Raw / Preview switch: Raw (the diff) is pressed by default; Preview holds the rewrite as readers see it
    assert 'data-view="raw" aria-pressed="true"' in html and 'data-view="preview" aria-pressed="false"' in html
    preview = html.split('<div class="segment readerStyle rewritePreview" dir="ltr">', 1)[1].split("</div>", 1)[0]
    assert "<b>radiance</b>" in preview and "<ins" not in preview and '<i class="footnote">Or: pleasant.</i>' in preview


def _render_plain(request, template_name, app_props=None, template_context=None, **kwargs):
    from django.http import HttpResponse
    from django.template import engines
    from django.template.loader import get_template
    with open(get_template(template_name).origin.name) as f:
        source = f.read().replace('{% extends "base.html" %}', "")
    return HttpResponse(engines["django"].from_string(source).render(template_context))


def test_new_feedback_is_assessed_on_its_own_track(style3_text):
    with patch("sefaria.helper.llm.translation_feedback2.threading.Thread") as thread:
        fb = create_feedback(_payload())
    assert thread.call_args.kwargs["args"] == (str(fb._id), TRACK)
