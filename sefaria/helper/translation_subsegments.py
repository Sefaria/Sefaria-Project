"""
Subsegment demo for the translation feedback POC.

For one demo segment (SUBSEGMENT_DEMO) the reader can give feedback on a part of the segment instead
of the whole. The source and the translation are each cut into the same number of parts and part i
of one is paired with part i of the other. The pairing is arbitrary (there is no real alignment):
both sides are cut at sentence ends and grouped into N parts of similar length.

Cuts are only made outside HTML tags (never inside <b>...</b> or a footnote), so every part is
well-formed HTML, and the parts of a side joined together are exactly the original text. That makes
replacing one part (accepting a suggestion or an LLM rewrite for it) a plain splice.
"""
import html

import regex

SUBSEGMENT_DEMO = {
    ("Bereshit Rabbah 5:1", "The Sefaria Midrash Rabbah, 2022"),
}
MAX_PARTS = 12

_TOKEN_RE = regex.compile(r"<[^>]*>|[^<]+", regex.DOTALL)
_VOID_TAGS = {"br", "img", "hr", "wbr"}
# a sentence end: . ? ! or Hebrew sof pasuq, then closing quotes/brackets, then whitespace
_SENTENCE_END_RE = regex.compile(r"[.?!\u05c3][\"'\u201d\u2019)\]]*\s+")


def is_enabled(tref, version_title):
    return (tref, version_title) in SUBSEGMENT_DEMO


def _tag_depth_change(tag):
    m = regex.match(r"<\s*(/)?\s*([A-Za-z][A-Za-z0-9]*)", tag)
    if not m:
        return 0  # comment or stray "<"
    name = m.group(2).lower()
    if name in _VOID_TAGS or tag.rstrip(">").endswith("/"):
        return 0
    return -1 if m.group(1) else 1


def sentence_pieces(raw):
    """
    Cut `raw` (segment HTML) after each top-level sentence end and after each top-level <br>,
    keeping the whitespace that follows with the piece before it. "".join(result) == raw.
    """
    if not raw:
        return []
    cuts = []
    depth = 0
    for m in _TOKEN_RE.finditer(raw):
        token = m.group(0)
        if token.startswith("<"):
            depth = max(0, depth + _tag_depth_change(token))
            if depth == 0 and regex.match(r"<\s*br\b", token, regex.IGNORECASE):
                end = m.end()
                while end < len(raw) and raw[end].isspace():
                    end += 1
                cuts.append(end)
        elif depth == 0:
            for s in _SENTENCE_END_RE.finditer(token):
                cuts.append(m.start() + s.end())
    pieces, start = [], 0
    for cut in sorted(set(c for c in cuts if 0 < c < len(raw))):
        if raw[start:cut].strip():
            pieces.append(raw[start:cut])
            start = cut
    pieces.append(raw[start:])
    if len(pieces) > 1 and not _visible(pieces[-1]).strip():  # trailing markup/whitespace joins the last piece
        pieces[-2:] = [pieces[-2] + pieces[-1]]
    return pieces


def _visible(raw):
    return html.unescape(regex.sub(r"<[^>]*>", "", raw or ""))


def group_pieces(pieces, n):
    """Join consecutive pieces into n groups of similar visible length. Returns n strings."""
    lengths = [max(1, len(_visible(p))) for p in pieces]
    total = sum(lengths)
    groups, current, acc, k = [], [], 0, 1
    for i, (piece, length) in enumerate(zip(pieces, lengths)):
        current.append(piece)
        acc += length
        remaining_pieces = len(pieces) - i - 1
        remaining_groups = n - len(groups) - 1
        # close the group at the length target, or when every remaining piece is needed for a group
        if remaining_groups > 0 and (acc >= total * k / n or remaining_pieces == remaining_groups):
            groups.append("".join(current))
            current, k = [], k + 1
    groups.append("".join(current))
    return groups


def split_pair(source_raw, translation_raw, max_parts=MAX_PARTS):
    """
    Aligned parts of the source and the translation: (source_parts, translation_parts), two lists of
    the same length (at least 2), or None when either side has fewer than two sentences.
    """
    src, tr = sentence_pieces(source_raw or ""), sentence_pieces(translation_raw or "")
    n = min(max_parts, len(src), len(tr))
    if n < 2:
        return None
    return group_pieces(src, n), group_pieces(tr, n)


def splice(raw, parts, index, replacement):
    """
    `raw` with part `index` replaced by `replacement`, keeping the whitespace around the old part (so
    the parts still read as separate sentences). `parts` must be a split of `raw`.
    """
    if "".join(parts) != raw:
        raise ValueError("parts are not a split of the segment")
    old = parts[index]
    lead = old[:len(old) - len(old.lstrip())]
    trail = old[len(old.rstrip()):]
    new_parts = list(parts)
    new_parts[index] = lead + replacement.strip() + trail
    return "".join(new_parts)


def translation_parts(raw, count):
    """Re-split a stored translation into its `count` parts (the same cut as split_pair made)."""
    pieces = sentence_pieces(raw or "")
    if len(pieces) < count:
        return None
    return group_pieces(pieces, count)


def subsegment_texts(oref, version_title, source_raw, translation_raw):
    """
    The demo's parts for the reader's dialog, or None when the segment isn't part of the demo:
    [{"he", "translation", "plain", "html"}, ...] (source as plain text, translation as plain text,
    as plain text without footnotes, and as sanitized HTML).
    """
    if not is_enabled(oref.normal(), version_title):
        return None
    pair = split_pair(source_raw, translation_raw)
    if not pair:
        return None
    from sefaria.model.text import AbstractTextRecord
    from sefaria.model.translation_feedback import visible_text
    from sefaria.model.translation_feedback2 import plain_text
    return [{"he": visible_text(src).strip(), "translation": visible_text(tr).strip(), "plain": plain_text(tr),
             "html": AbstractTextRecord.sanitize_text(tr) or ""} for src, tr in zip(*pair)]


def resolve_subsegment(requested, oref, version_title, source_raw, translation_raw):
    """
    Validate the part the reader chose ({"index", "count"} from the dialog) against the current text.
    Returns the fields to store on the feedback record, or {} when no part was chosen.
    """
    from sefaria.system.exceptions import InputError
    if not requested:
        return {}
    if not isinstance(requested, dict) or not is_enabled(oref.normal(), version_title):
        raise InputError("Subsegments are not available for this text.")
    pair = split_pair(source_raw, translation_raw)
    index, count = requested.get("index"), requested.get("count")
    if not pair or not isinstance(index, int) or count != len(pair[0]) or not 0 <= index < count:
        raise InputError("This text has changed; please reopen the feedback dialog.")
    return {"subsegment_index": index, "subsegment_count": count,
            "subsegment_source": pair[0][index], "subsegment_text": pair[1][index]}


def part_label(feedback):
    """"3 of 7" for feedback on a part, else None."""
    index = getattr(feedback, "subsegment_index", None)
    if index is None:
        return None
    return "{} of {}".format(index + 1, getattr(feedback, "subsegment_count", "?"))
