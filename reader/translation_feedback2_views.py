"""
Views for the "Comment Only" track of the translation-feedback POC.

  POST /api/translation-feedback2                save a comment from the reader (anonymous allowed)
  POST /api/translation-feedback2/<id>/accept    apply the LLM rewrite to the text (login required)
  POST /api/translation-feedback2/<id>/reject    mark rejected, text untouched (login required)
  POST /api/translation-feedback2/<id>/reopen    return rejected feedback to undecided (login required)
  GET  /translation-feedback2                    dashboard, open to anyone with the URL (not linked)
"""
import urllib.parse

from django.utils.safestring import mark_safe
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from django.views.decorators.http import require_POST

from reader.translation_feedback_views import _format_time, _history_url, _json_body, _reader_url, user_label
from sefaria.client.util import jsonResponse
from sefaria.helper.translation_feedback2 import (
    accept_feedback,
    count_feedback,
    create_feedback,
    list_feedback,
    reject_feedback,
    reopen_feedback,
)
from sefaria.helper.translation_subsegments import part_label
from sefaria.model.translation_feedback2 import ASSESSMENT_LEGEND, STATUS_LABELS, STATUSES, html_diff
from sefaria.model.translation_feedback3 import highlight_context
from sefaria.system.decorators import catch_error_as_json


@catch_error_as_json
@require_POST
@csrf_protect
def translation_feedback2_api(request):
    data = _json_body(request)
    user_id = request.user.id if request.user.is_authenticated else None
    feedback = create_feedback(data, user_id=user_id)
    return jsonResponse({"status": "ok", "id": str(feedback._id)})


def _require_login(request, verb):
    if request.user.is_authenticated:
        return None
    return jsonResponse({"error": f"You must be logged in to {verb}."}, status=403)


@catch_error_as_json
@require_POST
@csrf_protect
def translation_feedback2_accept_api(request, feedback_id):
    denied = _require_login(request, "accept a rewrite")
    if denied:
        return denied
    feedback, new_text = accept_feedback(feedback_id, request.user.id)
    return jsonResponse({"status": "ok", "id": str(feedback._id), "text": new_text,
                         "decided_at": _format_time(feedback.decided_at)})


@catch_error_as_json
@require_POST
@csrf_protect
def translation_feedback2_reject_api(request, feedback_id):
    denied = _require_login(request, "reject feedback")
    if denied:
        return denied
    feedback = reject_feedback(feedback_id, request.user.id)
    return jsonResponse({"status": "ok", "id": str(feedback._id), "decided_at": _format_time(feedback.decided_at)})


@catch_error_as_json
@require_POST
@csrf_protect
def translation_feedback2_reopen_api(request, feedback_id):
    denied = _require_login(request, "reopen feedback")
    if denied:
        return denied
    feedback = reopen_feedback(feedback_id)
    return jsonResponse({"status": "ok", "id": str(feedback._id)})


# Grade sort order on the dashboard: 1 < 2 < 3 < 4 < ? < pending
GRADE_ORDER = ("1", "2", "3", "4", "?", "pending")


def grade_class(grade):
    """CSS class for a grade: a1..a4, aQ ("?"), pending."""
    return "pending" if grade == "pending" else "a" + ("Q" if grade == "?" else grade)


def rewrite_diff(fb):
    """
    The LLM rewrite with green/red word diff markers against the segment as it was when the comment
    was left, as safe HTML; None when there is no rewrite. Both sides go through the library's text
    sanitizer first, so the only tags in the result are the rewrite's own (sanitized) tags plus <ins>/<del>.
    """
    from sefaria.model.text import AbstractTextRecord
    rewrite = getattr(fb, "llm_rewrite", None)
    if not rewrite:
        return None
    old = AbstractTextRecord.sanitize_text(fb.base_text()) or ""
    new = AbstractTextRecord.sanitize_text(rewrite) or ""
    return mark_safe(html_diff(old, new))


def rewrite_preview(fb):
    """The LLM rewrite as safe HTML, for showing it the way readers would see it; None without a rewrite."""
    from sefaria.model.text import AbstractTextRecord
    rewrite = getattr(fb, "llm_rewrite", None)
    return mark_safe(AbstractTextRecord.sanitize_text(rewrite) or "") if rewrite else None


def _row(fb):
    user_id = getattr(fb, "user_id", None)
    decided_by, decided_at = fb.decider()
    assessment = getattr(fb, "llm_assessment", None)
    grade = assessment or "pending"
    return {
        "id": str(fb._id),
        "created": fb.created,
        "date": _format_time(fb.created),
        "date_short": _format_time(fb.created)[:10],
        "ref": fb.ref,
        "reader_url": _reader_url(fb),
        "history_url": _history_url(fb),
        "version_title": fb.version_title,
        "user_id": user_id,
        "user_label": user_label(user_id),
        "comment": getattr(fb, "comment", None),
        "search_text": " ".join(t for t in (fb.ref, getattr(fb, "comment", None), getattr(fb, "llm_note", None),
                                            getattr(fb, "highlight_text", None)) if t),
        "assessment": assessment,
        "grade": grade,
        "grade_rank": GRADE_ORDER.index(grade) if grade in GRADE_ORDER else len(GRADE_ORDER) - 1,
        "grade_class": grade_class(grade),
        "note": getattr(fb, "llm_note", None),
        "has_rewrite": fb.has_rewrite(),
        "part": part_label(fb),
        "rewrite_diff": rewrite_diff(fb),
        "rewrite_html": rewrite_preview(fb),
        "rewrite_dir": "rtl" if getattr(fb, "language", None) == "he" else "ltr",
        "status": fb.status_label(),
        "decided_by_label": user_label(decided_by) if decided_by else None,
        "decided_at": _format_time(decided_at),
        "highlight": highlight_context(fb) if hasattr(fb, "has_highlight") else None,
    }


# What differs between the dashboards that share translation_feedback2.html
COMMENT_ONLY_PAGE = {
    "title": "Translation Feedback 2: Comment Only",
    "meta_title": "Translation Feedback 2",
    "intro": "Reader comments on AI translations, scored and rewritten by an LLM.",
    "api_base": "/api/translation-feedback2/",
    "show_highlight": False,
    "rewrite_toggle": False,
    "empty": "No comments yet. Double-click a segment of a translation in the reader and use the Comment Only tab.",
}


def render_dashboard(request, page, list_fn, count_fn, sweep, row_extras=None):
    from reader.views import render_template
    try:
        sweep()
    except Exception:
        pass  # never let the dashboard fail because of the LLM retry sweep
    rows = [{**_row(fb), **(row_extras(fb) if row_extras else {})} for fb in list_fn()]
    total_count = count_fn()
    return render_template(request, "translation_feedback2.html", None, {
        "page": page,
        "rows": rows,
        "total_count": total_count,
        "capped": total_count > len(rows),  # only the newest rows are loaded, and filters only see those
        "legend": ASSESSMENT_LEGEND,
        "grade_options": [(g, grade_class(g)) for g in GRADE_ORDER],
        "status_options": [STATUS_LABELS[status] for status in STATUSES],
        "user_options": sorted({row["user_label"] for row in rows}, key=lambda l: (l != "anon", l.lower())),
        "me_label": user_label(request.user.id) if request.user.is_authenticated else None,
        "logged_in": request.user.is_authenticated,
        "login_url": "/login?next=" + urllib.parse.quote(request.get_full_path()),
    })


@ensure_csrf_cookie
def translation_feedback2_dashboard(request):
    from sefaria.helper.llm.translation_feedback2 import assess_stale_in_background
    return render_dashboard(request, COMMENT_ONLY_PAGE, list_feedback, count_feedback, assess_stale_in_background)
