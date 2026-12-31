"""
Write-path characterization: topics, intra-topic links, ref-topic links, topic link types and topic data sources,
through the model classes of sefaria/model/topic.py (create / update / delete, the slug and merge cascades, the derived
counters and pools, validation and the duplicate rules).

Observed through the model classes only. Records are synthetic: fixture topics, link types and data sources have a
``wpchar-<run>-`` slug, texts are ``WPChar`` works (see write_path_support / write_path_topics); real topics, link
types, data sources and texts are only ever *pointed at*.
"""

import pytest

import sefaria.model as model
import sefaria.tracker as tracker
from django_topics.models import Topic as DjangoTopic
from sefaria.model.tests.write_path_support import BACKEND, TEST_UID, make_simple_index, vtitle
from sefaria.model.tests.write_path_topics import (
    RUN_PREFIX,
    django_pools,
    new_slug,
    stored_pools,
    topic_sources,
    topics_fixture,  # noqa: F401 -- the fixture `topics`
)
from sefaria.model.topic import (
    AuthorTopic,
    IntraTopicLink,
    IntraTopicLinkSet,
    PersonTopic,
    RefTopicLink,
    RefTopicLinkSet,
    Topic,
    TopicDataSource,
    TopicLinkType,
)
from sefaria.system.exceptions import DuplicateRecordError, InputError, SluggedMongoRecordMissingError

pytestmark = pytest.mark.django_db

VT = vtitle("Topics En")
IMAGE = "https://storage.googleapis.com/img.sefaria.org/topics/wpchar.jpg"
SHEET = "Sheet 1999999999"


@pytest.fixture
def book(topics):
    """A depth-2 book with en text in chapters 1-2 (three segments each); chapter 3 on has no text."""
    title, he = topics.titles.new("Topics")
    make_simple_index(title, he)
    tracker.modify_text(
        TEST_UID,
        model.Ref(f"{title} 1"),
        VT,
        "en",
        ["Moses spoke to Aaron", "The <b>bold Moses</b> walked", "third"],
        direction="ltr",
    )
    tracker.modify_text(TEST_UID, model.Ref(f"{title} 2"), VT, "en", ["a", "b", "c"], direction="ltr")
    return title


def _counts(topic):
    t = Topic.init(topic if isinstance(topic, str) else topic.slug)
    return getattr(t, "numSources", None), getattr(t, "numSourceSheets", None)


def _intra(slug):
    """(fromTopic, toTopic, linkType) of the intra-topic links at the topic, sorted."""
    links = IntraTopicLinkSet({"$or": [{"fromTopic": slug}, {"toTopic": slug}]})
    return sorted((link.fromTopic, link.toTopic, link.linkType) for link in links)


def _ref_slugs(tref, **kwargs):
    return sorted(link.toTopic for link in model.Ref(tref).topiclinkset(**kwargs))


# ---------------------------------------------------------------------------------------------
# Topics
# ---------------------------------------------------------------------------------------------


class TestTopicCreate:
    def test_create_and_load(self, topics):
        slug = new_slug("create")
        titles = [
            {"text": "  WPChar Create  ", "lang": "en", "primary": True},
            {"text": "יצירה", "lang": "he", "primary": True},
            {"text": "WPChar Alt", "lang": "en"},
        ]
        t = Topic({"slug": slug, "titles": titles}).save()
        assert t.slug == slug
        loaded = Topic.init(slug)
        assert type(loaded) is Topic
        assert loaded._id == t._id
        # titles are stripped; order and flags kept
        assert loaded.titles == [
            {"text": "WPChar Create", "lang": "en", "primary": True},
            {"text": "יצירה", "lang": "he", "primary": True},
            {"text": "WPChar Alt", "lang": "en"},
        ]
        assert (loaded.get_primary_title("en"), loaded.get_primary_title("he")) == ("WPChar Create", "יצירה")
        assert loaded.get_titles("en") == ["WPChar Create", "WPChar Alt"]
        # _sanitize leaves both description dicts on every saved topic
        assert loaded.description == {}
        assert loaded.categoryDescription == {}
        # the django_topics mirror of the slug and the primary titles
        mirror = DjangoTopic.objects.get(slug=slug)
        assert (mirror.en_title, mirror.he_title) == ("WPChar Create", "יצירה")
        assert loaded.total_sources == 0
        if BACKEND == "postgres":
            # EXPECTED DIFFERENCE: the counters are derived (TOPIC_STAT): every topic reads both, 0 without links
            assert (loaded.numSources, loaded.numSourceSheets) == (0, 0)
        else:
            assert not hasattr(loaded, "numSources")
            assert not hasattr(loaded, "numSourceSheets")

    def test_slug_is_normalized_and_made_unique(self, topics):
        base = new_slug("norm")
        titles = [{"text": "WPChar Norm", "lang": "en", "primary": True}]
        first = Topic({"slug": base + " Extra/Part!", "titles": titles}).save()
        assert first.slug == base + "-extra-part"
        second = Topic({"slug": base + "-extra-part", "titles": titles}).save()
        third = Topic({"slug": base + "-extra-part", "titles": titles}).save()
        assert (second.slug, third.slug) == (base + "-extra-part1", base + "-extra-part2")
        assert Topic.init(base + "-extra-part")._id == first._id
        # saving the first again keeps its slug (its own record is not a duplicate of itself)
        first.save()
        assert first.slug == base + "-extra-part"

    def test_subclasses(self, topics):
        plain = topics.topic("plain")
        person = topics.topic("person", cls=PersonTopic)
        author = topics.topic("author", cls=AuthorTopic)
        assert (person.subclass, author.subclass) == ("person", "author")
        assert type(Topic.init(person.slug)) is PersonTopic
        assert type(Topic.init(author.slug)) is AuthorTopic
        # a subclass loads only its own kind (and its subclasses)
        assert PersonTopic.init(plain.slug) is None
        assert type(PersonTopic.init(author.slug)) is AuthorTopic
        assert AuthorTopic.init(person.slug) is None
        bad = new_slug("badsubclass")
        with pytest.raises(AssertionError):
            Topic({"slug": bad, "titles": [{"text": "x", "lang": "en", "primary": True}], "subclass": "nope"}).save()
        assert Topic.init(bad) is None

    def test_displaying_under_authors_makes_an_author(self, topics):
        t = topics.topic("becomesauthor")
        topics.intra(t, "authors", "displays-under")
        assert type(Topic.init(t.slug)) is Topic
        t.save()  # _normalize sets the subclass from the link
        assert t.subclass == "author"
        assert type(Topic.init(t.slug)) is AuthorTopic

    def test_person_properties_and_alt_ids_round_trip(self, topics):
        props = {
            "birthYear": {"value": 1040, "dataSource": "wikidata"},
            "deathYear": {"value": 1105, "dataSource": "wikidata"},
            "birthYearIsApprox": {"value": True, "dataSource": "sefaria"},
            "birthPlace": {"value": "WPChar Place", "dataSource": "sefaria"},
            "era": {"value": "RI", "dataSource": "sefaria"},
            "generation": {"value": "R1", "dataSource": "sefaria"},
            "sex": {"value": "male", "dataSource": "sefaria"},
            "enBio": {"value": "A WPChar person", "dataSource": "sefaria"},
            "enWikiLink": {"value": "https://en.wikipedia.org/wiki/WPChar", "dataSource": "wikidata"},
            "jeLink": {"value": "https://www.jewishencyclopedia.com/wpchar", "dataSource": "sefaria"},
            "dedup_needed": {"value": True, "dataSource": "sefaria"},
        }
        key = f"WPChar Person {RUN_PREFIX}"
        alt_ids = {"wikidata": "Q000000001", "old-person-key": key}
        person = topics.topic("props", cls=PersonTopic, properties=dict(props), alt_ids=dict(alt_ids))
        loaded = Topic.init(person.slug)
        assert loaded.properties == props
        assert loaded.alt_ids == alt_ids
        assert loaded.get_property("era") == "RI"
        assert loaded.get_property("birthYear", value_only=False) == (1040, "wikidata")
        assert PersonTopic.get_person_by_key(key).slug == person.slug

        loaded.set_property("deathYear", 1106, "sefaria")
        del loaded.properties["jeLink"]
        loaded.alt_ids["_temp_id"] = "wpchar-temp"
        loaded.save()
        again = Topic.init(person.slug)
        expected = {**props, "deathYear": {"value": 1106, "dataSource": "sefaria"}}
        del expected["jeLink"]
        assert again.properties == expected
        assert again.alt_ids == {**alt_ids, "_temp_id": "wpchar-temp"}

    def test_properties_of_a_plain_topic_round_trip(self, topics):
        props = {
            "source": "WPChar glossary",
            "heWikiLink": {"value": "https://he.wikipedia.org/wiki/WPChar", "dataSource": "wikidata"},
            "birthYear": {"value": 5, "dataSource": "sefaria"},
        }
        t = topics.topic("plainprops", properties=dict(props))
        assert Topic.init(t.slug).properties == props


class TestTopicUpdate:
    def test_flags_round_trip(self, topics):
        t = topics.topic("flags")
        values = {
            "isTopLevelDisplay": True,
            "displayOrder": 30,
            "shouldDisplay": False,
            "isAmbiguous": True,
            "good_to_promote": True,
            "data_source": "sefaria",
            "description_published": True,
            "secondary_image_uri": IMAGE,
        }
        for k, v in values.items():
            setattr(t, k, v)
        t.save()
        loaded = Topic.init(t.slug)
        assert {k: getattr(loaded, k) for k in values} == values
        assert loaded.get_primary_title("en").endswith(" [Ambiguous]")
        # removing an attribute removes it
        del loaded.shouldDisplay
        del loaded.displayOrder
        loaded.isTopLevelDisplay = False
        loaded.save()
        again = Topic.init(t.slug)
        assert not hasattr(again, "shouldDisplay")
        assert not hasattr(again, "displayOrder")
        assert again.isTopLevelDisplay is False

    def test_titles_update_and_mirror(self, topics):
        t = topics.topic("titles")
        translit = f"WPChar Translit {t.slug}"
        t.set_titles(
            [
                {"text": "WPChar New Primary", "lang": "en", "primary": True, "disambiguation": "the test"},
                {"text": translit, "lang": "en", "transliteration": True},
                {"text": "חדש", "lang": "he", "primary": True},
            ]
        )
        t.save()
        loaded = Topic.init(t.slug)
        assert loaded.titles == [
            {"text": "WPChar New Primary", "lang": "en", "primary": True, "disambiguation": "the test"},
            {"text": translit, "lang": "en", "transliteration": True},
            {"text": "חדש", "lang": "he", "primary": True},
        ]
        assert loaded.get_primary_title("en") == "WPChar New Primary (the test)"
        assert loaded.title_is_transliteration(translit, "en")
        mirror = DjangoTopic.objects.get(slug=t.slug)
        assert (mirror.en_title, mirror.he_title) == ("WPChar New Primary (the test)", "חדש")
        assert Topic().load({"titles.text": translit}).slug == t.slug

    def test_description_is_sanitized(self, topics):
        t = topics.topic("desc")
        t.description = {"en": "<i>Rich</i> text <script>bad()</script>", "he": "תיאור"}
        t.save()
        loaded = Topic.init(t.slug)
        assert "<" not in loaded.description["en"]
        assert loaded.description["en"].startswith("Rich text")
        assert loaded.description["he"] == "תיאור"
        assert loaded.has_description()

    def test_change_description_and_category_description(self, topics):
        t = topics.topic("catdesc")
        t.change_description({"en": "d", "he": "ת"}, {"en": "cat", "he": "קט"})
        t.save()
        loaded = Topic.init(t.slug)
        # a topic that is not top-level keeps no category description
        assert loaded.description == {"en": "d", "he": "ת"}
        assert loaded.categoryDescription == {}
        loaded.isTopLevelDisplay = True
        loaded.change_description({"en": "d2", "he": "ת2"}, {"en": "cat", "he": "קט"})
        loaded.save()
        top = Topic.init(t.slug)
        assert top.description == {"en": "d2", "he": "ת2"}
        assert top.categoryDescription == {"en": "cat", "he": "קט"}
        top.change_description(None)
        top.save()
        emptied = Topic.init(t.slug)
        assert emptied.description == {"en": "", "he": ""}
        assert emptied.categoryDescription == {"en": "", "he": ""}
        assert not emptied.has_description()

    def test_image_round_trip_and_validation(self, topics):
        t = topics.topic("image")
        t.image = {"image_uri": IMAGE, "image_caption": {"en": "A caption", "he": "כיתוב"}}
        t.save()
        assert Topic.init(t.slug).image == {"image_uri": IMAGE, "image_caption": {"en": "A caption", "he": "כיתוב"}}
        t.image = {"image_uri": "https://example.com/wpchar.jpg", "image_caption": {"en": "A", "he": "ב"}}
        with pytest.raises(InputError):
            t.save()
        t.image = {"image_uri": IMAGE, "image_caption": {"en": "only english"}}
        with pytest.raises(InputError):
            t.save()
        assert Topic.init(t.slug).image["image_caption"] == {"en": "A caption", "he": "כיתוב"}
        loaded = Topic.init(t.slug)
        del loaded.image
        loaded.save()
        assert not hasattr(Topic.init(t.slug), "image")

    def test_parasha_ref_round_trip(self, topics, book):
        oref = model.Ref(f"{book} 1:2-2:1")
        ref = {"en": oref.normal(), "he": oref.he_normal(), "url": oref.url()}
        name = f"WPChar Parasha {new_slug('parasha')}"
        t = topics.topic("parasha", parasha=name, ref=dict(ref))
        loaded = Topic.init(t.slug)
        assert (loaded.parasha, loaded.ref) == (name, ref)
        assert Topic().load({"parasha": name}).slug == t.slug
        # the ref stays through saves that do not name it, and goes when it is removed
        loaded.displayOrder = 5
        loaded.save()
        assert Topic.init(t.slug).ref == ref
        again = Topic.init(t.slug)
        del again.ref
        again.save()
        assert not hasattr(Topic.init(t.slug), "ref")


class TestTopicDelete:
    def test_delete_cascades_to_links_and_mirror(self, topics, book):
        a, b, c = topics.topic("dela"), topics.topic("delb"), topics.topic("delc")
        topics.intra(a, b)
        topics.intra(c, a, "related-to")
        topics.intra(c, b)
        topics.ref_link(a, f"{book} 1:1")
        topics.ref_link(a, SHEET)
        topics.ref_link(b, f"{book} 1:1")
        assert _ref_slugs(f"{book} 1:1") == sorted([a.slug, b.slug])

        Topic.init(a.slug).delete()

        assert Topic.init(a.slug) is None
        assert RefTopicLinkSet({"toTopic": a.slug}).count() == 0
        assert _intra(a.slug) == []
        assert _ref_slugs(f"{book} 1:1") == [b.slug]
        assert _intra(b.slug) == [(c.slug, b.slug, "is-a")]
        assert not DjangoTopic.objects.filter(slug=a.slug).exists()
        assert _counts(b) == (1, 0)

    def test_deleting_an_unsaved_topic_raises(self, topics):
        t = Topic({"slug": new_slug("unsaved"), "titles": [{"text": "x", "lang": "en", "primary": True}]})
        with pytest.raises(InputError) as e:
            t.delete()
        assert str(e.value) == "Can not delete Topic that doesn't exist in database."


class TestSlugChange:
    def test_set_slug_cascades_to_links(self, topics, book):
        a, b = topics.topic("slugold"), topics.topic("slugother")
        topics.intra(a, b)
        topics.intra(b, a, "related-to")
        link = topics.ref_link(a, f"{book} 1:1")
        topics.ref_link(a, SHEET)
        old, new = a.slug, new_slug("slugnew")
        # (the django_topics mirror keys its pool rows by slug and Django does not cascade a primary-key update;
        # what happens to those rows is not characterized here)
        DjangoTopic.objects.get(slug=old).pools.clear()

        a = Topic.init(old)
        a.set_slug(new)

        assert a.slug == new
        assert Topic.init(old) is None
        renamed = Topic.init(new)
        assert renamed._id == a._id
        assert _intra(new) == sorted([(new, b.slug, "is-a"), (b.slug, new, "related-to")])
        assert _intra(old) == []
        assert topic_sources(new) == sorted([(f"{book} 1:1", "about", "sefaria"), (SHEET, "about", "sefaria")])
        assert RefTopicLinkSet({"toTopic": old}).count() == 0
        assert RefTopicLink().load({"_id": link._id}).toTopic == new
        assert _ref_slugs(f"{book} 1:1") == [new]
        assert _counts(new) == (1, 1)
        assert DjangoTopic.objects.filter(slug=new).exists()
        assert not DjangoTopic.objects.filter(slug=old).exists()
        # the links' re-save puts the renamed topic in its link pools
        assert django_pools(new) == ["library", "sheets"]
        assert stored_pools(new) in (None, ["library", "sheets"])

    def test_set_slug_to_primary_title_of_a_new_topic(self, topics):
        # as add_new_topic_api creates a topic: an empty slug, then the slug of the primary title
        name = new_slug("fresh").replace("-", " ").upper()
        t = Topic({"slug": "", "isTopLevelDisplay": True, "data_source": "sefaria", "numSources": 0})
        t.set_titles([{"text": name, "lang": "en", "primary": True}, {"text": "טרי", "lang": "he", "primary": True}])
        t.set_slug_to_primary_title()
        slug = name.lower().replace(" ", "-")
        assert t.slug == slug
        loaded = Topic.init(slug)
        assert (loaded.isTopLevelDisplay, loaded.data_source, loaded.numSources) == (True, "sefaria", 0)
        assert DjangoTopic.objects.get(slug=slug).en_title == name
        # nothing changes when the slug already is the primary title's
        loaded.set_slug_to_primary_title()
        assert Topic.init(slug)._id == t._id


class TestMerge:
    def test_merge_moves_links_and_data(self, topics, book):
        a = topics.topic("mergeinto", alt_ids={"wikidata": "Qa"})
        b = topics.topic(
            "mergefrom",
            alt_ids={"wikidata": "Qb", "_temp_id": "wpchar-b"},
            properties={"source": "WPChar glossary"},
            description={"en": "from b", "he": "מב"},
            displayOrder=40,
        )
        c, d = topics.topic("mergec"), topics.topic("merged")
        topics.intra(a, c)
        topics.intra(b, c)  # becomes a duplicate of a -> c: deleted
        topics.intra(d, b)  # becomes d -> a
        topics.intra(b, a, "related-to")  # becomes a self-link: deleted
        topics.ref_link(a, f"{book} 1:2")
        moved = topics.ref_link(b, f"{book} 1:1", order={"custom_order": 3})
        topics.ref_link(b, SHEET)
        a, b = Topic.init(a.slug), Topic.init(b.slug)
        a_titles, b_titles = list(a.titles), [dict(t) for t in b.titles]

        a.merge(b)

        assert Topic.init(b.slug) is None
        assert not DjangoTopic.objects.filter(slug=b.slug).exists()
        merged = Topic.init(a.slug)
        # the other topic's titles are appended, without its primary flag where the target has a primary title
        for t in b_titles:
            t.pop("primary", None)
        assert merged.titles == a_titles + b_titles
        # dictionary attributes: the target's values win, the other's are added
        assert merged.alt_ids == {"wikidata": "Qa", "_temp_id": "wpchar-b"}
        assert merged.properties == {"source": "WPChar glossary"}
        # everything else: taken from the other topic where the target has nothing
        assert merged.description == {"en": "from b", "he": "מב"}
        assert merged.displayOrder == 40
        assert _intra(a.slug) == sorted([(a.slug, c.slug, "is-a"), (d.slug, a.slug, "is-a")])
        assert _intra(b.slug) == []
        assert topic_sources(a.slug) == sorted(
            [(f"{book} 1:1", "about", "sefaria"), (f"{book} 1:2", "about", "sefaria"), (SHEET, "about", "sefaria")]
        )
        kept = RefTopicLink().load({"_id": moved._id})
        assert (kept.toTopic, kept.order) == (a.slug, {"custom_order": 3})
        assert RefTopicLinkSet({"toTopic": b.slug}).count() == 0
        assert _counts(a.slug) == (2, 1)
        assert django_pools(a.slug) == ["library", "sheets"]
        assert stored_pools(a.slug) in (None, ["library", "sheets"])

    def test_merge_moves_the_works_of_an_author(self, topics):
        a, b = topics.topic("authorinto", cls=AuthorTopic), topics.topic("authorfrom", cls=AuthorTopic)
        title, he = topics.titles.new("TopicsAuthored")
        make_simple_index(title, he, authors=[b.slug])
        assert model.Index().load({"title": title}).authors == [b.slug]
        Topic.init(a.slug).merge(Topic.init(b.slug))
        assert Topic.init(b.slug) is None
        # (the stored record: the library's cached Index object is not refreshed by a merge)
        assert model.Index().load({"title": title}).authors == [a.slug]

    def test_merge_of_nothing_changes_nothing(self, topics):
        a = topics.topic("mergenoop")
        topics.intra(a, "authors", "related-to")
        a.merge(None)
        a.merge(a.slug)
        a.merge(new_slug("nosuchtopic"))
        assert Topic.init(a.slug)._id == a._id
        assert _intra(a.slug) == [(a.slug, "authors", "related-to")]


class TestCountersAndPools:
    def test_counters_and_pools_follow_the_links(self, topics, book):
        t = topics.topic("counted")
        about = topics.ref_link(t, f"{book} 1:1")
        assert _counts(t) == (1, 0)
        assert django_pools(t.slug) == ["library"]
        # mentions are not counted, but they keep the topic in the library pool
        mention = topics.ref_link(t, f"{book} 1:2", "mention")
        assert _counts(t) == (1, 0)
        sheet = topics.ref_link(t, SHEET)
        assert _counts(t) == (1, 1)
        assert Topic.init(t.slug).total_sources == 2
        assert django_pools(t.slug) == ["library", "sheets"]
        assert stored_pools(t.slug) in (None, ["library", "sheets"])

        about.delete()
        assert _counts(t) == (0, 1)
        assert django_pools(t.slug) == ["library", "sheets"]
        mention.delete()
        assert django_pools(t.slug) == ["sheets"]
        assert stored_pools(t.slug) in (None, ["sheets"])
        sheet.delete()
        assert _counts(t) == (0, 0)
        assert django_pools(t.slug) == []
        assert stored_pools(t.slug) in (None, [])

    def test_recount_sources_reads_the_links(self, topics, book):
        t = topics.topic("recount")
        topics.ref_link(t, f"{book} 1:1")
        topics.ref_link(t, f"{book} 2:1-2")
        topics.ref_link(t, f"{book} 1:3", "mention")
        fresh = Topic.init(t.slug)
        fresh.numSources = 99
        fresh.recount_sources()
        assert (fresh.numSources, fresh.numSourceSheets) == (2, 0)
        # a saved counter is the count of the links, whatever the object held
        fresh.numSources = 99
        fresh.save()
        if BACKEND == "postgres":
            # EXPECTED DIFFERENCE: the counters are derived data (TOPIC_STAT); a topic save does not write them
            assert _counts(t) == (2, 0)
        else:
            assert _counts(t) == (99, 0)


# ---------------------------------------------------------------------------------------------
# Intra-topic links
# ---------------------------------------------------------------------------------------------


class TestIntraTopicLink:
    def test_create_and_load(self, topics):
        a, b = topics.topic("ia"), topics.topic("ib")
        link = topics.intra(a, b, generatedBy="wpchar_gen", order={"tfidf": 1.5, "linksInCommon": 3})
        loaded = IntraTopicLink().load({"fromTopic": a.slug, "toTopic": b.slug, "linkType": "is-a"})
        assert loaded._id == link._id
        assert loaded.contents() == {
            "fromTopic": a.slug,
            "toTopic": b.slug,
            "linkType": "is-a",
            "class": "intraTopic",
            "dataSource": "sefaria",
            "generatedBy": "wpchar_gen",
            "order": {"tfidf": 1.5, "linksInCommon": 3},
        }
        assert IntraTopicLink().load({"_id": link._id}).toTopic == b.slug
        # in the context of one of its topics
        in_context = Topic.init(b.slug).link_set("intraTopic").array()
        assert [(x.topic, x.is_inverse) for x in in_context] == [(a.slug, True)]
        assert Topic.init(a.slug).get_types() == {a.slug, b.slug}

    def test_everything_named_must_exist(self, topics):
        a, b = topics.topic("exa"), topics.topic("exb")
        missing = new_slug("missing")
        for attrs in (
            {"fromTopic": missing, "toTopic": b.slug, "linkType": "is-a", "dataSource": "sefaria"},
            {"fromTopic": a.slug, "toTopic": missing, "linkType": "is-a", "dataSource": "sefaria"},
            {"fromTopic": a.slug, "toTopic": b.slug, "linkType": missing, "dataSource": "sefaria"},
            {"fromTopic": a.slug, "toTopic": b.slug, "linkType": "is-a", "dataSource": missing},
        ):
            with pytest.raises(SluggedMongoRecordMissingError):
                IntraTopicLink(attrs).save()
        with pytest.raises(InputError):
            IntraTopicLink({"toTopic": b.slug, "linkType": "is-a", "dataSource": "sefaria"}).save()
        assert _intra(a.slug) == []

    def test_duplicate_rules(self, topics):
        a, b = topics.topic("dupa"), topics.topic("dupb")
        topics.intra(a, b, "related-to")
        with pytest.raises(DuplicateRecordError) as e:
            topics.intra(a, b, "related-to", data_source="learning-team")
        assert str(e.value) == (
            f"Duplicate intra topic link for linkType 'related-to', fromTopic '{a.slug}', toTopic '{b.slug}'"
        )
        # a symmetric link type: the inverse direction is a duplicate too
        with pytest.raises(DuplicateRecordError) as e:
            topics.intra(b, a, "related-to")
        assert "in the inverse direction of the symmetric linkType" in str(e.value)
        # another link type between the same topics is no duplicate; an asymmetric type may go both ways
        topics.intra(a, b, "displays-under")
        topics.intra(b, a, "displays-under")
        assert _intra(a.slug) == sorted(
            [(a.slug, b.slug, "related-to"), (a.slug, b.slug, "displays-under"), (b.slug, a.slug, "displays-under")]
        )

    def test_is_a_cannot_make_a_circle(self, topics):
        a, b, c = topics.topic("cira"), topics.topic("cirb"), topics.topic("circ")
        topics.intra(a, b)
        topics.intra(b, c)
        with pytest.raises(AssertionError):
            topics.intra(c, a)
        assert _intra(c.slug) == [(b.slug, c.slug, "is-a")]

    def test_link_type_scope_is_validated(self, topics):
        kind_from, kind_to = topics.topic("kindfrom"), topics.topic("kindto")
        member, target, outsider = topics.topic("member"), topics.topic("target"), topics.topic("outsider")
        topics.intra(member, kind_from)
        topics.intra(target, kind_to)
        scoped = topics.link_type("scoped", inverse="scopedinv", validFrom=[kind_from.slug], validTo=[kind_to.slug])
        topics.intra(member, target, scoped.slug)
        topics.intra(kind_from, kind_to, scoped.slug)  # a topic has itself among its types
        with pytest.raises(AssertionError) as e:
            topics.intra(outsider, target, scoped.slug)
        assert str(e.value).startswith(f"from topic '{outsider.slug}' does not have valid types")
        with pytest.raises(AssertionError) as e:
            topics.intra(member, outsider, scoped.slug)
        assert str(e.value).startswith(f"to topic '{outsider.slug}' does not have valid types")
        assert _intra(outsider.slug) == []

    def test_update_keeps_the_link_and_delete_removes_it(self, topics):
        a, b, c = topics.topic("upa"), topics.topic("upb"), topics.topic("upc")
        link = topics.intra(a, b, "displays-under")
        link.toTopic = c.slug
        link.isJudgementCall = True
        link.save()
        assert _intra(a.slug) == [(a.slug, c.slug, "displays-under")]
        loaded = IntraTopicLink().load({"fromTopic": a.slug, "linkType": "displays-under"})
        assert (loaded._id, loaded.isJudgementCall) == (link._id, True)
        # an update may not become a duplicate of another link
        other = topics.intra(a, b, "displays-under")
        other.toTopic = c.slug
        with pytest.raises(DuplicateRecordError):
            other.save()
        loaded.delete()
        assert _intra(a.slug) == [(a.slug, b.slug, "displays-under")]
        IntraTopicLinkSet({"fromTopic": a.slug}).delete()
        assert _intra(a.slug) == []


# ---------------------------------------------------------------------------------------------
# Topic link types and data sources
# ---------------------------------------------------------------------------------------------


class TestLinkTypesAndDataSources:
    def test_link_type_round_trip(self, topics):
        scope = topics.topic("ltscope")
        attrs = {
            "pluralDisplayName": {"en": "WPChar plural", "he": "רבים"},
            "inversePluralDisplayName": {"en": "WPChar inverse plural", "he": "רבים הפוך"},
            "shouldDisplay": True,
            "inverseShouldDisplay": False,
            "groupRelated": True,
            "inverseGroupRelated": False,
            "devDescription": "A WPChar link type",
            "validFrom": [scope.slug],
            "validTo": [scope.slug],
        }
        lt = topics.link_type("ltype", inverse="ltypeinv", **attrs)
        loaded = TopicLinkType.init(lt.slug, 0)
        assert loaded._id == lt._id
        assert loaded.contents() == {
            "slug": lt.slug,
            "inverseSlug": lt.inverseSlug,
            "displayName": {"en": "WPChar ltype", "he": "בדיקה"},
            "inverseDisplayName": {"en": "WPChar inverse ltype", "he": "בדיקה הפוכה"},
            **attrs,
        }
        assert TopicLinkType.init(lt.inverseSlug, 1)._id == lt._id
        assert loaded.get("shouldDisplay", is_inverse=True) is False
        loaded.displayName = {"en": "WPChar renamed", "he": "שם"}
        del loaded.devDescription
        loaded.save()
        again = TopicLinkType.init(lt.slug, 0)
        assert again.displayName == {"en": "WPChar renamed", "he": "שם"}
        assert not hasattr(again, "devDescription")

    def test_link_type_slugs_are_unique_and_scope_must_exist(self, topics):
        lt = topics.link_type("ltuniq", inverse="ltuniqinv")
        twin = TopicLinkType(
            {
                "slug": lt.slug,
                "inverseSlug": lt.inverseSlug,
                "displayName": {"en": "x", "he": "x"},
                "inverseDisplayName": {"en": "y", "he": "y"},
            }
        ).save()
        assert (twin.slug, twin.inverseSlug) == (lt.slug + "1", lt.inverseSlug + "1")
        with pytest.raises(SluggedMongoRecordMissingError):
            topics.link_type("ltbadscope", validTo=[new_slug("nosuchtopic")])
        with pytest.raises(InputError):
            TopicLinkType({"slug": new_slug("ltincomplete"), "inverseSlug": new_slug("ltincompleteinv")}).save()

    def test_link_type_delete(self, topics):
        a, b = topics.topic("lta"), topics.topic("ltb")
        unused, used = topics.link_type("ltunused"), topics.link_type("ltused", inverse="ltusedinv")
        unused.delete()
        assert TopicLinkType.init(unused.slug, 0) is None
        topics.intra(a, b, used.slug)
        if BACKEND == "postgres":
            # EXPECTED DIFFERENCE: a link needs its type (TOPIC_LINK.topic_link_type_id): a type in use is refused
            with pytest.raises(InputError):
                used.delete()
            assert TopicLinkType.init(used.slug, 0) is not None
        else:
            # CHARACTERIZATION: nothing cascades; the links keep naming the deleted type
            used.delete()
            assert TopicLinkType.init(used.slug, 0) is None
        assert _intra(a.slug) == [(a.slug, b.slug, used.slug)]

    def test_data_source_round_trip_and_delete(self, topics):
        a, b = topics.topic("dsa"), topics.topic("dsb")
        ds = topics.data_source("dsource", url="https://example.com/wpchar", description="A WPChar data source")
        loaded = TopicDataSource.init(ds.slug)
        assert loaded.contents() == {
            "slug": ds.slug,
            "displayName": {"en": "WPChar dsource", "he": "מקור"},
            "url": "https://example.com/wpchar",
            "description": "A WPChar data source",
        }
        twin = TopicDataSource({"slug": ds.slug, "displayName": {"en": "x", "he": "x"}}).save()
        assert twin.slug == ds.slug + "1"
        loaded.displayName = {"en": "WPChar renamed", "he": "שם"}
        loaded.save()
        assert TopicDataSource.init(ds.slug).displayName == {"en": "WPChar renamed", "he": "שם"}

        topics.intra(a, b, data_source=ds.slug)
        loaded.delete()
        assert TopicDataSource.init(ds.slug) is None
        link = IntraTopicLink().load({"fromTopic": a.slug, "toTopic": b.slug})
        if BACKEND == "postgres":
            # EXPECTED DIFFERENCE: a link cannot name a data source that is not there: it keeps none
            assert link.dataSource is None
        else:
            assert link.dataSource == ds.slug


# ---------------------------------------------------------------------------------------------
# Ref-topic links
# ---------------------------------------------------------------------------------------------


class TestRefTopicLinkCreate:
    def test_create_normalizes_and_expands(self, topics, book):
        t = topics.topic("rcreate")
        link = topics.ref_link(t, f"{book} 1.1")
        loaded = RefTopicLink().load({"toTopic": t.slug, "ref": f"{book} 1:1"})
        assert loaded._id == link._id
        assert loaded.contents(for_db=True) == {
            "toTopic": t.slug,
            "linkType": "about",
            "class": "refTopic",
            "dataSource": "sefaria",
            "ref": f"{book} 1:1",
            "expandedRefs": [f"{book} 1:1"],
            "is_sheet": False,
        }
        assert loaded.contents()["topic"] == t.slug
        assert RefTopicLink().load({"_id": link._id}).ref == f"{book} 1:1"
        assert _ref_slugs(f"{book} 1:1") == [t.slug]
        assert _ref_slugs(f"{book} 1") == [t.slug]
        assert _ref_slugs(f"{book} 1:2") == []

    def test_range_section_and_sheet_refs(self, topics, book):
        t = topics.topic("rkinds")
        topics.ref_link(t, f"{book} 1:2-3")
        topics.ref_link(t, f"{book} 2")
        topics.ref_link(t, SHEET)
        by_ref = {link.ref: link for link in RefTopicLinkSet({"toTopic": t.slug})}
        assert set(by_ref) == {f"{book} 1:2-3", f"{book} 2", SHEET}
        assert by_ref[f"{book} 1:2-3"].expandedRefs == [f"{book} 1:2", f"{book} 1:3"]
        assert by_ref[f"{book} 2"].expandedRefs == [f"{book} 2:1", f"{book} 2:2", f"{book} 2:3"]
        assert (by_ref[SHEET].expandedRefs, by_ref[SHEET].is_sheet) == ([SHEET], True)
        assert (by_ref[f"{book} 2"].is_sheet, by_ref[f"{book} 2"].get_related_pool()) == (False, "library")
        # a link is found from every segment its ref contains
        assert _ref_slugs(f"{book} 1:3") == [t.slug]
        assert _ref_slugs(f"{book} 1:1") == []
        assert _ref_slugs(f"{book} 2:2") == [t.slug]
        assert [link.ref for link in Topic.init(t.slug).get_ref_links(True)] == [SHEET]
        assert _counts(t) == (2, 1)

    def test_everything_named_must_exist(self, topics, book):
        t = topics.topic("rexists")
        missing = new_slug("missing")
        with pytest.raises(SluggedMongoRecordMissingError):
            topics.ref_link(missing, f"{book} 1:1")
        with pytest.raises(SluggedMongoRecordMissingError):
            topics.ref_link(t, f"{book} 1:1", missing)
        with pytest.raises(InputError):
            topics.ref_link(t, "WPChar No Such Book 1:1")
        # the link type's scope: a popular writing is of a person or a group of people
        with pytest.raises(AssertionError):
            topics.ref_link(t, f"{book} 1:1", "popular-writing-of")
        assert topic_sources(t) == []
        assert _counts(t) in ((0, 0), (None, None))

    def test_duplicate_rules(self, topics, book):
        t = topics.topic("rdup")
        ref = f"{book} 1:1"
        topics.ref_link(t, ref)
        with pytest.raises(DuplicateRecordError) as e:
            topics.ref_link(t, ref)
        assert str(e.value) == (
            f"Duplicate ref topic link for linkType 'about', ref '{ref}', toTopic '{t.slug}', dataSource 'sefaria'"
        )
        # another data source, link type or ref is another link
        topics.ref_link(t, ref, data_source="learning-team")
        topics.ref_link(t, ref, "mention")
        topics.ref_link(t, f"{book} 1")
        assert topic_sources(t) == sorted(
            [
                (ref, "about", "sefaria"),
                (ref, "about", "learning-team"),
                (ref, "mention", "sefaria"),
                (f"{book} 1", "about", "sefaria"),
            ]
        )

    def test_duplicate_rules_with_char_level_data(self, topics, book):
        t = topics.topic("rdupchar")
        ref = f"{book} 1:1"
        first = {"startChar": 0, "endChar": 5, "versionTitle": VT, "language": "en", "text": "Moses"}
        second = {"startChar": 15, "endChar": 20, "versionTitle": VT, "language": "en", "text": "Aaron"}
        topics.ref_link(t, ref, "mention", charLevelData=dict(first))
        # the same span is a duplicate; another span of the same segment is not
        with pytest.raises(DuplicateRecordError):
            topics.ref_link(t, ref, "mention", charLevelData=dict(first))
        topics.ref_link(t, ref, "mention", charLevelData=dict(second))
        # CHARACTERIZATION: a link without character data is a duplicate of any link with the same ref (the query
        # then names no span), so it cannot be added after one with a span
        with pytest.raises(DuplicateRecordError):
            topics.ref_link(t, ref, "mention")
        spans = sorted(
            (link.charLevelData["startChar"], link.charLevelData["endChar"])
            for link in RefTopicLinkSet({"toTopic": t.slug})
        )
        assert spans == [(0, 5), (15, 20)]


class TestRefTopicLinkFields:
    def test_order_and_flags_round_trip(self, topics, book):
        t, other = topics.topic("rorder"), topics.topic("rorderother")
        order = {
            "tfidf": 1.5,
            "pr": 0.25,
            "numDatasource": 2,
            "availableLangs": ["en", "he"],
            "curatedPrimacy": {"en": 3, "he": 1},
            "custom_order": 7,
            "user_votes": 2.5,
        }
        link = topics.ref_link(
            t,
            f"{book} 1:1",
            order=dict(order),
            generatedBy="wpchar_gen",
            isJudgementCall=True,
            unambiguousToTopic=other.slug,
        )
        loaded = RefTopicLink().load({"_id": link._id})
        assert loaded.order == order
        assert (loaded.generatedBy, loaded.isJudgementCall, loaded.unambiguousToTopic) == (
            "wpchar_gen",
            True,
            other.slug,
        )
        by_primacy = RefTopicLinkSet({"toTopic": t.slug, "order.curatedPrimacy.en": {"$exists": True}})
        assert [x._id for x in by_primacy] == [link._id]
        assert RefTopicLinkSet({"toTopic": t.slug, "order.curatedPrimacy.fr": {"$exists": True}}).count() == 0

    def test_descriptions_round_trip_and_are_sanitized(self, topics, book):
        t = topics.topic("rdesc")
        descriptions = {
            "en": {
                "title": "WPChar title",
                "prompt": "A <b>bold</b> prompt",
                "ai_title": "AI title",
                "ai_prompt": "AI prompt",
                "ai_context": "AI context",
                "published": True,
                "review_state": "edited",
            },
            "he": {"title": "כותרת", "prompt": "הנחיה"},
        }
        link = topics.ref_link(t, f"{book} 1:1", descriptions={k: dict(v) for k, v in descriptions.items()})
        loaded = RefTopicLink().load({"_id": link._id})
        assert loaded.descriptions == descriptions
        loaded.set_description("he", "חדש", "הנחיה <script>bad()</script>")
        loaded.save()
        again = RefTopicLink().load({"_id": link._id})
        assert again.descriptions["en"] == descriptions["en"]
        assert again.descriptions["he"]["title"] == "חדש"
        assert "<script>" not in again.descriptions["he"]["prompt"]
        assert again.descriptions["he"]["prompt"].startswith("הנחיה ")
        del again.descriptions["he"]
        again.save()
        assert RefTopicLink().load({"_id": link._id}).descriptions == {"en": descriptions["en"]}

    def test_char_level_data_round_trip(self, topics, book):
        t = topics.topic("rchar")
        plain = {"startChar": 0, "endChar": 5, "versionTitle": VT, "language": "en", "text": "Moses"}
        # offsets count the characters of the stored string, tags included
        in_bold = {"startChar": 12, "endChar": 17, "versionTitle": VT, "language": "en", "text": "Moses"}
        a = topics.ref_link(t, f"{book} 1:1", "mention", charLevelData=dict(plain))
        b = topics.ref_link(t, f"{book} 1:2", "mention", charLevelData=dict(in_bold))
        assert RefTopicLink().load({"_id": a._id}).charLevelData == plain
        assert RefTopicLink().load({"_id": b._id}).charLevelData == in_bold
        # links with character data are left out of a ref's links unless asked for
        assert _ref_slugs(f"{book} 1:1") == []
        assert _ref_slugs(f"{book} 1:1", with_char_level_links=True) == [t.slug]
        assert model.Ref(f"{book} 1").topiclinkset(with_char_level_links=True).count() == 2
        if BACKEND == "postgres":
            # the stored offsets are plain-text offsets (complete-model.md section 6.2): `The bold Moses walked`
            from sefaria.model.tests import write_path_backends as backends

            conn = backends._conn()
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT rt.start_offset, rt.end_offset, rt.matched_text, l.original_start_char "
                        "FROM ref_topic_link l JOIN resource_target rt USING (external_resource_id) "
                        "WHERE l.public_id = %s",
                        (str(b._id),),
                    )
                    assert cur.fetchall() == [(9, 14, "Moses", None)]
            finally:
                conn.close()


class TestRefTopicLinkUpdateDelete:
    def test_update_keeps_the_link(self, topics, book):
        t = topics.topic("rupdate")
        link = topics.ref_link(t, f"{book} 1:1")
        other = topics.ref_link(t, f"{book} 1:2")
        link.ref = f"{book} 2:1-2"
        link.order = {"custom_order": 1}
        link.save()
        loaded = RefTopicLink().load({"_id": link._id})
        assert (loaded.ref, loaded.expandedRefs) == (f"{book} 2:1-2", [f"{book} 2:1", f"{book} 2:2"])
        assert loaded.order == {"custom_order": 1}
        assert _ref_slugs(f"{book} 1:1") == []
        assert _ref_slugs(f"{book} 2:2") == [t.slug]
        # CHARACTERIZATION: duplicates are checked for new links only; an update can make one
        other.ref = f"{book} 2:1-2"
        other.save()
        assert topic_sources(t) == [(f"{book} 2:1-2", "about", "sefaria")] * 2
        assert _counts(t) == (2, 0)

    def test_delete(self, topics, book):
        t, u = topics.topic("rdelete"), topics.topic("rdeleteother")
        link = topics.ref_link(t, f"{book} 1:1", descriptions={"en": {"title": "T", "prompt": "P"}})
        topics.ref_link(u, f"{book} 1:1")
        topics.ref_link(t, f"{book} 1:2")
        link.delete()
        assert RefTopicLink().load({"_id": link._id}) is None
        assert topic_sources(t) == [(f"{book} 1:2", "about", "sefaria")]
        assert _ref_slugs(f"{book} 1:1") == [u.slug]
        assert _counts(t) == (1, 0)
        RefTopicLinkSet({"toTopic": t.slug}).delete()
        assert topic_sources(t) == []
        assert _counts(t) == (0, 0)
        assert django_pools(t.slug) == []


class TestRefTopicLinkAndText:
    def test_link_to_a_segment_without_text(self, topics, book):
        t = topics.topic("rnotext")
        ref = f"{book} 3:1"
        link = topics.ref_link(t, ref)
        loaded = RefTopicLink().load({"_id": link._id})
        assert (loaded.ref, loaded.expandedRefs) == (ref, [ref])
        assert _ref_slugs(ref) == [t.slug]
        # the link is there when the text comes
        tracker.modify_text(TEST_UID, model.Ref(ref), VT, "en", "late text", direction="ltr")
        assert _ref_slugs(ref) == [t.slug]
        assert RefTopicLink().load({"_id": link._id}).ref == ref
        assert _counts(t) == (1, 0)

    def test_link_to_a_section_without_text(self, topics, book):
        t = topics.topic("rnosection")
        link = topics.ref_link(t, f"{book} 7")
        loaded = RefTopicLink().load({"_id": link._id})
        # CHARACTERIZATION: a section without text expands to nothing, so the link is found by its topic only
        assert (loaded.ref, loaded.expandedRefs) == (f"{book} 7", [])
        assert _ref_slugs(f"{book} 7") == []
        assert topic_sources(t) == [(f"{book} 7", "about", "sefaria")]
        assert _counts(t) == (1, 0)

    def test_index_rename_and_delete_cascade(self, topics, book):
        t, u = topics.topic("rindex"), topics.topic("rindexother")
        other_book, other_he = topics.titles.new("TopicsOther")
        make_simple_index(other_book, other_he)
        tracker.modify_text(TEST_UID, model.Ref(f"{other_book} 1:1"), VT, "en", "other", direction="ltr")
        topics.ref_link(t, f"{book} 1:1")
        topics.ref_link(t, f"{book} 2:1-2", "mention")
        topics.ref_link(t, f"{book} 7")
        topics.ref_link(t, f"{other_book} 1:1")
        topics.ref_link(u, f"{book} 1")
        new_title, _ = topics.titles.new("TopicsRenamed")

        idx = model.library.get_index(book)
        idx.title = new_title
        idx.save()

        assert topic_sources(t) == sorted(
            [
                (f"{new_title} 1:1", "about", "sefaria"),
                (f"{new_title} 2:1-2", "mention", "sefaria"),
                (f"{new_title} 7", "about", "sefaria"),
                (f"{other_book} 1:1", "about", "sefaria"),
            ]
        )
        assert _ref_slugs(f"{new_title} 1:1") == sorted([t.slug, u.slug])
        assert _counts(t) == (3, 0)

        model.library.get_index(new_title).delete()

        assert topic_sources(t) == [(f"{other_book} 1:1", "about", "sefaria")]
        assert topic_sources(u) == []
        assert (_counts(t), _counts(u)) == ((1, 0), (0, 0))
        assert django_pools(t.slug) == ["library"]
        assert django_pools(u.slug) == []
        assert (stored_pools(t.slug), stored_pools(u.slug)) in ((None, None), (["library"], []))
