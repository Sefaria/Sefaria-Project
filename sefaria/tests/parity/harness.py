"""
Golden-master ("parity") harness for the text read-path HTTP APIs.

The corpus lives in cases.py and the pytest entry point in text_api_parity_test.py; this module holds the
machinery: the request backend, response normalization, snapshot storage and the diff shown on failure.

Environment variables
---------------------
SEFARIA_PARITY_MODE          "compare" (default) or "record".
SEFARIA_PARITY_SNAPSHOT_DIR  Where snapshots live. Default: sefaria/tests/parity/snapshots/ (gitignored). Snapshots
                             depend on the local library dump, so they are never committed and never assumed valid in CI.
SEFARIA_PARITY_FIXTURE_TITLE_RE  Titles of other suites' throwaway records to ignore (see DEFAULT_FIXTURE_TITLE_RE).
SEFARIA_PARITY_BACKEND       Which backend issues the requests. Default "django" (in-process Django test client against
                             whatever storage the current settings select). See BACKENDS below for the hook.
SEFARIA_TEXT_BACKEND         The text storage behind the views and the model layer: "mongo" (default) or "postgres". Shared
                             with the ORM and SSR parity suites. It sets settings.TEXT_STORAGE_BACKEND before the model is
                             imported (sefaria/conftest.py calls apply_text_backend()). Snapshots are recorded on "mongo"
                             only; comparing on "postgres" accepts the reviewed differences in expected_differences.py.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote, urlencode

MODE_ENV = "SEFARIA_PARITY_MODE"
SNAPSHOT_DIR_ENV = "SEFARIA_PARITY_SNAPSHOT_DIR"
BACKEND_ENV = "SEFARIA_PARITY_BACKEND"
TEXT_BACKEND_ENV = "SEFARIA_TEXT_BACKEND"
TEXT_BACKENDS = ("mongo", "postgres")

RECORD = "record"
COMPARE = "compare"

DEFAULT_SNAPSHOT_DIR = Path(__file__).resolve().parent / "snapshots"

# Bump when the snapshot file format or a normalization rule changes, so old snapshots fail loudly instead of
# producing confusing diffs.
SNAPSHOT_FORMAT_VERSION = 2

# Characters left unescaped in request paths. Refs use spaces, colons, commas and Hebrew; quote() escapes the rest
# the same way a browser would.
_PATH_SAFE = "/:,()'|;.-_~"

MAX_DIFF_LINES = 150


# ---------------------------------------------------------------------------------------------------------------------
# Cases
# ---------------------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Case:
    """
    One HTTP GET request plus the instructions for comparing its response.

    family    Endpoint family; groups cases in reports and in the snapshot directory.
    path      URL path, unescaped (spaces, Hebrew etc. are escaped when the request is made).
    params    Query parameters as (key, value) pairs; repeated keys are allowed (v3 `version`).
    kind      "json"   -- compare status, content type and the parsed JSON body.
              "text"   -- compare status, content type and the raw body as text (CSV / TXT downloads).
              "status" -- compare status code and redirect Location only (HTML pages).
    unordered JSON paths (see _sort_unordered) of lists whose order the current implementation does not define.
              Each one must carry a comment in cases.py saying why it is unordered.
    ignore    Top-level keys of a JSON object body that are not compared because they are not text-storage data and
              other suites change them concurrently. Each one must carry a comment in cases.py.
    canonicalize  Names from CANONICALIZERS: rewrites of the JSON body for responses whose exact shape depends on
              Python's per-process string hash seed (not on storage). Each one is documented where it is defined.
    """

    family: str
    path: str
    params: tuple[tuple[str, str], ...] = ()
    kind: str = "json"
    unordered: tuple[str, ...] = field(default=())
    ignore: tuple[str, ...] = field(default=())
    canonicalize: tuple[str, ...] = field(default=())

    @property
    def url(self) -> str:
        url = quote(self.path, safe=_PATH_SAFE)
        if self.params:
            url += "?" + urlencode(self.params)
        return url

    @property
    def id(self) -> str:
        query = "&".join(f"{k}={v}" for k, v in self.params)
        return f"{self.family}:{self.path}" + (f"?{query}" if query else "")

    @property
    def snapshot_name(self) -> str:
        slug = re.sub(r"[^A-Za-z0-9]+", "_", self.id).strip("_")[:80]
        digest = hashlib.sha1(self.id.encode("utf-8")).hexdigest()[:10]
        return f"{self.family}/{slug}__{digest}.json"


# ---------------------------------------------------------------------------------------------------------------------
# Backends
# ---------------------------------------------------------------------------------------------------------------------


@dataclass
class RawResponse:
    status: int
    content_type: str
    body: bytes
    location: str | None


class DjangoClientBackend:
    """
    Issues requests in-process through django.test.Client, so they go through the full middleware stack and URL routing
    (django-hosts default host = library). The storage behind the views is whatever the active settings select, which
    today is MongoDB.
    """

    name = "django"

    def __init__(self):
        from django.test import Client

        # Unhandled view exceptions become the 500 response a real server would send, so 500s are pinned like any
        # other status instead of erroring the test.
        self.client = Client(raise_request_exception=False)

    def fetch(self, case: Case) -> RawResponse:
        response = self.client.get(case.url, follow=False)
        body = b"".join(response.streaming_content) if response.streaming else response.content
        return RawResponse(
            status=response.status_code,
            content_type=response.get("Content-Type", ""),
            body=body,
            location=response.get("Location"),
        )


# Backend hook. To compare a second storage implementation against the snapshots recorded from the Mongo one, register
# a class here with the same interface (`name` attribute, `fetch(case) -> RawResponse`) and select it with
# SEFARIA_PARITY_BACKEND=<key>. Two shapes are expected to be useful:
#   * in-process: a Django client like DjangoClientBackend, run under settings / a feature flag that routes the text
#     models to PostgreSQL (then the default backend already works and only the settings change);
#   * out-of-process: an HTTP client (e.g. requests.Session) against a running server given by a base-URL variable,
#     which lets the same snapshots be compared against a deployed environment.
# The cases and the snapshots do not change between backends.
BACKENDS = {
    DjangoClientBackend.name: DjangoClientBackend,
}


def get_backend():
    name = os.environ.get(BACKEND_ENV, DjangoClientBackend.name)
    try:
        return BACKENDS[name]()
    except KeyError:
        raise ValueError(f"Unknown {BACKEND_ENV}={name!r}. Known backends: {sorted(BACKENDS)}") from None


# ---------------------------------------------------------------------------------------------------------------------
# Text storage backend (shared by the HTTP, ORM and SSR parity suites)
# ---------------------------------------------------------------------------------------------------------------------


def text_backend() -> str:
    """The text storage the parity run compares: SEFARIA_TEXT_BACKEND, else TEXT_STORAGE_BACKEND, else "mongo"."""
    value = (os.environ.get(TEXT_BACKEND_ENV) or os.environ.get("TEXT_STORAGE_BACKEND") or "mongo").strip().lower()
    if value not in TEXT_BACKENDS:
        raise ValueError(f"{TEXT_BACKEND_ENV} must be one of {TEXT_BACKENDS}, got {value!r}")
    return value


def apply_text_backend() -> str:
    """
    Point settings.TEXT_STORAGE_BACKEND at text_backend(). It must run before sefaria.model is imported, because the
    library singleton builds its maps from storage at import time; sefaria/conftest.py calls it first thing. Raises when
    the model was already imported under another backend, so a run can never compare one store while claiming another.
    """
    import sys

    from django.conf import settings

    wanted = text_backend()
    current = getattr(settings, "TEXT_STORAGE_BACKEND", "mongo")
    if current != wanted:
        if "sefaria.model.text" in sys.modules:
            raise RuntimeError(
                f"{TEXT_BACKEND_ENV}={wanted!r} was applied after the model was imported with TEXT_STORAGE_BACKEND="
                f"{current!r}; set it before the run starts"
            )
        settings.TEXT_STORAGE_BACKEND = wanted
    return wanted


def check_text_backend(mode_value: str) -> str:
    """Before a case runs: the settings must match the requested backend, and only Mongo may record snapshots."""
    from django.conf import settings

    wanted = text_backend()
    actual = getattr(settings, "TEXT_STORAGE_BACKEND", "mongo")
    if actual != wanted:
        raise RuntimeError(
            f"{TEXT_BACKEND_ENV}={wanted!r} but settings.TEXT_STORAGE_BACKEND={actual!r}: apply_text_backend() did not "
            "run before the model was imported"
        )
    if wanted != "mongo" and mode_value == RECORD:
        raise RuntimeError(f"snapshots are recorded from MongoDB only; unset {TEXT_BACKEND_ENV} to record")
    return wanted


# ---------------------------------------------------------------------------------------------------------------------
# Normalization
# ---------------------------------------------------------------------------------------------------------------------


def _canonical(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def _sort_unordered(value, path: list[str]):
    """
    Sort the list found at `path` inside `value` (in place). Path segments are dict keys; "*" means "every item of a
    list" or "every value of a dict". The path's last segment names the list to sort; items are ordered by their
    canonical JSON, so the order is total and independent of the backend.
    """
    if not path:
        if isinstance(value, list):
            value.sort(key=_canonical)
        return
    head, rest = path[0], path[1:]
    if head == "*":
        children = value if isinstance(value, list) else value.values() if isinstance(value, dict) else []
        for child in children:
            _sort_unordered(child, rest)
    elif isinstance(value, dict) and head in value:
        if rest:
            _sort_unordered(value[head], rest)
        elif isinstance(value[head], list):
            value[head].sort(key=_canonical)


# Titles of throwaway records that other test suites create and delete in the same database while this suite runs
# (seen locally: "ZZTest Intro Book", "ZZTgt on Mishnah Berakhot", "WPChar Links wykwicaah", and from the existing
# model tests "Test Commentator Name", "Test Iu", "Third Attempt"). They surface in library-wide responses (ToC, title
# lists, links of Genesis 1:1) and come and go between runs, so list items and dict keys that name one are dropped. No
# real library title matches (checked against the local dump). Set the variable to "" to disable. This cannot hide
# aggregates such as counts, so library-wide cases are only reliable when no other suite writes to the database.
FIXTURE_TITLE_RE_ENV = "SEFARIA_PARITY_FIXTURE_TITLE_RE"
DEFAULT_FIXTURE_TITLE_RE = r"^(ZZ|WPChar |Test |Third Attempt$)"
_FIXTURE_FIELDS = ("title", "index_title", "category", "ref", "sourceRef", "anchorRef")


def _fixture_matcher():
    pattern = os.environ.get(FIXTURE_TITLE_RE_ENV, DEFAULT_FIXTURE_TITLE_RE)
    return re.compile(pattern).match if pattern else None


def _is_fixture(item, matches) -> bool:
    if isinstance(item, str):
        return bool(matches(item))
    if isinstance(item, dict):
        return any(isinstance(item.get(f), str) and matches(item[f]) for f in _FIXTURE_FIELDS)
    return False


def _drop_fixtures(value, matches):
    if isinstance(value, list):
        return [_drop_fixtures(item, matches) for item in value if not _is_fixture(item, matches)]
    if isinstance(value, dict):
        return {key: _drop_fixtures(item, matches) for key, item in value.items() if not matches(key)}
    return value


# ---------------------------------------------------------------------------------------------------------------------
# Canonicalizers: responses whose shape depends on the Python hash seed
# ---------------------------------------------------------------------------------------------------------------------

# The source links of /api/topics/<slug> (`refs`) are grouped by sefaria.helper.topic.sort_and_group_similar_refs: a
# link whose segment refs overlap an earlier one is merged into it. Which earlier link it merges into, and what the
# receiving link ends up holding, depends on the iteration order of a `set` of ref strings (iterate_and_merge), i.e. on
# PYTHONHASHSEED, so the same database gives different merged properties from one process to the next (seen locally:
# moses, abraham, rashi). Membership of the groups does not depend on it. So the comparison keeps, per group head, only
# the fields the merge never touches, keeps the merged-in links (`similarRefs`) without their `dataSource`, and orders
# both lists; the merged-into fields are replaced by their invariants (count of groups, how many group heads carry each
# data source). Masked on purpose: ref, expandedRefs, order, descriptions and dataSources of a group head, and the
# dataSource of merged-in links.
TOPIC_REF_MERGED_FIELDS = ("ref", "expandedRefs", "dataSources", "descriptions", "order", "dataSource")


def _topic_ref_leaf(link: dict) -> dict:
    link = {k: v for k, v in link.items() if k != "dataSource"}
    if "similarRefs" in link:
        link["similarRefs"] = sorted((_topic_ref_leaf(x) for x in link["similarRefs"]), key=_canonical)
    return link


def canonical_topic_ref_list(links: list) -> tuple[list, dict]:
    """(canonical group heads, summary) for one list of grouped ref links (see the note above)."""
    heads = []
    data_sources: dict[str, int] = {}
    for link in links:
        for slug in link.get("dataSources", {}):
            data_sources[slug] = data_sources.get(slug, 0) + 1
        head = {k: v for k, v in link.items() if k not in TOPIC_REF_MERGED_FIELDS}
        head["similarRefs"] = sorted((_topic_ref_leaf(x) for x in link.get("similarRefs", [])), key=_canonical)
        heads.append(head)
    heads.sort(key=_canonical)
    return heads, {"groups": len(links), "dataSourceCounts": dict(sorted(data_sources.items()))}


def canonical_topic_refs(response):
    """
    Apply canonical_topic_ref_list to the `refs` of a get_topic() response: a list (v1) or, grouped by link type, the
    `refs` list of each group (v2). The summary goes to `refsSummary` (v1) or the group's `refsSummary` (v2).
    """
    if not isinstance(response, dict) or "refs" not in response:
        return response
    out = dict(response)
    refs = out["refs"]
    if isinstance(refs, list):
        out["refs"], out["refsSummary"] = canonical_topic_ref_list(refs)
    elif isinstance(refs, dict):
        grouped = {}
        for link_type, group in refs.items():
            if isinstance(group, dict) and isinstance(group.get("refs"), list):
                heads, summary = canonical_topic_ref_list(group["refs"])
                group = {**group, "refs": heads, "refsSummary": summary}
            grouped[link_type] = group
        out["refs"] = grouped
    return out


CANONICALIZERS = {"topic_refs": canonical_topic_refs}


def normalize(case: Case, raw: RawResponse) -> dict:
    """
    Reduce a response to the parts that must not change between storage implementations.

    Kept: status, redirect Location, the content type's media type (the charset spelling is a transport detail) and the
    body. JSON bodies are parsed, so key order and whitespace do not matter. Then, and only then:
      * the case's `ignore` keys are removed;
      * records of concurrently running test suites are dropped (see DEFAULT_FIXTURE_TITLE_RE);
      * the case's `canonicalize` rewrites are applied (see CANONICALIZERS);
      * the case's `unordered` lists are sorted (each one is justified in cases.py).
    HTML bodies are not compared (status and content type still are): every Sefaria page, error pages included, embeds a
    per-request CSRF token and a cache-busting data.<timestamp>.js URL, and Django's 500 page holds addresses and paths.
    Nothing else is rewritten; other volatile endpoints were left out of the corpus or given fixed parameters instead.
    """
    result = {
        "status": raw.status,
        "location": raw.location,
    }
    if case.kind == "status":
        return result

    result["content_type"] = raw.content_type.split(";")[0].strip()
    if result["content_type"] == "text/html":
        return result
    text = raw.body.decode("utf-8", errors="replace")
    if case.kind == "text":
        result["body"] = text.splitlines()
        return result

    try:
        body = json.loads(text)
    except ValueError:
        # Not JSON (a JSONP wrapper, plain text, ...). Keep it verbatim; a change of shape is a real difference.
        result["body_text"] = text.splitlines()
        return result
    if isinstance(body, dict):
        for key in case.ignore:
            body.pop(key, None)
    matches = _fixture_matcher()
    if matches:
        body = _drop_fixtures(body, matches)
    for name in case.canonicalize:
        body = CANONICALIZERS[name](body)
    for unordered_path in case.unordered:
        # "" names the body itself.
        _sort_unordered(body, [segment for segment in unordered_path.split(".") if segment])
    result["body"] = body
    return result


# ---------------------------------------------------------------------------------------------------------------------
# Snapshots
# ---------------------------------------------------------------------------------------------------------------------


def mode() -> str:
    value = os.environ.get(MODE_ENV, COMPARE).lower()
    if value not in (RECORD, COMPARE):
        raise ValueError(f"{MODE_ENV} must be {RECORD!r} or {COMPARE!r}, got {value!r}")
    return value


def snapshot_dir() -> Path:
    return Path(os.environ.get(SNAPSHOT_DIR_ENV) or DEFAULT_SNAPSHOT_DIR)


def snapshot_path(case: Case) -> Path:
    return snapshot_dir() / case.snapshot_name


def _serialize(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, indent=1) + "\n"


def write_snapshot(case: Case, normalized: dict, backend_name: str) -> Path:
    path = snapshot_path(case)
    path.parent.mkdir(parents=True, exist_ok=True)
    document = {
        "format": SNAPSHOT_FORMAT_VERSION,
        "case": case.id,
        "url": case.url,
        "recorded_with": backend_name,
        "response": normalized,
    }
    tmp = path.with_suffix(".tmp")
    tmp.write_text(_serialize(document), encoding="utf-8")
    tmp.replace(path)
    return path


def read_snapshot(case: Case) -> dict | None:
    path = snapshot_path(case)
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def write_manifest(info: dict) -> None:
    path = snapshot_dir() / "_manifest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_serialize(info), encoding="utf-8")


def diff(expected: dict, actual: dict) -> str:
    """A unified diff of the two normalized responses, pretty-printed with sorted keys, truncated for readability."""
    lines = list(
        difflib.unified_diff(
            _serialize(expected).splitlines(),
            _serialize(actual).splitlines(),
            fromfile="snapshot (recorded)",
            tofile="actual (this run)",
            n=3,
            lineterm="",
        )
    )
    if len(lines) > MAX_DIFF_LINES:
        hidden = len(lines) - MAX_DIFF_LINES
        lines = lines[:MAX_DIFF_LINES] + [f"... {hidden} more diff lines not shown"]
    return "\n".join(lines)
