"""`/api/tm/terms` against the old source of the same data, in one process on Postgres.

    SEFARIA_TEXT_BACKEND=postgres python -m pytest text_model/api/tests/catalog_api_test.py -q -p no:cacheprovider

The truth is the `terms:` line of `/data.js` (the page reader-next's server read the dictionary from) and the terms
endpoint of the old API. Nothing is written.
"""

import json
import re

import pytest

pytestmark = pytest.mark.django_db


@pytest.fixture(scope="module")
def data_js_terms(api):
    body = api.client.get("/data.js").content.decode()
    found = re.search(r"^\s*terms:\s*(\{.*\}),?\s*$", body, re.MULTILINE)
    assert found, "no terms line in /data.js"
    return json.loads(found.group(1)), len(body.encode())


def test_terms_are_the_hebrew_half_of_data_js(api, data_js_terms):
    old, _ = data_js_terms
    status, new = api.get("/api/tm/terms")
    assert status == 200
    assert set(new) == {"terms"}
    assert new["terms"] == {name: names["he"] for name, names in old.items() if names.get("he")}
    assert len(new["terms"]) > 1000


@pytest.mark.parametrize("name", ["Tanakh", "Exodus", "Rashi", "Chapter", "Bereshit"])
def test_a_term_is_the_old_apis(api, name):
    _, old = api.get(f"/api/terms/{name}")
    hebrew = next(t["text"] for t in old["titles"] if t["lang"] == "he" and t.get("primary"))
    assert api.get("/api/tm/terms")[1]["terms"][name] == hebrew


def test_terms_answer_is_small(api, data_js_terms):
    _, page_size = data_js_terms
    size = len(api.client.get("/api/tm/terms").content)
    assert size < 400_000
    assert size < page_size / 10


def test_other_methods_are_refused(api):
    assert api.client.post("/api/tm/terms").status_code == 405
