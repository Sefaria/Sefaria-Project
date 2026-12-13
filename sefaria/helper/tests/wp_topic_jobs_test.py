"""
Write path on Postgres: the topic batch jobs and bulk deletes (complete-model.md Decided 64):
``Set.delete(bulk_delete=True)`` of the topic sets, ``add_num_sources_to_topics``,
``recalculate_secondary_topic_data`` (and its storage step), ``calculate_popular_writings_for_authors``,
``update_authors_data``, ``generate_all_topic_links_from_sheets`` and the topic-prompt compare-and-set.

Records are synthetic (see sefaria/model/tests/write_path_topics.py). The jobs that rewrite whole tables (every sheet
link, every link of a generator) run inside a unit of work that is rolled back at the end of the test (`rolled_back`):
the job's own units join it, the read face reads through it, and nothing of the job is ever committed to the loaded
library.

Postgres only: on MongoDB these jobs write the real collections, which no test may do.
"""

import contextlib

import pytest

import sefaria.model as model
import sefaria.tracker as tracker
from sefaria.helper import descriptions as descriptions_helper
from sefaria.helper import topic as topic_helper
from sefaria.model.tests import write_path_backends as backends
from sefaria.model.tests.write_path_support import BACKEND, TEST_UID, make_simple_index, vtitle
from sefaria.model.tests.write_path_topics import (
    django_pools,
    stored_pools,
    topics_fixture,  # noqa: F401 -- the fixture `topics`
)
from sefaria.model.topic import (
    AuthorTopic,
    IntraTopicLink,
    IntraTopicLinkSet,
    RefTopicLink,
    RefTopicLinkSet,
    Topic,
    TopicSet,
)

pytestmark = [
    pytest.mark.django_db,
    pytest.mark.skipif(BACKEND != "postgres", reason="the jobs write whole collections: Postgres only"),
]

VT = vtitle("TopicJobs En")
SHEET = "Sheet 987654321"  # no such sheet: a ref-topic link to a sheet names it by number only


class _Rollback(Exception):
    pass


@contextlib.contextmanager
def rolled_back():
    """Everything written inside is rolled back (also what the code under test commits in its own units: they join
    this one)."""
    from text_model.repository.write_unit import write_unit

    try:
        with write_unit("test:rolled-back") as unit:
            yield unit
            raise _Rollback
    except _Rollback:
        pass


def _count(sql, params=()):
    conn = backends._conn()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchone()[0]
    finally:
        conn.close()


def _execute(sql, params=()):
    conn = backends._conn()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
        conn.commit()
    finally:
        conn.close()


@pytest.fixture
def book(topics):
    title, he = topics.titles.new("TopicJobs")
    make_simple_index(title, he)
    tracker.modify_text(TEST_UID, model.Ref(f"{title} 1"), VT, "en", ["one", "two", "three"], direction="ltr")
    tracker.modify_text(TEST_UID, model.Ref(f"{title} 1"), vtitle("TopicJobs He"), "he", ["אחת", "שתים", "שלש"],
                        direction="rtl")  # fmt: skip
    return title


class TestBulkDelete:
    def test_link_sets(self, topics, book):
        a, b = topics.topic("bulk-a"), topics.topic("bulk-b")
        topics.intra(a, b)
        topics.ref_link(a, f"{book} 1:1")
        topics.ref_link(a, f"{book} 1:2")
        topics.ref_link(a, SHEET)
        topics.ref_link(b, f"{book} 1:3")
        assert (Topic.init(a.slug).numSources, Topic.init(a.slug).numSourceSheets) == (2, 1)
        assert stored_pools(a.slug) == ["library", "sheets"]

        IntraTopicLinkSet({"fromTopic": a.slug}).delete(bulk_delete=True)
        assert IntraTopicLinkSet({"fromTopic": a.slug}).count() == 0

        RefTopicLinkSet({"toTopic": a.slug, "is_sheet": False}).delete(bulk_delete=True)
        assert [link.ref for link in RefTopicLinkSet({"toTopic": a.slug})] == [SHEET]
        assert [link.ref for link in RefTopicLinkSet({"toTopic": b.slug})] == [f"{book} 1:3"]
        # EXPECTED DIFFERENCE: the counters and the text model's pools are derived data, rewritten in the unit of
        # the delete (MongoDB's delete_many runs no hook: numSources stays 2 until the next link save)
        assert (Topic.init(a.slug).numSources, Topic.init(a.slug).numSourceSheets) == (0, 1)
        assert stored_pools(a.slug) == ["sheets"]
        # the django_topics app's own tables are written by the model's hooks only, which a bulk delete does not run
        assert django_pools(a.slug) == ["library", "sheets"]

    def test_links_of_both_classes_by_one_query(self, topics, book):
        """`RefTopicLink._collection().delete_many(query)` without a class, as `update_authors_data` sends it."""
        a, b = topics.topic("both-a"), topics.topic("both-b")
        generator = f"{a.slug}-generator"
        topics.intra(a, b, generatedBy=generator)
        topics.ref_link(a, f"{book} 1:1", generatedBy=generator)
        topics.ref_link(a, f"{book} 1:2")
        collection = RefTopicLink._collection()
        assert collection.count_documents({"generatedBy": generator}) == 2
        assert RefTopicLinkSet({"generatedBy": generator}).count() == 1

        collection.delete_many({"generatedBy": generator})

        assert collection.count_documents({"generatedBy": generator}) == 0
        assert [link.ref for link in RefTopicLinkSet({"toTopic": a.slug})] == [f"{book} 1:2"]
        assert IntraTopicLinkSet({"fromTopic": a.slug}).count() == 0
        assert Topic.init(a.slug).numSources == 1

    def test_topics(self, topics, book):
        a, b, c = topics.topic("gone-a"), topics.topic("gone-b"), topics.topic("stays")
        topics.intra(a, c)
        topics.ref_link(a, f"{book} 1:1")
        topics.ref_link(c, f"{book} 1:1")

        TopicSet({"slug": {"$in": [a.slug, b.slug]}}).delete(bulk_delete=True)

        assert Topic.init(a.slug) is None and Topic.init(b.slug) is None
        assert Topic.init(c.slug) is not None
        # EXPECTED DIFFERENCE (Decided 62): a ref-topic link cannot outlive its topic, and an intra-topic link end
        # that named it is null (MongoDB's delete_many leaves both naming the missing slug)
        assert RefTopicLinkSet({"toTopic": a.slug}).count() == 0
        assert [link.ref for link in RefTopicLinkSet({"toTopic": c.slug})] == [f"{book} 1:1"]
        assert IntraTopicLinkSet({"toTopic": c.slug}).count() == 1
        assert Topic.init(c.slug).numSources == 1


class TestAddNumSources:
    def test_the_recount_is_the_refresh_of_the_derived_rows(self, topics, book):
        from text_model.repository import write_topics

        t = topics.topic("recount")
        topics.ref_link(t, f"{book} 1:1")
        topics.ref_link(t, SHEET)
        _execute(
            "UPDATE topic_stat s SET num_text_links = 99, num_sheet_links = 98 FROM django_topics_topic t "
            "WHERE t.topic_id = s.topic_id AND t.slug = %s",
            (t.slug,),
        )
        assert (Topic.init(t.slug).numSources, Topic.init(t.slug).numSourceSheets) == (99, 98)
        assert len(write_topics.check_topic_stats()) == 1

        topic_helper.add_num_sources_to_topics()

        assert (Topic.init(t.slug).numSources, Topic.init(t.slug).numSourceSheets) == (1, 1)
        assert write_topics.check_topic_stats() == []


class TestSecondaryTopicData:
    def test_storage_step(self, topics, book):
        """`replace_secondary_topic_data`: every sheet link replaced, orders rewritten by id, new links inserted, a
        link Postgres cannot hold skipped, the derived rows of every topic right afterwards."""
        from text_model.repository import write_topics

        t, other = topics.topic("secondary"), topics.topic("secondary-other")
        intra = topics.intra(t, other)
        topics.ref_link(t, f"{book} 1:1", order={"curatedPrimacy": {"en": 3}, "custom_order": 7})
        topics.ref_link(t, f"{book} 1:2")
        topics.ref_link(t, SHEET)
        sheet_links_before = _count("SELECT count(*) FROM resource_target rt JOIN ref_topic_link USING "
                                    "(external_resource_id) WHERE rt.sheet_id IS NOT NULL")  # fmt: skip
        links_before = _count("SELECT count(*) FROM ref_topic_link")

        first, second = sorted(RefTopicLinkSet({"toTopic": t.slug, "is_sheet": False}), key=lambda link: link.ref)
        first.order = {**first.order, "tfidf": 1.5, "pr": 0.25, "availableLangs": ["en", "he"]}
        second.order = {"tfidf": 0.5, "user_votes": 2}
        intra = IntraTopicLink().load({"_id": intra._id})
        intra.order = {"toTfidf": 4.5}
        new_sheet = RefTopicLink(
            {"toTopic": t.slug, "ref": "Sheet 987654322", "expandedRefs": ["Sheet 987654322"], "linkType": "about",
             "is_sheet": True, "class": "refTopic", "dataSource": "sefaria-users",
             "generatedBy": "sheet-topic-aggregator", "order": {"views": 12, "relevance": 0.5}}
        )  # fmt: skip
        dangling = RefTopicLink(
            {"toTopic": f"{t.slug}-no-such-topic", "ref": "Sheet 987654323", "expandedRefs": ["Sheet 987654323"],
             "linkType": "about", "is_sheet": True, "class": "refTopic", "dataSource": "sefaria-users"}
        )  # fmt: skip

        with rolled_back() as unit:
            out = write_topics.replace_secondary_topic_data([first, second, intra, new_sheet, dangling])
            assert out == {"sheet_links_deleted": sheet_links_before, "ref_orders_updated": 2,
                           "intra_orders_updated": 1, "links_inserted": 1, "links_skipped": 1}  # fmt: skip
            assert RefTopicLinkSet({"is_sheet": True}).count() == 1
            by_ref = {link.ref: link for link in RefTopicLinkSet({"toTopic": t.slug})}
            assert sorted(by_ref) == sorted([f"{book} 1:1", f"{book} 1:2", "Sheet 987654322"])
            assert by_ref[f"{book} 1:1"].order == {
                "curatedPrimacy": {"en": 3}, "custom_order": 7, "tfidf": 1.5, "pr": 0.25,
                "availableLangs": ["en", "he"],
            }  # fmt: skip
            assert by_ref[f"{book} 1:1"]._id == first._id
            assert by_ref[f"{book} 1:2"].order == {"tfidf": 0.5, "user_votes": 2}
            assert by_ref["Sheet 987654322"].order == {"views": 12, "relevance": 0.5}
            assert by_ref["Sheet 987654322"].generatedBy == "sheet-topic-aggregator"
            assert IntraTopicLink().load({"_id": intra._id}).order == {"toTfidf": 4.5}
            assert (Topic.init(t.slug).numSources, Topic.init(t.slug).numSourceSheets) == (2, 1)
            # derived data of every topic: stored, and equal to its derivation
            assert write_topics.check_topic_stats(unit.conn) == []
            assert write_topics.check_link_pools(unit.conn) == []
            assert any(p[4] == "bulk_link_not_stored" for p in unit.problems)

        # nothing of it was committed
        assert _count("SELECT count(*) FROM ref_topic_link") == links_before
        assert sorted(link.ref for link in RefTopicLinkSet({"toTopic": t.slug})) == sorted(
            [f"{book} 1:1", f"{book} 1:2", SHEET]
        )

    def test_job_on_a_fixture_topic(self, topics, book, monkeypatch):
        """`recalculate_secondary_topic_data` itself, with its inputs narrowed to one fixture topic (the real job
        reads every link of the library): the order computations (tf-idf over the Hebrew text, page rank over the
        links, languages, dates) run on Postgres and their results are stored."""
        from sefaria.system.database import db

        t = topics.topic("job")
        topics.ref_link(t, f"{book} 1:1")
        topics.ref_link(t, f"{book} 1:2")
        topics.ref_link(t, SHEET)
        # a sheet of the test (sheets stay in MongoDB: the guard keeps the insert in memory)
        db.sheets.insert_one(_sheet(987654399, [t.slug], included=[f"{book} 1:1"]))
        sheet_ref = "Sheet 987654399"

        class OneTopic(RefTopicLinkSet):
            def __init__(self, query=None, *args, **kwargs):
                super().__init__({**(query or {}), "toTopic": t.slug}, *args, **kwargs)

        monkeypatch.setattr(topic_helper, "RefTopicLinkSet", OneTopic)
        monkeypatch.setattr(
            topic_helper,
            "generate_sheet_topic_links",
            lambda: [
                {"class": "refTopic", "toTopic": t.slug, "ref": sheet_ref, "expandedRefs": [sheet_ref],
                 "linkType": "about", "is_sheet": True, "dataSource": "sefaria-users",
                 "generatedBy": "sheet-topic-aggregator"}
            ],
        )  # fmt: skip
        monkeypatch.setattr(topic_helper, "update_intra_topic_link_orders", lambda links: [])

        with rolled_back():
            out = topic_helper.recalculate_secondary_topic_data()
            assert (out["ref_orders_updated"], out["links_inserted"], out["links_skipped"]) == (2, 1, 0)
            by_ref = {link.ref: link for link in RefTopicLinkSet({"toTopic": t.slug})}
            assert sorted(by_ref) == sorted([f"{book} 1:1", f"{book} 1:2", sheet_ref])
            order = by_ref[f"{book} 1:1"].order
            assert order["availableLangs"] == ["en", "he"]
            assert {"tfidf", "numDatasource", "comp_date", "order_id", "pr"} <= set(order)
            assert {"views", "relevance", "avg_ref_pr", "language"} <= set(by_ref[sheet_ref].order)
            assert (Topic.init(t.slug).numSources, Topic.init(t.slug).numSourceSheets) == (2, 1)
            # the django_topics app's own `sheets` pool follows the new sheet links
            assert "sheets" in django_pools(t.slug)

    def test_sheet_link_generators_write_nothing(self, topics):
        """`generate_sheet_topic_links` reads the sheets (MongoDB on every backend) and returns documents."""
        from sefaria.system.database import db

        a, b = topics.topic("sheet-a"), topics.topic("sheet-b")
        db.sheets.insert_one(_sheet(987654398, [a.slug, b.slug]))
        before = _count("SELECT count(*) FROM ref_topic_link")
        found = [d for d in topic_helper.generate_sheet_topic_links() if d["ref"] == "Sheet 987654398"]
        assert sorted(d["toTopic"] for d in found) == sorted([a.slug, b.slug])
        assert all(d["is_sheet"] and d["generatedBy"] == "sheet-topic-aggregator" for d in found)
        # the aggregator of the bootstrap script: it returns link objects and writes nothing either
        source_links, related_links, sheet_links = topic_helper.generate_all_topic_links_from_sheets()
        assert {link.toTopic for link in sheet_links if link.ref == "Sheet 987654398"} == {a.slug, b.slug}
        assert _count("SELECT count(*) FROM ref_topic_link") == before


def _sheet(sheet_id, slugs, included=()):
    return {
        "id": sheet_id, "status": "public", "owner": TEST_UID, "title": "WPChar sheet", "views": 3,
        "dateCreated": "2026-12-04T00:00:00.000000", "includedRefs": list(included), "expandedRefs": list(included),
        "topics": [{"slug": slug, "asTyped": slug} for slug in slugs], "sources": [],
    }  # fmt: skip


class _FakeRefData:
    def __init__(self, ref, rank):
        self.ref, self.pagesheetrank = ref, rank

    def contents(self):
        return {"ref": self.ref, "pagesheetrank": self.pagesheetrank}


class _FakeRefDataSet(list):
    def count(self):
        return len(self)


class TestPopularWritings:
    def test_links_are_replaced_through_the_model(self, topics, monkeypatch):
        author = topics.topic("author", cls=AuthorTopic)
        topics.intra(author, "people")  # `popular-writing-of` links are valid to people only
        title, he = topics.titles.new("TopicJobsAuthored")
        make_simple_index(title, he, authors=[author.slug])
        tracker.modify_text(TEST_UID, model.Ref(f"{title} 1"), VT, "en", ["one", "two", "three"], direction="ltr")
        generator = "calculate_popular_writings_for_authors"
        real_before = RefTopicLinkSet({"generatedBy": generator}).count()
        ranks = _FakeRefDataSet(
            [_FakeRefData(f"{title} 1:1", 5.0), _FakeRefData(f"{title} 1:2", 9.0), _FakeRefData(f"{title} 1:3", 0.5)]
        )
        monkeypatch.setattr(topic_helper, "RefDataSet", lambda: ranks)
        # the job deletes its earlier links through the model, whose hooks read the django_topics rows of their
        # topics: the test's default database has none for the library's topics, so they are made here (in the
        # test's transaction)
        from django_topics.models import Topic as DjangoTopic

        for slug in {link.toTopic for link in RefTopicLinkSet({"generatedBy": generator})}:
            DjangoTopic.objects.get_or_create(slug=slug)

        with rolled_back():
            topic_helper.calculate_popular_writings_for_authors(top_n=1, min_pr=1.0)
            made = RefTopicLinkSet({"generatedBy": generator}).array()
            # the links the job made before are deleted, and each author gets its top refs above the threshold
            assert [(link.toTopic, link.ref, link.linkType, link.order) for link in made] == [
                (author.slug, f"{title} 1:2", "popular-writing-of", {"custom_order": 9.0})
            ]
            assert Topic.init(author.slug).numSources == 1

        assert RefTopicLinkSet({"generatedBy": generator}).count() == real_before
        assert RefTopicLinkSet({"toTopic": author.slug}).count() == 0


def _author_sheet(rows):
    """The published authors spreadsheet as `update_authors_data` reads it: 4 heading rows, then 25 columns."""
    import csv
    import io

    out = io.StringIO()
    writer = csv.writer(out)
    for _ in range(4):
        writer.writerow(["heading"] * 25)
    for row in rows:
        writer.writerow(row)

    class Response:
        content = out.getvalue().encode("utf-8")

    return Response()


class TestUpdateAuthorsData:
    def test_authors_and_their_links_are_rewritten(self, topics, monkeypatch):
        from sefaria.model.abstract import SluggedAbstractMongoRecord

        name = f"WPChar {topics.topic('probe').slug} Author"  # a name whose slug is a fixture slug
        slug = SluggedAbstractMongoRecord.normalize_slug(name)
        row = [""] * 25
        row[0], row[1], row[3] = slug, name, "מחבר בדיקה"
        row[5], row[7], row[9], row[10] = "c.1100", "1170", "Rishonim", "A fixture author."
        monkeypatch.setattr(descriptions_helper.requests, "get", lambda url: _author_sheet([row]))
        query = {"generatedBy": "update_authors_data"}
        real_before = RefTopicLink._collection().count_documents(query)
        assert real_before > 0

        with rolled_back():
            out = descriptions_helper.update_authors_data()
            assert out[0] == "Errors:" and "Updates:" in out, out
            author = AuthorTopic.init(slug)
            assert author.get_primary_title("en") == name
            # (the years are typed columns of PERSON_TOPIC: read back as numbers, where MongoDB keeps the strings
            # the job wrote; Decided 56)
            assert (int(author.get_property("birthYear")), author.get_property("birthYearIsApprox")) == (1100, True)
            assert (int(author.get_property("deathYear")), author.get_property("era")) == (1170, "RI")
            assert author.description["en"] == "A fixture author."
            # the links the job made before are deleted in one unit; the job makes the links of the sheet's rows
            made = IntraTopicLinkSet(query).array()
            assert sorted((link.fromTopic, link.toTopic, link.linkType) for link in made) == [
                (slug, "authors", "displays-under"),
                (slug, "rishon-person", "is-a"),
            ]
            assert "links created '2' " in out

        assert RefTopicLink._collection().count_documents(query) == real_before
        assert AuthorTopic.init(slug) is None


class TestTopicPromptEdit:
    def test_compare_and_set_of_one_description(self, topics, book):
        from sefaria.helper import topic_prompts_admin as admin

        t = topics.topic("prompt")
        link = topics.ref_link(
            t, f"{book} 1:1", descriptions={"en": {"title": "T", "prompt": "P"}, "he": {"title": "כ", "prompt": "פ"}}
        )
        listed = admin.list_prompts(lang="en", topics=[t.slug])["results"]
        assert [p["id"] for p in listed] == [str(link._id)]

        out = admin.update_prompt(str(link._id), "en", {"title": "T edited"}, listed[0]["version"], TEST_UID)
        assert out["result"]["title"] == "T edited"
        stored = RefTopicLink().load({"_id": link._id}).descriptions
        assert stored["en"]["title"] == "T edited" and stored["en"]["prompt"] == "P"
        assert stored["he"] == {"title": "כ", "prompt": "פ"}  # the other language is never written

        with pytest.raises(admin.TopicPromptConflict):  # the version read before the edit is stale now
            admin.update_prompt(str(link._id), "en", {"title": "again"}, listed[0]["version"], TEST_UID)

        from text_model.repository.write_topics import set_description_if_unchanged

        assert set_description_if_unchanged(link._id, "en", {"title": "T", "prompt": "P"}, {"title": "no"}) is False
        assert RefTopicLink().load({"_id": link._id}).descriptions["en"]["title"] == "T edited"
