"""The siddur section map and resolve_switch (sefaria/helper/siddur_map.py)."""

import importlib.util
import json
import re

import pytest

from sefaria.helper import siddur as siddur_helper
from sefaria.helper import siddur_map
from sefaria.system.exceptions import InputError

CHECKER_PATH = siddur_map.MAP_PATH.parent / "check_section_map.py"

SEFARD = "Siddur Sefard"
EDOT = "Siddur Edot HaMizrach"
CHABAD = "Weekday Siddur Chabad"
KOREN = "The Koren Shalem Siddur; Ashkenaz"


@pytest.fixture(scope="module")
def checker():
    """The map's own checker, whose Map.resolve is the rule resolve_path ports."""
    spec = importlib.util.spec_from_file_location("check_section_map", CHECKER_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with open(siddur_map.MAP_PATH, encoding="utf-8") as f:
        return module.Map(json.load(f))


@pytest.fixture(scope="module")
def smap():
    return siddur_map.get_map()


def resolve(smap, ref, target):
    """resolve_path on a checker-style ref: a section, optionally followed by a paragraph N or N-M."""
    n = siddur_map.norm(ref)
    if any(n == siddur_map.norm(p["ref"]) for poss in smap.positions.values() for p in poss):
        return smap.resolve_path(n, None, target)
    m = re.match(r"^(.*?)(?: (\d+)(?:-\d+)?)?$", n)
    return smap.resolve_path(m.group(1), int(m.group(2)) if m.group(2) else None, target)


# --- the map file -------------------------------------------------------------------------------


def test_map_is_loaded_once(smap):
    assert siddur_map.get_map() is smap


def test_map_and_dict_list_the_same_seven_books_with_the_same_nusach(smap):
    assert {t: b["nusach"] for t, b in smap.books.items()} == {
        t: e["nusach"] for t, e in siddur_helper.SIDDUR_BOOKS.items()
    }
    with open(siddur_map.MAP_PATH, encoding="utf-8") as f:
        nusachim = json.load(f)["nusachim"]
    for key, entry in nusachim.items():
        assert sorted(entry["books"]) == sorted(siddur_helper.books_for_nusach(key)), key


# --- the port matches the checker ---------------------------------------------------------------


def test_port_matches_the_checker_for_every_position_and_paragraph_anchor(checker, smap):
    compared = 0
    for source, poss in smap.positions.items():
        for p in poss:
            refs = [p["ref"]] + [f"{p['ref']} {start}" for start, *_ in p.get("segAnchors") or []]
            for ref in refs:
                for target in smap.books:
                    want_ref, want_how = checker.resolve(ref, target)
                    got_ref, got_how = resolve(smap, ref, target)
                    assert got_how == want_how, (ref, target)
                    if want_how != siddur_map.SAME:
                        assert got_ref == want_ref, (ref, target)
                    compared += 1
    assert compared > 8000


# --- the rule, case by case ---------------------------------------------------------------------


def test_a_prayer_both_books_have(smap):
    assert resolve(smap, "Siddur Sefard, Upon Arising, Upon Entering Synagogue", "Siddur Ashkenaz") == (
        "Siddur Ashkenaz, Weekday, Shacharit, Preparatory Prayers, Ma Tovu",
        "prayer",
    )


def test_a_prayer_starting_partway_through_a_section(smap):
    # "Introductory Prayers" opens with one prayer; Petichat Eliyahu starts at paragraph 13.
    section = "Siddur Sefard, Upon Arising, Introductory Prayers"
    assert resolve(smap, f"{section} 13", EDOT) == (
        "Siddur Edot HaMizrach, Weekday Shacharit, Petichat Eliyahu",
        "prayer",
    )
    assert resolve(smap, f"{section} 14-15", EDOT)[1] == "prayer"
    assert resolve(smap, f"{section} 12", EDOT)[1] == "fallback"


def test_a_prayer_the_target_lacks_follows_the_fallback(smap):
    assert resolve(smap, "Siddur Sefard, Upon Arising, Introductory Prayers", CHABAD) == (
        "Weekday Siddur Chabad, Shacharit, Tefillin",
        "fallback",
    )


def test_a_prayer_the_target_lacks_lands_at_the_service_start(smap):
    assert resolve(smap, "Siddur Sefard, Upon Arising, Tefilin", "Shabbat Siddur Sefard Linear") == (
        "Shabbat Siddur Sefard Linear, The Morning Prayers, Upon Arising in the Morning",
        "service",
    )


def test_a_ref_outside_every_map_lands_on_the_book(smap):
    assert smap.resolve_path("Genesis 1", None, SEFARD) == (SEFARD, "book")
    assert smap.resolve_path("Siddur Sefard, No Such Section", None, EDOT) == (EDOT, "book")


def test_a_section_with_no_anchor_lands_on_the_book(smap):
    assert resolve(smap, "The Koren Shalem Siddur; Ashkenaz, Guide to the Reader", SEFARD) == (SEFARD, "book")


def test_the_same_book_as_source_and_target(smap):
    assert resolve(smap, "Siddur Sefard, Weekday Mincha, Korbanot 3", SEFARD)[1] == "same"


def test_a_title_with_a_stray_space(smap):
    stored = "Siddur Sefard, Additional Prayers , Thirteen Principles"
    for ref in (stored, "Siddur Sefard, Additional Prayers, Thirteen Principles", stored.replace(" ", "_")):
        assert resolve(smap, ref, SEFARD)[1] == "same"
        assert resolve(smap, ref, EDOT) == resolve(smap, stored, EDOT)


def test_a_stored_ref_is_returned_in_its_stored_form(smap):
    # Refs in the map keep the library's stray spaces; resolve returns them as stored.
    assert resolve(smap, "The Koren Shalem Siddur; Ashkenaz, Weekdays, Readings after the Service", SEFARD) == (
        "Siddur Sefard, Additional Prayers , Six Rememberances",
        "prayer",
    )


def test_a_parent_node_matches_its_first_child(smap):
    assert smap.resolve_path("Siddur Sefard, Upon Arising", None, EDOT) == resolve(
        smap, smap.positions[SEFARD][0]["ref"], EDOT
    )


# --- resolve_switch input checks (no database needed) -------------------------------------------


@pytest.mark.parametrize("target", ["Rabbi Sacks on Siddur", "Genesis", "", None])
def test_a_target_not_offered_is_an_input_error(target):
    with pytest.raises(InputError):
        siddur_map.resolve_switch("Siddur Sefard, Weekday Mincha, Korbanot", target)


@pytest.mark.parametrize("ref", ["", None, "   "])
def test_a_missing_ref_is_an_input_error(ref):
    with pytest.raises(InputError):
        siddur_map.resolve_switch(ref, SEFARD)


def test_a_ref_that_does_not_parse_is_an_input_error():
    with pytest.raises(InputError):
        siddur_map.resolve_switch("No Such Book At All 4:5", SEFARD)


# --- against the library (corpus job) -----------------------------------------------------------


def _ref_or_skip(tref):
    from sefaria.model.text import Ref

    try:
        return Ref(tref)
    except InputError:
        return None


@pytest.mark.needs_corpus
def test_every_map_ref_is_a_real_ref(smap):
    """Every non-null ref in the map parses. Refs whose book or section this database lacks are
    skipped and counted: the public dump's linears and Chabad have older schemas than production."""
    refs = {r for p in smap.prayers.values() for r in p["refs"].values() if r}
    refs |= {r for b in smap.books.values() for r in (b.get("services") or {}).values() if r}
    refs |= {p["ref"] for poss in smap.positions.values() for p in poss}
    skipped = sorted(r for r in refs if _ref_or_skip(r) is None)
    present_books = {t for t in smap.books if _ref_or_skip(t) is not None}
    assert SEFARD in present_books, "the corpus database has no Siddur Sefard"
    # Every ref of a book the database holds must parse, bar the sections it lacks.
    print(f"\n{len(skipped)} of {len(refs)} map refs skipped (not in this database)")
    for r in skipped[:40]:
        print("  skipped:", r)
    sefard_skipped = [r for r in skipped if r.startswith(SEFARD + ",")]
    assert not sefard_skipped, sefard_skipped


def test_shema_lands_on_the_shema_verse_not_the_top_of_its_blessings(smap):
    # Koren keeps Shema and its blessings in one 50-paragraph section; the verse is paragraph 23.
    shema = "Siddur Ashkenaz, Weekday, Shacharit, Blessings of the Shema, Shema"
    assert resolve(smap, shema, KOREN) == (f"{KOREN}, Weekdays, Blessings of the Shema 23", "prayer")
    assert resolve(smap, shema, SEFARD) == ("Siddur Sefard, Weekday Shacharit, The Shema 20", "prayer")
    assert resolve(smap, shema, EDOT) == ("Siddur Edot HaMizrach, Weekday Shacharit, The Shema 11", "prayer")
    assert resolve(smap, shema, CHABAD) == ("Weekday Siddur Chabad, Shacharit, Blessings of the Shema 10", "prayer")
    # Back the other way, from inside Koren's section: before the verse is the blessings, from it on is Shema.
    assert resolve(smap, f"{KOREN}, Weekdays, Blessings of the Shema 5", "Siddur Ashkenaz") == (
        "Siddur Ashkenaz, Weekday, Shacharit, Blessings of the Shema, Barchu",
        "prayer",
    )
    assert resolve(smap, f"{KOREN}, Weekdays, Blessings of the Shema 26", "Siddur Ashkenaz") == (shema, "prayer")


def test_shabbat_shema_lands_on_the_shema_verse(smap):
    shema = "Siddur Ashkenaz, Shabbat, Shacharit, Blessings of the Shema, Shema"
    assert resolve(smap, shema, KOREN) == (f"{KOREN}, Shabbat, Blessings of the Shema 38", "prayer")
    assert resolve(smap, shema, SEFARD) == ("Siddur Sefard, Shabbat Morning Services, Shema & Blessings 21", "prayer")


@pytest.mark.needs_corpus
def test_switch_lands_on_the_same_prayer():
    assert siddur_map.resolve_switch("Siddur Sefard, Upon Arising, Upon Entering Synagogue 2", "Siddur Ashkenaz") == (
        "Siddur Ashkenaz, Weekday, Shacharit, Preparatory Prayers, Ma Tovu",
        "prayer",
    )


@pytest.mark.needs_corpus
def test_switch_reads_a_paragraph_anchor():
    assert siddur_map.resolve_switch("Siddur Sefard, Upon Arising, Introductory Prayers 13", EDOT)[1] == "prayer"
    assert siddur_map.resolve_switch("Siddur_Sefard,_Upon_Arising,_Introductory_Prayers.13", EDOT)[1] == "prayer"


@pytest.mark.needs_corpus
def test_switch_same_book_returns_the_readers_ref():
    ref = "Siddur Sefard, Weekday Mincha, Korbanot 3"
    assert siddur_map.resolve_switch(ref, SEFARD) == (ref, "same")


def test_a_deeper_ref_lands_with_its_section_in_the_port_but_not_the_checker(checker):
    # The gap the port fixes: the checker reads a trailing paragraph only as N or N-M.
    assert checker.resolve("Siddur Sefard, Shabbat Mincha, Pirkei Avot 2:3", EDOT) == (EDOT, "book")


@pytest.mark.needs_corpus
def test_switch_a_deeper_ref_lands_with_its_section():
    assert siddur_map.resolve_switch("Siddur Sefard, Shabbat Mincha, Pirkei Avot 2:3", EDOT) == (
        "Siddur Edot HaMizrach, Mishna Study for Shabbat, Pirkei Avot",
        "prayer",
    )


@pytest.mark.needs_corpus
def test_switch_from_outside_the_siddurim_lands_on_the_book():
    assert siddur_map.resolve_switch("Genesis 1:1", SEFARD) == (SEFARD, "book")


@pytest.mark.needs_corpus
def test_every_returned_ref_opens_as_a_text(smap):
    """No result other than `book` is a parent schema node, for every Siddur Sefard position."""
    from sefaria.model.text import Ref

    for p in smap.positions[SEFARD]:
        if _ref_or_skip(p["ref"]) is None:
            continue
        for target in smap.books:
            ref, how = siddur_map.resolve_switch(p["ref"], target)
            if how == "book" or _ref_or_skip(ref) is None:
                continue
            assert not Ref(ref).index_node.has_children(), (p["ref"], target, ref)
