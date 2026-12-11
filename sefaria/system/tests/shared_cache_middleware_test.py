"""
Pages link /data.<last_cached>.js, cached for a year. When any process rebuilds the TOC, every
process must start linking the new bundle, or browsers keep a TOC without newly added books.
"""

from django.test import RequestFactory

from sefaria.model import library
from sefaria.system import middleware


def test_each_request_adopts_the_shared_last_cached_time(monkeypatch):
    monkeypatch.setattr(library, "last_cached", 1000.0)
    monkeypatch.setattr(middleware, "get_shared_cache_elem", lambda key: 2000.0 if key == "last_cached" else None)

    middleware.SharedCacheMiddleware(lambda r: None).process_request(RequestFactory().get("/"))

    assert library.get_last_cached_time() == 2000.0
