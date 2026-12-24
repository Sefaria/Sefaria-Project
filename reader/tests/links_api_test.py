"""The with_text default and size limit on /api/links/<ref>."""

import json
from unittest.mock import patch

import pytest
from django.test import RequestFactory

from reader.views import links_api
from sefaria.model import Ref


def _get(tref, query=""):
    return links_api(RequestFactory().get(f"/api/links/{tref}{query}"), tref)


@patch("reader.views.get_links", return_value=[])
class TestLinksApiSizeLimit:
    @pytest.mark.parametrize(
        "tref",
        [
            "Genesis",
            "Genesis 1-2",
            "Genesis 1:30-2:3",
            "Rashi on Genesis 43",  # above section level in a depth-3 text
            "Rashi on Genesis 43:3-5",
            "Pesach Haggadah, Magid",  # a whole node of a complex book
        ],
    )
    def test_wide_ref_with_text_is_refused(self, get_links, tref):
        response = _get(tref, "?with_text=1")
        assert response.status_code == 400
        body = json.loads(response.content)
        assert "with_text" in body["error"]
        assert body["ref"] == Ref(tref).normal()
        get_links.assert_not_called()

    @pytest.mark.parametrize("query", ["", "?with_text=0"])
    def test_wide_ref_without_text_is_allowed(self, get_links, query):
        assert _get("Genesis 1-2", query).status_code == 200
        get_links.assert_called_once()

    @pytest.mark.parametrize(
        "tref",
        [
            "Genesis 1",
            "Genesis 1:1",
            "Genesis 1:1-5",
            "Berakhot 2a",
            "Rashi on Genesis 43:3",
            "Rashi on Genesis 43:3:1",
        ],
    )
    def test_one_section_with_text_is_allowed(self, get_links, tref):
        assert _get(tref, "?with_text=1").status_code == 200
        get_links.assert_called_once()

    @pytest.mark.parametrize("query, with_text", [("", 0), ("?with_text=0", 0), ("?with_text=1", 1)])
    def test_text_is_returned_only_on_request(self, get_links, query, with_text):
        _get("Genesis 1:1", query)
        assert get_links.call_args.kwargs["with_text"] == with_text
