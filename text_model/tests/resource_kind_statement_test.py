"""The statements that look targets up by the kind of their resource read it from `resource_target.resource_kind`
(migration 0025): in the index condition, never by joining each target to `external_resource`. The first tests need no
database; the last runs the statements on a few rows, rolled back."""

import re

import pytest

from text_model.repository.api_book import _RELATED_TOPICS_SQL
from text_model.repository.api_related import TARGETS_SQL
from text_model.repository.topics import REF_HITS_SQL, UNRESOLVED_SQL, unresolved_statement
from text_model.tests.constraints_test import insert, lib  # noqa: F401 -- `lib` is a fixture

KINDS = ("webpage", "manuscript_page", "media", "ref_topic_link", "note", "guide")


@pytest.mark.parametrize("sql", [REF_HITS_SQL, UNRESOLVED_SQL, TARGETS_SQL, _RELATED_TOPICS_SQL])
def test_the_kind_is_read_from_the_target(sql):
    assert not re.search(r"\bexternal_resource\b", sql)


@pytest.mark.parametrize(
    ("sql", "condition"),
    [
        (REF_HITS_SQL, "rt.resource_kind = %(kind)s"),
        (TARGETS_SQL, "rt.resource_kind = ANY(%(kinds)s)"),
        (_RELATED_TOPICS_SQL, "rt.resource_kind = 'ref_topic_link'"),
    ],
)
def test_every_way_to_a_target_is_limited_to_the_kind(sql, condition):
    # by chunk, by range anchor (or a target kept as written), by node anchor (or any anchor of the work)
    hits = sql[sql.index("hit AS (") :]
    assert len(re.findall(r"SELECT rt\.\w+ FROM", hits)) == hits.count(condition) == 3


def test_statements_find_the_targets_of_each_kind(lib):  # noqa: F811
    cur, ids = lib
    chunk, other, last = ids["chunks"]
    for ordinal, c in enumerate(ids["chunks"], 1):
        insert(cur, "placement", structure_id=ids["structure"], node_id=ids["ja"], chunk_id=c, ordinal=ordinal,
               address_numbers=[1, ordinal])  # fmt: skip
    cur.execute(
        "INSERT INTO anchor (kind, structure_id, start_chunk_id, end_chunk_id, ordinal_range) "
        "VALUES ('range', %s, %s, %s, int8range(1, 3)) RETURNING anchor_id",
        (ids["structure"], chunk, other),
    )
    range_anchor = cur.fetchone()[0]
    node_anchor = insert(cur, "anchor", "anchor_id", kind="node", structure_id=ids["structure"], node_id=ids["root"])
    expected = {}
    for kind in KINDS:
        targets = [{"chunk_id": chunk}, {"anchor_id": range_anchor}, {"anchor_id": node_anchor}]
        if kind == "webpage":
            targets += [{"chunk_id": chunk}] * 50
        found = expected.setdefault(kind, set())
        for target in [*targets, {"chunk_id": last}, {"unresolved_ref": "Test Work 9:9"}]:
            resource = insert(cur, "external_resource", "external_resource_id", kind=kind)
            row = insert(cur, "resource_target", "resource_target_id", external_resource_id=resource,
                         resource_kind=kind, role="anchor", **target)  # fmt: skip
            if target in targets:
                found.add((resource, row))
            elif "unresolved_ref" in target:
                written = resource
        cur.execute(*unresolved_statement(kind, ["Test Work%"]))
        assert cur.fetchall() == [(written, "Test Work 9:9")]

    params = {"nodes": [ids["ja"]], "chunks": [chunk], "s": ids["structure"], "lo": 1, "hi": 1, "ords": [1]}
    for kind in KINDS:
        cur.execute(REF_HITS_SQL, {**params, "kind": kind})
        assert sorted(cur.fetchall()) == sorted((resource,) for resource, _ in expected[kind])
    kinds = ["ref_topic_link", "media", "guide"]
    cur.execute(TARGETS_SQL, {**params, "kinds": kinds})
    rows = cur.fetchall()
    assert sorted((r[0], r[1]) for r in rows) == sorted((k, resource) for k in kinds for resource, _ in expected[k])
