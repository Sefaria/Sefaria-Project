"""
Write-path characterization: Lexicon and LexiconEntry -- create / update / delete, the
normalisation, pruning, sanitising and validation of an entry, a lexicon that is only looked
words up in and a dictionary that is also read as a text (an index with a DictionaryNode: its
entries have refs, an order, and neighbours), ``change_lexicon_headword`` and the lexicon-entry
admin endpoints.

Records are synthetic: lexicons named ``WPChar ...`` (their entries are removed with them) and a
``WPChar`` dictionary index (see write_path_support); removed by key at teardown. ``WordForm`` is
not written here (it stays on MongoDB under every backend).
"""

import json
import secrets
import unicodedata
import uuid
from unittest.mock import patch
from urllib.parse import quote

import pytest
from django.test import Client

import sefaria.model as model
from sefaria.helper.schema import change_lexicon_headword, get_available_lexicon_headword
from sefaria.model.lexicon import (
    JastrowDictionaryEntry,
    Lexicon,
    LexiconEntry,
    LexiconEntrySet,
    LexiconEntrySubClassMapping,
)
from sefaria.model.tests.write_path_support import (
    BACKEND,
    RUN_TAG,
    TitleRegistry,
    purge_lexicons,
    unique_name,
)
from sefaria.system.database import db as mongo_db
from sefaria.system.exceptions import InputError

SYNTHETIC_USER_ID_FLOOR = 2_000_000_000


def _lexicon_doc(name, **attrs):
    d = {"name": name, "language": "heb.talmudic", "to_language": "eng", "text_categories": []}
    d.update(attrs)
    return d


@pytest.fixture
def lexicon():
    """A lexicon words are only looked up in (no index): its entries have no refs and no order."""
    name = unique_name("Lexicon")[0]
    Lexicon(_lexicon_doc(name, source="WPChar source", attribution="WPChar")).save()
    yield name
    purge_lexicons()


def _hw(word):
    """A fixture headword: recognisable, unique to the run, without digits or ref-unsafe characters."""
    return f"wpchar{RUN_TAG}{word}"


@pytest.fixture
def dictionary():
    """A dictionary read as a text: a lexicon with `index_title`, an index whose default node is a DictionaryNode of
    it, and three entries (alef, bet, gimel) pointing at their neighbours as an importer writes them."""
    reg = TitleRegistry()
    title, he = reg.new("Dict")
    name = unique_name("Dictionary")[0]
    words = [_hw("alef"), _hw("bet"), _hw("gimel")]
    LexiconEntrySubClassMapping.lexicon_class_map[name] = JastrowDictionaryEntry
    try:
        Lexicon(
            _lexicon_doc(name, index_title=title, version_title="WPChar Dictionary Edition", version_lang="en")
        ).save()
        model.Index(
            {
                "title": title,
                "categories": ["Reference", "Dictionary"],
                "schema": {
                    "nodeType": "SchemaNode",
                    "key": title,
                    "titles": [
                        {"lang": "en", "text": title, "primary": True},
                        {"lang": "he", "text": he, "primary": True},
                    ],
                    "nodes": [
                        {
                            "nodeType": "DictionaryNode",
                            "default": True,
                            "lexiconName": name,
                            "firstWord": words[0],
                            "lastWord": words[-1],
                            "headwordMap": [],
                        }
                    ],
                },
            }
        ).save()
        Lexicon().load({"name": name}).save()  # (now that its index exists)
        for i, word in enumerate(words):
            d = {
                "parent_lexicon": name,
                "headword": word,
                "rid": f"WPC{i:05d}",
                "content": {"senses": [{"definition": f"meaning of {word}"}]},
            }
            if i:
                d["prev_hw"] = words[i - 1]
            if i < len(words) - 1:
                d["next_hw"] = words[i + 1]
            JastrowDictionaryEntry(d).save()
        yield {"lexicon": name, "title": title, "words": words}
    finally:
        try:
            purge_lexicons(entries_only=True)
            reg.purge()
            purge_lexicons()
        finally:
            LexiconEntrySubClassMapping.lexicon_class_map.pop(name, None)


@pytest.fixture
def staff(db):
    from django.contrib.auth.models import User

    token = uuid.uuid4().hex
    user = User.objects.create_user(
        id=SYNTHETIC_USER_ID_FLOOR + secrets.randbelow(100_000_000),
        username=f"wpchar-staff-{token}",
        email=f"wpchar-staff-{token}@example.com",
        password="password",
    )
    user.is_staff = True
    user.save()
    client = Client()
    client.force_login(user)
    yield client, user
    mongo_db.profiles.delete_many({"id": user.id})


def _entry(lexicon, headword):
    return LexiconEntry().load({"parent_lexicon": lexicon, "headword": headword})


def _json(response):
    return json.loads(response.content)


# ---------------------------------------------------------------------------------------------
# lexicons
# ---------------------------------------------------------------------------------------------


class TestLexicon:
    def test_create_load_update_delete(self, lexicon):
        loaded = Lexicon().load({"name": lexicon})
        assert (loaded.language, loaded.to_language, loaded.text_categories) == ("heb.talmudic", "eng", [])
        assert (loaded.source, loaded.attribution) == ("WPChar source", "WPChar")
        loaded.source_url = "https://wpchar-lexicon.test"
        loaded.should_autocomplete = True
        loaded.save()
        again = Lexicon().load({"name": lexicon})
        assert again._id == loaded._id
        assert (again.source_url, again.should_autocomplete) == ("https://wpchar-lexicon.test", True)
        again.delete()
        assert Lexicon().load({"name": lexicon}) is None

    def test_required_attributes(self, lexicon):
        with pytest.raises(InputError):
            Lexicon({"name": unique_name("Lexicon")[0], "language": "heb"}).save()

    def test_delete_and_its_entries(self, lexicon):
        LexiconEntry({"parent_lexicon": lexicon, "headword": _hw("orphan")}).save()
        Lexicon().load({"name": lexicon}).delete()
        if BACKEND == "postgres":
            # EXPECTED DIFFERENCE: an entry belongs to its lexicon by key and goes with it; MongoDB deletes the
            # lexicon record only and leaves its entries naming a lexicon that is gone
            assert LexiconEntrySet({"parent_lexicon": lexicon}).count() == 0
        else:
            assert LexiconEntrySet({"parent_lexicon": lexicon}).count() == 1


# ---------------------------------------------------------------------------------------------
# entries of a lexicon without an index
# ---------------------------------------------------------------------------------------------


class TestLookupEntry:
    def test_create_load_update_delete(self, lexicon):
        hw = _hw("word")
        entry = LexiconEntry(
            {
                "parent_lexicon": lexicon,
                "headword": hw,
                "content": {"senses": [{"definition": "a <b>fixture</b> word"}]},
                "refs": ["Genesis 1:1"],
                "alt_headwords": [hw + "alt"],
                "strong_number": "9999",
            }
        ).save()
        loaded = _entry(lexicon, hw)
        assert type(loaded) is LexiconEntry  # no class of its own for this lexicon
        assert loaded._id == entry._id
        assert loaded.content == {"senses": [{"definition": "a <b>fixture</b> word"}]}
        assert (loaded.refs, loaded.alt_headwords, loaded.strong_number) == (["Genesis 1:1"], [hw + "alt"], "9999")
        assert loaded.contents()["parent_lexicon_details"]["name"] == lexicon
        assert [e.headword for e in LexiconEntrySet({"parent_lexicon": lexicon})] == [hw]

        loaded.content = {"senses": [{"definition": "changed"}]}
        loaded.notes = "a note"
        loaded.save()
        again = _entry(lexicon, hw)
        assert again._id == entry._id
        assert (again.content, again.notes) == ({"senses": [{"definition": "changed"}]}, "a note")

        again.headword = hw + "renamed"
        again.save()
        assert _entry(lexicon, hw) is None
        assert _entry(lexicon, hw + "renamed")._id == entry._id

        _entry(lexicon, hw + "renamed").delete()
        assert LexiconEntrySet({"parent_lexicon": lexicon}).count() == 0

    def test_normalization_pruning_and_sanitizing(self, lexicon):
        decomposed = unicodedata.normalize("NFD", _hw("é"))
        LexiconEntry(
            {
                "parent_lexicon": lexicon,
                "headword": decomposed,
                "content": {"senses": [{"definition": "ok <script>x</script>", "notes": ""}, {}], "morphology": ""},
                "notes": "",
                "refs": [],
                "quotes": ["kept <script> as written"],
            }
        ).save()
        loaded = _entry(lexicon, unicodedata.normalize("NFC", decomposed))
        assert loaded is not None  # the headword is stored NFC-normalized
        # empty values are pruned, html outside the allowed tags is escaped, identity fields are left alone
        assert loaded.content == {"senses": [{"definition": "ok &lt;script&gt;x&lt;/script&gt;"}]}
        assert not hasattr(loaded, "notes") and not hasattr(loaded, "refs")
        assert loaded.quotes == ["kept <script> as written"]

    def test_validation(self, lexicon):
        with pytest.raises(AttributeError):  # CHARACTERIZATION: normalising reads the headword before it is required
            LexiconEntry({"parent_lexicon": lexicon}).save()
        with pytest.raises(InputError, match="would not render safely"):
            LexiconEntry({"parent_lexicon": lexicon, "headword": _hw("<b>x</b>")}).save()
        entry = LexiconEntry({"parent_lexicon": lexicon, "headword": _hw("patch")}).save()
        with pytest.raises(InputError, match="Cannot set non-content or unknown attrs"):
            entry.replace_content_attrs({"headword": "other"})
        entry.replace_content_attrs({"notes": "only notes"})
        entry.save()
        assert _entry(lexicon, _hw("patch")).notes == "only notes"
        assert LexiconEntrySet({"parent_lexicon": lexicon}).count() == 1

    def test_same_headword_twice(self, lexicon):
        """A lexicon without an index does not require unique headwords; in a dictionary index it does."""
        hw = _hw("twin")
        LexiconEntry({"parent_lexicon": lexicon, "headword": hw, "notes": "one"}).save()
        LexiconEntry({"parent_lexicon": lexicon, "headword": hw, "notes": "two"}).save()
        assert sorted(e.notes for e in LexiconEntrySet({"parent_lexicon": lexicon, "headword": hw})) == ["one", "two"]
        assert get_available_lexicon_headword(lexicon, hw) == hw + "²"
        assert get_available_lexicon_headword(lexicon, f"  {hw}²  ") == hw + "²"
        assert get_available_lexicon_headword(lexicon, hw, exclude_headword=hw) == hw
        with pytest.raises(ValueError, match="must not be empty"):
            get_available_lexicon_headword(lexicon, " ² ")

    def test_entry_of_a_lexicon_that_does_not_exist(self, lexicon):
        name = unique_name("NoLexicon")[0]
        entry = LexiconEntry({"parent_lexicon": name, "headword": _hw("lost")})
        if BACKEND == "postgres":
            # EXPECTED DIFFERENCE: an entry points at its lexicon by key; MongoDB stores an entry naming any lexicon
            with pytest.raises(InputError):
                entry.save()
            assert LexiconEntrySet({"parent_lexicon": name}).count() == 0
        else:
            entry.save()
            assert LexiconEntrySet({"parent_lexicon": name}).count() == 1


# ---------------------------------------------------------------------------------------------
# entries of a dictionary read as a text
# ---------------------------------------------------------------------------------------------


class TestDictionaryEntry:
    def test_entries_have_refs_and_neighbours(self, dictionary):
        lex, title, (alef, bet, gimel) = dictionary["lexicon"], dictionary["title"], dictionary["words"]
        entry = _entry(lex, bet)
        assert type(entry) is JastrowDictionaryEntry
        assert (entry.prev_hw, entry.next_hw) == (alef, gimel)
        assert not hasattr(_entry(lex, alef), "prev_hw") and not hasattr(_entry(lex, gimel), "next_hw")
        oref = model.Ref(f"{title}, {bet}")
        assert oref.normal() == f"{title}, {bet}"
        assert oref.index_node.get_text() == [f"{bet} meaning of {bet}"]
        assert model.Ref(f"{title}, {bet} 1").normal() == f"{title}, {bet} 1"
        assert sorted(e.headword for e in LexiconEntrySet({"parent_lexicon": lex})) == sorted([alef, bet, gimel])

    def test_validation(self, dictionary):
        lex, (alef, bet, _gimel) = dictionary["lexicon"], dictionary["words"]
        with pytest.raises(InputError, match="already exists"):
            JastrowDictionaryEntry({"parent_lexicon": lex, "headword": alef, "rid": "WPC90000"}).save()
        with pytest.raises(InputError, match="would not resolve as a ref"):
            JastrowDictionaryEntry({"parent_lexicon": lex, "headword": _hw("a.b"), "rid": "WPC90001"}).save()
        new = JastrowDictionaryEntry({"parent_lexicon": lex, "headword": _hw("norid")})
        if BACKEND == "postgres":
            # EXPECTED DIFFERENCE: `rid` (the import's row id) is not stored on Postgres (the entry's position is), so
            # the classes that require it accept an entry without one there
            new.save()
            new.delete()
        else:
            with pytest.raises(InputError):
                new.save()
        entry = _entry(lex, bet)
        entry.headword = alef
        with pytest.raises(InputError, match="already exists"):
            entry.save()
        assert LexiconEntrySet({"parent_lexicon": lex}).count() == 3

    def test_content_update_keeps_the_ref(self, dictionary):
        lex, title, (_alef, bet, _gimel) = dictionary["lexicon"], dictionary["title"], dictionary["words"]
        entry = _entry(lex, bet)
        entry.content = {"senses": [{"definition": "a new meaning"}]}
        entry.save()
        model.Ref.remove_ref_from_cache(title, f"{title}, {bet}")
        assert model.Ref(f"{title}, {bet}").index_node.get_text() == [f"{bet} a new meaning"]
        assert (_entry(lex, bet).prev_hw, _entry(lex, bet).next_hw) == (dictionary["words"][0], dictionary["words"][2])

    def test_new_entry_between_two(self, dictionary):
        lex, title, (alef, bet, _gimel) = dictionary["lexicon"], dictionary["title"], dictionary["words"]
        new = _hw("alefbis")
        JastrowDictionaryEntry(
            {
                "parent_lexicon": lex,
                "headword": new,
                "rid": "WPC00000a",
                "prev_hw": alef,
                "next_hw": bet,
                "content": {"senses": [{"definition": "in between"}]},
            }
        ).save()
        entry = _entry(lex, new)
        assert (entry.prev_hw, entry.next_hw) == (alef, bet)
        assert model.Ref(f"{title}, {new}").index_node.get_text() == [f"{new} in between"]
        if BACKEND == "postgres":
            # EXPECTED DIFFERENCE: the neighbours of an entry are the entries at the positions next to it, so the
            # entries around a new one point at it at once; on MongoDB `prev_hw` / `next_hw` are stored on each entry
            # and whoever adds an entry must rewrite its neighbours
            assert (_entry(lex, alef).next_hw, _entry(lex, bet).prev_hw) == (new, new)
        else:
            assert (_entry(lex, alef).next_hw, _entry(lex, bet).prev_hw) == (bet, alef)

    def test_change_lexicon_headword(self, dictionary):
        lex, title, (alef, bet, gimel) = dictionary["lexicon"], dictionary["title"], dictionary["words"]
        new = _hw("betnew")
        with pytest.raises(ValueError, match="already exists"):
            change_lexicon_headword(lex, bet, alef, rebuild_library=False)
        assert change_lexicon_headword(lex, bet, new, rebuild_library=False) == new
        assert _entry(lex, bet) is None
        entry = _entry(lex, new)
        assert (entry.prev_hw, entry.next_hw) == (alef, gimel)
        assert entry.content == {"senses": [{"definition": f"meaning of {bet}"}]}
        # the neighbours point at the new headword
        assert (_entry(lex, alef).next_hw, _entry(lex, gimel).prev_hw) == (new, new)
        model.Ref.clear_cache()
        assert model.Ref(f"{title}, {new}").index_node.get_text() == [f"{new} meaning of {bet}"]
        with pytest.raises(Exception):  # noqa: B017, PT011 -- the old headword is no entry of the dictionary any more
            model.Ref(f"{title}, {bet}")

    def test_delete_entry(self, dictionary):
        lex, (alef, bet, gimel) = dictionary["lexicon"], dictionary["words"]
        _entry(lex, bet).delete()
        assert _entry(lex, bet) is None
        assert sorted(e.headword for e in LexiconEntrySet({"parent_lexicon": lex})) == sorted([alef, gimel])
        if BACKEND == "postgres":
            # EXPECTED DIFFERENCE: the neighbours are derived from the positions, so they close up over a deleted
            # entry; MongoDB keeps `next_hw` / `prev_hw` naming the entry that is gone
            assert (_entry(lex, alef).next_hw, _entry(lex, gimel).prev_hw) == (gimel, alef)
        else:
            assert (_entry(lex, alef).next_hw, _entry(lex, gimel).prev_hw) == (bet, bet)


# ---------------------------------------------------------------------------------------------
# the lexicon-entry admin endpoints
# ---------------------------------------------------------------------------------------------


def _patch(client, url, body):
    return client.patch(url, data=json.dumps(body), content_type="application/json")


class TestLexiconEntryApi:
    def test_content_patch(self, lexicon, staff):
        client, user = staff
        hw = _hw("api")
        LexiconEntry({"parent_lexicon": lexicon, "headword": hw, "notes": "before", "refs": ["Genesis 1:1"]}).save()
        url = f"/api/lexicon-entry/{quote(lexicon)}/{quote(hw)}"
        got = _json(client.get(url))
        assert got["entry"]["notes"] == "before"
        assert "notes" in got["content_attr_names"] and "headword" not in got["content_attr_names"]
        r = _patch(client, url, {"content": {"notes": "after", "derivatives": "d"}})
        assert r.status_code == 200
        assert _json(r)["status"] == "ok"
        loaded = _entry(lexicon, hw)
        assert (loaded.notes, loaded.derivatives) == ("after", "d")
        assert loaded.refs == ["Genesis 1:1"]  # not a content attribute: untouched
        h = model.HistorySet({"rev_type": "edit lexicon_entry", "new.parent_lexicon": lexicon})
        assert h.count() == 1
        assert (h[0].user, h[0].old["notes"], h[0].new["notes"]) == (user.id, "before", "after")
        r = _patch(client, url, {"content": {"headword": "x"}})
        assert r.status_code == 400
        assert _patch(client, f"/api/lexicon-entry/{quote(lexicon)}/{quote(_hw('none'))}", {}).status_code == 404
        assert _patch(Client(), url, {"content": {"notes": "anonymous"}}).status_code == 403
        assert _entry(lexicon, hw).notes == "after"

    def test_headword_patch(self, lexicon, staff):
        client, _user = staff
        hw, taken = _hw("apihw"), _hw("taken")
        LexiconEntry({"parent_lexicon": lexicon, "headword": hw, "notes": "n"}).save()
        LexiconEntry({"parent_lexicon": lexicon, "headword": taken}).save()
        url = f"/api/lexicon-entry/headword/{quote(lexicon)}/{quote(hw)}"
        assert _patch(client, url, {}).status_code == 400
        assert _json(_patch(client, url, {"new_headword": f" {hw} "})) == {"status": "ok", "headword": hw}
        with patch("sefaria.helper.schema.library"):  # (a rename ends with library.rebuild(): not what is pinned here)
            r = _patch(client, url, {"new_headword": taken})
        # a headword that is taken gets the next free superscript
        assert _json(r) == {"status": "ok", "headword": taken + "²"}
        assert _entry(lexicon, hw) is None
        assert _entry(lexicon, taken + "²").notes == "n"
        assert model.HistorySet({"rev_type": "edit lexicon_entry", "new.headword": taken + "²"}).count() == 1
