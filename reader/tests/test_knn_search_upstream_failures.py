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
