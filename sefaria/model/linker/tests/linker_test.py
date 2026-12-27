from contextlib import contextmanager
from copy import deepcopy

import pytest

from sefaria.helper.linker.disambiguator import (
    AmbiguousResolutionPayload,
    AmbiguousResolutionResult,
    NonSegmentResolutionPayload,
    NonSegmentResolutionResult,
)
from sefaria.helper.linker.tasks import (
    _apply_ambiguous_resolution,
    _apply_non_segment_resolution,
    _extract_debug_spans,
    _linked_trefs_from_mutc_spans,
    _merge_deleted_spans,
)
from sefaria.helper.linker_resource_panel_admin import _span_matches, parse_linker_citation
from sefaria.model import schema
from sefaria.model.link import Link
from sefaria.model.linker.linker import LinkedDoc
from sefaria.model.linker.linker_entity_recognizer import LinkerEntityRecognizer
from sefaria.model.linker.ref_part import RangedRawRefParts, SectionContext, TermContext
from sefaria.model.linker.ref_resolver import IbidHistory, RefResolver, ResolvedRef
from sefaria.model.linker.referenceable_book_node import DiburHamatchilNodeSet, NumberedReferenceableBookNode
from sefaria.model.marked_up_text_chunk import LinkerOutput, MarkedUpTextChunk, MUTCSpanType
from sefaria.settings import ENABLE_LINKER
from sefaria.system.exceptions import IndexSchemaError, InputError

from .linker_test_utils import *

pytestmark = pytest.mark.needs_linker


def _seed_non_unique_terms(term_defs):
    created_terms = []
    for term_def in term_defs:
        slug = term_def["slug"]
        existing = schema.NonUniqueTerm().load({"slug": slug})
        if existing:
            continue
        term = schema.NonUniqueTerm(term_def)
        term.save()
        created_terms.append(term)
    return created_terms


def _cleanup_non_unique_terms(terms):
    for term in terms:
        term.delete()
        schema.NonUniqueTerm._init_cache.pop(term.slug, None)


if not ENABLE_LINKER:
    pytest.skip("Linker not enabled", allow_module_level=True)


def test_referenceable_child():
    from sefaria.model.schema import AddressAmud

    i = library.get_index("Rashi on Berakhot")
    assert i.nodes.depth == 3
    ref_node = NumberedReferenceableBookNode(i.nodes)
    children = ref_node.get_children(Ref("Rashi on Berakhot 2a"))
    child = next(
        (
            child
            for child in children
            if child.__class__ == NumberedReferenceableBookNode and child._address_class.__class__ == AddressAmud
        ),
        None,
    )
    assert child is not None

    # one more level
    child = child.get_children(Ref("Rashi on Berakhot 2a"))[0]
    assert child.__class__ == DiburHamatchilNodeSet
    assert child.query == {"container_refs": "Rashi on Berakhot 2a"}


def test_resolved_raw_ref_clone():
    index = library.get_index("Berakhot")
    raw_ref, context_ref, lang, _ = create_raw_ref_data(["@בבלי", "@ברכות", "#דף ב"])
    rrr = ResolvedRef(raw_ref, [], [index.nodes], Ref("Berakhot"))
    rrr_clone = rrr.clone(ref=Ref("Genesis"))
    assert rrr_clone.ref == Ref("Genesis")


def test_debug_pruning_keeps_disqualified_reason():
    raw_ref, context_ref, lang, _ = create_raw_ref_data(["#13"], context_tref="Zevachim 55b:3", lang="en")
    linker = library.get_linker(lang)
    ref_resolver = linker._ref_resolver
    ref_resolver.set_thoroughness(ResolutionThoroughness.HIGH)
    resolved = ref_resolver.resolve_raw_ref(context_ref, raw_ref, keep_disqualified=True)
    resolved_refs = resolved.resolved_raw_refs if resolved and resolved.is_ambiguous else [resolved]
    assert any(rr and rr.disqualification_reason for rr in resolved_refs)


def test_parse_linker_citation_response_shape():
    response = parse_linker_citation(
        {
            "parts": [
                {"text": "Job", "type": "NAMED"},
                {"text": "III", "type": "NUMBERED"},
                {"text": "5", "type": "NUMBERED"},
            ],
            "lang": "en",
        }
    )
    assert response["ok"] is True
    assert response["input"]["parts"][0]["type"] == "NAMED"
    assert any(parsing["ref"] == "Job 3:5" and parsing["valid"] for parsing in response["parsings"])


def test_parse_linker_citation_ranged_ref():
    # A ranged citation arrives from the frontend already flattened into NUMBERED sections,
    # a RANGE_SYMBOL, and NUMBERED toSections; RawRef._group_ranged_parts regroups it server-side.
    response = parse_linker_citation(
        {
            "parts": [
                {"text": "Genesis", "type": "NAMED"},
                {"text": "1", "type": "NUMBERED"},
                {"text": "1", "type": "NUMBERED"},
                {"text": "-", "type": "RANGE_SYMBOL"},
                {"text": "1", "type": "NUMBERED"},
                {"text": "2", "type": "NUMBERED"},
            ],
            "lang": "en",
        }
    )
    assert response["ok"] is True
    assert any(parsing["ref"] == "Genesis 1:1-2" and parsing["valid"] for parsing in response["parsings"])


def test_parse_linker_citation_missing_parts_raises_input_error():
    with pytest.raises(InputError):
        parse_linker_citation({"lang": "en"})


def test_deleted_spans_are_not_counted_as_added_links():
    new_spans = [
        {"charRange": [0, 8], "text": 'אבות פ"ג', "type": "citation", "ref": "Pirkei Avot 3"},
        {"charRange": [20, 28], "text": "סוטה יד", "type": "citation", "ref": "Sotah 14a"},
    ]
    existing_spans = [
        {"charRange": [0, 8], "text": 'אבות פ"ג', "type": "citation", "ref": "Pirkei Avot 3", "deleted": True},
    ]
    merged_spans = _merge_deleted_spans(new_spans, existing_spans)

    assert any(span.get("deleted") and span.get("ref") == "Pirkei Avot 3" for span in merged_spans)
    assert _linked_trefs_from_mutc_spans(merged_spans) == ["Sotah 14a"]


def test_merge_deleted_spans_dedupes_repeated_deleted_spans():
    # The same deleted citation can appear in more than one source (MUTC + LinkerOutput). It must
    # not accumulate duplicate entries when merged.
    new_spans = [
        {"charRange": [20, 28], "text": "סוטה יד", "type": "citation", "ref": "Sotah 14a"},
    ]
    deleted_span = {
        "charRange": [0, 8],
        "text": 'אבות פ"ג',
        "type": "citation",
        "ref": "Pirkei Avot 3",
        "deleted": True,
    }
    existing_spans = [deleted_span, dict(deleted_span)]  # duplicated across sources
    merged_spans = _merge_deleted_spans(new_spans, existing_spans)

    deleted = [span for span in merged_spans if span.get("deleted") and span.get("ref") == "Pirkei Avot 3"]
    assert len(deleted) == 1
    assert _linked_trefs_from_mutc_spans(merged_spans) == ["Sotah 14a"]


def test_merge_deleted_spans_blocks_resolved_ref_for_deleted_citation_occurrence():
    new_spans = [
        {"charRange": [0, 8], "text": 'אבות פ"ג', "type": "citation", "ref": "Pirkei Avot 3:1"},
        {"charRange": [20, 28], "text": "סוטה יד", "type": "citation", "ref": "Sotah 14a"},
    ]
    existing_spans = [
        {"charRange": [0, 8], "text": 'אבות פ"ג', "type": "citation", "ref": "Pirkei Avot 3", "deleted": True},
    ]
    merged_spans = _merge_deleted_spans(new_spans, existing_spans)

    assert any(span.get("deleted") and span.get("ref") == "Pirkei Avot 3" for span in merged_spans)
    assert not any(span.get("ref") == "Pirkei Avot 3:1" for span in merged_spans)
    assert _linked_trefs_from_mutc_spans(merged_spans) == ["Sotah 14a"]


@contextmanager
def _seeded_linker_output_spans(query: dict, spans: list[dict]):
    """
    Temporarily point a LinkerOutput's spans at `spans` for a test, restoring whatever was
    there before (or deleting the doc, if none existed) on exit. `query` may target a ref that
    already has real linker debug data in the DB, so this must not clobber it.
    """
    existing = LinkerOutput().load(query)
    original_spans = deepcopy(existing.spans) if existing else None
    obj = existing if existing else LinkerOutput({**query, "spans": spans})
    obj.spans = spans
    obj.save()
    try:
        yield
    finally:
        if original_spans is not None:
            obj.spans = original_spans
            obj.save()
        else:
            obj.delete()


def test_apply_non_segment_resolution_skips_deleted_citation():
    # run_disambiguator's synchronous path (_apply_non_segment_resolution) must not resurrect
    # a citation an admin already marked deleted, matching the async cauldron path's behavior.
    query = {"ref": "Genesis 1:1", "versionTitle": "Tanakh: The Holy Scriptures, published by JPS", "language": "en"}
    resolved_ref = "Genesis 1:2"
    deleted_span = {
        "charRange": [0, 1],
        "text": "x",
        "type": MUTCSpanType.CITATION.value,
        "ref": resolved_ref,
        "deleted": True,
        "ambiguous": False,
        "failed": False,
    }

    with _seeded_linker_output_spans(query, [deleted_span]):
        payload = NonSegmentResolutionPayload(
            **query,
            charRange=[0, 1],
            text="x",
            resolved_non_segment_ref=resolved_ref,
        )
        result = NonSegmentResolutionResult(resolved_ref=resolved_ref, method="test")

        _apply_non_segment_resolution(payload, result)

        assert MarkedUpTextChunk().load(query) is None
        assert Link().load({"refs": {"$all": [query["ref"], resolved_ref]}}) is None


def test_apply_ambiguous_resolution_skips_deleted_citation():
    query = {"ref": "Genesis 1:1", "versionTitle": "Tanakh: The Holy Scriptures, published by JPS", "language": "en"}
    resolved_ref = "Genesis 1:2"
    deleted_span = {
        "charRange": [0, 1],
        "text": "x",
        "type": MUTCSpanType.CITATION.value,
        "ref": resolved_ref,
        "deleted": True,
        "ambiguous": False,
        "failed": False,
    }

    with _seeded_linker_output_spans(query, [deleted_span]):
        payload = AmbiguousResolutionPayload(
            **query,
            charRange=[0, 1],
            text="x",
            ambiguous_refs=["Genesis 1:2", "Genesis 1:3"],
        )
        result = AmbiguousResolutionResult(resolved_ref=resolved_ref, method="test")

        _apply_ambiguous_resolution(payload, result)

        assert MarkedUpTextChunk().load(query) is None
        assert Link().load({"refs": {"$all": [query["ref"], resolved_ref]}}) is None


def test_linker_admin_delete_span_matches_disambiguated_ref_alias():
    payload = {
        "charRange": [0, 8],
        "text": 'אבות פ"ג',
        "targetRefs": {"Pirkei Avot 3"},
    }
    span = {
        "charRange": [0, 8],
        "text": 'אבות פ"ג',
        "type": "citation",
        "ref": "Pirkei Avot 3:1",
        "llm_resolved_ref_non_segment": "Pirkei Avot 3",
    }

    assert _span_matches(span, payload)


crrd = create_raw_ref_data


def test_multiple_ambiguities():
    """
    Exercise ambiguity resolution while simulating sequential ibid-history updates
    using bulk_resolve (which updates history between items).
    """
    linker = library.get_linker("en")
    ref_resolver = linker._ref_resolver

    # Seed two different last matches to make the ambiguity meaningful
    ref_resolver._ibid_history._set_last_match(Ref("Genesis 41:15"))
    ref_resolver._ibid_history._set_last_match(Ref("Psalms 105:18"))

    # create_raw_ref_data(...) usually returns (raw_ref, context, lang, ...)
    r1 = create_raw_ref_data(["&ibid."], lang="en")
    r2 = create_raw_ref_data(["&ibid.", "#v. 39"], lang="en")

    raw_refs = [r1[0], r2[0]]

    resolved = ref_resolver.bulk_resolve(
        raw_refs,
        book_context_ref=None,
        reset_ibids=False,
    )

    m0 = resolved[0]
    m1 = resolved[1]

    # Expectations: both ambiguous between the two seeded books
    assert m0.is_ambiguous
    assert m1.is_ambiguous
    assert {ref.ref for ref in m0.resolved_raw_refs} == {Ref("Psalms 105:18"), Ref("Genesis 41:15")}
    assert {ref.ref for ref in m1.resolved_raw_refs} == {Ref("Psalms 105:39"), Ref("Genesis 41:39")}


@pytest.mark.parametrize(
    ("resolver_data", "expected_trefs"),
    [
        # Numbered JAs
        [
            crrd(["@ירושלמי", "@ברכות", "#יג ע״א"]),
            ("Jerusalem Talmud Berakhot 9:1:11-19", "Jerusalem Talmud Berakhot 2:1:14-19"),
        ],  # ambig venice or vilna yerushalmi daf
        [crrd(["@ירושלמי", "@ברכות", "#יג ע״ג"]), ("Jerusalem Talmud Berakhot 9:1:31-2:9",)],  # venice yerushalmi daf
        [crrd(["@Jerusalem", "@Talmud", "@Yoma", "#5a"], lang="en"), ("Jerusalem Talmud Yoma 1:1:20-25",)],
        [crrd(["@Babylonian", "@Talmud", "@Sukkah", "#49b"], lang="en"), ("Sukkah 49b",)],
        [crrd(["@בבלי", "@ברכות", "#דף ב"]), ("Berakhot 2",)],  # amud-less talmud
        [crrd(["@ברכות", "#דף ב"]), ("Berakhot 2",)],  # amud-less talmud
        [crrd(["@בבלי", "@שבת", "#דף ב."]), ("Shabbat 2a",)],  # amud-ful talmud
        [crrd(["@בבלי", "#דף ב עמוד א", "@במכות"]), ("Makkot 2a",)],  # out of order with prefix on title
        [crrd(["@ספר בראשית", "#פרק יג", "#פסוק א"]), ("Genesis 13:1",)],
        [crrd(["@ספר בראשית", "#פסוק א", "#פרק יג"]), ("Genesis 13:1",)],  # sections out of order
        [
            crrd(["@שמות", "#א", "#ב"]),
            ("Exodus 1:2",),
        ],  # used to also match Exodus 2:1 b/c would allow mixing integer parts
        # Roman numerals
        [crrd(["@Job", "#III", "#5"], lang="en"), ("Job 3:5",)],
        # titles match case-insensitively (inputs Ref() instantiation can't parse, so the title trie must match them)
        [crrd(["@jerusalem", "@talmud", "@yoma", "#5a"], lang="en"), ("Jerusalem Talmud Yoma 1:1:20-25",)],
        [crrd(["@BABYLONIAN", "@TALMUD", "@SUKKAH", "#49b"], lang="en"), ("Sukkah 49b",)],
        [crrd(["@Job", "#ix", "#5"], lang="en"), ("Job 9:5",)],
        [crrd(["@Job", "#IV .", "#5"], lang="en"), ("Job 4:5",)],
        [crrd(["@Job", "#xli.", "#5"], lang="en"), ("Job 41:5",)],
        [crrd(["@Job", "#CIV", "#5"], lang="en"), ()],  # too high
        [crrd(["@Job", "#iiii", "#5"], lang="en"), ()],  # invalid roman numeral
        # Amud split into two parts
        [crrd(["@בבלי", "@יבמות", "#סא", "#א"]), ("Yevamot 61a",)],
        [crrd(["@תוספות", "@פסחים", "#קו", "#א"]), ("Tosafot on Pesachim 106a",)],  # amud for commentary that has DH
        [
            crrd(["@תוספות", "@פסחים", "#קו", "#א", '*ד"ה ושמע מינה']),
            ("Tosafot on Pesachim 106a:1:1",),
        ],  # amud for commentary that has DH
        [crrd(["@בבלי", "#דף ב", "#עמוד א", "@במכות"]), ("Makkot 2a",)],
        [crrd(["@בבלי", "#עמוד א", "#דף ב", "@במכות"]), ("Makkot 2a",)],  # out of order daf and amud
        [crrd(["@בבלי", "#דף ב", "#עמוד ג", "@במכות"]), ()],
        [crrd(["@בבלי", "#דף ב", "#עמוד א", "^עד", "#עמוד ב", "@במכות"]), ("Makkot 2",)],
        [crrd(["@בבלי", "#דף ב", "#עמוד א", "^עד", "#דף ג", "#עמוד ב", "@במכות"]), ("Makkot 2a-3b",)],
        [crrd(["@שבת", "#א", "#ב"]), ["Mishnah Shabbat 1:2"]],  # shouldn't match Shabbat 2a by reversing order of parts
        [crrd(["@שבת", "#ב", "#א"]), ["Shabbat 2a", "Mishnah Shabbat 2:1"]],  # ambiguous case
        # Parsha -> sections
        [crrd(["@Parshat Vayikra", "#2", "#3"], lang="en"), ("Leviticus 2:3",)],
        [crrd(["@Parshat Tzav", "#2", "#3"], lang="en"), ()],  # validate that sections fall within parsha
        pytest.param(
            crrd(["@Parshat Noach", "#6", "#3"], lang="en"),
            (),
            marks=pytest.mark.xfail(reason="currently dont check if pasuk/perek pair fall in parsha, only perek"),
        ),
        # Aliases for perakim
        [crrd(["@משנה", "@ברכות", "#פרק קמא"]), ("Mishnah Berakhot 1",)],
        [crrd(["@משנה", "@ברכות", "#פרק בתרא"]), ("Mishnah Berakhot 9",)],
        [crrd(['#ר"פ בתרא', "@דמשנה ברכות"]), ("Mishnah Berakhot 9",)],
        [crrd(['#רפ"ג', "@דכלאים"]), ["Kilayim 3"]],
        [crrd(['#ספ"ג', "@דכלאים"]), ["Kilayim 3"]],
        # Named alt structs
        [crrd(["@פרק אלו דברים", "@בפסחים"]), ("Pesachim 65b:10-73b:16",)],  # talmud perek (that's ambiguous)
        [
            crrd(["@פרק אלו דברים"]),
            (
                "Pesachim 65b:10-73b:16",
                "Berakhot 51b:11-53b:33",
                "Jerusalem Talmud Berakhot 8:1:1-8:7",
                "Jerusalem Talmud Pesachim 6:1:1-6:4",
                "Jerusalem Talmud Demai 2:1:1-5:4",
            ),
        ],  # talmud perek without book that's ambiguous
        [crrd(['@רש"י', "@פרק יום טוב", "@בביצה"]), ("Rashi on Beitzah 15b:1-23b:10",)],  # rashi perek
        [crrd(['@רש"י', "@פרק מאימתי"]), ("Rashi on Berakhot 2a:1-13a:15",)],  # rashi perek
        [
            crrd(['@רש"י', "@פרק כל כנויי נזירות", "@בנזיר", '*ד"ה כל כינויי נזירות']),
            ("Rashi on Nazir 2a:1:1",),
        ],  # rashi perek dibur hamatchil
        # Numbered alt structs
        [crrd(["#פרק קמא", "@בפסחים"]), ("Mishnah Pesachim 1", "Pesachim 2a:1-21a:7")],  # numbered talmud perek
        [crrd(['#פ"ק', "@בפסחים"]), ("Mishnah Pesachim 1",)],  # numbered talmud perek
        [crrd(["#פרק ה", "@בפסחים"]), ("Mishnah Pesachim 5", "Pesachim 58a:1-65b:9")],  # numbered talmud perek
        [crrd(['#פ"ה', "@בפסחים"]), ("Mishnah Pesachim 5", "Pesachim 85")],  # numbered talmud perek
        [crrd(["#פרק בתרא", "@בפסחים"]), ("Mishnah Pesachim 10", "Pesachim 99b:1-121b:3")],  # numbered talmud perek
        [crrd(["@מגמ'", "@דפרק כל היד", "@דנדה"]), ["Niddah 13a:1-21a:3"]],  # prefixes in front of perek name
        # Using addressTypes of alt structs
        [crrd(["@JT", "@Bikkurim", "#Chapter 2"], lang="en"), ("Jerusalem Talmud Bikkurim 2",)],
        [
            crrd(["@Tosafot Rabbi Akiva Eiger", "@Shabbat", "#Letter 87"], lang="en"),
            ("Tosafot Rabbi Akiva Eiger on Mishnah Shabbat 7.2.1",),
        ],
        [
            crrd(["@JT", "@Berakhot", "#2a"], lang="en"),
            (
                "Jerusalem Talmud Berakhot 1:1:2-4",
                "Jerusalem Talmud Berakhot 1:1:7-11",
            ),
        ],  # ambig b/w Venice and Vilna
        [
            crrd(["@JT", "@Berakhot", "#Chapter 1", "#2a"], lang="en"),
            (
                "Jerusalem Talmud Berakhot 1:1:2-4",
                "Jerusalem Talmud Berakhot 1:1:7-11",
            ),
        ],
        [crrd(["@JT", "@Peah", "#10b"], lang="en"), ("Jerusalem Talmud Peah 2:1:1-4",)],  # Venice not ambig
        [
            crrd(["@JT", "@Peah", "#Chapter 3", "#15b"], lang="en"),
            ("Jerusalem Talmud Peah 3:2:4-4:3",),
        ],  # Venice not ambig because of chapter
        [crrd(["@JT", "@Peah", "#15c"], lang="en"), ("Jerusalem Talmud Peah 1:1:20-30",)],  # Folio address
        [
            crrd(["@Chapter 1"], lang="en"),
            (),
        ],  # It used to be that Bavli perakim where Chapter N which causes problems for global scope
        # Dibur hamatchils
        [crrd(['@רש"י', "@יום טוב", '*ד"ה שמא יפשע']), ("Rashi on Beitzah 15b:8:1",)],
        [crrd(['@רש"י', "@ביצה", '*ד"ה שמא יפשע']), ("Rashi on Beitzah 15b:8:1",)],
        [crrd(['@רש"י', "@יום טוב", '*ד"ה אלא ביבנה']), ("Rashi on Rosh Hashanah 29b:5:3",)],
        [crrd(["@שבועות", '#דף כה ע"א', '@תוד"ה', "*חומר"]), ("Tosafot on Shevuot 25a:11:1",)],
        [
            crrd(['@רש"י', "#דף ב עמוד א", "@בסוכה", '*ד"ה סוכה ורבי']),
            ("Rashi on Sukkah 2a:1:1",),
        ],  # rashi dibur hamatchil
        [
            crrd(['@רש"י', "@בראשית", "#פרק א", "#פסוק א", '*ד"ה בראשית']),
            ("Rashi on Genesis 1:1:1", "Rashi on Genesis 1:1:2"),
        ],
        [crrd(["@תוספות", "@ברכות", '#י"ג ע"א', """*ד"ה 'עד כאן\'"""]), ("Tosafot on Berakhot 13a:36:1",)],
        [crrd(["@התוס'", "@בפ' היה קורא", '#י"ג ב', '*ד"ה שואל']), ("Tosafot on Berakhot 13b:29:1",)],
        [crrd(["@התוס'", "@בפ' היה קורא", '#י"ג', "#ב", '*ד"ה שואל']), ("Tosafot on Berakhot 13b:29:1",)],
        [crrd(["@התוס'", "@בפ' היה", "@קורא", '#י"ג', "#ב", '*ד"ה שואל']), ("Tosafot on Berakhot 13b:29:1",)],
        # Ranged refs
        [crrd(["@ספר בראשית", "#פרק יג", "#פסוק א", "^עד", "#פרק יד", "#פסוק ד"]), ("Genesis 13:1-14:4",)],
        [crrd(["@בראשית", "#יג", "#א", "^-", "#יד", "#ד"]), ("Genesis 13:1-14:4",)],
        [crrd(["@דברים", "#פרק יד", "#פסוקים מ", "^-", "#מה"]), ("Deuteronomy 14:40-45",)],
        pytest.param(
            crrd(["@תלמוד", "@כתובות", "#קיב", "#א", "^-", "#ב"]),
            ["Ketubot 112"],
            marks=pytest.mark.xfail(
                reason="Deciding that we can't handle daf and amud being separate in this case because difficult to know we need to merge"
            ),
        ),
        [crrd(["@תלמוד", "@כתובות", "#קיב א", "^-", "#ב"]), ["Ketubot 112"]],
        # Base text context
        [
            crrd(["@ובתוס'", '#דכ"ז ע"ב', '*ד"ה והלכתא'], "Rashi on Berakhot 2a"),
            ("Tosafot on Berakhot 27b:14:2",),
        ],  # shared context child via graph context
        # Consecutive named parts broken up too much
        [crrd(['@תו"כ', "@ויקרא", "@דבורא דחובה", "#פר' יא"]), ["Sifra, Vayikra Dibbura DeChovah, Section 11"]],
        # Mis-classified part types
        [crrd(['@ושו"ע', "#אה״ע", "#סי׳ כ״ח", "#סעיף א"]), ("Shulchan Arukh, Even HaEzer 28:1",)],
        # Ibid
        [crrd(["&שם", "#ז"], prev_trefs=["Genesis 1"]), ["Genesis 7", "Genesis 1:7"]],  # ambiguous ibid
        [
            crrd(["&Ibid", "#12"], prev_trefs=["Exodus 1:7"], lang="en"),
            ["Exodus 1:12", "Exodus 12"],
        ],  # ambiguous ibid when context is segment level (not clear if this is really ambiguous. maybe should only have segment level result)
        [crrd(["#ב", "#ז"], prev_trefs=["Genesis 1:3", "Exodus 1:3"]), ["Genesis 2:7", "Exodus 2:7"]],
        [crrd(["@בראשית", "&שם", "#ז"], prev_trefs=["Exodus 1:3", "Genesis 1:3"]), ["Genesis 1:7"]],
        [crrd(["&שם", "#ב", "#ז"], prev_trefs=["Genesis 1"]), ["Genesis 2:7"]],
        # ibid section context from a ref to the base text, when the commentary's title is written out
        [crrd(['@רש"י', "@ביצה", "&שם"], prev_trefs=["Beitzah 35a"]), ["Rashi on Beitzah 35a"]],
        [crrd(['@רש"י', "@ביצה", "&שם", '*ד"ה מעטן'], prev_trefs=["Beitzah 35a"]), ["Rashi on Beitzah 35a:2:1"]],
        [crrd(["#פרק ד"], prev_trefs=["Genesis 1"]), ("Genesis 4",)],
        [crrd(["#פרק ד"], prev_trefs=["Genesis 1", None]), ()],
        [crrd(["@תוספות", '*ד"ה והלכתא'], prev_trefs=["Berakhot 27b"]), ("Tosafot on Berakhot 27b:14:2",)],
        [
            crrd(["#דף כ"], "Berakhot 2a", prev_trefs=["Shabbat 2a"]),
            ("Berakhot 20", "Shabbat 20"),
        ],  # conflicting contexts
        [
            crrd(["#דף כ", "&שם"], "Berakhot 2a", prev_trefs=["Shabbat 2a"]),
            ("Shabbat 20",),
        ],  # conflicting contexts which can be resolved by explicit sham
        [
            crrd(["@ותוס'", "&שם", '*ד"ה תרי'], "Gilyon HaShas on Berakhot 30a:2", prev_trefs=["Berakhot 17b"]),
            ("Tosafot on Berakhot 17b:5:1",),
        ],  # Ibid.
        [
            crrd(["&שם", "&שם", "#ב"], "Mishnah Berakhot 1", prev_trefs=["Mishnah Shabbat 1:1"]),
            ("Mishnah Shabbat 1:2",),
        ],  # multiple shams. TODO failing because we're not enforcing order
        [crrd(["&שם"], prev_trefs=["Genesis 1:1"]), ("Genesis 1:1",)],
        [crrd(["#פסוקים מ", "^-", "#מה"], prev_trefs=["Deuteronomy 14"]), ("Deuteronomy 14:40-45",)],
        [crrd(["#יג", "#א", "^-", "#ב"], prev_trefs=["Deuteronomy 1:20"]), ("Deuteronomy 13:1-2",)],
        [
            crrd(["@ברכות", "#דף ב"], prev_trefs=["Rashi on Berakhot 3a"]),
            ("Berakhot 2",),
        ],  # dont use context when not needed
        [crrd(["#שבפרק ד"], prev_trefs=["Genesis 1"]), ("Genesis 4",)],  # prefix in front of section
        [
            crrd(["@שמות", '#י"ב', "#א"], prev_trefs=["Exodus 10:1-13:16"]),
            ["Exodus 12:1"],
        ],  # broke with merging logic in final pruning
        [crrd(['@רמב"ן', '#ט"ז', "#ד"], prev_trefs=["Exodus 16:32"]), ["Ramban on Exodus 16:4"]],
        [crrd(["#פרק ז"], prev_trefs=["II Kings 17:31"]), ["II Kings 7"]],
        [
            crrd(["@ערוך השולחן", "#תצג"], prev_trefs=["Arukh HaShulchan, Orach Chaim 400"]),
            ["Arukh HaShulchan, Orach Chaim 493"],
        ],  # ibid named part that's not root
        [
            crrd(['@רש"י', "&שם"], prev_trefs=["Genesis 25:9", "Rashi on Genesis 21:20"]),
            ["Rashi on Genesis 21:20", "Rashi on Genesis 25:9"],
        ],  # ambiguous ibid
        [
            crrd(["@Job"], lang="en", prev_trefs=["Job 1:1"]),
            ("Job",),
        ],  # don't use ibid context if there's a match that uses all input
        [crrd(["@Mishneh Torah"], lang="en", context_tref="Mishneh Torah, Torah Study 1:1"), ()],
        [crrd(["#28", "^-", "#30"], lang="en", context_tref="Leviticus 15:13"), ("Leviticus 15:28-30",)],  # ibid range
        [
            crrd(["&ibid", "#30"], lang="en", prev_trefs=["Leviticus 15:13-17"]),
            ("Leviticus 15:30",),
        ],  # range in context ref
        [
            crrd(["#סימן תצ״ג"], lang="he", context_tref="Mishnah Berurah 494:1"),
            ("Mishnah Berurah 493", "Shulchan Arukh, Orach Chayim 493"),
        ],  # use base_titles to infer possible links from book_ref context
        [
            crrd(["#2"], lang="en", context_tref="Genesis"),
            (),
        ],  # single gematria shouldn't be considered a match due to false positives
        [
            crrd(["#13"], lang="en", context_tref="Zevachim 55b:3"),
            (),
        ],  # single gematria that can match talmud perek but shouldn't
        [crrd(["@Yoma", "&ibid"], lang="en", prev_trefs=["Yoma 86"]), ("Yoma 86",)],  # respect the amud-less ibid
        [
            crrd(["@והשולחן ערוך", "#סימן א", "#סעיף ב"], context_tref="Arukh HaShulchan, Orach Chaim 75:11"),
            ("Shulchan Arukh, Orach Chayim 1:2",),
        ],  # pull context from lower node to use to resolve book title
        [
            crrd(["#verse 2"], lang="en", context_tref="Rashi on Genesis 1:1:1"),
            ("Rashi on Genesis 1:2", "Genesis 1:2"),
        ],  # ibid that can refer to either commentary or base text
        [crrd(["@משנה ברורה", "&שם", "#א"]), ()],  # no ibid context, shouldn't match MB 340
        # Relative (e.g. Lekaman)
        [
            crrd(["@תוס'", "<לקמן", '#ד ע"ב', '*ד"ה דאר"י'], "Gilyon HaShas on Berakhot 2a:2"),
            ("Tosafot on Berakhot 4b:6:1",),
        ],  # likaman + abbrev in DH
        [
            crrd(["<לקמן", "#משנה א"], "Mishnah Berakhot 1", prev_trefs=["Mishnah Shabbat 1"]),
            ("Mishnah Berakhot 1:1",),
        ],  # competing relative and sham
        [
            crrd(["<להלן", "@מנחות", "#ג", "#ב"], "Steinsaltz on Menachot 2b:5"),
            ("Menachot 3b",),
        ],  # sc-46799: relative refs stay in the current book/base-text context, so Mishnah Menachot is pruned
        # Section name matching instead of address type
        [crrd(["@Teshuvot", "@HaRosh", "#Klal 1"], lang="en"), ("Teshuvot HaRosh 1",)],
        [crrd(["@תשובות", '@הרא"ש', "#כלל א"]), ("Teshuvot HaRosh 1",)],
        # Superfluous information
        [crrd(["@Vayikra", "@Leviticus", "#1"], lang="en"), ("Leviticus 1",)],
        [crrd(["@תוספות", "#פרק קמא", "@דברכות", "#דף ב"]), ["Tosafot on Berakhot 2"]],
        [crrd(['#ובפ"ק', "@דסוטה", "#ה'", "#א'"]), ()],  # used to match Mishneh Torah Sotah instead of Bavli
        [
            crrd(['#ובפ"ק', "@דסוטה", "@ה'", "#א'"]),
            (),
        ],  # used to match Mishneh Torah Sotah. Hey is marked as named part so it won't match anything including Bavli
        # Passage nodes
        [crrd(["@משנה", "@ביצה", "#יד:"]), ("Beitzah 14b:4", "Beitzah 14b:12", "Beitzah 14b:9")],
        # YERUSHALMI EN
        [crrd(["@Bavli", "#2a"], "Jerusalem Talmud Shabbat 1:1", "en"), ("Shabbat 2a",)],
        pytest.param(
            crrd(["@Berakhot", "#2", "#1"], "Jerusalem Talmud Shabbat 1:1", "en"),
            ("Jerusalem Talmud Berakhot 2:1",),
            marks=pytest.mark.xfail(
                reason="Tricky case. We've decided to always prefer explicit or ibid citations so this case fails."
            ),
        ),
        [crrd(["@Bavli", "#2a", "^/", "#b"], "Jerusalem Talmud Shabbat 1:1", "en"), ("Shabbat 2",)],
        [crrd(["@Halakha", "#2", "#3"], "Jerusalem Talmud Shabbat 1:1", "en"), ("Jerusalem Talmud Shabbat 2:3",)],
        [
            crrd(["#2", "#3"], "Jerusalem Talmud Shabbat 1:1", "en"),
            ("Jerusalem Talmud Shabbat 2:3", "Mishnah Shabbat 2:3"),
        ],
        [
            crrd(["@Tosephta", "@Ševi‘it", "#1", "#1"], "Jerusalem Talmud Sheviit 1:1:3", "en"),
            ("Tosefta Sheviit 1:1", "Tosefta Sheviit (Lieberman) 1:1"),
        ],
        pytest.param(
            crrd(["@Roš Haššanah", "#4", "#Notes 42", "^–", "#43"], "Jerusalem Talmud Taanit 1:1:3", "en"),
            ("Jerusalem Talmud Rosh Hashanah 4",),
            marks=pytest.mark.xfail(
                reason="currently dont support partial ranged ref match. this fails since Notes is not a valid address type of JT"
            ),
        ),
        [
            crrd(["@Tosaphot", "#85a", "*s.v. ולרבינא"], "Jerusalem Talmud Pesachim 1:1:3", "en"),
            ("Tosafot on Pesachim 85a:14:1",),
        ],
        [
            crrd(["@Unknown book", "#2"], "Jerusalem Talmud Pesachim 1:1:3", "en"),
            (),
        ],  # make sure title context doesn't match this
        [
            crrd(["@Tosafot", "@Megillah", "#21b", "*s. v . כנגד"], "Jerusalem Talmud Pesachim 1:1:3", "en"),
            ("Tosafot on Megillah 21b:7:1",),
        ],  # make sure title context doesn't match this
        [
            crrd(["@Sifra", "@Behar", "#Parašah 6", "#5"], "Jerusalem Talmud Pesachim 1:1:3", "en"),
            ("Sifra, Behar, Section 6 5",),
        ],
        [
            crrd(["@Sifra", "@Saw", "#Parashah 2(9–10"], "Jerusalem Talmud Pesachim 1:1:3", "en"),
            (),
        ],  # if raw ref gets broken into incorrect parts, make sure it handles it correctly
        # gilyon hashas
        [
            crrd(["@תוספות", '*ד"ה אין'], "Gilyon HaShas on Berakhot 51b:1"),
            ("Tosafot on Berakhot 51b:8:1",),
        ],  # commentator with implied book and daf from context commentator
        [
            crrd(["@קדושין", '#טו ע"ב', "@תוס'", '*ד"ה א"ק'], "Gilyon HaShas on Berakhot 21a:3"),
            (
                "Tosafot on Kiddushin 15b:3:1",
                "Tosafot on Kiddushin 15b:4:1",
            ),
        ],  # abbrev in DH. ambiguous.
        [
            crrd(['@בב"מ', '#פח ע"ב'], "Gilyon HaShas on Berakhot 21a:3"),
            ("Bava Metzia 88b",),
        ],  # TODO should this match Gilyon HaShas as well?
        # specific books
        # TODO still need to convert the following tests to new `crrd` syntax
        [crrd(["@טור", "@אורח חיים", "#סימן א"]), ("Tur, Orach Chaim 1",)],
        [crrd(["@ספרא", "@בהר", "#ב", "#ד"]), ("Sifra, Behar, Chapter 2:4", "Sifra, Behar, Section 2:4")],
        [crrd(['@רמב"ן', "@דברים", "#יד", "#כא"]), ("Ramban on Deuteronomy 14:21",)],
        [crrd(['@הרמב"ם', "@תרומות", '#פ"א', '#ה"ח']), ("Mishneh Torah, Heave Offerings 1:8",)],
        [crrd(["@בירושלמי", "@שביעית", '#פ"ו', '#ה"א']), ("Jerusalem Talmud Sheviit 6:1",)],
        [
            crrd(["@בגמרא במסכת בסנהדרין", "#צז:"]),
            ("Sanhedrin 97b",),
        ],  # one big ref part that actually matches two separate terms + each part has prefix
        [crrd(["@לפרשת וילך"]), ("Deuteronomy 31:1-30",)],  # lamed prefix
        [crrd(['@ברמב"ם', '#פ"ח', "@מהל' תרומות", '#הי"א']), ("Mishneh Torah, Heave Offerings 8:11",)],
        [crrd(['@באה"ע', '#סימן קנ"ה', '#סי"ד']), ("Shulchan Arukh, Even HaEzer 155:14",)],
        [crrd(['@פירש"י', "@בקידושין", "#דף פ' ע\"א"]), ("Rashi on Kiddushin 80a",)],
        [crrd(["@מורה נבוכים", "#חלק א", "#פרק א"]), ("Guide for the Perplexed, Part 1, Chapter 1",)],
        [crrd(["@מורה נבוכים", "#חלק ג'", "@הקדמה"]), ("Guide for the Perplexed, Part 3, Introduction",)],
        [crrd(["@מורה נבוכים", '#ח"ג', '#פמ"ג']), ("Guide for the Perplexed, Part 3, Chapter 43",)],
        [crrd(["@מורה נבוכים", "#ג", '#מ"ג']), ("Guide for the Perplexed, Part 3, Chapter 43",)],
        # pytest.param(crrd("Gilyon HaShas on Berakhot 48b:1", 'he', '''תשב"ץ ח"ב (ענין קסא''', [0, 1, slice(3, 5)], [RPT.NAMED, RPT.NUMBERED, RPT.NUMBERED]), ("Sefer HaTashbetz, Part II 161",), marks=pytest.mark.xfail(reason="Don't support Sefer HaTashbetz yet")),  # complex text
        [crrd(["@יבמות", "#לט ע״ב"]), ["Yevamot 39b"]],
        [crrd(["@פרשת שלח לך"]), ["Parashat Shelach"]],
        [crrd(["@טור יורה דעה", "#סימן א"]), ["Tur, Yoreh Deah 1"]],
        [
            crrd(["@תוספתא", "@ברכות", "#א", "#א"]),
            ["Tosefta Berakhot 1:1", "Tosefta Berakhot (Lieberman) 1:1"],
        ],  # tosefta ambiguity
        [crrd(["@תוספתא", "@ברכות", "#א", "#טז"]), ["Tosefta Berakhot 1:16"]],  # tosefta ambiguity
        # zohar
        [crrd(['@זוה"ק', '#ח"א', "@לך לך", "@סתרי תורה", "#דף פ."]), ["Zohar, Lech Lecha 10.78-84"]],
        [crrd(['@זוה"ק', '#ח"א', "@לך לך", "#דף פג:"]), ["Zohar, Lech Lecha 17.152-18.165"]],
        [crrd(['@זוה"ק', '#ח"א', "#דף פג:"]), ["Zohar, Lech Lecha 17.152-18.165"]],
        [crrd(['@זוה"ק', "@לך לך", "#דף פג:"]), ["Zohar, Lech Lecha 17.152-18.165"]],
        # A lone term matching an intermediate AltStructNode (here a Zohar volume, whose ref() is
        # None) used to crash the unrefined-match pruner. It should instead descend through the
        # volume's (optional) parsha/sub-section structure and refine the daf to a concrete ref.
        [crrd(['@זח"ב', "#צה."]), ["Zohar, Mishpatim 3:14-23"]],
        [crrd(["@זהר חדש", "@בראשית"]), ["Zohar Chadash, Bereshit"]],
        [crrd(["@מסכת", "@סופרים", "#ב", "#ג"]), ["Tractate Soferim 2:3"]],
        [crrd(['@אדר"נ', "#ב", "#ג"]), ["Avot DeRabbi Natan 2:3"]],
        [crrd(["@פרק השלום", "#ג"]), ["Tractate Derekh Eretz Zuta, Section on Peace 3"]],
        [crrd(['@ד"א זוטא', "@פרק השלום", "#ג"]), ["Tractate Derekh Eretz Zuta, Section on Peace 3"]],
        [crrd(["@ספר החינוך", "@לך לך", "#ב"]), ["Sefer HaChinukh 2"]],
        [crrd(["@ספר החינוך", "#ב"]), ["Sefer HaChinukh 2"]],
        # ben yehuda project
        [crrd(["@בראש'", "#א", "#ב"]), ["Genesis 1:2"]],
        [crrd(['@רש"י', "@כתוב'", "#י:"]), ["Rashi on Ketubot 10b"]],
        [crrd(["@מקוא'", "#א", "#ב"]), ["Mishnah Mikvaot 1:2"]],
        [crrd(["@תוספתא", "@יומ'", "#א", "#א"]), ["Tosefta Yoma 1:1", "Tosefta Yoma (Lieberman) 1:1"]],
        # pytest.param(crrd(None, 'he', 'החינוך, כי תבא, עשה תר"ו', [0, slice(2, 4), 5, slice(6, 9)], [RPT.NAMED, RPT.NAMED, RPT.NAMED, RPT.NUMBERED]), ['Sefer HaChinukh 3'], marks=pytest.mark.xfail(reason="Don't support Aseh as address type yet")),
        # [crrd(None, 'he', 'מכילתא מסכתא דעמלק', [0, slice(1, 3)], [RPT.NAMED, RPT.NAMED]), ["Mekhilta d'Rabbi Yishmael 17:8-18:27"]],
        # [crrd(None, 'he', 'מכילתא שמות כא ג', [slice(0, 2), 2, 3], [RPT.NAMED, RPT.NUMBERED, RPT.NUMBERED]), ["Mekhilta d'Rabbi Yishmael 21:3"]],
        # [crrd(None, 'he', 'מכילתא שמות כא ג', [0, 1, 2, 3], [RPT.NAMED, RPT.NAMED, RPT.NUMBERED, RPT.NUMBERED]), ["Mekhilta d'Rabbi Yishmael 21:3"]],
        # [crrd(None, 'he', 'מכילתא כא ג', [0, 1, 2], [RPT.NAMED, RPT.NUMBERED, RPT.NUMBERED]), ["Mekhilta d'Rabbi Yishmael 21:3"]],
        # [crrd(None, 'he', 'במדרש שמות רבה י"א ג', [0, slice(1, 3), slice(3, 6), 6], [RPT.NAMED, RPT.NAMED, RPT.NUMBERED, RPT.NUMBERED]), ["Shemot Rabbah 11:3"]],
        # [crrd(None, 'he', 'ובפרשת ואלה שמות', [slice(0, 3)], [RPT.NAMED]), ["Exodus 1:1-6:1"]],
        # [crrd(None, 'he', 'פדר"א פרק כג', [slice(0,3), slice(3, 5)], [RPT.NAMED, RPT.NUMBERED]), ["Pirkei DeRabbi Eliezer 23"]],
        # [crrd(None, 'he', 'סדר אליהו פ"י', [slice(0, 2), slice(2, 5)], [RPT.NAMED, RPT.NUMBERED]), ["Tanna Debei Eliyahu Rabbah 10"]],
        # pytest.param(crrd(None, 'he', 'תנד"א זוטא יא', [slice(0, 4), 4], [RPT.NAMED, RPT.NUMBERED]), ["Tanna debei Eliyahu Zuta 11"], marks=pytest.mark.xfail(reason="Currently there's an unnecessary SchemaNode 'Seder Eliyahu Zuta' that needs to be removed for this to pass")),
        # [crrd(None, 'he', 'מכילתא דרשב"י פרק יב', [slice(0, 4), slice(4, 6)], [RPT.NAMED, RPT.NUMBERED]), ["Mekhilta DeRabbi Shimon Ben Yochai 12"]],
        # [crrd(None, 'he', "ספרי במדבר קמב", [slice(0, 2), 2], [RPT.NAMED, RPT.NUMBERED]), ["Sifrei Bamidbar 142"]],
        # pytest.param(crrd(None, 'he', "ספרי במדבר פיס' קמב", [slice(0, 2), slice(2, 5)], [RPT.NAMED, RPT.NUMBERED]), ["Sifrei Bamidbar 142"], marks=pytest.mark.xfail(reason="Don't support Piska AddressType")),
        # pytest.param(crrd(None, 'he', 'ספרי דברים פיסקא צט', [slice(0, 2), slice(2, 4)], [RPT.NAMED, RPT.NUMBERED]), ["Sifrei Devarim 99"], marks=pytest.mark.xfail(reason="Don't support Piska AddressType")),
        # pytest.param(crrd(None, 'he', 'ספרי במדבר פסקא יז', [slice(0, 2), slice(2, 4)], [RPT.NAMED, RPT.NUMBERED]), ["Sifrei Bamidbar 17"], marks=pytest.mark.xfail(reason="Don't support Piska AddressType")),
        # pytest.param(crrd(None, 'he', 'ספרי במדבר פרשת בהעלותך פיסקא עח', [slice(0, 2), slice(2, 4), slice(4, 6)], [RPT.NAMED, RPT.NUMBERED, RPT.NUMBERED]), ["Sifrei Bamidbar 78"], marks=pytest.mark.xfail(reason="Don't support Piska AddressType")),
        # [crrd(None, 'he', "ספרי דברים וזאת הברכה סי' שמד", [slice(0, 2), slice(2, 4), slice(4, 7)], [RPT.NAMED, RPT.NUMBERED, RPT.NUMBERED]), ["Sifrei Devarim 344"]],
        # [crrd(None, 'he', 'פסיקתא דר"כ ג', [slice(0, 4), 4], [RPT.NAMED, RPT.NUMBERED]), ["Pesikta D'Rav Kahanna 3"]],
        # [crrd(None, 'he', "פסיקתא רבתי טו", [slice(0, 2), 2], [RPT.NAMED, RPT.NUMBERED]), ["Pesikta Rabbati 15"]],
        # pytest.param(crrd(None, 'he', "ילקוט שמעוני כג", [slice(0, 2), 2], [RPT.NAMED, RPT.NUMBERED]), ["Yalkut Shimoni on Torah 23"], marks=pytest.mark.xfail(reason="Can't infer which Yalkut Shimoni from Remez")),
        # pytest.param(crrd(None, 'he', "ילקוט שמעוני בראשית רמז כג", [slice(0, 2), 2, 3], [RPT.NAMED, RPT.NAMED, RPT.NUMBERED]), ["Yalkut Shimoni on Torah 23"], marks=pytest.mark.xfail(reason="Can't infer which Yalkut Shimoni from book")),
        # pytest.param(crrd(None, 'he', 'ילקוט שמעוני על נ"ך רמז כג', [slice(0, 6), 6], [RPT.NAMED, RPT.NUMBERED]), ["Yalkut Shimoni on Nach 23"], marks=pytest.mark.xfail(reason="Can't infer which book in Yalkut Shimoni on Nach from Remez")),
        # [crrd(None, 'he', 'ילקוט שמעוני יהושע כג', [slice(0, 2), 2, 3], [RPT.NAMED, RPT.NAMED, RPT.NUMBERED]), ["Yalkut Shimoni on Nach 23"]],
        # [crrd(None, 'he', 'מדרש תהילים כג', [slice(0, 2), 2], [RPT.NAMED, RPT.NUMBERED]), ["Midrash Tehillim 23"]],
        # [crrd(None, 'he', 'מדרש משלי פרק כג', [slice(0, 2), slice(2, 4)], [RPT.NAMED, RPT.NUMBERED]), ["Midrash Mishlei 23"]],
        # [crrd(None, 'he', 'תנחומא בראשית יג', [0, 1, 2], [RPT.NAMED, RPT.NAMED, RPT.NUMBERED]), ["Midrash Tanchuma, Bereshit 13"]],
        # [crrd(None, 'he', 'תנחומא בובר בראשית יג', [slice(0,2), 2, 3], [RPT.NAMED, RPT.NAMED, RPT.NUMBERED]), ["Midrash Tanchuma Buber, Bereshit 13"]],
        # [crrd(None, 'he', 'תקוני זוהר כג ע"ב', [slice(0, 2), slice(2, 6)], [RPT.NAMED, RPT.NUMBERED]), ["Tikkunei Zohar 23b"]],
        # pytest.param(crrd(None, 'he', 'תקו"ז ט', [slice(0, 3), 3], [RPT.NAMED, RPT.NUMBERED]),["Tikkunei Zohar 24a:7-24b:1"], marks=pytest.mark.xfail(reason="Currently invalid way to refer to Tikkunei Zohar")),
        # pytest.param(crrd(None, 'he', 'ת"ז תיקון ט', [slice(0, 3), slice(3, 5)], [RPT.NAMED, RPT.NUMBERED]), ["Tikkunei Zohar 24a:7-24b:1"], marks=pytest.mark.xfail(reason="Currently invalid way to refer to Tikkunei Zohar")),
        # pytest.param(crrd(None, 'he', 'תקו"ז ט כד ע"ב', [slice(0, 3), 3, slice(4, 8)], [RPT.NAMED, RPT.NUMBERED, RPT.NUMBERED]), ["Tikkunei Zohar 24b:1"], marks=pytest.mark.xfail(reason="Currently invalid way to refer to Tikkunei Zohar")),
        # [crrd(None, 'he', 'הקדמה לתקו"ז', [0, slice(1, 4)], [RPT.NAMED, RPT.NAMED]), ["Tikkunei Zohar 1a:1-16b:4"]],
        # [crrd(None, 'he', 'ס"ע פי"א', [slice(0, 3), slice(3, 6)], [RPT.NAMED, RPT.NUMBERED]), ["Seder Olam Rabbah 11"]],
        # [crrd(None, 'he', 'מק"א ג ד', [slice(0, 3), 3, 4], [RPT.NAMED, RPT.NUMBERED, RPT.NUMBERED]), ["The Book of Maccabees I 3:4"]],
        # [crrd(None, 'he', 'ספר חשמונאים ב ו ב', [slice(0, 3), 3, 4], [RPT.NAMED, RPT.NUMBERED, RPT.NUMBERED]), ["The Book of Maccabees II 6:2"]],
        # [crrd(None, 'he', 'ליקוטי מוהר"ן כג ב', [slice(0,4), 4, 5], [RPT.NAMED, RPT.NUMBERED, RPT.NUMBERED]), ["Likutei Moharan 23:2"]],
        # pytest.param(crrd(None, 'he', 'ליקוטי מוהר"ן תורה כג אות ב', [slice(0, 4), slice(4, 6), slice(6, 8)], [RPT.NAMED, RPT.NUMBERED, RPT.NUMBERED]), ["Likutei Moharan 23:2"], marks=pytest.mark.xfail(reason="Torah and Ot are not valid AddressTypes yet")),
        # [crrd(None, 'he', 'ליקוטי מוהר"ן תניינא ד ב', [slice(0,4), 4, 5, 6], [RPT.NAMED, RPT.NAMED, RPT.NUMBERED, RPT.NUMBERED]), ["Likutei Moharan, Part II 4:2"]],
        # [crrd(None, 'he', 'ספר יצירה פ"א מ"א', [0, 1, slice(2, 5), slice(5, 8)], [RPT.NAMED, RPT.NAMED, RPT.NUMBERED, RPT.NUMBERED]), ["Sefer Yetzirah 1:1"]],
        # [crrd(None, 'he', 'ספר יצירה נוסח הגר"א ב ב', [0, 1, slice(3, 6), 6, 7], [RPT.NAMED, RPT.NAMED, RPT.NAMED, RPT.NUMBERED, RPT.NUMBERED]), ["Sefer Yetzirah Gra Version 2:2"]],
        # [crrd(None, 'he', 'לקוטי הלכות או"ח הלכות ציצית ב א', [slice(0, 2), slice(2, 5), slice(5, 7), 7, 8], [RPT.NAMED, RPT.NAMED, RPT.NAMED, RPT.NUMBERED, RPT.NUMBERED]), ["Likutei Halakhot, Orach Chaim, Laws of Fringes 2:1"]],
        # [crrd(None, 'he', 'לקוטי הלכות הלכות מעקה ושמירת הנפש', [slice(0, 2), slice(2, 6)], [RPT.NAMED, RPT.NAMED]), ["Likutei Halakhot, Choshen Mishpat, Laws of Roof Rails and Preservation of Life"]],
        # [crrd(None, 'he', "בתלמוד ירושלמי כתובות פ\"א ה\"ב", [slice(0, 2), 2, slice(3, 6), slice(6, 9)], [RPT.NAMED, RPT.NAMED, RPT.NUMBERED, RPT.NUMBERED]), ["Jerusalem Talmud Ketubot 1:2"]],
        # [crrd(None, 'he', 'סוטה מג', [0, 1], [RPT.NAMED, RPT.NUMBERED]), ['Sotah 43']],
        # [crrd(None, 'he', 'משנה ברורה סימן א סק"א', [slice(0, 2), slice(2, 4), slice(4, 7)], [RPT.NAMED, RPT.NUMBERED, RPT.NUMBERED]), ['Mishnah Berurah 1:1']],
        # [crrd(None, 'he', 'משנה ברורה סימן א סקט״ו', [slice(0, 2), slice(2, 4), slice(4, 7)],  [RPT.NAMED, RPT.NUMBERED, RPT.NUMBERED]), ['Mishnah Berurah 1:15']],
        # [crrd(None, 'he', 'משנה ברורה סימן א סעיף קטן א', [slice(0, 2), slice(2, 4), slice(4, 7)], [RPT.NAMED, RPT.NUMBERED, RPT.NUMBERED]), ['Mishnah Berurah 1:1']],
        # [crrd(None, 'he', 'משנה ברורה סימן א ס״ק א', [slice(0, 2), slice(2, 4), slice(4, 8)], [RPT.NAMED, RPT.NUMBERED, RPT.NUMBERED]), ['Mishnah Berurah 1:1']],
        # [crrd(None, 'he', 'בשו"ע או"ח סימן שכ"ט ס"ו', [slice(0, 3), slice(3, 6), slice(6, 10), slice(10, 13)], [RPT.NAMED, RPT.NAMED, RPT.NUMBERED, RPT.NUMBERED]), ['Shulchan Arukh, Orach Chayim 329:6']],
        # [crrd(None, 'he', 'בשו"ע או"ח סימן ש"ל סי"א', [slice(0, 3), slice(3, 6), slice(6, 10), slice(10, 13)],
        #       [RPT.NAMED, RPT.NAMED, RPT.NUMBERED, RPT.NUMBERED]), ['Shulchan Arukh, Orach Chayim 330:11']],
        #
        # # support basic ref instantiation as fall-back
        # a reading that strips more prefix letters still wins when it resolves more of the citation: "הבית" alone
        # is a perek title, but ה + "בית יוסף" also matches the rest
        [crrd(["@הבית יוסף", '#או"ח', "#סי' א"]), ("Beit Yosef, Orach Chayim 1",)],
        # when two readings resolve the same parts, the one with the shortest prefix wins
        [crrd(["@דבר'", "#יא", "#כו"]), ("Deuteronomy 11:26",)],  # not ד + "בר'" (Genesis 11:26)
        [crrd(["@בשלח"]), ("Exodus 13:17-17:16",)],  # Beshalach, not ב + "שלח" (Shelach)
        [crrd(["@ובשלח"]), ("Exodus 13:17-17:16",)],  # ו + Beshalach, not וב + "שלח"
        [crrd(["@עיר'", '#י"ח']), ("Eruvin 18",)],  # not ע + "יר'" (Jeremiah 18)
        # Integer levels parsed by sectionName / labelled numbers ("סי'", "מ'") stripped by sectionName
        [crrd(['@תשב"ץ', '#ח"ב', "#סי' קנא"]), ("Sefer HaTashbetz, Part II 151",)],
        [crrd(['@מנ"ח', "#מ' רפד"]), ("Minchat Chinukh 284",)],
        [
            crrd(["@לחם משנה", "@אסורי מזבח", '#פ"ו', '#ה"ב']),
            ("Lechem Mishneh on Mishneh Torah, Things Forbidden on the Altar 6:2",),
        ],
        [crrd(["@Rashi on Genesis", "#1", "#1", "#1"], lang="en"), ["Rashi on Genesis 1:1:1"]],
    ],
)
def test_resolve_raw_ref(resolver_data, expected_trefs):
    resolved_ref = get_matches_from_resolver_data(resolver_data)
    if resolved_ref is None:
        matched_orefs = []
    else:
        matched_orefs = sorted(
            [rr.ref for rr in resolved_ref.resolved_raw_refs] if resolved_ref.is_ambiguous else [resolved_ref.ref],
            key=lambda x: x.normal(),
        )
    if len(expected_trefs) != len(matched_orefs):
        print(f"Found {len(matched_orefs)} refs instead of {len(expected_trefs)}")
        for matched_oref in matched_orefs:
            print("-", matched_oref.normal())
    assert len(matched_orefs) == len(expected_trefs)
    for expected_tref, matched_oref in zip(sorted(expected_trefs, key=lambda x: x), matched_orefs):
        assert matched_oref == Ref(expected_tref)


def _mock_full_pipeline_ner_response(input_str, expected_pretty_texts, expected_part_strs_list):
    entities = []
    search_start = 0
    for pretty_text, expected_part_strs in zip(expected_pretty_texts, expected_part_strs_list):
        span_text = pretty_text
        entity_start = input_str.find(span_text, search_start)
        if entity_start < 0 and pretty_text.endswith(")"):
            span_text = f"{pretty_text[:-1]}:)"
            entity_start = input_str.find(span_text, search_start)
        if entity_start < 0:
            entity_start = input_str.find(expected_part_strs[0], search_start)
            span_text = None
        assert entity_start >= 0
        part_search_start = entity_start
        parts = []
        for i, part_str in enumerate(expected_part_strs):
            absolute_part_start = input_str.find(part_str, part_search_start)
            assert absolute_part_start >= 0
            absolute_part_end = absolute_part_start + len(part_str)
            part_search_start = absolute_part_end
            part_start = absolute_part_start - entity_start
            assert part_start >= 0
            part_end = part_start + len(part_str)
            if part_str.startswith(('ד"ה', "s.v.")) or (
                i == len(expected_part_strs) - 1 and len(expected_part_strs) >= 4
            ):
                label = "DH"
            elif (
                any(c.isdigit() for c in part_str)
                or part_str.startswith("דף")
                or any(amud in part_str for amud in ('ע"א', 'ע"ב', "ע״א", "ע״ב"))
            ):
                label = "number"
            else:
                label = "title"
            parts.append({"range": [part_start, part_end], "label": label})
        entity_end = entity_start + (len(span_text) if span_text is not None else parts[-1]["range"][1])
        search_start = entity_end
        entities.append({"range": [entity_start, entity_end], "label": "Citation", "parts": parts})
    return {"entities": entities}


@pytest.mark.parametrize(
    ("context_tref", "input_str", "lang", "expected_trefs", "expected_pretty_texts", "expected_part_strs_list"),
    [
        [
            "Berakhot 2a",
            "It says in the Talmud, \"Don't steal\" which implies it's bad to steal.",
            "en",
            (),
            (),
            (),
        ],  # Don't match Talmud using Berakhot 2a as ibid context
        [
            None,
            "It says in the Torah, \"Don't steal\" which implies it's bad to steal.",
            "en",
            (),
            (),
            (),
        ],
        [
            None,
            """גמ' שמזונותן עליך. עיין ביצה (דף טו ע"ב רש"י ד"ה שמא יפשע:)""",
            "he",
            ("Rashi on Beitzah 15b:8:1",),
            ['ביצה (דף טו ע"ב רש"י ד"ה שמא יפשע:)'],
            [["ביצה", 'דף טו ע"ב', 'רש"י', 'ד"ה שמא']],
        ],
        [
            None,
            """שם אלא ביתך ל"ל. ע' מנחות מד ע"א תד"ה טלית:""",
            "he",
            ("Tosafot on Menachot 44a:12:1",),
            ['מנחות מד ע"א תד"ה טלית'],
            [["מנחות", 'מד ע"א', 'תד"ה', "טלית"]],
        ],
        [
            None,
            """גמ' במה מחנכין. עי' מנחות דף עח ע"א תוס' ד"ה אחת:""",
            "he",
            ("Tosafot on Menachot 78a:10:1",),
            ["""מנחות דף עח ע"א תוס' ד"ה אחת"""],
            [["מנחות", 'דף עח ע"א', "תוס'", 'ד"ה אחת']],
        ],
        [
            None,
            """cf. Ex. 9:6,12:8""",
            "en",
            ("Exodus 9:6", "Exodus 12:8"),
            ["Ex. 9:6", "12:8"],
            [["Ex.", "9", "6"], ["12", "8"]],
        ],
        [
            "Gilyon HaShas on Berakhot 25b:1",
            'רש"י תמורה כח ע"ב ד"ה נעבד שהוא מותר. זה רש"י מאוד יפה.',
            "he",
            ("Rashi on Temurah 28b:4:2",),
            ['רש"י תמורה כח ע"ב ד"ה נעבד שהוא מותר.'],
            [['רש"י', "תמורה", 'כח ע"ב', 'ד"ה נעבד']],
        ],
        [
            None,
            'See Genesis 1:1. It says in the Torah, "Don\'t steal". It also says in 1:3 "Let there be light".',
            "en",
            ("Genesis 1:1", "Genesis 1:3"),
            ("Genesis 1:1", "1:3"),
            [["Genesis", "1", "1"], ["1", "3"]],
        ],
    ],
)
def test_full_pipeline_ref_resolver(
    monkeypatch, context_tref, input_str, lang, expected_trefs, expected_pretty_texts, expected_part_strs_list
):
    context_oref = context_tref and Ref(context_tref)
    linker = library.get_linker(lang)
    normalized_input_str = linker.get_ner().normalizer.normalize(input_str)
    mock_result = _mock_full_pipeline_ner_response(normalized_input_str, expected_pretty_texts, expected_part_strs_list)
    monkeypatch.setattr(
        LinkerEntityRecognizer,
        "_bulk_recognize_entities_api_request",
        lambda _self, _inputs: {"results": [mock_result]},
    )
    doc = linker.link_by_paragraph(input_str, context_oref, type_filter="citation")
    resolved = doc.resolved_refs
    resolved_orefs = sorted(
        reduce(
            lambda a, b: a + b,
            [
                [match.ref] if not match.is_ambiguous else [inner_match.ref for inner_match in match.resolved_raw_refs]
                for match in resolved
            ],
            [],
        ),
        key=lambda x: x.normal(),
    )
    if len(expected_trefs) != len(resolved_orefs):
        print(f"Found {len(resolved_orefs)} refs instead of {len(expected_trefs)}")
        for matched_oref in resolved_orefs:
            print("-", matched_oref.normal())
    assert len(resolved_orefs) == len(expected_trefs)
    for expected_tref, matched_oref in zip(sorted(expected_trefs, key=lambda x: x), resolved_orefs):
        assert matched_oref == Ref(expected_tref)
    for match, expected_pretty_text, expected_part_strs in zip(
        resolved, expected_pretty_texts, expected_part_strs_list
    ):
        assert input_str[slice(*match.raw_entity.char_indices)] == match.raw_entity.text
        assert match.pretty_text == expected_pretty_text
        for part, expected_part_str in zip(match.raw_entity.raw_ref_parts, expected_part_strs):
            assert part.text == expected_part_str


@pytest.mark.parametrize(
    ("doc_text", "span_text", "expected_pretty_text"),
    [
        [
            "אסקה רב אשי בגמרא (לקמן ברכות יח, א) דמוטל עליו לקוברו",
            "בגמרא (לקמן ברכות יח, א",
            "בגמרא (לקמן ברכות יח, א)",
        ],
        # Same shape, with a trailing ":)" instead of just ")"
        [
            'גמ\' שמזונותן עליך. עיין ביצה (דף טו ע"ב רש"י ד"ה שמא יפשע:) עוד',
            'ביצה (דף טו ע"ב רש"י ד"ה שמא יפשע',
            'ביצה (דף טו ע"ב רש"י ד"ה שמא יפשע:)',
        ],
        # No delimiter nearby -> span is left untouched
        ["זה טקסט רגיל בלי סוגריים בסוף", "טקסט רגיל", "טקסט רגיל"],
        # Unclosed delimiter at the very end of the document -> no closing char to extend to, span is left untouched
        ["טקסט עם סוגריים (פתוח", "(פתוח", "(פתוח"],
        ["טקסט עם סוגריים [פתוח", "[פתוח", "[פתוח"],
    ],
)
def test_pretty_text_end_paren(doc_text, span_text, expected_pretty_text):
    doc = NEDoc(doc_text)
    start = doc_text.index(span_text)
    end = start + len(span_text)
    raw_ref = RawRef(doc.subspan(slice(start, end)), "he", [])
    resolved_ref = ResolvedRef(raw_ref, [], None)
    assert resolved_ref.pretty_text == expected_pretty_text


@pytest.fixture
def peninei_base_context_ref():
    return Ref("Peninei Halakhah, Family, Introduction")


@pytest.fixture
def context_mutation_applier(peninei_base_context_ref):
    attachments = []

    def _apply(mutations, append=True):
        node, original = attach_context_mutations(peninei_base_context_ref, mutations, append=append)
        attachments.append((node, original))

    yield _apply

    for node, original in reversed(attachments):
        restore_context_mutations(node, original)


@pytest.fixture
def seeded_terms():
    term_defs = [
        {"slug": "shulchan-arukh", "titles": [{"text": "Shulchan Arukh", "lang": "en", "primary": True}]},
        {"slug": "even-haezer", "titles": [{"text": "Even HaEzer", "lang": "en", "primary": True}]},
        {"slug": "dummy-title", "titles": [{"text": "Dummy Title", "lang": "en", "primary": True}]},
        {"slug": "dummy-title2", "titles": [{"text": "Dummy Title", "lang": "en", "primary": True}]},
        {"slug": "dummy-title3", "titles": [{"text": "Dummy Title", "lang": "en", "primary": True}]},
        {
            "slug": "yet-another-dummy-title",
            "titles": [{"text": "Yet Another Dummy Title", "lang": "en", "primary": True}],
        },
        {
            "slug": "yet-another-dummy-title2",
            "titles": [{"text": "Yet Another Dummy Title", "lang": "en", "primary": True}],
        },
    ]
    created_terms = _seed_non_unique_terms(term_defs)
    yield
    _cleanup_non_unique_terms(created_terms)


@pytest.fixture
def mutation_runner():
    def _run(ref_resolver, base_ref, raw_ref, context_ref, mutations, append=True):
        node, original = attach_context_mutations(base_ref, mutations, append=append)
        try:
            return ref_resolver.resolve_raw_ref(context_ref, raw_ref)
        finally:
            restore_context_mutations(node, original)

    return _run


@pytest.fixture
def context_mutation_node(peninei_base_context_ref):
    base_mutation = [
        {
            "op": "swap",
            "input_terms": ["valid-input"],
            "output_terms": ["valid-output"],
        }
    ]
    node, original = attach_context_mutations(peninei_base_context_ref, base_mutation)
    try:
        yield node
    finally:
        restore_context_mutations(node, original)


def test_context_mutations(seeded_terms, mutation_runner):
    base_context_ref = Ref("Peninei Halakhah, Family, Introduction")

    swap_mutation = {
        "op": "swap",
        "input_terms": ["dummy-title", "yet-another-dummy-title"],
        "output_terms": ["even-haezer", "shulchan-arukh"],
    }
    add_mutation = {
        "op": "add",
        "input_terms": ["shulchan-arukh"],
        "output_terms": ["even-haezer"],
    }

    swap_raw_ref, swap_context_ref, lang, _ = create_raw_ref_data(
        ["@Dummy Title", "@Yet Another Dummy Title", "#25", "#4"],
        context_tref=base_context_ref.normal(),
        lang="en",
    )
    add_raw_ref, add_context_ref, _, _ = create_raw_ref_data(
        ["@Shulchan Arukh", "#25", "#4"],
        context_tref=base_context_ref.normal(),
        lang="en",
    )
    assert swap_context_ref == base_context_ref
    assert add_context_ref == base_context_ref

    ref_resolver = library._build_ref_resolver("en")
    ref_resolver.reset_ibid_history()
    ref_resolver.set_thoroughness(ResolutionThoroughness.HIGH)

    swap_resolved = mutation_runner(ref_resolver, base_context_ref, swap_raw_ref, swap_context_ref, [swap_mutation])
    add_resolved = mutation_runner(ref_resolver, base_context_ref, add_raw_ref, add_context_ref, [add_mutation])

    assert not swap_resolved.is_ambiguous
    assert swap_resolved.ref == Ref("Shulchan Arukh, Even HaEzer 25:4")

    assert not add_resolved.is_ambiguous
    assert add_resolved.ref == Ref("Shulchan Arukh, Even HaEzer 25:4")


def test_context_mutation_schema_validation(context_mutation_node):
    node = context_mutation_node
    node.validate()

    node.ref_resolver_context_mutations = [
        {
            "op": "unsupported",
            "input_terms": ["valid-input"],
            "output_terms": ["valid-output"],
        }
    ]
    with pytest.raises(IndexSchemaError):
        node.validate()

    node.ref_resolver_context_mutations = [
        {
            "op": "swap",
            "input_terms": ["valid-input"],
            "output_terms": [],
        }
    ]
    node.validate()

    node.ref_resolver_context_mutations = [
        {
            "op": "add",
            "input_terms": ["valid-input"],
            "output_terms": ["valid-output"],
        }
    ]
    node.validate()


@pytest.mark.parametrize(
    ("input_addr_str", "AddressClass", "expected_sections"),
    [
        ['פ"ח', schema.AddressPerek, ([8, 88], [8, 88], [schema.AddressPerek, schema.AddressInteger])],
        ['מ"ד', schema.AddressTalmud, ([87], [88], [schema.AddressTalmud])],
        ['מ"ד.', schema.AddressTalmud, ([87], [87], [schema.AddressTalmud])],
        ['מ"ד ע"ב', schema.AddressTalmud, ([88], [88], [schema.AddressTalmud])],
        ['מ"ד', schema.AddressMishnah, ([4, 44], [4, 44], [schema.AddressMishnah, schema.AddressInteger])],
        ['פ"ק', schema.AddressPerek, ([1, 100], [1, 100], [schema.AddressPerek, schema.AddressPerek])],
        ['סוף פ"ה', schema.AddressPerek, ([5], [5], [schema.AddressPerek])],
        ['ריש פ"ה', schema.AddressPerek, ([5], [5], [schema.AddressPerek])],
    ],
)
def test_get_all_possible_sections_from_string(input_addr_str, AddressClass, expected_sections):
    exp_secs, exp2secs, exp_addrs = expected_sections
    sections, toSections, addr_classes = AddressClass.get_all_possible_sections_from_string("he", input_addr_str)
    sections = sorted(sections)
    toSections = sorted(toSections)
    assert sections == exp_secs
    assert toSections == exp2secs
    assert list(addr_classes) == exp_addrs


@pytest.mark.parametrize(
    ("raw_ref_params", "expected_section_slices"),
    [
        # [create_raw_ref_params('he', "בראשית א:א-ב", [0, 1, 3, 4, 5], [RPT.NAMED, RPT.NUMBERED, RPT.NUMBERED, RPT.RANGE_SYMBOL, RPT.NUMBERED]), (slice(1,3),slice(4,5))],  # standard case
        # [create_raw_ref_params('he', "א:א-ב", [0, 2, 3, 4], [RPT.NUMBERED, RPT.NUMBERED, RPT.RANGE_SYMBOL, RPT.NUMBERED]), (slice(0,2),slice(3,4))],  # only numbered sections
        # [create_raw_ref_params('he', "בראשית א:א-ב:א", [0, 1, 3, 4, 5, 7], [RPT.NAMED, RPT.NUMBERED, RPT.NUMBERED, RPT.RANGE_SYMBOL, RPT.NUMBERED, RPT.NUMBERED]), (slice(1,3),slice(4,6))],  # full sections and toSections
        # [create_raw_ref_params('he', "בראשית א:א", [0, 1, 3], [RPT.NAMED, RPT.NUMBERED, RPT.NUMBERED]), (None, None)],  # no ranged symbol
        # [create_raw_ref_params('he', 'ספר בראשית פרק יג פסוק א עד פרק יד פסוק ד', [slice(0, 2), slice(2, 4), slice(4, 6), 6, slice(7, 9), slice(9, 11)], [RPT.NAMED, RPT.NUMBERED, RPT.NUMBERED, RPT.RANGE_SYMBOL, RPT.NUMBERED, RPT.NUMBERED]), (slice(1,3), slice(4,6))],  # verbose range
    ],
)
def test_group_ranged_parts(raw_ref_params, expected_section_slices):
    lang, raw_ref_parts, span = raw_ref_params
    raw_ref = RawRef(span, lang, raw_ref_parts)
    exp_sec_slice, exp2sec_slice = expected_section_slices
    if exp_sec_slice is None:
        expected_raw_ref_parts = raw_ref_parts
    else:
        sections = raw_ref_parts[exp_sec_slice]
        toSections = sections[:]
        toSections[-(exp2sec_slice.stop - exp2sec_slice.start) :] = raw_ref_parts[exp2sec_slice]
        expected_ranged_raw_ref_parts = RangedRawRefParts(sections, toSections)
        expected_raw_ref_parts = (
            raw_ref_parts[: exp_sec_slice.start] + [expected_ranged_raw_ref_parts] + raw_ref_parts[exp2sec_slice.stop :]
        )
        ranged_raw_ref_parts = raw_ref.raw_ref_parts[exp_sec_slice.start]
        assert ranged_raw_ref_parts.sections == expected_ranged_raw_ref_parts.sections
        assert ranged_raw_ref_parts.toSections == expected_ranged_raw_ref_parts.toSections
        start_span = sections[0].span
        end_span = toSections[-1].span
        start_char, _ = start_span.range
        _, end_char = end_span.range
        full_span = start_span.doc.subspan(slice(start_char, end_char))
        assert ranged_raw_ref_parts.span.text == full_span.text
    assert expected_raw_ref_parts == raw_ref.raw_ref_parts


@pytest.mark.parametrize(
    ("context_tref", "match_title", "common_title", "expected_sec_cons"),
    [
        ["Gilyon HaShas on Berakhot 12b:1", "Tosafot on Berakhot", "Berakhot", (("Talmud", "Daf", 24),)],
        ["Berakhot 2a:1", "Berakhot", "Berakhot", (("Talmud", "Daf", 3), ("Integer", "Line", 1))],
    ],
)
def test_get_section_contexts(context_tref, match_title, common_title, expected_sec_cons):
    context_ref = Ref(context_tref)
    match_index = library.get_index(match_title)
    common_index = library.get_index(common_title)
    section_contexts = RefResolver._get_section_contexts(context_ref, match_index, common_index)
    if len(section_contexts) != len(expected_sec_cons):
        print(f"Found {len(section_contexts)} sec cons instead of {len(expected_sec_cons)}")
        for sec_con in section_contexts:
            print("-", sec_con)
    assert len(section_contexts) == len(expected_sec_cons)
    for i, (addr_str, sec_name, address) in enumerate(expected_sec_cons):
        assert section_contexts[i] == SectionContext(
            schema.AddressType.to_class_by_address_type(addr_str), sec_name, address
        )


def test_address_matches_section_context():
    r = Ref("Berakhot")
    sec_con = SectionContext(schema.AddressType.to_class_by_address_type("Talmud"), "Daf", 34)
    assert NumberedReferenceableBookNode(r.index_node).matches_section_context(sec_con)


@pytest.mark.parametrize(
    ("last_n_to_store", "trefs", "expected_title_len"),
    [
        [1, ("Job 1", "Job 2", "Job 3"), (1, 1, 1)],
        [1, ("Job 1", "Genesis 2", "Exodus 3"), (1, 1, 1)],
        [2, ("Job 1", "Genesis 2", "Exodus 3"), (1, 2, 2)],
    ],
)
def test_ibid_history(last_n_to_store, trefs, expected_title_len):
    ibid = IbidHistory(last_n_to_store)
    orefs = [Ref(tref) for tref in trefs]
    for i, (oref, title_len) in enumerate(zip(orefs, expected_title_len)):
        ibid.last_refs = oref
        end = i - len(orefs) + 1
        start = end - title_len
        end = None if end == 0 else end
        curr_refs = orefs[start:end]
        assert ibid._last_titles == [r.index.title for r in curr_refs]
        assert len(ibid._title_ref_map) == title_len
        for curr_ref in curr_refs:
            assert ibid._title_ref_map[curr_ref.index.title] == curr_ref


def test_ibid_history_keeps_most_recently_used_titles():
    ibid = IbidHistory(last_n_titles=2)
    for tref in ("Job 1", "Genesis 2", "Job 3", "Exodus 4"):
        ibid.last_refs = Ref(tref)
    # citing Job again made Genesis the least recently used title, so Exodus evicts Genesis, not Job
    assert ibid._last_titles == ["Job", "Exodus"]
    assert ibid.get_ref_by_title("Genesis") is None
    assert ibid.get_all_refs_by_recency() == [Ref("Exodus 4"), Ref("Job 3")]


class _RefStub:
    def __init__(self, title, book_level=False):
        self.index = type("IndexStub", (), {"title": title})()
        self._book_level = book_level

    def is_book_level(self):
        return self._book_level


class _PrefixMatchStub:
    def __init__(self, name, parts, title_prefix_len, book_level=False, title=None, relative=False, new_labels=True):
        from sefaria.model.linker.ref_part import RefPartType

        self.name = name
        self._parts = parts
        self.title_prefix_len = title_prefix_len
        self.new_labels = new_labels  # whether the match needed the new section-label parsing
        self.ref = _RefStub(title or name, book_level)
        part_type = RefPartType.RELATIVE if relative else RefPartType.NUMBERED
        self.raw_entity = type("RawRefStub", (), {"parts_to_match": [type("PartStub", (), {"type": part_type})()]})()

    def get_resolved_parts(self, exclude=None):
        return self._parts


@pytest.mark.parametrize(
    ("matches", "expected_names"),
    [
        # same parts resolved: shortest prefix wins
        [[_PrefixMatchStub("deut", ("a", "b"), 0), _PrefixMatchStub("gen", ("a", "b"), 1)], ["deut"]],
        # ties on prefix length stay ambiguous
        [[_PrefixMatchStub("x", ("a",), 1), _PrefixMatchStub("y", ("a",), 1)], ["x", "y"]],
        # a longer prefix is kept when it is the only reading of those parts
        [[_PrefixMatchStub("x", ("a",), 0), _PrefixMatchStub("y", ("b",), 2)], ["x", "y"]],
        # a bare title that only reaches whole books stays ambiguous (bare "במד'" is usually במדרש)
        [
            [_PrefixMatchStub("numbers", ("a",), 0, True), _PrefixMatchStub("middot", ("a",), 1, True)],
            ["numbers", "middot"],
        ],
    ],
)
def test_prefer_shortest_title_prefix(matches, expected_names):
    from sefaria.model.linker.ref_resolver import ResolvedRefPruner

    assert [m.name for m in ResolvedRefPruner.prefer_shortest_title_prefix(matches)] == expected_names


@pytest.mark.parametrize(
    ("matches", "expected_names"),
    [
        # "בפ"ג" in a Mishneh Torah commentary: the base text wins over the commentary itself
        [[_PrefixMatchStub("base", ("a",), 0), _PrefixMatchStub("self", ("a",), 0, title="Citing")], ["base"]],
        # a relative word (לעיל, לקמן) keeps the citing book
        [
            [
                _PrefixMatchStub("base", ("a",), 0, relative=True),
                _PrefixMatchStub("self", ("a",), 0, title="Citing", relative=True),
            ],
            ["base", "self"],
        ],
        # the citing book is kept when nothing else matches
        [[_PrefixMatchStub("self", ("a",), 0, title="Citing")], ["self"]],
        # a self-match that parsed before the new labels stays (e.g. "סימן תצ"ג" in Mishnah Berurah)
        [
            [
                _PrefixMatchStub("base", ("a",), 0),
                _PrefixMatchStub("self", ("a",), 0, title="Citing", new_labels=False),
            ],
            ["base", "self"],
        ],
    ],
)
def test_prefer_other_books_over_citing_book(matches, expected_names, monkeypatch):
    from sefaria.model.linker.ref_resolver import ResolvedRefPruner

    monkeypatch.setattr(ResolvedRefPruner, "_needs_new_section_labels", staticmethod(lambda match: match.new_labels))
    book_context_ref = type("BookContextStub", (), {"index": type("IndexStub", (), {"title": "Citing"})()})()
    kept = ResolvedRefPruner.prefer_other_books_over_citing_book(matches, book_context_ref)
    assert [m.name for m in kept] == expected_names


@pytest.mark.parametrize(
    ("crrd_params",),
    [
        [[["@ויקרא", "#י", "#י”ב"]]],  # no change in inds
        [[["@ויקרא", "#י", "0<b>", "#י”ב", "0</b>"]]],
    ],
)
def test_map_new_indices(crrd_params):
    # unnorm data
    raw_ref, _, lang, _ = crrd(*crrd_params)
    text = raw_ref.text
    linker = library.get_linker(lang)
    doc = NEDoc(text)
    indices = raw_ref.char_indices
    part_indices = [p.char_indices for p in raw_ref.raw_ref_parts]
    print_spans(raw_ref)

    # norm data
    n = linker.get_ner()._normalizer
    norm_text = n.normalize(text)
    norm_doc = NEDoc(norm_text)
    norm_part_indices = n.norm_to_unnorm_indices(text, part_indices, reverse=True)
    norm_part_spans = [norm_doc.subspan(slice(s, e)) for (s, e) in norm_part_indices]
    norm_part_char_inds = []
    for span in norm_part_spans:
        start, end = span.range
        norm_part_char_inds += [slice(start, end)]

    part_types = [part.type for part in raw_ref.raw_ref_parts]
    raw_encoded_part_list = EncodedPart.convert_to_raw_encoded_part_list(
        lang, norm_text, norm_part_char_inds, part_types
    )
    norm_crrd_params = crrd_params[:]
    norm_crrd_params[0] = raw_encoded_part_list
    norm_raw_ref, _, _, _ = crrd(*norm_crrd_params)

    # test
    assert norm_raw_ref.text == norm_text.strip()
    norm_raw_ref.map_new_char_indices(doc, indices)
    norm_raw_ref.map_new_part_char_indices(part_indices)
    assert norm_raw_ref.text == raw_ref.text
    for norm_part, part in zip(norm_raw_ref.raw_ref_parts, raw_ref.raw_ref_parts):
        assert norm_part.text == part.text


@pytest.mark.parametrize(
    ("resolver_data", "is_ambiguous"),
    [
        [crrd(["@שמות", "#א", "#ב"]), False],  # not ambiguous
        [crrd(["@ירושלמי", "@ברכות", "#יג ע״א"]), True],  # ambiguous
    ],
)
def test_linker_output_validate(resolver_data, is_ambiguous):
    resolved_ref = get_matches_from_resolver_data(resolver_data)
    doc = LinkedDoc("", [resolved_ref], [], [])
    spans = _extract_debug_spans(doc)
    for span in spans:
        assert span["ambiguous"] == is_ambiguous
    validation_text = (
        Ref("Genesis 1:1").text(direction="ltr", vtitle="Tanakh: The Holy Scriptures, published by JPS").text
    )
    validation_spans = [span | {"charRange": [0, len(validation_text)], "text": validation_text} for span in spans]
    pkey_data = {
        "ref": "Genesis 1:1",
        "versionTitle": "Tanakh: The Holy Scriptures, published by JPS",
        "language": "en",
        "spans": validation_spans,
    }
    existing = LinkerOutput().load({key: pkey_data[key] for key in LinkerOutput.pkeys})
    if existing:
        pkey_data["_id"] = existing._id
    assert LinkerOutput(pkey_data)._validate()


@pytest.mark.parametrize(
    ("input_addr_str", "AddressClass", "expected_sections"),
    [
        # a lone vav ("and") prefix is stripped for Integer / Talmud continuations
        ["ולו", schema.AddressInteger, [36]],
        ["ולו א", schema.AddressTalmud, [71]],
        ["וקסז", schema.AddressSiman, [167]],
        # other prefixes are still not stripped for AddressInteger
        ["בכ", schema.AddressInteger, []],
    ],
)
def test_get_all_possible_sections_from_string_strip_vav(input_addr_str, AddressClass, expected_sections):
    sections, _, _ = AddressClass.get_all_possible_sections_from_string("he", input_addr_str, strip_prefixes=True)
    assert sorted(set(sections)) == expected_sections
