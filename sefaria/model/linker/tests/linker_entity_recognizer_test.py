import django

django.setup()
import pytest
from ne_span import RefPartType

from sefaria.model.linker.linker_entity_recognizer import LinkerEntityRecognizer

pytestmark = pytest.mark.needs_linker


def _citation(text: str, citation: str, parts: list[tuple[str, str]], search_from: int = 0) -> dict:
    """
    Build a fake NER server citation entity. Part ranges are relative to the citation text, like the real server.
    """
    start = text.index(citation, search_from)
    raw_parts = []
    part_search_from = 0
    for part_text, label in parts:
        part_start = citation.index(part_text, part_search_from)
        raw_parts.append({"range": [part_start, part_start + len(part_text)], "label": label})
        part_search_from = part_start + len(part_text)
    return {"range": [start, start + len(citation)], "label": "Citation", "parts": raw_parts}


def _dh_part(raw_ref):
    return next(part for part in raw_ref.raw_ref_parts if part.type == RefPartType.DH)


class TestDhContinuation:
    def test_continuation_of_citation_not_at_start_of_doc(self):
        text = 'ועיין עוד בזה בדברי רש"י מגילה כב ב ד"ה לא בעי מטרח צבורא שכתב כן'
        citation = 'רש"י מגילה כב ב ד"ה לא'
        data = {
            "entities": [
                _citation(
                    text,
                    citation,
                    [
                        ('רש"י', "title"),
                        ("מגילה", "title"),
                        ("כב", "number"),
                        ("ב", "number"),
                        ('ד"ה לא', "DH"),
                    ],
                )
            ]
        }
        raw_refs, _ = LinkerEntityRecognizer("he")._parse_recognize_response(text, data)
        dh_part = _dh_part(raw_refs[0])
        # continuation must be the words right after the DH, truncated to max_dh_continuation_len words
        assert dh_part.potential_dh_continuation.text.split() == ["בעי", "מטרח", "צבורא", "שכתב"]
        dh_texts = [dh for dh, _ in dh_part.get_dh_text_to_match("he")]
        assert "לא בעי מטרח צבורא" in dh_texts

    def test_continuation_stops_at_next_citation(self):
        text = 'עיין תוס\' קדושין לח ב ד"ה מה שכתב ועיין רש"י שם'
        data = {
            "entities": [
                _citation(
                    text,
                    'תוס\' קדושין לח ב ד"ה מה',
                    [
                        ("תוס'", "title"),
                        ("קדושין", "title"),
                        ("לח", "number"),
                        ("ב", "number"),
                        ('ד"ה מה', "DH"),
                    ],
                ),
                _citation(
                    text,
                    'רש"י שם',
                    [('רש"י', "title"), ("שם", "ibid")],
                ),
            ]
        }
        raw_refs, _ = LinkerEntityRecognizer("he")._parse_recognize_response(text, data)
        assert _dh_part(raw_refs[0]).potential_dh_continuation.text.split() == ["שכתב", "ועיין"]

    def test_continuation_of_dh_part_that_is_not_last(self):
        text = 'ראה רש"י ד"ה ואם תאמר בעי כב ב שם'
        citation = 'רש"י ד"ה ואם תאמר בעי כב ב'
        data = {
            "entities": [
                _citation(
                    text,
                    citation,
                    [
                        ('רש"י', "title"),
                        ('ד"ה ואם', "DH"),
                        ("כב", "number"),
                        ("ב", "number"),
                    ],
                )
            ]
        }
        raw_refs, _ = LinkerEntityRecognizer("he")._parse_recognize_response(text, data)
        assert _dh_part(raw_refs[0]).potential_dh_continuation.text.split() == ["תאמר", "בעי"]


@pytest.mark.parametrize(
    ("part_text", "expected_dh"),
    [
        ('ד"ה לא', "לא"),
        ('בד"ה הבא', "הבא"),
        ('וד"ה כדי', "כדי"),  # "and DH ..." (second DH of the same commentary)
        ('ובד"ה אמר', "אמר"),
        ('סוד"ה אי', "אי"),  # "end of DH ..." still points at that comment
        ('סד"ה וראיתי', "וראיתי"),
        ("והתירו", "והתירו"),
    ],
)
def test_get_dh_text_to_match_strips_dh_markers(part_text, expected_dh):
    from ne_span import NEDoc

    from sefaria.model.linker.ref_part import RawRefPart

    part = RawRefPart(RefPartType.DH, NEDoc(part_text).subspan(slice(0, len(part_text))))
    assert [dh for dh, _ in part.get_dh_text_to_match("he")] == [expected_dh]
