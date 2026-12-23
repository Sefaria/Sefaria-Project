"""The constraints complete-model.md states: each "exactly one of" rule, the other CHECK rules, the partial unique
indexes and the triggers. Each test inserts rows that violate a rule and expects the database to refuse them, next to a
valid row that it accepts. Deferred constraints are made immediate by the `cursor` fixture."""

import re

import psycopg2
import pytest
from psycopg2.extras import Json, NumericRange

CHECK = "23514"
UNIQUE = "23505"
FOREIGN_KEY = "23503"
NOT_NULL = "23502"


def insert(cur, table, returning=None, **values):
    returning_sql = f" RETURNING {returning}" if returning else ""
    if values:
        columns = ", ".join(values)
        placeholders = ", ".join(["%s"] * len(values))
        cur.execute(f"INSERT INTO {table} ({columns}) VALUES ({placeholders}){returning_sql}", list(values.values()))
    else:
        cur.execute(f"INSERT INTO {table} DEFAULT VALUES{returning_sql}")
    return cur.fetchone()[0] if returning else None


def violates(cur, sqlstate, statement, params=None):
    """Run `statement` inside a savepoint and assert it fails with `sqlstate`."""
    cur.execute("SAVEPOINT expect_violation")
    try:
        with pytest.raises(psycopg2.Error) as info:
            cur.execute(statement, params)
    finally:
        cur.execute("ROLLBACK TO SAVEPOINT expect_violation")
    assert info.value.pgcode == sqlstate, f"expected {sqlstate}, got {info.value.pgcode}: {info.value.pgerror}"


def insert_violates(cur, sqlstate, table, **values):
    columns = ", ".join(values)
    placeholders = ", ".join(["%s"] * len(values))
    violates(cur, sqlstate, f"INSERT INTO {table} ({columns}) VALUES ({placeholders})", list(values.values()))


@pytest.fixture
def lib(cursor):
    """A tiny library: one work with a schema root, a depth-2 jagged-array node, three chunks, an edition, a string."""
    cur = cursor
    ids = {"work": insert(cur, "work", "work_id", title="Test Work")}
    ids["structure"] = insert(cur, "structure", "structure_id", work_id=ids["work"], kind="complete", is_canonical=True)
    ids["root"] = insert(cur, "node", "node_id", structure_id=ids["structure"], kind="schema", node_key="Test Work")
    insert(cur, "schema_node", node_id=ids["root"])
    ids["ja"] = insert(
        cur, "node", "node_id", structure_id=ids["structure"], parent_id=ids["root"], kind="jagged_array",
        node_key="default", is_default=True,
    )  # fmt: skip
    insert(cur, "jagged_array_node", node_id=ids["ja"], depth=2)
    ids["chunks"] = [insert(cur, "chunk", "chunk_id", work_id=ids["work"]) for _ in range(3)]
    ids["edition"] = insert(cur, "edition", "edition_id", edition_key="zz-en|Test Edition", title="Test Edition",
                            language="en")  # fmt: skip
    ids["string"] = insert(cur, "string", "string_id", plain_text="hello world")
    return cur, ids


def test_title_exactly_one_owner(lib):
    cur, ids = lib
    insert(cur, "title", work_id=ids["work"], language="en", title_text="Test Work")
    insert_violates(cur, CHECK, "title", language="en", title_text="no owner")
    insert_violates(cur, CHECK, "title", work_id=ids["work"], node_id=ids["ja"], language="en", title_text="two")


def test_match_template_owner_and_term_trigger(lib):
    cur, ids = lib
    insert(cur, "linker_term", slug="test-linker-term-zz")
    insert(cur, "match_template", node_id=ids["ja"], term_slugs=["test-linker-term-zz"])
    insert_violates(cur, CHECK, "match_template", term_slugs=["test-linker-term-zz"])
    insert_violates(cur, CHECK, "match_template", node_id=ids["ja"], category_id=1, term_slugs=["test-linker-term-zz"])
    insert_violates(
        cur, CHECK, "match_template", node_id=ids["ja"], term_slugs=["test-linker-term-zz"], match_scope="some"
    )
    # term_slugs is checked against LINKER_TERM, from both sides
    insert_violates(
        cur, FOREIGN_KEY, "match_template", node_id=ids["ja"], term_slugs=["test-linker-term-zz", "no-such-term"]
    )
    violates(cur, FOREIGN_KEY, "DELETE FROM linker_term WHERE slug = 'test-linker-term-zz'")


def test_link_end_exactly_one_target_and_positions(lib):
    cur, ids = lib
    c1, c2, _ = ids["chunks"]
    link = insert(cur, "link", "link_id")
    insert(cur, "link_end", link_id=link, position=0, chunk_id=c1)
    insert_violates(cur, CHECK, "link_end", link_id=link, position=1)
    anchor = insert(
        cur, "anchor", "anchor_id", structure_id=ids["structure"], start_chunk_id=c1, end_chunk_id=c2,
        ordinal_range=NumericRange(1, 2, "[]"), kind="range",
    )  # fmt: skip
    insert_violates(cur, CHECK, "link_end", link_id=link, position=1, chunk_id=c2, anchor_id=anchor)
    insert_violates(cur, CHECK, "link_end", link_id=link, position=2, chunk_id=c2)
    insert_violates(cur, UNIQUE, "link_end", link_id=link, position=0, chunk_id=c2)
    insert(cur, "link_end", link_id=link, position=1, anchor_id=anchor)


def test_link_unique_over_two_ordered_targets(lib):
    cur, ids = lib
    c1, c2, c3 = ids["chunks"]
    first = insert(cur, "link", "link_id")
    insert(cur, "link_end", link_id=first, position=0, chunk_id=c1)
    insert(cur, "link_end", link_id=first, position=1, chunk_id=c2)
    # the same pair in the other order is the same link
    second = insert(cur, "link", "link_id")
    insert(cur, "link_end", link_id=second, position=0, chunk_id=c2)
    insert_violates(cur, UNIQUE, "link_end", link_id=second, position=1, chunk_id=c1)
    # a different pair is fine, and so is a self-link
    insert(cur, "link_end", link_id=second, position=1, chunk_id=c3)
    third = insert(cur, "link", "link_id")
    insert(cur, "link_end", link_id=third, position=0, chunk_id=c3)
    insert(cur, "link_end", link_id=third, position=1, chunk_id=c3)
    cur.execute("SELECT count(*) FROM text_model_duplicate_links()")
    assert cur.fetchone()[0] == 0


def test_resource_target_exactly_one_target(lib):
    cur, ids = lib
    resource = insert(cur, "external_resource", "external_resource_id", kind="note")
    target = {"external_resource_id": resource, "resource_kind": "note"}
    insert(cur, "resource_target", **target, chunk_id=ids["chunks"][0])
    insert(cur, "resource_target", **target, sheet_id=12, sheet_node_number=3)
    insert(cur, "resource_target", **target, unresolved_ref="Not A Ref 1:1")
    insert_violates(cur, CHECK, "resource_target", **target)
    insert_violates(cur, CHECK, "resource_target", **target, chunk_id=ids["chunks"][0], sheet_id=12)
    insert_violates(cur, CHECK, "resource_target", **target, sheet_id=None, unresolved_ref="x",
                    sheet_node_number=3)  # fmt: skip


def test_resource_target_kind_is_the_kind_of_its_resource(lib):
    cur, ids = lib
    note = insert(cur, "external_resource", "external_resource_id", kind="note")
    page = insert(cur, "external_resource", "external_resource_id", kind="webpage")
    chunk = ids["chunks"][0]
    target = insert(cur, "resource_target", "resource_target_id", external_resource_id=note, resource_kind="note",
                    chunk_id=chunk)  # fmt: skip
    insert_violates(cur, NOT_NULL, "resource_target", external_resource_id=note, chunk_id=chunk)
    insert_violates(cur, CHECK, "resource_target", external_resource_id=note, resource_kind="webpage", chunk_id=chunk)
    # from both sides: the copy, the resource it belongs to, and the kind of the resource
    violates(cur, CHECK, "UPDATE resource_target SET resource_kind = 'webpage' WHERE resource_target_id = %s", [target])
    violates(
        cur, CHECK, "UPDATE resource_target SET external_resource_id = %s WHERE resource_target_id = %s", [page, target]
    )
    violates(cur, CHECK, "UPDATE external_resource SET kind = 'webpage' WHERE external_resource_id = %s", [note])
    cur.execute("UPDATE external_resource SET kind = 'media' WHERE external_resource_id = %s", [page])  # no targets


def test_anchor_range_or_node(lib):
    cur, ids = lib
    c1, c2, _ = ids["chunks"]
    insert(cur, "anchor", structure_id=ids["structure"], node_id=ids["ja"], kind="node")
    rng = NumericRange(1, 2, "[]")
    insert(cur, "anchor", structure_id=ids["structure"], start_chunk_id=c1, end_chunk_id=c2, ordinal_range=rng,
           kind="section")  # fmt: skip
    insert_violates(cur, CHECK, "anchor", structure_id=ids["structure"], start_chunk_id=c1, end_chunk_id=c2,
                    ordinal_range=rng, node_id=ids["ja"], kind="range")  # fmt: skip
    insert_violates(cur, CHECK, "anchor", structure_id=ids["structure"], start_chunk_id=c1, kind="range")
    insert_violates(cur, CHECK, "anchor", structure_id=ids["structure"], node_id=ids["ja"], kind="range")
    insert_violates(cur, CHECK, "anchor", structure_id=ids["structure"], start_chunk_id=c1, end_chunk_id=c2,
                    ordinal_range=rng, kind="node")  # fmt: skip


def test_reference_node_target_addresses_and_range(lib):
    """Decided 52: a target node always; written addresses both or neither, of one length; the resolved chunk range
    both or neither (neither when the range has no text)."""
    cur, ids = lib
    c1, c2, _ = ids["chunks"]
    ja = ids["ja"]
    alt = insert(cur, "structure", "structure_id", work_id=ids["work"], kind="organizational", name="Parasha")

    def ref_node():
        return insert(cur, "node", "node_id", structure_id=alt, kind="reference")

    insert(cur, "reference_node", node_id=ref_node(), target_node_id=ja, start_address=[1], end_address=[2],
           start_chunk_id=c1, end_chunk_id=c2)  # fmt: skip
    insert(cur, "reference_node", node_id=ref_node(), target_node_id=ja)  # a whole node
    insert(cur, "reference_node", node_id=ref_node(), target_node_id=ja, start_address=[9, 1], end_address=[9, 4])
    insert_violates(cur, NOT_NULL, "reference_node", node_id=ref_node(), start_chunk_id=c1, end_chunk_id=c2)
    # start-only children get a computed end (owner ruling 2026-11-26): a start without an end is refused
    insert_violates(cur, CHECK, "reference_node", node_id=ref_node(), target_node_id=ja, start_chunk_id=c1)
    insert_violates(cur, CHECK, "reference_node", node_id=ref_node(), target_node_id=ja, end_chunk_id=c2)
    insert_violates(cur, CHECK, "reference_node", node_id=ref_node(), target_node_id=ja, start_address=[1])
    insert_violates(cur, CHECK, "reference_node", node_id=ref_node(), target_node_id=ja, start_address=[1, 1],
                    end_address=[2])  # fmt: skip
    insert_violates(cur, CHECK, "reference_node", node_id=ref_node(), target_node_id=ja, start_address=[],
                    end_address=[])  # fmt: skip


def test_string_marker_targets(lib):
    cur, ids = lib
    c1, c2, _ = ids["chunks"]
    common = {"string_id": ids["string"], "char_start": 0, "char_end": 0, "position": 0, "depth": 0}
    insert(cur, "string_marker", kind="citation", target_chunk_id=c1, **common)
    insert(cur, "string_marker", kind="page_break", **common)
    anchor = insert(
        cur, "anchor", "anchor_id", structure_id=ids["structure"], start_chunk_id=c1, end_chunk_id=c2,
        ordinal_range=NumericRange(1, 2, "[]"), kind="range",
    )  # fmt: skip
    insert_violates(cur, CHECK, "string_marker", kind="citation", target_chunk_id=c1, target_anchor_id=anchor, **common)
    insert_violates(cur, CHECK, "string_marker", kind="commentator", target_chunk_id=c1, **common)
    insert_violates(cur, CHECK, "string_marker", kind="footnote", **common)


def test_string_style_points_and_footnotes(lib):
    cur, ids = lib
    common = {"string_id": ids["string"], "position": 0, "depth": 0}
    insert(cur, "string_style", char_start=0, char_end=5, style="bold", **common)
    insert(cur, "string_style", char_start=5, char_end=5, style="line_break", **common)
    insert_violates(cur, CHECK, "string_style", char_start=0, char_end=5, style="image", **common)

    body = insert(cur, "string", "string_id", plain_text="the note")
    insert(cur, "string_footnote", char_start=3, marker_label="*", body_string_id=body, **common)
    insert(cur, "string_footnote", char_start=4, marker_label="1", **common)  # end footnote: marker, no body
    insert_violates(cur, CHECK, "string_footnote", char_start=5, **common)
    insert_violates(cur, UNIQUE, "string_footnote", char_start=6, marker_label="2", body_string_id=body, **common)


def test_lexicon_entry_chunk_rules(lib):
    cur, ids = lib
    lexicon = insert(cur, "lexicon", "lexicon_id", name="Test Lexicon")
    c1, c2, _ = ids["chunks"]
    insert(
        cur, "lexicon_entry", lexicon_id=lexicon, headword="אב", ref_headword="אב", first_chunk_id=c1, segment_count=1
    )
    insert(cur, "lexicon_entry", lexicon_id=lexicon, headword="אב")  # Strong's style: no chunk
    insert_violates(cur, CHECK, "lexicon_entry", lexicon_id=lexicon, headword="x", ref_headword="x", first_chunk_id=c2)
    insert_violates(cur, CHECK, "lexicon_entry", lexicon_id=lexicon, headword="x", ref_headword="x", segment_count=1)
    insert_violates(cur, UNIQUE, "lexicon_entry", lexicon_id=lexicon, headword="אב", ref_headword="אב",
                    first_chunk_id=c2, segment_count=1)  # fmt: skip
    insert_violates(cur, UNIQUE, "lexicon_entry", lexicon_id=lexicon, headword="y", ref_headword="y",
                    first_chunk_id=c1, segment_count=1)  # fmt: skip


def test_node_key_unique_among_siblings(lib):
    cur, ids = lib
    insert_violates(cur, UNIQUE, "node", structure_id=ids["structure"], parent_id=ids["root"], kind="schema",
                    node_key="default")  # fmt: skip
    insert(cur, "node", structure_id=ids["structure"], parent_id=ids["ja"], kind="schema", node_key="default")
    insert_violates(cur, UNIQUE, "node", structure_id=ids["structure"], kind="schema", node_key="Test Work")
    insert_violates(cur, CHECK, "node", structure_id=ids["structure"], kind="leaf")
    insert_violates(cur, CHECK, "node", structure_id=ids["structure"], kind="schema", referenceability="maybe")


def test_chunk_edition_history_one_current_row(lib):
    cur, ids = lib
    common = {"chunk_id": ids["chunks"][0], "edition_id": ids["edition"]}
    insert(cur, "chunk_edition_history", valid_from="2020-01-01", valid_to="2021-01-01", operation="add", **common)
    insert(cur, "chunk_edition_history", valid_from="2021-01-01", operation="edit", **common)
    insert_violates(cur, UNIQUE, "chunk_edition_history", valid_from="2022-01-01", operation="edit", **common)
    insert_violates(cur, CHECK, "chunk_edition_history", valid_from="2022-01-01", valid_to="2023-01-01",
                    operation="delete", **common)  # fmt: skip


def test_edition_key_and_public_ids(lib):
    cur, ids = lib
    # (title, language) is not unique: the owner's edition decisions keep some same-titled groups as separate
    # editions (open decision 1, schema-reference.md section 8)
    # edition_key is the identity (unique, not null); (title, language) repeats when a generic title splits
    insert(cur, "edition", edition_key="zz-en|Test Edition|work=A", title="Test Edition", language="en")
    insert(cur, "edition", edition_key="zz-he|Test Edition", title="Test Edition", language="he")
    insert_violates(cur, UNIQUE, "edition", edition_key="zz-he|Test Edition", title="X", language="he")
    insert_violates(cur, NOT_NULL, "edition", title="No Key", language="he")
    public_id = insert(cur, "edition_work", "public_id", edition_id=ids["edition"], work_id=ids["work"])
    assert re.fullmatch(r"[0-9a-f]{24}", public_id)
    insert(cur, "edition_work", edition_id=insert(cur, "edition", "edition_id", edition_key="zz-E2", title="E2", language="en"),
           work_id=ids["work"], public_id="5f2a0e1c9d3b4a0012345678")  # fmt: skip
    insert_violates(cur, UNIQUE, "edition_work", edition_id=insert(cur, "edition", "edition_id", edition_key="zz-E3",
                    title="E3", language="en"), work_id=ids["work"], public_id="5f2a0e1c9d3b4a0012345678")  # fmt: skip
    insert_violates(cur, CHECK, "edition", edition_key="zz-E4", title="E4", language="en", direction="up")


def test_subtype_rows_match_their_base_kind(lib):
    cur, ids = lib
    insert_violates(cur, CHECK, "jagged_array_node", node_id=ids["root"], depth=1)
    insert_violates(cur, CHECK, "node_level", node_id=ids["root"], level=0, address_type="Integer",
                    section_name_id=insert(cur, "section_name", "section_name_id", name="Test Chapter Zz", name_he="פרק"))  # fmt: skip
    cur.execute("SELECT section_name_id FROM section_name WHERE name = 'Test Chapter Zz'")
    insert(cur, "node_level", node_id=ids["ja"], level=0, address_type="Integer", section_name_id=cur.fetchone()[0])
    note = insert(cur, "external_resource", "external_resource_id", kind="note")
    insert_violates(cur, CHECK, "webpage", external_resource_id=note, url="https://example.com")
    insert(cur, "note", external_resource_id=note)
    topic = insert(cur, "django_topics_topic", "topic_id", slug="test-topic-zz")
    insert_violates(cur, CHECK, "person_topic", topic_id=topic)
    cur.execute("UPDATE django_topics_topic SET subclass = 'person' WHERE topic_id = %s", [topic])
    insert(cur, "person_topic", topic_id=topic, birth_year=1040)


def test_webpage_url_unique_even_when_long(lib):
    cur, _ = lib
    long_url = "https://example.com/" + "a" * 20000
    for _ in range(2):
        resource = insert(cur, "external_resource", "external_resource_id", kind="webpage")
        if _ == 0:
            insert(cur, "webpage", external_resource_id=resource, url=long_url)
        else:
            insert_violates(cur, UNIQUE, "webpage", external_resource_id=resource, url=long_url)


def test_topic_integer_key_in_existing_tables(lib):
    cur, _ = lib
    topic = insert(cur, "django_topics_topic", "topic_id", slug="test-t1-zz")
    pool = insert(cur, "django_topics_topicpool", "id", name="test-pool-zz")
    insert(cur, "django_topics_topic_pools", topic_id=topic, topicpool_id=pool)
    insert_violates(cur, UNIQUE, "django_topics_topic_pools", topic_id=topic, topicpool_id=pool)
    insert_violates(cur, FOREIGN_KEY, "django_topics_topic_pools", topic_id=topic + 1000, topicpool_id=pool)
    insert_violates(cur, UNIQUE, "django_topics_topic", slug="test-t1-zz")
    insert(cur, "django_topics_topicoftheday", topic_id=topic, start_date="2026-01-01", lang="en")
    insert_violates(cur, CHECK, "django_topics_topic", slug="test-t2-zz", subclass="place")
    insert(cur, "topic_title", topic_id=topic, language="en", title_text="T", is_primary=True)


def test_topic_jsonb_scope_and_external_links(lib):
    # owner ruling 2026-11-26: TOPIC_LINK_TYPE_SCOPE and TOPIC_EXTERNAL_LINK are jsonb columns, the tables are gone
    cur, _ = lib
    insert(cur, "topic_link_type", slug="test-is-a-zz", inverse_slug="test-has-a-zz", scope='{"from": ["a"], "to": []}')
    insert(cur, "django_topics_topic", slug="x" * 400, external_links='{"enWikiLink": {"url": "https://e"}}')
    cur.execute("SELECT to_regclass('topic_link_type_scope'), to_regclass('topic_external_link')")
    assert cur.fetchone() == (None, None)


@pytest.mark.usefixtures("later_phase")
def test_later_phase_tables(lib):
    cur, ids = lib
    c1, c2, _ = ids["chunks"]
    # CALENDAR_ENTRY: exactly one target or unresolved_ref
    insert(cur, "calendar_entry", calendar="dafyomi", reading_date="2026-11-25", chunk_id=c1)
    insert_violates(cur, CHECK, "calendar_entry", calendar="dafyomi", reading_date="2026-11-25")
    insert_violates(cur, CHECK, "calendar_entry", calendar="dafyomi", reading_date="2026-11-25", chunk_id=c1,
                    unresolved_ref="x")  # fmt: skip
    # USER_HISTORY: partitioned by user_id; a sheet row or a chunk range
    history_id = insert(cur, "user_history", "user_history_id", user_id=7, start_chunk_id=c1, end_chunk_id=c1)
    cur.execute("SELECT tableoid::regclass::text FROM user_history WHERE user_history_id = %s", [history_id])
    assert cur.fetchone()[0].startswith("user_history_p")
    insert(cur, "user_history", user_id=7, sheet_id=4)
    insert_violates(cur, CHECK, "user_history", user_id=7, sheet_id=4, start_chunk_id=c1, end_chunk_id=c1)
    insert_violates(cur, CHECK, "user_history", user_id=7, start_chunk_id=c1)
    # USER_LAST_PLACE: composite foreign key to the USER_HISTORY row of the read
    insert(cur, "user_last_place", user_id=7, work_id=ids["work"], chunk_id=c2, read_at="2026-11-25",
           user_history_id=history_id)  # fmt: skip
    insert_violates(cur, FOREIGN_KEY, "user_last_place", user_id=8, work_id=ids["work"], chunk_id=c2,
                    read_at="2026-11-25", user_history_id=history_id)  # fmt: skip
    # WORD_FORM: attested_chunk_ids checked against CHUNK
    insert(cur, "word_form", form="אב", attested_chunk_ids=[c1, c2])
    insert_violates(cur, FOREIGN_KEY, "word_form", form="אב", attested_chunk_ids=[c1, -1])
    # GLOBAL_NOTIFICATION: generated public_id, type values
    public_id = insert(cur, "global_notification", "public_id", type="general", content=Json({"en": "hi"}))
    assert re.fullmatch(r"[0-9a-f]{24}", public_id)
    insert_violates(cur, CHECK, "global_notification", type="other")


def test_edition_work_dh_pair_override(lib):
    """Per-book dibbur hamatchil pair (owner ruling 2026-11-26): both columns or neither; the override wins over the
    edition's pair, null inherits it."""
    from text_model.markup.model import resolve_dh_pair
    from text_model.migration.dh_candidates import dh_rules

    cur, ids = lib
    w2 = insert(cur, "work", "work_id", title="Test Work 2")
    cur.execute("UPDATE edition SET dibbur_hamatchil_close = '', dibbur_hamatchil_separator = ' - ' WHERE edition_id = %s",
                (ids["edition"],))  # fmt: skip
    insert(cur, "edition_work", edition_id=ids["edition"], work_id=ids["work"], public_id="ew-test-1")
    insert(cur, "edition_work", edition_id=ids["edition"], work_id=w2, public_id="ew-test-2",
           dibbur_hamatchil_close="", dibbur_hamatchil_separator=" ")  # fmt: skip
    insert_violates(cur, CHECK, "edition_work", edition_id=ids["edition"], work_id=insert(cur, "work", "work_id",
                    title="Test Work 3"), dibbur_hamatchil_close=".")  # fmt: skip
    rules = dh_rules(lambda sql, p: (cur.execute(sql, p), cur.fetchall())[1], "ew.edition_id = %s", (ids["edition"],))
    assert resolve_dh_pair(rules[(ids["edition"], ids["work"])]) == ("", " - ")  # inherits the edition
    assert resolve_dh_pair(rules[(ids["edition"], w2)]) == ("", " ")  # the book's override
