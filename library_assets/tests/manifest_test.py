import json
import time

import pytest

from library_assets.manifest import AssetInvalid, read_manifest

from .helpers import page


def code_of(html):
    with pytest.raises(AssetInvalid) as caught:
        read_manifest(html)
    return caught.value.problems[0]["code"]


def raw(manifest, attrs='type="application/json" id="sefaria-asset"'):
    text = manifest if isinstance(manifest, str) else json.dumps(manifest)
    return f"<script {attrs}>{text}</script>"


def test_reads_the_manifest_among_other_scripts():
    html = "<script>let a = 1 < 2</script>" + page(description=" About ", lang="en") + "<SCRIPT>b()</SCRIPT >"
    assert read_manifest(html) == {
        "title": "The Seven Days",
        "description": "About",
        "lang": "en",
        "refs": [{"ref": "Genesis 1:1-3", "label": ""}],
    }


def test_attributes_may_come_in_any_order_and_quoting():
    good = {"v": 1, "title": "T", "refs": [{"ref": "Genesis 1", "label": "L"}]}
    assert read_manifest(raw(good, "id=sefaria-asset type='application/json'"))["refs"][0]["label"] == "L"


@pytest.mark.parametrize(
    ("html", "code"),
    [
        ("<p>no manifest</p>", "manifest.missing"),
        (page() + page(), "manifest.multiple"),
        (raw({"v": 1}, 'id="sefaria-asset"'), "manifest.invalid"),
        (raw("{nope"), "manifest.json"),
        (raw("[" * 100_000), "manifest.json"),
        (raw([1]), "manifest.invalid"),
        (raw({"v": 2, "title": "T", "refs": [{"ref": "Genesis 1"}]}), "manifest.version"),
        (raw({"v": True, "title": "T", "refs": [{"ref": "Genesis 1"}]}), "manifest.version"),
        (raw({"v": 1, "title": "T", "refs": []}), "refs.missing"),
        (raw({"v": 1, "title": "T", "refs": [{"ref": "Genesis 1"}] * 101}), "refs.too_many"),
        (raw({"v": 1, "title": "T", "refs": ["Genesis 1"]}), "manifest.invalid"),
        (raw({"v": 1, "title": " ", "refs": [{"ref": "Genesis 1"}]}), "manifest.invalid"),
        (raw({"v": 1, "title": "x" * 201, "refs": [{"ref": "Genesis 1"}]}), "manifest.invalid"),
        (raw({"v": 1, "title": "a\x00b", "refs": [{"ref": "Genesis 1"}]}), "manifest.invalid"),
        (raw({"v": 1, "title": "a\ud800b", "refs": [{"ref": "Genesis 1"}]}), "manifest.invalid"),
        (raw({"v": 1, "title": "T", "refs": [{"ref": 5}]}), "manifest.invalid"),
    ],
)
def test_refuses(html, code):
    assert code_of(html) == code


@pytest.mark.parametrize("piece", ["<script", "<script>", "</script", "<script></script "])
def test_a_hostile_file_is_read_quickly(piece):
    started = time.monotonic()
    code_of(piece * (2_000_000 // len(piece)))
    assert time.monotonic() - started < 5
