"""
`ResolvedRef.pretty_span` widens a citation's span to cover the dibur hamatchil (DH) words it matched. Those DH spans
have to move with the raw ref whenever the linker maps its output onto a different doc (normalized text back to the
original input, or a footnote back into its segment). Otherwise the pretty span stretches over unrelated text, e.g.
from a footnote back into the main text, and the inline link breaks the footnote's markup.
"""

from ne_span import NamedEntityType, NEDoc

from sefaria.model.linker.linker import LinkedDoc
from sefaria.model.linker.ref_part import RawNamedEntity
from sefaria.model.linker.ref_resolver import ResolvedRef

CITATION = 'רש"י כריתות כב ב ד"ה ור\''
FOOTNOTE = "רש\"י כריתות כב ב ד\"ה ור' עקיבא, ועי' עוד שם."
SEGMENT = f'טקסט ארוך בגוף הערך שאינו חלק מהציון<sup class="footnote-marker">1</sup><i class="footnote">{FOOTNOTE}</i>.'
OFFSET = SEGMENT.index(FOOTNOTE)


def _resolved_ref_in_footnote(dh_range: tuple[int, int]) -> ResolvedRef:
    """A ResolvedRef as the linker leaves it after linking FOOTNOTE on its own, before alignment to SEGMENT."""
    footnote_doc = NEDoc(FOOTNOTE)
    resolved = ResolvedRef.__new__(ResolvedRef)
    resolved._raw_entity = RawNamedEntity(footnote_doc.subspan(slice(0, len(CITATION))), NamedEntityType.CITATION)
    resolved._matched_dh_map = {"dh-part": footnote_doc.subspan(slice(*dh_range))}
    return resolved


DH_WORDS = (len(CITATION) - 1, len(CITATION) + len(" עקיבא"))  # "' עקיבא"


def test_footnote_alignment_moves_dh_span_with_raw_ref():
    resolved = _resolved_ref_in_footnote(DH_WORDS)
    assert resolved.pretty_text == 'רש"י כריתות כב ב ד"ה ור\' עקיבא'

    LinkedDoc(FOOTNOTE, [resolved], [], []).align_to_new_doc(NEDoc(SEGMENT), OFFSET)

    assert resolved.raw_entity.span.range == (OFFSET, OFFSET + len(CITATION))
    assert resolved.pretty_span.range == (OFFSET, OFFSET + len(CITATION) + len(" עקיבא"))
    assert resolved.pretty_text == 'רש"י כריתות כב ב ד"ה ור\' עקיבא'


def test_dh_span_left_in_another_doc_is_ignored():
    resolved = _resolved_ref_in_footnote(DH_WORDS)
    # Only the raw ref moves, as before the fix: the DH span's offsets are still relative to the footnote alone.
    resolved.raw_entity.align_to_new_doc(NEDoc(SEGMENT), OFFSET)

    assert resolved.pretty_text == CITATION
    assert '<i class="footnote">' not in resolved.pretty_text


def test_empty_dh_span_is_ignored():
    resolved = _resolved_ref_in_footnote((3, 3))
    LinkedDoc(FOOTNOTE, [resolved], [], []).align_to_new_doc(NEDoc(SEGMENT), OFFSET)

    assert resolved.pretty_span.range == (OFFSET, OFFSET + len(CITATION))


def test_align_twice_with_shared_dh_map_moves_spans_once():
    # Clones of a ResolvedRef share `_matched_dh_map`, so the same span can be reached through more than one ref.
    resolved = _resolved_ref_in_footnote(DH_WORDS)
    clone = _resolved_ref_in_footnote(DH_WORDS)
    clone._matched_dh_map = resolved._matched_dh_map

    LinkedDoc(FOOTNOTE, [resolved, clone], [], []).align_to_new_doc(NEDoc(SEGMENT), OFFSET)

    assert resolved.pretty_text == 'רש"י כריתות כב ב ד"ה ור\' עקיבא'


def test_dh_continuation_starts_after_citation_not_at_its_length():
    # A citation that isn't at the start of its doc. Part spans are relative to the citation's own text.
    from ne_span import NESpan

    from sefaria.model.linker.linker_entity_recognizer import LinkerEntityRecognizer

    prefix = "כמבואר "
    text = f"{prefix}{CITATION} עקיבא ועוד"
    doc = NEDoc(text)
    citation = RawNamedEntity(doc.subspan(slice(len(prefix), len(prefix) + len(CITATION))), NamedEntityType.CITATION)
    citation_doc = NEDoc(CITATION)
    dh_part = NESpan(citation_doc, CITATION.index("ור'"), len(CITATION), "דבור המתחיל")

    cont = LinkerEntityRecognizer._get_dh_continuation(0, 0, [citation], [dh_part], citation.span, dh_part)

    assert cont.get_range_relative_to_doc()[0] == len(prefix) + len(CITATION)
    assert cont.text == " עקיבא ועוד"


def test_trailing_punctuation_after_dh_words_is_trimmed():
    resolved = _resolved_ref_in_footnote((len(CITATION) - 1, len(CITATION) + len(" עקיבא,")))

    assert resolved.pretty_text == 'רש"י כריתות כב ב ד"ה ור\' עקיבא'
