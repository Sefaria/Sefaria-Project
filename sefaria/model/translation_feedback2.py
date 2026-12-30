"""
translation_feedback2.py
Writes to MongoDB Collection: translation_feedback2

POC (discovery), second track of the translation feedback POC: "Comment Only" feedback. The reader
leaves only a comment on one segment of a translation (no suggested text). An LLM scores the comment,
writes a note for an editor and rewrites the whole segment, keeping its HTML (formatting, footnotes)
(see sefaria.helper.llm.translation_feedback2). Staff review it on /translation-feedback2 and can
accept the LLM rewrite into the text, reject it, or reopen a rejected record.

The original track (reader suggestions, /translation-feedback) lives in
sefaria.model.translation_feedback and is unchanged.
"""
import regex

from sefaria.model.abstract import AbstractMongoRecord, AbstractMongoSet
from sefaria.model.translation_feedback import (  # noqa: F401  (re-exported for the helpers)
    MAX_COMMENT_LEN,
    STATUS_ACCEPTED,
    STATUS_LABELS,
    STATUS_NEW,
    STATUS_REJECTED,
    STATUS_UNDECIDED_LABEL,
    STATUSES,
    normalize_space,
    now_epoch,
    visible_text,
)

# "1".."4" rate the comment (see ASSESSMENT_LEGEND), "?" = the LLM could not be reached / parsed
ASSESSMENT_VALUES = ("1", "2", "3", "4", "?")
ASSESSMENT_LEGEND = [
    ("1", "Real problem; the rewrite fixes it and is worth applying quickly"),
    ("2", "Plausible problem; the rewrite addresses it, suggest human review"),
    ("3", "Probably not a problem with the translation, suggest human review"),
    ("4", "Not a problem with the translation (wrong, spam, vandalism, or nonsense)"),
]

MAX_REWRITE_LEN = 30000


class TranslationFeedback2(AbstractMongoRecord):
    collection = "translation_feedback2"
    required_attrs = ["ref", "version_title", "language", "comment", "created", "status"]
    optional_attrs = [
        "actual_language",   # Version.actualLanguage (ISO code), used for the tracker write on accept
        "language_family",   # Version.languageFamilyName, for reader links (?ven=family|title)
        "user_id",           # None -> anonymous
        "segment_text",      # snapshot of the raw translation segment (HTML) when the comment was left
        "subsegment_index",  # subsegment demo (sefaria.helper.translation_subsegments): the part, 0-based,
        "subsegment_count",  # out of this many parts,
        "subsegment_text",   # that part of segment_text (raw HTML); the LLM rewrites only this part
        "subsegment_source", # and the source part it was paired with
        "llm_assessment",    # one of ASSESSMENT_VALUES, None while pending
        "llm_note",
        "llm_rewrite",       # the segment (or the chosen part) rewritten by the LLM, sanitized HTML
        "llm_model",
        "llm_started",       # epoch seconds when an assessment attempt was claimed
        "llm_assessed",      # epoch seconds when the assessment finished
        "decided_by",        # user id who accepted or rejected
        "decided_at",        # epoch seconds of that decision
    ]
    attr_schemas = {
        "ref": {"type": "string", "required": True},
        "version_title": {"type": "string", "required": True},
        "language": {"type": "string", "required": True},
        "comment": {"type": "string", "required": True, "maxlength": MAX_COMMENT_LEN},
        "created": {"type": "integer", "required": True},
        "status": {"type": "string", "allowed": list(STATUSES), "required": True},
        "user_id": {"type": "integer", "nullable": True},
        "llm_assessment": {"type": "string", "nullable": True, "allowed": list(ASSESSMENT_VALUES)},
        "llm_rewrite": {"type": "string", "nullable": True, "maxlength": MAX_REWRITE_LEN},
        "decided_by": {"type": "integer", "nullable": True},
        "decided_at": {"type": "integer", "nullable": True},
        "subsegment_index": {"type": "integer", "nullable": True, "min": 0},
        "subsegment_count": {"type": "integer", "nullable": True, "min": 2},
    }

    def _sanitize(self):
        # The comment is plain text that the dashboard autoescapes. llm_rewrite is sanitized with the
        # library's own text sanitizer when the LLM answer is stored (sefaria.helper.llm.translation_feedback2).
        pass

    def is_subsegment(self):
        return getattr(self, "subsegment_index", None) is not None

    def base_text(self):
        """The text the comment is about: the chosen part of the segment, or the whole segment."""
        return (getattr(self, "subsegment_text", None) if self.is_subsegment() else getattr(self, "segment_text", None)) or ""

    def has_rewrite(self):
        """True when the LLM proposed a change to the segment (or to the chosen part)."""
        rewrite = getattr(self, "llm_rewrite", None)
        return bool(rewrite) and normalize_for_compare(rewrite) != normalize_for_compare(self.base_text())

    def status_label(self):
        """"undecided", "accepted" or "rejected". Records without a status count as undecided."""
        return STATUS_LABELS.get(getattr(self, "status", None), STATUS_UNDECIDED_LABEL)

    def decider(self):
        return getattr(self, "decided_by", None), getattr(self, "decided_at", None)


class TranslationFeedback2Set(AbstractMongoSet):
    recordClass = TranslationFeedback2


# ---------------------------------------------------------------------------
# Pure helpers (no DB)
# ---------------------------------------------------------------------------

_QUOTE_FOLD = str.maketrans({"\u201c": '"', "\u201d": '"', "\u201e": '"', "\u2018": "'", "\u2019": "'", "\u201a": "'"})


def normalize_for_compare(text):
    """
    Collapse whitespace and fold curly quotes to straight ones, so that a rewrite that differs from
    the segment only in spacing or quote style counts as unchanged (models tend to straighten quotes).
    """
    return " ".join((text or "").translate(_QUOTE_FOLD).split())


def plain_text(raw):
    """
    The segment as plain text with every decoration removed: footnote markers and footnote bodies,
    other inline tags, HTML tags and entities. This is what the dialog's Copy button copies.
    """
    if not isinstance(raw, str) or not raw:
        return ""
    from sefaria.model.text import AbstractTextRecord
    return normalize_space(visible_text(AbstractTextRecord.strip_itags(raw)))


# HTML split into tags (kept whole) and text: words, whitespace, and single punctuation/other chars
_TOKEN_RE = regex.compile(r"<[^>]*>|\s+|[\p{L}\p{N}\p{M}_'’&#;]+|.", regex.DOTALL)


def html_tokens(raw):
    return _TOKEN_RE.findall(raw or "")


def _is_tag(token):
    return token.startswith("<") and token.endswith(">")


def keep_original_typography(original, rewrite):
    """
    Where the rewrite matches the original except for quote style, take the original's characters, so
    a model that straightens curly quotes changes only the words it meant to change. Both texts are
    tokenized with their quotes folded (a 1:1 character mapping, so token positions carry over),
    which keeps "‘Let" and "'Let" the same token.
    """
    import difflib

    def tokens(raw):
        folded = raw.translate(_QUOTE_FOLD)
        spans = [m.span() for m in _TOKEN_RE.finditer(folded)]
        return [folded[a:b] for a, b in spans], [raw[a:b] for a, b in spans]

    (fa, a), (fb, b) = tokens(original), tokens(rewrite)
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=fa, b=fb, autojunk=False).get_opcodes():
        out.extend(a[i1:i2] if op == "equal" else b[j1:j2])
    return "".join(out)


def html_diff(old, new):
    """
    Word-level diff of two HTML segments, returned as HTML: the new segment's markup and text, with
    deleted words in <del class="tf2Del"> and inserted words in <ins class="tf2Ins">. Tags are never
    split or wrapped: deleted tags are dropped and the new segment's tags are kept, so the result is
    as well formed as `new`. Both inputs must already be sanitized.
    """
    import difflib
    a, b = html_tokens(old), html_tokens(new)
    out = []

    def emit(tokens, cls):
        run = []

        def flush():
            if run:
                text = "".join(run)
                if text.strip():
                    out.append('<{0} class="{1}">{2}</{0}>'.format("del" if cls == "tf2Del" else "ins", cls, text))
                elif cls == "tf2Ins":
                    out.append(text)  # new whitespace stays; old whitespace is dropped
                run.clear()

        for tok in tokens:
            if _is_tag(tok):
                flush()
                if cls == "tf2Ins":
                    out.append(tok)  # the new segment's markup stays in place
            else:
                run.append(tok)
        flush()

    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        if op == "equal":
            out.extend(b[j1:j2])
            continue
        if op in ("replace", "delete"):
            emit(a[i1:i2], "tf2Del")
        if op in ("replace", "insert"):
            emit(b[j1:j2], "tf2Ins")
    return "".join(out)
