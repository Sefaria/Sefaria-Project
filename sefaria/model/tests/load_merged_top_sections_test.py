"""load_merged_top_sections() batches the queries of Ref.text() for many sections of one book."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from pymongo.errors import OperationFailure

from sefaria.model import text as text_module
from sefaria.model.text import Ref, _find_top_sections


class FakeOref:
    """The parts of a Ref that the query is built from."""

    def __init__(self, sections, to_sections=None, address=("chapter",), range_index=1):
        self.index = SimpleNamespace(title="Book")
        self.sections = sections
        self.toSections = to_sections or sections
        self._address = list(address)
        self._range_index = range_index

    def storage_address(self, format="string"):
        return self._address if format == "list" else ".".join(self._address)

    def range_index(self):
        return self._range_index

    top_level_slice = Ref.top_level_slice


class FakeTexts:
    """Answers with as many sections as were asked for, or fails if they are more than `max_sections`."""

    def __init__(self, max_sections=1000, code=10334):
        self.max_sections = max_sections
        self.code = code
        self.projections = []
        self.matches = []

    def aggregate(self, pipeline):
        self.matches.append(pipeline[0]["$match"])
        projection = pipeline[1]["$project"]
        self.projections.append(projection)
        names = [k for k in projection if k.startswith("section_")]
        if len(names) > self.max_sections:
            raise OperationFailure("too large", self.code)
        return [{"_id": 1, "versionTitle": "V", **{name: [f"text of {projection[name]}"] for name in names}}]


def _run(texts, orefs):
    with patch.object(text_module, "db", SimpleNamespace(texts=texts)):
        return _find_top_sections(orefs)


def _slice_of(projection, i=0):
    return projection[f"section_{i}"]["$cond"][1]["$slice"]


def test_all_sections_are_read_in_one_query():
    texts = FakeTexts()
    results = _run(texts, [FakeOref([1]), FakeOref([7])])
    assert len(texts.projections) == 1
    assert _slice_of(texts.projections[0], 0) == ["$chapter", 0, 1]
    assert _slice_of(texts.projections[0], 1) == ["$chapter", 6, 1]
    assert [len(r) for r in results] == [1, 1]
    assert set(results[0][0]) == {"versionTitle", "chapter"}


@pytest.mark.parametrize(
    "show_unreleased, expected",
    [
        (False, {"$and": [{"title": "Book"}, {"unreleased": {"$ne": True}}]}),
        (True, {"title": "Book"}),
    ],
)
def test_unreleased_versions_are_filtered_like_versionset(settings, show_unreleased, expected):
    settings.SHOW_UNRELEASED_CONTENT = show_unreleased
    texts = FakeTexts()
    _run(texts, [FakeOref([1])])
    assert texts.matches == [expected]


def test_range_of_top_level_elements_is_read_whole():
    """In a depth 1 text, the top section of "Book 2-4" is the range itself."""
    texts = FakeTexts()
    _run(texts, [FakeOref([2], [4], range_index=0)])
    assert _slice_of(texts.projections[0]) == ["$chapter", 1, 3]


def test_content_of_a_complex_text_is_nested_by_its_address():
    results = _run(FakeTexts(), [FakeOref([1], address=("chapter", "Genesis", "Noach"))])
    assert list(results[0][0]["chapter"]["Genesis"]) == ["Noach"]


def test_batch_is_split_when_the_result_is_too_large():
    texts = FakeTexts(max_sections=2)
    orefs = [FakeOref([i]) for i in range(1, 6)]
    results = _run(texts, orefs)
    expected = [_run(FakeTexts(), [oref])[0] for oref in orefs]
    assert results == expected


@pytest.mark.parametrize("code, sections", [(50, 4), (10334, 1)])
def test_other_failures_are_raised(code, sections):
    """A different error, or a single section that is too large, can't be solved by splitting."""
    with pytest.raises(OperationFailure):
        _run(FakeTexts(max_sections=0, code=code), [FakeOref([i + 1]) for i in range(sections)])
