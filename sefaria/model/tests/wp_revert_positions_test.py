"""
Write-path cases added with the Postgres write path (complete-model.md Decided 58): revert on the new history, and
what an edit does to character positions that point into the edited string.

* Revert: `sefaria.history.text_at_revision` + `tracker.modify_text(type="revert")`, what `/api/revert` runs. On
  MongoDB revert is broken before any migration: `log_text` writes no `revision`, and `text_at_revision` reads
  `r["revision"]` (step4_surface_inventory.md 2.4); the Mongo case pins that crash. On Postgres `revision` is the
  history row id and revert returns the text that row recorded.
* Positions (Postgres only: the positions are rows of LINK_END_DETAIL / RESOURCE_TARGET): when a string is edited,
  the marked words are looked for in the new text; found exactly once, the offsets move; otherwise the record is
  kept unchanged and recorded as stale (problem `char_offsets_stale_after_edit`); never deleted.
"""

import pytest

import sefaria.model as model
import sefaria.tracker as tracker
from sefaria.history import text_at_revision
from sefaria.model.tests.write_path_support import BACKEND, TEST_UID, TitleRegistry, make_simple_index, vtitle


@pytest.fixture
def titles():
    reg = TitleRegistry()
    yield reg
    reg.purge()


@pytest.fixture
def book(titles):
    title, he = titles.new("Revert")
    make_simple_index(title, he)
    return title


def _en(ref, vt):
    return model.Ref(ref).text("en", vtitle=vt).text


def _history(title):
    return list(model.HistorySet({"ref": {"$regex": f"^{title}"}}, sort=[("date", 1)]))


class TestRevert:
    @pytest.mark.skipif(BACKEND != "mongo", reason="MongoDB characterization")
    def test_revert_crashes_on_mongo(self, book):
        vt = vtitle("RevertMongo")
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:1"), vt, "en", "first", direction="ltr")
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:1"), vt, "en", "second")
        # CHARACTERIZATION: history rows carry no `revision`, which text_at_revision reads
        with pytest.raises(KeyError):
            text_at_revision(f"{book} 1:1", vt, "en", 1)

    @pytest.mark.skipif(BACKEND != "postgres", reason="revert works on the Postgres history")
    def test_revert_to_an_earlier_revision(self, book):
        vt = vtitle("Revert")
        ref = f"{book} 1:1"
        tracker.modify_text(TEST_UID, model.Ref(ref), vt, "en", "first <b>bold</b>", direction="ltr")
        tracker.modify_text(TEST_UID, model.Ref(ref), vt, "en", "second")
        tracker.modify_text(TEST_UID, model.Ref(ref), vt, "en", "third")
        h = _history(book)
        assert [x.rev_type for x in h] == ["add text", "edit text", "edit text"]
        assert all(isinstance(x.revision, int) for x in h)
        assert text_at_revision(ref, vt, "en", h[0].revision) == "first <b>bold</b>"
        assert text_at_revision(ref, vt, "en", h[1].revision) == "second"

        tracker.modify_text(TEST_UID, model.Ref(ref), vt, "en", text_at_revision(ref, vt, "en", h[0].revision),
                            type="revert")  # fmt: skip
        assert _en(ref, vt) == "first <b>bold</b>"
        h = _history(book)
        assert [x.rev_type for x in h] == ["add text", "edit text", "edit text", "revert text"]
        # the diff shown for the revert is computed from the two string lists
        assert "first" in h[-1].diff_html

    @pytest.mark.skipif(BACKEND != "postgres", reason="revert works on the Postgres history")
    def test_revert_of_an_emptied_segment(self, book):
        vt = vtitle("RevertEmpty")
        ref = f"{book} 1:2"
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1"), vt, "en", ["a", "b"], direction="ltr")
        tracker.modify_text(TEST_UID, model.Ref(ref), vt, "en", "")
        assert _en(f"{book} 1", vt) == ["a"]
        h = [x for x in _history(book) if x.ref == ref]
        assert [x.rev_type for x in h] == ["add text", "edit text"]
        restored = text_at_revision(ref, vt, "en", h[0].revision)
        assert text_at_revision(ref, vt, "en", h[1].revision) == ""
        tracker.modify_text(TEST_UID, model.Ref(ref), vt, "en", restored, type="revert")
        assert _en(f"{book} 1", vt) == ["a", "b"]

    @pytest.mark.skipif(BACKEND != "postgres", reason="revert works on the Postgres history")
    def test_revert_api(self, book):
        """The view behind /api/revert/{tref}/{lang}/{vtitle}/{rev} (called directly: a Django test client needs the
        test databases, whose django_topics tables this branch's text_model migrations change)."""
        from types import SimpleNamespace

        from reader.views import revert_api

        vt = vtitle("RevertApi")
        ref = f"{book} 1:1"
        tracker.modify_text(TEST_UID, model.Ref(ref), vt, "en", "one", direction="ltr")
        tracker.modify_text(TEST_UID, model.Ref(ref), vt, "en", "two")
        rev = _history(book)[0].revision
        request = SimpleNamespace(method="POST", user=SimpleNamespace(is_authenticated=True, id=TEST_UID))
        response = revert_api(request, f"{book.replace(' ', '_')}.1.1", "en", vt.replace(" ", "_"), str(rev))
        assert response.content == b'{"status": "ok"}'
        assert _en(ref, vt) == "one"
        assert _history(book)[-1].rev_type == "revert text"


# ---------------------------------------------------------------------------------------------
# positions into an edited string (Postgres)
# ---------------------------------------------------------------------------------------------


def _cell(title, tref, vt):
    """(chunk_id, edition_id) of a segment of a version, read from Postgres."""
    from text_model.repository.addresses import AddressResolver
    from text_model.repository.library_docs import Reader

    reader = Reader()
    chunk = AddressResolver(reader.connection).resolve(model.Ref(tref)).placements[0].chunk_id
    (edition,) = reader.fetch(
        "SELECT e.edition_id FROM edition e JOIN edition_work ew USING (edition_id) JOIN work w USING (work_id) "
        "WHERE w.title = %s AND e.title = %s",
        (title, vt),
    )[0]
    return chunk, edition


def _execute(sql, params=()):
    from text_model.repository.write_unit import connect as connect_text_model

    conn = connect_text_model()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall() if cur.description else None
        conn.commit()
        return rows
    finally:
        conn.close()


def _link_detail(chunk, other_chunk, edition, start, end, unit="char"):
    """A link whose first end carries character (or word) offsets into the chunk's string of the edition."""
    (link_id,) = _execute("INSERT INTO link (is_auto_generated) VALUES (false) RETURNING link_id")[0]
    (end0,) = _execute("INSERT INTO link_end (link_id, position, chunk_id) VALUES (%s, 0, %s) RETURNING link_end_id",
                       (link_id, chunk))[0]  # fmt: skip
    _execute("INSERT INTO link_end (link_id, position, chunk_id) VALUES (%s, 1, %s)", (link_id, other_chunk))
    _execute("INSERT INTO link_end_detail (link_end_id, edition_id, start_offset, end_offset, offset_unit) "
             "VALUES (%s, %s, %s, %s, %s)", (end0, edition, start, end, unit))  # fmt: skip
    return end0


def _resource_target(chunk, edition, start, end):
    (res,) = _execute("INSERT INTO external_resource (kind) VALUES ('ref_topic_link') "
                      "RETURNING external_resource_id")[0]  # fmt: skip
    (target,) = _execute(
        "INSERT INTO resource_target (external_resource_id, resource_kind, chunk_id, edition_id, start_offset, end_offset) "
        "VALUES (%s, 'ref_topic_link', %s, %s, %s, %s) RETURNING resource_target_id",
        (res, chunk, edition, start, end),
    )[0]
    return target


def _detail(link_end_id):
    return tuple(_execute("SELECT start_offset, end_offset FROM link_end_detail WHERE link_end_id = %s",
                          (link_end_id,))[0])  # fmt: skip


def _stale(key):
    return _execute("SELECT count(*) FROM text_model_migration.problem WHERE domain = 'write' "
                    "AND code = 'char_offsets_stale_after_edit' AND key = %s", (key,))[0][0]  # fmt: skip


def _marked_stale(table, key, row_id):
    return _execute(f"SELECT offsets_stale FROM {table} WHERE {key} = %s", (row_id,))[0][0]


@pytest.mark.skipif(BACKEND != "postgres", reason="the positions are Postgres rows")
class TestPositionsAfterEdit:
    def test_offsets_move_or_are_flagged_stale(self, book):
        vt = vtitle("Pos")
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1"), vt, "en",
                            ["The quick brown fox", "b", "c", "d"], direction="ltr")  # fmt: skip
        chunk, edition = _cell(book, f"{book} 1:1", vt)
        others = [_cell(book, f"{book} 1:{i}", vt)[0] for i in (2, 3, 4)]
        moved = _link_detail(chunk, others[0], edition, 10, 15)  # "brown"
        stale = _link_detail(chunk, others[1], edition, 4, 9)  # "quick"
        words = _link_detail(chunk, others[2], edition, 3, 3, unit="word")  # "fox"
        target = _resource_target(chunk, edition, 16, 19)  # "fox"

        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:1"), vt, "en", "A quick, quick brown fox jumps")

        assert _detail(moved) == (15, 20)  # "brown" found once: moved
        assert _detail(stale) == (4, 9)  # "quick" now twice: kept as it was, flagged
        assert _stale(f"link_end:{stale}") == 1
        assert _marked_stale("link_end_detail", "link_end_id", stale) is True  # the row itself says so (Decided 60)
        assert _marked_stale("link_end_detail", "link_end_id", moved) is False
        assert _marked_stale("resource_target", "resource_target_id", target) is False
        assert _detail(words) == (4, 4)  # word offsets: "fox" is the fifth word
        assert _execute("SELECT start_offset, end_offset FROM resource_target WHERE resource_target_id = %s",
                        (target,))[0] == (21, 24)  # fmt: skip

        # emptied: nothing to find, every position is kept and flagged; none deleted
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:1"), vt, "en", "")
        assert _detail(moved) == (15, 20)
        assert _stale(f"link_end:{moved}") == 1
        assert _stale(f"resource_target:{target}") == 1
        assert _marked_stale("link_end_detail", "link_end_id", moved) is True
        assert _marked_stale("resource_target", "resource_target_id", target) is True
        assert _execute("SELECT count(*) FROM link_end_detail WHERE link_end_id = ANY(%s)",
                        ([moved, stale, words],))[0][0] == 3  # fmt: skip
