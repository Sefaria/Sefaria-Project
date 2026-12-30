"""
The manifest inside an asset's file: one <script type="application/json" id="sefaria-asset"> block holding
{"v": 1, "title", "description"?, "lang"?, "refs": [{"ref", "label"?}]}.

It is found by scanning the text, never by running the page. Every failure is a problem with a stable code
and a message that tells the author, often a model, what to change.
"""

import json
import re

MANIFEST_ID = "sefaria-asset"
MAX_REFS = 100

_OPEN = re.compile(r"<script\b", re.IGNORECASE)
_CLOSE = re.compile(r"</script\s*>", re.IGNORECASE)
# Postgres stores neither NUL nor half of a surrogate pair.
_UNSTORABLE = re.compile("[\x00\ud800-\udfff]")


class AssetInvalid(Exception):  # noqa: N818
    """The file cannot be saved; `problems` says why."""

    def __init__(self, problems):
        super().__init__("; ".join(p["message"] for p in problems))
        self.problems = problems


def problem(code, message, ref=None):
    found = {"code": code, "message": message}
    if ref is not None:
        found["ref"] = ref
    return found


def _fail(code, message):
    raise AssetInvalid([problem(code, message)])


def _attr(attrs, name):
    match = re.search(rf"\b{name}\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s>]+))", attrs, re.IGNORECASE)
    return next((g for g in match.groups() if g is not None), "") if match else None


def _scripts(html):
    """(attributes, body) of each script element. Each character is passed over once, whatever the file holds."""
    position = 0
    while opened := _OPEN.search(html, position):
        tag_end = html.find(">", opened.end())
        if tag_end == -1:
            return
        closed = _CLOSE.search(html, tag_end + 1)
        if not closed:
            return
        yield html[opened.end() : tag_end], html[tag_end + 1 : closed.start()]
        position = closed.end()


def _text(source, field, maximum, *, name=None, required=False):
    name = name or field
    value = source.get(field)
    if value is None and not required:
        return ""
    if not isinstance(value, str):
        _fail("manifest.invalid", f'The manifest\'s "{name}" must be text.')
    if _UNSTORABLE.search(value):
        _fail("manifest.invalid", f'The manifest\'s "{name}" has a character that cannot be stored. Remove it.')
    value = value.strip()
    if (required and not value) or len(value) > maximum:
        _fail("manifest.invalid", f'The manifest\'s "{name}" must have {1 if required else 0} to {maximum} characters.')
    return value


def read_manifest(html):
    """The file's manifest as {"title", "description", "lang", "refs": [{"ref", "label"}]}, or AssetInvalid."""
    blocks = [(attrs, body) for attrs, body in _scripts(html) if _attr(attrs, "id") == MANIFEST_ID]
    if not blocks:
        _fail(
            "manifest.missing",
            f'The file has no manifest. Add <script type="application/json" id="{MANIFEST_ID}"> with '
            '{"v": 1, "title": …, "refs": [{"ref": …}]} inside the file.',
        )
    if len(blocks) > 1:
        _fail(
            "manifest.multiple",
            f'The file has {len(blocks)} manifest blocks with id="{MANIFEST_ID}". Keep exactly one.',
        )
    attrs, body = blocks[0]
    if (_attr(attrs, "type") or "").lower() != "application/json":
        _fail("manifest.invalid", 'The manifest block must have type="application/json".')
    try:
        data = json.loads(body)
    except (ValueError, RecursionError):
        _fail("manifest.json", "The manifest is not valid JSON. Check quotes, commas and brackets inside the block.")
    if not isinstance(data, dict):
        _fail("manifest.invalid", 'The manifest must be a JSON object: {"v": 1, "title": …, "refs": […]}.')
    if type(data.get("v")) is not int or data["v"] != 1:
        _fail("manifest.version", 'The manifest\'s "v" must be 1.')
    refs = data.get("refs")
    if not isinstance(refs, list) or not refs:
        _fail("refs.missing", 'The manifest declares no refs. Add at least one, for example {"ref": "Genesis 1:1-5"}.')
    if len(refs) > MAX_REFS:
        _fail("refs.too_many", f"The manifest declares {len(refs)} refs; at most {MAX_REFS} are allowed. Use ranges.")
    if not all(isinstance(r, dict) for r in refs):
        _fail("manifest.invalid", 'Each of the manifest\'s "refs" must be an object: {"ref": …, "label": …}.')
    return {
        "title": _text(data, "title", 200, required=True),
        "description": _text(data, "description", 1000),
        "lang": _text(data, "lang", 20),
        "refs": [
            {
                "ref": _text(r, "ref", 300, name=f"refs[{i}].ref", required=True),
                "label": _text(r, "label", 200, name=f"refs[{i}].label"),
            }
            for i, r in enumerate(refs)
        ],
    }
