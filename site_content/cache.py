"""Content version counter in the Django default cache.

Read endpoints key their cached bodies on this number; every content write bumps it, so a
write is visible as soon as the transaction commits instead of when a TTL runs out.
"""

import logging
import time

from django.core.cache import caches
from django.db import transaction

logger = logging.getLogger(__name__)

CONTENT_VERSION_KEY = "site_content:content_version"


def _cache():
    return caches["default"]


def _seed_value():
    # Milliseconds since the epoch: if the key is evicted, the new counter starts above any
    # value it held before, so stale cached bodies are never reused.
    return int(time.time() * 1000)


def get_content_version():
    """Return the current content version. Cache errors propagate to the caller."""
    cache = _cache()
    version = cache.get(CONTENT_VERSION_KEY)
    if version is None:
        cache.add(CONTENT_VERSION_KEY, _seed_value(), timeout=None)
        version = cache.get(CONTENT_VERSION_KEY)
    return int(version) if version is not None else _seed_value()


def bump_content_version():
    """Increment the content version and return it. Logs and returns None if the cache fails."""
    cache = _cache()
    try:
        try:
            return int(cache.incr(CONTENT_VERSION_KEY))
        except ValueError:
            cache.add(CONTENT_VERSION_KEY, _seed_value(), timeout=None)
            return int(cache.incr(CONTENT_VERSION_KEY))
    except Exception:
        logger.exception("site_content_error: could not bump content version")
        return None


def bump_content_version_on_commit():
    """Bump once the current transaction commits (immediately when there is none)."""
    transaction.on_commit(bump_content_version)
