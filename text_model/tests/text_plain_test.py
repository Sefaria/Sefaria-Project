"""The stored rendering of text (`chunk_edition_html`, text_model/repository/text_plain.py; complete-model.md Decided
65): on by default, the face reads it in one statement, a chunk-edition without a row is rendered from its pieces,
and a row follows its chunk-edition. The database tests read the loaded local text model inside a transaction that
is rolled back, and are skipped when the table is not filled (`manage.py check_rendered_text --repair`)."""

import pytest

from text_model.repository import library_docs, text_content, text_plain, versions


def test_stored_rendering_is_read_by_default(settings, monkeypatch):
    assert text_plain.enabled() is True
    settings.TEXT_RENDERED_CACHE = False
    assert text_plain.enabled() is False
    settings.TEXT_RENDERED_CACHE = True
    # a parity oracle that replaces the renderer gets the renderer, not the stored strings
    monkeypatch.setattr(text_content, "RENDER_OVERRIDE", [lambda parsed, rules: ""])
    assert text_plain.enabled() is False


class _Layout:
    structure_id = 7
    root_id = None
    by_path: dict = {}

    def node_for_path(self, path):
        from text_model.repository.text_content import LayoutNode

        return LayoutNode(node_id=3, path=(), kind="jagged_array", depth=1)

    def jagged_nodes(self):
        return []


@pytest.mark.parametrize("flag", [False, True])
def test_face_reads_stored_rendering_only_when_enabled(monkeypatch, flag):
    calls = []
    monkeypatch.setattr(text_plain, "enabled", lambda: flag)
    monkeypatch.setattr(text_plain, "node_html", lambda *a: calls.append("plain") or {(3, 1): [((1,), "x")]})
    monkeypatch.setattr(text_plain, "structure_html", lambda *a: calls.append("plain") or {})
    monkeypatch.setattr(text_content, "node_cells", lambda *a: calls.append("cells") or [])
    monkeypatch.setattr(text_content, "structure_cells", lambda *a: calls.append("cells") or [])
    monkeypatch.setattr(text_content, "render_node_rows", lambda *a: calls.append("render") or {(3, 1): [((1,), "x")]})

    class Row:
        edition_id, rules = 1, None

    loader = versions.SliceLoader(None, _Layout(), ())
    loader.add(Row())
    assert loader.chapter(1) == ["x"]
    versions.version_chapter(None, _Layout(), 1, None)
    assert calls == (["plain", "plain"] if flag else ["cells", "render", "cells", "render"])


class _Rows:
    """A reader that answers the first statement with `rows` and counts statements."""

    def __init__(self, rows):
        self.rows = rows
        self.sql = []

    def fetch(self, sql, params=()):
        self.sql.append(sql)
        return self.rows


def test_missing_row_is_rendered_from_its_pieces(monkeypatch):
    rendered = []

    def fake_render(_reader, cells):
        rendered.extend(cells)
        return [f"rendered {sids}" for sids, _sep, _rules in cells]

    monkeypatch.setattr(text_content, "render_cells", fake_render)
    monkeypatch.setattr(text_plain, "MISSES", 0)
    reader = _Rows(
        [(3, [1, 1], 7, "stored", None, None), (3, [1, 2], 7, None, [42], None), (3, [1, 3], 7, "", None, None)]
    )
    out = text_plain.node_html(reader, [3], [7], (1,), (1, 9), {7: "rules"})
    assert out == {(3, 7): [((1, 1), "stored"), ((1, 2), "rendered [42]"), ((1, 3), "")]}
    assert rendered == [([42], None, "rules")]
    assert len(reader.sql) == 1
    assert text_plain.MISSES == 1


def test_cells_html_reads_the_rows_and_renders_the_missing(monkeypatch):
    monkeypatch.setattr(text_content, "render_cells", lambda _r, cells: [f"r{sids[0]}" for sids, _s, _rules in cells])
    reader = _Rows([(1, 7, "a"), (2, 7, "b")])
    cells = [(2, 7, [20], None, None), (3, 7, [30], None, None), (1, 7, [10], None, None)]
    assert text_plain.cells_html(reader, cells) == ["b", "r30", "a"]
    assert len(reader.sql) == 1
    assert text_plain.cells_html(reader, []) == []


@pytest.fixture
def reader(cursor):
    cursor.execute("SELECT to_regclass('chunk_edition_html') IS NOT NULL")
    if not cursor.fetchone()[0]:
        pytest.skip("migration 0011 (chunk_edition_html) is not applied")
    cursor.execute(
        """SELECT w.work_id, ew.edition_id FROM work w JOIN edition_work ew USING (work_id)
           JOIN edition e USING (edition_id) WHERE w.title = 'Genesis' AND e.title = 'Miqra according to the Masorah'"""
    )
    row = cursor.fetchone()
    if row is None:
        pytest.skip("Genesis is not loaded")
    cursor.execute("SELECT 1 FROM chunk_edition_html WHERE edition_id = %s LIMIT 1", (row[1],))
    if cursor.fetchone() is None:
        pytest.skip("chunk_edition_html is not filled for Genesis")
    return library_docs.Reader(cursor.connection), row[0], row[1]


def _genesis_node(reader, work_id):
    return text_content.work_layout(reader, work_id).node_for_path(())


def test_stored_section_matches_rendered_pieces(reader):
    r, work_id, edition_id = reader
    node = _genesis_node(r, work_id)
    lo, hi = (1,), (1, text_content.MAX_INT)
    plain = text_plain.section_plain(r, node.node_id, [edition_id], lo, hi)
    rendered = text_plain.section_rendered(r, work_id, node.node_id, [edition_id], lo, hi)
    one = text_plain.section_rendered_one_statement(r, work_id, node.node_id, [edition_id], lo, hi)
    assert plain == rendered == one
    assert len(plain[(node.node_id, edition_id)]) == 31
    agg = text_plain.section_plain_aggregated(r, node.node_id, [edition_id], lo, hi)
    assert agg[edition_id] == [html for _a, html in plain[(node.node_id, edition_id)]]
    before = r.statements
    assert text_plain.node_html(r, [node.node_id], [edition_id], lo, hi) == rendered
    assert r.statements == before + 1  # one statement serves a section from the stored rendering


def test_whole_structure_is_one_statement(reader):
    r, work_id, edition_id = reader
    layout = text_content.work_layout(r, work_id)
    before = r.statements
    stored = text_plain.structure_html(r, layout.structure_id, [edition_id])
    assert r.statements == before + 1
    assert stored == text_plain.structure_rendered(r, work_id, layout.structure_id, [edition_id])


def test_section_without_its_rows_reads_the_same(reader, cursor, monkeypatch):
    """A chunk-edition whose stored rendering is missing is rendered from its pieces: same strings, more statements."""
    r, work_id, edition_id = reader
    node = _genesis_node(r, work_id)
    lo, hi = (1,), (1, text_content.MAX_INT)
    rules = text_content.rules_for(r, work_id, [edition_id])
    whole = text_plain.node_html(r, [node.node_id], [edition_id], lo, hi, rules)
    cursor.execute(
        """DELETE FROM chunk_edition_html h USING placement p
           WHERE p.chunk_id = h.chunk_id AND p.node_id = %s AND h.edition_id = %s
             AND p.address_numbers IN (ARRAY[1, 2], ARRAY[1, 5])""",
        (node.node_id, edition_id),
    )
    assert cursor.rowcount == 2
    monkeypatch.setattr(text_plain, "MISSES", 0)
    before = r.statements
    assert text_plain.node_html(r, [node.node_id], [edition_id], lo, hi, rules) == whole
    assert text_plain.MISSES == 2
    assert r.statements > before + 1  # rolled back by the fixture


def test_check_finds_a_row_that_differs_and_store_repairs_it(reader, cursor):
    r, work_id, edition_id = reader
    count, diffs = text_plain.differences(r, work_id, [edition_id])
    assert count > 1000
    assert diffs == []
    cursor.execute("SELECT chunk_id, html FROM chunk_edition_html WHERE edition_id = %s LIMIT 2", (edition_id,))
    (changed, html), (dropped, dropped_html) = cursor.fetchall()
    cursor.execute(
        "UPDATE chunk_edition_html SET html = html || ' x' WHERE chunk_id = %s AND edition_id = %s",
        (changed, edition_id),
    )
    cursor.execute("DELETE FROM chunk_edition_html WHERE chunk_id = %s AND edition_id = %s", (dropped, edition_id))
    _count, diffs = text_plain.differences(r, work_id, [edition_id])
    assert sorted(diffs) == sorted(
        [(changed, edition_id, html + " x", html), (dropped, edition_id, None, dropped_html)]
    )
    assert text_plain.store(cursor, [(c, e, rendered) for c, e, _stored, rendered in diffs]) == 2
    assert text_plain.differences(r, work_id, [edition_id])[1] == []  # rolled back by the fixture


def test_rows_go_with_their_chunk_edition(reader, cursor):
    _r, _work_id, edition_id = reader
    cursor.execute("SELECT chunk_id FROM chunk_edition_html WHERE edition_id = %s LIMIT 1", (edition_id,))
    (chunk_id,) = cursor.fetchone()
    cursor.execute("DELETE FROM chunk_edition WHERE chunk_id = %s AND edition_id = %s", (chunk_id, edition_id))
    cursor.execute(
        "SELECT count(*) FROM chunk_edition_html WHERE chunk_id = %s AND edition_id = %s", (chunk_id, edition_id)
    )
    assert cursor.fetchone()[0] == 0  # rolled back by the fixture


def test_rows_follow_a_chunk_edition_that_moves_to_another_edition(reader, cursor, applied_migrations):
    """A version that changes its identity moves its chunk-editions by updating `edition_id`
    (write_versions.move_work_edition): the stored rendering follows (ON UPDATE CASCADE, migration 0021)."""
    if "0021_chunk_edition_html_rendered_cache" not in applied_migrations:
        pytest.skip("migration 0021 is not applied")
    _r, _work_id, edition_id = reader
    cursor.execute("SELECT chunk_id, html FROM chunk_edition_html WHERE edition_id = %s LIMIT 1", (edition_id,))
    chunk_id, html = cursor.fetchone()
    cursor.execute(
        """SELECT e.edition_id FROM edition e WHERE NOT EXISTS (
               SELECT 1 FROM chunk_edition ce WHERE ce.chunk_id = %s AND ce.edition_id = e.edition_id) LIMIT 1""",
        (chunk_id,),
    )
    (other,) = cursor.fetchone()
    cursor.execute(
        "UPDATE chunk_edition SET edition_id = %s WHERE chunk_id = %s AND edition_id = %s",
        (other, chunk_id, edition_id),
    )
    cursor.execute(
        "SELECT edition_id, html FROM chunk_edition_html WHERE chunk_id = %s AND html = %s", (chunk_id, html)
    )
    assert (other, html) in cursor.fetchall()  # rolled back by the fixture
