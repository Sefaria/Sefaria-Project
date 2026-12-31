"""A slow or failing semantic search backend answers fast with a generic error."""

from unittest.mock import patch

import pytest
from django.db import OperationalError
from django.test import RequestFactory, override_settings


def _post():
    from api.views import KnnSearch

    request = RequestFactory().post(
        "/api/knn-search",
        data={"query": "Sabbath", "include_linked_refs": True},
        content_type="application/json",
    )
    return KnnSearch.as_view()(request)


@pytest.fixture(autouse=True)
def _configured():
    with override_settings(GEMINI_API_KEY="test-key", SEMANTIC_SEARCH_TABLE_VERSION="new"):
        yield


class TestKnnSearchUpstreamFailures:
    def test_a_cancelled_vector_query_is_503_with_retry_after(self):
        with (
            patch("semantic_search.search.get_query_embedding", return_value=[0.1] * 1536),
            patch(
                "semantic_search.search.semantic_search_by_embedding",
                side_effect=OperationalError("canceling statement due to statement timeout"),
            ),
        ):
            response = _post()
        assert response.status_code == 503
        assert response["Retry-After"] == "5"
        assert b"statement timeout" not in response.content

    def test_a_timeout_in_the_linked_ref_searches_is_503_too(self):
        with (
            patch("semantic_search.search.get_query_embedding", return_value=[0.1] * 1536),
            patch("semantic_search.search.semantic_search_by_embedding", return_value=[]),
            patch(
                "semantic_search.linked_refs.get_mean_std_linked_ref_enhancements",
                side_effect=OperationalError("canceling statement due to statement timeout"),
            ),
        ):
            response = _post()
        assert response.status_code == 503

    @pytest.mark.parametrize(
        "detail",
        ["Max retries exceeded with url: /v1beta/models/x:embedContent?key=AIza-secret", "503 upstream"],
    )
    def test_an_embedding_failure_is_502_without_the_upstream_text(self, detail):
        from semantic_search.embedder import EmbeddingError

        with patch("semantic_search.search.get_query_embedding", side_effect=EmbeddingError(detail)):
            response = _post()
        assert response.status_code == 502
        assert detail.encode() not in response.content
        assert b"AIza" not in response.content


class TestLinkedRefSearchBudget:
    """Oversized linked refs past the time budget are omitted, not searched."""

    def _serialize(self, deadline):
        from api.views import KnnSearch

        with (
            patch.object(KnnSearch, "_is_supported_linked_ref", return_value=True),
            patch.object(KnnSearch, "_ref_text", return_value="x" * (KnnSearch.LINKED_REF_FULL_TEXT_CHAR_LIMIT + 1)),
            patch.object(KnnSearch, "_semantic_chunks_for_linked_ref", return_value=([], None)) as search,
        ):
            out = KnnSearch._serialize_linked_refs(["Genesis 1:1", "Genesis 1:2"], True, [0.1], None, deadline)
        return out, search

    def test_past_the_budget_no_vector_search_runs(self):
        out, search = self._serialize(deadline=0)
        search.assert_not_called()
        assert [r["text_source"] for r in out] == ["omitted_search_time_budget"] * 2

    def test_within_the_budget_the_search_runs(self):
        import time

        _, search = self._serialize(deadline=time.monotonic() + 60)
        assert search.call_count == 2

    def test_the_view_passes_a_deadline_inside_the_budget(self):
        import time

        from api.views import KnnSearch

        with (
            patch("semantic_search.search.get_query_embedding", return_value=[0.1] * 1536),
            patch("semantic_search.search.semantic_search_by_embedding", return_value=[]),
            patch("semantic_search.linked_refs.get_mean_std_linked_ref_enhancements"),
            patch.object(KnnSearch, "_top_linked_refs", return_value=[]),
            patch.object(KnnSearch, "_serialize_linked_refs", return_value=[]) as serialize,
        ):
            before = time.monotonic()
            response = _post()
        assert response.status_code == 200
        deadline = serialize.call_args.kwargs["deadline"]
        assert before < deadline <= time.monotonic() + KnnSearch.LINKED_REF_SEARCH_BUDGET_SECONDS
