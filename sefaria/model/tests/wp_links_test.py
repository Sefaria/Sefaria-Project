"""
Write-path characterization: Link create/update/delete via sefaria.tracker and the Link model,
validation and normalization rules, ranged-ref lookups (what expandedRefs enables), link history,
and the auto-linkers in sefaria.helper.link.

Observed through LinkSet / Link().load / HistorySet only. Records are synthetic ``WPChar``
records (see write_path_support); links to real books only ever *point at* them.
"""

import pytest

import sefaria.model as model
import sefaria.tracker as tracker
from sefaria.helper.link import add_links_from_text, delete_links_from_text, rebuild_links_for_title
from sefaria.model.tests.write_path_support import (
    BACKEND,
    TEST_UID,
    TitleRegistry,
    make_commentary_index,
    make_simple_index,
    vtitle,
)
from sefaria.system.exceptions import DuplicateRecordError, InputError


@pytest.fixture
def titles():
    reg = TitleRegistry()
    yield reg
    reg.purge()


@pytest.fixture
def book(titles):
    """A depth-2 book with en text in chapters 1-2 (three segments each)."""
    title, he = titles.new("Links")
    make_simple_index(title, he)
    for ch in (1, 2):
        tracker.modify_text(
            TEST_UID, model.Ref(f"{title} {ch}"), vtitle("Links En"), "en", ["a", "b", "c"], direction="ltr"
        )
    return title


def _refs(linkset):
    return sorted(tuple(link.refs) for link in linkset)


class TestLinkCreate:
    def test_tracker_add_normalizes_and_logs(self, book):
        link = tracker.add(TEST_UID, model.Link, {"refs": ["Genesis 1.1", f"{book} 1.2"], "type": "Reference"})
        # refs are normalized and sorted; type lower-cased; defaults filled in
        assert link.refs == ["Genesis 1:1", f"{book} 1:2"]
        loaded = model.Link().load({"refs": link.refs})
        assert loaded.type == "reference"
        assert loaded.auto is False
        assert loaded.generated_by is None
        assert loaded.source_text_oid is None
        # en text exists on both sides; Genesis also has he
        assert loaded.availableLangs == [["he", "en"], ["en"]]
        h = model.HistorySet({"rev_type": "add link", "new.refs": f"{book} 1:2"})
        assert h.count() == 1
        assert (h[0].user, h[0].method, h[0].old) == (TEST_UID, "Site", None)

        tracker.add(TEST_UID, model.Link, {"refs": [f"{book} 1:3", "Genesis 1:2"], "type": ""}, method="API")
        assert model.HistorySet({"rev_type": "add link", "new.refs": f"{book} 1:3"})[0].method == "API"

    def test_reversed_input_order_is_stored_sorted(self, book):
        model.Link({"refs": [f"{book} 1:1", "Genesis 1:1"], "type": "x"}).save()
        assert model.Link().load({"refs": ["Genesis 1:1", f"{book} 1:1"]}) is not None
        assert model.Link().load({"refs": [f"{book} 1:1", "Genesis 1:1"]}) is None

    @pytest.mark.parametrize("order", [0, 1])
    def test_duplicate_link_rejected_either_order(self, book, order):
        pair = [f"{book} 1:1", "Genesis 1:1"]
        model.Link({"refs": pair, "type": "x"}).save()
        dup = pair if order == 0 else list(reversed(pair))
        with pytest.raises(DuplicateRecordError) as e:
            model.Link({"refs": dup, "type": "x"}).save()
        assert str(e.value) == f"Link already exists Genesis 1:1 - {book} 1:1. Try editing instead."
        assert model.LinkSet({"refs": {"$all": pair}}).count() == 1

    def test_duplicate_without_type_gets_type_from_new_manual_link(self, book):
        pair = [f"{book} 1:1", "Genesis 1:1"]
        model.Link({"refs": pair, "type": ""}).save()
        with pytest.raises(DuplicateRecordError) as e:
            model.Link({"refs": pair, "type": "quotation"}).save()
        assert str(e.value) == "Updated existing link with new type: quotation"
        assert model.Link().load({"refs": sorted(pair)}).type == "quotation"

    def test_auto_duplicate_upgrades_manual_link(self, book):
        pair = [f"{book} 1:1", "Genesis 1:1"]
        model.Link({"refs": pair, "type": "x"}).save()
        with pytest.raises(DuplicateRecordError):
            model.Link({"refs": pair, "type": "y", "auto": True, "generated_by": "wpchar_gen"}).save()
        upgraded = model.Link().load({"refs": sorted(pair)})
        assert (upgraded.auto, upgraded.generated_by, upgraded.type) == (True, "wpchar_gen", "y")

    def test_more_precise_link_blocks_coarser_one(self, book):
        model.Link({"refs": [f"{book} 1:1", "Genesis 1:1"], "type": "x"}).save()
        with pytest.raises(DuplicateRecordError) as e:
            model.Link({"refs": [f"{book} 1", "Genesis 1"], "type": "x"}).save()
        assert str(e.value) == f"A more precise link already exists: Genesis 1:1 - {book} 1:1"

    def test_override_preciselink_replaces_precise_link(self, book):
        model.Link({"refs": [f"{book} 1:1", "Genesis 1:1"], "type": "x", "generated_by": "g"}).save()
        coarse = model.Link({"refs": [f"{book} 1", "Genesis 1"], "type": "x", "generated_by": "g"})
        coarse._override_preciselink = True
        coarse.save()
        assert _refs(model.LinkSet(model.Ref(book))) == [("Genesis 1", f"{book} 1")]
        assert model.Link().load({"refs": ["Genesis 1", f"{book} 1"]}).generated_by == "g_preciselink_override"

    def test_section_and_full_range_link_are_duplicates(self, book):
        model.Link({"refs": [f"{book} 1", "Genesis 2:1"], "type": "x"}).save()
        with pytest.raises(DuplicateRecordError):
            model.Link({"refs": [f"{book} 1:1-3", "Genesis 2:1"], "type": "x"}).save()

    def test_invalid_ref_rejected(self, book):
        with pytest.raises(InputError):
            model.Link({"refs": [f"{book} 1:1", "Genesis 99:1"], "type": "x"}).save()
        with pytest.raises(InputError):
            model.Link({"refs": [f"{book} 1:1", "WPChar No Such Book 1:1"], "type": "x"}).save()
        assert model.LinkSet(model.Ref(book)).count() == 0

    def test_missing_type_defaults_to_empty_string(self, book):
        # `type` is a required attr, but _normalize() fills it with "" before validation runs.
        model.Link({"refs": [f"{book} 1:1", "Genesis 1:1"]}).save()
        assert model.Link().load({"refs": ["Genesis 1:1", f"{book} 1:1"]}).type == ""

    def test_self_link_is_allowed(self, book):
        # CHARACTERIZATION: nothing prevents linking a ref to itself.
        model.Link({"refs": [f"{book} 1:1", f"{book} 1:1"], "type": "x"}).save()
        assert _refs(model.LinkSet(model.Ref(f"{book} 1:1"))) == [(f"{book} 1:1", f"{book} 1:1")]

    def test_html_stripped_from_string_attrs(self, book):
        model.Link(
            {"refs": [f"{book} 1:1", "Genesis 1:1"], "type": "x", "anchorText": "<b>bold</b> <script>x</script>"}
        ).save()
        link = model.Link().load({"refs": ["Genesis 1:1", f"{book} 1:1"]})
        if BACKEND == "postgres":
            # anchorText (largely deprecated) is not stored (complete-model.md section 5): the link is saved without it
            assert not hasattr(link, "anchorText")
        else:
            assert link.anchorText == "bold x"

    def test_available_langs_follow_text_writes(self, book):
        model.Link({"refs": [f"{book} 2:3", "Genesis 1:1"], "type": "x"}).save()
        q = {"refs": ["Genesis 1:1", f"{book} 2:3"]}
        assert model.Link().load(q).availableLangs[1] == ["en"]
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 2:3"), vtitle("Links He"), "he", "ג", direction="rtl")
        # the language is added to the link's availability (order is not stable across runs)
        assert sorted(model.Link().load(q).availableLangs[1]) == ["en", "he"]


class TestRangedLinkLookup:
    def test_range_link_found_from_contained_segments_only(self, book):
        model.Link({"refs": [f"{book} 1:2-2:1", "Genesis 3:1"], "type": "x"}).save()
        assert _refs(model.LinkSet(model.Ref(f"{book} 1:3"))) == [("Genesis 3:1", f"{book} 1:2-2:1")]
        assert model.LinkSet(model.Ref(f"{book} 2:1")).count() == 1
        assert model.LinkSet(model.Ref(f"{book} 1:1")).count() == 0
        assert model.LinkSet(model.Ref(f"{book} 2:2")).count() == 0
        assert model.LinkSet(model.Ref(f"{book} 1")).count() == 1
        assert model.LinkSet(model.Ref("Genesis 3:1")).filter(book)[0].refs[1] == f"{book} 1:2-2:1"

    def test_section_link_found_from_its_segments(self, book):
        model.Link({"refs": [f"{book} 2", "Genesis 3:2"], "type": "x"}).save()
        for seg in (1, 2, 3):
            assert model.LinkSet(model.Ref(f"{book} 2:{seg}")).count() == 1
        assert model.LinkSet(model.Ref(f"{book} 1:1")).count() == 0

    def test_section_link_expansion_is_computed_at_save_time(self, book):
        model.Link({"refs": [f"{book} 2", "Genesis 3:3"], "type": "x"}).save()
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 2:4"), vtitle("Links En"), "en", "d")
        # CHARACTERIZATION: a segment added to the section after the link was saved is not found
        # by segment-level lookup until the link is re-saved (expansion is frozen at save time).
        assert model.LinkSet(model.Ref(f"{book} 2:4")).count() == 0
        assert model.LinkSet(model.Ref(f"{book} 2:3")).count() == 1
        link = model.Link().load({"refs": ["Genesis 3:3", f"{book} 2"]})
        link.save()
        assert model.LinkSet(model.Ref(f"{book} 2:4")).count() == 1

    def test_ref_linkset_matches_linkset(self, book):
        model.Link({"refs": [f"{book} 1:1", "Genesis 4:1"], "type": "x"}).save()
        assert _refs(model.Ref(f"{book} 1:1").linkset()) == _refs(model.LinkSet(model.Ref(f"{book} 1:1")))


class TestLinkUpdateDelete:
    def test_tracker_update_and_delete(self, book):
        link = tracker.add(TEST_UID, model.Link, {"refs": [f"{book} 1:1", "Genesis 5:1"], "type": "x"})
        tracker.update(
            TEST_UID, model.Link, {"_id": str(link._id), "refs": [f"{book} 1:2", "Genesis 5:1"], "type": "y"}
        )
        updated = model.LinkSet(model.Ref(book))
        # CHARACTERIZATION: refs are only sorted for new links; an update keeps the posted order.
        assert [link.refs for link in updated] == [[f"{book} 1:2", "Genesis 5:1"]]
        assert updated[0].type == "y"
        assert model.LinkSet(model.Ref(f"{book} 1:1")).count() == 0
        h = model.HistorySet({"rev_type": "edit link", "new.refs": f"{book} 1:2"})
        assert h.count() == 1
        assert h[0].old["refs"] == ["Genesis 5:1", f"{book} 1:1"]

        assert tracker.delete(TEST_UID, model.Link, link._id) == {"response": "ok"}
        assert model.LinkSet(model.Ref(book)).count() == 0
        assert model.HistorySet({"rev_type": "delete link", "old.refs": f"{book} 1:2"}).count() == 1

    def test_update_to_existing_pair_is_not_deduplicated(self, book):
        tracker.add(TEST_UID, model.Link, {"refs": [f"{book} 1:1", "Genesis 6:1"], "type": "x"})
        other = tracker.add(TEST_UID, model.Link, {"refs": [f"{book} 1:2", "Genesis 6:1"], "type": "x"})
        # CHARACTERIZATION: duplicate checks only run for new links (no _id); an update can create
        # an exact duplicate.
        attrs = {"_id": str(other._id), "refs": [f"{book} 1:1", "Genesis 6:1"], "type": "x"}
        if BACKEND == "postgres":
            # two links cannot have the same two targets (`link_end_unique_targets`): the update is refused and the
            # link stays as it was (complete-model.md Decided 61)
            with pytest.raises(DuplicateRecordError):
                tracker.update(TEST_UID, model.Link, attrs)
            assert model.LinkSet(model.Ref(f"{book} 1:1")).count() == 1
            assert model.LinkSet(model.Ref(f"{book} 1:2")).count() == 1
            return
        tracker.update(TEST_UID, model.Link, attrs)
        assert model.LinkSet(model.Ref(f"{book} 1:1")).count() == 2

    def test_delete_by_generated_by(self, book):
        for i in (1, 2):
            model.Link({"refs": [f"{book} 1:{i}", "Genesis 7:1"], "type": "x", "generated_by": "wpchar_bulk"}).save()
        model.Link({"refs": [f"{book} 1:3", "Genesis 7:1"], "type": "x", "generated_by": "other"}).save()
        model.LinkSet({"generated_by": "wpchar_bulk", "refs": {"$regex": f"^{book}"}}).delete()
        assert [link.generated_by for link in model.LinkSet(model.Ref(book))] == ["other"]


class TestAutoLinkers:
    @pytest.fixture
    def commentary(self, titles):
        base, base_he = titles.new("AutoBase")
        comm, comm_he = titles.new("AutoNotes")
        make_simple_index(base, base_he)
        make_commentary_index(comm, comm_he, base)
        tracker.modify_text(
            TEST_UID, model.Ref(f"{comm} 1:1"), vtitle("Auto En"), "en", ["x", "y"], direction="ltr", skip_links=True
        )
        tracker.modify_text(TEST_UID, model.Ref(f"{comm} 2:3:1"), vtitle("Auto En"), "en", "z", skip_links=True)
        return base, comm

    def test_rebuild_links_for_title(self, commentary):
        base, comm = commentary
        assert model.LinkSet(model.Ref(comm)).count() == 0
        rebuild_links_for_title(comm, TEST_UID)
        links = list(model.LinkSet(model.Ref(comm)))
        assert _refs(links) == [
            (f"{base} 1:1", f"{comm} 1:1:1"),
            (f"{base} 1:1", f"{comm} 1:1:2"),
            (f"{base} 2:3", f"{comm} 2:3:1"),
        ]
        assert {(link.type, link.auto, link.generated_by) for link in links} == {
            ("commentary", True, "add_commentary_links")
        }
        # rebuilding is idempotent
        rebuild_links_for_title(comm, TEST_UID)
        assert model.LinkSet(model.Ref(comm)).count() == 3

    def test_refresh_removes_stale_links_and_delete_links(self, commentary):
        base, comm = commentary
        linker = model.Ref(comm).autolinker()
        linker.build_links()
        assert model.LinkSet(model.Ref(comm)).count() == 3
        # a stale auto link with the linker's signature is removed by refresh
        model.Link(
            {
                "refs": [f"{base} 3:1", f"{comm} 3:1:1"],
                "type": "commentary",
                "auto": True,
                "generated_by": "add_commentary_links",
            }
        ).save()
        model.Ref(comm).autolinker().refresh_links()
        assert model.LinkSet(model.Ref(comm)).count() == 3
        # links created by other processes are never touched by the commentary linker
        model.Link({"refs": [f"{comm} 1:1:1", "Genesis 1:1"], "type": "x"}).save()
        model.Ref(comm).autolinker().delete_links()
        assert _refs(model.LinkSet(model.Ref(comm))) == [("Genesis 1:1", f"{comm} 1:1:1")]

    def test_add_links_from_text_and_delete(self, titles, book):
        v = model.Version().load({"title": book, "versionTitle": vtitle("Links En")})
        oref = model.Ref(f"{book} 1:1")
        created = add_links_from_text(oref, "en", "See Genesis 1:1 and Exodus 2:3.", v._id, TEST_UID)
        assert sorted(link["refs"][1] for link in created) == ["Exodus 2:3", "Genesis 1:1"]
        links = list(model.LinkSet(oref))
        assert {(link.auto, link.generated_by, link.inline_citation) for link in links} == {
            (True, "add_links_from_text", True)
        }
        # re-scanning with a changed citation drops the unsupported link
        add_links_from_text(oref, "en", "See Genesis 1:1 only.", v._id, TEST_UID)
        assert _refs(model.LinkSet(oref)) == [("Genesis 1:1", f"{book} 1:1")]
        delete_links_from_text(book, TEST_UID)
        # CHARACTERIZATION: looks unintended -- delete_links_from_text only matches the citing
        # text in refs[0], but Link._pre_save sorts refs, so a citing ref that sorts after the
        # cited one ("WPChar ..." > "Genesis ...") is never found and the link survives.
        assert _refs(model.LinkSet(oref)) == [("Genesis 1:1", f"{book} 1:1")]
