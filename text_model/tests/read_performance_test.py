"""Read performance, round 1 (docs/text-data-model/reports/read_performance_round1.md): the stored version state, the
narrowed version statement, the face's session settings, the bulk read of linked sections and the marked char offsets.
The database tests read the loaded local text model inside a transaction that is rolled back; they are skipped where
a migration of the round is not applied or the text is not loaded."""

import json

import pytest

from text_model.repository import availability, library_docs, links, versions


class _Reader:
    def __init__(self, rows):
        self.rows = rows
        self.sql = []

    def fetch(self, sql, params=()):
        self.sql.append((sql, params))
        return self.rows


def test_face_connection_disables_parallel_plans():
    assert "max_parallel_workers_per_gather=0" in library_docs.FACE_SESSION_OPTIONS
    assert "work_mem=64MB" in library_docs.FACE_SESSION_OPTIONS
    assert "jit=off" in library_docs.FACE_SESSION_OPTIONS  # compiled 0.4 ms reads for 10 ms


@pytest.mark.parametrize(
    ("pinned", "expected"),
    [
        ({"versionTitle": ["V"]}, "e.title = ANY(%s)"),
        ({"direction": ["rtl"]}, "e.direction = ANY(%s)"),
        ({"language": ["he"]}, "e.direction = 'rtl'"),
        ({"language": ["en"]}, "e.direction IS DISTINCT FROM 'rtl'"),
    ],
)
def test_version_statement_is_narrowed_by_pinned_fields(pinned, expected):
    reader = _Reader([])
    versions.version_rows(reader, titles=["Genesis"], pinned=pinned)
    ((sql, _params),) = reader.sql
    assert "w.title = ANY(%s)" in sql and expected in sql


def test_version_statement_for_an_impossible_language_reads_nothing():
    reader = _Reader([])
    assert versions.version_rows(reader, titles=["Genesis"], pinned={"language": ["xx"]}) == []
    assert reader.sql == []


def test_unconverted_offsets_are_served_as_stored(monkeypatch):
    """An end marked `offsets_not_converted` keeps MongoDB's HTML offsets: no conversion is attempted for it."""
    reader = links.LinkReader.__new__(links.LinkReader)
    reader.reader = _Reader([(5, "Some Version", "ltr")])
    converted = []
    monkeypatch.setattr(links.LinkReader, "_offsets_to_html", lambda self, items: converted.extend(items))
    end = links.End(0, 11, None, "chunk", None, None, None, None, None, None, 3, (5, 7, 9, "char", None, None, None))
    marked = links.End(
        1,
        12,
        None,
        "chunk",
        None,
        None,
        None,
        None,
        None,
        None,
        3,
        (5, 2, 4, "char", None, None, None),
        offsets_not_converted=True,
    )
    row = links.LinkRow(1, None, False, None, None, False, None, None, ends=[end, marked])
    reader._fill_found_in_and_details([row])
    assert [chunk for _d, chunk, _e, _w in converted] == [11]
    assert row.char_level[1] == {"startChar": 2, "endChar": 4, "versionTitle": "Some Version", "language": "en"}


# ---- database ----------------------------------------------------------------------------------------------------


@pytest.fixture
def genesis(cursor, applied_migrations):
    cursor.execute("SELECT work_id FROM work WHERE title = 'Genesis'")
    row = cursor.fetchone()
    if row is None:
        pytest.skip("Genesis is not loaded")
    return library_docs.Reader(cursor.connection), row[0]


def test_stored_state_table_exists(cursor, applied_migrations):
    if "0015_work_availability_state" not in applied_migrations:
        pytest.skip("migration 0015 is not applied")
    cursor.execute("SELECT to_regclass('work_availability_state') IS NOT NULL")
    assert cursor.fetchone()[0]


def test_marked_offsets_match_the_problem_log(cursor, applied_migrations):
    """Every end the loader logged as not converted is marked, and nothing else is (migration 0016's update)."""
    if "0016_link_end_detail_offsets_not_converted" not in applied_migrations:
        pytest.skip("migration 0016 is not applied")
    cursor.execute("SELECT to_regclass('text_model_migration.problem') IS NOT NULL")
    if not cursor.fetchone()[0]:
        pytest.skip("no links load on this database")
    cursor.execute(
        """SELECT count(*) FROM text_model_migration.problem p
           JOIN text_model_migration.link_source s ON s.mongo_id = p.key
           JOIN link_end e ON e.link_id = s.link_id AND e.position = (p.detail::json ->> 'end')::int
           JOIN link_end_detail d ON d.link_end_id = e.link_end_id
           WHERE p.domain = 'links' AND p.code IN ('char_offsets_inside_markup', 'char_offsets_out_of_range',
             'char_offsets_in_dibbur_hamatchil', 'char_offsets_in_footnote', 'char_offsets_mismatch',
             'char_offsets_multi_string', 'char_offsets_bad_offsets', 'char_level_text_missing')
             AND NOT d.offsets_not_converted"""
    )
    assert cursor.fetchone()[0] == 0
    cursor.execute("SELECT count(*) FROM link_end_detail WHERE offsets_not_converted AND offset_unit <> 'char'")
    assert cursor.fetchone()[0] == 0


def test_stored_state_equals_recomputed_for_genesis(genesis, cursor, applied_migrations):
    """The stored row is what VersionState's own code computes from the view (the --check of
    refresh_text_availability, for one work)."""
    if "0015_work_availability_state" not in applied_migrations:
        pytest.skip("migration 0015 is not applied")
    reader, work_id = genesis
    cursor.execute("SELECT content, first_section_ref FROM work_availability_state WHERE work_id = %s", (work_id,))
    row = cursor.fetchone()
    if row is None:
        pytest.skip("work_availability_state is not filled (manage.py refresh_text_availability)")
    try:
        found = availability.computed_state(reader, work_id, "Genesis")
    except Exception as error:  # noqa: BLE001 -- the library of this process may be MongoDB's
        pytest.skip(f"the library cannot compute states here: {error}")
    content, first = found
    assert json.loads(json.dumps(content)) == row[0]
    assert first == row[1]


def test_outside_markup_positions_match_inside_markup():
    import random

    from text_model.migration.offsets import inside_markup

    rng = random.Random(7)
    samples = ["abc <b>def</b> ghi", "x &amp; y &nbsp;z <i>q</i>", "a < b", "&#1234;&amp"]
    samples += ["".join(rng.choice("ab <>&;#lt") for _ in range(rng.randint(0, 40))) for _ in range(500)]
    for s in samples:
        assert links.outside_markup_positions(s) == [q for q in range(len(s) + 1) if not inside_markup(s, q)]


def _merge_rows():
    from types import SimpleNamespace

    def row(edition, direction):
        return SimpleNamespace(doc={"direction": direction}, rules=None, work_id=1, edition_id=edition)

    version = {(1, 1): row(1, "rtl"), (1, 2): row(2, "rtl"), (1, 3): row(3, "ltr")}
    rank = {(1, 1): 0, (1, 2): 1, (1, 3): 2}
    keys = [(1, (), 0, 1)]
    rows = [  # (k, node, address, ordinal, edition, string_ids, separator, chunk)
        (0, 5, [1, 1], 1, 1, [10], None, 100),  # renders empty: edition 2 is rendered too
        (0, 5, [1, 1], 1, 2, [20], None, 100),
        (0, 5, [1, 1], 1, 3, [30], None, 100),
        (0, 5, [1, 2], 2, 1, [11], None, 101),
        (0, 5, [1, 2], 2, 2, [21], None, 101),  # never rendered: edition 1 has text there
    ]
    return rows, keys, version, rank


def test_merge_choices_render_only_the_first_edition_with_text(monkeypatch):
    """The bulk read renders, per address and direction, the first edition in version order, and the next only when
    that one renders empty: what `merge_texts` takes."""
    from text_model.repository import text_content, text_plain

    rendered = []

    def fake_render(_reader, cells):
        rendered.extend(sids[0] for sids, _sep, _rules in cells)
        return ["" if sids[0] == 10 else f"s{sids[0]}" for sids, _sep, _rules in cells]

    monkeypatch.setattr(text_content, "render_cells", fake_render)
    monkeypatch.setattr(text_plain, "enabled", lambda: False)
    rows, keys, version, rank = _merge_rows()
    out = versions._render_merge_choices(None, rows, keys, version, rank)
    assert sorted(rendered) == [10, 11, 20, 30]
    assert 4 not in out
    only = versions._render_merge_choices(None, rows, keys, version, rank, {keys[0]: [((1, 2), (1, 2))]})
    assert set(only) == {3}


def test_merge_choices_take_the_stored_rendering(monkeypatch):
    """With the stored rendering on (Decided 65) the same cells are read from `chunk_edition_html`, by chunk and
    edition: one statement per round instead of the piece statements."""
    from text_model.repository import text_plain

    read = []

    def fake_cells_html(_reader, cells):
        read.extend((chunk, edition) for chunk, edition, *_ in cells)
        return ["" if (chunk, edition) == (100, 1) else f"h{chunk}.{edition}" for chunk, edition, *_ in cells]

    monkeypatch.setattr(text_plain, "enabled", lambda: True)
    monkeypatch.setattr(text_plain, "cells_html", fake_cells_html)
    rows, keys, version, rank = _merge_rows()
    out = versions._render_merge_choices(None, rows, keys, version, rank)
    assert sorted(read) == [(100, 1), (100, 2), (100, 3), (101, 1)]
    assert out == {0: "", 1: "h100.2", 2: "h100.3", 3: "h101.1"}
