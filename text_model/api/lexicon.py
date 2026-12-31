"""Lexicon endpoint of `/api/tm/` (contract and example: docs/text-data-model/new-apis.md, "Lexicon").

* `words/<word>`: the dictionary entries of a word (or of two or three words taken as one form), as the reader's
  dictionary box asks them: the form as written and its consonants are both tried and the words are never split
  (the old `/api/words/<word>?always_consonants=1&never_split=1`); `ref` names the segment the word was selected in,
  which narrows the forms to those attested there when there are any.

Everything is read from Postgres (`text_model.repository.api_lexicon`): the forms, the entries they name and their
lexicons in one statement, and with a ref one more naming its node. The rules of the lookup are those of
`sefaria.model.lexicon.LexiconLookupAggregator`, so the entries and their order are the old endpoint's.

Headword completion stays on `/api/words/completion/...` (served from tries in memory, no statement) and the
moderator's entry editor on `/api/lexicon-entry/...` (it reads the stored entry it is about to write).
"""

import unicodedata

from django.urls import path

from sefaria.system.exceptions import InputError
from text_model.api.common import TmNotFound, tm_json, tm_view
from text_model.repository import api_lexicon

# Stored name -> name in the answer, for the fields beside an entry's `content` and for a lexicon's details.
ENTRY_KEYS = {
    "alt_headwords": "altHeadwords",
    "language_code": "languageCode",
    "language_reference": "languageReference",
    "notes": "notes",
    "derivatives": "derivatives",
    "peculiar": "peculiar",
    "all_cited": "allCited",
    "ordinal": "ordinal",
    "occurrence": "occurrence",
    "occurrences": "occurrences",
    "brackets": "brackets",
    "headword_suffix": "headwordSuffix",
}
LEXICON_KEYS = {
    "to_language": "toLanguage",
    "text_categories": "textCategories",
    "index_title": "indexTitle",
    "source": "source",
    "source_url": "sourceUrl",
    "attribution": "attribution",
    "attribution_url": "attributionUrl",
}


def spellings_of(word: str) -> list:
    """The two spellings the dictionary box looks up, as (field of a form, value): the word as written (by its vowelled
    `form`; a Hebrew word with no vowels is a consonantal form, `c_form`) and its consonants (`c_form`)."""
    from sefaria.utils.hebrew import has_cantillation, has_hebrew, strip_cantillation

    def spelling(text, field):
        if has_hebrew(text):
            text = strip_cantillation(text)
            if not has_cantillation(text, detect_vowels=True):
                field = "c_form"
        return field, text

    return [spelling(word, "form"), spelling(strip_cantillation(word, True), "c_form")]


def build_words(word: str, tref=None, reader=None) -> dict:
    from sefaria.model import Ref
    from text_model.repository import library_docs
    from text_model.repository.addresses import AddressResolver

    reader = reader or library_docs.Reader()
    word = unicodedata.normalize("NFC", word)
    out = {"word": word, "lexicons": [], "entries": []}
    place = None
    if tref:
        try:
            oref = Ref(tref)
            out["ref"] = oref.normal()
        except InputError as error:
            raise TmNotFound(getattr(error, "message", None) or str(error)) from None
        resolver = AddressResolver(reader.connection)
        place = api_lexicon.prefix_place(oref, resolver)
        reader.statements += resolver.queries
    index_of = {}
    for _, headword, lexicon_id, name, metadata, fields in api_lexicon.entries(reader, spellings_of(word), place):
        if lexicon_id not in index_of:
            index_of[lexicon_id] = len(out["lexicons"])
            details = {"name": name}
            for stored, key in LEXICON_KEYS.items():
                if stored in (metadata or {}):
                    details[key] = metadata[stored]
            out["lexicons"].append(details)
        fields = fields or {}
        entry = {"lexicon": index_of[lexicon_id], "headword": headword, "content": fields.get("content") or {}}
        for stored, key in ENTRY_KEYS.items():
            if stored in fields:
                entry[key] = fields[stored]
        out["entries"].append(entry)
    return out


@tm_view
def words(request, word):
    """GET /api/tm/words/<word>[?ref=<segment ref>]"""
    return tm_json(build_words(word, request.GET.get("ref")))


urlpatterns = [
    path("words/<path:word>", words),
]
