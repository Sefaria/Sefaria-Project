"""
Tests for sefaria.helper.linker_resource_panel_admin
"""

import pytest

from sefaria.helper import linker_resource_panel_admin as admin
from sefaria.model.marked_up_text_chunk import LinkerOutput, MarkedUpTextChunk

SEGMENT_REF = "Psalms 95:8"
SPAN = {"text": "במדבר", "charRange": [57, 62], "type": "citation", "ref": "Numbers 27:14"}


class FakeChunk:
    def __init__(self, spans):
        self.spans = spans
        self.saved = False

    def save(self):
        self.saved = True


def _payload(target_ref="Numbers 27:14"):
    return {
        "ref": SEGMENT_REF,
        "versionTitle": "Miqra according to the Masorah",
        "lang": "he",
        "text": SPAN["text"],
        "charRange": SPAN["charRange"],
        "targetRef": target_ref,
    }


@pytest.fixture
def invalidated(monkeypatch):
    calls = []
    monkeypatch.setattr(admin, "invalidate_citing_ref", calls.append)
    monkeypatch.setattr(admin, "_delete_generated_link", lambda *a, **kw: False)
    monkeypatch.setattr(admin, "rerun_linker_for_segment", lambda *a, **kw: None)
    return calls


@pytest.mark.parametrize("deleted", [True, False])
def test_set_linker_citation_deleted_invalidates_citing_ref(monkeypatch, invalidated, deleted):
    mutc = FakeChunk([dict(SPAN)])
    monkeypatch.setattr(admin, "_load_chunks", lambda *a: {MarkedUpTextChunk: mutc, LinkerOutput: None})

    result = admin.set_linker_citation_deleted(_payload(), user_id=None, deleted=deleted)

    assert result["mutcUpdated"] and mutc.saved
    assert invalidated == [SEGMENT_REF]


def test_set_linker_citation_deleted_no_match_does_not_invalidate(monkeypatch, invalidated):
    monkeypatch.setattr(admin, "_load_chunks", lambda *a: {MarkedUpTextChunk: None, LinkerOutput: None})

    with pytest.raises(Exception):
        admin.set_linker_citation_deleted(_payload(), user_id=None, deleted=True)

    assert invalidated == []
