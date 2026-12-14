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
