"""The storage switch (text_model.backend)."""

import pytest
from django.core.exceptions import ImproperlyConfigured

from text_model.backend import uses_postgres


def test_default_is_mongo(settings):
    settings.TEXT_STORAGE_BACKEND = "mongo"
    settings.TEXT_STORAGE_POSTGRES_DOMAINS = ("index",)
    assert not uses_postgres("index")


def test_postgres_only_for_implemented_domains(settings):
    settings.TEXT_STORAGE_BACKEND = "postgres"
    settings.TEXT_STORAGE_POSTGRES_DOMAINS = ("index",)
    assert uses_postgres("index")
    assert not uses_postgres("links")


def test_rejects_unknown_values(settings):
    settings.TEXT_STORAGE_BACKEND = "postgres"
    settings.TEXT_STORAGE_POSTGRES_DOMAINS = ()
    with pytest.raises(ValueError):
        uses_postgres("texts")
    settings.TEXT_STORAGE_POSTGRES_DOMAINS = ("nope",)
    with pytest.raises(ImproperlyConfigured):
        uses_postgres("index")
    settings.TEXT_STORAGE_BACKEND = "sqlite"
    with pytest.raises(ImproperlyConfigured):
        uses_postgres("index")


def _on(settings, backend):
    settings.TEXT_STORAGE_BACKEND = backend
    settings.TEXT_STORAGE_POSTGRES_DOMAINS = ("index", "version", "text", "links")
    settings.SHOW_UNRELEASED_CONTENT = False


def test_unreleased_filter_is_for_mongo_only(settings):
    """Postgres stores no `unreleased`, and its face pins titles from the plain query: no filter is added there."""
    from sefaria.model import Category, History, Index, Link, Version

    for cls in (Category, History, Index, Link, Version):
        _on(settings, "mongo")
        assert cls.visible_query({"a": 1}) == {"$and": [{"a": 1}, {"unreleased": {"$ne": True}}]}
        _on(settings, "postgres")
        assert cls.visible_query({"a": 1}) == {"a": 1}


def test_unreleased_record_is_refused_on_postgres(settings):
    from sefaria.model import Category
    from sefaria.system.exceptions import InputError

    _on(settings, "postgres")
    with pytest.raises(InputError, match="can not be stored in Postgres"):
        Category({"path": ["Zzz"], "unreleased": True})._apply_release_rules(True)
    public = Category({"path": ["Zzz"], "unreleased": False})
    public._apply_release_rules(True)
    assert not hasattr(public, "unreleased")
