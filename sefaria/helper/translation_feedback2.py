"""
Business logic for the "Comment Only" track of the translation feedback POC: creating comment
records from the reader, accepting the LLM's rewrite into the text (through sefaria.tracker, so it
shows in history/activity), and rejecting / reopening (status only, the text is never touched).
Version and segment lookups are shared with the original track (sefaria.helper.translation_feedback).
"""
from sefaria.helper.translation_feedback import (
    HISTORY_METHOD,
    _clean_text,
    _load_version,
    _segment_ref,
    _segment_text,
    source_text,
)
from sefaria.helper.translation_subsegments import resolve_subsegment, splice, translation_parts
from sefaria.model import Ref
from sefaria.model.translation_feedback2 import (
    MAX_COMMENT_LEN,
    STATUS_ACCEPTED,
    STATUS_NEW,
    STATUS_REJECTED,
    TranslationFeedback2,
    TranslationFeedback2Set,
    now_epoch,
)
from sefaria.system.exceptions import InputError

DASHBOARD_LIMIT = 500  # newest records loaded into the dashboard; its filters only see these


def _load_feedback(feedback_id, model=TranslationFeedback2):
    try:
        feedback = model().load_by_id(feedback_id)
    except Exception:
        feedback = None
    if not feedback:
        raise InputError("Feedback not found.")
    return feedback


def _check_undecided(feedback):
    status = getattr(feedback, "status", None)
    if status == STATUS_ACCEPTED:
        raise InputError("This rewrite was already accepted.")
    if status == STATUS_REJECTED:
        raise InputError("This feedback was already rejected; reopen it first.")


def create_feedback(data, user_id=None, run_assessment=True, model=TranslationFeedback2, extra_fields=None,
                    assessor=None, subsegments=True):
    """
    `data` keys: ref (segment), versionTitle, actualLanguage (optional), comment (required), subsegment
    (optional, the subsegment demo). Returns the saved record.
    Other tracks built on this one (Style 3) pass their record class, `extra_fields(data, segment_text)`
    for the fields only they store, their LLM runner as `assessor`, and subsegments=False.
    """
    if not isinstance(data, dict):
        raise InputError("Expected a JSON object.")
    oref = _segment_ref(data.get("ref"))

    version_title = _clean_text(data.get("versionTitle"), 500, "versionTitle")
    if not version_title:
        raise InputError("Missing versionTitle.")
    version = _load_version(oref, version_title, _clean_text(data.get("actualLanguage"), 20, "actualLanguage"))
    if getattr(version, "isPrimary", False):
        raise InputError("Feedback is only collected on translations.")

    segment_text = _segment_text(oref, version)
    if not isinstance(segment_text, str) or not segment_text:
        raise InputError(f"No text found for {oref.normal()} in {version.versionTitle}.")

    comment = _clean_text(data.get("comment"), MAX_COMMENT_LEN, "comment")
    if not comment:
        raise InputError("Please enter a comment.")
    part = (resolve_subsegment(data.get("subsegment"), oref, version.versionTitle, source_text(oref), segment_text)
            if subsegments else {})
    extra = extra_fields(data, segment_text) if extra_fields else {}

    feedback = model({
        "ref": oref.normal(),
        "version_title": version.versionTitle,
        "language": version.language,
        "actual_language": getattr(version, "actualLanguage", None),
        "language_family": getattr(version, "languageFamilyName", None),
        "comment": comment,
        "user_id": user_id,
        "segment_text": segment_text,
        "llm_assessment": None,
        "llm_note": None,
        "llm_rewrite": None,
        "created": now_epoch(),
        "status": STATUS_NEW,
        **part,
        **extra,
    }).save()

    if run_assessment:
        if assessor is None:
            from sefaria.helper.llm.translation_feedback2 import assess_in_background as assessor
        assessor(feedback._id)
    return feedback


def accept_feedback(feedback_id, user_id, model=TranslationFeedback2):
    """
    Replace the segment with the LLM rewrite via tracker.modify_text (logs history, purges Varnish,
    reindexes). Refuses when there is no change to apply or the segment changed since the comment
    was left. Returns (feedback, new_segment_text).
    """
    from sefaria import tracker
    feedback = _load_feedback(feedback_id, model)
    _check_undecided(feedback)
    if not feedback.has_rewrite():
        raise InputError("The LLM did not propose a change to this segment.")

    oref = Ref(feedback.ref)
    version = _load_version(oref, feedback.version_title, getattr(feedback, "actual_language", None))
    current = _segment_text(oref, version)
    if current != getattr(feedback, "segment_text", None):
        raise InputError("The translation of this segment has changed since this comment was left; "
                         "please review and edit it manually.")
    if feedback.is_subsegment():
        parts = translation_parts(current, feedback.subsegment_count)
        if not parts or parts[feedback.subsegment_index] != feedback.subsegment_text:
            raise InputError("This part of the segment can no longer be found; please edit it manually.")
        new_text = splice(current, parts, feedback.subsegment_index, feedback.llm_rewrite)
    else:
        new_text = feedback.llm_rewrite
    tracker.modify_text(user_id, oref, version.versionTitle, getattr(version, "actualLanguage", None) or version.language,
                        new_text, direction=getattr(version, "direction", None), method=HISTORY_METHOD)

    feedback.status = STATUS_ACCEPTED
    feedback.decided_by = user_id
    feedback.decided_at = now_epoch()
    feedback.save()
    return feedback, new_text


def reject_feedback(feedback_id, user_id, model=TranslationFeedback2):
    """Mark feedback as rejected. Never touches the text. Returns the feedback."""
    feedback = _load_feedback(feedback_id, model)
    _check_undecided(feedback)
    feedback.status = STATUS_REJECTED
    feedback.decided_by = user_id
    feedback.decided_at = now_epoch()
    feedback.save()
    return feedback


def reopen_feedback(feedback_id, model=TranslationFeedback2):
    """Return rejected feedback to undecided. Accepted feedback can't be reopened (the text changed)."""
    feedback = _load_feedback(feedback_id, model)
    if getattr(feedback, "status", None) != STATUS_REJECTED:
        raise InputError("Only rejected feedback can be reopened.")
    feedback.status = STATUS_NEW
    feedback.decided_by = None
    feedback.decided_at = None
    feedback.save()
    return feedback


def list_feedback(limit=DASHBOARD_LIMIT, set_class=TranslationFeedback2Set):
    return set_class({}, sort=[("created", -1)], limit=limit)


def count_feedback(set_class=TranslationFeedback2Set):
    return set_class({}).count()
