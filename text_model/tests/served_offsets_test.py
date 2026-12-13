"""The stored served offsets (text_model/repository/served_offsets.py; complete-model.md Decided 65): the readers
serve them without converting, convert on read when a row has none or while a parity oracle replaces the renderer,
and the stored values equal their derivation. The database tests read the loaded local text model inside a
transaction that is rolled back; they are skipped where migration 0022 is not applied or nothing is derived yet
(`manage.py check_served_offsets --repair`)."""

import pytest

from text_model.repository import library_docs, links, served_offsets, text_content, topics


class _Reader:
    def __init__(self, rows):
        self.rows = rows
        self.sql = []

    def fetch(self, sql, params=()):
        self.sql.append((sql, params))
        return self.rows


def _link_row(served):
    end = links.End(0, 11, None, "chunk", None, None, None, None, None, None, 3, (5, 7, 9, "char", None, None, None))
    end.served = served
    return links.LinkRow(1, None, False, None, None, False, None, None, ends=[end])


def _link_reader(monkeypatch, converted):
    reader = links.LinkReader.__new__(links.LinkReader)
    reader.reader = _Reader([(5, "Some Version", "ltr")])
    monkeypatch.setattr(links.LinkReader, "_offsets_to_html", lambda self, items: converted.extend(items))
    return reader


def test_link_end_serves_its_stored_offsets_without_converting(monkeypatch):
    converted = []
    row = _link_row((12, 19))
    _link_reader(monkeypatch, converted)._fill_found_in_and_details([row])
    assert converted == []
    assert row.char_level[0] == {"startChar": 12, "endChar": 19, "versionTitle": "Some Version", "language": "en"}


def test_link_end_without_stored_offsets_is_converted_on_read(monkeypatch):
    converted = []
    row = _link_row(None)
    _link_reader(monkeypatch, converted)._fill_found_in_and_details([row])
    assert [(chunk, edition) for _d, chunk, edition, _w in converted] == [(11, 5)]
    assert row.char_level[0]["startChar"] == 7  # the stand-in conversion changed nothing


def test_link_end_is_converted_on_read_while_an_oracle_replaces_the_renderer(monkeypatch):
    converted = []
    monkeypatch.setattr(text_content, "RENDER_OVERRIDE", [lambda parsed, rules: ""])
    _link_reader(monkeypatch, converted)._fill_found_in_and_details([_link_row((12, 19))])
    assert len(converted) == 1


def _target_row(chunk=11, start=3, end=6, matched="abc", edition=5, stored=(None, None, None)):
    row = [None] * 32
    row[0], row[13], row[14], row[15] = 1, 40, 46, chunk
    row[20], row[21], row[22], row[23], row[28] = start, end, matched, edition, 9
    row[29], row[30], row[31] = stored
    return tuple(row)


def _topic_reader(monkeypatch, asked):
    reader = topics.TopicLinkReader.__new__(topics.TopicLinkReader)
    reader.reader = _Reader([(5, "Some Version", "rtl")])

    def strings(self, triples):
        asked.extend(sorted(triples))
        return {(c, e): ("0123456789", lambda s, e_: (s + 1, e_ + 1), "xxxabc") for c, e, _w in triples}

    monkeypatch.setattr(topics.TopicLinkReader, "_strings", strings)
    return reader


def test_target_serves_its_stored_values_without_converting(monkeypatch):
    asked = []
    reader = _topic_reader(monkeypatch, asked)
    out = reader._char_level([_target_row(stored=(20, 27, "<i>abc</i>")), _target_row(stored=(8, 11, None))])
    assert asked == []
    assert out == {1: {"startChar": 8, "endChar": 11, "versionTitle": "Some Version", "language": "he", "text": "abc"}}
    out = reader._char_level([_target_row(stored=(20, 27, "<i>abc</i>"))])
    assert (out[1]["startChar"], out[1]["endChar"], out[1]["text"]) == (20, 27, "<i>abc</i>")


def test_target_without_stored_values_is_converted_on_read(monkeypatch):
    asked = []
    out = _topic_reader(monkeypatch, asked)._char_level([_target_row()])
    assert asked == [(11, 5, 9)]
    assert (out[1]["startChar"], out[1]["endChar"], out[1]["text"]) == (4, 7, "456")  # the stand-in's html slice


def test_target_is_converted_on_read_while_an_oracle_replaces_the_renderer(monkeypatch):
    asked = []
    monkeypatch.setattr(text_content, "RENDER_OVERRIDE", [lambda parsed, rules: ""])
    _topic_reader(monkeypatch, asked)._char_level([_target_row(stored=(20, 27, None))])
    assert asked == [(11, 5, 9)]


def test_target_without_offsets_serves_the_original_ones(monkeypatch):
    out = _topic_reader(monkeypatch, [])._char_level([_target_row(start=None, end=None)])
    assert (out[1]["startChar"], out[1]["endChar"], out[1]["text"]) == (40, 46, "abc")


def test_served_char():
    entry = ("<b>ab</b>cd", lambda s, e: (s + 3, e + 7) if s == 0 else None, "abcd")
    assert topics.served_char(None, 1, 2, "m") == (1, 2, "m")  # no single string: as stored
    assert topics.served_char(entry, 1, 2, "b") == (1, 2, "b")  # the conversion is not defined there
    assert topics.served_char(entry, 0, 2, "ab") == (3, 9, "ab</b>")  # the html between the served offsets
    assert topics.served_char(entry, 0, 2, "zz") == (3, 9, "zz")  # the matched text is not the plain text there


def test_offset_map_matches_plain_to_html():
    """`topics.OffsetMap` (one map per string) and `links.plain_to_html` (one conversion) are the same rule."""
    cases = [
        ("abc <b>def</b> ghi", "abc def ghi", 0),
        ("x &amp; y <i>q</i>", "x & y q", 0),
        ("<b>dh.</b> body <i>text</i>", "body text", len("<b>dh.</b> ")),
        ("plain", "plain", 0),
    ]
    for html, plain, prefix in cases:
        offsets = topics.OffsetMap(html, plain, prefix).html_offsets
        for start in range(len(plain) + 1):
            for end in range(start, len(plain) + 1):
                assert offsets(start, end) == links.plain_to_html(html, plain, prefix, start, end), (html, start, end)


# ---- database ----------------------------------------------------------------------------------------------------


@pytest.fixture
def reader(cursor, applied_migrations):
    if "0022_served_offsets" not in applied_migrations:
        pytest.skip("migration 0022 is not applied")
    return library_docs.Reader(cursor.connection)


def test_stored_link_offsets_equal_their_conversion(reader, cursor):
    cursor.execute(
        """SELECT d.link_end_id FROM link_end_detail d JOIN link_end e USING (link_end_id)
           WHERE d.html_start_offset IS NOT NULL AND d.html_start_offset <> d.start_offset
           ORDER BY d.link_end_id LIMIT 200"""
    )
    ids = [r[0] for r in cursor.fetchall()]
    if not ids:
        pytest.skip("no served offsets are stored (manage.py check_served_offsets --repair)")
    where = "AND d.link_end_id = ANY(%s)"
    assert served_offsets.link_differences(reader, where, (ids,)) == []
    cursor.execute(
        "UPDATE link_end_detail SET html_start_offset = html_start_offset + 1 WHERE link_end_id = %s "
        "RETURNING html_start_offset, html_end_offset",
        (ids[0],),
    )
    wrong_start, end = cursor.fetchone()
    cursor.execute("UPDATE link_end_detail SET html_start_offset = NULL WHERE link_end_id = %s", (ids[1],))
    found = served_offsets.link_differences(reader, where, (ids,))
    assert [(i, stored[0]) for i, stored, _derived in found] == [(ids[0], wrong_start), (ids[1], None)]
    assert found[0][2] == (wrong_start - 1, end)

    def execute_values(sql, rows, template):
        import psycopg2.extras

        psycopg2.extras.execute_values(cursor, sql, rows, template=template)

    assert served_offsets.store_links(execute_values, found) == 2
    assert served_offsets.link_differences(reader, where, (ids,)) == []  # rolled back by the fixture


def test_stored_target_values_equal_their_conversion(reader, cursor):
    cursor.execute(
        """SELECT resource_target_id FROM resource_target
           WHERE html_start_offset IS NOT NULL AND (html_matched_text IS NOT NULL OR html_start_offset <> start_offset)
           ORDER BY resource_target_id LIMIT 300"""
    )
    ids = [r[0] for r in cursor.fetchall()]
    if not ids:
        pytest.skip("no served offsets are stored (manage.py check_served_offsets --repair)")
    where = "AND rt.resource_target_id = ANY(%s)"
    assert served_offsets.target_differences(reader, where, (ids,)) == []
    cursor.execute(
        "UPDATE resource_target SET html_end_offset = html_end_offset + 2 WHERE resource_target_id = %s", (ids[0],)
    )
    found = served_offsets.target_differences(reader, where, (ids,))
    assert [i for i, _stored, _derived in found] == [ids[0]]  # rolled back by the fixture


def test_link_reader_serves_what_it_would_convert(reader, cursor):
    """A link read with the stored offsets equals the same read with every end converted on read."""
    cursor.execute(
        """SELECT e.link_id FROM link_end_detail d JOIN link_end e USING (link_end_id)
           WHERE d.html_start_offset IS NOT NULL AND d.html_start_offset <> d.start_offset
           ORDER BY e.link_id LIMIT 50"""
    )
    ids = sorted({r[0] for r in cursor.fetchall()})
    if not ids:
        pytest.skip("no served offsets are stored (manage.py check_served_offsets --repair)")
    link_reader = links.LinkReader(cursor.connection)
    stored = link_reader.load(ids)
    link_reader._fill_found_in_and_details(stored)
    on_read = link_reader.load(ids)
    for row in on_read:
        for end in row.ends:
            end.served = None
    link_reader._fill_found_in_and_details(on_read)
    assert [r.char_level for r in stored] == [r.char_level for r in on_read]
    assert any(r.char_level for r in stored)
