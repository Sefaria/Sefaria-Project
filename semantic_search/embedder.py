import math
import random
import time

import requests

_MODEL = "gemini-embedding-001"
_DIM = 1536
_GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"
_RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}
_RETRYABLE_EXCEPTIONS = (
    requests.exceptions.ConnectionError,
    requests.exceptions.Timeout,
)

# A web request waits on the query embedding, so it gets a short budget: two tries, each with 3s to
# connect and 5s between received bytes, about 17s when the host does not answer. (The read timeout
# is not a total deadline, and DNS is not covered.) The defaults below (60s, five tries, about five
# minutes) are for the batch embedding jobs, where waiting is fine.
QUERY_TIMEOUT_SECONDS = (3, 5)
QUERY_MAX_RETRIES = 2
QUERY_INITIAL_BACKOFF_SECONDS = 0.25


class EmbeddingError(Exception):
    pass


class GeminiEmbedder:
    def __init__(
        self,
        api_key: str,
        timeout_seconds: float | tuple[float, float] = 60,
        max_retries: int = 5,
        initial_backoff_seconds: float = 1.0,
    ):
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.initial_backoff_seconds = initial_backoff_seconds
        self.session = requests.Session()
        # The key goes in a header, not the query string: requests puts the URL in its
        # connection-error messages, and those reach logs and error responses.
        self.session.headers["x-goog-api-key"] = api_key

    def _backoff(self, attempt: int) -> None:
        delay = self.initial_backoff_seconds * (2**attempt) + random.uniform(0, self.initial_backoff_seconds)
        time.sleep(delay)

    def embed_text(self, text: str, task_type: str) -> list[float]:
        url = f"{_GEMINI_API_BASE}/models/{_MODEL}:embedContent"
        body = {
            "content": {"parts": [{"text": text}]},
            "outputDimensionality": _DIM,
            "taskType": task_type,
        }
        last_error: Exception | None = None
        for attempt in range(self.max_retries):
            try:
                response = self.session.post(
                    url,
                    json=body,
                    timeout=self.timeout_seconds,
                )
            except _RETRYABLE_EXCEPTIONS as exc:
                last_error = exc
                if attempt < self.max_retries - 1:
                    self._backoff(attempt)
                continue

            if response.status_code in _RETRYABLE_STATUS_CODES:
                last_error = EmbeddingError(f"{response.status_code} {response.text[:200]}")
                if attempt < self.max_retries - 1:
                    self._backoff(attempt)
                continue

            if not response.ok:
                raise EmbeddingError(f"Embedding failed: {response.status_code} {response.text}")

            payload = response.json()
            values = (payload.get("embedding") or {}).get("values")
            if values is None:
                raise EmbeddingError(f"Missing embedding values in response: {payload}")
            return values

        detail = f": {last_error}" if last_error is not None else ""
        raise EmbeddingError(f"Embedding failed after {self.max_retries} attempts{detail}")


def l2_normalize_vector(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vector))
    if norm == 0:
        return vector
    return [v / norm for v in vector]


def embed_query(query: str, api_key: str) -> list[float]:
    embedder = GeminiEmbedder(
        api_key=api_key,
        timeout_seconds=QUERY_TIMEOUT_SECONDS,
        max_retries=QUERY_MAX_RETRIES,
        initial_backoff_seconds=QUERY_INITIAL_BACKOFF_SECONDS,
    )
    return l2_normalize_vector(embedder.embed_text(query, "RETRIEVAL_QUERY"))


def embed_documents(texts: list[str], api_key: str) -> list[list[float]]:
    embedder = GeminiEmbedder(api_key=api_key)
    return [embedder.embed_text(text, "RETRIEVAL_DOCUMENT") for text in texts]
