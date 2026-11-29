import json
import os
from pathlib import Path

import pytest

from site_content.markdown import mobile_text_lines, remove_markdown

# Synthetic inputs covering each construct remove-markdown 0.5.2 handles, with outputs produced by
# the npm package itself (see fixtures/remove_markdown_vectors.js).
VECTORS = json.loads((Path(__file__).parent / "fixtures" / "remove_markdown_vectors.json").read_text())


@pytest.mark.parametrize("vector", VECTORS, ids=[v["name"] for v in VECTORS])
def test_remove_markdown_matches_the_npm_package(vector):
    assert remove_markdown(vector["input"]) == vector["removeMarkdown"]


@pytest.mark.parametrize("vector", VECTORS, ids=[v["name"] for v in VECTORS])
def test_mobile_text_lines_match_strapi(vector):
    assert mobile_text_lines(vector["input"]) == vector["lines"]


def test_none_and_empty_give_an_empty_list():
    assert mobile_text_lines(None) == []
    assert mobile_text_lines("") == []
    assert remove_markdown(None) == ""


@pytest.mark.skipif(not os.environ.get("SITE_CONTENT_GOLDEN_VECTORS"), reason="local-only real-content vectors")
def test_golden_vectors_from_real_content():
    vectors = json.loads(Path(os.environ["SITE_CONTENT_GOLDEN_VECTORS"]).read_text())
    mismatches = [v for v in vectors if mobile_text_lines(v["input"]) != (v["output"] or [])]
    assert not mismatches, f"{len(mismatches)} of {len(vectors)} differ"
