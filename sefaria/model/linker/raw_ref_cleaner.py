"""
Rule-based cleanup of RawRefs produced by the NER model, applied before resolution.

The citation NER model regularly tags spans that can never be resolved to a Ref:
- generic group nouns that are not works ("ראשונים", "ואחרונים", "בפוסקים", "ברייתא", "ושא\"ר", "שי\"ס")
- punctuation-only spans ("," or "(")
and glues discourse words onto the front of real citations
("בד' הרמב\"ם מזוזה פ\"ה ה\"א" = "in the words of Rambam ...", "דעה א בס' המנהיג ...").

Unresolvable spans are not only noise in the failure output: every failed RawRef also resets the resolver's
ibid history, so a noise span sitting between a citation and a following "שם" breaks that "שם".

This module
1. drops RawRefs that consist only of generic nouns (optionally followed by pointer words like הנ"ל / דלהלן / שם),
   or of punctuation only;
2. strips leading generic nouns / discourse words from RawRefs that contain real content after them.

The rules are deliberately conservative: a word is only treated as noise if it is in an explicit list
and can never be a book title on its own (no NonUniqueTerm resolves a bare "ראשונים" to a text).
Currently only Hebrew rules exist.
"""

import re

from ne_span import RefPartType

from sefaria.model.linker.ref_part import RangedRawRefParts, RawRef, RawRefPart

# letters that can be glued in front of a Hebrew word (ו ה ב ל מ ש כ ד)
_HE_PREFIX = r"(?:[וש]?(?:[בלמכ]?ה?|ד))"

# Generic nouns referring to groups of authorities / unnamed sources. Never a citation on their own.
_HE_GENERIC_NOUNS = [
    "ראשונים",
    "אחרונים",
    "פוסקים",
    "גאונים",
    "מפרשים",
    "תנאים",
    "אמוראים",
    "ברייתא",
    "ברייתות",
    "התלמודים",
    "סידורים",
    'כת"י',
    'כתה"י',
    "כתבי יד",
    'שא"ר',  # ושאר ראשונים
    'ש"נ',  # שם נסמן
]
# Whole tokens (no extra prefixes allowed) that are abbreviations of clauses, not citations
_HE_CLAUSE_WORDS = [
    'שי"ס',  # שיש סוברים
    'שי"ח',  # שיש חולקים
    'שי"מ',  # שיש מפרשים
    'שי"א',  # שיש אומרים
    "שהתורה",
    "שהמשנה",
    "שהירושלמי",
    "שהבבלי",
    "שהגמ'",
    "שהברייתא",
]
# words that only point at other places ("the above", "below", "there"); dropped only together with a generic noun
_HE_POINTER_WORDS = [
    'הנ"ל',
    "דלהלן",
    "דלעיל",
    "שלהלן",
    "שלעיל",
    "להלן",
    "לעיל",
    "שם",
    "הנזכרים",
    "הנזכר",
    "אחרים",
    "נוספים",
]
# discourse words glued in front of a citation: "בד' הרמב"ם" (= in the words of), "דעה א' ברי"ף" (= opinion 1: Rif)
# NOTE: "דברי", "דעת", "שיטת" are deliberately excluded: they start real titles (דברי חיים, דעת זקנים, שיטת הקדמונים)
_HE_LEAD_WORDS_RE = r"(?:ו?[בלמ]ד'|ו?[בל]?דעה(?: (?:[א-ה]'?|ראשונה|שניה|שלישית))?)"
_HE_OPINION_NUM_RE = r"^(?:[א-ה]'?|ראשונה|שניה|שלישית)$"  # "א" in "דעה א" when the NER splits it into its own NUMBERED part

_he_generic_re = re.compile(rf"^{_HE_PREFIX}(?:{'|'.join(map(re.escape, _HE_GENERIC_NOUNS))})$")
_he_clause_re = re.compile(rf"^ו?(?:{'|'.join(map(re.escape, _HE_CLAUSE_WORDS))})$")
_he_pointer_re = re.compile(rf"^ו?(?:{'|'.join(map(re.escape, _HE_POINTER_WORDS))})[,.;:]?$")
_he_lead_word_re = re.compile(rf"^{_HE_LEAD_WORDS_RE}$")
# a leading noise word at the start of a multi-word part, e.g. "בד' הרמב"ם" or "ראשונים שבציון"
_he_part_prefix_re = re.compile(
    rf"^(?:{_HE_LEAD_WORDS_RE}|{_HE_PREFIX}(?:{'|'.join(map(re.escape, _HE_GENERIC_NOUNS))}))\s+(?=[^\sד])"
)
_he_opinion_num_re = re.compile(_HE_OPINION_NUM_RE)
# generic nouns that, followed by "שם" (ibid), still denote a citable place: "ברייתא שם" = the baraita at the same place
_he_ibid_keeps_re = re.compile(rf"^{_HE_PREFIX}(?:ברייתא|ברייתות)$")
# "בכת"י מינכן" (in the Munich manuscript): a manuscript mention, never a citation, whatever follows
_he_manuscript_re = re.compile(rf"^{_HE_PREFIX}(?:כת\"י|כתה\"י|כתבי יד)(?:\s|$)")
_has_letter_or_digit_re = re.compile(r"[\w]")
# address words the NER often labels NAMED: "סוס\"י" (end of siman), "סו\"ס", "סוס\"ק", "סי'", "עמ'"
_he_address_word_re = re.compile(r"^ו?(?:סוס\"י|סו\"ס|סוס\"ק|סי'|סימן|עמ')$")
_he_address_with_num_re = re.compile(r"^ו?(?:סוס\"י|סו\"ס|סוס\"ק|סי'|סימן|עמ')\s+[א-ת\"'0-9]{1,6}$")


def _strip_punct(s: str) -> str:
    return s.strip().strip(",.;:()[]")


def _is_noise_word(word: str) -> bool:
    word = _strip_punct(word)
    return bool(_he_generic_re.match(word) or _he_clause_re.match(word) or _he_lead_word_re.match(word))


def _is_pointer_word(word: str) -> bool:
    return bool(_he_pointer_re.match(_strip_punct(word)))


def _is_noise_part(part: RawRefPart) -> bool:
    """A part made only of noise words (or a NUMBERED-labeled lead word such as "בד'")"""
    if _he_lead_word_re.match(_strip_punct(part.text)):
        return True
    words = part.text.split()
    return len(words) > 0 and all(_is_noise_word(w) for w in words)


def _is_droppable_tail_part(part: RawRefPart) -> bool:
    if part.type in {RefPartType.IBID, RefPartType.RELATIVE}:
        return True
    words = part.text.split()
    return len(words) > 0 and all(_is_noise_word(w) or _is_pointer_word(w) for w in words)


class HebrewRawRefCleaner:
    def clean(self, raw_refs: list[RawRef]) -> list[RawRef]:
        cleaned = []
        for raw_ref in raw_refs:
            new_raw_ref = self.clean_one(raw_ref)
            if new_raw_ref is not None:
                cleaned.append(new_raw_ref)
        return cleaned

    def clean_one(self, raw_ref: RawRef) -> RawRef | None:
        """
        @return: cleaned RawRef, the original RawRef if nothing to clean, or None if the RawRef should be dropped
        """
        parts = raw_ref.raw_ref_parts
        if not _has_letter_or_digit_re.search(raw_ref.text):
            return None  # punctuation-only span
        if len(parts) == 0:
            return raw_ref
        if self._is_generic_only(raw_ref) or _he_manuscript_re.match(raw_ref.text.strip()):
            return None
        raw_ref = self._strip_leading_noise(raw_ref)
        if raw_ref is None:
            return None
        return self._relabel_address_parts(raw_ref)

    @staticmethod
    def _relabel_address_parts(raw_ref: RawRef) -> RawRef:
        """
        NAMED "סוס\"י" + NUMBERED "יב" -> NUMBERED "סוס\"י יב"; NAMED "סי' מג" -> NUMBERED "סי' מג".
        Address parsing (AddressType) already understands these forms when they are NUMBERED.
        """
        parts = raw_ref.raw_ref_parts
        new_parts, changed, i = [], False, 0
        while i < len(parts):
            part = parts[i]
            if type(part) is RawRefPart and part.type == RefPartType.NAMED:
                text = part.text.strip()
                nxt = parts[i + 1] if i + 1 < len(parts) else None
                if (
                    _he_address_word_re.match(text)
                    and type(nxt) is RawRefPart
                    and nxt.type == RefPartType.NUMBERED
                    and part.span.doc is nxt.span.doc
                    and not raw_ref.text[part.span.range[1] : nxt.span.range[0]].strip()
                ):
                    start, _ = part.span.range
                    _, end = nxt.span.range
                    new_parts.append(RawRefPart(RefPartType.NUMBERED, part.span.doc.subspan(slice(start, end))))
                    changed, i = True, i + 2
                    continue
                if _he_address_with_num_re.match(text):
                    new_parts.append(RawRefPart(RefPartType.NUMBERED, part.span))
                    changed, i = True, i + 1
                    continue
            new_parts.append(part)
            i += 1
        if not changed:
            return raw_ref
        return RawRef(raw_ref.span, raw_ref.lang, new_parts)

    @staticmethod
    def _is_generic_only(raw_ref: RawRef) -> bool:
        parts = raw_ref.raw_ref_parts
        if any(type(p) is not RawRefPart for p in parts):
            return False
        first = parts[0]
        if first.type not in {RefPartType.NAMED, RefPartType.NUMBERED}:
            return False
        first_words = first.text.split()
        if not (
            _is_noise_part(first)
            or (_is_noise_word(first_words[0]) and all(_is_noise_word(w) or _is_pointer_word(w) for w in first_words))
        ):
            return False
        if (
            len(parts) == 2
            and _strip_punct(first.text).endswith("דעה")
            and _he_opinion_num_re.match(_strip_punct(parts[1].text))
        ):
            return True  # "דעה" + "א"
        if _he_lead_word_re.match(_strip_punct(first.text)) and len(parts) > 1:
            # "בד' שם" etc. is handled by stripping, not dropping
            return False
        if _he_ibid_keeps_re.match(_strip_punct(first.text)) and any(
            p.type == RefPartType.IBID or _strip_punct(p.text) in {"שם", "ושם"} for p in parts[1:]
        ):
            return False
        return all(_is_droppable_tail_part(p) for p in parts[1:])

    def _strip_leading_noise(self, raw_ref: RawRef) -> RawRef:
        parts = raw_ref.raw_ref_parts
        # 1) drop whole leading parts that are noise
        istart = 0
        while (
            istart < len(parts) - 1
            and type(parts[istart]) is RawRefPart
            and parts[istart].type in {RefPartType.NAMED, RefPartType.NUMBERED}
            and _is_noise_part(parts[istart])
        ):
            if (
                _strip_punct(parts[istart].text).endswith("דעה")
                and istart + 2 < len(parts)
                and parts[istart + 1].type == RefPartType.NUMBERED
                and _he_opinion_num_re.match(_strip_punct(parts[istart + 1].text))
            ):
                istart += 1  # "דעה" + "א" split into two parts
            istart += 1
        new_parts = list(parts[istart:])
        # 2) strip a leading noise word from the (new) first part when the part has more words after it
        first = new_parts[0]
        if type(first) is RawRefPart and first.type == RefPartType.NAMED:
            m = _he_part_prefix_re.match(first.text)
            if m:
                start, end = first.span.range
                new_parts[0] = first.clone(span=first.span.doc.subspan(slice(start + m.end(), end)))
        if new_parts[0] is parts[0] and istart == 0:
            return raw_ref
        if istart > 0 and not self._only_punct_between(raw_ref, parts[istart - 1], new_parts[0]):
            # NER left words between the noise and the next part unlabeled ("בד' [פהמ"ש] שם"); stripping would
            # leave a bare "שם" pointing at the wrong book
            return raw_ref
        if not any(p.type in {RefPartType.NAMED, RefPartType.IBID, RefPartType.DH} for p in new_parts):
            return None  # "ברייתא ב": nothing citable left
        new_raw_ref = self._make_raw_ref_from_parts(raw_ref, new_parts)
        stripped_words = " ".join(p.text for p in parts[:istart]).split()
        if first is not new_parts[0]:
            stripped_words += first.text.split()[:1]
        if not any(p.type == RefPartType.NAMED for p in new_parts) and any(
            _he_ibid_keeps_re.match(_strip_punct(w)) for w in stripped_words
        ):
            # "ברייתא שם": the "שם" points at a Talmudic/Midrashic source, never at a verse. Let the linker reject
            # a Tanakh resolution (see `reject_impossible_resolutions`)
            new_raw_ref.cleaner_requires_non_tanakh = True
        return new_raw_ref

    @staticmethod
    def _only_punct_between(raw_ref: RawRef, a: RawRefPart, b: RawRefPart) -> bool:
        _, a_end = a.span.range
        b_start, _ = b.span.range
        between = raw_ref.text[a_end:b_start]
        return not _has_letter_or_digit_re.search(between)

    @staticmethod
    def _make_raw_ref_from_parts(raw_ref: RawRef, new_parts: list[RawRefPart]) -> RawRef:
        """
        Build a RawRef whose span runs from the start of new_parts[0] to the end of new_parts[-1].
        Part spans are relative to the RawRef's span, so they are realigned to the new span.
        """
        new_start, _ = new_parts[0].span.range
        _, new_end = new_parts[-1].span.range
        raw_start, _ = raw_ref.span.range
        new_span = raw_ref.span.doc.subspan(slice(raw_start + new_start, raw_start + new_end))
        realigned = [_realign_part(p, raw_ref.span, new_span) for p in new_parts]
        return RawRef(new_span, raw_ref.lang, realigned)


def _realign_part(part: RawRefPart, old_span, new_span) -> RawRefPart:
    if isinstance(part, RangedRawRefParts):
        sections = [_realign_part(p, old_span, new_span) for p in part.sections]
        to_sections = [_realign_part(p, old_span, new_span) for p in part.toSections]
        return RangedRawRefParts(sections, to_sections)
    return part.realign_to_new_raw_ref(old_span, new_span)


_CLEANERS = {"he": HebrewRawRefCleaner()}


def reject_impossible_resolutions(resolved_refs: list) -> list:
    """
    Turn resolutions that contradict what the cleaner stripped into failures, e.g. "ברייתא שם" resolved via ibid to a
    Tanakh verse (a baraita is never in Tanakh).
    """
    from sefaria.model.linker.ref_resolver import AmbiguousResolvedRef, ResolvedRef

    def is_tanakh(resolved) -> bool:
        return resolved.ref is not None and resolved.ref.index.get_primary_category() == "Tanakh"

    out = []
    for resolved in resolved_refs:
        if getattr(resolved.raw_entity, "cleaner_requires_non_tanakh", False):
            if isinstance(resolved, AmbiguousResolvedRef):
                kept = [r for r in resolved.resolved_raw_refs if not is_tanakh(r)]
                if len(kept) == 0:
                    resolved = ResolvedRef(resolved.raw_entity, [], None)
                elif len(kept) == 1:
                    resolved = kept[0]
                elif len(kept) < len(resolved.resolved_raw_refs):
                    resolved = AmbiguousResolvedRef(kept)
            elif is_tanakh(resolved):
                resolved = ResolvedRef(resolved.raw_entity, [], None, context_ref=resolved.context_ref)
        out.append(resolved)
    return out


def clean_raw_refs(raw_refs: list[RawRef], lang: str) -> list[RawRef]:
    cleaner = _CLEANERS.get(lang)
    if cleaner is None:
        return raw_refs
    return cleaner.clean(raw_refs)
