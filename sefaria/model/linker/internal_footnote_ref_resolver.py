"""
Resolution of *internal* footnote cross-references ("ציון 5", "להלן ציונים 3-4", "ראשונים שבציון 12",
"ציון הבא", "ע' X ציון 7", ...) in books whose footnotes are numbered and cited by number.

Motivation: Encyclopedia Talmudit (ET) footnotes are numbered per entry and constantly cite each other
("עי' ציון 40" = "see footnote 40 of this entry"). NER tags these as citations but the regular RefResolver
can't resolve them (there is no book called "ציון" and footnote numbers aren't segment numbers). They were
~16% of all failed ET citation spans.

This resolver runs as a post-processing step in `Linker.link_with_footnotes()` for failed citations only:
it parses the raw ref text (plus a little surrounding context, to tell same-entry references from references
to another entry, "ע"ע X ציון 5") and maps footnote number -> the segment containing that footnote marker.

It is deliberately conservative: anything it can't parse unambiguously (e.g. "ציון הנ"ל", "שם ציון 5",
"ע"ע הנ"ל ציון 5", unknown entry names) is left failed.
"""
import re
from functools import lru_cache
from typing import Optional

import structlog

logger = structlog.get_logger(__name__)

# Index titles (DictionaryNode-based lexicon books) whose footnotes are cited internally by number.
INTERNAL_FOOTNOTE_REF_BOOKS = {"Encyclopedia Talmudit"}

FOOTNOTE_MARKER_RE = re.compile(r'<sup[^>]*class="(?:[^"]+ )?footnote-marker(?: [^"]+)?">\s*(\d+)\s*</sup>')
HTML_TAG_RE = re.compile(r"<[^>]+>")

# the keyword: ציון / ציונים with optional one-letter prefixes (ו ב מ ד ש כ). NOT ה (שער הציון is a book).
KW_RE = re.compile(r'(?:^|(?<=[\s(\[]))(?P<pfx>[ובמדשכ]{0,3})(?P<kw>ציונים|ציוני|ציון)(?![א-ת"\'])')
# heads (text in the span before the keyword) that mean "same entry"
RELATIVE_HEAD_RE = re.compile(r'(?:^|\s)(?:ו|ד|וד|ש|וש|כ|ו?כמש"כ\s+|ו?כד)?(?:לעיל|להלן|למעלה|לקמן)$|^ו?(?:לעיל|להלן|למעלה|לקמן)(?=[\s:,])')
# a head that is only a volume/page address of a previously named entry ("ע"ע X, ⟦כרך ט עמ' שמט, ציון 26⟧")
ADDRESS_HEAD_RE = re.compile(r'^(?:ו?ב?כרך\s+\S+\s*)?(?:,?\s*ו?ב?עמ\'\s+\S+)?[\s,]*$')
# trailing volume/page address after an entry name ("גדול כרך ה' עמ' קלט")
ENTRY_ADDRESS_SUFFIX_RE = re.compile(r'(?:,?\s*כרך\s+\S+)?(?:,?\s*עמ\'\s+\S+)?[\s,:]*$')
SEE_END_RE = re.compile(r'(?:^|[\s(])(?:ו?עי\'|ו?עיין|ו?ראה)\s*$')
# "ועי' ציון 613. ⟦וע"ש ציון 617⟧": ibid of a note of this entry
PREV_NOTE_IBID_CTX_RE = re.compile(r'(?:^|\s)(?:ו?ב?ציון|ו?ב?ציונים)\s+\d+[^.;()]{0,30}[.,;]?\s*(?:ו?ע"ש|ו?עי"ש|ו?שם)?$')
# "עי' לעיל: גדרה, ⟦ושם ציון 24⟧": a chapter of this entry
SAME_ENTRY_CHAPTER_CTX_RE = re.compile(r'(?:^|\s)ו?(?:עי\'\s+)?(?:לעיל|להלן)\s*:[^.;()]*$')
UNKNOWN_ENTRY_NAMES = {'הנ"ל', "שם", "הנזכר", ""}
# heads that refer to a previously mentioned work/entry ("שם", "הנ"ל"): unresolvable here
IBID_HEAD_RE = re.compile(r'(?:^|\s)(?:ו?ב?שם|ו?עי"ש|ו?ע"ש|ו?ב?הנ"ל|ו?ב?ערך הנ"ל|ו?ע"ע הנ"ל|ו?ע\' הנ"ל|ו?ב?ערך|ו?בה"ל|ו?בבה"ל|ו?במ"ב|ו?ב?שעה"צ|ו?ב?שער הציון)$')
ENTRY_MARKER_RE = re.compile(r'(?:^|(?<=[\s(\[;,.]))(?:ו?ע"ע|ו?ב?ע\'|ו?עי\' ערך|ו?עיין ערך|ו?ב?ערך|ו?בערכים)(?:\s+|(?=[,.)]|$))')
# text between an entry marker and the "ציון" reference: entry name, optional disambiguating parenthetical
# ("טרפה (אדם)"), then optionally ", chapter / volume / page" with no sentence break
BETWEEN_RE = re.compile(r'\s*(?P<name>[^,.;:()\[\]]+?)?\s*(?P<par>\([^()]{1,30}\))?\s*(?:[,:][^.;()\[\]]*)?')
ENTRY_NAME_RE = re.compile(r'(?P<entry>[^,.;:()\[\]<>]{1,60}?)\s*$')
NUM_TAIL_RE = re.compile(r'^\s*(?P<first>\d+)(?P<rest>(?:\s*(?:ואילך|ואילך,|,|-|–|־|\s+ו-?|\s+עד\s+)\s*\d*)*)')
REL_TAIL_RE = re.compile(r'^\s*(?P<rel>הבא|הקודם|שלפניו|שלאחריו|שאחריו|הבאים|הקודמים)(?![א-ת])')


def _entry_name_before(text: str) -> Optional[str]:
    """If `text` ends with an entry reference ("ע"ע X", "ע' X", "ערך X"), return X (using the rightmost marker)"""
    for m in reversed(list(ENTRY_MARKER_RE.finditer(text))):
        nm = ENTRY_NAME_RE.fullmatch(text, m.end())
        if nm:
            return nm.group("entry")
    return None


def _cross_entry_context(before: str, allow_sentence_end: bool = False) -> Optional[str]:
    """
    If the clause right before a "ציון N" reference (same sentence, no '.', ';' or parens in between) starts with an
    entry reference ("ע"ע X", "ע' X: chapter, כרך י, ושם"), return the entry name X; otherwise None.
    """
    markers = list(ENTRY_MARKER_RE.finditer(before))
    if not markers:
        return None
    m = markers[-1]
    between = before[m.end():].replace("...", "")  # "וע"ע כל העומד ל... ציון 56"
    if allow_sentence_end:
        between = between.rstrip(" .,;")
    bm = BETWEEN_RE.fullmatch(between)
    if bm is None:
        return None
    # "" for a bare "ע"ע," (= the entry just mentioned with *): unknown entry
    return ((bm.group("name") or "") + (" " + bm.group("par") if bm.group("par") else "")).strip()


def _is_sources_head(head: str) -> bool:
    """a head naming some sources ("ראשונים הנ"ל", "מאירי סוטה שם"), not just "שם"/"הנ"ל" and not an entry reference"""
    if ENTRY_MARKER_RE.search(head):
        return False
    words = [w for w in head.split() if not IBID_HEAD_RE.fullmatch(w)]
    return len(words) > 0


def _choose_occurrence(occurrences: list[int], current_seg: Optional[int], direction: Optional[str]) -> Optional[int]:
    """
    Footnote numbers are (almost always) unique per entry. A few long entries restart numbering; then pick the
    occurrence nearest to the current segment, in the direction given by לעיל/להלן if any.
    """
    if len(occurrences) == 1:
        return occurrences[0]
    if current_seg is None:
        return None
    cands = occurrences
    if direction == "back":
        cands = [o for o in occurrences if o <= current_seg] or occurrences
    elif direction == "forward":
        cands = [o for o in occurrences if o >= current_seg] or occurrences
    return min(cands, key=lambda o: abs(o - current_seg))


def _skeleton(s: str) -> str:
    """drop matres lectionis (ו, י not at word start) to match plene/defective spellings"""
    return "~" + " ".join(w[:1] + re.sub(r"[וי]", "", w[1:]) for w in s.split())


def _normalize_headword(s: str) -> str:
    s = re.sub(r"[\u0591-\u05BD\u05BF-\u05C7]", "", s)  # niqqud / cantillation ("טֻמאת כלים")
    s = s.replace("*", "").replace("-", " ").replace("־", " ")
    return re.sub(r"\s+", " ", s).strip()


class InternalFootnoteRefResolver:

    def __init__(self, lang: str = "he"):
        self._lang = lang
        self._headwords = {}  # lexicon name -> {normalized headword: [headwords]}

    # ------------------------------------------------------------------ public
    @staticmethod
    def applies_to(book_context_ref) -> bool:
        try:
            return book_context_ref is not None and book_context_ref.index.title in INTERNAL_FOOTNOTE_REF_BOOKS
        except Exception:
            return False

    def resolve(self, input_str: str, char_range: tuple[int, int], footnote_range: Optional[tuple[int, int]], book_context_ref):
        """
        :param input_str: full text that was linked (segment text, with footnote html)
        :param char_range: span of the failed raw ref in `input_str`
        :param footnote_range: (start, end) of the footnote (marker + body) containing the span in `input_str`, or None if in main text
        :param book_context_ref: the segment ref being linked
        :return: Ref or None
        """
        start, end = char_range
        # NER occasionally cuts a number short ("ציון 9" for "ציון 90"): extend over trailing digits
        while end < len(input_str) and input_str[end].isdigit():
            end += 1
        span_text = input_str[start:end]
        m = KW_RE.search(span_text)
        if not m:
            return None
        head = span_text[:m.start()].strip()
        pfx = m.group("pfx")
        tail = span_text[m.end():] + input_str[end:end + 40]

        # ---- which footnotes
        current_fn = None
        if footnote_range is not None:
            fm = FOOTNOTE_MARKER_RE.match(input_str, footnote_range[0])
            current_fn = int(fm.group(1)) if fm else None
        span_tail = span_text[m.end():]
        if not span_tail.strip():
            span_tail = input_str[end:end + 20]  # "⟦וראשונים שבציון⟧ 41"
        nums, direction = self._parse_tail(tail, current_fn, span_tail)
        if not nums:
            return None
        if head and RELATIVE_HEAD_RE.search(head):
            direction = "back" if re.search(r"(?:לעיל|למעלה)$", head) else "forward"

        # ---- which entry
        entry_ref = self._entry_ref(book_context_ref)
        if entry_ref is None:
            return None
        ctx_start = footnote_range[0] if footnote_range is not None else max(0, start - 150)
        before = HTML_TAG_RE.sub("", FOOTNOTE_MARKER_RE.sub("", input_str[max(ctx_start, start - 150):start]))
        cross_entry_name = _cross_entry_context(before)  # None: no entry reference in this clause
        entry_name = None
        if "ש" in pfx or (head and RELATIVE_HEAD_RE.search(head)):
            pass  # "<sources> שבציון N" / "<...> לעיל ציון N": this entry
        elif head and "ב" in pfx and _is_sources_head(head):
            pass  # "ראשונים הנ"ל בציון N" / "מאירי סוטה שם ובציון N": sources as cited in note N of this entry
        elif (head and (IBID_HEAD_RE.search(head) or ADDRESS_HEAD_RE.match(head))) or (
            not head and IBID_HEAD_RE.search(before.rstrip())
        ):
            # "ושם ציון N" / "ועי"ש ציון N" / "וע"ש ⟦ציון N⟧": "there" must be resolvable from this clause:
            # right after an entry reference ("ע"ע X, כרך י, ועי"ש ציון 5"), a chapter of this entry
            # ("עי' לעיל: גדרה, ושם ציון 24") or another note of this entry ("ציון 613. וע"ש ציון 617")
            ibid_entry = _cross_entry_context(before, allow_sentence_end=True)
            if ibid_entry is not None:
                entry_name = ibid_entry
            elif not (SAME_ENTRY_CHAPTER_CTX_RE.search(before.rstrip()) or PREV_NOTE_IBID_CTX_RE.search(before.rstrip())):
                return None
        elif head:
            # "ע' X ציון N" / "X ציון N" inside the span
            entry_name = ENTRY_ADDRESS_SUFFIX_RE.sub("", _entry_name_before(head) or head)
            if not self._lookup_entry(book_context_ref, entry_name, nums):
                if cross_entry_name is not None:
                    entry_name = cross_entry_name  # "וע"ע בית המקדש: ⟦מוראו, ציון 370⟧" (chapter name in the span)
                elif "ב" in pfx and not ENTRY_MARKER_RE.search(head):
                    entry_name = None  # "<sources> בציון N": the sources as cited in note N of this entry
        elif SEE_END_RE.search(before) and not re.fullmatch(r"\s*(?:ו?עי\'|ו?ע\'|ו?ראה)?\s*", before):
            pass  # "ע"ע X, ..., ועי' ⟦ציון N⟧": a new "see" pointer, this entry
        elif cross_entry_name is not None:
            entry_name = cross_entry_name  # "ע"ע X ⟦ציון N⟧"
        elif footnote_range is not None and re.fullmatch(r"\s*(?:ו?עי\'|ו?ע\'|ו?ראה)?\s*", before):
            # footnote consisting of just "ציון N" attached to "ע"ע X*" in the main text -> note N of entry X
            body_before = HTML_TAG_RE.sub("", input_str[max(0, footnote_range[0] - 120):footnote_range[0]])
            body_entry = _entry_name_before(body_before.rstrip())
            if body_entry:
                entry_name = body_entry
        if entry_name is not None:
            if entry_name in UNKNOWN_ENTRY_NAMES:
                return None
            entry_ref = self._lookup_entry(book_context_ref, entry_name, nums)
            if entry_ref is None:
                return None
            current_seg = None
        else:
            current_seg = book_context_ref.sections[-1] if book_context_ref.sections else None

        local_map, real_map = self._footnote_map(entry_ref.normal())
        segs = []
        for n in nums:
            if entry_name is None:
                occ = local_map.get(n)
                segs.append(_choose_occurrence(occ, current_seg, direction) if occ else None)
            else:
                segs.append(real_map.get(n))
        if any(seg is None for seg in segs):
            return None
        first, last = min(segs), max(segs)
        return self._make_ref(f"{entry_ref.normal()} {first}" + (f"-{last}" if last != first else ""))

    # ------------------------------------------------------------------ helpers (DB access isolated here)
    @staticmethod
    def _make_ref(tref: str):
        from sefaria.model.text import Ref
        try:
            return Ref(tref)
        except Exception:
            return None

    @staticmethod
    def _footnote_map(entry_tref: str) -> tuple[dict[int, list[int]], dict[int, Optional[int]]]:
        return _footnote_segment_map(entry_tref)

    @staticmethod
    def _parse_tail(tail: str, current_fn: Optional[int], span_tail: str) -> tuple[list[int], Optional[str]]:
        rm = REL_TAIL_RE.match(tail)
        if rm:
            if current_fn is None:
                return [], None
            rel = rm.group("rel")
            if rel in ("הבא", "שלאחריו", "שאחריו", "הבאים"):
                return [current_fn + 1], "forward"
            return [current_fn - 1], "back"
        nm = NUM_TAIL_RE.match(span_tail)
        if not nm:
            return [], None
        # only numbers inside the NER span (plus a number NER cut in half, handled by caller)
        nums = [int(x) for x in re.findall(r"\d+", nm.group(0))]
        return nums, None

    @staticmethod
    def _entry_ref(book_context_ref):
        try:
            node = book_context_ref.index_node
            if node is None or not hasattr(node, "ref"):
                return None
            ref = node.ref()
            if ref.is_segment_level():
                ref = ref.section_ref()
            return ref
        except Exception:
            return None

    def _headword_map(self, book_context_ref) -> dict:
        lexicon_name = getattr(book_context_ref.index_node, "lexiconName", None) or book_context_ref.index.title
        if lexicon_name not in self._headwords:
            from sefaria.model.lexicon import LexiconEntrySet
            hw_map = {}
            for entry in LexiconEntrySet({"parent_lexicon": lexicon_name}, proj={"headword": 1, "parent_lexicon": 1}):
                hw = entry.headword
                keys = {_normalize_headword(hw)}
                base = re.sub(r"\s*\{[^}]*\}\s*", " ", hw)
                base = re.sub(r"\s*\([^)]*\)?\s*$", "", base)
                keys.add(_normalize_headword(base))
                for alt in base.split(";"):
                    keys.add(_normalize_headword(alt))
                for k in keys:
                    if k:
                        hw_map.setdefault(k, []).append(hw)
                        hw_map.setdefault(_skeleton(k), []).append(hw)
            self._headwords[lexicon_name] = hw_map
        return self._headwords[lexicon_name]

    def _lookup_entry(self, book_context_ref, entry_name: str, nums: list[int]):
        from sefaria.model.text import Ref
        hw_map = self._headword_map(book_context_ref)
        name = _normalize_headword(entry_name)
        candidates = hw_map.get(name)
        if not candidates and name[:1] in "וב" and len(name) > 2:
            candidates = hw_map.get(name[1:])
        if not candidates:
            candidates = hw_map.get(_skeleton(name))  # spelling variants: "חצי שיעור" / "חצי שעור"
        if not candidates:
            return None
        index_title = book_context_ref.index.title
        refs = []
        for hw in set(candidates):
            try:
                r = Ref(f"{index_title}, {hw}")
            except Exception:
                continue
            _, real_map = self._footnote_map(r.normal())
            if all(real_map.get(n) for n in nums):
                refs.append(r)
        if len(refs) != 1:
            return None
        return refs[0]


@lru_cache(maxsize=512)
def _footnote_segment_map(entry_tref: str) -> tuple[dict[int, list[int]], dict[int, Optional[int]]]:
    """
    footnote number -> 1-based segment number(s) of that footnote marker, for one dictionary entry.
    See build_footnote_maps()
    """
    from sefaria.model.text import Ref
    try:
        segs = Ref(entry_tref).text("he").text
    except Exception:
        return {}, {}
    if isinstance(segs, str):
        segs = [segs]
    markers = []
    for i, seg in enumerate(segs):
        if isinstance(seg, str):
            markers += [(int(m.group(1)), i + 1) for m in FOOTNOTE_MARKER_RE.finditer(seg)]
    return build_footnote_maps(markers)


def build_footnote_maps(markers: list[tuple[int, int]]) -> tuple[dict[int, list[int]], dict[int, Optional[int]]]:
    """
    :param markers: (marker number, segment number) in text order
    :return: (local_map, real_map)
        local_map: number as cited INSIDE the entry -> segments where that marker occurs (usually one)
        real_map: number as cited by OTHER entries -> segment (None if ambiguous)
    Footnote markers of very long entries are stored modulo 1000 (..., 999, 1000, 1, 2, ...). Inside the entry the
    text cites them with the same (mod 1000) numbers, so a number may occur several times: the caller picks the
    nearest occurrence. Other entries cite the real number ("ע"ע חליצה ציון 1265" = the 265th note after the wrap).
    A few entries restart numbering for other reasons; those numbers are ambiguous for other entries.
    Repeated markers in the same/adjacent segment (the same note cited twice) collapse to the first one.
    """
    local_map, real_map = {}, {}
    thousands = 0
    prev = None
    for raw, seg in markers:
        if prev is not None and raw < prev and (prev % 1000 == 0 or prev % 1000 >= 990):
            thousands += 1
        prev = raw
        occ = local_map.setdefault(raw, [])
        is_new_occurrence = not occ or seg - occ[-1] > 1
        if is_new_occurrence:
            occ.append(seg)
        real = raw if (thousands == 0 or raw % 1000 == 0) else raw + 1000 * thousands
        if real not in real_map:
            real_map[real] = seg
        elif is_new_occurrence and real_map[real] is not None and seg - real_map[real] > 1:
            real_map[real] = None  # numbering restarted (not a mod-1000 wrap): ambiguous
    return local_map, real_map
