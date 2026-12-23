"""The one dict of siddurim (SIDDUR_BOOKS)."""

import pytest

import sefaria.model as model
from sefaria.helper import siddur as siddur_helper
from sefaria.helper.siddur import NUSACH_KEYS


def test_every_book_has_a_known_nusach():
    for title, entry in siddur_helper.SIDDUR_BOOKS.items():
        assert entry["nusach"] in NUSACH_KEYS, title


def test_every_nusach_has_books_in_order():
    for nusach in NUSACH_KEYS:
        books = siddur_helper.books_for_nusach(nusach)
        assert books, nusach
        assert [siddur_helper.SIDDUR_BOOKS[t]["order"] for t in books] == list(range(len(books)))


def test_seven_books_with_the_plans_nusach():
    assert {t: e["nusach"] for t, e in siddur_helper.SIDDUR_BOOKS.items()} == {
        "The Koren Shalem Siddur; Ashkenaz": "ashkenaz",
        "Siddur Ashkenaz": "ashkenaz",
        "Siddur Sefard": "sefard",
        "Weekday Siddur Sefard Linear": "sefard",
        "Shabbat Siddur Sefard Linear": "sefard",
        "Siddur Edot HaMizrach": "edot",
        "Weekday Siddur Chabad": "chabad",
    }
    assert siddur_helper.books_for_nusach("ashkenaz")[0] == "The Koren Shalem Siddur; Ashkenaz"
    assert siddur_helper.books_for_nusach("sefard")[0] == "Siddur Sefard"


def test_ids_are_permanent():
    # Readers' saved choices hold these. A renamed book changes its title here, never its id; a new book gets a new one.
    assert {e["id"]: t for t, e in siddur_helper.SIDDUR_BOOKS.items()} == {
        "ashkenaz-koren": "The Koren Shalem Siddur; Ashkenaz",
        "ashkenaz-metsuda": "Siddur Ashkenaz",
        "sefard-standard": "Siddur Sefard",
        "sefard-weekday-linear": "Weekday Siddur Sefard Linear",
        "sefard-shabbat-linear": "Shabbat Siddur Sefard Linear",
        "edot-hamizrach": "Siddur Edot HaMizrach",
        "chabad-weekday": "Weekday Siddur Chabad",
    }


def test_every_nusach_has_names_in_both_languages():
    assert NUSACH_KEYS == ("ashkenaz", "sefard", "edot", "chabad")
    for names in siddur_helper.NUSACH_NAMES.values():
        assert names["en"] and names["he"]


def test_every_book_in_a_version_list_has_short_names_in_both_languages():
    # A nusach with more than one siddur lists them by nickname; without one, the Hebrew interface
    # shows the full Hebrew title, which wraps and repeats the nusach name.
    for nusach in NUSACH_KEYS:
        books = siddur_helper.books_for_nusach(nusach)
        if len(books) > 1:
            for title in books:
                nickname = siddur_helper.SIDDUR_BOOKS[title]["nickname"]
                assert nickname["en"] and nickname["he"], title


def test_nusach_of_book():
    assert siddur_helper.nusach_of_book("Siddur Sefard") == "sefard"
    assert siddur_helper.nusach_of_book("Rabbi Sacks on Siddur") is None
    assert siddur_helper.nusach_of_book(None) is None


@pytest.mark.needs_corpus
def test_every_book_is_a_real_index_title():
    # The dict is outside the Index rename cascade, so a renamed siddur would silently drop out.
    for title in siddur_helper.SIDDUR_BOOKS:
        assert model.Index().load({"title": title}) is not None, f"no Index titled {title!r}"
