"""
Translation feedback POC, "Comment Only" track: the decision endpoints and the /translation-feedback2
dashboard, including the LLM Rewrite column's diff. Records are created directly; the text side of
accept is covered in sefaria/helper/tests/translation_feedback2_test.py.
"""
import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory

import reader.translation_feedback2_views as views
from sefaria.model.translation_feedback2 import (
    STATUS_ACCEPTED,
    STATUS_NEW,
    STATUS_REJECTED,
    TranslationFeedback2,
    TranslationFeedback2Set,
)

REF = "Translation Feedback2 Views Test 1:1"
SEGMENT = 'At the <b>start</b><sup class="footnote-marker">1</sup><i class="footnote">Or: beginning.</i>'


@pytest.fixture
def records():
    created = []

    def make(**attrs):
        base = {"ref": REF, "version_title": "Test Version", "language": "en", "created": 1700000000 + len(created),
                "status": STATUS_NEW, "comment": "Should be 'beginning'", "user_id": None,
                "segment_text": SEGMENT, "llm_assessment": None, "llm_rewrite": None}
        base.update(attrs)
        fb = TranslationFeedback2(base).save()
        created.append(fb)
        return fb

    yield make
    TranslationFeedback2Set({"ref": REF}).delete()


def _post(user=None):
    request = RequestFactory().post("/api/translation-feedback2/x", data="{}", content_type="application/json")
    request._dont_enforce_csrf_checks = True
    request.user = user or AnonymousUser()
    return request


def _user(uid=7):
    return SimpleNamespace(is_authenticated=True, id=uid)


def _json(response):
    return json.loads(response.content)


@pytest.mark.parametrize("view", [views.translation_feedback2_accept_api, views.translation_feedback2_reject_api,
                                  views.translation_feedback2_reopen_api])
def test_decisions_require_login(records, view):
    fb = records(status=STATUS_REJECTED if view is views.translation_feedback2_reopen_api else STATUS_NEW)
    response = view(_post(), str(fb._id))
    assert response.status_code == 403 and "logged in" in _json(response)["error"]
    assert TranslationFeedback2().load_by_id(fb._id).status == fb.status


def test_reject_and_reopen_api(records):
    fb = records(llm_assessment="4", llm_rewrite=SEGMENT)
    with patch("sefaria.tracker.modify_text") as modify_text:
        data = _json(views.translation_feedback2_reject_api(_post(_user()), str(fb._id)))
        assert data["status"] == "ok" and data["decided_at"].endswith("UTC")
        modify_text.assert_not_called()
    assert TranslationFeedback2().load_by_id(fb._id).status == STATUS_REJECTED
    assert _json(views.translation_feedback2_reopen_api(_post(_user()), str(fb._id)))["status"] == "ok"
    assert TranslationFeedback2().load_by_id(fb._id).status == STATUS_NEW


def test_accept_api_without_change_is_an_error(records):
    fb = records(llm_assessment="3", llm_rewrite=SEGMENT)
    assert "did not propose" in _json(views.translation_feedback2_accept_api(_post(_user()), str(fb._id)))["error"]


def test_create_api_needs_a_comment():
    request = RequestFactory().post("/api/translation-feedback2", data=json.dumps({"ref": "Genesis 1:1"}),
                                    content_type="application/json")
    request._dont_enforce_csrf_checks = True
    request.user = AnonymousUser()
    assert "error" in _json(views.translation_feedback2_api(request))


def test_rewrite_diff_is_sanitized(records):
    fb = records(llm_assessment="1", llm_rewrite="At the <b>beginning</b><script>alert(1)</script>")
    diff = str(views.rewrite_diff(fb))
    assert "<script" not in diff
    assert '<b><del class="tf2Del">start</del><ins class="tf2Ins">beginning</ins></b>' in diff


def test_dashboard_renders(records):
    rewrite = SEGMENT.replace("<b>start</b>", "<b>beginning</b>")
    records(llm_assessment="1", llm_rewrite=rewrite, llm_note="Right; 'beginning' is standard.", user_id=5)
    records(llm_assessment="4", llm_rewrite=SEGMENT, comment="<b>not html</b>", llm_note="Not a problem.")
    records(status=STATUS_ACCEPTED, decided_by=6, decided_at=1700000100, llm_assessment="2", llm_rewrite=rewrite)
    records(status=STATUS_REJECTED, decided_by=6, decided_at=1700000200, llm_assessment="3", llm_rewrite=SEGMENT)
    records()  # pending
    html = _dashboard_html(logged_in=True)
    assert "Translation Feedback 2: Comment Only" in html and 'href="/translation-feedback"' in html
    assert "<th>Comment</th>" in html and '<th class="rewriteHead">LLM Rewrite</th>' in html and "<th>Suggestion</th>" not in html
    assert html.count('type="checkbox" name="grade"') == 6  # 1-4, ?, pending
    assert '<ins class="tf2Ins">beginning</ins>' in html and '<del class="tf2Del">start</del>' in html
    assert '<i class="footnote">Or: beginning.</i>' in html  # the rewrite keeps the footnote
    assert html.count("No change proposed") == 2
    assert "&lt;b&gt;not html&lt;/b&gt;" in html  # comments are escaped
    assert html.count('data-action="accept"') == 1  # only the undecided row with a change
    assert html.count('data-action="reject"') == 4  # every row not accepted (CSS hides it on the rejected row)
    assert 'fetch("/api/translation-feedback2/"' in html
    table = html.split("<table", 1)[1].split("</table>", 1)[0]
    assert 'class="viewToggle"' not in table and "rewritePreview" not in table  # the Raw / Preview switch is TF3 only
    assert "tfShowSource" not in table and "LLM Assessment" in table and 'class="noteToggle"' in table  # TF3 layout only


def _dashboard_html(logged_in=False):
    request = RequestFactory().get("/translation-feedback2")
    request.user = _user() if logged_in else AnonymousUser()
    with patch("sefaria.helper.llm.translation_feedback2.assess_stale_in_background"), \
         patch.object(views, "list_feedback", lambda: TranslationFeedback2Set({"ref": REF}, sort=[("created", -1)])), \
         patch.object(views, "count_feedback", lambda: TranslationFeedback2Set({"ref": REF}).count()), \
         patch("reader.views.render_template", _render_plain):
        return views.translation_feedback2_dashboard(request).content.decode()


def _render_plain(request, template_name, app_props=None, template_context=None, **kwargs):
    """Render just the page template's own blocks, without base.html's site chrome and context processors."""
    from django.http import HttpResponse
    from django.template import engines
    from django.template.loader import get_template
    with open(get_template(template_name).origin.name) as f:
        source = f.read().replace('{% extends "base.html" %}', "")
    return HttpResponse(engines["django"].from_string(source).render(template_context))
