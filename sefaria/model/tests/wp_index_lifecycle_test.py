"""
Write-path characterization: Index lifecycle (create / validate / delete / rename cascade).

Pins observable behaviour through the public ORM (library lookups, Ref resolution, VersionState,
LinkSet, HistorySet, NoteSet, TOC) rather than raw Mongo shapes, so it stays valid when the
storage layer changes. All records are synthetic ``WPChar`` records (see write_path_support).
"""

import pytest

import sefaria.model as model
import sefaria.tracker as tracker
from sefaria.helper.link import CommentaryAutoLinker, MatchBaseTextDepthAutoLinker
from sefaria.model.tests.write_path_support import (
    TEST_UID,
    TitleRegistry,
    complex_index_dict,
    make_commentary_index,
    make_complex_index,
    make_simple_index,
    make_version,
    simple_index_dict,
    vtitle,
)
from sefaria.system.exceptions import BookNameError, InputError


@pytest.fixture
def titles():
    reg = TitleRegistry()
    yield reg
    reg.purge()


def _in_toc(index):
    return model.library.get_toc_tree().lookup(index.categories, index.title) is not None


# ---------------------------------------------------------------------------------------------
# Creation
# ---------------------------------------------------------------------------------------------


class TestIndexCreate:
    def test_simple_index_is_resolvable_everywhere_after_save(self, titles):
        title, he = titles.new("Simple")
        idx = make_simple_index(title, he)

        assert model.library.get_index(title).title == title
        assert model.Index().load({"title": title}) is not None
        assert model.Ref(title).normal() == title
        assert model.Ref(he).normal() == title
        r = model.Ref(f"{title} 2:3")
        assert r.sections == [2, 3]
        assert r.is_segment_level()
        assert title in model.library.full_title_list()
        assert he in model.library.full_title_list(lang="he")
        assert not idx.is_complex()
        assert _in_toc(idx)
        # A VersionState is created on Index creation, with nothing available yet.
        vs = model.VersionState(title)
        assert vs.title == title
        assert model.VersionStateSet({"title": title}).count() == 1
        assert model.StateNode(title).get_available_counts("en") == [0, 0]

    def test_complex_index_with_named_and_default_nodes(self, titles):
        title, he = titles.new("Complex")
        idx = make_complex_index(title, he)

        assert idx.is_complex()
        assert model.Ref(title).has_default_child()
        intro = model.Ref(f"{title}, Intro 3")
        assert intro.index_node.key == "Intro"
        assert intro.sections == [3]
        default_ref = model.Ref(f"{title} 2:1")
        assert default_ref.index_node.is_default()
        assert default_ref.sections == [2, 1]
        assert default_ref.normal() == f"{title} 2:1"
        assert model.Ref(f"{he}, הקדמה ג") == intro
        assert model.Ref(f"{he} ב:א") == default_ref
        leaf_keys = [n.key for n in idx.nodes.get_leaf_nodes()]
        assert leaf_keys == ["Intro", "default"]

    def test_commentary_index_with_base_text_mapping(self, titles):
        base, base_he = titles.new("Base")
        comm, comm_he = titles.new("Notes")
        make_simple_index(base, base_he)
        cidx = make_commentary_index(comm, comm_he, base, mapping="many_to_one")

        assert cidx.is_dependant_text()
        assert cidx.base_text_titles == [base]
        assert comm in model.library.get_dependant_indices(base)
        assert comm in model.library.get_dependant_indices(base, dependence_type="Commentary", structure_match=True)
        assert isinstance(model.Ref(f"{comm} 1:1").autolinker(), CommentaryAutoLinker)

        comm2, comm2_he = titles.new("Targum")
        make_commentary_index(comm2, comm2_he, base, mapping="one_to_one", depth=2)
        assert isinstance(model.Ref(f"{comm2} 1:1").autolinker(), MatchBaseTextDepthAutoLinker)

    def test_old_style_dict_without_schema_is_converted(self, titles):
        """GUI-style posts without a schema are turned into a JaggedArrayNode."""
        title, he = titles.new("Legacy")
        idx = model.Index(
            {
                "title": title,
                "heTitle": he,
                "titleVariants": [title],
                "sectionNames": ["Chapter", "Paragraph"],
                "categories": ["Musar"],
            }
        ).save()
        assert idx.nodes.depth == 2
        assert idx.nodes.sectionNames == ["Chapter", "Paragraph"]
        assert idx.nodes.addressTypes == ["Integer", "Integer"]
        assert model.Ref(he).normal() == title
        # deprecated attributes are stripped on save
        reloaded = model.Index().load({"title": title})
        assert not hasattr(reloaded, "heTitle")
        assert not hasattr(reloaded, "sectionNames")

    def test_save_normalizes_title_capitalization_and_whitespace(self, titles):
        title, he = titles.new("Caps")
        d = simple_index_dict(title, he)
        d["title"] = "  " + title + " "
        idx = model.Index(d).save()
        assert idx.title == title

    def test_tracker_add_writes_index_history(self, titles):
        title, he = titles.new("Tracked")
        tracker.add(TEST_UID, model.Index, simple_index_dict(title, he))
        h = model.HistorySet({"title": title, "rev_type": "add index"})
        assert h.count() == 1
        assert h[0].user == TEST_UID
        assert h[0].new["title"] == title
        assert h[0].old is None

    def test_tracker_add_on_existing_title_updates_and_logs_edit(self, titles):
        title, he = titles.new("TrackedUpd")
        tracker.add(TEST_UID, model.Index, simple_index_dict(title, he))
        d = simple_index_dict(title, he, categories=["Musar"])
        tracker.add(TEST_UID, model.Index, d)
        assert model.library.get_index(title).categories == ["Musar"]
        assert model.HistorySet({"title": title, "rev_type": "edit index"}).count() == 1


# ---------------------------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------------------------


class TestIndexValidation:
    def _assert_not_created(self, title):
        assert model.IndexSet({"title": title}).count() == 0
        with pytest.raises(BookNameError):
            model.library.get_index(title)

    def test_duplicate_title(self, titles):
        title, he = titles.new("Dup")
        make_simple_index(title, he)
        _, other_he = titles.new("DupOther")
        with pytest.raises(InputError) as e:
            model.Index(simple_index_dict(title, other_he)).save()
        assert str(e.value) == f'A text called "{title}" already exists.'
        assert model.IndexSet({"title": title}).count() == 1

    def test_duplicate_hebrew_title(self, titles):
        title, he = titles.new("DupHe")
        make_simple_index(title, he)
        other, _ = titles.new("DupHeOther")
        with pytest.raises(InputError) as e:
            model.Index(simple_index_dict(other, he)).save()
        assert str(e.value) == f'A text called "{he}" already exists.'
        self._assert_not_created(other)

    def test_title_variant_clashing_with_real_index(self, titles):
        title, he = titles.new("Clash")
        d = simple_index_dict(title, he)
        d["schema"]["titles"].append({"lang": "en", "text": "Genesis"})
        with pytest.raises(InputError) as e:
            model.Index(d).save()
        assert str(e.value) == 'A text called "Genesis" already exists.'
        self._assert_not_created(title)
        assert model.library.get_index("Genesis").title == "Genesis"

    def test_missing_category_rejected_on_construction(self, titles):
        title, he = titles.new("NoCat")
        d = simple_index_dict(title, he)
        d["categories"] = []
        with pytest.raises(InputError) as e:
            model.Index(d)
        assert str(e.value) == f"Please provide category for Index record: {title}."

    def test_nonexistent_category(self, titles):
        title, he = titles.new("BadCat")
        with pytest.raises(InputError) as e:
            model.Index(simple_index_dict(title, he, categories=["Liturgy", "WPChar Nowhere"])).save()
        assert str(e.value) == "You must create category Liturgy/WPChar Nowhere before adding texts to it."
        self._assert_not_created(title)

    def test_category_with_period(self, titles):
        title, he = titles.new("DotCat")
        with pytest.raises(InputError) as e:
            model.Index(simple_index_dict(title, he, categories=["Lit.urgy"])).save()
        assert str(e.value) == "Categories may not contain periods or hyphens."

    @pytest.mark.parametrize(
        ("bad_title", "message"),
        [
            ("WPChar Bad-Hyphen", "Text title may not contain periods, hyphens or slashes."),
            ("WPChar Bad. Period", "Text title may not contain periods, hyphens or slashes."),
            ("WPChar Bad: Colon", "Text title may not contain periods, hyphens or slashes."),
            ("WPChar Bäd", "Text title may contain only simple English characters."),
        ],
    )
    def test_bad_title_characters(self, titles, bad_title, message):
        _, he = titles.new("BadChars")
        titles.add(bad_title)
        with pytest.raises(InputError) as e:
            model.Index(simple_index_dict(bad_title, he)).save()
        assert str(e.value) == message
        assert model.IndexSet({"title": bad_title}).count() == 0

    def test_base_text_title_must_exist(self, titles):
        title, he = titles.new("Orphan")
        with pytest.raises(InputError) as e:
            make_commentary_index(title, he, "WPChar Does Not Exist")
        assert str(e.value) == "Base Text Titles must point to existing texts in the system."
        self._assert_not_created(title)

    def test_comp_date_must_be_int_list(self, titles):
        title, he = titles.new("Date")
        with pytest.raises(InputError) as e:
            model.Index(simple_index_dict(title, he, compDate="1500")).save()
        assert str(e.value) == "Optional attribute 'compDate' must be list of integers."

    def test_schema_key_mismatch_is_overwritten_by_title(self, titles):
        # CHARACTERIZATION: a new Index whose schema key differs from its title does not trigger the
        # "Primary titles mismatched" error -- the key is silently replaced by the title on save.
        title, he = titles.new("Mismatch")
        d = simple_index_dict(title, he)
        d["schema"]["key"] = title + " Other"
        model.Index(d).save()
        assert model.library.get_index(title).nodes.key == title
        assert model.Index().load({"title": title}).nodes.key == title

    def test_invalid_schema_missing_section_names(self, titles):
        title, he = titles.new("BadSchema")
        d = simple_index_dict(title, he)
        del d["schema"]["sectionNames"]
        with pytest.raises(Exception) as e:
            model.Index(d).save()
        # CHARACTERIZATION: the schema error surfaces as an IndexSchemaError (an InputError subclass)
        assert isinstance(e.value, InputError)
        self._assert_not_created(title)

    def test_old_style_dict_without_section_names(self, titles):
        title, he = titles.new("NoSections")
        with pytest.raises(InputError) as e:
            model.Index({"title": title, "heTitle": he, "categories": ["Musar"]})
        assert str(e.value) == "Please specify section names for Index record."

    def test_complex_index_duplicate_child_keys_are_accepted(self, titles):
        # CHARACTERIZATION: looks unintended -- two sibling nodes with the same key and titles pass
        # validation and are saved.
        title, he = titles.new("ComplexDup")
        d = complex_index_dict(title, he)
        d["schema"]["nodes"][1] = dict(d["schema"]["nodes"][0])
        model.Index(d).save()
        assert [c.key for c in model.library.get_index(title).nodes.children] == ["Intro", "Intro"]


# ---------------------------------------------------------------------------------------------
# Alt structs
# ---------------------------------------------------------------------------------------------


def _alt_structs(title):
    return {
        "Parts": {
            "nodes": [
                {
                    "nodeType": "ArrayMapNode",
                    "depth": 0,
                    "wholeRef": f"{title} 1:1-2:2",
                    "titles": [
                        {"lang": "en", "text": "Part Alpha", "primary": True},
                        {"lang": "he", "text": "חלק א", "primary": True},
                    ],
                },
                {
                    "nodeType": "ArrayMapNode",
                    "depth": 1,
                    "sectionNames": ["Piece"],
                    "addressTypes": ["Integer"],
                    "wholeRef": f"{title} 3:1-4:2",
                    "refs": [f"{title} 3:1-3:2", f"{title} 4:1-4:2"],
                    "titles": [
                        {"lang": "en", "text": "Part Beta", "primary": True},
                        {"lang": "he", "text": "חלק ב", "primary": True},
                    ],
                },
            ]
        }
    }


class TestAltStructs:
    def test_alt_struct_titles_resolve_to_whole_refs(self, titles):
        title, he = titles.new("Alts")
        idx = model.Index(simple_index_dict(title, he, alt_structs=_alt_structs(title))).save()
        assert idx.has_alt_structures()
        assert model.Ref(f"{title}, Part Alpha") == model.Ref(f"{title} 1:1-2:2")
        assert model.Ref(f"{title}, Part Beta 2") == model.Ref(f"{title} 4:1-4:2")
        with pytest.raises(InputError):
            model.Ref(f"{title}, Part Gamma")

    def test_alt_struct_added_to_existing_index(self, titles):
        title, he = titles.new("AltsLater")
        idx = make_simple_index(title, he)
        with pytest.raises(InputError):
            model.Ref(f"{title}, Part Alpha")
        idx.alt_structs = _alt_structs(title)
        idx._set_struct_objs()
        idx.save()
        assert model.Ref(f"{title}, Part Alpha") == model.Ref(f"{title} 1:1-2:2")
        assert model.Index().load({"title": title}).get_alt_structure("Parts") is not None

    def test_invalid_alt_struct_rejected(self, titles):
        title, he = titles.new("AltsBad")
        alts = _alt_structs(title)
        del alts["Parts"]["nodes"][0]["titles"]
        with pytest.raises(Exception):
            model.Index(simple_index_dict(title, he, alt_structs=alts)).save()
        assert model.IndexSet({"title": title}).count() == 0


# ---------------------------------------------------------------------------------------------
# Delete cascade
# ---------------------------------------------------------------------------------------------


class TestIndexDelete:
    def test_delete_cascades_to_versions_links_vstate_and_caches(self, titles):
        title, he = titles.new("Del")
        idx = make_simple_index(title, he)
        tracker.modify_text(TEST_UID, model.Ref(f"{title} 1:1"), vtitle("Del En"), "en", "hello", direction="ltr")
        tracker.modify_text(TEST_UID, model.Ref(f"{title} 1:1"), vtitle("Del He"), "he", "שלום", direction="rtl")
        model.Link({"refs": [f"{title} 1:1", "Genesis 1:1"], "type": "reference"}).save()
        model.Note({"text": "n", "public": True, "owner": TEST_UID, "ref": f"{title} 1:1", "type": "note"}).save()
        assert model.VersionSet({"title": title}).count() == 2
        assert model.LinkSet(model.Ref(title)).count() == 1
        history_before = model.HistorySet({"ref": {"$regex": f"^{title}"}}).count()
        assert history_before == 2

        idx.delete()

        assert model.Index().load({"title": title}) is None
        with pytest.raises(BookNameError):
            model.library.get_index(title)
        with pytest.raises(InputError):
            model.Ref(f"{title} 1:1")
        assert title not in model.library.full_title_list()
        assert he not in model.library.full_title_list(lang="he")
        assert not _in_toc(idx)
        assert model.VersionSet({"title": title}).count() == 0
        assert model.VersionStateSet({"title": title}).count() == 0
        assert model.LinkSet({"refs": {"$regex": f"^{title}"}}).count() == 0
        assert model.NoteSet({"ref": {"$regex": f"^{title}"}}).count() == 0
        # CHARACTERIZATION: text history is NOT removed when an Index is deleted
        # (no history subscriber on Index delete in dependencies.py).
        assert model.HistorySet({"ref": {"$regex": f"^{title}"}}).count() == history_before
        # The other side of the deleted link is untouched.
        assert model.library.get_index("Genesis") is not None

    def test_delete_base_text_leaves_dependent_commentary(self, titles):
        base, base_he = titles.new("DelBase")
        comm, comm_he = titles.new("DelBaseNotes")
        bidx = make_simple_index(base, base_he)
        make_commentary_index(comm, comm_he, base)
        bidx.delete()
        # CHARACTERIZATION: deleting a base text does not cascade to its commentaries; the
        # commentary keeps a dangling base_text_titles entry.
        cidx = model.library.get_index(comm)
        assert cidx.base_text_titles == [base]

    def test_tracker_delete_logs_index_history(self, titles):
        title, he = titles.new("DelTracked")
        idx = make_simple_index(title, he)
        # CHARACTERIZATION: looks unintended -- tracker.delete(Index) deletes the record, then
        # crashes while logging (_log_general reads new_dict["title"] and new_dict is None for a
        # delete), so no history row is written.
        with pytest.raises(TypeError):
            tracker.delete(TEST_UID, model.Index, idx._id)
        assert model.IndexSet({"title": title}).count() == 0
        assert model.HistorySet({"old.title": title, "rev_type": "delete index"}).count() == 0
        assert tracker.delete(TEST_UID, model.Index, idx._id) == {"error": f"item with id: {idx._id} not found"}


# ---------------------------------------------------------------------------------------------
# Rename cascade
# ---------------------------------------------------------------------------------------------


class TestIndexRename:
    @pytest.fixture
    def populated(self, titles):
        """A base text with en/he versions, a link, a note, history, and a dependent commentary."""
        base, base_he = titles.new("Ren")
        comm, comm_he = titles.new("RenNotes")
        new_title, _ = titles.new("Renamed")
        make_simple_index(base, base_he)
        make_commentary_index(comm, comm_he, base)
        tracker.modify_text(TEST_UID, model.Ref(f"{base} 1"), vtitle("Ren En"), "en", ["one", "two"], direction="ltr")
        tracker.modify_text(TEST_UID, model.Ref(f"{base} 1:1"), vtitle("Ren He"), "he", "אחד", direction="rtl")
        tracker.modify_text(
            TEST_UID, model.Ref(f"{comm} 1:2"), vtitle("RenNotes En"), "en", ["c1", "c2"], direction="ltr"
        )
        tracker.add(TEST_UID, model.Link, {"refs": [f"{base} 1:1-2", "Genesis 1:1"], "type": "reference"})
        model.Note({"text": "n", "public": True, "owner": TEST_UID, "ref": f"{base} 1:2", "type": "note"}).save()
        vs = model.VersionState(base)
        vs.set_flag("heComplete", True)
        vs.save()
        return base, comm, new_title

    def test_rename_cascades(self, populated):
        base, comm, new = populated
        assert model.LinkSet(model.Ref(f"{base} 1:2")).count() == 3  # manual + two commentary autolinks

        idx = model.library.get_index(base)
        idx.title = new
        idx.save()

        # Index & caches
        assert model.library.get_index(new).title == new
        assert model.Ref(f"{new} 1:2").normal() == f"{new} 1:2"
        # CHARACTERIZATION: after a rename the old title no longer resolves at all (it is not
        # kept as a title variant).
        with pytest.raises(BookNameError):
            model.library.get_index(base)
        with pytest.raises(InputError):
            model.Ref(f"{base} 1:1")

        # Versions / text
        assert model.VersionSet({"title": base}).count() == 0
        assert model.VersionSet({"title": new}).count() == 2
        assert model.Ref(f"{new} 1").text("en").text == ["one", "two"]
        assert model.Ref(f"{new} 1:1").text("he").text == "אחד"

        # Links (manual and commentary) follow, and are findable from contained segments
        refs = sorted(tuple(link.refs) for link in model.LinkSet(model.Ref(f"{new} 1:2")))
        # (renamed refs keep their stored position; they are not re-sorted)
        assert refs == sorted(
            [("Genesis 1:1", f"{new} 1:1-2"), (f"{new} 1:2", f"{comm} 1:2:1"), (f"{new} 1:2", f"{comm} 1:2:2")]
        )
        assert model.LinkSet({"refs": {"$regex": f"^{base} "}}).count() == 0

        # Notes
        assert model.NoteSet({"ref": f"{new} 1:2"}).count() == 1

        # History (text refs, link history, index-title history)
        assert model.HistorySet({"ref": {"$regex": f"^{base} "}}).count() == 0
        assert model.HistorySet({"ref": {"$regex": f"^{new} "}}).count() == 3
        assert model.HistorySet({"new.refs": f"{new} 1:1-2"}).count() == 1

        # VersionState follows and keeps its flags
        assert model.VersionStateSet({"title": base}).count() == 0
        vs = model.VersionState(new)
        assert vs.get_flag("heComplete") is True
        assert model.StateNode(new).get_available_counts("en") == [1, 2]

        # Dependent commentary now points at the new title and keeps autolinking
        cidx = model.library.get_index(comm)
        assert cidx.base_text_titles == [new]
        assert comm in model.library.get_dependant_indices(new)
        model.Ref(f"{comm} 1:2").autolinker().rebuild_links()
        assert sorted(tuple(link.refs) for link in model.LinkSet(model.Ref(comm))) == [
            (f"{comm} 1:2:1", f"{new} 1:2"),
            (f"{comm} 1:2:2", f"{new} 1:2"),
        ]

    def test_rename_via_tracker_update_with_old_title(self, populated):
        """The Index editor path: tracker.update with oldTitle/title (what /api/index POSTs)."""
        base, _, new = populated
        contents = model.library.get_index(base).contents(raw=True)
        contents["oldTitle"] = base
        contents["title"] = new
        tracker.update(TEST_UID, model.Index, contents)
        assert model.library.get_index(new).title == new
        assert model.Ref(f"{new} 1").text("en").text == ["one", "two"]
        assert model.HistorySet({"title": new, "rev_type": "edit index"}).count() == 1

    def test_rename_updates_alt_struct_refs(self, titles):
        title, he = titles.new("RenAlts")
        new, _ = titles.new("RenAltsNew")
        idx = model.Index(simple_index_dict(title, he, alt_structs=_alt_structs(title))).save()
        idx.title = new
        idx.save()
        assert model.Ref(f"{new}, Part Alpha") == model.Ref(f"{new} 1:1-2:2")
        assert model.Ref(f"{new}, Part Beta 1") == model.Ref(f"{new} 3:1-3:2")

    def test_rename_to_existing_title_rejected(self, titles):
        a, a_he = titles.new("RenA")
        b, b_he = titles.new("RenB")
        make_simple_index(a, a_he)
        make_simple_index(b, b_he)
        idx = model.library.get_index(a)
        idx.title = b
        with pytest.raises(InputError) as e:
            idx.save()
        assert str(e.value) == f'A text called "{b}" already exists.'
        assert model.IndexSet({"title": a}).count() == 1
        assert model.IndexSet({"title": b}).count() == 1
