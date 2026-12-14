"""
Write-path characterization: text writes through sefaria.tracker (modify_text, modify_bulk_text,
modify_version, update_version_metadata) and their post-save effects -- Version creation, padding,
trimming, sanitization, history, version state, commentary auto-links, locking.

Everything is observed through the ORM (Ref.text, Version().load, HistorySet, StateNode/VersionState,
LinkSet). Records are synthetic ``WPChar`` records (see write_path_support).
"""

import pytest

import sefaria.model as model
import sefaria.tracker as tracker
from sefaria.model.tests.write_path_support import (
    BACKEND,
    TEST_UID,
    TitleRegistry,
    make_commentary_index,
    make_complex_index,
    make_simple_index,
    make_version,
    vtitle,
)
from sefaria.system.exceptions import InputError


@pytest.fixture
def titles():
    reg = TitleRegistry()
    yield reg
    reg.purge()


@pytest.fixture
def book(titles):
    title, he = titles.new("Text")
    make_simple_index(title, he)
    return title


def _en(title, tref_suffix="", vt=None):
    tref = f"{title} {tref_suffix}".strip()
    return model.Ref(tref).text("en", vtitle=vt).text


def _history(title, **query):
    q = {"ref": {"$regex": f"^{title}"}}
    q.update(query)
    return list(model.HistorySet(q, sort=[("ref", 1), ("date", 1)]))


# ---------------------------------------------------------------------------------------------
# modify_text: shape of the stored text
# ---------------------------------------------------------------------------------------------


class TestModifyTextShapes:
    def test_first_write_creates_version_with_normalized_metadata(self, book):
        vt = vtitle("First En")
        chunk = tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:1"), vt, "en", "Alpha", direction="ltr")
        assert chunk.vtitle == vt
        v = model.Version().load({"title": book, "versionTitle": vt, "language": "en"})
        assert v is not None
        assert v.actualLanguage == "en"
        assert v.languageFamilyName == "english"
        assert v.direction == "ltr"
        assert v.isSource is False
        assert v.isPrimary is True  # first version of the book becomes primary
        assert v.versionSource is None
        assert _en(book, "1:1", vt) == "Alpha"

    def test_hebrew_first_write_is_source_and_primary(self, book):
        vt = vtitle("First He")
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:1"), vt, "he", "אלף", direction="rtl")
        v = model.Version().load({"title": book, "versionTitle": vt, "language": "he"})
        assert (v.actualLanguage, v.languageFamilyName, v.direction) == ("he", "hebrew", "rtl")
        assert v.isSource is True
        assert v.isPrimary is True
        assert model.Ref(f"{book} 1:1").text("he").text == "אלף"

    def test_second_english_version_is_not_primary(self, book):
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:1"), vtitle("Prim"), "en", "a", direction="ltr")
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:1"), vtitle("Second"), "en", "b", direction="ltr")
        v = model.Version().load({"title": book, "versionTitle": vtitle("Second")})
        assert v.isPrimary is False

    def test_same_version_title_in_both_directions_is_two_versions(self, book):
        vt = vtitle("Shared")
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:1"), vt, "en", "en text", direction="ltr")
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:1"), vt, "he", "טקסט", direction="rtl")
        assert model.VersionSet({"title": book, "versionTitle": vt}).count() == 2
        assert _en(book, "1:1", vt) == "en text"
        assert model.Ref(f"{book} 1:1").text("he", vtitle=vt).text == "טקסט"

    def test_new_version_without_direction_fails(self, book):
        with pytest.raises(AssertionError):
            tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:1"), vtitle("NoDir"), "en", "x")
        assert model.VersionSet({"title": book}).count() == 0

    def test_existing_version_write_without_direction(self, book):
        vt = vtitle("Exists")
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:1"), vt, "en", "x", direction="ltr")
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:2"), vt, "en", "y")
        assert _en(book, "1", vt) == ["x", "y"]

    def test_section_write_and_padding_beyond_extent(self, book):
        vt = vtitle("Pad")
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 3:2"), vt, "en", "three-two", direction="ltr")
        assert _en(book, "", vt) == [[], [], ["", "three-two"]]
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1"), vt, "en", ["a", "b"])
        assert _en(book, "", vt) == [["a", "b"], [], ["", "three-two"]]
        # writing into a hole
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 3:1"), vt, "en", "three-one")
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 2:2"), vt, "en", "two-two")
        assert _en(book, "", vt) == [["a", "b"], ["", "two-two"], ["three-one", "three-two"]]
        # reading refs beyond the stored extent
        # CHARACTERIZATION: a *segment* ref beyond the stored extent reads back as [] (not "").
        assert _en(book, "5:4", vt) == []
        assert _en(book, "5", vt) == []

    def test_overwrite_and_empty_string_trims_trailing(self, book):
        vt = vtitle("Trim")
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1"), vt, "en", ["a", "b", "c"], direction="ltr")
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:2"), vt, "en", "B")
        assert _en(book, "1", vt) == ["a", "B", "c"]
        # emptying the last segment trims it
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:3"), vt, "en", "")
        assert _en(book, "1", vt) == ["a", "B"]
        # emptying a middle segment keeps a hole
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:1"), vt, "en", "")
        assert _en(book, "1", vt) == ["", "B"]
        # whitespace-only trailing segments in a section write are dropped
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 2"), vt, "en", ["x", "", " ", ""])
        assert _en(book, "2", vt) == ["x"]

    def test_no_change_write_is_a_noop(self, book):
        vt = vtitle("Noop")
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:1"), vt, "en", "same", direction="ltr")
        before = len(_history(book))
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:1"), vt, "en", "same")
        assert len(_history(book)) == before

    @pytest.mark.parametrize(
        ("suffix", "payload", "implied"),
        [("1:1", ["a", "b"], 3), ("1", "flat string", 1), ("1", [["too", "deep"]], 3)],
    )
    def test_depth_mismatch_rejected(self, book, suffix, payload, implied):
        vt = vtitle("Depth")
        with pytest.raises(InputError) as e:
            tracker.modify_text(TEST_UID, model.Ref(f"{book} {suffix}"), vt, "en", payload, direction="ltr")
        assert str(e.value) == (
            f"Text Structure Mismatch. The stored depth of {book} is 2, but the text posted to "
            f"{book} {suffix} implies a depth of {implied}."
        )
        assert model.VersionSet({"title": book}).count() == 0

    def test_range_ref_cannot_be_saved(self, book):
        with pytest.raises(AssertionError):
            tracker.modify_text(
                TEST_UID, model.Ref(f"{book} 1:1-2"), vtitle("Range"), "en", ["a", "b"], direction="ltr"
            )

    def test_versionsource_is_set_on_write(self, book):
        vt = vtitle("Source")
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:1"), vt, "en", "x", "https://a.example", direction="ltr")
        assert model.Version().load({"title": book, "versionTitle": vt}).versionSource == "https://a.example"
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:2"), vt, "en", "y", "https://b.example")
        assert model.Version().load({"title": book, "versionTitle": vt}).versionSource == "https://b.example"

    def test_non_en_he_language_gets_suffixed_version_title(self, book):
        chunk = tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:1"), vtitle("German"), "de", "Erst", direction="ltr")
        assert chunk.vtitle == vtitle("German") + " [de]"
        v = model.Version().load({"title": book, "versionTitle": chunk.vtitle})
        assert (v.language, v.actualLanguage, v.languageFamilyName) == ("en", "de", "german")
        assert model.Ref(f"{book} 1:1").text(lang="de").text == "Erst"


class TestModifyTextComplex:
    def test_writes_to_named_and_default_nodes(self, titles):
        title, he = titles.new("TextComplex")
        make_complex_index(title, he)
        vt = vtitle("Complex En")
        tracker.modify_text(TEST_UID, model.Ref(f"{title}, Intro"), vt, "en", ["i1", "i2"], direction="ltr")
        tracker.modify_text(TEST_UID, model.Ref(f"{title} 2:1"), vt, "en", "d21")
        assert model.Ref(f"{title}, Intro 2").text("en").text == "i2"
        assert model.Ref(f"{title} 2").text("en").text == ["d21"]
        assert model.Ref(title).text("en").text == [[], ["d21"]]
        v = model.Version().load({"title": title, "versionTitle": vt})
        assert v.content_node(model.Ref(f"{title}, Intro").index_node) == ["i1", "i2"]
        hist_refs = [h.ref for h in _history(title)]
        assert hist_refs == [f"{title} 2:1", f"{title}, Intro 1", f"{title}, Intro 2"]


# ---------------------------------------------------------------------------------------------
# Sanitization
# ---------------------------------------------------------------------------------------------


class TestSanitization:
    @pytest.mark.parametrize(
        ("raw", "stored"),
        [
            ("<b>bold</b> <i>it</i> <br>x", "<b>bold</b> <i>it</i> <br>x"),
            ('<a href="javascript:alert(1)">x</a>', "<a>x</a>"),
            ('<a href="https://example.com" target="_blank">x</a>', '<a href="https://example.com">x</a>'),
            ("<script>alert(1)</script>ok", "&lt;script&gt;alert(1)&lt;/script&gt;ok"),
            ('<span class="foo" style="color:red">s</span>', '<span class="foo">s</span>'),
            ("<sup>1</sup><small>s</small>", "<sup>1</sup><small>s</small>"),
            ('<img src="x.png">', '<img src="x.png">'),
            ("plain & simple", "plain &amp; simple"),
        ],
    )
    def test_html_sanitized_on_save(self, book, raw, stored):
        vt = vtitle("Html")
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:1"), vt, "en", raw, direction="ltr")
        assert _en(book, "1:1", vt) == stored


# ---------------------------------------------------------------------------------------------
# History
# ---------------------------------------------------------------------------------------------


class TestTextHistory:
    def test_history_per_changed_segment(self, book):
        vt = vtitle("Hist")
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:1"), vt, "en", "one", direction="ltr")
        h = _history(book)
        assert len(h) == 1
        assert h[0].ref == f"{book} 1:1"
        assert h[0].rev_type == "add text"
        assert h[0].user == TEST_UID
        assert h[0].version == vt
        assert h[0].language == "en"
        assert h[0].method == "Site"
        assert h[0].revert_patch is not None
        assert "one" in h[0].diff_html

        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:1"), vt, "en", "uno", method="API")
        h = _history(book)
        assert [x.rev_type for x in h] == ["add text", "edit text"]
        assert h[1].method == "API"

    def test_section_write_logs_only_changed_segments(self, book):
        vt = vtitle("HistSec")
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1"), vt, "en", ["a", "b", "c"], direction="ltr")
        assert [h.ref for h in _history(book)] == [f"{book} 1:1", f"{book} 1:2", f"{book} 1:3"]
        assert {h.rev_type for h in _history(book)} == {"add text"}
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1"), vt, "en", ["a", "B", "c", "d"])
        later = list(model.HistorySet({"ref": {"$regex": f"^{book}"}}, sort=[("date", 1)]))[3:]
        assert sorted(h.ref for h in later) == [f"{book} 1:2", f"{book} 1:4"]
        # CHARACTERIZATION: the action is decided once for the whole posted chunk, so a brand-new
        # segment (1:4) written in the same post as an edit is logged as "edit text", not "add text".
        assert {h.rev_type for h in later} == {"edit text"}

    def test_hebrew_history_uses_legacy_language(self, book):
        vt = vtitle("HistHe")
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:1"), vt, "he", "א", direction="rtl")
        assert _history(book)[0].language == "he"

    def test_explicit_type_kwarg_overrides_action_for_existing_text(self, book):
        vt = vtitle("HistType")
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:1"), vt, "en", "a", direction="ltr")
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:1"), vt, "en", "b", type="revert")
        assert _history(book)[-1].rev_type == "revert text"


# ---------------------------------------------------------------------------------------------
# Version state
# ---------------------------------------------------------------------------------------------


class TestVersionStateAfterWrites:
    def test_counts_follow_writes_and_deletes(self, book):
        vt = vtitle("Counts")
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1"), vt, "en", ["a", "b"], direction="ltr")
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 3:1"), vt, "en", "c")
        sn = model.StateNode(book)
        assert sn.get_available_counts("en") == [2, 3]
        assert sn.get_available_counts("he") == [0, 0]
        assert sn.ja("en").array() == [[1, 1], [], [1]]
        assert sn.get_percent_available("en") == 0  # no `lengths` on the schema
        assert model.VersionState(book).first_section_ref == f"{book} 1"
        assert model.Ref(book).first_available_section_ref() == model.Ref(f"{book} 1")

        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1"), vt, "en", ["", ""])
        sn = model.StateNode(book)
        assert sn.get_available_counts("en") == [1, 1]
        assert model.VersionState(book).first_section_ref == f"{book} 3"

    def test_count_after_zero_leaves_state_stale(self, book):
        vt = vtitle("Stale")
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:1"), vt, "en", "a", direction="ltr", count_after=0)
        # EXPECTED DIFFERENCE on Postgres (complete-model.md Decided 58): the version state is derived data that every
        # write keeps right in its own transaction, so it is never stale.
        assert model.StateNode(book).get_available_counts("en") == ([1, 1] if BACKEND == "postgres" else [0, 0])
        model.VersionState(book).refresh()
        assert model.StateNode(book).get_available_counts("en") == [1, 1]

    def test_flags_survive_writes_and_refresh(self, book):
        vs = model.VersionState(book)
        vs.set_flag("enComplete", True).save()
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:1"), vtitle("Flag"), "en", "a", direction="ltr")
        vs = model.VersionState(book)
        assert vs.get_flag("enComplete") is True
        assert vs.get_flag("heComplete") is False
        vs.refresh()
        assert model.VersionState(book).get_flag("enComplete") is True

    def test_state_after_version_deleted(self, book):
        vt = vtitle("GoneVer")
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:1"), vt, "en", "a", direction="ltr")
        model.Version().load({"title": book, "versionTitle": vt}).delete()
        # CHARACTERIZATION: deleting a Version does not refresh the VersionState by itself.
        # EXPECTED DIFFERENCE on Postgres (Decided 58): the delete keeps the derived state right.
        assert model.StateNode(book).get_available_counts("en") == ([0, 0] if BACKEND == "postgres" else [1, 1])
        model.VersionState(book).refresh()
        assert model.StateNode(book).get_available_counts("en") == [0, 0]
        assert model.VersionState(book).first_section_ref is None


# ---------------------------------------------------------------------------------------------
# Commentary auto-links and inline citations
# ---------------------------------------------------------------------------------------------


class TestAutoLinksOnWrite:
    @pytest.fixture
    def commentary(self, titles):
        base, base_he = titles.new("LinkBase")
        comm, comm_he = titles.new("LinkNotes")
        make_simple_index(base, base_he)
        make_commentary_index(comm, comm_he, base)
        return base, comm

    def _comm_links(self, comm):
        return sorted(
            (tuple(link.refs), link.type, link.auto, link.generated_by) for link in model.LinkSet(model.Ref(comm))
        )

    def test_commentary_write_creates_and_removes_links(self, commentary):
        base, comm = commentary
        vt = vtitle("Comm")
        tracker.modify_text(TEST_UID, model.Ref(f"{comm} 2:3"), vt, "en", ["c1", "c2"], direction="ltr")
        assert self._comm_links(comm) == [
            ((f"{base} 2:3", f"{comm} 2:3:1"), "commentary", True, "add_commentary_links"),
            ((f"{base} 2:3", f"{comm} 2:3:2"), "commentary", True, "add_commentary_links"),
        ]
        # findable from the base segment
        assert model.LinkSet(model.Ref(f"{base} 2:3")).count() == 2
        # auto-link creation is recorded in history as link adds by the writing user
        assert model.HistorySet({"rev_type": "add link", "new.refs": f"{comm} 2:3:1"})[0].user == TEST_UID

        tracker.modify_text(TEST_UID, model.Ref(f"{comm} 2:3:2"), vt, "en", "")
        assert [x[0] for x in self._comm_links(comm)] == [(f"{base} 2:3", f"{comm} 2:3:1")]
        assert model.HistorySet({"rev_type": "delete link", "old.refs": f"{comm} 2:3:2"}).count() == 1

    def test_skip_links(self, commentary):
        _, comm = commentary
        tracker.modify_text(
            TEST_UID, model.Ref(f"{comm} 1:1:1"), vtitle("Skip"), "en", "c", direction="ltr", skip_links=True
        )
        assert model.LinkSet(model.Ref(comm)).count() == 0

    def test_inline_citations_are_not_linked_by_tracker(self, book):
        # CHARACTERIZATION: with Celery disabled, modify_text no longer extracts inline citation
        # links (add_links_from_text is not called from the tracker path).
        tracker.modify_text(
            TEST_UID, model.Ref(f"{book} 1:1"), vtitle("Cite"), "en", "As written in Genesis 1:1.", direction="ltr"
        )
        assert model.LinkSet(model.Ref(book)).count() == 0

    def test_bulk_text_creates_commentary_links(self, commentary):
        base, comm = commentary
        v = make_version(comm, vtitle("BulkComm"))
        tracker.modify_bulk_text(TEST_UID, v, {f"{comm} 1:1:1": "c", f"{comm} 1:2:1": "d"})
        assert [x[0] for x in self._comm_links(comm)] == [
            (f"{base} 1:1", f"{comm} 1:1:1"),
            (f"{base} 1:2", f"{comm} 1:2:1"),
        ]


# ---------------------------------------------------------------------------------------------
# modify_bulk_text / modify_version / update_version_metadata
# ---------------------------------------------------------------------------------------------


class TestBulkAndVersionLevelWrites:
    def test_modify_bulk_text(self, book):
        v = make_version(book, vtitle("Bulk"), chapter=[["keep", "old"]])
        errors = tracker.modify_bulk_text(
            TEST_UID,
            v,
            {
                f"{book} 1:1": "keep",  # unchanged -> ignored
                f"{book} 1:2": "new",  # changed
                f"{book} 2:2": "added",  # beyond extent
                f"{book} 4:1": "   ",  # whitespace for a missing ref -> ignored
            },
        )
        assert errors == {}
        assert _en(book, "", vtitle("Bulk")) == [["keep", "new"], ["", "added"]]
        h = _history(book)
        assert sorted(x.ref for x in h) == [f"{book} 1:2", f"{book} 2:2"]
        # CHARACTERIZATION: modify_bulk_text passes kwargs.get("type") (None) as the action, so
        # its history rows have rev_type "None text".
        # EXPECTED DIFFERENCE on Postgres (Decided 58): CHUNK_EDITION_HISTORY.operation is add, edit or revert (CHECK),
        # so the action None is stored, and read back, as an edit.
        assert {x.rev_type for x in h} == ({"edit text"} if BACKEND == "postgres" else {"None text"})
        assert model.StateNode(book).get_available_counts("en") == [2, 3]

    def test_modify_bulk_text_whole_book_string_and_bad_refs(self, titles):
        title, he = titles.new("BulkBad")
        make_simple_index(title, he, depth=1, section_names=["Line"])
        v = make_version(title, vtitle("BulkBad"))
        # CHARACTERIZATION: a string posted to the book-level ref is accepted without error and
        # replaces the version's whole content with a bare string (shape is not validated).
        assert tracker.modify_bulk_text(TEST_UID, v, {title: "whole-book string"}) == {}
        v = model.Version().load({"title": title, "versionTitle": vtitle("BulkBad")})
        if BACKEND == "postgres":
            # EXPECTED DIFFERENCE (Decided 58): a string where the node's content belongs is not stored, as at load
            # (problem `string_above_segment_level`), so the version stays empty and later segment writes succeed
            assert v.chapter == []
            assert tracker.modify_bulk_text(TEST_UID, v, {f"{title} 2": "ok"}) == {}
            return
        assert v.chapter == "whole-book string"
        # ...after which every segment write fails and is reported per ref instead of raising.
        errors = tracker.modify_bulk_text(TEST_UID, v, {f"{title} 2": "ok"})
        assert list(errors) == [f"{title} 2"]
        assert errors[f"{title} 2"].startswith("Ref doesn't match schema of version. Exception: TypeError(")

    def test_modify_bulk_text_with_count_after_kwarg_raises_after_saving(self, book):
        # CHARACTERIZATION: looks unintended -- modify_bulk_text forwards **kwargs to
        # post_modify_text together with its own hard-coded count_after=False, so passing
        # count_after (as /api/texts/modify-bulk always does) raises TypeError -- after the text
        # was already saved, and before any history row is written.
        v = make_version(book, vtitle("BulkCount"), chapter=[["a"]])
        with pytest.raises(TypeError):
            tracker.modify_bulk_text(TEST_UID, v, {f"{book} 1:1": "b"}, count_after=0)
        assert _en(book, "1:1", vtitle("BulkCount")) == "b"
        assert _history(book) == []

    def test_modify_version_creates_and_patches(self, titles):
        title, he = titles.new("ModVer")
        make_complex_index(title, he)
        vt = vtitle("ModVer")
        base = {"title": title, "versionTitle": vt, "language": "en", "versionSource": "https://x.example"}
        tracker.modify_version(TEST_UID, dict(base, chapter={"Intro": ["i1"], "default": [["d1"]]}))
        v = model.Version().load({"title": title, "versionTitle": vt})
        assert v.chapter == {"Intro": ["i1"], "default": [["d1"]]}
        assert sorted(h.ref for h in _history(title)) == [f"{title} 1:1", f"{title}, Intro 1"]

        # patch=True (default): nodes missing from the dict are left alone
        tracker.modify_version(TEST_UID, dict(base, chapter={"default": [["d1", "d2"]]}))
        assert model.Version().load({"title": title, "versionTitle": vt}).chapter == {
            "Intro": ["i1"],
            "default": [["d1", "d2"]],
        }
        # CHARACTERIZATION: patch=False strips every attribute not in the posted dict, including
        # isPrimary; _normalize() then recomputes isPrimary as False (a version already exists --
        # this one), so the save of the book's only version fails validation.
        with pytest.raises(InputError) as e:
            tracker.modify_version(TEST_UID, dict(base, chapter={"default": [["x"]]}), patch=False)
        assert str(e.value) == "There must be at least one version that is primary."
        assert model.Version().load({"title": title, "versionTitle": vt}).chapter == {
            "Intro": ["i1"],
            "default": [["d1", "d2"]],
        }
        # ...but succeeds when isPrimary is posted explicitly; missing nodes are emptied.
        tracker.modify_version(TEST_UID, dict(base, isPrimary=True, chapter={"default": [["x"]]}), patch=False)
        assert model.Version().load({"title": title, "versionTitle": vt}).chapter == {
            "Intro": [],
            "default": [["x"]],
        }

    def test_update_version_metadata(self, book):
        vt = vtitle("Meta")
        v = make_version(book, vt, chapter=[["a"]], license="CC-BY", versionNotes="notes")
        tracker.update_version_metadata(TEST_UID, v, {"priority": "2", "license": None, "versionNotes": "new notes"})
        v = model.Version().load({"title": book, "versionTitle": vt})
        assert v.priority == 2.0
        assert not hasattr(v, "license")
        assert v.versionNotes == "new notes"
        assert v.chapter == [["a"]]
        h = model.HistorySet({"title": book, "rev_type": "edit version_metadata"})
        assert h.count() == 1
        assert (h[0].version, h[0].language, h[0].user, h[0].method) == (vt, "en", TEST_UID, "Site")
        assert h[0].old["license"] == "CC-BY"
        assert "license" not in h[0].new
        assert "chapter" not in h[0].old and "chapter" not in h[0].new


# ---------------------------------------------------------------------------------------------
# Locking
# ---------------------------------------------------------------------------------------------


class TestLockedVersion:
    def test_locked_version_rejects_non_staff_edit(self, book):
        vt = vtitle("Locked")
        make_version(book, vt, chapter=[["orig"]], status="locked")
        with pytest.raises(InputError) as e:
            tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:1"), vt, "en", "changed")
        assert str(e.value) == "This text has been locked against further edits."
        assert _en(book, "1:1", vt) == "orig"

    @pytest.mark.django_db
    def test_locked_version_allows_staff_edit(self, book):
        from django.contrib.auth.models import User

        User.objects.create_user(id=TEST_UID, username=f"wpchar{TEST_UID}", password="x", is_staff=True)
        vt = vtitle("LockedStaff")
        make_version(book, vt, chapter=[["orig"]], status="locked")
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:1"), vt, "en", "changed")
        assert _en(book, "1:1", vt) == "changed"

    def test_lock_not_enforced_by_bulk_or_chunk_save(self, book):
        vt = vtitle("LockedBulk")
        v = make_version(book, vt, chapter=[["orig"]], status="locked")
        # CHARACTERIZATION: the lock is only enforced in tracker.modify_text; bulk edits and direct
        # TextChunk saves write through it.
        tracker.modify_bulk_text(TEST_UID, v, {f"{book} 1:1": "bulk"})
        assert _en(book, "1:1", vt) == "bulk"
        chunk = model.TextChunk(model.Ref(f"{book} 1:1"), vtitle=vt, actual_lang="en")
        chunk.text = "chunk"
        chunk.save()
        assert _en(book, "1:1", vt) == "chunk"
