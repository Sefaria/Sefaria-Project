"""Tests for the optional `nusach` attribute on Index (siddur personalization)."""

import pytest

import sefaria.model as model
from sefaria.model.category import TocTextIndex
from sefaria.system.exceptions import InputError

TITLE = "Test Nusach Siddur"


def _index_dict(**extra):
    d = {
        "categories": ["Liturgy"],
        "title": TITLE,
        "schema": {
            "titles": [
                {"lang": "en", "text": TITLE, "primary": True},
                {"lang": "he", "text": "סידור נוסח", "primary": True},
            ],
            "nodeType": "JaggedArrayNode",
            "depth": 2,
            "sectionNames": ["Section", "Line"],
            "addressTypes": ["Integer", "Integer"],
            "key": TITLE,
        },
    }
    d.update(extra)
    return d


@pytest.fixture
def clean_index():
    model.IndexSet({"title": TITLE}).delete()
    yield
    model.IndexSet({"title": TITLE}).delete()


def test_valid_nusach_round_trips(clean_index):
    model.Index(_index_dict(nusach="sefard")).save()
    idx = model.Index().load({"title": TITLE})
    assert idx.nusach == "sefard"
    assert idx.contents(raw=True)["nusach"] == "sefard"


@pytest.mark.parametrize("bad", ["sfard", "Ashkenaz", "", 3, None])
def test_invalid_nusach_raises(clean_index, bad):
    with pytest.raises(InputError):
        model.Index(_index_dict(nusach=bad)).save()
    assert model.IndexSet({"title": TITLE}).count() == 0


def test_toc_contents_carries_nusach():
    idx = model.Index(_index_dict(nusach="chabad"))
    assert idx.toc_contents()["nusach"] == "chabad"


def test_serialized_toc_entry_carries_nusach():
    idx = model.Index(_index_dict(nusach="edot"))
    node = TocTextIndex(idx.toc_contents(), index_object=idx)
    assert node.serialize()["nusach"] == "edot"


def test_index_without_nusach_is_unchanged(clean_index):
    model.Index(_index_dict()).save()
    idx = model.Index().load({"title": TITLE})
    assert not hasattr(idx, "nusach")
    assert "nusach" not in idx.contents(raw=True)
    assert "nusach" not in idx.toc_contents()
    assert "nusach" not in TocTextIndex(idx.toc_contents(), index_object=idx).serialize()
