"""Tests of the topics loader: the pure mappings on synthetic Mongo documents, validate-only mode, and a full load of
synthetic documents into the text_model database inside a rolled-back transaction (skipped if it is unreachable)."""

import sqlite3

import pytest

from text_model.migration import topics as T


def problems_of(P):
    return dict(P.counts)


# ---------------------------------------------------------------------------------------------------------------
# Pure mappings
# ---------------------------------------------------------------------------------------------------------------


def person_doc(**overrides):
    doc = {
        "_id": "a1",
        "slug": "rabbi-x",
        "subclass": "person",
        "titles": [
            {"lang": "en", "text": "Rabbi X", "primary": True},
            {"lang": "he", "text": "רבי איקס", "primary": True},
            {"lang": "en", "text": "Rabi Iks", "transliteration": True},
            {"lang": "en", "text": "X", "disambiguation": "the elder", "fromTerm": True},
        ],
        "alt_ids": {"_temp_id": "P1", "_old_slug": "rabbi-xx", "rav_rabi": True},
        "properties": {
            "birthYear": {"value": 1040, "dataSource": "sefaria"},
            "deathYear": {"value": "1105", "dataSource": "sefaria"},
            "birthYearIsApprox": {"value": True, "dataSource": "person-collection"},
            "birthPlace": {"value": "Troyes", "dataSource": "sefaria"},
            "era": {"value": "RI", "dataSource": "sefaria"},
            "enBio": {"value": "A sage", "dataSource": "sefaria"},
            "enWikiLink": {"value": "https://en.wikipedia.org/wiki/X", "dataSource": "wikidata"},
            "heWikiLink": {"value": "https://he.wikipedia.org/wiki/X", "data_source": "wikidata"},
            "dedup_needed": {"value": "true", "dataSource": "sefaria"},
        },
        "description": {"en": "<b>Hi</b>", "he": None},
        "categoryDescription": {},
        "numSources": 3,
        "numSourceSheets": 1,
    }
    doc.update(overrides)
    return doc


def test_person_topic_mapping():
    P = T.Problems()
    m = T.map_topic(person_doc(), P)
    topic, person = m["topic"], m["person"]
    assert topic["subclass"] == "person"
    assert (topic["description_en"], topic["description_he"]) == ("<b>Hi</b>", None)
    assert (topic["category_description_en"], topic["category_description_he"]) == (None, None)
    assert "en_title" not in topic and "he_title" not in topic  # mirrors dropped (owner ruling 2026-11-26)
    assert person["birth_year"] == 1040
    assert person["death_year"] == 1105  # string cast
    assert person["birth_year_is_approx"] is True
    assert person["birth_place_key"] == "Troyes"
    assert person["era"] == "RI"
    assert person["bio_en"] == "A sage"
    assert person["property_sources"] == {
        "birthYear": "sefaria", "deathYear": "sefaria", "birthYearIsApprox": "person-collection",
        "birthPlace": "sefaria", "era": "sefaria", "enBio": "sefaria",
    }  # fmt: skip
    assert {(e["kind"], e["data_source_slug"]) for e in m["ext_links"]} == {
        ("en_wiki", "wikidata"),
        ("he_wiki", "wikidata"),
    }
    assert topic["external_links"] == {
        "en_wiki": {"url": "https://en.wikipedia.org/wiki/X", "data_source_slug": "wikidata"},
        "he_wiki": {"url": "https://he.wikipedia.org/wiki/X", "data_source_slug": "wikidata"},
    }
    assert topic["extra_properties"] == {"dedup_needed": {"value": "true", "dataSource": "sefaria"}}
    assert {a["scheme"]: a["value"] for a in m["alt_ids"]} == {
        "_temp_id": "P1",
        "_old_slug": "rabbi-xx",
        "rav_rabi": "true",
    }
    assert problems_of(P) == {"person_year_cast_from_string": 1, "property_data_source_spelling": 1}


def test_titles_flags_and_mirror():
    P = T.Problems()
    doc = {
        "slug": "t",
        "isAmbiguous": True,
        "titles": [
            {"lang": "en", "text": "Name", "primary": "true"},
            {"lang": "he", "text": "שם", "primary": True, "disambiguation": "d"},
            {"lang": "en", "text": "Nm", "transliteratoin": True},
            {"lang": "fr", "text": "bad"},
        ],
    }
    m = T.map_topic(doc, P)
    assert [t["is_primary"] for t in m["titles"]] == [True, True, False]
    assert all(not t["is_transliteration"] for t in m["titles"])
    raw = [t for t in doc["titles"] if isinstance(t, dict)]
    assert T.primary_title_with_disambiguation(raw, "en", True) == "Name [Ambiguous]"
    assert T.primary_title_with_disambiguation(raw, "he", True) == "שם (d)"
    assert problems_of(P) == {"title_flag_not_bool": 1, "title_misspelled_flag": 1, "title_invalid": 1}


def test_author_non_person_properties_go_to_extra():
    P = T.Problems()
    doc = {
        "slug": "g",
        "titles": [],
        "properties": {
            "era": {"value": "KG", "dataSource": "pc"},
            "source": "glossary",
            "enNliLink": {"value": "u", "dataSource": "sefaria"},
        },
    }
    m = T.map_topic(doc, P)
    assert m["person"] is None
    assert m["topic"]["extra_properties"] == {"era": {"value": "KG", "dataSource": "pc"}, "source": "glossary"}
    assert m["ext_links"] == [{"kind": "en_nli", "url": "u", "data_source_slug": "sefaria"}]
    assert not P.counts


def test_person_year_not_integer_goes_to_extra():
    P = T.Problems()
    m = T.map_topic(person_doc(properties={"birthYear": {"value": "c. 1040", "dataSource": "x"}}), P)
    assert m["person"]["birth_year"] is None
    assert m["topic"]["extra_properties"] == {"birthYear": {"value": "c. 1040", "dataSource": "x"}}
    assert problems_of(P) == {"person_year_not_integer": 1}


def test_closed_set_unknown_fields_and_types():
    P = T.Problems()
    doc = {
        "slug": "u", "titles": [{"lang": "en", "text": "U", "primary": True, "weird": 1}], "newKey": {"a": 1},
        "subclass": "robot", "shouldDisplay": "yes", "image": {"image_uri": "x", "image_caption": {"en": "e", "he": "h"}, "extra": 1},
        "properties": {"mysteryProp": {"value": 1, "dataSource": "s", "other": 2}}, "alt_ids": {"new-scheme": "v"},
        "description": {"en": "x", "fr": "y"}, "displayOrder": "5",
    }  # fmt: skip
    m = T.map_topic(doc, P)
    assert m["topic"]["subclass"] is None and m["person"] is None
    assert m["topic"]["is_displayed"] is None
    assert m["topic"]["extra_properties"]["_unknown_fields"] == {"newKey": {"a": 1}}
    assert m["topic"]["extra_properties"]["mysteryProp"] == {"value": 1, "dataSource": "s"}
    c = P.counts
    assert (
        c["unknown_field"] == 6
    )  # newKey, titles[].weird, image.extra, properties.mysteryProp, ...mysteryProp.other, description.fr
    assert c["unknown_subclass"] == 1
    assert c["unexpected_type"] == 2  # shouldDisplay, displayOrder
    assert c["unknown_alt_id_scheme"] == 1


def test_empty_slug_is_skipped_and_long_slug_loads():
    # owner ruling 2026-11-26: the slug column is text; an empty slug is skipped and flagged
    P = T.Problems()
    assert T.map_topic({"_id": 1, "titles": []}, P) is None
    assert T.map_topic({"_id": 2, "slug": "  ", "titles": []}, P) is None
    assert T.map_topic({"slug": "x" * 300, "titles": []}, P)["slug"] == "x" * 300
    assert problems_of(P) == {"empty_slug": 2, "long_slug": 1}


def test_link_type_mapping_inverse_scope_and_strings():
    P = T.Problems()
    doc = {
        "slug": "child-of", "inverseSlug": "parent-of", "displayName": {"en": "Parent", "he": "הורה"},
        "inverseDisplayName": {"en": "Child", "he": "ילדים"}, "pluralDisplayName": {"en": "Parents", "he": "הורים"},
        "shouldDisplay": True, "inverseShouldDisplay": False, "groupRelated": True,
        "alt_ids": {"bfo": "1"}, "inverse_alt_ids": {"bfo": "2"}, "validFrom": ["people"], "validTo": ["people", "x"],
        "fromTopic": ["stray"],
    }  # fmt: skip
    row, scope = T.map_link_type(doc, P)
    assert (row["slug"], row["inverse_slug"]) == ("child-of", "parent-of")
    assert (row["display_name_en"], row["inverse_display_name_he"], row["plural_display_name_en"]) == (
        "Parent",
        "ילדים",
        "Parents",
    )
    assert (
        row["is_displayed"],
        row["is_inverse_displayed"],
        row["is_group_related"],
        row["is_inverse_group_related"],
    ) == (True, False, True, None)
    assert row["alt_ids"] == {"alt_ids": {"bfo": "1"}, "inverse_alt_ids": {"bfo": "2"}}
    assert sorted(scope) == [("from", "people"), ("to", "people"), ("to", "x")]
    assert problems_of(P) == {"unknown_field": 1}
    ds = T.map_data_source({"slug": "s", "displayName": "Plain"}, P)
    assert (ds["display_name_en"], ds["display_name_he"]) == ("Plain", None)
    assert P.counts["display_name_is_string"] == 1


def make_idmap():
    m = T.TopicIdMap()
    m.slug_to_id.update({"authors": 1, "rabbi-x": 2, "laws": 3, "a": 4, "b": 5})
    m.add_old_slug("law", "laws")
    m.add_old_slug("dup", "a")
    m.add_old_slug("dup", "b")
    return m


def test_topic_link_displays_under_and_dangling_slugs():
    P, idmap = T.Problems(), make_idmap()
    types, sources = {"displays-under": 7}, {"sefaria": 9}
    ok = T.map_topic_link(
        {
            "_id": 1,
            "fromTopic": "rabbi-x",
            "toTopic": "authors",
            "linkType": "displays-under",
            "dataSource": "sefaria",
            "generatedBy": "g",
            "order": {"toTfidf": 1.5},
        },
        idmap,
        types,
        sources,
        P,
    )
    assert ok == {
        "from_topic_id": 2, "to_topic_id": 1, "topic_link_type_id": 7, "topic_data_source_id": 9, "generated_by": "g",
        "is_judgement_call": None, "ranking_scores": {"toTfidf": 1.5},
    }  # fmt: skip
    assert not P.counts
    via_old = T.map_topic_link(
        {"_id": 2, "fromTopic": "law", "toTopic": "authors", "linkType": "displays-under", "dataSource": "sefaria"},
        idmap,
        types,
        sources,
        P,
    )
    assert via_old["from_topic_id"] == 3
    ambiguous = T.map_topic_link(
        {
            "_id": 3,
            "fromTopic": "dup",
            "toTopic": "nowhere",
            "linkType": "displays-under",
            "dataSource": "nope",
            "extra": 1,
        },
        idmap,
        types,
        sources,
        P,
    )
    assert (ambiguous["from_topic_id"], ambiguous["to_topic_id"], ambiguous["topic_data_source_id"]) == (
        None,
        None,
        None,
    )
    assert (
        T.map_topic_link(
            {"_id": 4, "fromTopic": "a", "toTopic": "b", "linkType": "mystery", "dataSource": "sefaria"},
            idmap,
            types,
            sources,
            P,
        )
        is None
    )
    assert problems_of(P) == {
        "topic_link_from_topic_via_old_slug": 1, "topic_link_from_topic_ambiguous_old_slug": 1,
        "topic_link_to_topic_missing": 1, "topic_link_unknown_data_source": 1, "unknown_field": 1,
        "topic_link_unknown_link_type": 1,
    }  # fmt: skip


def test_topic_id_map_resolve():
    m = make_idmap()
    assert m.resolve("rabbi-x") == (2, "direct")
    assert m.resolve("law") == (3, "old_slug")
    assert m.resolve("dup") == (None, "ambiguous_old_slug")
    assert m.resolve("zzz") == (None, "missing")


# ---------------------------------------------------------------------------------------------------------------
# Fake Mongo
# ---------------------------------------------------------------------------------------------------------------


class _Cursor(list):
    def sort(self, *args):
        return _Cursor(sorted(self, key=lambda d: str(d.get("_id"))))


def _matches(doc, query):
    for key, cond in (query or {}).items():
        value = doc
        for part in key.split("."):
            value = value.get(part) if isinstance(value, dict) else None
        if isinstance(cond, dict) and "$ne" in cond:
            if value == cond["$ne"]:
                return False
        elif isinstance(cond, dict) and "$exists" in cond:
            if (value is not None) != cond["$exists"]:
                return False
        elif value != cond:
            return False
    return True


class FakeCollection:
    def __init__(self, docs):
        self.docs = docs

    def find(self, query=None, projection=None):
        return _Cursor(d for d in self.docs if _matches(d, query))

    def count_documents(self, query):
        return len(list(self.find(query)))

    def aggregate(self, pipeline, **kwargs):
        seen = {(d["toTopic"], d.get("is_sheet")) for d in self.docs if d.get("class") == "refTopic"}
        return [{"_id": {"t": t, "s": s}} for t, s in seen]


class FakeMongo:
    def __init__(self, topics, links, link_types, sources):
        self.topics = FakeCollection(topics)
        self.topic_links = FakeCollection(links)
        self.topic_link_types = FakeCollection(link_types)
        self.topic_data_sources = FakeCollection(sources)


def synthetic_mongo():
    topics = [
        person_doc(_id="1", slug="zz-test-rabbi"),
        {"_id": "2", "slug": "zz-test-authors", "titles": [{"lang": "en", "text": "Authors", "primary": True}]},
        {
            "_id": "3",
            "slug": "zz-test-laws",
            "titles": [{"lang": "en", "text": "Laws", "primary": True}],
            "alt_ids": {"_old_slug": "zz-test-law"},
        },
        {"_id": "4", "slug": "zz-test-laws", "titles": [], "weird": 1},  # duplicate slug
        {
            "_id": "5",
            "slug": "zz-test-author",
            "subclass": "author",
            "titles": [{"lang": "en", "text": "Au", "primary": True}],
        },
    ]
    types = [
        {
            "_id": "1",
            "slug": "zz-displays-under",
            "inverseSlug": "zz-has-displayed-under",
            "displayName": {"en": "A", "he": "B"},
            "inverseDisplayName": {"en": "C", "he": "D"},
            "validTo": ["zz-test-authors", "zz-test-missing"],
        },
    ]
    sources = [{"_id": "1", "slug": "zz-sefaria", "displayName": {"en": "Sefaria", "he": "ספריא"}}]
    links = [
        {
            "_id": "1",
            "class": "intraTopic",
            "fromTopic": "zz-test-author",
            "toTopic": "zz-test-authors",
            "linkType": "zz-displays-under",
            "dataSource": "zz-sefaria",
            "order": {"toTfidf": 2.0},
        },
        {
            "_id": "2",
            "class": "intraTopic",
            "fromTopic": "zz-test-law",
            "toTopic": "zz-test-gone",
            "linkType": "zz-displays-under",
            "dataSource": "zz-sefaria",
        },
        {"_id": "3", "class": "mystery", "fromTopic": "a", "toTopic": "b"},
        {"_id": "4", "class": "refTopic", "toTopic": "zz-test-rabbi", "is_sheet": False},
        {"_id": "5", "class": "refTopic", "toTopic": "zz-test-laws", "is_sheet": True},
    ]
    return FakeMongo(topics, links, types, sources)


def test_validate_only_runs_without_a_database():
    R = T.load_topics_domain(synthetic_mongo(), None, validate_only=True, log=lambda *_: None)
    assert R.validate_only
    assert R.mapped_counts["django_topics_topic"] == 4
    assert R.mapped_counts["topic_link"] == 2
    c = R.problems.counts
    assert c["duplicate_slug"] == 1 and c["unknown_link_class"] == 1 and c["scope_topic_missing"] == 1
    assert c["topic_link_from_topic_via_old_slug"] == 1 and c["topic_link_to_topic_missing"] == 1
    assert "# Topics loader" in T.render_report(R)


# ---------------------------------------------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------------------------------------------


@pytest.fixture
def pg(text_model_connection, applied_migrations):
    cur = text_model_connection.cursor()
    cur.execute("SET CONSTRAINTS ALL IMMEDIATE")
    yield text_model_connection
    text_model_connection.rollback()


def test_load_into_postgres_is_idempotent_and_additive(pg):
    cur = pg.cursor()
    cur.execute("INSERT INTO django_topics_topicpool (name) VALUES ('zz-admin-pool') ON CONFLICT DO NOTHING")
    cur.execute("SELECT count(*) FROM django_topics_topicpool")
    pools_before = cur.fetchone()[0]
    mongo = synthetic_mongo()
    first = T.load_topics_domain(mongo, pg, log=lambda *_: None)
    cur.execute("SELECT topic_id FROM django_topics_topic WHERE slug LIKE 'zz-test-%' ORDER BY slug")
    ids_first = cur.fetchall()
    second = T.load_topics_domain(mongo, pg, log=lambda *_: None)
    cur.execute("SELECT topic_id FROM django_topics_topic WHERE slug LIKE 'zz-test-%' ORDER BY slug")
    assert cur.fetchall() == ids_first  # same rows, same ids
    assert len(ids_first) == 4
    assert first.pg_counts["topic_link"] == second.pg_counts["topic_link"] == 2
    cur.execute(
        "SELECT count(*) FROM person_topic p JOIN django_topics_topic t USING (topic_id) WHERE t.slug LIKE 'zz-test-%'"
    )
    assert cur.fetchone()[0] == 2  # person and author
    cur.execute(
        "SELECT count(*) FROM topic_title t JOIN django_topics_topic d USING (topic_id) WHERE d.slug = 'zz-test-rabbi'"
    )
    assert cur.fetchone()[0] == 4
    cur.execute("SELECT to_topic_id IS NULL, from_topic_id IS NOT NULL FROM topic_link WHERE to_topic_id IS NULL")
    assert cur.fetchall() == [(True, True)]  # via old slug on the from side, missing to side
    cur.execute("SELECT scope FROM topic_link_type WHERE scope IS NOT NULL AND slug LIKE 'zz-%'")
    assert len(cur.fetchall()) == 1
    cur.execute("SELECT count(*) FROM text_model_migration.problem WHERE domain = 'topics' AND code = 'duplicate_slug'")
    assert cur.fetchone()[0] == 1
    # pools: the admin-made pool is untouched, the derived pools exist
    cur.execute("SELECT count(*) FROM django_topics_topicpool")
    assert cur.fetchone()[0] >= pools_before
    cur.execute("SELECT count(*) FROM django_topics_topicpool WHERE name = 'zz-admin-pool'")
    assert cur.fetchone()[0] == 1


def test_local_sqlite_step_is_additive_and_flags_unknown_slugs(pg):
    local = sqlite3.connect(":memory:")
    local.executescript(
        """
        CREATE TABLE django_topics_topicpool (id integer primary key, name text);
        CREATE TABLE django_topics_topic_pools (id integer primary key, topic_id text, topicpool_id integer);
        CREATE TABLE django_topics_topicoftheday (id integer primary key, topic_id text, start_date text, lang text);
        CREATE TABLE django_topics_seasonaltopic (id integer primary key, topic_id text, secondary_topic_id text, start_date text,
            display_start_date_israel text, display_end_date_israel text, display_start_date_diaspora text,
            display_end_date_diaspora text, display_date_prefix text, display_date_suffix text, lang text);
        INSERT INTO django_topics_topicpool VALUES (1, 'torah_tab');
        INSERT INTO django_topics_topic_pools VALUES (1, 'zz-test-rabbi', 1), (2, 'zz-test-nope', 1);
        INSERT INTO django_topics_topicoftheday VALUES (1, 'zz-test-laws', '2030-01-01', 'en');
        INSERT INTO django_topics_seasonaltopic VALUES (1, 'zz-test-laws', 'zz-test-rabbi', '2030-02-01', NULL, NULL, NULL, NULL, 'Pre', NULL, 'he');
        """
    )
    R = T.load_topics_domain(synthetic_mongo(), pg, local=local, derive_pools=False, log=lambda *_: None)
    assert R.problems.counts["local_topic_missing"] == 1
    cur = pg.cursor()
    cur.execute("SELECT count(*) FROM django_topics_topicoftheday WHERE start_date = '2030-01-01'")
    assert cur.fetchone()[0] == 1
    cur.execute(
        "SELECT count(*) FROM django_topics_seasonaltopic WHERE start_date = '2030-02-01' AND secondary_topic_id IS NOT NULL"
    )
    assert cur.fetchone()[0] == 1
    cur.execute(
        "SELECT count(*) FROM django_topics_topic_pools m JOIN django_topics_topicpool p ON p.id = m.topicpool_id WHERE p.name = 'torah_tab'"
    )
    assert cur.fetchone()[0] == 1
