"""
translation_feedback3.py
Writes to MongoDB Collection: translation_feedback3

POC (discovery), third track of the translation feedback POC: "Style 3". Like "Comment Only"
(sefaria.model.translation_feedback2): the reader leaves a comment (required) on a segment of a
translation, and an LLM scores it, writes a note and rewrites the segment. In addition the reader can
highlight the words the comment is about (optional). The highlight is stored as character offsets
into the segment's visible text (tags stripped, entities decoded; the same text a browser's
textContent gives for the segment HTML the dialog shows) plus the highlighted text itself. Reviewed
on /translation-feedback3. Style 3 has no subsegments.
"""
from sefaria.model.abstract import AbstractMongoSet
from sefaria.model.translation_feedback import visible_text
from sefaria.model.translation_feedback2 import TranslationFeedback2

MAX_HIGHLIGHT_CONTEXT = 60  # characters shown on each side of the highlight on the dashboard


class TranslationFeedback3(TranslationFeedback2):
    collection = "translation_feedback3"
    optional_attrs = TranslationFeedback2.optional_attrs + [
        "highlight_start",   # offset of the first highlighted character in the visible text of the segment
        "highlight_end",     # offset just after the last one
        "highlight_text",    # the highlighted text (visible text[start:end])
        "source_snapshot",   # the segment's source as plain text when the comment was left (dashboard's Source)
    ]
    attr_schemas = {
        **TranslationFeedback2.attr_schemas,
        "highlight_start": {"type": "integer", "nullable": True, "min": 0},
        "highlight_end": {"type": "integer", "nullable": True, "min": 1},
        "highlight_text": {"type": "string", "nullable": True},
    }

    def has_highlight(self):
        return getattr(self, "highlight_start", None) is not None


class TranslationFeedback3Set(AbstractMongoSet):
    recordClass = TranslationFeedback3


def segment_visible_text(segment_html):
    """The visible text the dialog's offsets refer to: the sanitized segment HTML, tags stripped."""
    from sefaria.model.text import AbstractTextRecord
    return visible_text(AbstractTextRecord.sanitize_text(segment_html or "") or "")


def resolve_highlight(requested, segment_html):
    """
    Check the reader's highlight ({"start", "end"} offsets from the dialog) against the segment and
    return the fields to store, or {} when nothing was highlighted.
    """
    from sefaria.system.exceptions import InputError
    if not requested:
        return {}
    start, end = (requested.get("start"), requested.get("end")) if isinstance(requested, dict) else (None, None)
    text = segment_visible_text(segment_html)
    if not (isinstance(start, int) and isinstance(end, int) and 0 <= start < end <= len(text)) \
            or not text[start:end].strip():
        raise InputError("The highlighted text could not be found in this segment; please highlight it again.")
    return {"highlight_start": start, "highlight_end": end, "highlight_text": text[start:end]}


def highlight_html(segment_html, start=None, end=None):
    """
    The sanitized segment HTML with visible characters [start, end) wrapped in <mark class="tf3Highlight">,
    closing and reopening the mark around tags so the markup stays well formed. Without a highlight,
    just the sanitized HTML.
    """
    from sefaria.model.text import AbstractTextRecord
    from sefaria.model.translation_feedback import visible_text_with_map
    raw = AbstractTextRecord.sanitize_text(segment_html or "") or ""
    if start is None or end is None:
        return raw
    _, spans = visible_text_with_map(raw)
    covered = set()
    for a, b in spans[start:end]:
        covered.update(range(a, b))
    out, in_mark, i = [], False, 0
    while i < len(raw):
        close = raw.find(">", i) if raw[i] == "<" else -1
        if close != -1:  # a tag (an unterminated "<" is text, as in visible_text_with_map)
            if in_mark:
                out.append("</mark>")
                in_mark = False
            out.append(raw[i:close + 1])
            i = close + 1
            continue
        if (i in covered) != in_mark:
            out.append('<mark class="tf3Highlight">' if not in_mark else "</mark>")
            in_mark = not in_mark
        out.append(raw[i])
        i += 1
    if in_mark:
        out.append("</mark>")
    return "".join(out)


def marked_text(segment_html, start, end, open_mark="\u27e6", close_mark="\u27e7"):
    """The segment's visible text with the highlight wrapped in markers (for the LLM prompt)."""
    text = segment_visible_text(segment_html)
    return text[:start] + open_mark + text[start:end] + close_mark + text[end:]


def highlight_context(feedback, width=MAX_HIGHLIGHT_CONTEXT):
    """(before, highlighted, after) for the dashboard, with "…" where the context was cut; None without a highlight."""
    if not feedback.has_highlight():
        return None
    text = segment_visible_text(getattr(feedback, "segment_text", ""))
    start, end = feedback.highlight_start, feedback.highlight_end
    before = text[max(0, start - width):start]
    after = text[end:end + width]
    return (("…" if start > width else "") + before, text[start:end],
            after + ("…" if end + width < len(text) else ""))
