from contextlib import contextmanager

from django.conf import settings
from django.db import connections, transaction

from semantic_search.embedder import embed_query
from semantic_search.models import (
    DEFAULT_EMBEDDING_MODEL_ID,
    ChunkMetadata,
    SemanticTextChunk,
    Vector,
)

VECTOR_DB_ALIAS = "vector_db"

# Postgres cancels a vector query that runs longer than this, so a slow query cannot hold a web
# thread. (Connecting is bounded separately: vector_db sets connect_timeout 3 in the helm local settings.) SET LOCAL scopes it to the search's own transaction; the embedding jobs that write
# through the same connection settings are not affected.
VECTOR_QUERY_TIMEOUT_MS = 5000


@contextmanager
def bounded_vector_query():
    """Run the vector queries inside it under VECTOR_QUERY_TIMEOUT_MS.

    A query past the limit raises django.db.OperationalError. Tests drop the vector_db alias
    (sefaria/conftest.py), so without it this does nothing.
    """
    if VECTOR_DB_ALIAS not in connections.databases:
        yield
        return
    with transaction.atomic(using=VECTOR_DB_ALIAS):
        with connections[VECTOR_DB_ALIAS].cursor() as cursor:
            cursor.execute("SET LOCAL statement_timeout = %s", [VECTOR_QUERY_TIMEOUT_MS])
        yield


def get_search_table_version() -> str:
    """Backend selected for search; also reported by the authenticated API."""
    table_version = getattr(settings, "SEMANTIC_SEARCH_TABLE_VERSION", "new")
    if table_version not in ("new", "legacy"):
        raise ValueError(f"Invalid SEMANTIC_SEARCH_TABLE_VERSION: {table_version}")
    return table_version


def semantic_search(
    query: str,
    filters: dict | None = None,
    limit: int = 10,
) -> list[ChunkMetadata | SemanticTextChunk]:
    embedding = get_query_embedding(query)
    return semantic_search_by_embedding(embedding, filters=filters, limit=limit)


def get_query_embedding(query: str) -> list[float]:
    api_key = getattr(settings, "GEMINI_API_KEY", "")
    if not api_key:
        raise ValueError("GEMINI_API_KEY is not configured")
    return embed_query(query, api_key=api_key)


def semantic_search_by_embedding(
    embedding: list[float],
    filters: dict | None = None,
    limit: int = 10,
    embedding_model_id: int = DEFAULT_EMBEDDING_MODEL_ID,
) -> list[ChunkMetadata | SemanticTextChunk]:
    table_version = get_search_table_version()
    with bounded_vector_query():
        if table_version == "new":
            return Vector().search_by_embedding(
                embedding, limit=limit, filters=filters, embedding_model_id=embedding_model_id
            )
        return SemanticTextChunk().search_by_embedding(embedding, limit=limit, filters=filters)
