"""
Write-path characterization: Version lifecycle -- create/save validation and normalization,
versionTitle rename (run_version_rename, the helper behind /api/version-rename), merge, split,
delete, and their effect on text reads, history and VersionState.

Observed via Version().load / VersionSet / Ref.text / HistorySet / StateNode. Records are synthetic
``WPChar`` records (see write_path_support).
"""

import pytest

import sefaria.model as model
import sefaria.tracker as tracker
from sefaria.helper.text import merge_text_versions, split_text_section
from sefaria.helper.texts.tasks import run_version_rename
from sefaria.model.tests.write_path_support import (
    BACKEND,
    TEST_UID,
    TitleRegistry,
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
    title, he = titles.new("Ver")
    make_simple_index(title, he)
    return title


def _base(book, vt, **extra):
    d = {"title": book, "versionTitle": vt, "versionSource": "https://example.com", "language": "en", "chapter": []}
    d.update(extra)
    return d


class TestVersionValidation:
    def test_language_must_be_en_or_he(self, book):
        with pytest.raises(InputError) as e:
            model.Version(_base(book, vtitle("Lang"), language="de")).save()
        assert str(e.value) == "Version language must be either 'en' or 'he'"

    def test_index_must_exist(self, titles):
        with pytest.raises(InputError) as e:
            model.Version(_base("WPChar Missing Index", vtitle("NoIdx"))).save()
        assert str(e.value) == "Versions cannot be created for non existing Index records"

    def test_direction_must_be_rtl_or_ltr(self, book):
        with pytest.raises(InputError) as e:
            model.Version(_base(book, vtitle("Dir"), direction="up")).save()
        assert str(e.value) == "Version direction must be either 'rtl' or 'ltr'"

    def test_some_version_must_be_primary(self, book):
        with pytest.raises(InputError) as e:
            model.Version(_base(book, vtitle("NotPrim"), isPrimary=False)).save()
        assert str(e.value) == "There must be at least one version that is primary."
        make_version(book, vtitle("Prim"))
        make_version(book, vtitle("NotPrim2"), isPrimary=False)
        assert model.VersionSet({"title": book}).count() == 2

    def test_cannot_unset_the_only_primary(self, book):
        v = make_version(book, vtitle("OnlyPrim"))
        v.isPrimary = False
        with pytest.raises(InputError):
            v.save()

    def test_is_source_must_be_bool(self, book):
        with pytest.raises(AssertionError):
            model.Version(_base(book, vtitle("Src"), isSource="yes")).save()

    def test_missing_required_attr(self, book):
        d = _base(book, vtitle("NoSource"))
        del d["versionSource"]
        with pytest.raises(InputError):
            model.Version(d).save()

    def test_unknown_attr_is_dropped(self, book):
        # attributes outside required/optional attrs are not validated, just not persisted
        v = model.Version(_base(book, vtitle("Unknown"), bogusField=1)).save()
        assert getattr(model.Version().load({"_id": v._id}), "bogusField", None) is None

    def test_content_deeper_than_schema_is_accepted(self, book):
        # CHARACTERIZATION: Version._validate does not check the depth of `chapter` against the
        # schema (only index_offsets_by_depth); TextChunk._validate is what enforces depth.
        make_version(book, vtitle("Deep"), chapter=[[["too", "deep"]]])
        # EXPECTED DIFFERENCE on Postgres (Decided 58): content deeper than its node is not stored, as at load
        # (problem `content_deeper_than_depth`, domain `write`)
        expected = [] if BACKEND == "postgres" else [[["too", "deep"]]]
        assert model.Version().load({"title": book, "versionTitle": vtitle("Deep")}).chapter == expected

    def test_duplicate_title_versiontitle_language_not_prevented_by_model(self, book):
        make_version(book, vtitle("Twice"), chapter=[["a"]])
        # CHARACTERIZATION: uniqueness of (title, versionTitle, language) is not enforced by
        # Version.save(); only TextChunk.save() guards against creating a colliding version.
        make_version(book, vtitle("Twice"), chapter=[["b"]])
        assert model.VersionSet({"title": book, "versionTitle": vtitle("Twice")}).count() == 2


class TestVersionNormalization:
    def test_defaults_derived_from_language(self, book):
        en = make_version(book, vtitle("NormEn"))
        assert (en.actualLanguage, en.languageFamilyName, en.direction, en.isSource, en.isPrimary) == (
            "en",
            "english",
            "ltr",
            False,
            True,
        )
        he = make_version(book, vtitle("NormHe"), language="he")
        assert (he.actualLanguage, he.languageFamilyName, he.direction, he.isSource, he.isPrimary) == (
            "he",
            "hebrew",
            "rtl",
            True,
            True,
        )
        en2 = make_version(book, vtitle("NormEnTwo"))
        assert en2.isPrimary is False

    def test_actual_language_from_bracket_suffix(self, book):
        v = make_version(book, vtitle("Yid") + " [yi]", language="he")
        assert (v.actualLanguage, v.languageFamilyName, v.direction) == ("yi", "yiddish", "rtl")
        assert v.versionTitle == vtitle("Yid") + " [yi]"

    def test_non_en_he_actual_language_gets_suffix_on_create_only(self, book):
        make_version(book, vtitle("Bare"))
        v = make_version(book, vtitle("Fr"), actualLanguage="fr")
        assert v.versionTitle == vtitle("Fr") + " [fr]"
        v.versionNotes = "resave"
        v.save()
        assert v.versionTitle == vtitle("Fr") + " [fr]"

    @pytest.mark.parametrize(("given", "stored"), [("2", 2.0), (1, 1.0), ("1.5", 1.5), ("high", None)])
    def test_priority_coerced_to_float(self, book, given, stored):
        v = make_version(book, vtitle("Prio"), priority=given)
        # EXPECTED DIFFERENCE on Postgres (Decided 58): a null priority is not stored, so it is absent, not None
        # (rule `blank_version_fields` of the read parity)
        assert getattr(model.Version().load({"_id": v._id}), "priority", None) == stored
        if BACKEND == "mongo":
            assert model.Version().load({"_id": v._id}).priority == stored

    def test_trailing_empty_content_trimmed_on_save(self, book):
        v = make_version(book, vtitle("TrimV"), chapter=[["a", "", " "], [], ["", ""]])
        # whitespace-only trailing segments are trimmed, but trailing empty sections are kept
        # EXPECTED DIFFERENCE on Postgres: empty placeholders are not stored (rule `empty_placeholders_not_stored`)
        expected = [["a"]] if BACKEND == "postgres" else [["a"], [], []]
        assert model.Version().load({"_id": v._id}).chapter == expected


class TestVersionRename:
    def test_rename_moves_text_and_history(self, book):
        old, new = vtitle("RenOld"), vtitle("RenNew")
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:1"), old, "en", "text", direction="ltr")
        result, status = run_version_rename(TEST_UID, old, new, book)
        assert status == 200
        assert result == {"status": "ok", "index": book, "versionTitle": old, "newVersionTitle": new, "language": "en"}
        assert model.Version().load({"title": book, "versionTitle": old}) is None
        assert model.Ref(f"{book} 1:1").text("en", vtitle=new).text == "text"
        assert model.HistorySet({"ref": f"{book} 1:1", "version": old}).count() == 0
        assert model.HistorySet({"ref": f"{book} 1:1", "version": new}).count() == 1
        meta = model.HistorySet({"title": book, "rev_type": "edit version_metadata"})
        assert (meta[0].old["versionTitle"], meta[0].new["versionTitle"]) == (old, new)

    def test_rename_errors(self, book):
        make_version(book, vtitle("A"))
        make_version(book, vtitle("B"))
        result, status = run_version_rename(TEST_UID, vtitle("A"), vtitle("B"), book)
        assert (status, result["error"]) == (409, f'Version "{vtitle("B")}" already exists')
        result, status = run_version_rename(TEST_UID, vtitle("Nope"), vtitle("C"), book)
        assert (status, result["error"]) == (404, f'No Version "{vtitle("Nope")}" found')

    def test_rename_ambiguous_without_language(self, book):
        vt = vtitle("Amb")
        make_version(book, vt)
        make_version(book, vt, language="he")
        result, status = run_version_rename(TEST_UID, vt, vtitle("AmbNew"), book)
        assert status == 409
        result, status = run_version_rename(TEST_UID, vt, vtitle("AmbNew"), book, language="he")
        assert status == 200
        assert model.Version().load({"title": book, "versionTitle": vtitle("AmbNew")}).language == "he"
        assert model.Version().load({"title": book, "versionTitle": vt}).language == "en"


class TestMergeSplitDelete:
    def test_merge_text_versions_prefers_first(self, book):
        v1, v2 = vtitle("MergeOne"), vtitle("MergeTwo")
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1"), v1, "en", ["a", ""], direction="ltr")
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1"), v2, "en", ["X", "b", "c"], direction="ltr")
        assert merge_text_versions(v1, v2, book, "en") == {"status": "ok"}
        assert model.Version().load({"title": book, "versionTitle": v2}) is None
        assert model.Ref(f"{book} 1").text("en", vtitle=v1).text == ["a", "b", "c"]
        assert model.HistorySet({"ref": {"$regex": f"^{book}"}, "version": v2}).count() == 0
        assert model.HistorySet({"ref": {"$regex": f"^{book}"}, "version": v1}).count() == 4
        assert merge_text_versions(v1, vtitle("Absent"), book, "en") == {
            "error": f"Version not found: {vtitle('Absent')}"
        }

    def test_merge_complex_versions(self, titles):
        title, he = titles.new("MergeComplex")
        make_complex_index(title, he)
        v1, v2 = vtitle("MergeCOne"), vtitle("MergeCTwo")
        tracker.modify_text(TEST_UID, model.Ref(f"{title}, Intro"), v1, "en", ["i1"], direction="ltr")
        tracker.modify_text(TEST_UID, model.Ref(f"{title} 1"), v2, "en", ["d1"], direction="ltr")
        merge_text_versions(v1, v2, title, "en")
        assert model.Version().load({"title": title, "versionTitle": v1}).chapter == {
            "Intro": ["i1"],
            "default": [["d1"]],
        }

    def test_split_text_section(self, book):
        old, new = vtitle("SplitOld"), vtitle("SplitNew")
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1"), old, "en", ["a", "b"], direction="ltr")
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 2"), old, "en", ["c"])
        split_text_section(model.Ref(f"{book} 2"), "ltr", old, new)
        # the emptied section stays as an empty list in the old version
        # EXPECTED DIFFERENCE on Postgres: empty placeholders are not stored (rule `empty_placeholders_not_stored`)
        expected = [["a", "b"]] if BACKEND == "postgres" else [["a", "b"], []]
        assert model.Ref(book).text("en", vtitle=old).text == expected
        assert model.Ref(book).text("en", vtitle=new).text == [[], ["c"]]
        assert model.HistorySet({"ref": f"{book} 2:1", "version": new}).count() == 1
        assert model.HistorySet({"ref": f"{book} 1:1", "version": old}).count() == 1
        assert (
            model.Version().load({"title": book, "versionTitle": new}).versionSource
            == model.Version().load({"title": book, "versionTitle": old}).versionSource
        )

    def test_delete_version(self, book):
        keep, drop = vtitle("Keep"), vtitle("Drop")
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:1"), keep, "en", "k", direction="ltr")
        tracker.modify_text(TEST_UID, model.Ref(f"{book} 1:2"), drop, "en", "d", direction="ltr")
        model.Version().load({"title": book, "versionTitle": drop}).delete()
        assert [v.versionTitle for v in model.VersionSet({"title": book})] == [keep]
        assert model.Ref(f"{book} 1").text("en").text == ["k"]
        # asking for the deleted version by title silently yields empty text
        assert model.Ref(f"{book} 1").text("en", vtitle=drop).text == []
        # history of the deleted version's edits is kept
        assert model.HistorySet({"ref": f"{book} 1:2", "version": drop}).count() == 1
