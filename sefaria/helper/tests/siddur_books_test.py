"""The one dict of siddurim (SIDDUR_BOOKS) and the tagging script that reads it."""

import importlib.util
from pathlib import Path

import pytest

import sefaria.model as model
from sefaria.constants.model import NUSACH_KEYS
from sefaria.helper import siddur as siddur_helper


def _load_tagging_script():
    path = Path(__file__).resolve().parents[3] / "scripts" / "set_siddur_nusach.py"
    spec = importlib.util.spec_from_file_location("set_siddur_nusach", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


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


def test_every_nusach_has_names_in_both_languages():
    assert list(siddur_helper.NUSACH_NAMES) == list(NUSACH_KEYS)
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


def test_tagging_script_reads_the_dict():
    script = _load_tagging_script()
    assert {t: e["nusach"] for t, e in siddur_helper.SIDDUR_BOOKS.items()} == script.NUSACH_BY_BOOK


def test_tagging_script_skips_a_book_absent_from_the_database():
    # The unmarked test database (_base.json) holds no siddurim.
    script = _load_tagging_script()
    out = []
    changed, skipped = script.set_nusachim({"No Such Siddur": "sefard"}, save=True, out=out.append)
    assert (changed, skipped) == ([], ["No Such Siddur"])
    assert out == ["skip: 'No Such Siddur' is not in this database"]


def test_tagging_script_refuses_an_unknown_nusach():
    script = _load_tagging_script()
    with pytest.raises(ValueError):
        script.set_nusachim({"Siddur Sefard": "sfard"}, save=False, out=lambda _: None)
