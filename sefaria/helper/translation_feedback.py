"""
Business logic for the translation-feedback POC: creating feedback records from the reader,
accepting a suggestion into the text (through sefaria.tracker, so it shows in history/activity), and
rejecting / reopening feedback (status only, the text is never touched).
"""
import structlog

from sefaria.model import Ref, Version, VersionSet, TextChunk
from sefaria.model.translation_feedback import (
    TranslationFeedback, TranslationFeedbackSet, STATUS_NEW, STATUS_ACCEPTED, STATUS_REJECTED,
    MAX_SUGGESTION_LEN, MAX_COMMENT_LEN,
    replace_word, WordReplacementError, now_epoch,
    visible_text, normalize_space, segment_replacement,
)
from sefaria.system.exceptions import InputError

logger = structlog.get_logger(__name__)

HISTORY_METHOD = "Translation Feedback"


def _clean_text(value, max_len, field):
    if value is None:
        return None
    if not isinstance(value, str):
        raise InputError("'{}' must be a string.".format(field))
    value = value.strip()
    if len(value) > max_len:
        raise InputError("'{}' is too long (max {} characters).".format(field, max_len))
    return value or None


def _load_version(oref, version_title, actual_language=None):
    query = {"title": oref.index.title, "versionTitle": version_title}
    if actual_language:
        query["actualLanguage"] = actual_language
    versions = VersionSet(query).array()
    if not versions and actual_language:
        versions = VersionSet({"title": oref.index.title, "versionTitle": version_title}).array()
    if not versions:
        raise InputError("Unknown version '{}' of {}.".format(version_title, oref.index.title))
    if len(versions) > 1:
        # same title in two languages; prefer the non-primary one since feedback is on translations
        versions = [v for v in versions if not getattr(v, "isPrimary", False)] or versions
    return versions[0]


def _segment_text(oref, version):
    chunk = TextChunk(oref, vtitle=version.versionTitle, actual_lang=getattr(version, "actualLanguage", None),
                      direction=getattr(version, "direction", None))
    return chunk.text


def _load_feedback(feedback_id):
    try:
        feedback = TranslationFeedback().load_by_id(feedback_id)
    except Exception:
        feedback = None
    if not feedback:
        raise InputError("Feedback not found.")
    return feedback


def _check_undecided(feedback):
    status = getattr(feedback, "status", None)
    if status == STATUS_ACCEPTED:
        raise InputError("This suggestion was already accepted.")
    if status == STATUS_REJECTED:
        raise InputError("This feedback was already rejected; reopen it first.")


def _segment_ref(tref):
    try:
        oref = Ref(tref or "")
    except Exception:
        raise InputError("Invalid ref.")
    if not oref.is_segment_level():
        raise InputError("Feedback must be on a single segment.")
    return oref


def source_text(oref):
    """Primary (source-language) text of the segment, best effort; "" if there is none."""
    try:
        primary = VersionSet({"title": oref.index.title, "isPrimary": True}, limit=1).array()
        if primary:
            v = primary[0]
            return TextChunk(oref, vtitle=v.versionTitle, actual_lang=getattr(v, "actualLanguage", None),
                             direction=getattr(v, "direction", None)).text
        return TextChunk(oref, lang="he").text
    except Exception as e:
        logger.warning("translation_feedback: could not load source text", ref=oref.normal(), error=repr(e))
        return ""


def get_segment_texts(tref, version_title, actual_language=None):
    """
    Plain text of the source (Hebrew/Aramaic) and of the given translation for one segment, for the
    reader's feedback dialog. Returns {"ref", "he", "translation", "plain", "html", "direction"}.
    The Comment Only tab uses "plain" (the translation with footnotes and every other decoration
    removed) for its Copy button, and "html" (sanitized, as the reader renders it) with "direction" to
    show the translation the way the reader does.
    """
    from sefaria.model.text import AbstractTextRecord
    from sefaria.model.translation_feedback2 import plain_text
    oref = _segment_ref(tref)
    version_title = _clean_text(version_title, 500, "versionTitle")
    if not version_title:
        raise InputError("Missing versionTitle.")
    version = _load_version(oref, version_title, _clean_text(actual_language, 20, "actualLanguage"))
    he = source_text(oref)
    translation = _segment_text(oref, version)
    texts = {
        "ref": oref.normal(),
        "he": visible_text(he).strip() if isinstance(he, str) else "",
        "translation": visible_text(translation).strip() if isinstance(translation, str) else "",
        "plain": plain_text(translation),
        "html": (AbstractTextRecord.sanitize_text(translation) or "") if isinstance(translation, str) else "",
        "direction": getattr(version, "direction", None) or "ltr",
    }
    from sefaria.helper.translation_subsegments import subsegment_texts
    subsegments = subsegment_texts(oref, version.versionTitle, he, translation)
    if subsegments:
        texts["subsegments"] = subsegments  # subsegment demo only
    return texts


def create_feedback(data, user_id=None, run_assessment=True):
    """
    `data` keys: ref (segment), versionTitle, actualLanguage (optional), suggestion (a plain-text
    replacement for the whole segment), comment. Returns the saved TranslationFeedback.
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
        raise InputError("No text found for {} in {}.".format(oref.normal(), version.versionTitle))

    from sefaria.helper.translation_subsegments import resolve_subsegment
    part = resolve_subsegment(data.get("subsegment"), oref, version.versionTitle, source_text(oref), segment_text)
    base_text = part.get("subsegment_text", segment_text)

    suggestion = _clean_text(data.get("suggestion"), MAX_SUGGESTION_LEN, "suggestion")
    if suggestion and normalize_space(suggestion) == normalize_space(visible_text(base_text)):
        suggestion = None  # "Start with existing" and saved without changes: not a suggestion
    comment = _clean_text(data.get("comment"), MAX_COMMENT_LEN, "comment")
    if not suggestion and not comment:
        raise InputError("Please change the translation or enter a comment.")

    feedback = TranslationFeedback({
        "ref": oref.normal(),
        "version_title": version.versionTitle,
        "language": version.language,
        "actual_language": getattr(version, "actualLanguage", None),
        "language_family": getattr(version, "languageFamilyName", None),
        "suggestion": suggestion,
        "comment": comment,
        "user_id": user_id,
        "segment_text": segment_text,
        "llm_assessment": None,
        "llm_note": None,
        "created": now_epoch(),
        "status": STATUS_NEW,
        **part,
    }).save()

    if run_assessment:
        from sefaria.helper.llm.translation_feedback import assess_in_background
        assess_in_background(feedback._id)
    return feedback


def accept_feedback(feedback_id, user_id):
    """
    Replace the segment with the suggestion via tracker.modify_text (logs history, purges Varnish,
    reindexes). Refuses if the segment changed since the feedback was given. Returns
    (feedback, new_segment_text).
    """
    from sefaria import tracker
    feedback = _load_feedback(feedback_id)
    _check_undecided(feedback)
    if not feedback.has_suggestion():
        raise InputError("This feedback has no suggestion to accept.")

    oref = Ref(feedback.ref)
    version = _load_version(oref, feedback.version_title, getattr(feedback, "actual_language", None))
    current = _segment_text(oref, version)
    current = current if isinstance(current, str) else ""
    if feedback.is_word_level():
        # legacy record from the word-level POC
        try:
            new_text = replace_word(current, feedback.word, feedback.occurrence, feedback.suggestion.strip())
        except WordReplacementError as e:
            raise InputError(str(e))
    else:
        if current != getattr(feedback, "segment_text", None):
            raise InputError("The translation of this segment has changed since this feedback was given; "
                             "please review and edit it manually.")
        if feedback.is_subsegment():
            from sefaria.helper.translation_subsegments import translation_parts, splice
            parts = translation_parts(current, feedback.subsegment_count)
            if not parts or parts[feedback.subsegment_index] != feedback.subsegment_text:
                raise InputError("This part of the segment can no longer be found; please edit it manually.")
            new_text = splice(current, parts, feedback.subsegment_index, segment_replacement(feedback.suggestion))
        else:
            new_text = segment_replacement(feedback.suggestion)

    tracker.modify_text(user_id, oref, version.versionTitle, getattr(version, "actualLanguage", None) or version.language,
                        new_text, direction=getattr(version, "direction", None), method=HISTORY_METHOD)

    feedback.status = STATUS_ACCEPTED
    feedback.accepted_by = feedback.decided_by = user_id
    feedback.accepted_at = feedback.decided_at = now_epoch()
    feedback.save()
    return feedback, new_text


def reject_feedback(feedback_id, user_id):
    """
    Mark feedback (with or without a suggestion) as rejected. Never touches the text. Returns the
    feedback.
    """
    feedback = _load_feedback(feedback_id)
    _check_undecided(feedback)
    feedback.status = STATUS_REJECTED
    feedback.decided_by = user_id
    feedback.decided_at = now_epoch()
    feedback.save()
    return feedback


def reopen_feedback(feedback_id):
    """Return rejected feedback to undecided. Accepted feedback can't be reopened (the text changed)."""
    feedback = _load_feedback(feedback_id)
    if getattr(feedback, "status", None) != STATUS_REJECTED:
        raise InputError("Only rejected feedback can be reopened.")
    feedback.status = STATUS_NEW
    feedback.decided_by = None
    feedback.decided_at = None
    feedback.save()
    return feedback


DASHBOARD_LIMIT = 500  # newest records loaded into the dashboard; its filters only see these


def list_feedback(limit=DASHBOARD_LIMIT):
    return TranslationFeedbackSet({}, sort=[("created", -1)], limit=limit)


def count_feedback():
    """Total number of feedback records (a count_documents call; nothing is loaded)."""
    return TranslationFeedbackSet({}).count()


MAX_MARK_SEGMENTS = 2000  # a section (or a short range) of the reader


def segment_marks(tref):
    """
    Per-segment feedback state for the reader, for every segment in `tref` (usually the section the
    reader loaded): undecided suggestions ("pending") and accepted ones ("changed", i.e. the segment's
    translation was replaced from a reader's suggestion). Both are keyed by version title, since the
    reader shows one translation per segment. User ids are never included.
    Returns {"ref": normal ref, "segments": {segment ref: {"pending": [...], "changed": [...]}}}.
    """
    try:
        oref = Ref(tref or "")
    except Exception:
        raise InputError("Invalid ref.")
    seg_refs = [r.normal() for r in oref.all_segment_refs()[:MAX_MARK_SEGMENTS]]
    segments = {}
    if not seg_refs:
        return {"ref": oref.normal(), "segments": segments}
    query = {"ref": {"$in": seg_refs}, "status": {"$in": [STATUS_NEW, STATUS_ACCEPTED]}}
    for fb in TranslationFeedbackSet(query, sort=[("created", -1)]):
        entry = segments.setdefault(fb.ref, {"pending": [], "changed": []})
        if fb.status == STATUS_ACCEPTED:
            entry["changed"].append({"versionTitle": fb.version_title, "at": fb.decider()[1] or fb.created})
        elif fb.has_suggestion() and not fb.is_word_level():
            from sefaria.helper.translation_subsegments import part_label
            entry["pending"].append({"id": str(fb._id), "versionTitle": fb.version_title,
                                     "suggestion": fb.suggestion, "created": fb.created, "part": part_label(fb)})
    # comment-only feedback creates no marks; drop segments left empty
    return {"ref": oref.normal(), "segments": {r: e for r, e in segments.items() if e["pending"] or e["changed"]}}
