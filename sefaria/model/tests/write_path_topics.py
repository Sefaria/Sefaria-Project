"""
Fixture support for the topic write-path characterization tests (``wp_topics_test.py``,
``sefaria/helper/tests/wp_topic_helpers_test.py``).

Naming convention: every fixture topic, topic link type and topic data source has a slug that starts with
``wpchar-<run tag>-`` (the run tag of ``write_path_support``), so a leaked record can always be found and removed
(``write_path_backends.purge_postgres_prefix()`` on Postgres). Links only ever *point at* real topics, link types,
data sources and texts; the links themselves belong to a fixture topic and go with it.

The Django side (``django_topics``: the slug mirror and the pools) lives in the default database, which pytest-django
wraps in a per-test transaction, so the tests are marked ``django_db`` and nothing is left there.

This module is not collected by pytest.
"""

import itertools

import pytest

from django_topics.models import PoolType, TopicPool
from django_topics.models import Topic as DjangoTopic
from sefaria.model.tests import write_path_backends as backends
from sefaria.model.tests.write_path_support import BACKEND, MONGO_GUARD, RUN_TAG, TitleRegistry
from sefaria.model.topic import (
    IntraTopicLink,
    RefTopicLink,
    RefTopicLinkSet,
    Topic,
    TopicDataSource,
    TopicLinkType,
)
from sefaria.system.database import db as mongo_db

RUN_PREFIX = f"{backends.TOPIC_PREFIX}{RUN_TAG}-"
_counter = itertools.count()


def new_slug(name):
    """A fresh fixture slug (already in normal form: lower case, letters, digits and dashes)."""
    return f"{RUN_PREFIX}{next(_counter)}-{name}"


def _real_get_pools(self):
    """`Topic.get_pools` as the application has it (sefaria/conftest.py replaces it with a fixed table)."""
    slug = getattr(self, "slug", None)
    return list(DjangoTopic.objects.get_pools_by_topic_slug(str(slug))) if slug is not None else []


def django_pools(slug):
    """The pool names of a topic in the django_topics mirror (the default database)."""
    return sorted(DjangoTopic.objects.get(slug=slug).pools.values_list("name", flat=True))


def stored_pools(slug):
    """On Postgres: the pool names of the topic in the text model's own pool table; None on MongoDB."""
    if BACKEND != "postgres":
        return None
    conn = backends._conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT tp.name FROM django_topics_topic t JOIN django_topics_topic_pools p USING (topic_id) "
                "JOIN django_topics_topicpool tp ON tp.id = p.topicpool_id WHERE t.slug = %s ORDER BY 1",
                (slug,),
            )
            return [r[0] for r in cur.fetchall()]
    finally:
        conn.close()


class TopicRegistry:
    """Makes fixture topics, links, link types and data sources, and removes everything of this run on teardown,
    also when the test failed half-way. Works and their text come from the `TitleRegistry` it holds."""

    def __init__(self):
        self.titles = TitleRegistry()

    # ---- builders -------------------------------------------------------------------------------------------------

    def topic(self, name, cls=Topic, **attrs):
        slug = new_slug(name)
        d = {"slug": slug, "titles": [{"text": f"WPChar {name} {slug}", "lang": "en", "primary": True}]}
        d.update(attrs)
        return cls(d).save()

    def intra(self, from_topic, to_topic, link_type="is-a", data_source="sefaria", **attrs):
        d = {"fromTopic": _slug(from_topic), "toTopic": _slug(to_topic), "linkType": link_type}
        d["dataSource"] = data_source
        d.update(attrs)
        return IntraTopicLink(d).save()

    def ref_link(self, topic, tref, link_type="about", data_source="sefaria", **attrs):
        d = {"toTopic": _slug(topic), "ref": tref, "linkType": link_type, "dataSource": data_source}
        d.update(attrs)
        link = RefTopicLink(d)
        link.save()  # (returns nothing, unlike the other records' save)
        return link

    def link_type(self, name, inverse=None, **attrs):
        slug = new_slug(name)
        d = {
            "slug": slug,
            "inverseSlug": new_slug(inverse) if inverse else slug,
            "displayName": {"en": f"WPChar {name}", "he": "בדיקה"},
            "inverseDisplayName": {"en": f"WPChar inverse {name}", "he": "בדיקה הפוכה"},
        }
        d.update(attrs)
        return TopicLinkType(d).save()

    def data_source(self, name, **attrs):
        d = {"slug": new_slug(name), "displayName": {"en": f"WPChar {name}", "he": "מקור"}}
        d.update(attrs)
        return TopicDataSource(d).save()

    # ---- checks and cleanup ---------------------------------------------------------------------------------------

    def derived_differences(self):
        """On Postgres: the fixture topics whose stored counters or link pools differ from their derivation
        (complete-model.md Decided 62: derived data is stored, and checked against its derivation)."""
        if BACKEND != "postgres":
            return []
        from text_model.repository import write_topics

        conn = backends._conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT topic_id FROM django_topics_topic WHERE left(slug, %s) = %s", (len(RUN_PREFIX), RUN_PREFIX)
                )
                ids = [r[0] for r in cur.fetchall()]
            return write_topics.check_topic_stats(conn, ids) + write_topics.check_link_pools(conn, ids)
        finally:
            conn.close()

    def purge(self):
        if BACKEND == "postgres":
            backends.purge_topic_rows(RUN_PREFIX)
        else:
            pattern = {"$regex": f"^{RUN_PREFIX}"}
            mongo_db.topic_links.delete_many({"$or": [{"toTopic": pattern}, {"fromTopic": pattern}]})
            mongo_db.topics.delete_many({"slug": pattern})
            mongo_db.topic_link_types.delete_many({"slug": pattern})
            mongo_db.topic_data_sources.delete_many({"slug": pattern})
        self.titles.purge()  # after the topics: the links into the fixture works are gone
        if BACKEND == "postgres":
            for docs in MONGO_GUARD.stores.values():
                docs.clear()


def _slug(topic_or_slug):
    return topic_or_slug if isinstance(topic_or_slug, str) else topic_or_slug.slug


def topic_sources(topic):
    """(ref, linkType, dataSource) of the topic's ref-topic links, sorted."""
    return sorted((link.ref, link.linkType, link.dataSource) for link in RefTopicLinkSet({"toTopic": _slug(topic)}))


@pytest.fixture(name="topics")
def topics_fixture(db, monkeypatch):  # noqa: ARG001 -- `db`: pytest-django's fixture (the test's transaction)
    """The fixture `topics` (a test module imports `topics_fixture` to have it): a `TopicRegistry` with the pools `Topic.update_after_link_change` needs and the application's `get_pools`.
    The tests that use it are marked `django_db`: the django_topics mirror is written in the test's transaction."""
    TopicPool.objects.get_or_create(name=PoolType.LIBRARY.value)
    TopicPool.objects.get_or_create(name=PoolType.SHEETS.value)
    monkeypatch.setattr(Topic, "get_pools", _real_get_pools)
    DjangoTopic.objects.build_slug_to_pools_cache(rebuild=True)
    reg = TopicRegistry()
    yield reg
    try:
        differences = reg.derived_differences()
    finally:
        reg.purge()
    assert differences == [], f"derived topic data differs from its derivation: {differences}"
