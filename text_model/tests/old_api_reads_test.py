"""The reads behind the old `/api/links`, `/api/related`, `/api/calendars` and `/api/terms` on Postgres:
only what those answers show is read, and the answers stay those of the full documents. The database tests write a few rows
to the `text_model` test database, rolled back."""

import random
import re

import pytest
from psycopg2.extras import Json

from text_model.repository import api_links, library_docs, links, mongo_face, topics
from text_model.repository.addresses import AddressResolver, Placement, RefAddress, shared, shared_lookups
from text_model.repository.links import End, LinkReader, _covers_one, _same_start
from text_model.tests.constraints_test import insert, lib  # noqa: F401 -- `lib` is a fixture


class _Reader:
    """Answers each statement with the next of `answers`, and keeps the statements."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.sql = []

    def fetch(self, sql, params=()):
        self.sql.append((sql, params))
        return self.answers.pop(0) if self.answers else []


# ---- terms ---------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("query", "asked"),
    [
        ({"scheme": "Parasha", "titles": {"$elemMatch": {"text": "Noach"}}}, ("Parasha", ["Noach"])),
        ({"scheme": "Parasha"}, ("Parasha", None)),
        ({"titles.text": "Noach"}, (None, ["Noach"])),
        ({"titles.text": {"$in": ["Noach", "Bo"]}}, (None, ["Noach", "Bo"])),
        ({"titles": {"$elemMatch": {"text": "Noach", "lang": "en"}}}, (None, ["Noach"])),
    ],
)
def test_a_term_query_builds_only_the_terms_it_can_match(monkeypatch, query, asked):
    calls = []
    monkeypatch.setattr(library_docs, "term_names", lambda reader, *args: calls.append(args) or ["N"])
    assert mongo_face._pinned_names(None, query) == ["N"]
    assert calls == [asked]


@pytest.mark.parametrize(
    "query", [{}, {"scheme": None}, {"scheme": {"$exists": True}}, {"titles": {"$elemMatch": {"lang": "en"}}}]
)
def test_other_term_queries_build_every_term(query):
    assert mongo_face._pinned_names(None, query) is None


def test_a_term_that_is_no_translation_does_not_scan_the_titles():
    reader = _Reader([(1, "Rashi", None, None)], [(1, "en", "Rashi", True, None)], [], [])
    docs = library_docs.term_documents(reader, ["Rashi"])
    assert [(d["name"], len(d["titles"])) for d in docs] == [("Rashi", 1)]
    assert not any("term_translation_name = ANY" in sql for sql, _ in reader.sql)


def test_pinned_term_reads_equal_the_whole_build_filtered(lib):  # noqa: F811
    cur, _ids = lib
    reader = library_docs.Reader(cur.connection)
    scheme = insert(cur, "term_scheme", "term_scheme_id", name="ZZ Scheme")
    for name, scheme_id in (("ZZ One", scheme), ("ZZ Two", scheme), ("ZZ Three", None)):
        term = insert(cur, "term", "term_id", name=name, term_scheme_id=scheme_id)
        insert(cur, "title", term_id=term, language="en", title_text=name, is_primary=True)
        insert(cur, "title", term_id=term, language="he", title_text="זז", is_primary=True)
    insert(cur, "term_translation", name="ZZ Word")
    insert(cur, "title", term_translation_name="ZZ Word", language="en", title_text="ZZ Word", is_primary=True)
    insert(cur, "title", term_translation_name="ZZ Word", language="he", title_text="זז", is_primary=True)
    every = library_docs.term_documents(reader)
    for query, count in (
        ({"scheme": "ZZ Scheme"}, 2),
        ({"scheme": "ZZ Scheme", "titles": {"$elemMatch": {"text": "ZZ Two"}}}, 1),
        ({"scheme": "ZZ Scheme", "titles": {"$elemMatch": {"text": "ZZ Three"}}}, 0),
        ({"titles.text": "זז"}, 4),
        ({"titles.text": "ZZ Word"}, 1),
        ({"name": "ZZ Word"}, 1),
        ({"titles.text": "ZZ Nothing"}, 0),
    ):
        names = mongo_face._pinned_names(reader, query)
        pinned = [d for d in library_docs.term_documents(reader, names) if mongo_face.matches(d, query)]
        assert pinned == [d for d in every if mongo_face.matches(d, query)]
        assert len(pinned) == count


# ---- what several collections ask about one ref ----------------------------------------------------------------------


class _Index:
    title = "Test Work"


class _Ref:
    index = _Index()

    def __init__(self, tref="Test Work 1:1"):
        self.tref = tref

    def __hash__(self):
        return hash(self.tref)

    def __eq__(self, other):
        return self.tref == other.tref

    def is_sheet(self):
        return False


def test_a_ref_is_resolved_once_while_lookups_are_shared(monkeypatch):
    asked = []
    monkeypatch.setattr(
        AddressResolver, "_resolve_many", lambda self, orefs: asked.append([o.tref for o in orefs]) or list(orefs)
    )
    resolver = AddressResolver(object())
    a, b = _Ref("a"), _Ref("b")
    with shared_lookups():
        assert resolver.resolve_many([a, a]) == [a, a]
        with shared_lookups():
            assert AddressResolver(object()).resolve_many([b, a]) == [b, a]
        assert resolver.resolve(b) == b
    assert asked == [["a"], ["b"]]
    assert shared() is None
    resolver.resolve(a)
    assert asked[2:] == [["a"]]


def test_shared_hits_equal_the_hits_of_each_kind(lib):  # noqa: F811
    cur, ids = lib
    chunk = ids["chunks"][0]
    expected = {}
    for kind in (*topics.SHARED_KINDS, "webpage"):
        for target in ({"chunk_id": chunk}, {"chunk_id": ids["chunks"][1]}):
            resource = insert(cur, "external_resource", "external_resource_id", kind=kind)
            insert(cur, "resource_target", external_resource_id=resource, resource_kind=kind, role="anchor", **target)
            expected.setdefault(kind, []).append(resource)
    placement = Placement(chunk, ids["ja"], (1, 1), 1)
    address = RefAddress("Test Work 1:1", "segment", ids["work"], ids["structure"], ids["ja"], (placement,))

    class Resolver:
        def resolve_many(self, orefs):
            return [address for _ in orefs]

    def hits(kind, reader):
        return topics.TargetHits(reader, Resolver(), kind).for_refs([_Ref()])

    alone = {kind: hits(kind, library_docs.Reader(cur.connection)) for kind in expected}
    assert alone == {kind: found[:1] for kind, found in expected.items()}
    reader = library_docs.Reader(cur.connection)
    with shared_lookups():
        assert {kind: hits(kind, reader) for kind in expected} == alone
    # one statement for the shared kinds, one for the web pages, and one per kind for the targets kept as written
    assert reader.statements == 2 + len(expected)


# ---- links ----------------------------------------------------------------------------------------------


def test_covers_one_ignores_an_anchor_in_a_gap():
    def anchor(kind, lo=None, hi=None):
        return End(0, None, 5, kind, 1, lo, hi, None, None, None, 1, None)

    assert _covers_one(anchor("range", 3, 9), [1, 5, 20])
    assert _covers_one(anchor("section", 20, 30), [1, 5, 20])
    assert not _covers_one(anchor("range", 6, 19), [1, 5, 20])
    assert not _covers_one(anchor("range", 21, 30), [1, 5, 20])
    assert _covers_one(anchor("node"), [1])


def test_same_start():
    assert _same_start("Zohar", "Zohar, Bereshit") and _same_start("Genesis 1:1", "Genesis")
    assert not _same_start("Exodus 1", "Genesis")


@pytest.fixture
def linked(lib):  # noqa: F811
    """Two works of 12 segments in one section, linked by chunks, ranges, sections and whole nodes."""
    cur, ids = lib
    works = {}
    for title in ("Test Work", "Other Work"):
        if title == "Test Work":
            work, structure, root, ja = ids["work"], ids["structure"], ids["root"], ids["ja"]
        else:
            work = insert(cur, "work", "work_id", title=title)
            structure = insert(cur, "structure", "structure_id", work_id=work, kind="complete", is_canonical=True)
            root = insert(cur, "node", "node_id", structure_id=structure, kind="schema", node_key=title)
            insert(cur, "schema_node", node_id=root)
            ja = insert(cur, "node", "node_id", structure_id=structure, parent_id=root, kind="jagged_array",
                        node_key="default", is_default=True)  # fmt: skip
            insert(cur, "jagged_array_node", node_id=ja, depth=2)
        chunks = [insert(cur, "chunk", "chunk_id", work_id=work) for _ in range(12)]
        for i, c in enumerate(chunks, 1):
            insert(cur, "placement", structure_id=structure, node_id=ja, chunk_id=c, ordinal=i, address_numbers=[1, i])
        works[title] = {"structure": structure, "root": root, "ja": ja, "chunks": chunks, "work": work}
    cur.execute("UPDATE edition SET direction = 'ltr' WHERE edition_id = %s", (ids["edition"],))
    for c in works["Other Work"]["chunks"][:4]:
        insert(cur, "chunk_edition", chunk_id=c, edition_id=ids["edition"], string_ids=[ids["string"]])

    def span(title, kind, first, last):
        w = works[title]
        cur.execute(
            "INSERT INTO anchor (kind, structure_id, start_chunk_id, end_chunk_id, ordinal_range) "
            "VALUES (%s, %s, %s, %s, int8range(%s, %s, '[]')) RETURNING anchor_id",
            (kind, w["structure"], w["chunks"][first - 1], w["chunks"][last - 1], first, last),
        )
        return {"anchor_id": cur.fetchone()[0]}

    def node(title):
        w = works[title]
        return {
            "anchor_id": insert(cur, "anchor", "anchor_id", kind="node", structure_id=w["structure"], node_id=w["root"])
        }

    def seg(title, n):
        return {"chunk_id": works[title]["chunks"][n - 1]}

    t, o = "Test Work", "Other Work"
    whole, section = node(t), span(t, "section", 1, 12)
    pairs = [
        (seg(t, 1), seg(o, 1)),
        (seg(o, 5), seg(t, 1)),  # no text in the other end
        (span(t, "range", 1, 3), span(o, "range", 1, 4)),
        (span(o, "range", 3, 6), seg(t, 1)),
        (whole, seg(o, 2)),
        (seg(o, 3), whole),
        (section, seg(o, 4)),
        (seg(o, 1), section),
        (seg(t, 1), node(o)),
        (seg(t, 11), seg(t, 1)),  # "Test Work 1:11" starts with "Test Work 1:1"
        (seg(t, 7), seg(t, 1)),
        (span(t, "range", 10, 12), seg(t, 1)),  # as above, by its segments only
        (span(t, "range", 6, 8), seg(t, 1)),
    ]
    commentary = insert(cur, "link_type", "link_type_id", slug="zz-commentary")
    essay = insert(cur, "link_type", "link_type_id", slug="essay")
    for i, pair in enumerate(pairs):
        extra = {"link_type_id": commentary, "inline_marker": Json({"data-order": "1"})} if i == 0 else {}
        link = insert(cur, "link", "link_id", **extra)
        for position, target in enumerate(pair):
            insert(cur, "link_end", link_id=link, position=position, **target)
    for pair in ((seg(t, 1), seg(o, 6)), (seg(o, 7), seg(t, 1))):
        link = insert(cur, "link", "link_id", link_type_id=essay)
        for position, target in enumerate(pair):
            end = insert(cur, "link_end", "link_end_id", link_id=link, position=position, **target)
            insert(
                cur, "link_end_detail", link_end_id=end, edition_selector=f"ALL {position}", display_text_en="Essay",
                display_text_he="מאמר",
            )  # fmt: skip
    return cur, works


@pytest.mark.parametrize("segments", [[1], [2, 3], list(range(1, 13))])
@pytest.mark.parametrize("show", ["all", "segments"])
def test_client_links_equal_the_full_documents(linked, monkeypatch, segments, show):
    from text_model.repository import addresses

    cur, works = linked
    monkeypatch.setattr(addresses, "_NODE_ROWS", {})  # these nodes and types are rolled back
    monkeypatch.setattr(links, "_TYPE_SLUGS", {})
    w = works["Test Work"]
    address = RefAddress(
        "",
        "range",
        w["work"],
        w["structure"],
        w["ja"],
        tuple(Placement(w["chunks"][i - 1], w["ja"], (1, i), i) for i in segments),
    )
    monkeypatch.setattr(LinkReader, "address", lambda self, oref: address)
    if len(segments) == 1:
        in_ref = lambda tref: tref.startswith("Test Work 1:1")  # noqa: E731
    else:
        in_ref = lambda tref: bool(re.match(rf"Test Work 1:({'|'.join(map(str, segments))})$", tref))  # noqa: E731

    def shows_anchor(ref):
        return show == "all" or bool(re.search(r":\d+$", ref))

    def shows_source(ref):
        return show == "all" or ref != "Other Work"

    full = LinkReader(cur.connection)
    expected = []
    for doc in full.documents(full.rows_for_ref(_Ref())):
        pos = 0 if any(in_ref(t) for t in doc["expandedRefs0"]) else 1
        near, far = doc["refs"][pos], doc["refs"][1 - pos]
        if not shows_anchor(near) or not shows_source(far):
            continue
        essay = None
        if "versions" in doc:
            ends = [
                (v["title"], text["en"], text["he"])
                for v, text in zip(doc["versions"], doc["displayedText"], strict=True)
            ]
            essay = (ends[pos], ends[1 - pos])
        has_en = "en" in doc["availableLangs"][1 - pos]
        expected.append(
            (doc["_id"], doc["type"], doc.get("inline_reference"), near, doc[f"expandedRefs{pos}"], far, has_en, essay)
        )
    lean = LinkReader(cur.connection)
    got = lean.client_links(_Ref(), in_ref, shows_anchor, shows_source)
    assert got == expected
    if show == "all":
        assert len(got) >= 5 and any(has_en for *_, has_en, _essay in got)
    if 1 in segments:
        assert not all(has_en for *_, has_en, _essay in got)
        assert {slug for _id, slug, *_ in got} == {"", "zz-commentary", "essay"}
        assert any(marker for _id, _slug, marker, *_ in got)
        essays = [essay for *_, essay in got if essay]
        assert {near[0] for near, _far in essays} == {"ALL 0", "ALL 1"}


def test_a_link_is_read_as_one_row_and_types_once_per_process(monkeypatch):
    address = RefAddress("", "segment", 1, 1, 1, (Placement(7, 1, (1, 1), 1),))
    monkeypatch.setattr(LinkReader, "address", lambda self, oref: address)
    monkeypatch.setattr(links, "_TYPE_SLUGS", {})
    monkeypatch.setattr(
        AddressResolver, "refs_for", lambda self, chunks, anchors: ({c: f"Test Work 1:{c}" for c in chunks}, {})
    )
    rows = [(2, 5, 1, 7, None, 9, None, None), (1, None, 0, 7, None, 8, None, None)]
    for types in (1, 0):
        reader = LinkReader(object())
        answers = [list(rows)] + [[(5, "commentary")]] * types + [[(8, True, True), (9, True, False)]]
        reader.reader = _Reader(*answers)
        got = reader.client_links(_Ref(), lambda t: t == "Test Work 1:7", bool, bool)
        assert [(i, slug, near, far, en) for i, slug, _m, near, _x, far, en, _e in got] == [
            (1, "", "Test Work 1:7", "Test Work 1:8", True),
            (2, "commentary", "Test Work 1:7", "Test Work 1:9", False),
        ]
        asked = [sql for sql, _params in reader.reader.sql]
        assert asked == [links.CLIENT_LINKS_SQL] + [links.LINK_TYPES_SQL] * types + [links.CHUNK_DIRECTIONS_SQL]


# ---- /api/tm/links: a page of a list ---------------------------------------------------------------------------------


class _ListRead:
    """What `_page` asks of a RefLinks, from links whose source is known."""

    def __init__(self):
        self.named = 0

    @staticmethod
    def anchor_verse(link):
        return link.segments[0]

    in_title_order = api_links.RefLinks.in_title_order

    def name_sources(self, asked):
        self.named += len(asked)
        return {link.link_id: link.source for link in asked}


@pytest.mark.parametrize("hebrew", [False, True])
def test_a_page_of_links_is_the_slice_of_the_sorted_list(monkeypatch, hebrew):
    from sefaria import model
    from text_model.api import links as api

    titles = {"Alpha": "ב", "Alpha Two": "ב ב", "Beta": "א", "Gamma": "ג", "Delta": ""}

    class Index:
        def __init__(self, title):
            self.title = title

        def get_title(self, lang):
            return titles[self.title]

    class HebrewRef:
        def __init__(self, tref):
            self.tref = tref

        def he_normal(self):
            title, address = self.tref.rsplit(" ", 1)
            return f"{titles[title]} {address}"

    monkeypatch.setattr(model.library, "get_index", Index)
    monkeypatch.setattr(model, "Ref", HebrewRef)
    rng = random.Random(3)
    listed = []
    for i in range(200):
        title, a, b = rng.choice(list(titles)), rng.randint(1, 3), rng.randint(1, 12)
        source = api_links.SourceName(f"{title} {a}:{b}", 1, (a, b), (a, b), 2)
        book = api_links.Book("Commentary", title, "", title)
        listed.append(api_links.Lean(i, "", 0, None, source, 1, [rng.randint(1, 4)], book))

    def key(link):
        ref = link.source.ref
        return {
            "anchorVerse": link.segments[0],
            "indexTitle": link.book.index_title,
            "commentaryNum": api._commentary_num(link.source),
            "sourceRef": ref,
            "sourceHeRef": HebrewRef(ref).he_normal(),
        }

    whole = sorted(listed, key=lambda link: api._compare(hebrew)(key(link)))
    for offset, limit in ((0, 20), (20, 20), (37, 5), (190, 20), (200, 20), (900, 20), (0, 1000)):
        read = _ListRead()
        page, names = api._page(read, listed, offset, limit, hebrew)
        assert [link.link_id for link in page] == [link.link_id for link in whole[offset : offset + limit]]
        assert {link.link_id for link in page} <= names.keys()
        if not hebrew:
            assert read.named <= limit + 60  # the books at the page's ends, not the whole list
