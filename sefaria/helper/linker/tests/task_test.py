"""
Tests for sefaria.helper.linker.tasks
"""

from types import SimpleNamespace

import pytest
from ne_span import NEDoc

from sefaria.helper.linker.tasks import _extract_resolved_spans, _get_link_trefs_to_add_and_delete
from sefaria.model.linker.ref_part import RawRef
from sefaria.model.linker.ref_resolver import ResolvedRef

pytestmark = pytest.mark.needs_linker


@pytest.mark.parametrize(
    "added,existing,other,expected_add,expected_delete,test_id",
    [
        # Empty sets
        (set(), set(), set(), set(), set(), "all_empty"),
        # Adding new refs
        ({"Genesis 1:1", "Exodus 2:3"}, set(), set(), {"Genesis 1:1", "Exodus 2:3"}, set(), "add_new_refs"),
        # No additions when already linked
        pytest.param(
            {"Genesis 1:1", "Exodus 2:3"}, {"Genesis 1:1", "Exodus 2:3"}, set(), set(), set(), "already_linked"
        ),
        # Partial additions
        (
            {"Genesis 1:1", "Exodus 2:3", "Leviticus 3:4"},
            {"Genesis 1:1"},
            set(),
            {"Exodus 2:3", "Leviticus 3:4"},
            set(),
            "partial_add",
        ),
        # Deleting prev refs
        (set(), {"Genesis 1:1", "Exodus 2:3"}, set(), set(), {"Genesis 1:1", "Exodus 2:3"}, "delete_prev_refs"),
        # No deletions when prev refs still linked
        (
            set(),
            {"Genesis 1:1", "Exodus 2:3"},
            {"Genesis 1:1", "Exodus 2:3", "Leviticus 3:4"},
            set(),
            set(),
            "prev_refs_preserved",
        ),
        # Partial deletions
        (
            set(),
            {"Genesis 1:1", "Exodus 2:3", "Leviticus 3:4"},
            {"Genesis 1:1"},
            set(),
            {"Exodus 2:3", "Leviticus 3:4"},
            "partial_delete",
        ),
        # Add and delete simultaneously
        (
            {"Genesis 1:1", "Exodus 2:3"},
            {"Leviticus 3:4", "Numbers 4:5"},
            set(),
            {"Genesis 1:1", "Exodus 2:3"},
            {"Leviticus 3:4", "Numbers 4:5"},
            "add_and_delete",
        ),
        ({"Genesis 1:1"}, {"Exodus 2:3"}, set(), {"Genesis 1:1"}, {"Exodus 2:3"}, "single_ref_swap"),
        # Complex scenarios
        (
            {"Genesis 1:1", "Exodus 2:3", "Leviticus 3:4"},
            {"Leviticus 3:4", "Genesis 1:1", "Numbers 4:5", "Deuteronomy 5:6"},
            {"Leviticus 3:4"},
            {"Exodus 2:3"},
            {"Numbers 4:5", "Deuteronomy 5:6"},
            "complex_overlapping",
        ),
        (
            {"Genesis 1:1", "Exodus 2:3"},
            {"Genesis 1:1", "Exodus 2:3", "Leviticus 3:4", "Numbers 4:5"},
            {"Leviticus 3:4", "Numbers 4:5"},
            set(),
            set(),
            "all_preserved",
        ),
        (
            {"Genesis 1:1", "Exodus 2:3"},
            {"Genesis 1:1", "Leviticus 3:4"},
            {"Genesis 1:1"},
            {"Exodus 2:3"},
            {"Leviticus 3:4"},
            "same_ref_in_both",
        ),
    ],
)
def test_link_trefs_operations(added, existing, other, expected_add, expected_delete, test_id):
    """Test various scenarios for adding and deleting link trefs"""
    to_add, to_delete = _get_link_trefs_to_add_and_delete(added, existing, other)

    assert to_add == expected_add, f"Failed for test: {test_id}"
    assert to_delete == expected_delete, f"Failed for test: {test_id}"


def _make_resolved_ref(doc_text, span_text, tref):
    doc = NEDoc(doc_text)
    start = doc_text.index(span_text)
    end = start + len(span_text)
    raw_ref = RawRef(doc.subspan(slice(start, end)), "he", [])
    # _extract_resolved_spans only ever calls .normal() on `ref`, so a stand-in avoids needing a real Ref/DB
    fake_ref = SimpleNamespace(normal=lambda: tref)
    return ResolvedRef(raw_ref, [], fake_ref)


@pytest.mark.parametrize(
    ("doc_text", "span_text", "tref"),
    [
        # Rashba on Berakhot 17b:1: "אסקה רב אשי בגמרא (לקמן ברכות יח, א) דמוטל...". Confirmed against the real
        # LinkerOutput debug span (GET /api/v3/texts/Rashba_on_Berakhot.17b.1?debug_mode=linker) that the raw
        # entity span is 'בגמרא (לקמן ברכות יח, א' -- the trailing ")" is just outside the matched span.
        ["אסקה רב אשי בגמרא (לקמן ברכות יח, א) דמוטל עליו לקוברו", "בגמרא (לקמן ברכות יח, א", "Berakhot 18a"],
    ],
)
def test_extract_resolved_spans_end_paren(doc_text, span_text, tref):
    """
    `_extract_resolved_spans` builds the citation spans that end up on the live MarkedUpTextChunk (i.e. the
    text that actually gets highlighted/linked for readers), and it reads straight off
    `resolved_ref.raw_entity.char_indices`/`.text` rather than `resolved_ref.pretty_text`. `pretty_text`
    already knows how to extend the span to include a trailing ")" just outside the raw entity (see
    test_pretty_text_end_paren in sefaria/model/linker/tests/linker_test.py) -- this function just never
    consults it, so the closing paren silently gets dropped from what's actually shown to readers.
    """
    resolved_ref = _make_resolved_ref(doc_text, span_text, tref)
    spans = _extract_resolved_spans([resolved_ref])

    assert len(spans) == 1
    assert spans[0]["text"] == resolved_ref.pretty_text
    start, end = spans[0]["charRange"]
    assert doc_text[start:end] == resolved_ref.pretty_text


def test_fire_and_forget_tasks_do_not_store_results():
    """
    These tasks return None and nothing reads their result, so storing one only adds a Redis SET (and its
    later expiry DEL) per call to the AOF.
    """
    from sefaria.helper.linker.tasks import (
        link_segment_with_worker_ignore_result,
        process_ambiguous_resolution,
        process_non_segment_resolution,
    )
    from sefaria.helper.llm.tasks.sheet_scoring import save_sheet_scoring

    assert process_ambiguous_resolution.ignore_result is True
    assert process_non_segment_resolution.ignore_result is True
    assert save_sheet_scoring.ignore_result is True
    assert link_segment_with_worker_ignore_result.ignore_result is True


def test_tasks_whose_result_is_read_keep_storing_it():
    """
    Do not add ignore_result to these: their task id is returned to a client that polls the task status
    (rerun_linker_for_segment, generate_topic_prompts_api), or their result is awaited with .get()
    (find-refs, parse-citation), and an ignored result would leave the task PENDING forever.
    """
    from sefaria.helper.linker.tasks import find_refs_api_task, link_segment_with_worker, parse_linker_citation_task
    from sefaria.helper.llm.tasks.topic_prompts import save_topic_prompts

    assert not link_segment_with_worker.ignore_result
    assert not find_refs_api_task.ignore_result
    assert not parse_linker_citation_task.ignore_result
    assert not save_topic_prompts.ignore_result


def test_enqueue_linking_chain_routes_by_store_result(monkeypatch):
    from sefaria.helper.linker import tasks

    names = []

    class FakeSig:
        def apply_async(self):
            return "async_result"

    monkeypatch.setattr(tasks, "signature", lambda name, **kw: names.append(name) or FakeSig())
    args = tasks.LinkingArgs(ref="Genesis 1:1", text="t", lang="en", vtitle="v", user_id=None, kwargs={})

    tasks.enqueue_linking_chain(args)
    tasks.enqueue_linking_chain(args, store_result=False)

    assert names == ["linker.link_segment_with_worker", "linker.link_segment_with_worker_ignore_result"]


@pytest.mark.parametrize("use_varnish,expected", [(True, ["Psalms 95:8"]), (False, [])])
def test_invalidate_citing_ref(monkeypatch, use_varnish, expected):
    from sefaria.helper.linker import tasks

    calls = []
    monkeypatch.setattr(tasks, "USE_VARNISH", use_varnish)
    monkeypatch.setattr(tasks, "invalidate_ref", lambda oref: calls.append(oref.normal()))

    tasks.invalidate_citing_ref("Psalms 95:8")

    assert calls == expected


def test_replace_existing_chunk_invalidates_citing_ref(monkeypatch):
    from sefaria.helper.linker import tasks

    calls = []
    saved = []

    class FakeMUTC:
        def __init__(self, attrs=None):
            self.__dict__.update(attrs or {})

        def load(self, query):
            return None

        def save(self):
            saved.append(self.ref)

    monkeypatch.setattr(tasks, "MarkedUpTextChunk", FakeMUTC)
    monkeypatch.setattr(tasks, "_mutc_deleted_spans_from_linker_output", lambda *a, **kw: [])
    monkeypatch.setattr(tasks, "invalidate_citing_ref", calls.append)
    chunk = FakeMUTC(
        {
            "ref": "Psalms 95:8",
            "language": "he",
            "versionTitle": "v",
            "spans": [{"charRange": [0, 1], "text": "x", "type": "citation", "ref": "Numbers 1:1"}],
        }
    )

    tasks._replace_existing_chunk(chunk)

    assert saved == ["Psalms 95:8"]
    assert calls == ["Psalms 95:8"]
