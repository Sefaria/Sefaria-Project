"""
Post-resolution handling of RELATIVE citations ("לעיל", "להלן", "דלעיל", ...) that have no explicit address.

The ML model tags words like "לעיל" (above) and "להלן" (below) as citations made of a single RELATIVE part.
The RefResolver can't resolve them on its own: a RELATIVE part is only a signal that the current book may help.
In encyclopedic texts (e.g. Encyclopedia Talmudit, a lexicon whose entries are divided into titled chapters)
these words are very often followed by the title of a chapter of the *same entry*:

    עי' לעיל: גדרו ועונשו.        -> the chapter "א. גדרו ועונשו" of the current entry
    ועי' להלן: בפקדון.             -> the chapter "בפקדון" of the current entry

`EntryHeadingResolver` resolves these to the first segment of that chapter (the segment that carries the heading)
and extends the citation span to cover the heading.

The remaining bare relative words ("עי' לעיל.", "ראשונים דלהלן") can never be resolved: they point at an
unspecified place. `is_unresolvable_relative()` identifies them so callers can drop them from the failure output.
"""
import re
from functools import lru_cache
from typing import Optional

from sefaria.model.linker.ref_part import RawRef, RefPartType

# direction words. value: +1 points forward ("below"), -1 points backward ("above")
_DIRECTION_WORDS = {
    "לעיל": -1,
    "למעלה": -1,
    "להלן": 1,
    "לקמן": 1,
    "למטה": 1,
}
# prefixes that can be glued to a direction word: ו (and), ד/ש (of/that), כ/כד (like)
_DIRECTION_PREFIX_RE = r"(?:ו?(?:כד|כ|ד|ש)?)"
_DIRECTION_RE = re.compile(rf"^\s*{_DIRECTION_PREFIX_RE}({'|'.join(_DIRECTION_WORDS)})")

# words / phrases that only point somewhere inside the current text, without an address
_RELATIVE_ONLY_WORDS = {
    "לעיל", "להלן", "לקמן", "למעלה", "למטה", "דלעיל", "דלהלן", "שלעיל", "שלהלן", "כדלעיל",
    "כדלהלן", "כלעיל", "כלהלן", "דלקמן", "שלקמן", "כדלקמן", "בסמוך", "ואילך",
}
_RELATIVE_ONLY_PHRASES = {
    "בפרקים הבאים", "בפרקים הקודמים", "בפרק הקודם", "בפרק הבא", "פרק זה", "בפרק זה", "בכל הפרק", "בריש הפרק",
    "בסוף הפרק", "לעיל בסמוך", "להלן בסמוך",
}
# NOTE: "הנ\"ל" alone is deliberately not here: in "ע\"ע הנ\"ל" it points at the entry named just before the
# footnote, and "בציון הקודם"-style phrases point at a footnote; both are resolvable in principle.
_PUNCT_RE = re.compile(r"[\s.,;:()\[\]\-–—]+")
_NIKKUD_RE = re.compile(r"[֑-ׇ]")
_HEADING_RE = re.compile(r"^\s*(?:<p>)?\s*<b>(.+?)</b>", re.DOTALL)
_HEADING_NUMBER_RE = re.compile(r"^[א-ת]{1,3}\.\s+")
_HEADING_SUFFIX_RE = re.compile(r"\s*\(\d+\)\s*$")
_HEADING_PREFIXES = ("", "ב", "ל", "ה", "ו", "וב", "ול", "וה", "ש", "שב")
_MIN_HEADING_LEN = 2
_END_BOUNDARY_RE = re.compile(r"^(?:$|[\s.,;:()\[\]<'\"–\-—׳״])")


def _normalize_word(word: str) -> str:
    return _NIKKUD_RE.sub("", word).replace("״", '"').replace("׳", "'")


def _strip_vav(word: str) -> str:
    return word[1:] if len(word) > 2 and word.startswith("ו") else word


def is_unresolvable_relative(raw_ref: RawRef) -> bool:
    """
    True if `raw_ref` only says "above"/"below"/"the aforementioned" without any address, so it can never be resolved.
    e.g. "לעיל", "ולהלן", "דלעיל", "לעיל:", "בפרקים הבאים".
    A RawRef made only of RELATIVE parts whose words are not a known relative expression (e.g. a book title the
    model mis-tagged as RELATIVE) does NOT count.
    """
    text = _normalize_word(raw_ref.text)
    stripped = _PUNCT_RE.sub(" ", text).strip()
    if not stripped:
        return False
    if stripped in _RELATIVE_ONLY_PHRASES or _strip_vav(stripped) in _RELATIVE_ONLY_PHRASES:
        return True
    return all(_strip_vav(w) in _RELATIVE_ONLY_WORDS for w in stripped.split())


_RELATIVE_EXPRESSION_RE = re.compile(
    r"(לעיל|להלן|לקמן|למעלה|למטה|הנ\"ל|כנ\"ל|ואילך|בסמוך|כאן|לפנינו|ציון|ציונים|פרק|פרקים|קודם|הקודם|הקודמים|הבא|הבאים"
    r"|שם|עי\"ש|ע\"ש|לשיטת|כדלעיל|הנזכר|הנזכרים|בסוף|בריש|בתחילת|עמוד|הכרך)"
)


# abbreviations the model tags RELATIVE that happen to equal a term title but almost never cite it in running text
# ("וכ\"מ" = וכן משמע, not Kesef Mishneh; "ע\"פ" = על פי, not Arvei Pesachim)
_NOT_A_TITLE_WORDS = {"כ\"מ", "וכ\"מ", "ע\"פ", "וע\"פ", "בקיצור", "להרב", "לראשונים", "למפרשים", "לחלק", "ש\"כ"}


def is_relative_expression(text: str) -> bool:
    """
    True if `text` (a RELATIVE ref part) contains a word that really points within the current text
    (as opposed to a book title the model mislabeled as RELATIVE).
    """
    text = _normalize_word(text).strip()
    return text in _NOT_A_TITLE_WORDS or _RELATIVE_EXPRESSION_RE.search(text) is not None


def _clean_heading(raw_heading: str) -> str:
    heading = re.sub(r"<[^>]+>", "", raw_heading)
    heading = _normalize_word(heading).strip()
    heading = heading.rstrip(".").strip()
    heading = _HEADING_NUMBER_RE.sub("", heading)
    heading = _HEADING_SUFFIX_RE.sub("", heading)
    return heading.strip()


@lru_cache(maxsize=512)
def _get_entry_headings(section_tref: str) -> tuple:
    """
    @return: tuple of (heading, segment number) for every segment of the entry that starts with a bold heading
    """
    from sefaria.model.text import Ref

    oref = Ref(section_tref)
    segments = oref.text("he").text
    if not isinstance(segments, list):
        return tuple()
    headings = []
    for i, seg in enumerate(segments):
        if not isinstance(seg, str):
            continue
        m = _HEADING_RE.match(seg)
        if not m:
            continue
        heading = _clean_heading(m.group(1))
        if len(heading) >= _MIN_HEADING_LEN:
            headings.append((heading, i + 1))
    return tuple(headings)


def _match_at(text: str, pos: int, pattern: str) -> Optional[int]:
    """
    Match `pattern` (already normalized) against `text` starting at `pos`, skipping nikkud in `text`.
    @return: end index in `text` or None
    """
    i = pos
    for ch in pattern:
        while i < len(text) and _NIKKUD_RE.match(text[i]):
            i += 1
        if i >= len(text):
            return None
        if _normalize_word(text[i]) != ch and not (ch == " " and text[i].isspace()):
            return None
        i += 1
    return i


class EntryHeadingResolver:
    """
    Resolves "לעיל: <chapter title>" / "להלן <chapter title>" to the chapter of the current lexicon entry.
    """

    def __init__(self, require_direction_consistency=True):
        self._require_direction_consistency = require_direction_consistency

    @staticmethod
    def is_applicable(book_context_ref) -> bool:
        from sefaria.model.schema import DictionaryEntryNode

        return book_context_ref is not None and isinstance(book_context_ref.index_node, DictionaryEntryNode)

    def resolve(self, raw_ref: RawRef, input_str: str, book_context_ref):
        """
        @return: (target Ref, new span end char index in input_str) or None
        """
        parts = raw_ref.raw_ref_parts
        if not parts or parts[0].type != RefPartType.RELATIVE:
            return None
        if any(p.type not in {RefPartType.RELATIVE, RefPartType.NAMED} for p in parts[1:]):
            return None
        start, end = raw_ref.char_indices
        m = _DIRECTION_RE.match(input_str[start:end])
        if not m:
            return None
        direction = _DIRECTION_WORDS[m.group(1)]
        rel_end = start + m.end()
        try:
            section_ref = book_context_ref.section_ref()
            headings = _get_entry_headings(section_ref.normal())
        except Exception:
            return None
        if not headings:
            return None
        colon = re.match(r"\s*:\s*", input_str[rel_end:])
        if colon:
            heading_start = rel_end + colon.end()
        else:
            ws = re.match(r"\s+", input_str[rel_end:])
            if not ws:
                return None
            heading_start = rel_end + ws.end()
        best_len, best_matches = 0, {}
        for heading, seg_num in headings:
            for prefix in _HEADING_PREFIXES:
                pattern = prefix + heading
                match_end = _match_at(input_str, heading_start, pattern)
                if match_end is None or not _END_BOUNDARY_RE.match(input_str[match_end:]):
                    continue
                # without a colon only accept titles that aren't a single short word
                if not colon and (len(heading) < 4 or (" " not in heading and prefix)):
                    continue
                if len(pattern) > best_len:
                    best_len, best_matches = len(pattern), {seg_num: match_end}
                elif len(pattern) == best_len:
                    best_matches[seg_num] = match_end
        if len(best_matches) != 1:
            return None
        seg_num, match_end = next(iter(best_matches.items()))
        if match_end < end and input_str[match_end:end].strip(" .,;:") != "":
            # the recognized citation continues past the title: it's something else ("לעיל: X ציון 5", ...)
            return None
        if self._require_direction_consistency and book_context_ref.is_segment_level():
            curr_seg = book_context_ref.sections[-1]
            if direction < 0 and seg_num > curr_seg:
                return None
            if direction > 0 and seg_num <= curr_seg:
                return None
        target = section_ref.subref(seg_num)
        return target, match_end


def resolve_entry_headings_and_filter(resolved_refs: list, input_str: str, book_context_ref, drop_unresolvable=True) -> list:
    """
    Post-process resolved refs of one input:
      1) resolve failed relative citations that name a chapter of the current lexicon entry
      2) drop failed citations that are only an unresolvable relative word (if `drop_unresolvable`)
    @return: new list of resolved refs
    """
    from sefaria.model.linker.ref_resolver import ContextType, ResolvedRef

    heading_resolver = EntryHeadingResolver() if EntryHeadingResolver.is_applicable(book_context_ref) else None
    out = []
    for resolved in resolved_refs:
        if not resolved.resolution_failed:
            out.append(resolved)
            continue
        raw_ref = resolved.raw_entity
        if heading_resolver is not None:
            result = heading_resolver.resolve(raw_ref, input_str, book_context_ref)
            if result is not None:
                target, new_end = result
                start, _ = raw_ref.char_indices
                raw_ref.span = raw_ref.span.doc.subspan(slice(start, new_end))
                out.append(ResolvedRef(raw_ref, [], target, context_ref=book_context_ref, context_type=ContextType.CURRENT_BOOK))
                continue
        if drop_unresolvable and is_unresolvable_relative(raw_ref):
            continue
        out.append(resolved)
    return out
