"""What the old text and topic endpoints read once per request (`addresses.shared_lookups`: version rows, editions with
text, stored availability), and the topic links their statements filter. The database tests write a few rows to the
`text_model` test database, rolled back."""

import contextlib
import itertools

import pytest
from django.http import HttpResponse
from django.test import RequestFactory, override_settings
from psycopg2.extras import Json

from text_model import backend
from text_model.repository import availability, library_docs, text_content, topics, versions, write_unit
from text_model.repository.addresses import shared, shared_lookups
from text_model.tests.constraints_test import insert, lib  # noqa: F401 -- `lib` is a fixture

TITLE = "Test Work"
NONEMPTY = {"$exists": True, "$nin": versions.EMPTY_VALUES}


@pytest.fixture
def work(lib, monkeypatch):  # noqa: F811
    """The work of `lib` with two versions: a Hebrew one of its three segments, an English one of the first."""
    cur, ids = lib
    ids["english"] = ids["edition"]
    cur.execute("UPDATE edition SET direction = 'ltr' WHERE edition_id = %s", (ids["english"],))
    ids["hebrew"] = insert(cur, "edition", "edition_id", edition_key="zz-he|Hebrew Edition", title="Hebrew Edition",
                           language="he", direction="rtl")  # fmt: skip
    for edition in (ids["english"], ids["hebrew"]):
        insert(
            cur, "edition_work", edition_id=edition, work_id=ids["work"], is_primary_edition=edition == ids["hebrew"]
        )
    for i, chunk in enumerate(ids["chunks"], 1):
        insert(cur, "placement", structure_id=ids["structure"], node_id=ids["ja"], chunk_id=chunk, ordinal=i,
               address_numbers=[1 + i // 3, i])  # fmt: skip
        for edition in (ids["hebrew"], ids["english"])[: 2 if i == 1 else 1]:
            insert(cur, "chunk_edition", chunk_id=chunk, edition_id=edition, string_ids=[ids["string"]])
    monkeypatch.setattr(text_content, "_layouts", {})  # this structure is rolled back
    return cur, ids


@pytest.fixture
def unit_on_test_transaction(work, monkeypatch):
    """`write_unit` on the test's own transaction, which outlives the unit's commit and is rolled back by the test."""
    cur, _ids = work

    class Connection:
        closed = 0

        @staticmethod
        def cursor():
            return cur.connection.cursor()

        @staticmethod
        def commit():
            pass

        rollback = commit

    monkeypatch.setattr(write_unit, "_writer_connection", Connection)
    return write_unit.write_unit


class _Reader:
    def __init__(self, *answers):
        self.answers = list(answers)
        self.asked = []

    def fetch(self, _sql, params=()):
        self.asked.append(params)
        return self.answers.pop(0)


def shown(rows):
    return sorted((r.edition_id, r.work_id, r.priority, r.is_primary, sorted(r.doc.items(), key=str)) for r in rows)


# ---- the scope ---------------------------------------------------------------------------------------------------


def test_only_a_get_on_postgres_shares_its_lookups():
    seen = []
    view = backend.shares_lookups(lambda request: seen.append(shared() is not None) or HttpResponse())
    factory = RequestFactory()
    with override_settings(TEXT_STORAGE_BACKEND="postgres"):
        for method in ("get", "post", "delete"):
            view(getattr(factory, method)("/"))
    with override_settings(TEXT_STORAGE_BACKEND="mongo"):
        view(factory.get("/"))
    assert seen == [True, False, False, False]
    assert shared() is None


def test_the_scope_ends_with_an_exception():
    with contextlib.suppress(ValueError), shared_lookups():
        assert shared() is not None
        raise ValueError
    assert shared() is None


# ---- what is read once -------------------------------------------------------------------------------------------


def test_version_rows_are_read_once_and_each_reader_gets_its_own(work):
    cur, ids = work
    reader = library_docs.Reader(cur.connection)
    pins = [
        None,
        {"language": ["he"]},
        {"language": ["xx"]},
        {"direction": ["ltr"]},
        {"versionTitle": ["Test Edition"]},
    ]
    alone = [shown(versions.version_rows(reader, [TITLE], pinned=p)) for p in pins]
    assert [len(rows) for rows in alone] == [2, 1, 0, 1, 1]
    before = reader.statements
    with shared_lookups():
        for pinned, expected in zip(pins, alone, strict=True):
            rows = versions.version_rows(reader, [TITLE], pinned=pinned)
            assert shown(rows) == expected
            for row in rows:  # as the readers of a document do
                row.doc["title"] = "changed"
                assert row.doc.edition_id == row.edition_id and row.doc.work_id == ids["work"]
        assert versions.version_rows(reader, ["No Such Work"]) == versions.version_rows(reader, ["No Such Work"]) == []
    assert reader.statements == before + 2
    versions.version_rows(reader, [TITLE])
    assert reader.statements == before + 3


@pytest.mark.parametrize(("pinned", "statements"), [({"language": ["he"]}, 1), ({"versionTitle": ["Test Edition"]}, 2)])
def test_a_narrowed_read_of_versions_does_not_stand_for_all_of_them(work, pinned, statements):
    cur, _ids = work
    reader = library_docs.Reader(cur.connection)
    with shared_lookups():
        assert len(versions.version_rows(reader, [TITLE], pinned=pinned)) == 1
        assert len(versions.version_rows(reader, [TITLE])) == 2
    assert reader.statements == statements


def test_editions_with_text_asks_only_about_editions_not_asked_before(work):
    cur, ids = work
    reader = library_docs.Reader(cur.connection)
    layout = text_content.work_layout(reader, ids["work"])
    hebrew, english = ids["hebrew"], ids["english"]
    questions = [
        (key, condition, editions)
        for key in ("chapter.default.0", "chapter.default.1", "chapter.default.0.0", "chapter.default")
        for condition in (NONEMPTY, {"$exists": True, "$elemMatch": {"$nin": versions.EMPTY_VALUES}})
        if not (key == "chapter.default.0.0" and "$elemMatch" in condition)
        for editions in ([english], [hebrew, english], [hebrew], [])
    ]
    alone = [versions.editions_with_text(reader, layout, *q) for q in questions]
    assert versions.editions_with_text(reader, layout, "chapter.default.1", NONEMPTY, [hebrew, english]) == {hebrew}
    before = reader.statements
    with shared_lookups():
        assert [versions.editions_with_text(reader, layout, *q) for q in questions] == alone
    places = len(questions) // 4
    assert reader.statements == before + 2 * places  # one version, then the other
    with shared_lookups():
        versions.version_rows(reader, [TITLE])
        before = reader.statements
        assert [versions.editions_with_text(reader, layout, *q) for q in questions] == alone
    assert reader.statements == before + places  # every version of the work at once


def test_a_works_stored_state_is_read_once_and_its_dicts_are_copied(monkeypatch):
    from sefaria.model import library

    monkeypatch.setattr(library, "get_index", lambda title: object())
    content = {"_all": {"availableTexts": [[1, 0], [2]], "shape": [2, 1]}}
    reader = _Reader([(1, TITLE, None, True, None, True, content, "Test Work 1")])
    monkeypatch.setattr(library_docs, "Reader", lambda: reader)
    with shared_lookups():
        for projection in ({"content": 1}, {"content._all.availableTexts": 1}):
            (doc,) = availability.state_documents([TITLE], projection)
            assert doc["content"]["_all"]["availableTexts"] == [[1, 0], [2]]
            doc["content"]["_all"]["availableTexts"] = doc["content"]["_en"] = None  # as a refresh does
        (doc,) = availability.state_documents([TITLE])
        assert doc["content"] == {"_all": {"availableTexts": [[1, 0], [2]], "shape": [2, 1]}}
        assert (doc["first_section_ref"], doc["flags"]) == ("Test Work 1", {"enComplete": True})
    assert reader.asked == [([TITLE],)]


# ---- a write inside a scope --------------------------------------------------------------------------------------


@pytest.mark.parametrize("fails", [False, True])
def test_a_write_inside_a_scope_is_seen(work, unit_on_test_transaction, fails):
    cur, ids = work
    reader = library_docs.Reader(cur.connection)
    layout = text_content.work_layout(reader, ids["work"])

    def read():
        eds = [ids["hebrew"], ids["english"]]
        return (
            sorted(r.edition_title for r in versions.version_rows(reader, [TITLE])),
            versions.editions_with_text(reader, layout, "chapter.default.1", NONEMPTY, eds),
            [row[3] for row in availability._work_rows(reader, [TITLE])],
        )

    old = (["Hebrew Edition", "Test Edition"], {ids["hebrew"]}, [None])
    new = (["Hebrew Edition", "New Name"], {ids["hebrew"], ids["english"]}, [True])
    with shared_lookups():
        assert read() == read() == old
        with contextlib.suppress(RuntimeError), unit_on_test_transaction("test") as unit:
            assert read() == old
            unit.execute("UPDATE edition SET title = 'New Name' WHERE edition_id = %s", (ids["english"],))
            unit.execute(
                "INSERT INTO chunk_edition (chunk_id, edition_id, string_ids) VALUES (%s, %s, %s)",
                (ids["chunks"][2], ids["english"], [ids["string"]]),
            )
            unit.execute("UPDATE work SET is_complete_en = true WHERE work_id = %s", (ids["work"],))
            assert read() == new  # before the commit, on the unit's connection
            assert shared() is None
            if fails:
                raise RuntimeError
        # (nothing is really rolled back here: after a unit that fails, too, the scope reads the database again)
        before = reader.statements
        assert read() == new
        assert reader.statements == before + 3
        read()
        assert reader.statements == before + 3


# ---- topic links -------------------------------------------------------------------------------------------------

TOPICS = ("zz-one", "zz-two")
TYPES = ("zz-about", "zz-featuring")


@pytest.fixture
def topic_links(work, monkeypatch):
    cur, ids = work
    topic = {slug: insert(cur, "django_topics_topic", "topic_id", slug=slug) for slug in (*TOPICS, "zz-three")}
    kind = {
        slug: insert(cur, "topic_link_type", "topic_link_type_id", slug=slug, inverse_slug=f"{slug}-inverse")
        for slug in TYPES
    }
    for (a, b), t in itertools.product(itertools.permutations(topic, 2), TYPES):
        insert(cur, "topic_link", from_topic_id=topic[a], to_topic_id=topic[b], topic_link_type_id=kind[t])
    for n, (slug, t) in enumerate(itertools.product(topic, TYPES)):
        resource = insert(cur, "external_resource", "external_resource_id", kind="ref_topic_link")
        insert(cur, "ref_topic_link", external_resource_id=resource, topic_id=topic[slug], topic_link_type_id=kind[t],
               ranking_scores=Json({"pr": n}))  # fmt: skip
        insert(cur, "resource_target", external_resource_id=resource, resource_kind="ref_topic_link", role="anchor",
               sheet_id=n + 1)  # fmt: skip
    statements = []

    class Reader(library_docs.Reader):
        def __init__(self):
            super().__init__(cur.connection)

        def fetch(self, sql, params=()):
            rows = super().fetch(sql, params)
            statements.append((sql, len(rows)))
            return rows

    monkeypatch.setattr(library_docs, "Reader", Reader)
    return statements


def test_topic_link_queries_equal_every_link_matched(topic_links):
    one, two = TOPICS
    either = {"$or": [{"fromTopic": one}, {"toTopic": one}]}
    reader = topics.TopicLinkReader()
    every = reader.intra_documents() + reader.ref_documents("TRUE", ())
    ends = [
        either,
        {"$or": [{"fromTopic": one}, {"toTopic": two}]},
        {"$or": [{"toTopic": one}, {"toTopic": two}]},
        {"$or": [{"fromTopic": one}]},
        {"toTopic": one},
        {"toTopic": {"$in": [one, two]}},
        {"toTopic": one, **either},
        {"toTopic": two, **either},
        {"fromTopic": one},
        {"fromTopic": one, "toTopic": two},
    ]
    types = [{}, *({"linkType": t} for t in (*TYPES, "zz-none", {"$in": []}, {"$in": [TYPES[0]]}, {"$in": [*TYPES]},
                                             {"$ne": TYPES[0]}))]  # fmt: skip
    classes = [{}, {"class": "intraTopic"}, {"class": "refTopic"}, {"class": "other"}]
    found = 0
    for end, link_type, cls in itertools.product(ends, types, classes):
        query = {**end, **link_type, **cls}
        got = topics.TopicLinksCollection().find_documents(query)
        assert got == [d for d in every if topics.matches(d, query)], query
        found += len(got)
    assert found > 200


def test_a_topic_page_reads_the_refs_of_its_types_only(topic_links, monkeypatch):
    matched = []
    real = topics.matches
    monkeypatch.setattr(topics, "matches", lambda doc, query: matched.append(query) or real(doc, query))
    query = {"toTopic": "zz-one", "linkType": {"$in": ["zz-about"]}, "class": "refTopic"}
    assert len(topics.TopicLinksCollection().find_documents(query)) == 1
    assert [n for sql, n in topic_links if "FROM ref_topic_link l" in sql] == [1]
    assert matched == []


def test_get_topic_with_type_filters_equals_the_filtered_answer(monkeypatch):
    """`get_topic` asks for the refs of the types given, and takes the intra-topic links from a query of their own."""
    from sefaria.helper import topic as helper

    asked = []

    class Topic:
        def contents(self, **_kwargs):
            return {}

        def get_primary_title(self, _lang):
            return ""

        def title_is_transliteration(self, *_args):
            return False

        def link_set(self, _class="intraTopic", query_kwargs=None, **kwargs):
            asked.append((_class, query_kwargs, kwargs))
            return []

    monkeypatch.setattr(helper.Topic, "init", lambda _slug: Topic())
    by_id = {"sort": [("_id", 1)]}
    helper.get_topic(False, "zz", "english", ref_link_type_filters={"about"}, with_indexes=False)
    assert asked == [("intraTopic", None, by_id), ("refTopic", {"linkType": {"$in": ["about"]}}, by_id)]
    asked.clear()
    helper.get_topic(False, "zz", "english", ref_link_type_filters=set(), with_indexes=False)
    assert asked == [(None, None, {})]
