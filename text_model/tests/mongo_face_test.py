"""The query shapes the Postgres face of the library-metadata collections evaluates, and the ones it refuses."""

import pytest

from text_model.repository.mongo_face import (
    Collection,
    PostgresWriteNotImplemented,
    UnsupportedQuery,
    _project,
    matches,
)

DOC = {
    "title": "Genesis",
    "categories": ["Tanakh", "Torah"],
    "authors": [],
    "order": [1],
    "titles": [{"text": "Bereshit", "lang": "en"}, {"text": "בראשית", "lang": "he", "primary": True}],
}


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ({}, True),
        ({"title": "Genesis"}, True),
        ({"title": "Exodus"}, False),
        ({"categories": "Torah"}, True),  # an element of a list
        ({"categories": ["Tanakh", "Torah"]}, True),  # the whole list
        ({"categories.0": "Tanakh"}, True),
        ({"categories.1": "Tanakh"}, False),
        ({"dependence": {"$in": [False, None]}}, True),  # missing matches None
        ({"dependence": {"$exists": True}}, False),
        ({"order.0": 1}, True),
        ({"titles.text": "Bereshit"}, True),
        ({"titles.text": {"$all": ["Bereshit", "בראשית"]}}, True),
        ({"titles": {"$elemMatch": {"text": "בראשית", "lang": "he"}}}, True),
        ({"titles": {"$elemMatch": {"text": "בראשית", "lang": "en"}}}, False),
        ({"$or": [{"title": {"$regex": "^gen", "$options": "i"}}, {"title": "x"}]}, True),
        ({"title": {"$in": ["Exodus", "Genesis"]}}, True),
        # comparison operators (added for the topics and resources domains)
        ({"title": {"$ne": "Genesis"}}, False),
        ({"title": {"$nin": ["Exodus"]}}, True),
        ({"title": {"$gt": "Exodus"}}, True),
        ({"title": {"$lt": 5}}, False),
        # a top-level $and (the category helpers' path queries, sefaria/helper/category.py)
        ({"$and": [{"title": "Genesis"}, {"categories.0": "Tanakh"}]}, True),
        ({"$and": [{"title": "Genesis"}, {"categories.0": "Mishnah"}]}, False),
    ],
)
def test_supported_shapes(query, expected):
    assert matches(DOC, query) is expected


@pytest.mark.parametrize(
    "query",
    [
        {"title": {"$size": 1}},
        {"$and": []},
        {"$nor": [{"title": "Genesis"}]},
        {"titles": {"$elemMatch": {"$or": [{"text": "x"}]}}},
        {"dedication": {"en": "x"}},
        {"title": {"$regex": "x", "$options": "m"}},
    ],
)
def test_unsupported_shapes_raise(query):
    with pytest.raises(UnsupportedQuery):
        matches(DOC, query)


def test_not_stored_term_fields_raise():
    with pytest.raises(UnsupportedQuery):
        Collection("term").find_documents({"category": "Torah Portions"})


def test_writes_raise():
    with pytest.raises(PostgresWriteNotImplemented):
        Collection("index").replace_one({"_id": 1}, {})


def test_hint_and_projections_refused():
    with pytest.raises(UnsupportedQuery):
        Collection("index").find({}).hint("title_1")
    with pytest.raises(UnsupportedQuery):
        _project(DOC, {"titles.text": 1})
    with pytest.raises(UnsupportedQuery):
        _project(DOC, {"title": 0})
    assert _project(DOC, {"title": 1}) == {"title": "Genesis"}
