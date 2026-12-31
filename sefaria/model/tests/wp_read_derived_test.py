"""
Write-path cases of read performance round 2 (complete-model.md Decided 65; Postgres only: the data are Postgres
rows): a text write keeps the stored rendering of the cells it writes (`chunk_edition_html`) and the stored served
offsets of the link ends and topic-link targets that point at them (`link_end_detail.html_*`,
`resource_target.html_*`) equal to their derivation, which is what `manage.py check_rendered_text` and
`check_served_offsets` compare for the whole library.
"""

import pytest

import sefaria.model as model
import sefaria.tracker as tracker
from sefaria.model.tests.wp_revert_positions_test import _cell, _execute, _link_detail, _resource_target
from sefaria.model.tests.write_path_support import BACKEND, TEST_UID, TitleRegistry, make_simple_index, vtitle

pytestmark = pytest.mark.skipif(BACKEND != "postgres", reason="the derived data are Postgres rows")


@pytest.fixture
def titles():
    reg = TitleRegistry()
    yield reg
    reg.purge()


@pytest.fixture
def book(titles):
    title, he = titles.new("Derived")
    make_simple_index(title, he)
    return title


def _reader():
    from text_model.repository.library_docs import Reader

    return Reader()


def _work_id(title):
    return _execute("SELECT work_id FROM work WHERE title = %s", (title,))[0][0]


def _stored_rendering(chunk, edition):
    rows = _execute("SELECT html FROM chunk_edition_html WHERE chunk_id = %s AND edition_id = %s", (chunk, edition))
    return rows[0][0] if rows else None


def _served(table, key, row_id, columns="html_start_offset, html_end_offset"):
    return tuple(_execute(f"SELECT {columns} FROM {table} WHERE {key} = %s", (row_id,))[0])


class TestStoredRendering:
    def test_text_write_stores_what_a_read_renders(self, book):
        from text_model.repository import text_plain

        vt = vtitle("Rendered")
        first = ["Plain words", "With <b>bold</b> and <i>italic</i>", 'A footnote<sup>1</sup><i class="footnote">n</i>']
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1"), vt, "en", first, direction="ltr")
        chunk, edition = _cell(book, f"{book} 1:2", vt)
        assert _stored_rendering(chunk, edition) == "With <b>bold</b> and <i>italic</i>"
        count, differing = text_plain.differences(_reader(), _work_id(book))
        assert (count, differing) == (3, [])
        misses = text_plain.MISSES
        assert model.Ref(f"{book} 1").text("en", vtitle=vt).text == first
        assert misses == text_plain.MISSES  # served from the stored rows

        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:2"), vt, "en", "Now <i>changed</i>")
        assert _stored_rendering(chunk, edition) == "Now <i>changed</i>"
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:3"), vt, "en", "")
        count, differing = text_plain.differences(_reader(), _work_id(book))
        assert (count, differing) == (2, [])  # the emptied cell lost its row with its chunk-edition
        assert model.Ref(f"{book} 1").text("en", vtitle=vt).text == ["Plain words", "Now <i>changed</i>"]

    def test_read_without_a_stored_row_renders_it(self, book):
        from text_model.repository import text_plain

        vt = vtitle("Missing")
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1"), vt, "en", ["one", "<b>two</b>"], direction="ltr")
        chunk, edition = _cell(book, f"{book} 1:2", vt)
        _execute("DELETE FROM chunk_edition_html WHERE chunk_id = %s AND edition_id = %s", (chunk, edition))
        misses = text_plain.MISSES
        assert model.Ref(f"{book} 1").text("en", vtitle=vt).text == ["one", "<b>two</b>"]
        assert misses + 1 == text_plain.MISSES
        count, differing = text_plain.differences(_reader(), _work_id(book))
        assert [(c, e, stored, rendered) for c, e, stored, rendered in differing] == [
            (chunk, edition, None, "<b>two</b>")
        ]


class TestServedOffsets:
    def test_text_write_keeps_the_served_offsets(self, book):
        from text_model.repository import served_offsets

        vt = vtitle("Served")
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1"), vt, "en",
                            ["The <b>quick</b> brown fox", "b"], direction="ltr")  # fmt: skip
        chunk, edition = _cell(book, f"{book} 1:1", vt)
        other = _cell(book, f"{book} 1:2", vt)[0]
        # rows written around the model have no served values yet: "brown" is at 10..15 of the plain text
        end = _link_detail(chunk, other, edition, 10, 15)
        target = _resource_target(chunk, edition, 10, 15)
        _execute("UPDATE resource_target SET matched_text = 'brown' WHERE resource_target_id = %s", (target,))
        assert _served("link_end_detail", "link_end_id", end) == (None, None)
        where_end, where_target = "AND d.link_end_id = %s", "AND rt.resource_target_id = %s"
        assert served_offsets.link_differences(_reader(), where_end, (end,)) == [(end, (None, None), (17, 22))]

        # the edit moves the plain offsets (15..20) and the served ones follow: 7 characters of tags before them
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:1"), vt, "en", "A <b>quick</b> little brown fox")
        assert _served("link_end_detail", "link_end_id", end, "start_offset, end_offset") == (15, 20)
        assert _served("link_end_detail", "link_end_id", end) == (22, 27)
        columns = "html_start_offset, html_end_offset, html_matched_text"
        assert _served("resource_target", "resource_target_id", target, columns) == (22, 27, None)
        assert served_offsets.link_differences(_reader(), where_end, (end,)) == []
        assert served_offsets.target_differences(_reader(), where_target, (target,)) == []

        # without markup before the marked words the served offsets are the plain ones
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:1"), vt, "en", "A quick little brown fox")
        assert _served("resource_target", "resource_target_id", target, columns) == (15, 20, None)

        # emptied: there is no string to count in, the offsets are served as stored
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:1"), vt, "en", "")
        assert _served("link_end_detail", "link_end_id", end) == (15, 20)
        assert served_offsets.link_differences(_reader(), where_end, (end,)) == []
        assert served_offsets.target_differences(_reader(), where_target, (target,)) == []
