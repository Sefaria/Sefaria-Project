"""
Resolve "see entry" cross references inside dictionary-structured works (e.g. Encyclopedia Talmudit).

Encyclopedia Talmudit refers to its own entries with "ע\"ע X" / "וע\"ע X" / "וע' X" (= see the entry X).
The NER tags X as a citation, and the RefResolver then either fails (most entries are not titles of anything) or,
worse, resolves X to an unrelated work that happens to share the name:
    ע"ע תרומה      -> Exodus 25:1-27:19 (parashat Terumah)
    וע' כלים        -> Mishnah Kelim
    ע"ע ספר תורה   -> Tractate Sefer Torah
    ע"ע מנחות       -> Mishnah Menachot (ambiguous)
This resolver runs before category / ref resolution. When the book context is a dictionary (an Index containing a
DictionaryNode) and the citation is directly preceded by a see-entry marker, the citation is resolved to the
matching dictionary entry ("Encyclopedia Talmudit, תרומה"). A marked citation that matches no entry is
returned as failed rather than being resolved against the rest of the library.
"""

import re
from collections import defaultdict

import structlog

from sefaria.model.linker.ref_part import RawRef
from sefaria.model.linker.ref_part_and_node_match import RefPartAndNodeMatch
from sefaria.model.text import Ref

logger = structlog.get_logger(__name__)

# "ע"ע", "וע"ע", "ע'", "וע'", "עי' ערך", "ערך" immediately before the citation
_HE_SEE_ENTRY_RE = re.compile(r"(?:^|[\s(\[>;,.:|])ו?(?:ע\"ע|ע'|עי' ערך|עיין ערך|ערך)\s*$")
_NIKUD_RE = re.compile(r"[֑-ׇ]")
_CURLY_RE = re.compile(r"\s*\{[^}]*\}")
_PARENS_RE = re.compile(r"\([^)]*\)?")
# trailing pointers inside the entry citation: "חזקה ציון 338", "הדחה, כרך ח עמ' רפט", "גט ציונים 8, 454"
_TAIL_RE = re.compile(r"(?:[,\s]+(?:ש?ב?ציונים?|כרך|עמ'|עמוד|הערה)(?:\s.*)?)$")
_LOOKBEHIND_CHARS = 20


def _normalize(s: str) -> str:
    s = _NIKUD_RE.sub("", s)
    s = s.replace("־", " ").replace("-", " ")
    s = re.sub(r"[\"'`.,;:]", "", s)
    return " ".join(s.split())


class _LexiconHeadwords:
    def __init__(self, lexicon_name: str):
        from sefaria.system.database import db

        self.map: dict[str, list[str]] = defaultdict(list)
        for entry in db.lexicon_entry.find({"parent_lexicon": lexicon_name}, {"headword": 1}):
            hw = entry["headword"]
            base = _CURLY_RE.sub("", hw)
            keys = {base, _PARENS_RE.sub("", base)}
            for alt in base.split(";"):
                keys |= {alt, _PARENS_RE.sub("", alt)}
            for key in keys:
                key = _normalize(key)
                if key and hw not in self.map[key]:
                    self.map[key].append(hw)

    def match(self, text: str) -> list[str]:
        """Longest word-prefix of `text` that is a headword"""
        text = _TAIL_RE.sub("", text)
        candidates = [text, _PARENS_RE.sub(" ", text)]
        for cand in candidates:
            words = _normalize(cand).split()
            for n in range(len(words), 0, -1):
                hws = self.map.get(" ".join(words[:n]))
                if hws:
                    return hws
        return []


class LexiconXrefResolver:
    def __init__(self, lang: str):
        self._lang = lang
        self._headwords_by_lexicon: dict[str, _LexiconHeadwords] = {}
        self._dict_node_by_index: dict[str, object] = {}

    def _get_dictionary_node(self, book_context_ref: Ref | None):
        if book_context_ref is None:
            return None
        index = book_context_ref.index
        if index.title not in self._dict_node_by_index:
            from sefaria.model.schema import DictionaryNode

            found = None
            try:
                for node in index.nodes.children if index.nodes.has_children() else [index.nodes]:
                    if isinstance(node, DictionaryNode):
                        found = node
                        break
            except Exception:
                logger.warning("lexicon xref: could not inspect schema", index=index.title)
            self._dict_node_by_index[index.title] = found
        return self._dict_node_by_index[index.title]

    def _get_headwords(self, lexicon_name: str) -> _LexiconHeadwords:
        if lexicon_name not in self._headwords_by_lexicon:
            self._headwords_by_lexicon[lexicon_name] = _LexiconHeadwords(lexicon_name)
        return self._headwords_by_lexicon[lexicon_name]

    @staticmethod
    def _is_marked(raw_ref: RawRef) -> bool:
        start, _ = raw_ref.span.range
        before = raw_ref.span.doc.text[max(0, start - _LOOKBEHIND_CHARS) : start]
        return bool(_HE_SEE_ENTRY_RE.search(before))

    def resolve(self, raw_ref: RawRef, book_context_ref: Ref | None):
        """
        @return: PossiblyAmbigResolvedRef if `raw_ref` is a see-entry cross reference in a dictionary, else None
        """
        if self._lang != "he":
            return None
        dict_node = self._get_dictionary_node(book_context_ref)
        if dict_node is None or not self._is_marked(raw_ref):
            return None
        return self._resolve(raw_ref, dict_node, book_context_ref)

    def _resolve(self, raw_ref: RawRef, dict_node, book_context_ref: Ref):
        from sefaria.model.linker.ref_resolver import AmbiguousResolvedRef, ResolvedRef

        headwords = self._get_headwords(dict_node.lexiconName).match(raw_ref.text)
        resolved_refs = []
        for hw in headwords:
            try:
                oref = Ref(f"{book_context_ref.index.title}, {hw}")
            except Exception:
                continue
            matches = [RefPartAndNodeMatch((part,), None, True) for part in raw_ref.raw_ref_parts]
            resolved_refs.append(ResolvedRef(raw_ref, matches, oref, context_ref=book_context_ref))
        if len(resolved_refs) == 0:
            return ResolvedRef(raw_ref, [], None, context_ref=book_context_ref)
        if len(resolved_refs) == 1:
            return resolved_refs[0]
        return AmbiguousResolvedRef(resolved_refs)
