"""The size limit on /api/links/<ref> when the linked texts are requested."""

import json
from unittest.mock import patch

import pytest
from django.test import RequestFactory

from reader.views import _is_within_one_top_section, links_api
from sefaria.model import Ref


class FakeNode:
    def __init__(self, depth=None):
        if depth is not None:
            self.depth = depth


class FakeRef:
    def __init__(self, depth, sections, to_sections=None, book_level=False):
        self.index_node = FakeNode(depth)
        self.sections = sections
        self.toSections = to_sections or sections
        self._book_level = book_level

    def is_book_level(self):
        return self._book_level


@pytest.mark.parametrize(
    "ref, expected",
    [
        (FakeRef(2, [1]), True),  # a chapter
        (FakeRef(2, [1, 3], [1, 5]), True),  # verses in one chapter
        (FakeRef(3, [43]), True),  # a chapter of a depth 3 commentary
        (FakeRef(1, [2], [4]), True),  # a range in a depth 1 text
        (FakeRef(1, []), True),  # a whole depth 1 node
        (FakeRef(2, [], book_level=True), False),  # a book
        (FakeRef(2, []), False),  # a whole depth 2 node of a complex text
        (FakeRef(None, []), False),  # a node that only holds other nodes
        (FakeRef(2, [1], [6]), False),  # several chapters
        (FakeRef(2, [1, 30], [2, 3]), False),  # crosses a chapter boundary
        (FakeRef(2, [51], [52]), False),  # two sides of a daf
    ],
)
def test_is_within_one_top_section(ref, expected):
    assert _is_within_one_top_section(ref) is expected


def _get(tref, query=""):
    return links_api(RequestFactory().get(f"/api/links/{tref}{query}"), tref)


@patch("reader.views.get_links", return_value=[])
class TestLinksApiSizeLimit:
    @pytest.mark.parametrize("query", ["", "?with_text=1"])
    @pytest.mark.parametrize("tref", ["Genesis", "Genesis 1-2", "Genesis 1:30-2:3"])
    def test_wide_ref_with_text_is_refused(self, get_links, tref, query):
        response = _get(tref, query)
        assert response.status_code == 400
        body = json.loads(response.content)
        assert "with_text" in body["error"]
        assert body["ref"] == Ref(tref).normal()
        get_links.assert_not_called()

    def test_wide_ref_without_text_is_allowed(self, get_links):
        assert _get("Genesis 1-2", "?with_text=0").status_code == 200
        get_links.assert_called_once()

    @pytest.mark.parametrize("tref", ["Genesis 1", "Genesis 1:1", "Genesis 1:1-5"])
    def test_one_section_with_text_is_allowed(self, get_links, tref):
        assert _get(tref).status_code == 200
        get_links.assert_called_once()
