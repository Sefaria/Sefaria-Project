"""
Business logic for the "Style 3" track of the translation feedback POC: a comment plus an optional
highlight. Everything but the highlight is the Comment Only track (sefaria.helper.translation_feedback2)
run on the translation_feedback3 collection; Style 3 has no subsegments.
"""
from sefaria.helper import translation_feedback2 as comment_only
from sefaria.model.translation_feedback3 import TranslationFeedback3, TranslationFeedback3Set, resolve_highlight

DASHBOARD_LIMIT = comment_only.DASHBOARD_LIMIT


def _highlight_fields(data, segment_text):
    from sefaria.helper.translation_feedback import source_text
    from sefaria.model import Ref
    from sefaria.model.translation_feedback import visible_text
    return {**resolve_highlight(data.get("highlight"), segment_text),
            "source_snapshot": visible_text(source_text(Ref(data.get("ref")))).strip()}


def create_feedback(data, user_id=None, run_assessment=True):
    """`data` keys: ref, versionTitle, actualLanguage (optional), comment (required), highlight (optional {start, end})."""
    from sefaria.helper.llm.translation_feedback3 import assess_in_background
    return comment_only.create_feedback(data, user_id=user_id, run_assessment=run_assessment,
                                        model=TranslationFeedback3, extra_fields=_highlight_fields,
                                        assessor=assess_in_background, subsegments=False)


def accept_feedback(feedback_id, user_id):
    return comment_only.accept_feedback(feedback_id, user_id, model=TranslationFeedback3)


def reject_feedback(feedback_id, user_id):
    return comment_only.reject_feedback(feedback_id, user_id, model=TranslationFeedback3)


def reopen_feedback(feedback_id):
    return comment_only.reopen_feedback(feedback_id, model=TranslationFeedback3)


def list_feedback(limit=DASHBOARD_LIMIT):
    return comment_only.list_feedback(limit, set_class=TranslationFeedback3Set)


def count_feedback():
    return comment_only.count_feedback(set_class=TranslationFeedback3Set)
