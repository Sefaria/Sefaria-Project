"""
Pages link /data.<last_cached>.js, cached for a year. When any process rebuilds the TOC, every
process must start linking the new bundle, or browsers keep a TOC without newly added books -- but
only ever a newer one, and never something that isn't a timestamp.
"""

from unittest.mock import Mock

import pytest
from django.test import RequestFactory

from sefaria.model import library
from sefaria.system import middleware


def _request_with_shared_last_cached(monkeypatch, shared_value):
    monkeypatch.setattr(middleware, "get_shared_cache_elem", lambda key: shared_value if key == "last_cached" else None)
    middleware.SharedCacheMiddleware(lambda r: None).process_request(RequestFactory().get("/"))


def test_a_newer_shared_last_cached_is_adopted(monkeypatch):
    monkeypatch.setattr(library, "last_cached", 1000.0)

    _request_with_shared_last_cached(monkeypatch, 2000.0)

    assert library.get_last_cached_time() == 2000.0


def test_an_older_shared_last_cached_is_ignored(monkeypatch):
    monkeypatch.setattr(library, "last_cached", 2000.0)

    _request_with_shared_last_cached(monkeypatch, 1000.0)

    assert library.get_last_cached_time() == 2000.0


@pytest.mark.parametrize("bad_value", [Mock(), "2000", True])
def test_a_shared_last_cached_that_is_not_a_timestamp_is_ignored(monkeypatch, bad_value):
    monkeypatch.setattr(library, "last_cached", 1000.0)

    _request_with_shared_last_cached(monkeypatch, bad_value)

    assert library.get_last_cached_time() == 1000.0
