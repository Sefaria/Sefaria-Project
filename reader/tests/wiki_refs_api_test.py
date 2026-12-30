"""POST /api/wiki/refs/check (wiki/refs.py). `Ref` is the fake of the /api/refs/expand tests; the last test uses the real library."""

import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.test import Client, TestCase
from refs_expand_api_test import FakeRef

from api import ref_expand
from wiki import refs as wiki_refs

URL = "/api/wiki/refs/check"


class FakeRefWithIndex(FakeRef):
    index = SimpleNamespace(title="Genesis", categories=["Tanakh", "Torah"])
    VERSES = {**FakeRef.VERSES, 3: 0}  # a section with nothing in it, as in many commentaries

    def __init__(self, tref):
        if tref == "Odd 1":
            raise IndexError("list index out of range")
        super().__init__(tref)


def post(body):
    # Signed out and CSRF-enforcing: the wiki's server sends neither.
    return Client(enforce_csrf_checks=True).post(URL, data=json.dumps(body), content_type="application/json")


@patch.object(ref_expand, "Ref", FakeRefWithIndex)
@patch.object(wiki_refs, "Ref", FakeRefWithIndex)
class WikiRefsCheckTest(TestCase):
    databases = "__all__"

    def test_answers_each_ref_in_the_order_asked_in_the_wikis_shape(self):
        res = post({"refs": ["Genesis.1:1-2", "Nothing 9:9", "Genesis 1:99", "Genesis", "Odd 1"]})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(
            res.json(),
            {
                "results": [
                    {
                        "ref": "Genesis.1:1-2",
                        "valid": True,
                        "normal": "Genesis 1:1-2",
                        "segments": ["Genesis 1:1", "Genesis 1:2"],
                        "book": "Genesis",
                        "division": "Torah",
                    },
                    {"ref": "Nothing 9:9", "valid": False},
                    {"ref": "Genesis 1:99", "valid": False},
                    {"ref": "Genesis", "valid": False},
                    {"ref": "Odd 1", "valid": False},
                ]
            },
        )

    def test_a_section_with_no_text_is_not_valid(self):
        # The wiki takes no valid ref without segments: it would refuse the whole answer, the good refs too.
        results = post({"refs": ["Genesis 1:1", "Genesis 3"]}).json()["results"]
        self.assertEqual([r["valid"] for r in results], [True, False])

    def test_a_failure_of_ours_is_not_called_an_invalid_ref(self):
        # The wiki would mark the finding's ref wrong for good; on a 503 it asks again later.
        res = post({"refs": ["Genesis 1:1", "Boom 1"]})
        self.assertEqual((res.status_code, res.json()), (503, {"error": "refs_unavailable"}))

    def test_a_wrong_body_is_400(self):
        for body in ({"refs": []}, {"refs": ["Genesis 1:1"] * 101}, {"refs": "Genesis 1:1"}, {"refs": [1]}, [], None):
            self.assertEqual(post(body).status_code, 400, body)

    def test_get_is_not_allowed(self):
        self.assertEqual(Client().get(URL).status_code, 405)


@pytest.mark.needs_corpus
class WikiRefsRealLibraryTest(TestCase):
    databases = "__all__"

    def test_a_verse_and_a_commentary(self):
        results = post({"refs": ["Gen. 1:1", "Rashi on Genesis 1:1:1"]}).json()["results"]
        self.assertEqual([r["valid"] for r in results], [True, True])
        self.assertEqual(
            (results[0]["normal"], results[0]["book"], results[0]["division"]), ("Genesis 1:1", "Genesis", "Torah")
        )
        self.assertEqual(results[1]["book"], "Rashi on Genesis")
