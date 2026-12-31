"""The lookup of targets kept as written (`resource_target.unresolved_ref`) by the prefix of their ref
(text_model/repository/topics.py): one LIKE per prefix, so that each can be an index range, with the values as
parameters. No database is needed."""

import pytest

from text_model.repository.topics import TargetHits, like_prefix, unresolved_statement


@pytest.mark.parametrize(
    ("text", "pattern"),
    [
        ("Genesis", "Genesis%"),
        ("Rashi on Genesis 1:2", "Rashi on Genesis 1:2%"),
        ("100% Torah", r"100\% Torah%"),
        ("a_b", r"a\_b%"),
        ("a\\b", r"a\\b%"),
        (r"\%_", r"\\\%\_%"),
        ("", "%"),
    ],
)
def test_like_prefix_escapes_the_text(text, pattern):
    assert like_prefix(text) == pattern


def test_one_like_term_per_pattern_with_the_values_as_parameters():
    patterns = ["Genesis 1:2", "Genesis 1:2:%", r"100\% {x} %(kind)s' OR 1=1 --%"]
    sql, params = unresolved_statement("guide", patterns)
    assert (
        "WHERE rt.resource_kind = %(kind)s AND rt.unresolved_ref IS NOT NULL AND (rt.unresolved_ref LIKE %(p0)s OR rt.unresolved_ref LIKE %(p1)s "
        "OR rt.unresolved_ref LIKE %(p2)s)"
    ) in sql
    assert params == {"kind": "guide", "p0": patterns[0], "p1": patterns[1], "p2": patterns[2]}
    # every placeholder has its value, and no value is written into the statement
    assert "ANY(" not in sql
    assert "Genesis" not in sql
    assert sql % dict.fromkeys(params, "?")


def test_no_pattern_matches_nothing():
    sql, params = unresolved_statement("guide", [])
    assert "AND (FALSE)" in sql
    assert params == {"kind": "guide"}


class _Index:
    def __init__(self, title):
        self.title = title


class _Ref:
    def __init__(self, title):
        self.index = _Index(title)


def test_target_hits_asks_once_per_title():
    asked = []

    class Reader:
        def fetch(self, sql, params=()):
            asked.append((sql, params))
            return []

    hits = TargetHits(Reader(), None, "media")
    assert hits._unresolved([_Ref("Job"), _Ref("A_B"), _Ref("Job")]) == []
    assert asked == [unresolved_statement("media", [r"A\_B%", "Job%"])]
    assert hits._unresolved([]) == []
    assert len(asked) == 1
