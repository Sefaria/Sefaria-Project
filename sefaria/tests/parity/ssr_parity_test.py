"""
Golden-master ("parity") tests for what server-side rendering is fed: the props the Django views hand to
``render_react_component`` (the ReaderApp props the Node server renders and the client hydrates from), the template
context around them, and the context behind ``data.js`` (toc, topic toc, titles, terms, virtual books).

Capture happens at the Python boundary, so no Node server is needed: ``reader.views.render_react_component`` is
replaced by a recorder that returns a fixed stub instead of HTML, and ``reader.views.render`` is wrapped to record the
template name and context while still rendering the page. Pages are requested through the in-process Django client as
an anonymous visitor, exactly like the HTTP parity corpus. Nothing is written: every case runs inside the ORM harness'
``read_only()`` guard, which turns a Mongo write into a pinned ``$write_blocked`` result.

    # record (from the current MongoDB implementation)
    SEFARIA_PARITY_MODE=record venv/bin/pytest sefaria/tests/parity/ssr_parity_test.py -m parity -p no:randomly -q
    # compare (the default mode)
    venv/bin/pytest sefaria/tests/parity/ssr_parity_test.py -m parity -q

Mode, snapshot directory and storage-backend switch are the ORM parity suite's (sefaria/model/tests/parity_harness.py):
SEFARIA_PARITY_MODE, SEFARIA_ORM_PARITY_SNAPSHOT_DIR (default sefaria/model/tests/parity_snapshots/, suite "ssr"),
SEFARIA_TEXT_BACKEND. Snapshots are git-ignored and depend on the local dump; with none on disk a compare skips.

What is masked, and why (see ``_mask``): values that legitimately vary between runs, and only those.
  * ``last_cached`` -- the library's last-cache-build timestamp (changes on every process start).
  * ``calendars`` -- today's calendar items (daf yomi, parasha, ...): they follow the date the test runs on. The item
    titles and categories are kept out too; only the shape (the keys of each item and the number of items) is pinned.
  * ``titles_json`` of data.js is sorted: its order differs from one process to the next, its content does not.
  * ``initialSettings`` / ``translation_language_preference_suggestion`` etc. are NOT masked: they come from the request
    and are the same for the same anonymous request.
HTML-escaped CSRF tokens and the ``data.<timestamp>.js`` cache-busting URL live in the rendered HTML, which this suite
does not capture, so they need no masking here.
"""

import json
from unittest import mock
from urllib.parse import quote

import pytest
from django.test import Client, override_settings

from sefaria.model.tests.parity_harness import check
from sefaria.tests.parity import harness

pytestmark = [pytest.mark.parity, pytest.mark.deep]

SUITE = "ssr"

# The 7 refs of the HTTP corpus' READER_HTML family (sefaria/tests/parity/cases.py), plus a book table of contents of
# a complex-schema text and a few of the other page builders listed in the step 4 inventory, section 1(c).
READER_PAGES = [
    "/Genesis.1",
    "/Genesis 1:1",  # redirects (301) to the canonical /Genesis.1.1
    "/Genesis.1.1",  # the page that redirect lands on
    "/Berakhot.2a",
    "/Pesach_Haggadah,_Magid",
    "/Genesis",
    "/Notabook.1",
    "/Genesis.99",
]
BOOK_TOC_PAGES = ["/Pesach_Haggadah"]  # book level of a complex schema (Index.contents with_content_counts, topics)
TOPIC_PAGES = ["/topics/moses"]
OTHER_PAGES = ["/topics", "/texts", "/texts/Tanakh/Torah"]
DATA_JS_URL = "/data.js"

# Topic pages 404 for a topic that is in no pool of the active module, and the local database has no pools filled
# (django_topics is empty), so the real page is pinned as it is today (a 404) and a second case pins the page the
# production data would build, with the topic's pools patched on the test side (no application code changes).
TOPIC_PAGE_WITH_POOL = "/topics/moses [library pool patched]"

_PAGE_CASES = (
    [("reader_page", url) for url in READER_PAGES]
    + [("book_toc_page", url) for url in BOOK_TOC_PAGES]
    + [("topic_page", url) for url in TOPIC_PAGES]
    + [("topic_page", TOPIC_PAGE_WITH_POOL)]
    + [("other_page", url) for url in OTHER_PAGES]
)

MASKED = "$masked"


def _mask(value, key=None):
    """Replace the values that legitimately vary between runs (see the module docstring)."""
    if key == "last_cached":
        return {MASKED: "library cache-build timestamp"}
    if key == "calendars":
        if isinstance(value, list):
            return {MASKED: "date-dependent", "count": len(value), "item_keys": sorted({k for i in value for k in i})}
        return {MASKED: "date-dependent"}
    if isinstance(value, dict):
        return {k: _mask(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [_mask(v) for v in value]
    return value


def _drop_throwaway_records(value):
    """Other suites' throwaway titles (same rule as the HTTP and ORM suites) must not leak into library-wide data."""
    matches = harness._fixture_matcher()
    return harness._drop_fixtures(value, matches) if matches else value


@pytest.fixture(scope="module")
def client(django_db_blocker):
    """The library caches the way a production worker builds them at boot (as in the HTTP parity suite)."""
    from reader.startup import init_library_cache

    with django_db_blocker.unblock(), override_settings(ENABLE_LINKER=False):
        init_library_cache()
    return Client(raise_request_exception=False)


def _capture_page(client, url):
    import reader.views as reader_views

    react_calls = []
    renders = []
    real_render = reader_views.render

    def record_react_component(component, props, request):
        react_calls.append(
            {"component": component, "props": _mask(json.loads(props) if isinstance(props, str) else props)}
        )
        return "<ssr-stub/>"

    def record_render(request, template_name=None, context=None, **kwargs):
        context = dict(context or {})
        # propsJSON is the serialized form of the ReaderApp props (what the template embeds for hydration).
        props_json = context.get("propsJSON")
        renders.append(
            {
                "template": template_name,
                "status": kwargs.get("status"),
                "content_type": kwargs.get("content_type"),
                "context": _mask({k: v for k, v in context.items() if k != "propsJSON"}),
                "propsJSON": _mask(json.loads(props_json)) if props_json else None,
            }
        )
        return real_render(request, template_name=template_name, context=context, **kwargs)

    patches = [
        mock.patch.object(reader_views, "render_react_component", record_react_component),
        mock.patch.object(reader_views, "render", record_render),
    ]
    request_url = url
    if url == TOPIC_PAGE_WITH_POOL:
        from sefaria.model.topic import Topic

        request_url = "/topics/moses"
        patches.append(mock.patch.object(Topic, "get_pools", return_value=["library"]))
    for patch in patches:
        patch.start()
    try:
        response = client.get(quote(request_url, safe=harness._PATH_SAFE), follow=False)
    finally:
        for patch in reversed(patches):
            patch.stop()
    # The embedded propsJSON equals the props handed to the Node server whenever there was a call: say so once instead
    # of storing the (large) props twice.
    for render in renders:
        if any(render["propsJSON"] == call["props"] for call in react_calls):
            render["propsJSON"] = {"$same_as_react_props": True}
    return {
        "status": response.status_code,
        "location": response.get("Location"),
        "react_component_calls": react_calls,
        "template_renders": renders,
    }


@pytest.mark.parametrize(("family", "url"), _PAGE_CASES, ids=[f"{f}:{u}" for f, u in _PAGE_CASES])
def test_ssr_page_props(family, url, client, django_db_blocker):
    with django_db_blocker.unblock():
        check(SUITE, family, url, lambda: _drop_throwaway_records(_capture_page(client, url)))


def _capture_data_js(client):
    response = client.get(DATA_JS_URL, follow=False)
    context = response.context
    keys = (
        "toc_json",
        "topic_toc_json",
        "titles_json",
        "terms_json",
        "virtual_books",
        "SEARCH_INDEX_NAME_TEXT",
        "SEARCH_INDEX_NAME_SHEET",
    )
    values = {}
    for key in keys:
        value = context[key] if context is not None and key in context else None
        # the *_json values are JSON strings pasted into the JS: pin the structures they hold
        if isinstance(value, str) and key.endswith(("_json", "virtual_books")):
            try:
                value = json.loads(value)
            except ValueError:
                pass
        if key == "titles_json" and isinstance(value, list):
            # The title list comes out of a dict/set-keyed structure whose order changes from process to process
            # (seen: the same 67,472 titles in a different order on every run): only its content is defined.
            value = sorted(value)
        values[key] = value
    return {
        "status": response.status_code,
        "content_type": response.get("Content-Type"),
        "context": values,
        "toc_matches_toc_json": context is not None
        and json.loads(context["toc_json"]) == json.loads(json.dumps(context["toc"])),
        "topic_toc_matches_topic_toc_json": context is not None
        and json.loads(context["topic_toc_json"]) == json.loads(json.dumps(context["topic_toc"])),
    }


def test_ssr_data_js_context(client, django_db_blocker):
    with django_db_blocker.unblock():
        check(SUITE, "data_js", DATA_JS_URL, lambda: _drop_throwaway_records(_capture_data_js(client)))
