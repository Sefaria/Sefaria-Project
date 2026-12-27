"""
Unit tests for the semantic_search app.

All tests run without a live pgvector connection and without a Gemini API key.
ORM-touching code is mocked at the SemanticTextChunk.objects / ChunkMetadata.objects /
Vector.objects boundary.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
import requests
from django.test import override_settings

from semantic_search.embedder import (
    QUERY_INITIAL_BACKOFF_SECONDS,
    QUERY_MAX_RETRIES,
    QUERY_TIMEOUT_SECONDS,
    EmbeddingError,
    GeminiEmbedder,
    embed_query,
    l2_normalize_vector,
)
from semantic_search.linked_refs import (
    _is_dictionary_oref,
    get_linked_ref_counts,
    get_linked_ref_enhancements,
    get_mean_std_linked_ref_enhancements,
)
from semantic_search.models import (
    DEFAULT_CHUNKING_SCHEME_ID,
    DEFAULT_EMBEDDING_MODEL_ID,
    ChunkMetadata,
    SemanticTextChunk,
    Vector,
)
from semantic_search.router import SemanticSearchRouter
from semantic_search.search import (
    VECTOR_QUERY_TIMEOUT_MS,
    bounded_vector_query,
    semantic_search,
    semantic_search_by_embedding,
)


def make_chunk(**overrides):
    defaults = {
        "ref": "Genesis 1:1",
        "chunked_from_ref": "Genesis 1",
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def mapping_normalizer(mapping):
    return lambda ref: mapping.get(ref, ref)


# ---------------------------------------------------------------------------
# Router
# ---------------------------------------------------------------------------


class TestSemanticSearchRouter:
    def _model(self, app_label):
        return SimpleNamespace(_meta=SimpleNamespace(app_label=app_label))

    def test_db_for_read_returns_vector_db(self):
        assert SemanticSearchRouter().db_for_read(self._model("semantic_search")) == "vector_db"

    def test_db_for_read_returns_none_for_other_apps(self):
        assert SemanticSearchRouter().db_for_read(self._model("auth")) is None

    def test_db_for_write_returns_vector_db(self):
        assert SemanticSearchRouter().db_for_write(self._model("semantic_search")) == "vector_db"

    def test_db_for_write_returns_none_for_other_apps(self):
        assert SemanticSearchRouter().db_for_write(self._model("sefaria")) is None

    def test_allow_migrate_blocks_semantic_search_on_any_db(self):
        router = SemanticSearchRouter()
        assert router.allow_migrate("default", "semantic_search") is False
        assert router.allow_migrate("vector_db", "semantic_search") is False

    def test_allow_migrate_does_not_block_other_apps(self):
        assert SemanticSearchRouter().allow_migrate("default", "auth") is None


# ---------------------------------------------------------------------------
# search_by_embedding filter allowlist
# ---------------------------------------------------------------------------


class TestSearchByEmbeddingFilters:
    def _run(self, filters):
        mock_objects = MagicMock()
        (
            mock_objects.filter.return_value.select_related.return_value.order_by.return_value.__getitem__.return_value
        ) = []
        with patch(
            "semantic_search.models.Vector.objects",
            mock_objects,
        ):
            Vector().search_by_embedding([0.0] * 1536, filters=filters)
        kwargs = dict(mock_objects.filter.call_args.kwargs)
        kwargs.pop("embedding_model_id", None)
        return kwargs

    def test_known_field_passes_through(self):
        kwargs = self._run({"language": "en"})
        assert kwargs == {"chunk_metadata__language": "en"}

    def test_ref_in_filter_passes_through(self):
        kwargs = self._run({"ref__in": ["Genesis 1:1", "Genesis 1:2"]})
        assert kwargs == {"chunk_metadata__ref__in": ["Genesis 1:1", "Genesis 1:2"]}

    def test_unknown_field_is_dropped(self):
        kwargs = self._run({"bad__inject": "x"})
        assert "chunk_metadata__bad__inject" not in kwargs
        assert not kwargs

    def test_mixed_keeps_known_drops_unknown(self):
        kwargs = self._run({"language": "en", "evil": "x", "index_title": "Genesis"})
        assert "chunk_metadata__language" in kwargs
        assert "chunk_metadata__index_title" in kwargs
        assert "chunk_metadata__evil" not in kwargs

    def test_none_filters_calls_filter_with_no_kwargs(self):
        assert self._run(None) == {}

    def test_empty_dict_calls_filter_with_no_kwargs(self):
        assert self._run({}) == {}

    def test_defaults_to_default_embedding_model_id(self):
        mock_objects = MagicMock()
        (
            mock_objects.filter.return_value.select_related.return_value.order_by.return_value.__getitem__.return_value
        ) = []
        with patch("semantic_search.models.Vector.objects", mock_objects):
            Vector().search_by_embedding([0.0] * 1536)
        assert mock_objects.filter.call_args.kwargs["embedding_model_id"] == DEFAULT_EMBEDDING_MODEL_ID


class TestLegacySearchByEmbeddingFilters:
    def _run(self, filters):
        mock_objects = MagicMock()
        mock_objects.filter.return_value.order_by.return_value.__getitem__.return_value = []
        with patch(
            "semantic_search.models.SemanticTextChunk.objects",
            mock_objects,
        ):
            SemanticTextChunk().search_by_embedding([0.0] * 1536, filters=filters)
        return dict(mock_objects.filter.call_args.kwargs)

    def test_known_field_passes_through(self):
        kwargs = self._run({"language": "en"})
        assert kwargs == {"language": "en"}

    def test_ref_in_filter_passes_through(self):
        kwargs = self._run({"ref__in": ["Genesis 1:1", "Genesis 1:2"]})
        assert kwargs == {"ref__in": ["Genesis 1:1", "Genesis 1:2"]}

    def test_unknown_field_is_dropped(self):
        kwargs = self._run({"bad__inject": "x"})
        assert "bad__inject" not in kwargs
        assert not kwargs


# ---------------------------------------------------------------------------
# upsert
# ---------------------------------------------------------------------------


class TestChunkMetadataUpsert:
    def test_empty_list_skips_bulk_create(self):
        with patch("semantic_search.models.ChunkMetadata") as mock_cls:
            ChunkMetadata().upsert([])
            mock_cls.objects.bulk_create.assert_not_called()

    def test_calls_bulk_create_with_conflict_args(self):
        chunk = MagicMock()
        with patch("semantic_search.models.ChunkMetadata") as mock_cls:
            ChunkMetadata().upsert([chunk])
            _, kwargs = mock_cls.objects.bulk_create.call_args
            assert kwargs["update_conflicts"] is True
            assert kwargs["unique_fields"] == [
                "ref",
                "version_title",
                "language",
                "chunk_ordinal",
                "chunking_scheme_id",
            ]

    def test_update_fields_excludes_unique_fields_and_created_at(self):
        chunk = MagicMock()
        with patch("semantic_search.models.ChunkMetadata") as mock_cls:
            ChunkMetadata().upsert([chunk])
            _, kwargs = mock_cls.objects.bulk_create.call_args
            update_fields = kwargs["update_fields"]
            for field in ["ref", "version_title", "language", "chunk_ordinal", "chunking_scheme_id"]:
                assert field not in update_fields
            assert "created_at" not in update_fields
            assert "updated_at" in update_fields
            assert "index_title" in update_fields
            assert "pagerank" in update_fields


class TestVectorUpsert:
    def test_empty_list_skips_bulk_create(self):
        with patch("semantic_search.models.Vector") as mock_cls:
            Vector().upsert([])
            mock_cls.objects.bulk_create.assert_not_called()

    def test_calls_bulk_create_with_conflict_args(self):
        vector = MagicMock()
        with patch("semantic_search.models.Vector") as mock_cls:
            Vector().upsert([vector])
            _, kwargs = mock_cls.objects.bulk_create.call_args
            assert kwargs["update_conflicts"] is True
            assert kwargs["unique_fields"] == ["chunk_metadata", "embedding_model_id"]

    def test_update_fields_excludes_unique_fields_and_created_at(self):
        vector = MagicMock()
        with patch("semantic_search.models.Vector") as mock_cls:
            Vector().upsert([vector])
            _, kwargs = mock_cls.objects.bulk_create.call_args
            update_fields = kwargs["update_fields"]
            assert "chunk_metadata_id" not in update_fields
            assert "embedding_model_id" not in update_fields
            assert "created_at" not in update_fields
            assert "text" in update_fields
            assert "embedding" in update_fields
            assert "updated_at" in update_fields


# ---------------------------------------------------------------------------
# get_indexed_unit_refs
# ---------------------------------------------------------------------------


class TestGetIndexedUnitRefs:
    def test_returns_a_set(self):
        mock_objects = MagicMock()
        mock_objects.filter.return_value.values_list.return_value.distinct.return_value = [
            "Genesis 1",
            "Genesis 1",
            "Genesis 2",
        ]
        with patch("semantic_search.models.ChunkMetadata.objects", mock_objects):
            result = ChunkMetadata().get_indexed_unit_refs("Genesis", "en", "SCT")
        assert isinstance(result, set)
        assert result == {"Genesis 1", "Genesis 2"}

    def test_filters_by_index_language_version_scheme_and_embedding_model(self):
        mock_objects = MagicMock()
        mock_objects.filter.return_value.values_list.return_value.distinct.return_value = []
        with patch("semantic_search.models.ChunkMetadata.objects", mock_objects):
            ChunkMetadata().get_indexed_unit_refs("Mishnah Berakhot", "he", "Torat Emet 357")
        mock_objects.filter.assert_called_once_with(
            index_title="Mishnah Berakhot",
            language="he",
            version_title="Torat Emet 357",
            chunking_scheme_id=DEFAULT_CHUNKING_SCHEME_ID,
            vectors__embedding_model_id=DEFAULT_EMBEDDING_MODEL_ID,
        )

    def test_empty_queryset_returns_empty_set(self):
        mock_objects = MagicMock()
        mock_objects.filter.return_value.values_list.return_value.distinct.return_value = []
        with patch("semantic_search.models.ChunkMetadata.objects", mock_objects):
            result = ChunkMetadata().get_indexed_unit_refs("Genesis", "en", "SCT")
        assert result == set()


# ---------------------------------------------------------------------------
# bulk_delete
# ---------------------------------------------------------------------------


class TestBulkDelete:
    def test_filters_by_ids(self):
        mock_objects = MagicMock()
        with patch("semantic_search.models.ChunkMetadata.objects", mock_objects):
            ChunkMetadata().bulk_delete(["id1", "id2"])
        mock_objects.filter.assert_called_once_with(id__in=["id1", "id2"])
        mock_objects.filter.return_value.delete.assert_called_once()

    def test_empty_list_still_calls_filter(self):
        mock_objects = MagicMock()
        with patch("semantic_search.models.ChunkMetadata.objects", mock_objects):
            ChunkMetadata().bulk_delete([])
        mock_objects.filter.assert_called_once_with(id__in=[])


# ---------------------------------------------------------------------------
# linked ref enhancement
# ---------------------------------------------------------------------------


class TestLinkedRefEnhancement:
    def test_dictionary_ref_detection_matches_dictionary_node_types(self):
        DictionaryNode = type("DictionaryNode", (), {})
        DictionaryEntryNode = type("DictionaryEntryNode", (), {})

        assert _is_dictionary_oref(SimpleNamespace(index_node=DictionaryNode()))
        assert _is_dictionary_oref(SimpleNamespace(index_node=DictionaryEntryNode()))

    def test_dictionary_ref_detection_matches_dictionary_categories(self):
        assert _is_dictionary_oref(
            SimpleNamespace(
                index_node=object(),
                index=SimpleNamespace(categories=["Reference", "Dictionary"]),
            )
        )
        assert not _is_dictionary_oref(
            SimpleNamespace(
                index_node=object(),
                index=SimpleNamespace(categories=["Tanakh"]),
            )
        )

    def test_collects_full_count_distribution(self):
        linked_refs_for = MagicMock(
            side_effect={
                "Genesis 1:1": ["Ref A", "Ref B"],
                "Genesis 1:2": ["Ref B", "Ref C"],
            }.get
        )
        chunks = [
            make_chunk(ref="Genesis 1:1"),
            make_chunk(ref="Genesis 1:2"),
        ]
        assert dict(get_linked_ref_counts(chunks, linked_refs_for_func=linked_refs_for)) == {
            "Ref A": 1,
            "Ref B": 2,
            "Ref C": 1,
        }

    def test_counts_direct_linked_refs_and_applies_threshold(self):
        linked_refs_for = MagicMock(
            side_effect={
                "Genesis 1:1": ["Ref A", "Ref B"],
                "Genesis 1:2": ["Ref B", "Ref C"],
            }.get
        )
        chunks = [
            make_chunk(ref="Genesis 1:1"),
            make_chunk(ref="Genesis 1:2"),
        ]
        result = get_linked_ref_enhancements(
            chunks,
            link_depth=1,
            min_link_count=2,
            linked_refs_for_func=linked_refs_for,
        )
        assert result.appended_refs == ["Ref B"]
        assert result.ref_counts == {"Ref B": 2}

    def test_normalizes_and_dedupes_source_refs_before_retrieving_links(self):
        linked_refs_for = MagicMock(return_value=["Ref A"])
        normalizer = mapping_normalizer(
            {
                "Rashi on Deut. 28:6:1": "Rashi on Deuteronomy 28:6:1",
                "Rashi on Deuteronomy 28:6:1": "Rashi on Deuteronomy 28:6:1",
            }
        )
        chunks = [
            make_chunk(ref="Rashi on Deut. 28:6:1"),
            make_chunk(ref="Rashi on Deuteronomy 28:6:1"),
        ]

        result = get_linked_ref_counts(
            chunks,
            linked_refs_for_func=linked_refs_for,
            normalize_ref_func=normalizer,
        )

        linked_refs_for.assert_called_once_with("Rashi on Deuteronomy 28:6:1")
        assert result == {"Ref A": 1}

    def test_normalizes_linked_refs_before_counting(self):
        linked_refs_for = MagicMock(
            side_effect={
                "Genesis 1:1": ["Deut. 28:6"],
                "Genesis 1:2": ["Deuteronomy 28:6"],
            }.get
        )
        normalizer = mapping_normalizer(
            {
                "Deut. 28:6": "Deuteronomy 28:6",
                "Deuteronomy 28:6": "Deuteronomy 28:6",
            }
        )
        chunks = [
            make_chunk(ref="Genesis 1:1"),
            make_chunk(ref="Genesis 1:2"),
        ]

        result = get_linked_ref_counts(
            chunks,
            linked_refs_for_func=linked_refs_for,
            normalize_ref_func=normalizer,
        )

        assert result == {"Deuteronomy 28:6": 2}

    def test_mean_2std_threshold_returns_statistical_outliers(self):
        linked_refs_for = MagicMock(
            side_effect={
                "Genesis 1:1": ["Ref A", "Ref Outlier"],
                "Genesis 1:2": ["Ref B", "Ref Outlier"],
                "Genesis 1:3": ["Ref C", "Ref Outlier"],
                "Genesis 1:4": ["Ref D", "Ref Outlier"],
                "Genesis 1:5": ["Ref E", "Ref Outlier"],
                "Genesis 1:6": ["Ref F", "Ref Outlier"],
                "Genesis 1:7": ["Ref G", "Ref Outlier"],
                "Genesis 1:8": ["Ref H", "Ref Outlier"],
                "Genesis 1:9": ["Ref I", "Ref Outlier"],
                "Genesis 1:10": ["Ref J", "Ref Outlier"],
            }.get
        )
        chunks = [make_chunk(ref=f"Genesis 1:{i}", chunked_from_ref="Genesis 1") for i in range(1, 11)]

        result = get_mean_std_linked_ref_enhancements(chunks, linked_refs_for_func=linked_refs_for)

        assert result.threshold_method == "mean_plus_std_multiplier"
        assert result.appended_refs == ["Ref Outlier"]
        assert result.ref_counts == {"Ref Outlier": 10}
        assert result.count_threshold > result.mean_count

    def test_mean_std_threshold_uses_min_count_floor_when_counts_have_no_variance(self):
        linked_refs_for = MagicMock(
            side_effect={
                "Genesis 1:1": ["Ref A"],
                "Genesis 1:2": ["Ref B"],
            }.get
        )
        chunks = [
            make_chunk(ref="Genesis 1:1"),
            make_chunk(ref="Genesis 1:2"),
        ]

        result = get_mean_std_linked_ref_enhancements(chunks, linked_refs_for_func=linked_refs_for)

        assert result.appended_refs == []
        assert result.ref_counts == {}
        assert result.std_count == 0
        assert result.count_threshold == 3
        assert result.min_count == 3

    def test_mean_std_threshold_accepts_std_multiplier(self):
        linked_refs_for = MagicMock(
            side_effect={
                "Genesis 1:1": ["Ref A", "Ref SemiOutlier"],
                "Genesis 1:2": ["Ref B", "Ref SemiOutlier"],
                "Genesis 1:3": ["Ref C", "Ref SemiOutlier"],
            }.get
        )
        chunks = [make_chunk(ref=f"Genesis 1:{i}", chunked_from_ref="Genesis 1") for i in range(1, 4)]

        stricter = get_mean_std_linked_ref_enhancements(
            chunks,
            std_threshold=2,
            linked_refs_for_func=linked_refs_for,
        )
        looser = get_mean_std_linked_ref_enhancements(
            chunks,
            std_threshold=1,
            linked_refs_for_func=linked_refs_for,
        )

        assert stricter.appended_refs == []
        assert looser.appended_refs == ["Ref SemiOutlier"]

    def test_mean_std_threshold_allows_min_count_override(self):
        linked_refs_for = MagicMock(
            side_effect={
                "Genesis 1:1": ["Ref A"],
                "Genesis 1:2": ["Ref B"],
            }.get
        )
        chunks = [
            make_chunk(ref="Genesis 1:1"),
            make_chunk(ref="Genesis 1:2"),
        ]

        result = get_mean_std_linked_ref_enhancements(
            chunks,
            min_count=1,
            linked_refs_for_func=linked_refs_for,
        )

        assert result.appended_refs == ["Ref A", "Ref B"]
        assert result.count_threshold == 1

    def test_excludes_original_result_refs(self):
        linked_refs_for = MagicMock(
            side_effect={
                "Genesis 1:1": ["Genesis 1:1", "Genesis 1", "Ref B"],
                "Genesis 1:2": ["Ref B"],
            }.get
        )
        chunks = [
            make_chunk(ref="Genesis 1:1", chunked_from_ref="Genesis 1"),
            make_chunk(ref="Genesis 1:2"),
        ]
        result = get_linked_ref_enhancements(
            chunks,
            link_depth=1,
            min_link_count=1,
            linked_refs_for_func=linked_refs_for,
        )
        assert result.appended_refs == ["Ref B"]

    def test_depth_two_fetches_and_counts_next_hop_links_from_source(self):
        linked_refs_for = MagicMock(
            side_effect={
                "Genesis 1:1": ["Ref B", "Ref D"],
                "Ref B": ["Ref D", "Ref E"],
                "Ref D": [],
            }.get
        )
        chunks = [
            make_chunk(ref="Genesis 1:1"),
        ]

        result = get_linked_ref_enhancements(
            chunks,
            link_depth=2,
            min_link_count=2,
            linked_refs_for_func=linked_refs_for,
        )

        linked_refs_for.assert_any_call("Ref B")
        linked_refs_for.assert_any_call("Ref D")
        assert result.appended_refs == ["Ref D"]
        assert result.ref_counts == {"Ref D": 2}

    def test_invalid_params_return_no_appended_refs(self):
        chunk = make_chunk()
        assert get_linked_ref_enhancements([chunk], link_depth=0, min_link_count=1).appended_refs == []
        assert get_linked_ref_enhancements([chunk], link_depth=1, min_link_count=0).appended_refs == []


# ---------------------------------------------------------------------------
# l2_normalize_vector
# ---------------------------------------------------------------------------


class TestL2NormalizeVector:
    def test_unit_vector_unchanged(self):
        v = [1.0, 0.0, 0.0]
        assert l2_normalize_vector(v) == pytest.approx([1.0, 0.0, 0.0])

    def test_normalizes_to_unit_length(self):
        v = [3.0, 4.0]
        result = l2_normalize_vector(v)
        norm = sum(x * x for x in result) ** 0.5
        assert norm == pytest.approx(1.0)

    def test_zero_vector_returned_unchanged(self):
        v = [0.0, 0.0, 0.0]
        assert l2_normalize_vector(v) == [0.0, 0.0, 0.0]


# ---------------------------------------------------------------------------
# embed_query
# ---------------------------------------------------------------------------


class TestEmbedQuery:
    @patch("semantic_search.embedder.l2_normalize_vector")
    @patch("semantic_search.embedder.GeminiEmbedder")
    def test_calls_embed_text_with_retrieval_query_task_type(self, mock_embedder_cls, mock_norm):
        mock_embedder_cls.return_value.embed_text.return_value = [0.1] * 1536
        mock_norm.return_value = [0.2] * 1536
        embed_query("love thy neighbor", api_key="test-key")
        mock_embedder_cls.return_value.embed_text.assert_called_once_with("love thy neighbor", "RETRIEVAL_QUERY")

    @patch("semantic_search.embedder.l2_normalize_vector")
    @patch("semantic_search.embedder.GeminiEmbedder")
    def test_result_passes_through_l2_normalize(self, mock_embedder_cls, mock_norm):
        raw = [0.3] * 1536
        normalized = [0.4] * 1536
        mock_embedder_cls.return_value.embed_text.return_value = raw
        mock_norm.return_value = normalized
        result = embed_query("query", api_key="key")
        mock_norm.assert_called_once_with(raw)
        assert result == normalized

    @patch("semantic_search.embedder.l2_normalize_vector")
    @patch("semantic_search.embedder.GeminiEmbedder")
    def test_embedder_initialized_with_api_key(self, mock_embedder_cls, mock_norm):
        mock_embedder_cls.return_value.embed_text.return_value = [0.0] * 1536
        mock_norm.return_value = [0.0] * 1536
        embed_query("test", api_key="my-secret-key")
        mock_embedder_cls.assert_called_once_with(
            api_key="my-secret-key",
            timeout_seconds=QUERY_TIMEOUT_SECONDS,
            max_retries=QUERY_MAX_RETRIES,
            initial_backoff_seconds=QUERY_INITIAL_BACKOFF_SECONDS,
        )

    def test_a_query_waits_at_most_about_twenty_seconds(self):
        connect, read = QUERY_TIMEOUT_SECONDS
        backoff_ceiling = sum(QUERY_INITIAL_BACKOFF_SECONDS * (2**i + 1) for i in range(QUERY_MAX_RETRIES - 1))
        assert QUERY_MAX_RETRIES * (connect + read) + backoff_ceiling <= 20

    def test_a_slow_gemini_is_tried_twice_then_given_up(self):
        with patch("semantic_search.embedder.time.sleep"):
            embedder = GeminiEmbedder(
                api_key="k",
                timeout_seconds=QUERY_TIMEOUT_SECONDS,
                max_retries=QUERY_MAX_RETRIES,
                initial_backoff_seconds=QUERY_INITIAL_BACKOFF_SECONDS,
            )
            with (
                patch.object(embedder.session, "post", side_effect=requests.exceptions.ReadTimeout("slow")) as post,
                pytest.raises(EmbeddingError),
            ):
                embedder.embed_text("q", "RETRIEVAL_QUERY")
        assert post.call_count == 2
        assert post.call_args.kwargs["timeout"] == QUERY_TIMEOUT_SECONDS


class TestGeminiApiKeyPlacement:
    """The key goes in a header: requests puts the URL in its error messages."""

    def test_the_key_is_sent_as_a_header_and_not_in_the_url(self):
        embedder = GeminiEmbedder(api_key="AIza-secret")
        response = MagicMock(status_code=200, ok=True)
        response.json.return_value = {"embedding": {"values": [0.1]}}
        with patch.object(embedder.session, "post", return_value=response) as post:
            embedder.embed_text("q", "RETRIEVAL_QUERY")
        assert embedder.session.headers["x-goog-api-key"] == "AIza-secret"
        assert "params" not in post.call_args.kwargs
        assert "AIza-secret" not in post.call_args.args[0]

    def test_a_connection_error_message_does_not_carry_the_key(self):
        embedder = GeminiEmbedder(api_key="AIza-secret", max_retries=1)

        def refuse(adapter, request, **kwargs):
            raise requests.exceptions.ConnectionError(f"Max retries exceeded with url: {request.url}")

        with patch.object(requests.adapters.HTTPAdapter, "send", refuse), pytest.raises(EmbeddingError) as raised:
            embedder.embed_text("q", "RETRIEVAL_QUERY")
        assert "AIza-secret" not in str(raised.value)


# ---------------------------------------------------------------------------
# semantic_search helper
# ---------------------------------------------------------------------------


class TestSemanticSearch:
    @override_settings(GEMINI_API_KEY="test-key", SEMANTIC_SEARCH_TABLE_VERSION="legacy")
    @patch("semantic_search.search.SemanticTextChunk")
    @patch("semantic_search.search.embed_query")
    def test_calls_embed_query_then_legacy_search_when_selected(self, mock_embed, mock_chunk_cls):
        mock_embed.return_value = [0.5] * 1536
        mock_chunk_cls.return_value.search_by_embedding.return_value = []
        semantic_search("what is shabbat")
        mock_embed.assert_called_once()
        assert mock_embed.call_args[0][0] == "what is shabbat"
        mock_chunk_cls.return_value.search_by_embedding.assert_called_once_with([0.5] * 1536, limit=10, filters=None)

    @override_settings(GEMINI_API_KEY="test-key", SEMANTIC_SEARCH_TABLE_VERSION="legacy")
    @patch("semantic_search.search.SemanticTextChunk")
    @patch("semantic_search.search.embed_query")
    def test_forwards_filters_and_limit_to_legacy_when_selected(self, mock_embed, mock_chunk_cls):
        mock_embed.return_value = [0.1] * 1536
        mock_chunk_cls.return_value.search_by_embedding.return_value = []
        semantic_search("query", filters={"language": "en"}, limit=5)
        mock_chunk_cls.return_value.search_by_embedding.assert_called_once_with(
            [0.1] * 1536, limit=5, filters={"language": "en"}
        )

    @override_settings(GEMINI_API_KEY="test-key", SEMANTIC_SEARCH_TABLE_VERSION="legacy")
    @patch("semantic_search.search.SemanticTextChunk")
    @patch("semantic_search.search.embed_query")
    def test_returns_legacy_search_results_when_selected(self, mock_embed, mock_chunk_cls):
        mock_embed.return_value = [0.0] * 1536
        expected = [MagicMock()]
        mock_chunk_cls.return_value.search_by_embedding.return_value = expected
        assert semantic_search("query") == expected

    @override_settings(SEMANTIC_SEARCH_TABLE_VERSION="legacy")
    @patch("semantic_search.search.SemanticTextChunk")
    def test_search_by_embedding_uses_legacy_table_when_selected(self, mock_chunk_cls):
        embedding = [0.25] * 1536
        expected = [MagicMock()]
        mock_chunk_cls.return_value.search_by_embedding.return_value = expected
        assert semantic_search_by_embedding(embedding, filters={"ref": "Genesis 1"}, limit=2) == expected
        mock_chunk_cls.return_value.search_by_embedding.assert_called_once_with(
            embedding, limit=2, filters={"ref": "Genesis 1"}
        )

    @override_settings(SEMANTIC_SEARCH_TABLE_VERSION="new")
    @patch("semantic_search.search.Vector")
    def test_search_by_embedding_uses_new_tables_when_enabled(self, mock_vector_cls):
        embedding = [0.25] * 1536
        expected = [MagicMock()]
        mock_vector_cls.return_value.search_by_embedding.return_value = expected
        assert semantic_search_by_embedding(embedding, filters={"ref": "Genesis 1"}, limit=2) == expected
        mock_vector_cls.return_value.search_by_embedding.assert_called_once_with(
            embedding, limit=2, filters={"ref": "Genesis 1"}, embedding_model_id=DEFAULT_EMBEDDING_MODEL_ID
        )

    @override_settings(SEMANTIC_SEARCH_TABLE_VERSION="bad")
    def test_search_by_embedding_rejects_invalid_table_version(self):
        with pytest.raises(ValueError, match="Invalid SEMANTIC_SEARCH_TABLE_VERSION"):
            semantic_search_by_embedding([0.25] * 1536)


class TestSemanticSearchCutover:
    def test_missing_setting_defaults_to_new_backend(self):
        with (
            patch("semantic_search.search.settings", SimpleNamespace()),
            patch("semantic_search.search.Vector") as vector,
            patch("semantic_search.search.SemanticTextChunk") as legacy,
        ):
            vector.return_value.search_by_embedding.return_value = []
            assert semantic_search_by_embedding([0.1] * 1536) == []
            vector.return_value.search_by_embedding.assert_called_once()
            legacy.assert_not_called()


# ---------------------------------------------------------------------------
# Statement timeout on vector queries
# ---------------------------------------------------------------------------


class TestBoundedVectorQuery:
    def test_sets_a_local_statement_timeout_inside_a_vector_db_transaction(self):
        with (
            patch("semantic_search.search.connections") as conns,
            patch("semantic_search.search.transaction") as txn,
        ):
            conns.databases = {"vector_db": {}}
            cursor = conns.__getitem__.return_value.cursor.return_value.__enter__.return_value
            with bounded_vector_query():
                txn.atomic.assert_called_once_with(using="vector_db")
                txn.atomic.return_value.__enter__.assert_called_once()
                cursor.execute.assert_called_once_with("SET LOCAL statement_timeout = %s", [VECTOR_QUERY_TIMEOUT_MS])
                txn.atomic.return_value.__exit__.assert_not_called()
            txn.atomic.return_value.__exit__.assert_called_once()

    def test_does_nothing_without_the_vector_db_alias(self):
        with (
            patch("semantic_search.search.connections") as conns,
            patch("semantic_search.search.transaction") as txn,
        ):
            conns.databases = {"default": {}}
            with bounded_vector_query():
                pass
            txn.atomic.assert_not_called()

    @pytest.mark.parametrize("backend", ["new", "legacy"])
    def test_both_backends_search_inside_the_bound(self, backend):
        order = []
        with (
            override_settings(SEMANTIC_SEARCH_TABLE_VERSION=backend),
            patch("semantic_search.search.bounded_vector_query") as bound,
            patch("semantic_search.search.Vector") as vector,
            patch("semantic_search.search.SemanticTextChunk") as legacy,
        ):
            bound.return_value.__enter__.side_effect = lambda: order.append("enter")
            bound.return_value.__exit__.side_effect = lambda *exc: order.append("exit")
            searched = vector if backend == "new" else legacy
            searched.return_value.search_by_embedding.side_effect = lambda *a, **k: order.append("search") or []
            semantic_search_by_embedding([0.1])
        assert order == ["enter", "search", "exit"]
