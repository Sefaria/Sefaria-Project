"""
Context-aware disambiguation of named entities with the BERURIA-NEL model (Sefaria/BERURIA-NEL on the Hugging Face Hub),
served by the GPU server.

TopicMatcher resolves a named entity by its title alone. When a title matches several topics ("Rabbi Yose", "Judah"),
or none, the disambiguator sends the mention with its surrounding text to the GPU server, which ranks candidate entries
with a cross-encoder and returns one entry or abstains. Only entries that are Sefaria topics ("topic:<slug>") are used.

GPU server contract: POST {GPU_SERVER_URL}/link-named-entities
    request:  {"lang": "en", "mentions": [{"text": str, "start": int, "end": int, "type": "Person", "ref": str}, ...]}
    response: {"results": [{"entity": "topic:<slug>" | null, "p": float}, ...]}   (one result per mention, same order)
"""

import dataclasses

import requests
import structlog

logger = structlog.get_logger(__name__)

TOPIC_PREFIX = "topic:"


@dataclasses.dataclass
class DisambiguationRequest:
    text: str
    start: int
    end: int
    type: str
    ref: str = ""


class NamedEntityDisambiguator:
    """
    Client for the GPU server's /link-named-entities endpoint. Any failure (timeout, HTTP error, malformed response)
    is logged and returns no answer for every mention, so the caller keeps its title-based result.
    """

    def __init__(self, server_url: str, lang: str, timeout: float = 20.0):
        self._url = f"{server_url}/link-named-entities"
        self._lang = lang
        self._timeout = timeout

    def bulk_disambiguate(self, requests_: list[DisambiguationRequest]) -> list[str | None]:
        """
        @return: for each request, the slug of the topic the model linked it to, or None (abstained, not a topic,
        or the call failed)
        """
        if not requests_:
            return []
        payload = {"lang": self._lang, "mentions": [dataclasses.asdict(r) for r in requests_]}
        try:
            resp = requests.post(self._url, json=payload, timeout=self._timeout)
            resp.raise_for_status()
            results = resp.json()["results"]
            if not isinstance(results, list) or len(results) != len(requests_):
                raise ValueError(f"expected {len(requests_)} results")
        except (requests.RequestException, ValueError, KeyError, TypeError) as e:
            logger.warning("named entity disambiguation failed", error=str(e), num_mentions=len(requests_))
            return [None] * len(requests_)
        return [self._slug(r) for r in results]

    @staticmethod
    def _slug(result) -> str | None:
        entity = result.get("entity") if isinstance(result, dict) else None
        if isinstance(entity, str) and entity.startswith(TOPIC_PREFIX):
            return entity[len(TOPIC_PREFIX) :]
        return None
