import django

django.setup()
import pytest
from ne_span import NEDoc, RefPartType

from sefaria.model.linker.ref_part import RawRefPart
from sefaria.model.linker.ref_resolver import RefResolver, ResolutionThoroughness
from sefaria.model.text import Ref, library

from .linker_test_utils import create_raw_ref_data

pytestmark = pytest.mark.needs_linker


@pytest.mark.parametrize(
    ("part_text", "expected"),
    [
        ["ו", False],  # 6
        ["ו'", False],  # 6
        ['וה"ד', True],  # "and halakha 4"
        ["וד", True],  # "and 4" (a canonical numeral never starts with vav, except 6 itself)
        ["ולב", True],
        ['ט"ו', False],
        ["לב", False],
    ],
)
def test_is_conjunction_numbered_part(part_text, expected):
    part = RawRefPart(RefPartType.NUMBERED, NEDoc(part_text).subspan(slice(0, len(part_text))))
    assert RefResolver._is_conjunction_numbered_part(part, "he") == expected


def test_named_part_is_never_conjunction():
    part = RawRefPart(RefPartType.NAMED, NEDoc("ויקרא").subspan(slice(0, 5)))
    assert not RefResolver._is_conjunction_numbered_part(part, "he")


@pytest.mark.parametrize(
    ("parts", "expected_tref"),
    [
        # trailing sections joined by vav ("and halakha 4") must not make the whole citation fail
        [['@רמב"ם', "@הלכות שבת", '#פ"ח', '#ה"ב', '#וה"ד'], "Mishneh Torah, Sabbath 8:2"],
        [["@בראשית", "#א", "#ב", "#וד"], "Genesis 1:2"],
    ],
)
def test_resolve_raw_ref_with_trailing_conjunction_sections(parts, expected_tref):
    raw_ref, context_ref, lang, _ = create_raw_ref_data(parts)
    ref_resolver = library.get_linker(lang)._ref_resolver
    resolved = ref_resolver.bulk_resolve([raw_ref], context_ref, thoroughness=ResolutionThoroughness.HIGH)[0]
    assert not resolved.is_ambiguous
    assert resolved.ref == Ref(expected_tref)
    # the resolved citation no longer covers the trailing "and ..." section
    assert resolved.raw_entity.text == " ".join(part[1:] for part in parts[:-1])


def test_trailing_conjunction_not_truncated_when_full_citation_resolves():
    raw_ref, context_ref, lang, _ = create_raw_ref_data(["@בראשית", "#א", "#ו"])
    ref_resolver = library.get_linker(lang)._ref_resolver
    resolved = ref_resolver.bulk_resolve([raw_ref], context_ref, thoroughness=ResolutionThoroughness.HIGH)[0]
    assert resolved.ref == Ref("Genesis 1:6")
