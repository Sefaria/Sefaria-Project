"""`/api/tm/words/<word>` against the old endpoint, in one process on Postgres.

    SEFARIA_TEXT_BACKEND=postgres python -m pytest text_model/api/tests/lexicon_api_test.py -q -p no:cacheprovider

The truth is what the OLD endpoint answers through Django's test client for the request reader-next makes
(`/api/words/<word>?always_consonants=1&never_split=1[&lookup_ref=<segment ref>]`): the same entries in the same
order, each with the fields the reader reads and its lexicon's details. The old endpoint reads the forms from MongoDB
(`WordForm` stays there) and the entries from Postgres; the new one reads everything from Postgres (WORD_FORM, loaded
by `text_model.migration.word_forms`). Nothing is written.
"""

import pytest

from text_model.api.lexicon import ENTRY_KEYS, LEXICON_KEYS

pytestmark = pytest.mark.django_db

# (word, ref the word was selected in or None)
CASES = [
    ("שלום", None),  # consonants only: both spellings are the same form
    ("שָׁלוֹם", None),  # vowelled: the form and its consonants
    ("שָׁלוֹם", "Proverbs 3:17"),  # a form attested at the ref
    ("שלום", "Genesis 1:1"),  # not attested there: every form
    ("בְּרֵאשִׁ֖ית", "Genesis 1:1"),  # with cantillation, as selected in the reader (BDB Augmented Strong, Jastrow, BDB)
    ("בְּרֵאשִׁית", None),
    ("בראשית", "Genesis 1:1"),
    ("אב", None),  # many forms and dictionaries, the Aramaic BDB among them
    ("אָב", "Genesis 2:24"),
    ("אבא", "Berakhot 2a:1"),  # Jastrow, Klein
    ("אמר", None),  # a form that marks its primary entry (sorted first)
    ("אמר", "Berakhot 2a:1"),
    ("לא", "Berakhot 2a:1"),
    ("רב", None),
    ("עם הארץ", None),  # two words taken as one form (Halachic Terminology)
    ("עם הארץ", "Mishnah Demai 2:2"),
    ("Am Ha'aretz", None),  # a form in Latin letters
    ("מֵאֵימָתַי", "Mishnah Berakhot 1:1"),
    ("מאימתי קורין", "Berakhot 2a:1"),  # two words with no entry of their own: never split
    ("אור", None),
    ("תורה", "Pirkei Avot 1:1"),
    ("מלך", "Psalms 23:1"),
    ("דבר", "Rashi on Genesis 1:1:1"),
    ("ספר", "Zohar, Bereshit 1:1"),
    # spellings that reach a form whose lookup is marked primary (its entries first)
    ("היום", None),
    ("שור", None),
    ("שור", "Bava Kamma 2a:1"),  # no form of it attested there: every form
    ("הבית", None),
    ("הא", "Berakhot 2a:1"),
    ("טמא", None),
    ("מאי", "Berakhot 2a:1"),
    ("ישראל", None),
    ("חייב", "Bava Kamma 2a:1"),
    ("שנאמר", "Berakhot 2a:1"),
    # forms of the Ben Yehuda dictionary
    ("גולה", None),
    ("מְרִיקָה", None),
    ("הַשָּׂגָה", None),
    ("קקקקקק", None),  # no such word
    ("hello", None),
]


def old_words(api, word, ref):
    params = {"always_consonants": "1", "never_split": "1"}
    if ref:
        params["lookup_ref"] = ref
    return api.get(f"/api/words/{word}", **params)


def new_words(api, word, ref):
    return api.get(f"/api/tm/words/{word}", **({"ref": ref} if ref else {}))


def as_old(body):
    """The new answer in the old one's shape, with only the fields the new answer carries."""
    out = []
    for entry in body["entries"]:
        lexicon = body["lexicons"][entry["lexicon"]]
        old = {"headword": entry["headword"], "parent_lexicon": lexicon["name"], "content": entry["content"]}
        for stored, key in ENTRY_KEYS.items():
            if key in entry:
                old[stored] = entry[key]
        details = {"name": lexicon["name"]}
        for stored, key in LEXICON_KEYS.items():
            if key in lexicon:
                details[stored] = lexicon[key]
        old["parent_lexicon_details"] = details
        out.append(old)
    return out


def read_part(old_entry):
    """Of an old entry, what the reader reads (reader-next `LexiconEntryData`)."""
    out = {"headword": old_entry["headword"], "parent_lexicon": old_entry["parent_lexicon"]}
    out["content"] = old_entry.get("content") or {}
    for stored in ENTRY_KEYS:
        if stored in old_entry:
            out[stored] = old_entry[stored]
    details = old_entry["parent_lexicon_details"]
    out["parent_lexicon_details"] = {k: details[k] for k in ("name", *LEXICON_KEYS) if k in details}
    return out


@pytest.mark.parametrize(("word", "ref"), CASES)
def test_entries_are_the_old_endpoints(api, word, ref):
    status, old = old_words(api, word, ref)
    assert status == 200 and isinstance(old, list)
    status, new = new_words(api, word, ref)
    assert status == 200
    assert as_old(new) == [read_part(entry) for entry in old]
    assert new["word"] == word
    assert ("ref" in new) == bool(ref)


def test_the_cases_cover_the_dictionaries(api):
    seen = set()
    for word, ref in CASES:
        seen |= {lexicon["name"] for lexicon in new_words(api, word, ref)[1]["lexicons"]}
    assert {
        "BDB Augmented Strong",
        "BDB Dictionary",
        "BDB Aramaic Dictionary",
        "Jastrow Dictionary",
        "Klein Dictionary",
        "Halachic Terminology",
        "Ben Yehuda Dictionary",
    } <= seen


def test_only_read_fields_are_sent(api):
    _, new = new_words(api, "אב", None)
    assert set(new) == {"word", "lexicons", "entries"}
    assert len(new["entries"]) > 3
    for entry in new["entries"]:
        assert set(entry) <= {"lexicon", "headword", "content", *ENTRY_KEYS.values()}
    for lexicon in new["lexicons"]:
        assert set(lexicon) <= {"name", *LEXICON_KEYS.values()}
        assert isinstance(lexicon["textCategories"], list)
    # the old answer of the same word carries what is not read (the citations of an entry, its neighbours ...)
    _, old = old_words(api, "אב", None)
    assert any({"refs", "quotes", "prev_hw", "next_hw", "strong_number"} & set(entry) for entry in old)


@pytest.mark.parametrize(
    ("word", "ref", "first"),
    [
        ("אמר", None, ("אמר ᴵ", "Klein Dictionary")),
        ("היום", None, ("יוֹם", "Klein Dictionary")),
        ("שור", "Bava Kamma 2a:1", ("שׁוֹר", "Klein Dictionary")),
    ],
)
def test_a_primary_entry_comes_first(api, word, ref, first):
    """WORD_FORM_LOOKUP.is_primary: the entries of a lookup MongoDB marks `primary` come first."""
    _, new = new_words(api, word, ref)
    entry = new["entries"][0]
    assert (entry["headword"], new["lexicons"][entry["lexicon"]]["name"]) == first


def test_a_lookup_by_strong_number(api):
    """544 forms name their entry with its Strong number too. The old endpoint cannot read these on Postgres (the
    entries query has a third key), on MongoDB it answers the entry: the new endpoint does."""
    word = "תּוּבַל קַיִן"
    with pytest.raises(Exception, match="not supported on Postgres"):
        old_words(api, word, None)
    status, new = new_words(api, word, None)
    assert status == 200
    assert [(e["headword"], new["lexicons"][e["lexicon"]]["name"]) for e in new["entries"]] == [
        (word, "BDB Augmented Strong")
    ]


def test_requests_for_one_word(api, monkeypatch):
    """No MongoDB query; one statement for the forms, their entries and lexicons, and with a ref one more naming its
    node (two for a dictionary ref, whose entry is looked up first)."""
    from pymongo.collection import Collection

    from text_model.api.lexicon import build_words
    from text_model.repository import library_docs

    queries = []
    find = Collection.find

    def counted(self, *args, **kwargs):
        queries.append(self.name)
        return find(self, *args, **kwargs)

    monkeypatch.setattr(Collection, "find", counted)
    for word, ref, statements in [
        ("בְּרֵאשִׁ֖ית", "Genesis 1:1", 2),
        ("אמר", "Berakhot 2a:1", 2),
        ("אבא", None, 1),
        ("היום", None, 1),
        ("שור", "Jastrow, שַׁוָּור 1", 3),
    ]:
        reader = library_docs.Reader()
        assert build_words(word, ref, reader)["entries"], word
        assert reader.statements == statements, word
    assert queries == []


def test_attested_at_a_ref_is_a_prefix_of_the_stored_ref():
    """The old lookup asked MongoDB for `refs: {$regex: "^<ref>"}`: `Genesis 1:1` also finds the forms attested at
    `Genesis 1:10`..`1:19`. The chunks looked at are the same: the ref and the refs whose last number extends it; not
    so for a daf (`Berakhot 2a` is not a prefix of `Berakhot 2b`), nor for a range."""
    from sefaria.model import Ref
    from text_model.repository import library_docs
    from text_model.repository.addresses import AddressResolver
    from text_model.repository.api_lexicon import prefix_place

    resolver = AddressResolver(library_docs.Reader().connection)
    place = prefix_place(Ref("Genesis 1:1"), resolver)
    assert place.intervals[:3] == (((1, 1), (1, 1)), ((1, 10), (1, 19)), ((1, 100), (1, 199)))
    place = prefix_place(Ref("Berakhot 2a"), resolver)
    assert len(place.intervals) == 1
    assert prefix_place(Ref("Genesis 1:1-3"), resolver) is None


def test_errors(api):
    status, body = api.get("/api/tm/words/שלום", ref="No Such Book 1:1")
    assert status == 404 and body["code"] == "not_found" and body["error"]
    assert api.client.post("/api/tm/words/שלום").status_code == 405
    status, body = new_words(api, "קקקקקק", None)
    assert status == 200 and body == {"word": "קקקקקק", "lexicons": [], "entries": []}
