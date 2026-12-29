"""
Views for the "Style 3" track of the translation-feedback POC (a comment plus an optional highlight).
Same endpoints and dashboard as Comment Only (reader/translation_feedback2_views.py), on their own
collection, with the dashboard's Highlight column on.

  POST /api/translation-feedback3                save a comment (and highlight) from the reader
  POST /api/translation-feedback3/<id>/accept    apply the LLM rewrite to the text (login required)
  POST /api/translation-feedback3/<id>/reject    mark rejected, text untouched (login required)
  POST /api/translation-feedback3/<id>/reopen    return rejected feedback to undecided (login required)
  GET  /translation-feedback3                    dashboard, open to anyone with the URL
"""
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from django.views.decorators.http import require_POST

from reader.translation_feedback2_views import _require_login, render_dashboard
from reader.translation_feedback_views import _format_time, _json_body
from sefaria.client.util import jsonResponse
from sefaria.helper.translation_feedback3 import (
    accept_feedback,
    count_feedback,
    create_feedback,
    list_feedback,
    reject_feedback,
    reopen_feedback,
)
from sefaria.system.decorators import catch_error_as_json

STYLE3_PAGE = {
    "title": "Translation Feedback 3: Style 3",
    "meta_title": "Translation Feedback 3",
    "intro": "Reader comments on AI translations, with the words the reader highlighted, scored and rewritten by an LLM.",
    "api_base": "/api/translation-feedback3/",
    "show_highlight": True,
    "rewrite_toggle": True,
    "empty": "No comments yet. Double-click a segment of a translation in the reader and use the Style 3 tab.",
}


@catch_error_as_json
@require_POST
@csrf_protect
def translation_feedback3_api(request):
    data = _json_body(request)
    user_id = request.user.id if request.user.is_authenticated else None
    feedback = create_feedback(data, user_id=user_id)
    return jsonResponse({"status": "ok", "id": str(feedback._id)})


@catch_error_as_json
@require_POST
@csrf_protect
def translation_feedback3_accept_api(request, feedback_id):
    denied = _require_login(request, "accept a rewrite")
    if denied:
        return denied
    feedback, new_text = accept_feedback(feedback_id, request.user.id)
    return jsonResponse({"status": "ok", "id": str(feedback._id), "text": new_text,
                         "decided_at": _format_time(feedback.decided_at)})


@catch_error_as_json
@require_POST
@csrf_protect
def translation_feedback3_reject_api(request, feedback_id):
    denied = _require_login(request, "reject feedback")
    if denied:
        return denied
    feedback = reject_feedback(feedback_id, request.user.id)
    return jsonResponse({"status": "ok", "id": str(feedback._id), "decided_at": _format_time(feedback.decided_at)})


@catch_error_as_json
@require_POST
@csrf_protect
def translation_feedback3_reopen_api(request, feedback_id):
    denied = _require_login(request, "reopen feedback")
    if denied:
        return denied
    feedback = reopen_feedback(feedback_id)
    return jsonResponse({"status": "ok", "id": str(feedback._id)})


@ensure_csrf_cookie
def translation_feedback3_dashboard(request):
    from sefaria.helper.llm.translation_feedback3 import assess_stale_in_background
    return render_dashboard(request, STYLE3_PAGE, list_feedback, count_feedback, assess_stale_in_background)
