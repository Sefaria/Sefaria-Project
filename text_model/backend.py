"""Which store serves the text model: the switch the model classes read while the domains move to Postgres one by one.

Two settings (sefaria/settings.py):

* `TEXT_STORAGE_BACKEND`: "mongo" (default) or "postgres"; the environment variable of the same name sets it.
* `TEXT_STORAGE_POSTGRES_DOMAINS`: the domains whose Postgres implementation exists (one of `DOMAINS` each).

`uses_postgres(domain)` is true only when the backend is "postgres" and the domain is implemented: that domain then
reads and writes Postgres only and never touches Mongo. Every other domain keeps using Mongo.
"""

import contextlib
import functools

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

BACKENDS = ("mongo", "postgres")
DOMAINS = ("index", "version", "text", "availability", "links", "topics", "lexicon")


def storage_backend() -> str:
    backend = getattr(settings, "TEXT_STORAGE_BACKEND", "mongo")
    if backend not in BACKENDS:
        msg = f"TEXT_STORAGE_BACKEND must be one of {BACKENDS}, got {backend!r}"
        raise ImproperlyConfigured(msg)
    return backend


def postgres_domains() -> frozenset:
    domains = frozenset(getattr(settings, "TEXT_STORAGE_POSTGRES_DOMAINS", ()))
    unknown = domains - set(DOMAINS)
    if unknown:
        msg = f"TEXT_STORAGE_POSTGRES_DOMAINS has unknown domains {sorted(unknown)}; known: {DOMAINS}"
        raise ImproperlyConfigured(msg)
    return domains


def uses_postgres(domain: str) -> bool:
    """True when `domain` is served by Postgres only (backend "postgres" and the domain implemented there)."""
    if domain not in DOMAINS:
        msg = f"unknown text model domain {domain!r}; known: {DOMAINS}"
        raise ValueError(msg)
    return storage_backend() == "postgres" and domain in postgres_domains()


def shared_ref_lookups():
    """A context for a read request that asks the same of the text model several times: on Postgres, what a ref
    resolves to, the resources found through it, a work's version rows, the versions with text at a ref and a work's
    stored availability are read once (text_model.repository.addresses.shared_lookups). Nothing on MongoDB."""
    if storage_backend() != "postgres":
        return contextlib.nullcontext()
    from text_model.repository.addresses import shared_lookups

    return shared_lookups()


def shares_lookups(view):
    """Decorator of a view: a GET runs inside `shared_ref_lookups`; other methods, which may write, do not."""

    @functools.wraps(view)
    def wrapper(request, *args, **kwargs):
        if request.method != "GET":
            return view(request, *args, **kwargs)
        with shared_ref_lookups():
            return view(request, *args, **kwargs)

    return wrapper
