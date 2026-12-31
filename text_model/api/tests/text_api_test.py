"""`/api/tm/passage/<ref>` and `/api/tm/versions/<ref>` against the old endpoints, in one process on Postgres.

    SEFARIA_TEXT_BACKEND=postgres python -m pytest text_model/api/tests/text_api_test.py -q -p no:cacheprovider

The truth is what the OLD endpoints answer (Django's test client): `/api/v3/texts/<ref>` with the parameters
reader-next sends, `/api/texts/<ref>` for an empty address, `/api/ref/<ref>` for a ref above section level and
`/api/texts/versions/<ref>`. Nothing is written.
"""

import pytest

from text_model.api.text import VERSION_FIELDS

pytestmark = pytest.mark.django_db

OLD_PARAMS = {
    "version": ["primary", "translation"],
    "fill_in_missing_segments": "1",
    "return_format": "wrap_all_entities",
}

# reader-next/fixtures/api/manifest.json (one ref per book type) and the edge cases of the brief
MANIFEST_REFS = [
    "Genesis 1",
    "Genesis 1:1-5",
    "Psalms 23",
    "Isaiah 40",
    "Song of Songs 1",
    "Onkelos Genesis 1",
    "Berakhot 2a",
    "Berakhot 2a:1-5",
    "Berakhot 2a-3b",
    "Jerusalem Talmud Berakhot 1:1",
    "Mishnah Berakhot 1",
    "Tosefta Berakhot 1",
    "Pirkei Avot 1",
    "Rashi on Genesis 1:1",
    "Rashi on Berakhot 2a:1",
    "Tosafot on Berakhot 2a:1",
    "Ramban on Genesis 1:1",
    "Mishneh Torah, Foundations of the Torah 1",
    "Shulchan Arukh, Orach Chayim 1",
    "Mishnah Berurah 1",
    "Kitzur Shulchan Arukh 1",
    "Arukh HaShulchan, Orach Chaim 1",
    "Siddur Ashkenaz, Weekday, Shacharit, Preparatory Prayers, Modeh Ani",
    "Pesach Haggadah, Kadesh",
    "Zohar, Bereshit 1",
    "Sefer Yetzirah 1",
    "Bereshit Rabbah 1",
    "Sefer HaChinukh 1",
    "Guide for the Perplexed, Part 1 1",
    "Kuzari 1:1",
    "Teshuvot haRashba part I 98",
    "Ben Sira 1",
    "On the Account of the World's Creation 1",
    "Peri Megadim on Orach Chayim, Mishbezot Zahav 1:1",
]
EDGE_REFS = [
    "Genesis 1:30-2:3",  # a range across sections
    "Rashi on Genesis 1:31:1-2:2:1",  # a commentary range across chapters
    "Berakhot 2",  # a daf without its amud: a span of two sections
    "Genesis 50",  # the last section: no next
    "Genesis 1:3",  # one segment
    "Zohar, Bereshit 2",  # numbering continued from the section before (index_offsets_by_depth)
    "Pesach Haggadah, Magid, Ha Lachma Anya",  # depth 1 inside a complex text: neighbours are other nodes
    "Jastrow, אַבָּא I 1",  # dictionary entries
    "Klein Dictionary, אָב ᴵ",
]
# a ref above section level: answered with its first section with text
SUPER_REFS = [
    "Genesis",
    "Rashi on Genesis",
    "Rashi on Genesis 1",
    "Arukh HaShulchan, Orach Chaim",
    "Pesach Haggadah",
    "Zohar",
    "Siddur Ashkenaz",
    # the manifest's commentary refs name a daf or a siman, above the section (a comment group) the reader opens
    "Rashi on Berakhot 2a",
    "Tosafot on Berakhot 2a",
    "Peri Megadim on Orach Chayim, Mishbezot Zahav 1",
]
# an address the library knows with no text in any version
EMPTY_REFS = ["Rashi on Genesis 1:3", "Genesis 1:35", "Genesis 50:27", "Rashi on Genesis 50:26:1"]
UNKNOWN_REFS = ["Genesis 51", "No Such Book 3", "Jastrow, notaword"]

COMPARED_FIELDS = (
    ("ref", "ref"),
    ("heRef", "heRef"),
    ("sectionRef", "sectionRef"),
    ("heSectionRef", "heSectionRef"),
    ("sections", "sections"),
    ("toSections", "toSections"),
    ("isSpanning", "isSpanning"),
    ("next", "next"),
    ("prev", "prev"),
    ("book", "book"),
    ("indexTitle", "indexTitle"),
    ("heIndexTitle", "heIndexTitle"),
    ("categories", "categories"),
    ("primaryCategory", "primary_category"),
    ("isComplex", "isComplex"),
    ("isDependant", "isDependant"),
    ("collectiveTitle", "collectiveTitle"),
    ("textDepth", "textDepth"),
    ("sectionNames", "sectionNames"),
    ("addressTypes", "addressTypes"),
)


def leaves(tree):
    """The leaves of a jagged array in reading order."""
    if isinstance(tree, list):
        for child in tree:
            yield from leaves(child)
    else:
        yield tree


def old_slots(old):
    """The two versions of an old answer in the roles reader-next gives them (src/lib/text/model.ts pickVersion)."""
    versions = old["versions"]
    primary = next((v for v in versions if v.get("isPrimary")), None) or next(
        (v for v in versions if v.get("isSource")), None
    )
    translation = next((v for v in versions if not v.get("isPrimary")), None)
    return {"primary": primary, "translation": translation}


def meta(version):
    return {name: version.get(name, "") for name in VERSION_FIELDS}


def assert_same_versions(old_list, new_list, ranged):
    """The same versions in the same order. For a ranged ref the old endpoints list the versions with text anywhere
    in the sections the range touches (the MongoDB query cannot look inside a section); the new ones list those with
    text in the range itself: the same order, without the ones that have nothing there."""
    old_metas, new_metas = [meta(v) for v in old_list], [meta(v) for v in new_list]
    if not ranged:
        assert new_metas == old_metas
        return
    assert new_metas
    assert [m for m in old_metas if m in new_metas] == new_metas


def assert_same_passage(old, new):
    for new_name, old_name in COMPARED_FIELDS:
        assert new[new_name] == old[old_name], new_name
    slots = old_slots(old)
    for slot, version in slots.items():
        if version is None:
            assert slot not in new["versions"]
            continue
        assert meta(new["versions"][slot]) == meta(version), slot
        assert new["versions"][slot]["key"] == f"{version['languageFamilyName']}|{version['versionTitle']}"
        # the same strings in the same order (the old answer pads gaps with "", the new one lists what has text)
        old_strings = [s for s in leaves(version["text"]) if s]
        new_strings = [s[slot] for s in new["segments"] if s.get(slot)]
        assert new_strings == old_strings, slot
    assert_same_versions(old["available_versions"], new["availableVersions"], "-" in new["ref"].split(" ")[-1])
    old_alts = [a for a in leaves(old.get("alts") or []) if a]
    new_alts = [s["alt"] for s in new["segments"] if "alt" in s]
    assert new_alts == old_alts
    assert len(new["warnings"]) == len(old["warnings"])


def assert_segments_addressed(new):
    """Every segment names a segment-level ref inside the passage, with its address and section, in reading order."""
    from sefaria.model import Ref

    whole = Ref(new["ref"])
    seen = []
    for segment in new["segments"]:
        oref = Ref(segment["ref"])
        assert oref.normal() == segment["ref"]
        assert oref.is_segment_level()
        assert whole.contains(oref)
        assert oref.normal_sections() == segment["address"]
        assert oref.section_ref().normal() == segment["sectionRef"]
        seen.append(oref)
    assert all(a.precedes(b) for a, b in zip(seen, seen[1:]))


@pytest.mark.parametrize("ref", MANIFEST_REFS + EDGE_REFS)
def test_passage_equals_the_old_texts_answer(api, ref):
    status, old = api.get(f"/api/v3/texts/{ref}", **OLD_PARAMS)
    assert status == 200, old
    status, new = api.get(f"/api/tm/passage/{ref}")
    assert status == 200, new
    assert "empty" not in new
    assert "asked" not in new
    assert_same_passage(old, new)
    assert_segments_addressed(new)


@pytest.mark.parametrize(
    ("ref", "primary", "translation"),
    [
        ("Genesis 1", "hebrew|Tanach with Ta'amei Hamikra", "english|The Koren Jerusalem Bible"),
        ("Genesis 1", "primary", "german"),
        ("Genesis 1", "source", "translation"),
        ("Genesis 1", "primary", "english|No Such Version"),
        ("Berakhot 2a", "primary", "english|William Davidson Edition - English"),
        ("Rashi on Genesis 1:1", "primary", "english"),
        ("Mishnah Berakhot 1", "hebrew", "english"),
    ],
)
def test_passage_version_choice_is_the_old_endpoints(api, ref, primary, translation):
    status, old = api.get(f"/api/v3/texts/{ref}", **{**OLD_PARAMS, "version": [primary, translation]})
    assert status == 200, old
    status, new = api.get(f"/api/tm/passage/{ref}", primary=primary, translation=translation)
    assert status == 200, new
    assert_same_passage(old, new)


def test_passage_without_filling_gaps(api):
    ref = "Genesis 1"
    params = {"version": ["primary", "english|The Rashi chumash, Metsudah Publications, 2009"]}
    status, old = api.get(f"/api/v3/texts/{ref}", **{**OLD_PARAMS, **params, "fill_in_missing_segments": "0"})
    assert status == 200
    status, new = api.get(f"/api/tm/passage/{ref}", primary="primary", translation=params["version"][1], fill="0")
    assert status == 200
    assert_same_passage(old, new)


@pytest.mark.parametrize("ref", SUPER_REFS)
def test_ref_above_section_level_is_answered_with_its_first_section(api, ref):
    status, old = api.get(f"/api/ref/{ref}")
    assert status == 200
    first = old["navigation_refs"]["first_available_section_ref"]
    status, new = api.get(f"/api/tm/passage/{ref}")
    assert status == 200, new
    assert new["ref"] == first
    assert new["asked"] == old["normalized"]
    # and it is that section's whole answer
    status, section = api.get(f"/api/tm/passage/{first}")
    assert {k: v for k, v in new.items() if k != "asked"} == section


@pytest.mark.parametrize("ref", EMPTY_REFS)
def test_address_without_text_is_an_explicit_empty_answer(api, ref):
    status, old = api.get(f"/api/v3/texts/{ref}", **OLD_PARAMS)
    assert status == 404
    assert "We have no text" in old["error"]
    status, new = api.get(f"/api/tm/passage/{ref}")
    assert status == 200, new
    assert new["empty"] is True
    assert "segments" not in new
    # what reader-next asked the v1 texts endpoint for: the section, whether it has text, its neighbours with text
    status, v1 = api.get(f"/api/texts/{ref}", commentary="0", pad="0")
    assert status == 200
    assert new["sectionRef"] == v1["sectionRef"]
    assert new["prev"] == v1["prev"]
    assert new["next"] == v1["next"]
    assert new["sectionHasText"] == any(leaves([v1["text"], v1["he"]]))


@pytest.mark.parametrize("ref", UNKNOWN_REFS)
def test_unknown_ref_is_a_404(api, ref):
    status, new = api.get(f"/api/tm/passage/{ref}")
    assert status == 404
    assert new["code"] == "not_found"
    assert new["error"]
    status, new = api.get(f"/api/tm/versions/{ref}")
    assert status == 404
    assert new["code"] == "not_found"


def test_post_is_refused(api):
    response = api.client.post("/api/tm/passage/Genesis 1")
    assert response.status_code == 405


@pytest.mark.parametrize(
    "ref",
    ["Genesis", "Genesis 1", "Genesis 1:1", "Berakhot", "Berakhot 2a:1", "Rashi on Genesis", "Rashi on Genesis 1:1:1"]
    + ["Pesach Haggadah", "Pesach Haggadah, Kadesh 1", "Zohar, Bereshit 1", "Genesis 1:30-2:3"],
)
def test_versions_are_the_old_list(api, ref):
    status, old = api.get(f"/api/texts/versions/{ref}")
    assert status == 200
    status, new = api.get(f"/api/tm/versions/{ref}")
    assert status == 200, new
    assert_same_versions(old, new["versions"], "-" in ref.split(" ")[-1])
    assert all("text" not in v for v in new["versions"])


@pytest.mark.parametrize("ref", ["Genesis 1:1", "Genesis 1:1-3", "Berakhot 2a:1", "Rashi on Genesis 1:1", "Genesis 1"])
def test_translations_with_text_are_the_old_list(api, ref):
    status, old = api.get(f"/api/v3/texts/{ref}", version="translation|all", fill_in_missing_segments="0")
    assert status == 200
    old_versions = [v for v in old["versions"] if not v.get("isSource")]
    status, new = api.get(f"/api/tm/versions/{ref}", role="translation", text="1")
    assert status == 200, new
    assert [meta(v) for v in new["versions"]] == [meta(v) for v in old_versions]
    for mine, theirs in zip(new["versions"], old_versions):
        assert mine["text"] == [s for s in leaves(theirs["text"]) if s]


def test_passage_reads_few_statements():
    """One version statement, the cells, the strings, the neighbours (the structure is kept per process)."""
    from sefaria.model import Ref
    from text_model.api.text import build_passage
    from text_model.repository import library_docs

    build_passage(Ref("Genesis 2"))
    reader = library_docs.Reader()
    build_passage(Ref("Genesis 1"), reader=reader)
    assert reader.statements <= 4


# ---------------------------------------------------------------------------------------------------------------------
# the translations page (`/api/tm/translations/<lang>` against `/api/texts/translations/<lang>`)
# ---------------------------------------------------------------------------------------------------------------------

# English and Hebrew bundle the commentaries of one commentator; the others list every text
TRANSLATION_LANGUAGES = ["en", "he", "de", "fr", "es", "ru", "ar", "pt", "it", "yi", "fi", "pl", "eo"]


def translations_read_part(old):
    """Of the old answer, what reader-next reads (`RawTranslationItem`: `title`, `url`, `order[0]`)."""
    return {
        corpus: {
            category: [
                {"title": t["title"], "url": t["url"], **({"order": t["order"][0]} if t.get("order") else {})}
                for t in texts
            ]
            for category, texts in categories.items()
        }
        for corpus, categories in old.items()
    }


@pytest.mark.parametrize("lang", TRANSLATION_LANGUAGES)
def test_translations_page_is_the_old_list(api, lang):
    status, old = api.get(f"/api/texts/translations/{lang}")
    assert status == 200 and isinstance(old, dict), old
    status, new = api.get(f"/api/tm/translations/{lang}")
    assert status == 200, new
    assert new["lang"] == lang
    assert new["corpora"] == translations_read_part(old)
    # the same order inside each category (dict equality above ignores only the order of corpora and categories)
    for corpus, categories in new["corpora"].items():
        for category, texts in categories.items():
            assert [t["title"] for t in texts] == [t["title"] for t in old[corpus][category]]


def test_translations_page_bundles_commentaries_in_english_only():
    from text_model.api.text import build_translations

    en, de = build_translations("en"), build_translations("de")
    urls = [t["url"] for categories in en["corpora"].values() for texts in categories.values() for t in texts]
    assert any(u.startswith("/texts/") for u in urls)
    assert all("?ven=" in t["url"] for c in de["corpora"].values() for texts in c.values() for t in texts)
    assert {k for c in en["corpora"].values() for texts in c.values() for t in texts for k in t} <= {
        "title",
        "url",
        "order",
    }


def test_translations_page_of_an_unknown_language_is_empty(api):
    status, new = api.get("/api/tm/translations/xx")
    assert status == 200 and new == {"lang": "xx", "corpora": {}}


# ---------------------------------------------------------------------------------------------------------------------
# a random segment (`/api/tm/random` against `/api/texts/random`)
# ---------------------------------------------------------------------------------------------------------------------


def assert_segment_with_text(api, tref, book):
    from sefaria.model import Ref

    oref = Ref(tref)
    assert oref.normal() == tref and oref.is_segment_level(), tref
    assert oref.index.title == book
    status, old = api.get(f"/api/texts/{oref.url()}", commentary="0", context="0", pad="0")
    assert status == 200 and "error" not in old, (tref, old)
    assert any(s for s in leaves([old.get("text"), old.get("he")]) if isinstance(s, str)), tref


def test_old_random_is_a_redirect_to_a_segment(api):
    response = api.client.get("/api/texts/random")
    assert response.status_code == 302 and response["Location"].startswith("/api/texts/")


@pytest.mark.parametrize("seed", range(25))
def test_random_segment_has_text(api, seed):
    import random

    from text_model.api.text import build_random

    answer = build_random(rng=random.Random(seed))
    assert set(answer) == {"ref", "book", "sections"}
    assert_segment_with_text(api, answer["ref"], answer["book"])


@pytest.mark.parametrize(
    ("params", "books"),
    [
        ({"titles": "Genesis|Berakhot"}, {"Genesis", "Berakhot"}),
        ({"titles": "Zohar"}, {"Zohar"}),
        ({"titles": "Pesach Haggadah"}, {"Pesach Haggadah"}),
        ({"categories": "Talmud"}, None),
    ],
)
def test_random_segment_within_books(api, params, books):
    from sefaria.model import library

    for _ in range(5):
        status, answer = api.get("/api/tm/random", **params)
        assert status == 200, answer
        if books:
            assert answer["book"] in books
        else:
            assert library.get_index(answer["book"]).get_primary_category() == "Talmud"
        assert_segment_with_text(api, answer["ref"], answer["book"])


def test_random_is_not_cached_and_unknown_books_are_404(api):
    response = api.client.get("/api/tm/random")
    assert response.status_code == 200 and response["Cache-Control"] == "no-store"
    status, body = api.get("/api/tm/random", titles="No Such Book")
    assert status == 404 and body["code"] == "not_found"
