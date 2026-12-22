"""Tests of the external-resource and ref-topic-link loaders: every mapping and every problem code on synthetic
documents (no Mongo), the offset conversion, and two loads of synthetic documents into the text_model database inside
a rolled-back transaction (skipped when the database or the loaded library is not available)."""

from datetime import datetime
from decimal import Decimal

import psycopg2
import pytest

from text_model.migration import offsets
from text_model.migration import ref_topic_links as RT
from text_model.migration import resources as R
from text_model.migration.base import Context, Options
from text_model.migration.refs import RefResolver, Resolved
from text_model.migration.resource_lib import (
    Flagger,
    after_clause,
    id_key,
    reason_code,
    sheet_too_large,
    target_of,
    target_row,
)
from text_model.tests.conftest import _connect
from text_model.tests.migration_helpers import FakeCtx


def flagger():
    ctx = FakeCtx()
    return Flagger(ctx), ctx


def codes(ctx):
    return {p[0] for p in ctx.problems}


# ---------------------------------------------------------------------------------------------------------------
# Flagger
# ---------------------------------------------------------------------------------------------------------------


def test_flagger_counts_exactly_and_caps_stored_rows():
    ctx = FakeCtx()
    P = Flagger(ctx, cap=3)
    for i in range(10):
        P("some_code", f"k{i}", None, entity="x")
    P("other", "k", None)
    assert ctx.unit_counts["problems"] == {"some_code": 10, "other": 1}
    assert len([p for p in ctx.problems if p[0] == "some_code"]) == 3


def test_reason_codes():
    assert reason_code("ref_does_not_parse: InputError") == "does_not_parse"
    assert reason_code("segment_has_no_text") == "segment_has_no_text"
    assert reason_code(None) == "unresolved"


# ---------------------------------------------------------------------------------------------------------------
# Websites
# ---------------------------------------------------------------------------------------------------------------


def test_website_mapping_policy_and_dropped_fields():
    P, ctx = flagger()
    doc = {
        "_id": "w1",
        "name": "My Jewish Learning",
        "domains": ["myjewishlearning.com"],
        "is_whitelisted": True,
        "linker_installed": True,
        "bad_urls": ["a\\.b"],
        "normalization_rules": ["use https"],
        "title_branding": ["MJL"],
        "initial_title_branding": True,
        "whitelist_selectors": [".x"],
        "exclude_from_tracking": ".m-header",
        "num_webpages": 12,
        "lastUpdated": datetime(2026, 1, 1),
    }
    row = R.map_website(doc, P)
    assert row["is_allowlisted"] is True and row["is_linker_installed"] is True
    assert row["policy"] == {
        "bad_urls": ["a\\.b"],
        "normalization_rules": ["use https"],
        "branding": {"title_branding": ["MJL"], "initial_title_branding": True},
        "selectors": {"whitelist_selectors": [".x"], "exclude_from_tracking": ".m-header"},
    }
    assert row["updated_at"] == datetime(2026, 1, 1)  # website.updated_at (owner ruling 2026-11-26)
    assert {"website_num_webpages_derived"} <= codes(ctx)


def test_website_unknown_field_type_and_missing_domains():
    P, ctx = flagger()
    row = R.map_website({"_id": "w", "name": "X", "domains": "x.org", "is_whitelisted": "yes", "color": 1}, P)
    assert row["domains"] is None and row["policy"] is None and row["is_allowlisted"] is None
    assert {"unknown_field", "unexpected_type", "coerced_bool", "website_without_domains"} <= codes(ctx)


def test_site_matcher_matches_parents_and_first_site_wins():
    m = R.SiteMatcher([(1, ["a.org"]), (2, ["b.org", "sub.a.org"])])
    assert m.website_id("https://a.org/x") == 1
    assert m.website_id("https://www.a.org/x") == 1  # a parent domain matches
    assert m.website_id("https://sub.a.org/x") == 1  # first site wins
    assert m.website_id("https://b.org/") == 2
    assert m.website_id("https://c.org/") is None
    assert R.SiteMatcher([]).website_id("https://x.org") is None


# ---------------------------------------------------------------------------------------------------------------
# Webpages
# ---------------------------------------------------------------------------------------------------------------


def webpage_doc(**kw):
    d = {
        "_id": "p1",
        "url": "https://x.org/a",
        "title": "T",
        "refs": ["Genesis 1:1", "Genesis 2"],
        "lastUpdated": datetime(2021, 1, 10, 11, 19, 19),
        "description": "D",
        "expandedRefs": ["Genesis 1:1"],
        "linkerHits": 3,
        "whitelisted": True,
    }
    d.update(kw)
    return d


def test_webpage_mapping_and_dropped_derived_fields():
    P, ctx = flagger()
    row, refs = R.map_webpage(
        webpage_doc(authors=["A"], type="article", articleSource={"title": "S"}), P, R.SiteMatcher([(5, ["x.org"])])
    )
    assert refs == ["Genesis 1:1", "Genesis 2"]
    assert row["website_id"] == 5 and row["linker_hits"] == 3 and row["authors"] == ["A"] and row["type"] == "article"
    assert row["article_source"] == {"title": "S"} and row["updated_at"] == datetime(2021, 1, 10, 11, 19, 19)
    assert "expandedRefs" not in row and "whitelisted" not in row
    assert not ctx.problems  # expandedRefs and whitelisted are known, derived fields


def test_webpage_problem_codes():
    P, ctx = flagger()
    assert R.map_webpage(webpage_doc(url=""), P, None) is None
    assert R.map_webpage(webpage_doc(url=5), P, None) is None
    row, refs = R.map_webpage(
        webpage_doc(
            body="x",
            refs="Genesis 1",
            lastUpdated="yesterday",
            type="blog",
            articleSource=["x"],
            linkerHits=2.0,
            authors=[1],
        ),
        P,
        R.SiteMatcher([]),
    )
    assert refs == [] and row["type"] is None and row["article_source"] is None and row["updated_at"] is None
    assert row["linker_hits"] == 2 and row["authors"] == ["1"]
    row2, _ = R.map_webpage(webpage_doc(articleSource={"title": "S", "x": 1}, refs=[]), P, None)
    assert row2["article_source"] == {"title": "S", "x": 1}
    row3, _ = R.map_webpage(webpage_doc(description=None, lastUpdated=None, linkerHits=-5), P, None)
    assert row3["description"] is None and row3["updated_at"] is None
    assert {
        "webpage_url_invalid", "unknown_field", "unexpected_type", "webpage_type_not_article", "coerced_int",
        "article_source_unexpected_keys", "article_source_without_type", "webpage_without_refs",
        "webpage_without_last_updated", "webpage_without_website",
    } <= codes(ctx)  # fmt: skip


def test_nul_character_is_removed_and_flagged():
    P, ctx = flagger()
    row, _ = R.map_webpage(webpage_doc(title="a\x00b"), P, None)
    assert row["title"] == "ab" and "nul_char_removed" in codes(ctx)


# ---------------------------------------------------------------------------------------------------------------
# Manuscripts, media, notes, guides
# ---------------------------------------------------------------------------------------------------------------


def test_manuscript_and_page_mapping():
    P, ctx = flagger()
    m = R.map_manuscript(
        {
            "_id": "m",
            "slug": "s",
            "title": "T",
            "he_title": "ת",
            "source": "http://x",
            "description": "d",
            "he_description": "ד",
        },
        P,
    )
    assert m == {
        "slug": "s", "title": "T", "title_he": "ת", "source_name": "http://x", "description": "d",
        "description_he": "ד", "license": None,
    }  # fmt: skip
    assert R.map_manuscript({"_id": "m", "slug": ""}, P) is None
    ids = {"s": 7}
    row, refs = R.map_manuscript_page(
        {"_id": "p", "manuscript_slug": "s", "page_id": "p1", "image_url": "i", "thumbnail_url": "t",
         "contained_refs": ["Berakhot 2a"], "expanded_refs": ["x"]}, P, ids)  # fmt: skip
    assert row == {"manuscript_id": 7, "page_key": "p1", "image_url": "i", "thumbnail_url": "t"} and refs == [
        "Berakhot 2a"
    ]
    assert codes(ctx) == {"manuscript_slug_invalid"}
    assert R.map_manuscript_page({"_id": "p", "manuscript_slug": "zz", "page_id": "p"}, P, ids) is None
    row, refs = R.map_manuscript_page({"_id": "p", "manuscript_slug": "s", "page_id": 5, "contained_refs": []}, P, ids)
    assert row["page_key"] == "5" and refs == []
    assert {
        "manuscript_slug_invalid",
        "manuscript_page_without_manuscript",
        "coerced_page_id",
        "manuscript_page_without_refs",
    } <= codes(ctx)


def test_media_times_are_cast_to_numeric():
    P, ctx = flagger()
    assert R.cast_seconds(P, "k", "start_time", "0") == Decimal("0")
    assert R.cast_seconds(P, "k", "end_time", "15.723624") == Decimal("15.723624")
    assert R.cast_seconds(P, "k", "end_time", None) is None
    assert not ctx.problems
    assert R.cast_seconds(P, "k", "end_time", "abc") is None
    assert R.cast_seconds(P, "k", "end_time", "NaN") is None
    assert R.cast_seconds(P, "k", "end_time", True) is None
    assert R.cast_seconds(P, "k", "end_time", 3) == Decimal("3")
    assert codes(ctx) == {"media_time_not_numeric", "media_time_not_string"}


def test_media_mapping():
    P, ctx = flagger()
    doc = {
        "_id": "m", "media_url": "u", "source": "S", "source_he": "ש", "media_type": "Torah Reading", "license": "CC",
        "source_site": "http://s", "description": "d", "description_he": "ד",
        "ref": [{"sefaria_ref": "Numbers 33:1", "start_time": "0", "end_time": "15.7"},
                {"sefaria_ref": "Numbers 33:2", "start_time": "9", "end_time": "1", "extra": 1}],
    }  # fmt: skip
    row, refs = R.map_media(doc, P)
    assert row["source_name"] == "S" and row["source_name_he"] == "ש" and row["source_site_url"] == "http://s"
    assert refs[0] == ("Numbers 33:1", Decimal("0"), Decimal("15.7"))
    assert {"unknown_field", "media_end_before_start"} <= codes(ctx)
    _, refs = R.map_media({"_id": "m2", "ref": "x"}, P)
    assert refs == [] and "unexpected_type" in codes(ctx) and "media_without_refs" in codes(ctx)


def test_note_mapping():
    P, ctx = flagger()
    row, ref = R.map_note(
        {
            "_id": "n1",
            "owner": 5,
            "public": True,
            "type": "note",
            "title": "t",
            "text": "body",
            "anchorText": "",
            "ref": "Gen 1:1",
        },
        P,
    )
    assert row == {
        "public_id": "n1", "owner_user_id": 5, "is_public": True, "type": "note", "title": "t", "body": "body",
        "highlighted_text": "",
    }  # fmt: skip
    assert ref == "Gen 1:1"
    row, ref = R.map_note({"_id": "n2", "owner": 2**40, "public": 1, "text": "x", "ref": False}, P)
    assert row["owner_user_id"] is None and row["is_public"] is True and ref is False
    row, _ = R.map_note({"_id": "n3", "text": "x", "ref": "r", "colour": 1}, P)
    assert row["is_public"] is False and row["title"] is None and row["highlighted_text"] is None
    assert {
        "note_id_is_string",
        "integer_out_of_range",
        "coerced_bool",
        "note_without_owner",
        "unknown_field",
    } <= codes(ctx)


def test_note_id_collision_is_deterministic():
    a = R.collision_public_id("5449639efbfba2668109de9b")
    assert a == R.collision_public_id("5449639efbfba2668109de9b") and len(a) == 24 and a != "5449639efbfba2668109de9b"


def test_guide_mapping_and_unknown_shapes():
    P, ctx = flagger()
    doc = {
        "_id": "g", "ref": "Pesach Haggadah, Kadesh 2", "expanded_refs": ["x"],
        "questions": [
            {"question": "q1", "commentaries": [{"commentaryRef": "A 1", "summaryText": "s"}, {"commentaryRef": "B 2", "summaryText": "t", "x": 1}]},
            {"question": "q2", "commentaries": "no", "extra": 1},
            "bad",
        ],
    }  # fmt: skip
    questions, ref, crefs = R.map_guide(doc, P)
    assert ref == "Pesach Haggadah, Kadesh 2" and crefs == ["A 1", "B 2"] and len(questions) == 3
    assert {"unknown_field", "unexpected_type"} <= codes(ctx)


# ---------------------------------------------------------------------------------------------------------------
# Targets
# ---------------------------------------------------------------------------------------------------------------


def test_target_of_and_target_row():
    chunk = target_of(Resolved("chunk", chunk_id=7, work_id=3))
    assert chunk == ("chunk", 7, 3)
    rng = target_of(
        Resolved("range", structure_id=1, start_chunk_id=5, end_chunk_id=9, ordinal_lo=1, ordinal_hi=2, work_id=3)
    )
    assert rng[0] == "anchor" and rng[1] == "r:1:5:9" and rng[2][0] == "range" and rng[3] == 3
    sec = target_of(
        Resolved("section", structure_id=1, start_chunk_id=5, end_chunk_id=9, ordinal_lo=1, ordinal_hi=2, work_id=3)
    )
    assert sec[2][0] == "section"
    node = target_of(Resolved("node", structure_id=1, node_id=11, start_chunk_id=5, end_chunk_id=9, work_id=3))
    assert node[1] == "n:11" and node[2][0] == "node"  # a whole node is a node anchor, like refs.AnchorWriter
    sheet = target_of(Resolved("sheet", sheet_id=12, sheet_node_number=3))
    assert sheet == ("sheet", 12, 3)
    bad = target_of(Resolved("unresolved", reason="segment_has_no_text", work_id=3))
    assert bad == ("unresolved", "segment_has_no_text", 3)
    anchors = {"r:1:5:9": 99, "n:11": 100}
    assert target_row(1, "note", 0, chunk, anchors, "G 1:1")[:8] == (1, "note", 0, 7, None, None, None, None)
    assert target_row(1, "note", 1, rng, anchors, "G 1")[:8] == (1, "note", 1, None, 99, None, None, None)
    assert target_row(1, "note", 2, sheet, anchors, "Sheet 12:3")[:8] == (1, "note", 2, None, None, 12, 3, None)
    assert target_row(1, "note", 3, bad, anchors, "G 9:99")[:8] == (1, "note", 3, None, None, None, None, "G 9:99")
    assert target_row(1, "note", 4, ("unresolved", "not_a_string", None), anchors, 5)[7] == "5"
    big = ("sheet", 2**40, None)
    assert (
        sheet_too_large(big)
        and target_row(1, "note", 5, big, anchors, "Sheet 1099511627776")[7] == "Sheet 1099511627776"
    )
    extra = target_row(
        1,
        "media",
        0,
        chunk,
        anchors,
        "G",
        start_seconds=Decimal("1.5"),
        end_seconds=Decimal("2"),
        role="anchor",
        edition_id=4,
    )
    assert extra[8] == 4 and extra[12:] == (Decimal("1.5"), Decimal("2"), "anchor")


def test_sheet_refs_resolve_without_the_library():
    r = RefResolver(FakeCtx())
    a = r.resolve("Sheet 123")
    b = r.resolve("Sheet 123:4")
    assert (a.kind, a.sheet_id, a.sheet_node_number) == ("sheet", 123, None)
    assert (b.kind, b.sheet_id, b.sheet_node_number) == ("sheet", 123, 4)
    assert r.resolve(False).reason == "not_a_string"


def test_stream_keys_and_resume_filters():
    from bson import ObjectId

    oid = ObjectId("5888b667d6e4a902855fc629")
    assert id_key(oid) == "o:5888b667d6e4a902855fc629" and id_key("abc") == "s:abc"
    assert after_clause(None) == {}
    assert after_clause(id_key(oid)) == {"_id": {"$gt": oid}}
    assert after_clause("s:abc") == {"$or": [{"_id": {"$gt": "abc"}}, {"_id": {"$type": "objectId"}}]}


# ---------------------------------------------------------------------------------------------------------------
# Ref-topic link mappings
# ---------------------------------------------------------------------------------------------------------------


def test_split_order_columns_and_rest():
    P, ctx = flagger()
    out = RT.split_order(
        {"tfidf": 1.5, "pr": 0.0, "curatedPrimacy": {"en": 3, "he": 23}, "custom_order": 4.5, "user_votes": 5, "availableLangs": ["en"]},
        P, "k",
    )  # fmt: skip
    assert out["curated_rank_en"] == 3 and out["curated_rank_he"] == 23 and out["editorial_position"] == 4.5
    assert out["user_votes"] == 5 and out["ranking_scores"] == {"tfidf": 1.5, "pr": 0.0, "availableLangs": ["en"]}
    assert not ctx.problems
    out = RT.split_order({"user_votes": 3.5, "views": 4}, P, "k")
    # user_votes is numeric (owner ruling 2026-11-26): fractional averages are stored in the column
    assert out["user_votes"] == 3.5 and out["ranking_scores"] == {"views": 4}
    out = RT.split_order({"user_votes": 3.0}, P, "k")
    assert out["user_votes"] == 3.0 and out["ranking_scores"] is None
    assert RT.split_order(None, P, "k")["ranking_scores"] is None
    out = RT.split_order({"curatedPrimacy": {"fr": 2, "en": "x"}, "custom_order": "a", "user_votes": "b"}, P, "k")
    assert out["curated_rank_en"] is None and out["ranking_scores"]["curatedPrimacy"] == {"fr": 2, "en": "x"}
    assert RT.split_order(["x"], P, "k")["ranking_scores"] is None
    assert {"curated_primacy_unexpected", "unexpected_type"} <= codes(ctx)


def test_description_mapping():
    P, ctx = flagger()
    m = RT.map_description(
        "en",
        {"title": "T", "prompt": "P", "ai_title": "AT", "ai_prompt": "AP", "ai_context": "AC", "published": True, "review_state": "edited"},
        P, "k",
    )  # fmt: skip
    assert m == {
        "language": "en", "title": "T", "learning_prompt": "P", "ai_draft_title": "AT", "ai_draft_learning_prompt": "AP",
        "ai_draft_context": "AC", "is_published": True, "review_state": "edited",
    }  # fmt: skip
    assert not ctx.problems
    m = RT.map_description("fr", {"title": "x", "review_state": "weird", "colour": 1}, P, "k")
    assert m["review_state"] is None and m["language"] == "fr"
    assert RT.map_description("en", "x", P, "k") is None
    assert {"description_language_unexpected", "review_state_unexpected", "unknown_field", "unexpected_type"} <= codes(
        ctx
    )


# ---------------------------------------------------------------------------------------------------------------
# Offsets (HTML offsets -> plain-text offsets)
# ---------------------------------------------------------------------------------------------------------------


def conv(html, start, end, plain=None, prefix=0):
    from text_model.markup import parse

    plain = parse(html[prefix:]).plain_text if plain is None else plain
    return offsets.convert_offsets(html, plain, prefix, start, end)


def test_offsets_without_markup_are_unchanged():
    r = conv("hello world", 6, 11)
    assert (r.status, r.plain_start, r.plain_end) == ("ok", 6, 11)


def test_offsets_with_tags_before_the_offset():
    html = "<b>Rav</b> said <i>to</i> Shmuel"
    start = html.index("Shmuel")
    r = conv(html, start, start + 6)
    assert r.status == "ok"
    plain = "Rav said to Shmuel"
    assert plain[r.plain_start : r.plain_end] == "Shmuel" and r.plain_start == 12


def test_offsets_with_entities_before_the_offset():
    html = "A &amp; B &lt; C &nbsp;D"
    start = html.index("D")
    r = conv(html, start, start + 1)
    assert r.status == "ok"
    from text_model.markup import parse

    plain = parse(html).plain_text
    assert plain[r.plain_start : r.plain_end] == "D"
    assert plain == "A & B < C \xa0D"


def test_offsets_inside_markup_and_out_of_range():
    html = "<b>Rav</b> x &amp; y"
    assert conv(html, 1, 2).status == "inside_markup"
    assert conv(html, html.index("&amp;") + 2, html.index("&amp;") + 3).status == "inside_markup"
    assert conv("abc", 2, 9).status == "out_of_range"
    assert conv("abc", 2, 1).status == "bad_offsets"
    assert conv("abc", -1, 1).status == "bad_offsets"
    assert offsets.convert_offsets("abc", "abc", 0, "1", 2).status == "bad_offsets"
    assert offsets.convert_offsets("abc", "abc", 0, True, 2).status == "bad_offsets"


def test_offsets_in_footnotes_and_dibbur_hamatchil():
    html = 'word<sup class="footnote-marker">1</sup><i class="footnote">a note</i> more'
    start = html.index("a note")
    assert conv(html, start, start + 4).status in ("in_footnote", "mismatch")
    start = html.index("more")
    r = conv(html, start, start + 4)
    assert r.status == "ok" and "wordmore"[0:0] == "" and r.plain_end - r.plain_start == 4
    # a split string: plain_text is the body only; offsets in the bold prefix cannot be expressed
    html = "<b>Dh.</b> the body text"
    prefix = len("<b>Dh.</b> ")
    assert conv(html, 0, 3, plain="the body text", prefix=prefix).status == "in_dibbur_hamatchil"
    r = conv(html, prefix + 4, prefix + 8, plain="the body text", prefix=prefix)
    assert (r.status, r.plain_start, r.plain_end) == ("ok", 4, 8)


def test_offsets_detect_unreliable_conversion():
    assert offsets.convert_offsets("abc", "different", 0, 0, 1).status == "mismatch"


# ---------------------------------------------------------------------------------------------------------------
# Loads into the database (rolled back)
# ---------------------------------------------------------------------------------------------------------------


class _Coll:
    def __init__(self, docs=()):
        self.docs = list(docs)

    def find(self, *a, **k):
        return iter(self.docs)

    def count_documents(self, *a, **k):
        return len(self.docs)


@pytest.fixture
def ctx(applied_migrations):
    try:
        conn, pconn = _connect(), _connect()
    except psycopg2.OperationalError as error:  # pragma: no cover
        pytest.skip(str(error))
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM chunk")
        loaded = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM django_topics_topic")
        topics = cur.fetchone()[0]
    conn.rollback()
    if not loaded or not topics:
        pytest.skip("the library and the topics are not loaded in the text_model database")
    c = Context(Options(log_every=3600), mongo={"texts": _Coll(), "websites": _Coll()}, conn=conn, problem_conn=pconn)
    c.domain = "resources_unit_test"
    c.unit = "unit-test"
    yield c
    conn.rollback()
    c.close()


def test_load_webpage_batch_rows_targets_and_sampling(ctx):
    st = R.get_state(ctx)
    st.matcher = R.SiteMatcher([])
    docs = [
        webpage_doc(_id=f"p{i}", url=f"https://unit-test.example/{i}", refs=["Genesis 1:1", "Genesis 1", "Genesis 1:2-4", "Sheet 12", "Nonexistent Book 1", "Genesis 999:999"])
        for i in range(4)
    ]  # fmt: skip
    ctx.sampler.drop = True
    ctx.sampler.sample = 2
    n = R.load_webpage_batch(ctx, "unit-test", docs)
    assert n == 4
    with ctx.conn.cursor() as cur:
        cur.execute("SET CONSTRAINTS ALL IMMEDIATE")
        cur.execute("SELECT count(*) FROM webpage WHERE url LIKE 'https://unit-test.example/%'")
        assert cur.fetchone()[0] == 2  # four processed, two kept
        cur.execute(
            "SELECT rt.position, rt.chunk_id IS NOT NULL, rt.anchor_id IS NOT NULL, rt.sheet_id, rt.unresolved_ref FROM resource_target rt "
            "JOIN webpage w USING (external_resource_id) WHERE w.url = 'https://unit-test.example/0' ORDER BY rt.position"
        )
        rows = cur.fetchall()
        cur.execute(
            "SELECT count(*) FROM external_resource e WHERE e.kind = 'webpage' AND NOT EXISTS (SELECT 1 FROM webpage w WHERE w.external_resource_id = e.external_resource_id)"
        )
        assert cur.fetchone()[0] == 0  # dropped rows left no orphan base rows
    assert rows[0][1] and rows[1][2] and rows[2][2]  # a segment is a chunk, a chapter and a range are anchors
    assert rows[3][3] == 12 and rows[3][4] is None  # Sheet 12 -> sheet_id
    assert rows[4][4] == "Nonexistent Book 1" and rows[5][4] == "Genesis 999:999"  # unresolved kept as written
    c = ctx.unit_counts
    assert (
        c["counts"]["webpages_inserted"] == 4 and c["counts"]["webpages_dropped"] == 2 and c["counts"]["targets"] == 24
    )
    assert c["problems"]["webpage_ref_does_not_parse"] == 8  # two refs per page do not parse, in all four pages
    assert c["counts"]["targets_unresolved"] == 8 and c["counts"]["targets_sheet"] == 4


def test_load_webpage_batch_duplicate_url_and_rerun_replaces(ctx):
    st = R.get_state(ctx)
    st.matcher = R.SiteMatcher([])
    st.losers = {"p2": "p1"}
    docs = [
        webpage_doc(_id="p1", url="https://unit-test.example/dup"),
        webpage_doc(_id="p2", url="https://unit-test.example/dup"),
    ]
    assert R.load_webpage_batch(ctx, "unit-test", docs) == 1
    assert ctx.unit_counts["problems"]["webpage_duplicate_url"] == 1
    st.losers = {}
    assert (
        R.load_webpage_batch(
            ctx, "unit-test", [webpage_doc(_id="p1", url="https://unit-test.example/dup", title="new")]
        )
        == 1
    )
    with ctx.conn.cursor() as cur:
        cur.execute("SELECT title FROM webpage WHERE md5(url) = md5('https://unit-test.example/dup')")
        assert cur.fetchall() == [("new",)]


def test_load_ref_topic_links_with_offsets(ctx):
    with ctx.conn.cursor() as cur:
        cur.execute(
            "SELECT e.edition_id, e.title, e.language, w.work_id FROM edition e JOIN edition_work ew USING (edition_id) "
            "JOIN work w USING (work_id) JOIN title t ON t.work_id = w.work_id AND t.is_primary AND t.title_text = 'Genesis' "
            "WHERE e.language = 'he' LIMIT 1"
        )
        row = cur.fetchone()
        cur.execute("SELECT topic_id, slug FROM django_topics_topic ORDER BY topic_id LIMIT 1")
        topic_id, slug = cur.fetchone()
        cur.execute("SELECT slug, topic_link_type_id FROM topic_link_type WHERE slug = 'mention'")
        mention = cur.fetchone()
    if row is None or mention is None:
        pytest.skip("Genesis (he) or the mention link type is not loaded")
    edition_id, vtitle, lang, work_id = row
    st = RT.get_state(ctx)
    lk = RT.Lookups.__new__(RT.Lookups)
    lk.topics = RT.TopicIdMap()
    lk.topics.slug_to_id = {slug: topic_id}
    lk.topics.add_old_slug("old-" + slug, slug)
    lk.link_types = {"mention": mention[1], "about": mention[1]}
    lk.data_sources = {}
    lk.editions = {(work_id, vtitle, lang): edition_id}
    st.lookups = lk
    from text_model.migration.roundtrip import load_parsed  # noqa: F401

    r = st.targets.resolve("Genesis 1:1")
    assert r[0] == "chunk"
    entry = st.strings.fetch({(r[1], edition_id)})[(r[1], edition_id)]
    assert entry[0] == "ok"
    html, plain = entry[1], entry[2]
    s = 4
    e = 9
    good = {"startChar": s, "endChar": e, "versionTitle": vtitle, "language": lang, "text": html[s:e]}
    stale = {**good, "text": "NOT THE TEXT"}
    docs = [
        {"_id": "aaaaaaaaaaaaaaaaaaaaaaa1", "class": "refTopic", "toTopic": slug, "linkType": "mention", "dataSource": "sefaria", "ref": "Genesis 1:1",
         "is_sheet": False, "charLevelData": good, "order": {"tfidf": 1.0, "curatedPrimacy": {"en": 2}, "user_votes": 3.5},
         "descriptions": {"en": {"title": "T", "prompt": "P", "review_state": "reviewed"}}, "unambiguousToTopic": "old-" + slug},
        {"_id": "aaaaaaaaaaaaaaaaaaaaaaa2", "class": "refTopic", "toTopic": slug, "linkType": "mention", "dataSource": "sefaria", "ref": "Genesis 1:1",
         "is_sheet": False, "charLevelData": stale},
        {"_id": "aaaaaaaaaaaaaaaaaaaaaaa3", "class": "refTopic", "toTopic": "no-such-topic", "linkType": "mention", "dataSource": "sefaria", "ref": "Genesis 1:1", "is_sheet": False},
        {"_id": "aaaaaaaaaaaaaaaaaaaaaaa4", "class": "refTopic", "toTopic": slug, "linkType": "about", "dataSource": "sefaria", "ref": "Sheet 77", "is_sheet": True},
        {"_id": "aaaaaaaaaaaaaaaaaaaaaaa5", "class": "refTopic", "toTopic": slug, "linkType": "mention", "dataSource": "sefaria", "ref": "Tanna DeBei Eliyahu Zuta, Seder Eliyahu Zuta 1", "is_sheet": False},
    ]  # fmt: skip
    assert RT.load_link_batch(ctx, "unit-test", docs) == 4  # the link to a topic that does not exist is not migrated
    with ctx.conn.cursor() as cur:
        cur.execute("SET CONSTRAINTS ALL IMMEDIATE")
        cur.execute(
            "SELECT l.public_id, l.topic_id, l.curated_rank_en, l.user_votes, l.ranking_scores, l.unambiguous_topic_id, rt.start_offset, rt.end_offset, "
            "rt.matched_text, rt.edition_id, rt.sheet_id, rt.unresolved_ref FROM ref_topic_link l JOIN resource_target rt USING (external_resource_id) "
            "WHERE l.public_id LIKE 'aaaaaaaaaaaaaaaaaaaaaaa%' ORDER BY l.public_id"
        )
        rows = {r[0][-1]: r for r in cur.fetchall()}
        cur.execute(
            "SELECT language, title, learning_prompt, review_state FROM ref_topic_link_description "
            "WHERE external_resource_id IN (SELECT external_resource_id FROM ref_topic_link WHERE public_id LIKE 'aaaaaaaaaaaaaaaaaaaaaaa%')"
        )
        desc = cur.fetchall()
    one = rows["1"]
    assert (
        one[1] == topic_id and one[2] == 2 and float(one[3]) == 3.5 and one[4] == {"tfidf": 1.0} and one[5] == topic_id
    )
    assert (
        one[9] == edition_id
        and plain[one[6] : one[7]] == good["text"]
        or plain[one[6] : one[7]] == offsets.strip_tags_plain(good["text"])
    )
    assert one[8] == offsets.strip_tags_plain(good["text"])
    assert rows["2"][8] == "NOT THE TEXT" and rows["2"][6] is not None  # stale: converted, original text kept
    assert rows["4"][10] == 77 and rows["5"][11].startswith("Tanna DeBei")
    assert desc == [("en", "T", "P", "reviewed")]
    codes_ = ctx.unit_counts["problems"]
    assert codes_["ref_topic_link_offsets_stale"] == 1 and codes_["ref_topic_link_topic_missing"] == 1
    assert "user_votes_not_integer" not in codes_ and codes_["ref_topic_link_unambiguous_topic_via_old_slug"] == 1
    assert (
        ctx.unit_counts["counts"]["offsets_converted_fresh"] == 1
        and ctx.unit_counts["counts"]["offsets_converted_stale"] == 1
    )
