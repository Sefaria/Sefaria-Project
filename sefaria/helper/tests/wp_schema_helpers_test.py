"""
Write-path characterization: schema-changing helpers in sefaria.helper.schema -- node title change
(with ref cascade), attach/remove branch, simple->complex conversion, depth change -- and their
effect on text reads, links, notes, history and version state.

Observed via Ref resolution / Ref.text / LinkSet / NoteSet / HistorySet / VersionState. Records are
synthetic ``WPChar`` records (see sefaria/model/tests/write_path_support.py).
"""

import pytest

import sefaria.model as model
import sefaria.tracker as tracker
from sefaria.helper import schema as schema_helper
from sefaria.model.tests.write_path_support import (
    TEST_UID,
    TitleRegistry,
    make_complex_index,
    make_simple_index,
    vtitle,
)
from sefaria.system.exceptions import InputError


@pytest.fixture
def titles():
    reg = TitleRegistry()
    yield reg
    reg.purge()


def _note(tref):
    model.Note({"text": "n", "public": True, "owner": TEST_UID, "ref": tref, "type": "note"}).save()


class TestChangeNodeTitle:
    def test_primary_english_title_change_cascades(self, titles):
        title, he = titles.new("NodeTitle")
        make_complex_index(title, he)
        vt = vtitle("NodeTitle En")
        tracker.modify_text(TEST_UID, model.Ref(f"{title}, Intro"), vt, "en", ["i1", "i2"], direction="ltr")
        model.Link({"refs": [f"{title}, Intro 2", "Genesis 1:1"], "type": "x"}).save()
        _note(f"{title}, Intro 1")

        node = model.library.get_index(title).nodes.children[0]
        schema_helper.change_node_title(node, "Intro", "en", "Preface")

        assert model.Ref(f"{title}, Preface 2").text("en").text == "i2"
        with pytest.raises(InputError):
            model.Ref(f"{title}, Intro 2")
        assert [link.refs for link in model.LinkSet(model.Ref(f"{title}, Preface 2"))] == [
            ["Genesis 1:1", f"{title}, Preface 2"]
        ]
        assert model.NoteSet({"ref": f"{title}, Preface 1"}).count() == 1
        assert model.HistorySet({"ref": {"$regex": f"^{title}, Intro"}}).count() == 0
        assert model.HistorySet({"ref": {"$regex": f"^{title}, Preface"}}).count() == 2
        node = model.library.get_index(title).nodes.children[0]
        assert node.primary_title("en") == "Preface"
        assert node.key == "Intro"  # the version-content key does not change

    def test_non_primary_title_is_added_without_cascade(self, titles):
        title, he = titles.new("NodeAlt")
        make_complex_index(title, he)
        node = model.library.get_index(title).nodes.children[0]
        node.add_title("Opening", "en")
        node.index.save()
        schema_helper.change_node_title(node, "Opening", "en", "Prologue")
        assert model.Ref(f"{title}, Prologue 1") == model.Ref(f"{title}, Intro 1")
        with pytest.raises(InputError):
            model.Ref(f"{title}, Opening 1")


class TestStructureHelpers:
    def test_convert_simple_index_to_complex_keeps_refs(self, titles):
        title, he = titles.new("ToComplex")
        idx = make_simple_index(title, he)
        tracker.modify_text(
            TEST_UID, model.Ref(f"{title} 1"), vtitle("ToComplex En"), "en", ["a", "b"], direction="ltr"
        )
        model.Link({"refs": [f"{title} 1:2", "Genesis 1:1"], "type": "x"}).save()
        vs = model.VersionState(title)
        vs.set_flag("enComplete", True).save()

        schema_helper.convert_simple_index_to_complex(idx)

        idx = model.library.get_index(title)
        assert idx.is_complex()
        assert model.Ref(f"{title} 1:2").index_node.is_default()
        assert model.Ref(f"{title} 1").text("en").text == ["a", "b"]
        assert model.LinkSet(model.Ref(f"{title} 1:2")).count() == 1
        assert model.VersionState(title).get_flag("enComplete") is True
        assert model.StateNode(f"{title}").versionState is not None

    def test_attach_and_remove_branch(self, titles):
        title, he = titles.new("Branch")
        make_complex_index(title, he)
        vt = vtitle("Branch En")
        tracker.modify_text(TEST_UID, model.Ref(f"{title} 1"), vt, "en", ["d"], direction="ltr")

        new_node = model.JaggedArrayNode()
        new_node.add_primary_titles("Appendix", "נספח")
        new_node.add_structure(["Paragraph"])
        new_node.key = "Appendix"
        new_node.validate()
        schema_helper.attach_branch(new_node, model.library.get_index(title).nodes, place=1)

        idx = model.library.get_index(title)
        assert [c.key for c in idx.nodes.children] == ["Intro", "Appendix", "default"]
        # an empty, newly attached node reads back empty (a segment beyond the extent reads as [])
        assert model.Ref(f"{title}, Appendix 1").text("en").text == []
        tracker.modify_text(TEST_UID, model.Ref(f"{title}, Appendix 1"), vt, "en", "app")
        assert model.Ref(f"{title}, Appendix").text("en").text == ["app"]
        model.Link({"refs": [f"{title}, Appendix 1", "Genesis 1:1"], "type": "x"}).save()

        schema_helper.remove_branch(model.Ref(f"{title}, Appendix").index_node)

        with pytest.raises(InputError):
            model.Ref(f"{title}, Appendix 1")
        assert [c.key for c in model.library.get_index(title).nodes.children] == ["Intro", "default"]
        assert "Appendix" not in model.Version().load({"title": title, "versionTitle": vt}).chapter
        assert model.LinkSet({"refs": {"$regex": f"^{title}, Appendix"}}).count() == 0
        assert model.Ref(f"{title} 1").text("en").text == ["d"]

    def test_change_node_structure_up_and_down(self, titles):
        title, he = titles.new("Resize")
        make_simple_index(title, he)
        vt = vtitle("Resize En")
        tracker.modify_text(TEST_UID, model.Ref(f"{title} 1"), vt, "en", ["a", "b"], direction="ltr")
        model.Link({"refs": [f"{title} 1:2", "Genesis 1:1"], "type": "x"}).save()

        node = model.library.get_index(title).nodes
        schema_helper.change_node_structure(node, ["Chapter", "Verse", "Word"])
        assert model.library.get_index(title).nodes.depth == 3
        assert model.Ref(title).text("en").text == [[["a"], ["b"]]]
        assert [link.refs for link in model.LinkSet(model.Ref(title))] == [["Genesis 1:1", f"{title} 1:2:1"]]

        node = model.library.get_index(title).nodes
        schema_helper.change_node_structure(node, ["Chapter", "Verse"])
        assert model.Ref(title).text("en").text == [["a", "b"]]
        assert [link.refs for link in model.LinkSet(model.Ref(title))] == [["Genesis 1:1", f"{title} 1:2"]]
