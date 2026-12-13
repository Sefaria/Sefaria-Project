"""
Write path and batch readers on Postgres that were the last to be ported (complete-model.md Decided 64):
``LegacyTextChunk.save``, ``migrate_to_complex_structure``, ``modify_many_texts_and_make_report``, ``resize_text``
(refused), ``clean_webpages`` / ``webpages_stats`` / the unfiltered ``WebPageSet``, a page of every link
(``LinkSet(limit=...)``, the page rank job), ``get_category_category_linkset``, the exports of ``sefaria/export.py``,
and the history records written outside ``History.save`` (sheet publications, a user merge).

Records are synthetic (``WPChar`` titles, ``wpchar-`` hosts and slugs; see write_path_support.py). A job that deletes
by a pattern over a whole table (``clean_webpages``) runs inside a unit of work that is rolled back.

Postgres only: these paths write or scan whole MongoDB collections on the other backend.
"""

import contextlib
import csv
import io
import json
import os

import pytest

import sefaria.model as model
import sefaria.tracker as tracker
from sefaria.helper import schema as schema_helper
from sefaria.helper import text as text_helper
from sefaria.model.legacy_text import LegacyTextChunk
from sefaria.model.tests import write_path_backends as backends
from sefaria.model.tests.write_path_support import (
    BACKEND,
    TEST_UID,
    TitleRegistry,
    make_simple_index,
    purge_resources,
    unique_host,
    vtitle,
)
from sefaria.model.tests.write_path_topics import topics_fixture  # noqa: F401 -- the fixture `topics`
from sefaria.model.webpage import WebPage, WebPageSet, clean_webpages, webpages_stats
from sefaria.system.exceptions import InputError

pytestmark = [
    pytest.mark.django_db,
    pytest.mark.skipif(BACKEND != "postgres", reason="these paths write or scan whole collections: Postgres only"),
]


class _Rollback(Exception):
    pass


@contextlib.contextmanager
def rolled_back():
    from text_model.repository.write_unit import write_unit

    try:
        with write_unit("test:rolled-back") as unit:
            yield unit
            raise _Rollback
    except _Rollback:
        pass


def _sql(sql, params=(), commit=False):
    conn = backends._conn()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall() if cur.description else None
        if commit:
            conn.commit()
        return rows
    finally:
        conn.close()


@pytest.fixture
def titles():
    reg = TitleRegistry()
    yield reg
    purge_resources()
    reg.purge()


# ---------------------------------------------------------------------------------------------------------------------
# text
# ---------------------------------------------------------------------------------------------------------------------


class TestLegacyTextChunkSave:
    def test_edit_of_an_existing_version_and_a_new_version(self, titles):
        title, he = titles.new("LegacySave")
        make_simple_index(title, he)
        vt = vtitle("LegacySave En")
        tracker.modify_text(TEST_UID, model.Ref(f"{title} 1"), vt, "en", ["a", "b"], direction="ltr")

        chunk = LegacyTextChunk(model.Ref(f"{title} 1:2"), "en", vt)
        assert chunk.text == "b"
        chunk.text = "b <b>edited</b>"
        chunk.save()
        assert model.Ref(f"{title} 1").text("en", vtitle=vt).text == ["a", "b <b>edited</b>"]

        unchanged = LegacyTextChunk(model.Ref(f"{title} 1:1"), "en", vt)
        assert unchanged.save() is False  # no change in text: nothing is written

        # a section the version does not have yet, padded as on MongoDB
        chunk = LegacyTextChunk(model.Ref(f"{title} 3"), "en", vt)
        chunk.text = ["x", "y"]
        chunk.save()
        assert model.Ref(title).text("en", vtitle=vt).text == [["a", "b <b>edited</b>"], [], ["x", "y"]]

        # a version that does not exist is created (legacy language "he": a right-to-left version)
        vt_he = vtitle("LegacySave He")
        chunk = LegacyTextChunk(model.Ref(f"{title} 1"), "he", vt_he)
        chunk.text = ["אחת", "שתים"]
        chunk.versionSource = "https://example.com/wpchar-legacy"
        chunk.save()
        version = model.Version().load({"title": title, "versionTitle": vt_he})
        assert (version.language, version.direction, version.versionSource) == (
            "he", "rtl", "https://example.com/wpchar-legacy",
        )  # fmt: skip
        assert model.Ref(f"{title} 1").text("he", vtitle=vt_he).text == ["אחת", "שתים"]
        assert model.VersionState(title).state_node(model.Ref(title).index_node).get_available_counts("he")


def _two_node_schema(title, he):
    def node(key, he_key):
        return {
            "nodeType": "JaggedArrayNode", "key": key, "depth": 1, "sectionNames": ["Paragraph"],
            "addressTypes": ["Integer"],
            "titles": [{"lang": "en", "text": key, "primary": True}, {"lang": "he", "text": he_key, "primary": True}],
        }  # fmt: skip

    return {
        "nodeType": "SchemaNode", "key": title,
        "titles": [{"lang": "en", "text": title, "primary": True}, {"lang": "he", "text": he, "primary": True}],
        "nodes": [node("Alpha", "אלפא"), node("Beta", "ביתא")],
    }  # fmt: skip


class TestMigrateToComplexStructure:
    def test_text_and_what_points_at_it_follow_the_mapping(self, topics):
        title, he = topics.titles.new("Migrate")
        make_simple_index(title, he)
        vt, vt_he = vtitle("Migrate En"), vtitle("Migrate He")
        for chapter, text in ((1, ["a1", "a2", "a3"]), (2, ["b1", "b2"]), (3, ["dropped"])):
            tracker.modify_text(TEST_UID, model.Ref(f"{title} {chapter}"), vt, "en", text, direction="ltr")
        tracker.modify_text(TEST_UID, model.Ref(f"{title} 2"), vt_he, "he", ["ב", "ג"], direction="rtl")
        model.Link({"refs": [f"{title} 1:2", "Genesis 1:1"], "type": "x"}).save()
        model.Note({"text": "n", "public": True, "owner": TEST_UID, "ref": f"{title} 2:1", "type": "note"}).save()
        model.Note({"text": "r", "public": True, "owner": TEST_UID, "ref": f"{title} 1:1-2", "type": "note"}).save()
        topic = topics.topic("migrate")
        topics.ref_link(topic, f"{title} 2:2")
        model.VersionState(title).set_flag("enComplete", True).save()
        version_id = model.Version().load({"title": title, "versionTitle": vt})._id
        work_id = _sql("SELECT work_id FROM work WHERE title = %s", (title,))[0][0]
        chunks = _sql("SELECT count(*) FROM chunk WHERE work_id = %s", (work_id,))[0][0]

        out = schema_helper.migrate_to_complex_structure(
            title, _two_node_schema(title, he), {f"{title} 1": f"{title}, Alpha", f"{title} 2": f"{title}, Beta"}
        )

        assert out == {"moved": 5, "removed": 1}
        index = model.library.get_index(title)
        assert index.is_complex() and [n.key for n in index.nodes.children] == ["Alpha", "Beta"]
        assert model.Ref(f"{title}, Alpha").text("en", vtitle=vt).text == ["a1", "a2", "a3"]
        assert model.Ref(f"{title}, Beta").text("en", vtitle=vt).text == ["b1", "b2"]
        assert model.Ref(f"{title}, Beta").text("he", vtitle=vt_he).text == ["ב", "ג"]
        with pytest.raises(InputError):
            model.Ref(f"{title} 3:1")
        # the same work, the same version, the same chunks (less the one no mapping names)
        assert _sql("SELECT work_id FROM work WHERE title = %s", (title,))[0][0] == work_id
        assert model.Version().load({"title": title, "versionTitle": vt})._id == version_id
        assert _sql("SELECT count(*) FROM chunk WHERE work_id = %s", (work_id,))[0][0] == chunks - 1
        # what points at the text followed it by key
        assert [link.refs for link in model.LinkSet(model.Ref(f"{title}, Alpha 2"))] == [
            ["Genesis 1:1", f"{title}, Alpha 2"]
        ]
        assert [link.ref for link in model.RefTopicLinkSet({"toTopic": topic.slug})] == [f"{title}, Beta 2"]
        assert model.HistorySet({"ref": {"$regex": f"^{title}, Alpha"}}).count() == 3
        assert model.HistorySet({"ref": {"$regex": f"^{title}, Beta"}}).count() == 4
        assert model.VersionState(title).get_flag("enComplete") is True
        # the records that stay in MongoDB had their refs rewritten from each chunk's old ref to its new one
        assert model.NoteSet({"ref": f"{title}, Beta 1"}).count() == 1
        assert model.NoteSet({"ref": f"{title}, Alpha 1-2"}).count() == 1
        assert model.NoteSet({"ref": {"$regex": f"^{title} \\\\d"}}).count() == 0
        # the alias the old structure was read under is gone
        with pytest.raises(InputError):
            model.Ref(f"Simple {title} 1:1")

    def test_a_range_of_segments_and_a_deeper_node(self, titles):
        title, he = titles.new("MigrateRange")
        make_simple_index(title, he)
        vt = vtitle("MigrateRange En")
        tracker.modify_text(TEST_UID, model.Ref(f"{title} 1"), vt, "en", ["a", "b", "c", "d"], direction="ltr")
        schema = _two_node_schema(title, he)
        schema["nodes"][1].update({"depth": 2, "sectionNames": ["Chapter", "Paragraph"],
                                   "addressTypes": ["Integer", "Integer"]})  # fmt: skip

        schema_helper.migrate_to_complex_structure(
            title, schema, {f"{title} 1:1-2": f"{title}, Alpha", f"{title} 1:3-4": f"{title}, Beta"}
        )

        # a range is counted from 1 in its new node; a node deeper than the text wraps it in a first section
        assert model.Ref(f"{title}, Alpha").text("en", vtitle=vt).text == ["a", "b"]
        assert model.Ref(f"{title}, Beta").text("en", vtitle=vt).text == [["c", "d"]]

    def test_refusals(self, titles):
        title, he = titles.new("MigrateRefused")
        make_simple_index(title, he)
        vt = vtitle("MigrateRefused En")
        tracker.modify_text(TEST_UID, model.Ref(f"{title} 1"), vt, "en", ["a", "b"], direction="ltr")
        tracker.modify_text(TEST_UID, model.Ref(f"{title} 2"), vt, "en", ["c"], direction="ltr")
        schema = _two_node_schema(title, he)
        with pytest.raises(InputError, match="range of segments inside one section"):
            schema_helper.migrate_to_complex_structure(title, schema, {f"{title} 1-2": f"{title}, Alpha"})
        # two sections mapped to one place: refused, and nothing of the conversion is kept
        with pytest.raises(InputError, match="two segments at the same place"):
            schema_helper.migrate_to_complex_structure(
                title, schema, {f"{title} 1": f"{title}, Alpha", f"{title} 2": f"{title}, Alpha"}
            )
        model.library.refresh_index_record_in_cache(model.Index().load({"title": title}))
        assert not model.library.get_index(title).is_complex()
        assert model.Ref(title).text("en", vtitle=vt).text == [["a", "b"], ["c"]]


class TestRawTextHelpers:
    def test_modify_many_texts_rewrites_changed_cells_through_the_model(self, titles):
        title, he = titles.new("ModifyMany")
        make_simple_index(title, he)
        vt = vtitle("ModifyMany En")
        tracker.modify_text(TEST_UID, model.Ref(f"{title} 1"), vt, "en", ["one fish", "two", "red fish"],
                            direction="ltr")  # fmt: skip
        history = model.HistorySet({"ref": {"$regex": f"^{title} "}}).count()

        report = text_helper.modify_many_texts_and_make_report(
            lambda s: (s.replace("fish", "bird"), s.count("fish")), versions_query={"title": title}
        )

        rows = list(csv.reader(io.StringIO(report.decode("utf-8"))))
        assert rows == [["index", "versionTitle", "replaces number"], [title, vt, "2"]]
        assert model.Ref(f"{title} 1").text("en", vtitle=vt).text == ["one bird", "two", "red bird"]
        # as the raw write on MongoDB: no history record
        assert model.HistorySet({"ref": {"$regex": f"^{title} "}}).count() == history

    def test_resize_text_is_refused_with_the_helper_to_use(self, titles):
        from text_model.repository.mongo_face import PostgresWriteNotImplemented

        title, he = titles.new("Resize")
        make_simple_index(title, he)
        with pytest.raises(PostgresWriteNotImplemented, match="change_node_structure"):
            text_helper.resize_text(title, ["Chapter", "Verse", "Comment"])


# ---------------------------------------------------------------------------------------------------------------------
# webpages
# ---------------------------------------------------------------------------------------------------------------------


@pytest.fixture
def book(titles):
    title, he = titles.new("JobsBook")
    make_simple_index(title, he)
    tracker.modify_text(TEST_UID, model.Ref(f"{title} 1"), vtitle("JobsBook En"), "en", ["one", "two"],
                        direction="ltr")  # fmt: skip
    return title


class TestWebpageJobs:
    def test_clean_webpages(self, book, capsys):
        host = unique_host()
        good, bad = f"https://{host}/good", f"https://{host}/bad"
        WebPage({"url": good, "title": "WPChar good", "refs": [f"{book} 1:1"]}).save()
        WebPage({"url": bad, "title": "WPChar Page Not Found", "refs": [f"{book} 1:2"]}).save()
        total = WebPageSet().count()

        clean_webpages(test=True)  # lists, deletes nothing
        printed = capsys.readouterr().out
        assert bad in printed and good not in printed and "pages would be deleted" in printed
        assert WebPageSet().count() == total

        with rolled_back():
            clean_webpages(test=False)
            assert WebPage().load(bad) is None
            assert WebPage().load(good) is not None
            assert WebPageSet().count() < total
        assert WebPage().load(bad) is not None and WebPageSet().count() == total

    def test_stats_and_pages_of_every_webpage(self, book):
        host = unique_host()
        for name in ("a", "b"):
            WebPage({"url": f"https://{host}/{name}", "title": "WPChar T", "refs": [f"{book} 1:1"]}).save()
        total = _sql("SELECT count(*) FROM webpage")[0][0]

        pages, links, years = webpages_stats()
        assert pages == total == WebPageSet().count()
        assert (
            0 < links <= _sql("SELECT count(*) FROM resource_target rt JOIN webpage USING (external_resource_id)")[0][0]
        )
        assert years[0] >= 2 and sum(years.values()) <= total

        # the cron job's paging: `limit` documents from `skip`, in id order, without building the rest
        first = WebPageSet(limit=3, skip=0).array()
        second = WebPageSet(limit=3, skip=3).array()
        assert len(first) == len(second) == 3
        assert [p._id for p in first + second] == sorted(p._id for p in first + second)
        last = WebPageSet(limit=2, skip=total - 2).array()
        assert sorted(p.url for p in last) == [f"https://{host}/a", f"https://{host}/b"]


# ---------------------------------------------------------------------------------------------------------------------
# links
# ---------------------------------------------------------------------------------------------------------------------


class TestLinkReaders:
    def test_a_page_of_every_link(self, book):
        model.Link({"refs": [f"{book} 1:1", "Genesis 1:1"], "type": "x"}).save()
        total = _sql("SELECT count(*) FROM link")[0][0]
        assert model.LinkSet().count() == total
        page = model.LinkSet(limit=4, page=0).array()
        assert [link._id for link in page] == [r[0] for r in _sql("SELECT link_id FROM link ORDER BY link_id LIMIT 4")]
        assert all(len(link.refs) == 2 for link in page)
        last = model.LinkSet(limit=5, page=(total - 1) // 5).array()
        assert [f"{book} 1:1" in link.refs for link in last][-1] is True
        assert model.LinkSet(limit=5, page=total // 5 + 1).array() == []
        from text_model.repository.mongo_face import UnsupportedQuery

        with pytest.raises(UnsupportedQuery):  # every link at once is not a set to build
            model.LinkSet().array()

    def test_page_rank_graph_reads_every_link_in_pages(self, book, monkeypatch):
        """`init_pagerank_graph()` pages through `LinkSet()`; here over the first links only."""
        from sefaria import pagesheetrank

        real = model.LinkSet

        class FirstLinks(real):
            def __init__(self, query_or_ref=None, page=0, limit=0):
                super().__init__(query_or_ref, page=page, limit=min(limit, 200) if page == 0 else 1)

            def array(self):
                return super().array() if self.skip == 0 else []

        monkeypatch.setattr(pagesheetrank, "LinkSet", FirstLinks)
        graph, cats = pagesheetrank.init_pagerank_graph()
        assert len(graph) > 0 and len(cats) > 0

    def test_category_category_linkset_is_counted_by_the_ends(self):
        from sefaria.model.link import get_category_category_linkset
        from text_model.repository.links import LinksQuery

        found = get_category_category_linkset("Tosefta", "Mishnah")
        assert isinstance(found.query, LinksQuery)
        count = found.count()
        assert count > 0
        sample = get_category_category_linkset("Tosefta", "Mishnah").array()
        assert len(sample) == count
        titles = [set(model.library.get_indexes_in_corpus(c) or model.library.get_indexes_in_category(c))
                  for c in ("Tosefta", "Mishnah")]  # fmt: skip
        for link in sample[:200]:
            books = {model.Ref(r).index.title for r in link.refs}
            assert books & titles[0] and books & titles[1]
        # the same category twice: the first ref in it and the second ref in it
        both = get_category_category_linkset("Megillot" if False else "Tosefta", "Tosefta")
        assert both.count() == len(both.array())


# ---------------------------------------------------------------------------------------------------------------------
# export
# ---------------------------------------------------------------------------------------------------------------------


class TestExport:
    def test_texts_merged_texts_and_links(self, book, tmp_path, monkeypatch):
        from sefaria import export
        from text_model.repository import links as links_repository

        tracker.modify_text(TEST_UID, model.Ref(f"{book} 2"), vtitle("JobsBook Other"), "en", ["three"],
                            direction="ltr")  # fmt: skip
        model.Link({"refs": [f"{book} 1:1", "Genesis 1:1"], "type": "x"}).save()
        monkeypatch.setattr(export, "SEFARIA_EXPORT_PATH", str(tmp_path))

        # every version document, one work at a time, with its text
        documents = export._all_version_documents()
        first = next(documents)
        assert {"title", "versionTitle", "language"} <= set(first) and first["chapter"] is not None
        documents.close()

        # the versions of the fixture work, in every format, and its merged text
        for doc in model.Version._collection().find({"title": book}):
            export.write_text_doc_to_disk(export.prepare_text_for_export(doc))
        export.write_text_doc_to_disk(export.prepare_merged_text_for_export(book, lang="en"))
        base = tmp_path / "json" / "Liturgy" / book / "English"
        assert sorted(p.name for p in base.iterdir()) == sorted(
            [f"{vtitle('JobsBook En')}.json", f"{vtitle('JobsBook Other')}.json", "merged.json"]
        )
        merged = json.loads((base / "merged.json").read_text())
        assert merged["text"] == [["one", "two"], ["three"]]
        assert sorted(v[0] for v in merged["versions"]) == sorted([vtitle("JobsBook En"), vtitle("JobsBook Other")])
        assert book in export.Version._collection().find({}, {"title": 1}).distinct("title")

        # the links export, over the last links only (the whole table is 5 million rows)
        total = _sql("SELECT count(*) FROM link")[0][0]
        last_ids = [r[0] for r in _sql("SELECT link_id FROM link ORDER BY link_id DESC LIMIT 300")]
        reader = links_repository.LinkReader()
        monkeypatch.setattr(
            links_repository, "iter_link_documents", lambda: iter(reader.documents(reader.load(sorted(last_ids))))
        )
        export.export_links()
        with open(os.path.join(tmp_path, "links", "links0.csv"), encoding="utf-8") as f:
            rows = list(csv.reader(f))
        assert rows[0][:3] == ["Citation 1", "Citation 2", "Conection Type"]
        assert ["Genesis 1:1", f"{book} 1:1", "x", "Genesis", book, "Tanakh", "Liturgy"] in rows
        assert os.path.exists(os.path.join(tmp_path, "links", "links_by_book.csv"))
        # and the stream itself: batches in id order, never more than one batch held
        del monkeypatch
        stream = [d["_id"] for d in links_repository.LinkReader().documents(
            links_repository.LinkReader().load(sorted(last_ids)[:5]))]  # fmt: skip
        assert stream == sorted(last_ids)[:5] and total >= 300

    def test_link_stream_batches(self):
        from text_model.repository.links import iter_link_documents

        got = [d["_id"] for d in iter_link_documents(batch_size=7, limit=20)]
        assert got == [r[0] for r in _sql("SELECT link_id FROM link ORDER BY link_id LIMIT 20")]


# ---------------------------------------------------------------------------------------------------------------------
# history written outside History.save
# ---------------------------------------------------------------------------------------------------------------------


class TestHistoryRecords:
    def test_sheet_publication_and_user_merge(self):
        from sefaria import history
        from text_model.repository.write_history import reassign_user

        sheet_id, other = 987654397, TEST_UID + 1
        where = "entity_type = 'sheet' AND user_id IN (%s, %s)"
        try:
            history.record_sheet_publication(sheet_id, TEST_UID)
            query = {"rev_type": "publish sheet", "sheet": sheet_id}
            found = list(model.History._collection().find(query))
            assert [(d["user"], d["sheet"]) for d in found] == [(TEST_UID, sheet_id)]

            assert reassign_user(TEST_UID, other) >= 1  # (merge_user_accounts: the history follows the user)
            assert [d["user"] for d in model.History._collection().find(query)] == [other]

            history.delete_sheet_publication(sheet_id, TEST_UID)  # not this user's any more: nothing to delete
            assert len(list(model.History._collection().find(query))) == 1
            history.delete_sheet_publication(sheet_id, other)
            assert list(model.History._collection().find(query)) == []
        finally:
            _sql(f"DELETE FROM change_log WHERE {where}", (TEST_UID, other), commit=True)  # noqa: S608

    def test_recent_text_history_is_read_through_the_face(self, book):
        from datetime import datetime, timedelta

        query = {"date": {"$gt": datetime.now() - timedelta(days=1)}, "rev_type": {"$in": ["add text", "edit text"]}}
        refs = {(a.get("ref"), a.get("version")) for a in model.History._collection().find(query)}
        assert (f"{book} 1:1", vtitle("JobsBook En")) in refs

    def test_stale_version_states_cannot_exist(self):
        from sefaria.clean import remove_old_counts

        assert remove_old_counts() is None  # nothing to scan: a state is a row of its work
