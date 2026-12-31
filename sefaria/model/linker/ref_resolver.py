import re
from collections import defaultdict
from collections.abc import Callable, Iterable
from enum import Enum, IntEnum
from functools import reduce
from typing import Optional, Union

import structlog
from ne_span import NEDoc, NESpan

from sefaria.model import abstract as abst
from sefaria.model import schema, text
from sefaria.model.linker.abstract_resolved_entity import AbstractResolvedEntity
from sefaria.model.linker.context_mutation import ContextMutation, ContextMutationOp, ContextMutationSet
from sefaria.model.linker.match_template import LEAF_TRIE_ENTRY, MatchTemplateTrie, normalize_title_key
from sefaria.model.linker.ref_part import (
    ContextPart,
    RawRef,
    RawRefPart,
    RawRefPartPair,
    RefPartType,
    SectionContext,
    TermContext,
)
from sefaria.model.linker.ref_part_and_node_match import RefPartAndNodeMatch
from sefaria.model.linker.referenceable_book_node import (
    NamedReferenceableBookNode,
    NumberedReferenceableBookNode,
    ReferenceableBookNode,
)
from sefaria.model.linker.resolved_ref_refiner_factory import resolved_ref_refiner_factory
from sefaria.model.marked_up_text_chunk import MUTCSpanType
from sefaria.system.exceptions import InputError

logger = structlog.get_logger(__name__)


class ContextType(Enum):
    """
    Types of context which can be used to help resolve refs
    """

    CURRENT_BOOK = "CURRENT_BOOK"
    IBID = "IBID"


# maps ContextTypes that will always (I believe) map to certain RefPartTypes
# they don't necessarily need to map to any RefPart but if they do, they will match these types
CONTEXT_TO_REF_PART_TYPE = {ContextType.CURRENT_BOOK: {RefPartType.RELATIVE}, ContextType.IBID: {RefPartType.IBID}}


_WARNED_UNKNOWN_CONVENTIONS: set[str] = set()


class CitationConvention(str, Enum):  # noqa: UP042 -- keep str()/format() output stable
    """
    Opt-in citation conventions declared on a book's schema node via `ref_resolver_citation_conventions`.
    They apply when that book is passed as `book_context_ref`, i.e. while linking the text OF that book.
    """

    # bare "<tractate> <daf> <amud>" (e.g. "ב"מ ב א", "משנה ב"מ ב א") always means a Bavli daf.
    # Mishnah citations in such a book always carry explicit markers (פ"ב מ"א).
    DAF_AMUD_MEANS_BAVLI = "daf_amud_means_bavli"
    # when Tosefta (Vilna) and Tosefta (Lieberman) both match, prefer the Vilna edition
    PREFER_VILNA_TOSEFTA = "prefer_vilna_tosefta"


class ResolutionThoroughness(IntEnum):
    NORMAL = 1
    HIGH = 2


def _root_doc(span):
    """Walk up from a span through its parent spans to the NEDoc it ultimately belongs to."""
    doc = span.doc
    while hasattr(doc, "range"):
        doc = doc.doc
    return doc


class ResolvedRef(AbstractResolvedEntity, abst.Cloneable):
    """
    Partial or complete resolution of a RawRef
    """

    def __init__(
        self,
        _raw_entity: RawRef,
        ref_part_and_node_matches: list[RefPartAndNodeMatch],
        ref: text.Ref,
        context_ref: text.Ref = None,
        context_type: ContextType = None,
        context_parts: list[ContextPart] = None,
        _thoroughness=ResolutionThoroughness.NORMAL,
        _matched_dh_map=None,
        disqualification_reason: str = None,
        title_prefix_len: int = 0,
    ) -> None:
        """
        @param title_prefix_len: number of Hebrew prefix letters stripped from the citation's words to match its
        title, e.g. 1 for "ובשלח" read as ו + "בשלח". Pruning prefers the reading with the shortest prefix.
        """
        self._raw_entity = _raw_entity
        self.ref_part_and_node_matches = ref_part_and_node_matches
        self.ref = ref
        self.context_ref = context_ref
        self.context_type = context_type
        self.context_parts = context_parts[:] if context_parts else []
        self._thoroughness = _thoroughness
        self._matched_dh_map = _matched_dh_map or {}
        self.disqualification_reason = disqualification_reason
        self.title_prefix_len = title_prefix_len

    def complies_with_thoroughness_level(self):
        return self._thoroughness >= ResolutionThoroughness.HIGH or not self.ref.is_book_level()

    @property
    def resolved_parts(self) -> list[RawRefPart]:
        return [part for match in self.ref_part_and_node_matches for part in match.parts]

    @property
    def referenceable_book_nodes(self) -> list[ReferenceableBookNode]:
        return [match.node for match in self.ref_part_and_node_matches]

    @property
    def node(self):
        return self.ref_part_and_node_matches[-1].node if len(self.ref_part_and_node_matches) > 0 else None

    def set_last_node(self, node: ReferenceableBookNode) -> None:
        """
        Set the last node in referenceable_book_nodes to `node`
        :param node:
        :return:
        """
        if len(self.ref_part_and_node_matches) > 0:
            self.ref_part_and_node_matches[-1].set_node(node)
        else:
            raise InputError("Cannot set last node when there are no referenceable book nodes")

    @property
    def is_ambiguous(self) -> bool:
        return False

    @property
    def raw_entity(self) -> RawRef:
        return self._raw_entity

    def get_debug_spans(self) -> list[dict]:
        span = self._get_base_debug_span()
        span.update(
            {
                "type": MUTCSpanType.CITATION.value,
                "ref": self.ref.normal() if self.ref else None,
                "inputRefParts": [p.text for p in self.raw_entity.raw_ref_parts],
                "inputRefPartTypes": [p.type.name for p in self.raw_entity.raw_ref_parts],
                "inputRefPartClasses": [p.__class__.__name__ for p in self.raw_entity.raw_ref_parts],
                "refPartsToMatch": [p.text for p in self.raw_entity.parts_to_match],
                "contextRef": self.context_ref.normal() if self.context_ref else None,
                "contextType": self.context_type.name if self.context_type else None,
            }
        )
        if self.disqualification_reason:
            span["disqualificationReason"] = self.disqualification_reason
        if self.ref:
            span.update(
                {
                    "resolvedRefParts": [
                        p.term.slug if isinstance(p, TermContext) else p.text for p in self.resolved_parts
                    ],
                    "resolvedRefPartTypes": [p.type.name for p in self.resolved_parts],
                    "resolvedRefPartClasses": [p.__class__.__name__ for p in self.resolved_parts],
                }
            )
        if RefPartType.RANGE.name in span["inputRefPartTypes"]:
            range_part = next((p for p in self.raw_entity.parts_to_match if p.type == RefPartType.RANGE), None)
            span.update(
                {
                    "inputRangeSections": [p.text for p in range_part.sections],
                    "inputRangeToSections": [p.text for p in range_part.toSections],
                }
            )
        return [span]

    @property
    def pretty_span(self) -> NESpan:
        """
        Return span of underlying RawRef with modifications to make it nicer
        Currently
        - adds ending parentheses if just outside span
        - adds extra DH words that were matched but aren't in span
        @return:
        """
        new_raw_ref_span = self._get_pretty_dh_span(self.raw_entity.span)
        new_raw_ref_span = self._get_pretty_end_paren_span(new_raw_ref_span)
        return new_raw_ref_span

    @property
    def pretty_text(self) -> str:
        """
        Return text of underlying RawRef with modifications to make it nicer. See `pretty_span`.
        @return:
        """
        return self.pretty_span.text

    def _get_pretty_dh_span(self, curr_span: NESpan) -> NESpan:
        curr_start, curr_end = curr_span.range
        curr_root_text = _root_doc(curr_span).text
        for dh_span in self._matched_dh_map.values():
            if _root_doc(dh_span).text != curr_root_text:
                # The raw ref was remapped to another doc (e.g. from normalized text back to the original input)
                # but this DH span wasn't, so its offsets mean nothing in `curr_span.doc`. Using them could stretch
                # the span over unrelated text, e.g. from a footnote back into the main text.
                continue
            temp_start, temp_end = dh_span.get_range_relative_to_doc()
            if temp_start == temp_end:
                # No DH words were matched, so there is nothing to add.
                continue
            curr_start = temp_start if temp_start < curr_start else curr_start
            curr_end = temp_end if temp_end > curr_end else curr_end
        # DH words are whitespace-delimited, so the last one can carry the punctuation that follows the citation.
        _, raw_end = curr_span.range
        while curr_end > raw_end and curr_span.doc.text[curr_end - 1] in ",;.:([ ":
            curr_end -= 1

        # DH words are whitespace-delimited, so the last one can carry the punctuation that follows the citation.
        _, raw_end = curr_span.range
        while curr_end > raw_end and curr_span.doc.text[curr_end - 1] in ",;.:([ ":
            curr_end -= 1

        return curr_span.doc.subspan(slice(curr_start, curr_end))

    def remap_matched_dh_spans(
        self, old_doc_text: str, new_doc: NEDoc, convert: Callable[[list[list[int]]], list[tuple[int, int]]]
    ) -> None:
        """
        Move matched DH spans from the doc whose text is `old_doc_text` into `new_doc`, the same way the raw ref
        was moved, so `pretty_span` stays consistent. Spans already in another doc are left alone, so this is safe
        to call more than once on resolved refs that share a `_matched_dh_map`.
        @param old_doc_text: text of the doc the DH spans were matched in
        @param new_doc: doc the raw ref now points into
        @param convert: maps a list of [start, end] char ranges in the old doc to ranges in `new_doc`
        """
        items = [(part, span) for part, span in self._matched_dh_map.items() if _root_doc(span).text == old_doc_text]
        if not items:
            return
        new_ranges = convert([list(span.get_range_relative_to_doc()) for _, span in items])
        for (part, _), (new_start, new_end) in zip(items, new_ranges):
            self._matched_dh_map[part] = new_doc.subspan(slice(new_start, new_end))

    @staticmethod
    def _get_pretty_end_paren_span(curr_span: NESpan) -> NESpan:
        import re

        curr_start, curr_end = curr_span.range

        # Check for opening delimiters without closing ones
        has_open_paren = re.search(r"\([^)]+$", curr_span.text) is not None
        has_open_bracket = re.search(r"\[[^]]+$", curr_span.text) is not None

        if has_open_paren or has_open_bracket:
            # Stay within the document: an unclosed delimiter at the end of the text has nothing to extend over
            for temp_end in range(curr_end, min(curr_end + 5, len(curr_span.doc.text))):
                char = curr_span.doc.text[temp_end]
                if (has_open_paren and char == ")") or (has_open_bracket and char == "]"):
                    curr_end = temp_end + 1
                    break

        return curr_span.doc.subspan(slice(curr_start, curr_end))

    def _set_matched_dh(self, part: RawRefPart, potential_dh_token_idx: int):
        if part.potential_dh_continuation is None:
            return
        matched_dh_continuation = part.potential_dh_continuation.subspan_by_word_indices(
            slice(0, potential_dh_token_idx)
        )
        self._matched_dh_map[part] = matched_dh_continuation

    def merge_parts(self, other: "ResolvedRef") -> None:
        for part_match in other.ref_part_and_node_matches:
            if part_match in self.ref_part_and_node_matches:
                continue
            if any(part.is_context for part in part_match.parts):
                # prepend context parts, so they pass validation that context parts need to precede non-context parts
                self.ref_part_and_node_matches = [part_match] + self.ref_part_and_node_matches
            else:
                self.ref_part_and_node_matches += [part_match]
        if not self.ref:
            # self may reference an AltStructNode and therefore doesn't have a ref.
            # Use ref from other which is expected to be equivalent or more specific
            self.ref = other.ref

    def get_resolved_parts(self, include: Iterable[type] = None, exclude: Iterable[type] = None) -> list[RawRefPart]:
        """
        Returns list of resolved_parts according to criteria `include` and `exclude`
        If neither `include` nor `exclude` is passed, return all parts in `self.resolved_parts`
        :param include: if not None, only include parts that are an instance of at least one class specified in `include`
        :param exclude: if not None, exclude parts that are an instance of at least one class specified in `exclude`
        """
        parts = []
        for part in self.resolved_parts:
            if include is not None and not any(isinstance(part, typ) for typ in include):
                continue
            if exclude is not None and any(isinstance(part, typ) for typ in exclude):
                continue
            parts += [part]
        return parts

    def num_resolved(self, include: Iterable[type] = None, exclude: Iterable[type] = None) -> int:
        return len(self.get_resolved_parts(include, exclude))

    @staticmethod
    def count_by_part_type(parts) -> dict[RefPartType, int]:
        part_type_counts = defaultdict(int)
        for part in parts:
            if part.type == RefPartType.RANGE:
                # for the sake of counting equivalent parts, we can consider a ranged part to be numbered since they are interchangeable in a citation
                part_type_counts[RefPartType.NUMBERED] += 1
            else:
                part_type_counts[part.type] += 1
        return part_type_counts

    def get_node_children(self):
        return self.node.get_children(self.ref)

    def contains(self, other: "ResolvedRef") -> bool:
        """
        Does `self` contain `other`. If `self.ref` and `other.ref` aren't None, this is just ref comparison.
        Otherwise, see if the schema/altstruct node that back `self` contains `other`'s node.
        Note this function is a bit confusing. It works like this:
        - If `self.ref` and `other.ref` are None, we compare the nodes themselves to see if self is an ancestor of other
        - If `self.ref` is None and `other.ref` isn't, we check that `other.ref` is contained in at least one of `self`'s children (`self` may be an AltStructNode in which case it has no Ref)
        - If `self.ref` isn't None and `other_ref` is None, we check that `self.ref` contains all of `other`'s children (`other` may be an AltStructNode in which case it has no Ref)
        - If `self.ref` and `other.ref` are both defined, we can use Ref.contains()
        @param other:
        @return:
        """
        if not other.node or not self.node:
            return False
        if other.ref and self.ref:
            return self.ref.contains(other.ref)
        try:
            if other.ref is None:
                if self.ref is None:
                    return self.node.is_ancestor_of(other.node)
                # other is alt struct and self has a ref
                # check that every leaf node is contained by self's ref
                return all(self.ref.contains(leaf_ref) for leaf_ref in other.node.leaf_refs())
            # self is alt struct and other has a ref
            # check if any leaf node contains other's ref
            return any(leaf_ref.contains(other.ref) for leaf_ref in self.node.leaf_refs())
        except NotImplementedError:
            return False

    @property
    def order_key(self):
        """
        For sorting
        """
        explicit_matched = self.get_resolved_parts(exclude={ContextPart})
        num_context_parts_matched = 0
        # theory is more context is helpful specifically for DH matches because if DH still matches with more context,
        # it's more likely to be correct (as opposed to with numbered sections, it's relatively easy to add more context
        # and doesn't give more confidence that it's correct
        if next(iter(part for part in explicit_matched if part.type == RefPartType.DH), False):
            num_context_parts_matched = self.num_resolved(include={ContextPart})
        return len(explicit_matched), num_context_parts_matched

    @property
    def resolution_failed(self) -> bool:
        return self.ref is None and self.node is None


class AmbiguousResolvedRef(AbstractResolvedEntity):
    """
    Container for multiple ambiguous ResolvedRefs
    """

    def __init__(self, resolved_refs: list[ResolvedRef]):
        if len(resolved_refs) == 0:
            raise InputError("Length of `resolved_refs` must be at least 1")
        self.resolved_raw_refs = resolved_refs
        self._raw_entity = resolved_refs[
            0
        ].raw_entity  # assumption is all resolved_refs share same raw_ref. expose at top level

    @property
    def is_ambiguous(self) -> bool:
        return True

    @property
    def raw_entity(self) -> RawRef:
        return self._raw_entity

    def get_debug_spans(self) -> list[dict]:
        spans = []
        for raw_ref in self.resolved_raw_refs:
            spans += raw_ref.get_debug_spans()
        for span in spans:
            span["ambiguous"] = self.is_ambiguous
        return spans

    @property
    def pretty_text(self):
        # assumption is first resolved refs pretty_text is good enough
        return self.resolved_raw_refs[0].pretty_text

    @property
    def resolution_failed(self) -> bool:
        return False


PossiblyAmbigResolvedRef = Union[ResolvedRef, AmbiguousResolvedRef]


class TermMatcher:
    """
    Used to match raw ref parts to non-unique terms naively.
    Stores all existing terms for speed.
    Used in context matching.
    """

    def __init__(self, lang: str, nonunique_terms: schema.NonUniqueTermSet) -> None:
        self.lang = lang
        self._str2term_map = defaultdict(list)
        for term in nonunique_terms:
            for title in term.get_titles(lang):
                self._str2term_map[normalize_title_key(title)] += [term]

    def match_term(self, ref_part: RawRefPart) -> list[schema.NonUniqueTerm]:
        from sefaria.utils.hebrew import get_matches_with_prefixes

        if ref_part.type != RefPartType.NAMED:
            return []
        return get_matches_with_prefixes(
            ref_part.text,
            lang=self.lang,
            get_matches_func=lambda title: self._str2term_map.get(normalize_title_key(title), []),
        )

    def match_terms(self, ref_parts: list[RawRefPart]) -> list[schema.NonUniqueTerm]:
        matches = []
        for part in ref_parts:
            matches += self.match_term(part)
        matches = list({m.slug: m for m in matches}.values())  # unique
        return matches


class IbidHistory:
    def __init__(self, last_n_titles: int = 3, last_n_refs: int = 3):
        self.last_n_titles = last_n_titles
        self.last_n_refs = last_n_refs
        self._last_refs: list[text.Ref] = []
        self._last_titles: list[str] = []
        self._title_ref_map: dict[str, text.Ref] = {}

    def _get_last_refs(self) -> list[text.Ref]:
        return self._last_refs

    def _set_last_match(self, oref: text.Ref):
        self._last_refs += [oref]
        title = oref.index.title
        # keep titles in most-recently-used order so that last_n_titles evicts the least recently cited book
        if title in self._title_ref_map:
            self._last_titles.remove(title)
        self._last_titles += [title]
        self._title_ref_map[title] = oref

        # enforce last_n_titles
        if len(self._last_titles) > self.last_n_titles:
            oldest_title = self._last_titles.pop(0)
            del self._title_ref_map[oldest_title]

        # enforce last_n_refs
        if len(self._last_refs) > self.last_n_refs:
            self._last_refs.pop(0)

    last_refs = property(_get_last_refs, _set_last_match)

    def get_ref_by_title(self, title: str) -> text.Ref | None:
        return self._title_ref_map.get(title, None)

    def get_all_refs_by_recency(self) -> list[text.Ref]:
        """
        One ref per title, most recently cited title first
        """
        return [self._title_ref_map[title] for title in reversed(self._last_titles)]


class RefResolver:
    def __init__(self, lang: str, ref_part_title_trie: MatchTemplateTrie, term_matcher: TermMatcher) -> None:

        self._lang = lang
        self._ref_part_title_trie = ref_part_title_trie
        self._term_matcher = term_matcher
        self._ibid_history = IbidHistory()
        self._thoroughness = ResolutionThoroughness.NORMAL

    def reset_ibid_history(self):
        self._ibid_history = IbidHistory()

    def bulk_resolve(
        self,
        raw_refs: list[RawRef],
        book_context_ref: text.Ref | None = None,
        thoroughness=ResolutionThoroughness.NORMAL,
        reset_ibids=True,
    ) -> list[PossiblyAmbigResolvedRef]:
        """
        Main function for resolving refs in text. Given a list of RawRefs, returns ResolvedRefs for each
        @param raw_refs:
        @param book_context_ref:
        @param thoroughness: how thorough should the search be. More thorough == slower. Currently "normal" will avoid searching for DH matches at book level and avoid filtering empty refs
        @param reset_ibids: If true, reset ibid history before resolving
        @return:
        """
        self._thoroughness = thoroughness
        if reset_ibids:
            self.reset_ibid_history()
        for raw_ref in raw_refs:
            self._retype_mislabeled_relative_parts(raw_ref)
        split_raw_refs = reduce(lambda a, b: a + b, [self.split_non_cts_parts(raw_ref) for raw_ref in raw_refs], [])
        return [self._resolve_raw_ref_and_update_ibid_history(raw_ref, book_context_ref) for raw_ref in split_raw_refs]

    def _retype_mislabeled_relative_parts(self, raw_ref: RawRef) -> None:
        """
        The NER model sometimes labels a book title as RELATIVE (e.g. "ע\"ז" in "ע\"ז עה ב").
        A RELATIVE part is never matched against titles, so such citations always fail. If a RELATIVE part
        is a known term title, treat it as NAMED.
        """
        for part in raw_ref.raw_ref_parts:
            if part.type != RefPartType.RELATIVE:
                continue
            part.type = RefPartType.NAMED
            if not self._term_matcher.match_term(part):
                part.type = RefPartType.RELATIVE

    def _resolve_raw_ref_and_update_ibid_history(
        self, raw_ref: RawRef, book_context_ref: text.Ref
    ) -> PossiblyAmbigResolvedRef:
        resolved_ref = self.resolve_raw_ref(book_context_ref, raw_ref)
        if resolved_ref is None or resolved_ref.resolution_failed:
            truncated_raw_ref = self._truncate_trailing_conjunction_parts(raw_ref)
            if truncated_raw_ref is not None:
                truncated_resolved_ref = self.resolve_raw_ref(book_context_ref, truncated_raw_ref)
                if truncated_resolved_ref is not None and not truncated_resolved_ref.resolution_failed:
                    raw_ref, resolved_ref = truncated_raw_ref, truncated_resolved_ref
        self._update_ibid_history(raw_ref, resolved_ref)
        if resolved_ref is None:
            return ResolvedRef(raw_ref, [], None, context_ref=book_context_ref)
        return resolved_ref

    def _update_ibid_history(self, raw_ref: RawRef, resolved_ref: PossiblyAmbigResolvedRef | None):
        if resolved_ref is None:
            self.reset_ibid_history()
        elif resolved_ref.is_ambiguous:
            for rr in resolved_ref.resolved_raw_refs:
                if rr.ref is None:
                    continue
                self._ibid_history.last_refs = rr.ref
        elif resolved_ref.ref is None:
            # if ref is None, match is likely to AltStructNode
            # TODO this node still has useful info. Try to salvage it.
            pass
        else:
            self._ibid_history.last_refs = resolved_ref.ref

    def get_ref_part_title_trie(self) -> MatchTemplateTrie:
        return self._ref_part_title_trie

    def get_term_matcher(self) -> TermMatcher:
        return self._term_matcher

    def split_non_cts_parts(self, raw_ref: RawRef) -> list[RawRef]:
        """
        Split raw ref into multiple raw refs if it contains non-CTS parts
        :param raw_ref:
        :return:
        """
        if not any(part.type == RefPartType.NON_CTS for part in raw_ref.raw_ref_parts):
            return [raw_ref]
        split_raw_refs = []
        curr_parts = []
        curr_part_start = 0
        for ipart, part in enumerate(raw_ref.raw_ref_parts):
            if part.type != RefPartType.NON_CTS:
                curr_parts += [part]
            if part.type == RefPartType.NON_CTS or ipart == len(raw_ref.raw_ref_parts) - 1:
                if len(curr_parts) == 0:
                    continue
                curr_part_end = ipart  # exclude curr part which is NON_CTS
                if ipart == len(raw_ref.raw_ref_parts) - 1:
                    curr_part_end = ipart + 1  # include curr part
                try:
                    raw_ref_span = raw_ref.subspan(slice(curr_part_start, curr_part_end))
                    curr_parts = [p.realign_to_new_raw_ref(raw_ref.span, raw_ref_span) for p in curr_parts]
                    split_raw_refs += [RawRef(raw_ref_span, self._lang, curr_parts)]
                except AssertionError:
                    pass
                curr_parts = []
                curr_part_start = ipart + 1
        return split_raw_refs

    @staticmethod
    def _is_conjunction_numbered_part(part: RawRefPart, lang: str) -> bool:
        """
        Hebrew citations often list several sections joined by vav, e.g. 'פ"ח ה"ב וה"ד' or 'סי' לא ולב'.
        A canonical Hebrew numeral never starts with vav unless it is exactly 'ו' (6), so a NUMBERED part
        whose letters start with vav and have more than one letter is "and <section>".
        """
        if lang != "he" or part.type != RefPartType.NUMBERED:
            return False
        letters = "".join(c for c in part.text if "א" <= c <= "ת")
        return len(letters) >= 2 and letters[0] == "ו"

    def _truncate_trailing_conjunction_parts(self, raw_ref: RawRef) -> RawRef | None:
        """
        If `raw_ref` ends with one or more NUMBERED parts listing additional sections (e.g. 'רמב"ם שגגות פ"ח ה"ב וה"ד'),
        return a new RawRef without them (e.g. 'רמב"ם שגגות פ"ח ה"ב'). The full citation usually fails because no
        node is deep enough to absorb the extra sections; the truncated citation resolves to the first listed section.
        Returns None if there is nothing to truncate.
        """
        parts = raw_ref.raw_ref_parts
        first_conj = None
        for i in range(1, len(parts)):
            if self._is_conjunction_numbered_part(parts[i], self._lang) and parts[i - 1].type in {
                RefPartType.NUMBERED,
                RefPartType.RANGE,
            }:
                first_conj = i
                break
        if first_conj is None:
            return None
        if any(part.type != RefPartType.NUMBERED for part in parts[first_conj:]):
            return None
        kept_parts = parts[:first_conj]
        if not any(part.type in {RefPartType.NAMED, RefPartType.IBID} for part in kept_parts):
            return None
        try:
            new_span = raw_ref.subspan(slice(0, first_conj))
            new_parts = [p.realign_to_new_raw_ref(raw_ref.span, new_span) for p in kept_parts]
            return RawRef(new_span, self._lang, new_parts)
        except (AssertionError, AttributeError, IndexError):
            return None

    def set_thoroughness(self, thoroughness: ResolutionThoroughness) -> None:
        self._thoroughness = thoroughness

    def resolve_raw_ref(
        self, book_context_ref: text.Ref | None, raw_ref: RawRef, keep_disqualified: bool = False
    ) -> PossiblyAmbigResolvedRef:
        conventions = self._collect_citation_conventions(book_context_ref)
        context_mutations = self._collect_context_mutations(book_context_ref)
        if context_mutations:
            context_mutations.apply_to(raw_ref, self.get_term_matcher())
        else:
            raw_ref.parts_to_match = raw_ref.raw_ref_parts
        unrefined_matches = self.get_unrefined_ref_part_matches(book_context_ref, raw_ref)
        temp_resolved_list = self.refine_ref_part_matches(
            book_context_ref, unrefined_matches, keep_disqualified=keep_disqualified
        )
        if conventions and not keep_disqualified:
            temp_resolved_list = _apply_citation_conventions(conventions, raw_ref, temp_resolved_list)
        if len(temp_resolved_list) > 1:
            return AmbiguousResolvedRef(temp_resolved_list)
        if len(temp_resolved_list) == 0:
            return self.resolve_raw_ref_using_ref_instantiation(raw_ref)
        return temp_resolved_list[0]

    @staticmethod
    def resolve_raw_ref_using_ref_instantiation(raw_ref: RawRef) -> ResolvedRef | None:
        allowed_types = {RefPartType.NAMED, RefPartType.NUMBERED, RefPartType.RANGE, RefPartType.RANGE_SYMBOL}
        if any(part.type not in allowed_types for part in raw_ref.parts_to_match):
            return None
        try:
            ref = text.Ref(raw_ref.text)
            part_and_node_matches = [RefPartAndNodeMatch((part,), None, True) for part in raw_ref.parts_to_match]
            return ResolvedRef(raw_ref, part_and_node_matches, ref)
        except:
            return None

    def get_unrefined_ref_part_matches(self, book_context_ref: text.Ref | None, raw_ref: RawRef) -> list["ResolvedRef"]:
        context_free_matches = self._get_unrefined_ref_part_matches_recursive(raw_ref, ref_parts=raw_ref.parts_to_match)
        contexts = []
        if book_context_ref:
            contexts += [(book_context_ref, ContextType.CURRENT_BOOK)]
            contexts += [
                (text.Ref(base_text_title), ContextType.CURRENT_BOOK)
                for base_text_title in (getattr(book_context_ref.index, "base_text_titles", []))
            ]
        contexts += [(ibid_ref, ContextType.IBID) for ibid_ref in self._ibid_history.last_refs]
        matches = context_free_matches
        if len(matches) == 0:
            context_full_matches = []
            for context_ref, context_type in contexts:
                context_full_matches += self._get_unrefined_ref_part_matches_for_title_context(
                    context_ref, raw_ref, context_type
                )
            matches = context_full_matches + context_free_matches
        return matches

    def _get_unrefined_ref_part_matches_for_title_context(
        self, context_ref: text.Ref | None, raw_ref: RawRef, context_type: ContextType
    ) -> list[ResolvedRef]:
        matches = []
        if context_ref is None:
            return matches
        term_contexts = self._get_term_contexts(context_ref.index_node)
        if len(term_contexts) == 0:
            return matches
        temp_ref_parts = raw_ref.parts_to_match + term_contexts
        temp_matches = self._get_unrefined_ref_part_matches_recursive(raw_ref, ref_parts=temp_ref_parts)
        for match in temp_matches:
            if match.num_resolved(include={TermContext}) == 0:
                continue
            match.context_ref = context_ref
            match.context_type = context_type
            match.context_parts += term_contexts
            matches += [match]
        return matches

    def _get_ibid_ref_for_match(self, match: "ResolvedRef") -> text.Ref | None:
        """
        Return the ibid ref that can supply section context to `match`.
        First choice is the most recent ref to the same book. Otherwise, the most recent ref
        that shares a base text with `match`, e.g. "Beitzah 35a" for a match on "Rashi on Beitzah".
        """
        title = match.ref.index.title
        oref = self._ibid_history.get_ref_by_title(title)
        if oref is not None:
            return oref
        match_titles = {title} | set(getattr(match.ref.index, "base_text_titles", []) or [])
        for oref in self._ibid_history.get_all_refs_by_recency():
            context_titles = {oref.index.title} | set(getattr(oref.index, "base_text_titles", []) or [])
            if context_titles & match_titles:
                return oref
        return None

    @staticmethod
    def _collect_citation_conventions(book_context_ref: text.Ref | None) -> set[CitationConvention]:
        """
        Union of `ref_resolver_citation_conventions` declared on the book context node and its ancestors.
        Unknown values are ignored.
        """
        conventions = set()
        if book_context_ref is None:
            return conventions
        try:
            curr_node = book_context_ref.index_node
        except Exception:
            return conventions
        while curr_node is not None:
            for value in getattr(curr_node, "ref_resolver_citation_conventions", None) or []:
                try:
                    conventions.add(CitationConvention(value))
                except ValueError:
                    if value not in _WARNED_UNKNOWN_CONVENTIONS:
                        _WARNED_UNKNOWN_CONVENTIONS.add(value)
                        logger.warning("ref_resolver.unknown_citation_convention", value=value)
            curr_node = curr_node.parent
        return conventions

    def _collect_context_mutations(self, book_context_ref: text.Ref | None) -> ContextMutationSet | None:
        if book_context_ref is None:
            return None
        node = book_context_ref.index_node
        path_nodes = []
        curr_node = node
        while curr_node is not None:
            path_nodes.append(curr_node)
            curr_node = curr_node.parent
        mutation_set = ContextMutationSet()
        for path_node in reversed(path_nodes):
            raw_mutations = getattr(path_node, "ref_resolver_context_mutations", None)
            if not raw_mutations:
                continue
            parsed_mutations = self._parse_context_mutation_data(raw_mutations)
            if parsed_mutations:
                mutation_set.add_mutations(parsed_mutations)
        return mutation_set if len(mutation_set) > 0 else None

    @staticmethod
    def _parse_context_mutation_data(raw_mutations: Iterable[dict]) -> list[ContextMutation]:
        parsed: list[ContextMutation] = []
        for raw_mutation in raw_mutations:
            op = ContextMutationOp(raw_mutation["op"])
            parsed.append(ContextMutation(op, raw_mutation["input_terms"], raw_mutation["output_terms"]))
        return parsed

    def _get_unrefined_ref_part_matches_recursive(
        self,
        raw_ref: RawRef,
        title_trie: MatchTemplateTrie = None,
        ref_parts: list = None,
        prev_ref_parts: list = None,
        prev_prefix_len: int = 0,
    ) -> list[ResolvedRef]:
        """
        We are now considering all types for trie lookups (not just NAMED) since there seem to be no cases of false positives when we consider all part types
        In addition, sometimes the raw ref part type model misclassifies a part type and relaxing the type requirement here allows it to recover.
        The exception is we only will split NAMED parts since this causes some odd parts to split. e.g. משנה א can be considered part of the title of book when א is removed
        """
        title_trie = title_trie or self.get_ref_part_title_trie()
        prev_ref_parts = prev_ref_parts or []
        matches = []
        part_pairs = self._get_named_part_pairs(ref_parts)
        for part in ref_parts + part_pairs:
            # each prefix strip that reaches the trie is kept as its own reading; pruning picks the shortest one
            # that resolves (see ResolvedRefPruner.prefer_shortest_title_prefix)
            for temp_title_trie, partial_key_end, prefix_len in title_trie.get_continuations_by_prefix_len(
                part.key(), allow_partial=True
            ):
                matches += self._get_unrefined_ref_part_matches_for_continuation(
                    raw_ref,
                    part,
                    ref_parts,
                    prev_ref_parts,
                    temp_title_trie,
                    partial_key_end,
                    prev_prefix_len + prefix_len,
                )

        return ResolvedRefPruner.prune_unrefined_ref_part_matches(matches)

    def _get_unrefined_ref_part_matches_for_continuation(
        self,
        raw_ref: RawRef,
        part,
        ref_parts: list,
        prev_ref_parts: list,
        temp_title_trie: MatchTemplateTrie,
        partial_key_end: str | None,
        prefix_len: int,
    ) -> list[ResolvedRef]:
        """
        Matches for one reading of `part` in the title trie: titles that end at `temp_title_trie` plus longer titles
        that continue into the remaining parts. `prefix_len` counts prefix letters stripped so far in this title.
        """
        temp_raw_ref = raw_ref
        if partial_key_end is None:
            matched_part = part
        elif part.type == RefPartType.NAMED and not isinstance(part, RawRefPartPair):
            try:
                temp_raw_ref, apart, bpart = raw_ref.split_part(part, partial_key_end)
                matched_part = apart
            except InputError:
                matched_part = part  # fallback on original part
        else:
            return []
        matched_parts = list(matched_part.part_pair) if isinstance(matched_part, RawRefPartPair) else [matched_part]
        temp_prev_ref_parts = tuple(list(prev_ref_parts) + matched_parts)
        matches = []
        if LEAF_TRIE_ENTRY in temp_title_trie:
            for node in temp_title_trie[LEAF_TRIE_ENTRY]:
                try:
                    ref = node.ref()
                except InputError:
                    continue
                part_and_node_matches = [RefPartAndNodeMatch(temp_prev_ref_parts, node, True)]
                matches += [
                    ResolvedRef(
                        temp_raw_ref,
                        part_and_node_matches,
                        ref,
                        _thoroughness=self._thoroughness,
                        title_prefix_len=prefix_len,
                    )
                ]
        used_parts = set(part.part_pair) if isinstance(part, RawRefPartPair) else {part}
        temp_ref_parts = [temp_part for temp_part in ref_parts if temp_part not in used_parts]
        matches += self._get_unrefined_ref_part_matches_recursive(
            temp_raw_ref,
            temp_title_trie,
            ref_parts=temp_ref_parts,
            prev_ref_parts=temp_prev_ref_parts,
            prev_prefix_len=prefix_len,
        )
        return matches

    def refine_ref_part_matches(
        self, book_context_ref: text.Ref | None, matches: list[ResolvedRef], keep_disqualified: bool = False
    ) -> list[ResolvedRef]:
        temp_matches = []
        refs_matched = {match.ref.normal() for match in matches if match.ref is not None}
        for unrefined_match in matches:
            unused_parts = list(set(unrefined_match.raw_entity.parts_to_match) - set(unrefined_match.resolved_parts))
            context_free_matches = self._get_refined_ref_part_matches_recursive(unrefined_match, unused_parts)

            if unrefined_match.ref is None:
                # Non-referenceable intermediate node (e.g. an AltStructNode matched by a lone
                # term like זח"ב). It can't be a final ref or anchor context; it's only useful as
                # a stepping stone into its children, which the recursion above already refined.
                temp_matches += [match for match in context_free_matches if match.ref is not None]
                continue

            # context
            # if unrefined_match already used context, make sure it continues to use it
            # otherwise, consider other possible context
            context_ref_list = (
                [book_context_ref, self._get_ibid_ref_for_match(unrefined_match)]
                if unrefined_match.context_ref is None
                else [unrefined_match.context_ref]
            )
            context_type_list = (
                [ContextType.CURRENT_BOOK, ContextType.IBID]
                if unrefined_match.context_ref is None
                else [unrefined_match.context_type]
            )
            context_full_matches = []
            for context_ref, context_type in zip(context_ref_list, context_type_list):
                context_full_matches += self._get_refined_ref_part_matches_for_section_context(
                    context_ref, context_type, unrefined_match, unused_parts
                )

            # combine
            if len(context_full_matches) > 0:
                # assumption is we don't want refs that used context at book level, then didn't get refined more when considering context free
                # BUT did get refined more when considering context
                context_free_matches = list(
                    filter(
                        lambda x: not (x.num_resolved(include={ContextPart}) > 0 and x.ref.normal() in refs_matched),
                        context_free_matches,
                    )
                )
            temp_matches += context_free_matches + context_full_matches
        if keep_disqualified:
            return ResolvedRefPruner.prune_refined_ref_part_matches_for_debug(self._thoroughness, temp_matches)
        return ResolvedRefPruner.prune_refined_ref_part_matches(self._thoroughness, temp_matches, book_context_ref)

    @staticmethod
    def _get_section_contexts(
        context_ref: text.Ref, match_index: text.Index, common_index: text.Index
    ) -> list[SectionContext]:
        """
        Currently doesn't work if any of the indexes are complex texts
        Returns list section contexts extracted from `context_node`
        :param context_ref: context ref where we are searching
        :param match_index: Index of current match we are trying to refine
        :param common_index: Index
        """

        def get_section_set(index: text.Index) -> set[tuple[str, str, bool]]:
            root_node = index.nodes.get_default_child() or index.nodes
            try:
                referenceable_sections = getattr(
                    root_node, "referenceableSections", [True] * len(root_node.addressTypes)
                )
                return set(zip(root_node.addressTypes, root_node.sectionNames, referenceable_sections))
            except AttributeError:
                # complex text
                return set()

        context_node = context_ref.index_node
        if not hasattr(context_node, "addressTypes"):
            # complex text
            return []
        referenceable_sections = getattr(context_node, "referenceableSections", [True] * len(context_node.addressTypes))
        context_sec_list = list(zip(context_node.addressTypes, context_node.sectionNames, referenceable_sections))
        match_sec_set = get_section_set(match_index)
        common_sec_set = get_section_set(common_index) & match_sec_set & set(context_sec_list)
        if len(common_sec_set) == 0:
            return []
        sec_contexts = []
        for isec, sec_tuple in enumerate(context_sec_list):
            if sec_tuple in common_sec_set and isec < len(context_ref.sections):
                addr_type_str, sec_name, referenceable = sec_tuple
                if not referenceable:
                    continue
                addr_type = schema.AddressType.to_class_by_address_type(addr_type_str)
                to_address = None
                if hasattr(addr_type, "sections_lack_amud") and addr_type.sections_lack_amud(
                    context_ref.sections[isec], context_ref.toSections[isec]
                ):
                    to_address = context_ref.toSections[isec]
                sec_contexts += [SectionContext(addr_type, sec_name, context_ref.sections[isec], to_address)]
        return sec_contexts

    @staticmethod
    def _get_all_term_contexts(node: schema.SchemaNode, include_root=False) -> list[TermContext]:
        """
        Return all TermContexts extracted from `node` and all parent nodes until root
        @param node:
        @return:
        """
        term_contexts = []
        curr_node = node
        while curr_node is not None and (include_root or not curr_node.is_root()):
            term_contexts += RefResolver._get_node_term_contexts(curr_node)
            curr_node = curr_node.parent
        return term_contexts

    @staticmethod
    def _get_node_term_contexts(node: schema.SchemaNode) -> list[TermContext]:
        """
        Return the TermContexts contributed by `node`'s own (shortest) match template, without
        looking at ancestors.
        """
        match_templates = list(node.get_match_templates())
        if len(match_templates) == 0:
            return []
        # not clear which match_template to choose. shortest has advantage of adding minimum context to search
        shortest_template = min(match_templates, key=lambda x: len(list(x.terms)))
        return [TermContext(term) for term in shortest_template.terms]

    @staticmethod
    def _get_term_contexts(node: schema.SchemaNode) -> list[TermContext]:
        term_contexts = []
        recursion_depth = 0
        while True:
            term_contexts.extend(RefResolver._get_node_term_contexts(node))
            if node.parent is None:
                break
            node = node.parent
            recursion_depth += 1
            if recursion_depth > 10:
                # in case of infinite loop
                break
        return term_contexts

    def _get_refined_ref_part_matches_for_section_context(
        self,
        context_ref: text.Ref | None,
        context_type: ContextType,
        ref_part_match: ResolvedRef,
        ref_parts: list[RawRefPart],
    ) -> list[ResolvedRef]:
        """
        Tries to infer sections from context ref and uses them to refine `ref_part_match`
        """
        if context_ref is None:
            return []
        context_titles = set(getattr(context_ref.index, "base_text_titles", [])) | {context_ref.index.title}
        match_titles = set(getattr(ref_part_match.ref.index, "base_text_titles", [])) | {ref_part_match.ref.index.title}
        matches = []
        for common_base_text in context_titles & match_titles:
            common_index = text.library.get_index(common_base_text)
            sec_contexts = RefResolver._get_section_contexts(context_ref, ref_part_match.ref.index, common_index)
            term_contexts = RefResolver._get_all_term_contexts(context_ref.index_node, include_root=False)
            context_to_consider = sec_contexts + term_contexts
            temp_matches = self._get_refined_ref_part_matches_recursive(ref_part_match, ref_parts + context_to_consider)

            # remove matches which don't use context
            temp_matches = list(
                filter(
                    lambda x: len(set(x.get_resolved_parts(include={ContextPart})) & set(context_to_consider)) > 0,
                    temp_matches,
                )
            )
            for match in temp_matches:
                match.context_ref = context_ref
                match.context_type = context_type
                match.context_parts += sec_contexts + term_contexts

            matches += temp_matches
        return matches

    @staticmethod
    def _get_named_part_pairs(ref_parts: [RawRefPart]) -> [RawRefPartPair]:
        """
        Look for pairs of ref parts that are consecutive named parts
        The ref part ML model sometimes breaks up named parts too much and then the individual parts don't match the corresponding match templates
        This function merges consecutive named parts to mitigate this issue
        @param ref_parts:
        @return:
        """
        named_parts = [part for part in ref_parts if part.type == RefPartType.NAMED and not part.is_context]
        named_parts.sort(key=lambda part: part.char_indices[0])
        named_part_pairs = []
        for i, part in enumerate(named_parts[:-1]):
            next_part = named_parts[i + 1]
            # check that next_part is consecutive to part
            if (
                0 < (next_part.char_indices[0] - part.char_indices[1]) <= 2
            ):  # allow for space or punctuation between named parts
                named_part_pairs += [RawRefPartPair(part, next_part)]
        return named_part_pairs

    def _get_refined_ref_part_matches_recursive(
        self, match: ResolvedRef, ref_parts: list[RawRefPart]
    ) -> list[ResolvedRef]:
        fully_refined = []
        for temp_match in self._get_refined_matches_for_numbered_parts_in_matched_range(match, ref_parts):
            temp_ref_parts = list(set(ref_parts) - set(temp_match.resolved_parts))
            fully_refined += self._get_refined_ref_part_matches_recursive(temp_match, temp_ref_parts)

        children = match.get_node_children()
        part_pairs = self._get_named_part_pairs(ref_parts)
        for part in ref_parts + part_pairs:
            for child in children:
                resolved_ref_refiner = resolved_ref_refiner_factory.create(part, child, match)
                temp_matches = resolved_ref_refiner.refine(self._lang)
                for temp_match in temp_matches:
                    temp_ref_parts = list(set(ref_parts) - set(temp_match.resolved_parts))
                    fully_refined += self._get_refined_ref_part_matches_recursive(temp_match, temp_ref_parts)
        if len(fully_refined) == 0:
            # original match is better than no matches
            return [match]
        return fully_refined

    def _get_refined_matches_for_numbered_parts_in_matched_range(
        self, match: ResolvedRef, ref_parts: list[RawRefPart]
    ) -> list[ResolvedRef]:
        """
        If a named part matched an alt-structure range, allow explicit numbered
        parts to refine within that range. This lets refs like "Tosafot, Perek
        Haya Koreh, 13b, DH ..." use both the perek title and daf/amud.
        """
        if match.ref is None or not match.ref.is_range():
            return []
        input_parts = set(match.raw_entity.parts_to_match)
        numbered_parts = [
            part
            for part in ref_parts
            if part.type == RefPartType.NUMBERED and part in input_parts and not part.is_context
        ]
        if len(numbered_parts) == 0:
            return []
        if not any(part.type == RefPartType.DH and part in input_parts and not part.is_context for part in ref_parts):
            return []

        containing_node = self._get_containing_named_node(match.ref)
        node_seed = RefPartAndNodeMatch((), containing_node, True)
        node_match = match.clone(
            ref_part_and_node_matches=match.ref_part_and_node_matches + [node_seed],
            ref=containing_node.ref(),
        )
        refined_matches = self._get_refined_ref_part_matches_recursive(node_match, numbered_parts)
        return [
            refined_match.clone(
                ref_part_and_node_matches=[
                    part_match for part_match in refined_match.ref_part_and_node_matches if part_match is not node_seed
                ]
            )
            for refined_match in refined_matches
            if refined_match.ref is not None
            and not refined_match.ref.is_range()
            and match.ref.contains(refined_match.ref)
            and any(part in refined_match.resolved_parts for part in numbered_parts)
        ]

    @staticmethod
    def _get_containing_named_node(ref: text.Ref) -> NamedReferenceableBookNode:
        """
        Return the named node whose children should be traversed to re-match
        numbered parts inside `ref`'s range.
        """
        containing_titled_node = ref.index if ref.index_node.parent is None else ref.index_node.parent
        return NamedReferenceableBookNode(containing_titled_node)


class ResolvedRefPruner:
    def __init__(self):
        pass

    @staticmethod
    def prune_unrefined_ref_part_matches(ref_part_matches: list[ResolvedRef]) -> list[ResolvedRef]:
        index_match_map = defaultdict(list)
        for match in ref_part_matches:
            key = match.node.unique_key()
            index_match_map[key] += [match]
        pruned_matches = []
        for match_list in index_match_map.values():
            pruned_matches += ResolvedRefPruner.remove_subset_sets(
                match_list, key=lambda match: set(part.char_indices for part in match.get_resolved_parts())
            )
        return pruned_matches

    @staticmethod
    def remove_subset_sets(items, key=None):
        if key:
            sets_to_filter = [key(x) for x in items]
        else:
            sets_to_filter = items
        items, sets_to_filter = zip(*sorted((zip(items, sets_to_filter)), key=lambda x: len(x[1]), reverse=True))
        result = []
        for i in range(len(sets_to_filter)):
            for j in range(i):
                if sets_to_filter[i].issubset(sets_to_filter[j]):
                    # Break the loop as the sublist is a subset of a previous sublist
                    break
            else:
                # If the sublist is not a subset of any previous sublist, add it to the result
                result.append(items[i])
        return result

    @staticmethod
    def do_explicit_sections_match_before_context_sections(match: ResolvedRef) -> bool:
        """
        similar to context_parts_before_or_between_explicit_parts() but this focuses on numbered parts
        This test is still needed since context_parts_before_or_between_explicit_parts() will ignore citations with "Ibid" in them.

        Context sections should always appear after explicit sections.
        E.g.
            Context Ref: Exodus 1:7
            Input: Ibid 12
            Don't consider: Exodus 12:7. This makes no sense.
        :param match:
        :return:
        """
        first_explicit_section = None
        for part in match.get_resolved_parts():
            if not first_explicit_section and part.type == RefPartType.NUMBERED and not part.is_context:
                first_explicit_section = part
            elif first_explicit_section and part.is_context:
                return True
        return False

    @staticmethod
    def _has_explicit_ibid_in_input_parts(match: ResolvedRef) -> bool:
        return RefPartType.IBID in {part.type for part in match.raw_entity.parts_to_match}

    @staticmethod
    def context_parts_before_or_between_explicit_parts(match: ResolvedRef) -> bool:
        """
        similar to do_explicit_sections_match_before_context_sections() but focused on all part types.
        Context parts should always be matched before explicit parts
        OR they should be in between explicit parts
        They should never be only after explicit parts UNLESS there's an explicit ibid in the original citation. This indicates the citation should be using context and then this rule doesn't apply
        :param match:
        :return:
        """
        if ResolvedRefPruner._has_explicit_ibid_in_input_parts(match):
            # skip this rule
            return True
        explicit_part_after_context = None
        check_explicit_part_after_context = False
        for part in match.get_resolved_parts():
            if part.is_context:
                check_explicit_part_after_context = True
            elif check_explicit_part_after_context:
                explicit_part_after_context = part
        if check_explicit_part_after_context and not explicit_part_after_context:
            return False
        return True

    @staticmethod
    def matched_all_explicit_sections(match: ResolvedRef, ignore_types: Iterable[RefPartType] = ()) -> bool:
        resolved_explicit = set(match.get_resolved_parts(exclude={ContextPart}))
        to_match_explicit = {
            part for part in match.raw_entity.parts_to_match if not part.is_context and part.type not in ignore_types
        }

        if match.context_type in CONTEXT_TO_REF_PART_TYPE:
            # remove an equivalent number of context parts that were resolved from to_match_explicit to approximate
            # comparison. this is a bit hacky but seems to work for all known cases so far.
            num_parts_to_remove = match.num_resolved(include={ContextPart})
            for _ in range(num_parts_to_remove):
                part = next(
                    (p for p in to_match_explicit if p.type in CONTEXT_TO_REF_PART_TYPE[match.context_type]), None
                )
                if part is None:
                    break  # no more
                to_match_explicit.remove(part)
        elif RefPartType.RELATIVE in {part.type for part in to_match_explicit}:
            # A RELATIVE part (e.g. "לקמן"/"להלן") only signals that context *may* help disambiguate; it doesn't
            # correspond to a resolvable section itself. When a match doesn't use context at all -- e.g. the book
            # and all sections were stated explicitly -- the marker is redundant and shouldn't block the match
            # from counting as complete .
            to_match_explicit = {part for part in to_match_explicit if part.type != RefPartType.RELATIVE}
        return resolved_explicit == to_match_explicit

    @staticmethod
    def is_single_part_that_cant_match_out_of_order(match: ResolvedRef) -> bool:
        """
        Reject matches that only matched a single part and that part can't match out of order (most commonly, a gematria by itself).
        These are almost always false positives
        E.g. Input: "ב", Context: "Genesis", Match: "Genesis 2"

        Examples that should be allowed:
        - Ibid 2
        - v. 2
        - 2a
        """
        # check parts_to_match and not resolved_parts since ibid parts aren't included in resolved_parts and if there's an ibid part it makes the citation valid
        if len(match.raw_entity.parts_to_match) != 1:
            return False
        part = match.raw_entity.parts_to_match[0]
        # find the corresponding part match
        for part_match in match.ref_part_and_node_matches:
            if part in part_match.parts:
                return not part_match.can_match_out_of_order
        return False

    @staticmethod
    def non_named_part_matched_node_with_other_part_out_of_order(match: ResolvedRef) -> bool:
        """
        Returns True if an order-enforced part within a multi-part RefPartsAndNodeMatch has appears in a different order in the input than in the match.

        Order is enforced for a part unless it is NAMED (or context) AND has more than 2 alphanumeric
        characters. NAMED/context parts with 2 or fewer word chars are treated as ambiguous and
        also have their order enforced.

        For each such part, checks that the adjacent parts in the match (prev/next) also
        appear before/after it in the original input. Returns True on the first violation found.
        """
        parts_to_match = match.raw_entity.parts_to_match
        for part_match in match.ref_part_and_node_matches:
            if len(part_match.parts) <= 1:
                continue
            for ipart, part in enumerate(part_match.parts):
                # heuristic: if part has 2 or fewer chars it should be considered more ambiguous and order should be enforced
                num_word_chars = sum(c.isalnum() for c in part.text)
                if num_word_chars > 2 and (part.type == RefPartType.NAMED or part.is_context):
                    continue
                try:
                    input_index = parts_to_match.index(part)
                except ValueError:
                    continue
                prev_in_match = part_match.parts[ipart - 1] if ipart > 0 else None
                next_in_match = part_match.parts[ipart + 1] if ipart + 1 < len(part_match.parts) else None
                if prev_in_match in parts_to_match and parts_to_match.index(prev_in_match) >= input_index:
                    return True
                if next_in_match in parts_to_match and parts_to_match.index(next_in_match) <= input_index:
                    return True
        return False

    @staticmethod
    def is_match_correct(match: ResolvedRef) -> bool:
        return ResolvedRefPruner.get_disqualification_reason(match) is None

    @staticmethod
    def get_disqualification_reason(match: ResolvedRef) -> str | None:
        # make sure no explicit sections matched before context sections
        if not ResolvedRefPruner.context_parts_before_or_between_explicit_parts(match):
            return "Context parts appeared after explicit parts without an explicit ibid marker."
        if ResolvedRefPruner.do_explicit_sections_match_before_context_sections(match):
            return "Explicit section parts matched before context section parts."
        if not ResolvedRefPruner.matched_all_explicit_sections(match):
            resolved_explicit = set(match.get_resolved_parts(exclude={ContextPart}))
            missed = [
                part.text
                for part in match.raw_entity.parts_to_match
                if not part.is_context and part not in resolved_explicit
            ]
            missed_str = ", ".join(missed) if missed else "unknown"
            return f"Did not match all explicit sections. Missed ref parts: {missed_str}."
        if ResolvedRefPruner.is_single_part_that_cant_match_out_of_order(match):
            return "Only one non-out-of-order part matched, which is treated as too ambiguous."
        if ResolvedRefPruner.non_named_part_matched_node_with_other_part_out_of_order(match):
            return "A non-title ref part matched a node out of the input order."
        return None

    @staticmethod
    def annotate_disqualified_matches(resolved_refs: list[ResolvedRef]) -> list[ResolvedRef]:
        for resolved_ref in resolved_refs:
            resolved_ref.disqualification_reason = ResolvedRefPruner.get_disqualification_reason(resolved_ref)
        return resolved_refs

    @staticmethod
    def remove_superfluous_matches(
        thoroughness: ResolutionThoroughness, resolved_refs: list[ResolvedRef]
    ) -> list[ResolvedRef]:
        # make matches with refs that are essentially equivalent (i.e. refs cover same span) actually equivalent
        resolved_refs.sort(key=lambda x: x.ref.order_id() if x.ref else "ZZZ")
        for i, r in enumerate(resolved_refs[:-1]):
            next_r = resolved_refs[i + 1]
            if r.contains(next_r) and next_r.contains(r):
                next_r.ref = r.ref

        # make unique
        resolved_refs = list({r.ref: r for r in resolved_refs}.values())
        if thoroughness >= ResolutionThoroughness.HIGH or len(resolved_refs) > 1:
            # remove matches that have empty refs
            resolved_refs = list(filter(lambda x: x.ref and not x.ref.is_empty(), resolved_refs))
        return resolved_refs

    @staticmethod
    def remove_incorrect_matches(resolved_refs: list[ResolvedRef]) -> list[ResolvedRef]:
        ResolvedRefPruner.annotate_disqualified_matches(resolved_refs)
        temp_resolved_refs = list(filter(ResolvedRefPruner.is_match_correct, resolved_refs))
        if len(temp_resolved_refs) == 0:
            orig_resolved_refs = list(resolved_refs)
            temp_resolved_refs = ResolvedRefPruner._merge_subset_matches(resolved_refs)
            ResolvedRefPruner.annotate_disqualified_matches(temp_resolved_refs)
            temp_resolved_refs = list(filter(ResolvedRefPruner.is_match_correct, temp_resolved_refs))
            if len(temp_resolved_refs) == 0:
                temp_resolved_refs = ResolvedRefPruner._get_unmatched_dh_fallback_matches(orig_resolved_refs)
        return temp_resolved_refs

    @staticmethod
    def _get_unmatched_dh_fallback_matches(resolved_refs: list[ResolvedRef]) -> list[ResolvedRef]:
        """
        A citation like "Tosafot Yevamot 25b s.v. X" is pinned to a section (the daf) by its numbered parts; the
        dibur hamatchil only narrows it further. When the DH can't be found in our text (different printing,
        abbreviated DH, DH of a comment we split differently, etc.) every candidate is disqualified for missing an
        explicit part and the whole citation fails. Fall back to the section-level match in that case.
        Only accept matches where
        - every missed explicit part is a DH part that comes after all resolved explicit parts
        - at least one NUMBERED part was resolved (so we never fall back to a book-level ref)
        - the matched book is a commentary. A DH on a base text (e.g. "...; and Bava Metzia 13b s.v. X" continuing a list
          of Tosafot citations) means the citation really refers to an unnamed commentary, so linking the base text would
          be wrong.
        - all the other correctness checks pass
        """
        fallbacks = []
        for match in resolved_refs:
            if match.ref is None or match.ref.is_book_level():
                continue
            if (getattr(match.ref.index, "dependence", None) or "").lower() != "commentary":
                continue
            if ResolvedRefPruner.matched_all_explicit_sections(match):
                continue
            if not ResolvedRefPruner.matched_all_explicit_sections(match, ignore_types={RefPartType.DH}):
                continue
            parts_to_match = match.raw_entity.parts_to_match
            resolved_explicit = set(match.get_resolved_parts(exclude={ContextPart}))
            if not any(part.type == RefPartType.NUMBERED for part in match.get_resolved_parts()):
                continue
            missed_dh_indexes = [
                i
                for i, part in enumerate(parts_to_match)
                if not part.is_context and part.type == RefPartType.DH and part not in resolved_explicit
            ]
            resolved_indexes = [i for i, part in enumerate(parts_to_match) if part in resolved_explicit]
            if not missed_dh_indexes or (resolved_indexes and min(missed_dh_indexes) < max(resolved_indexes)):
                continue
            if not ResolvedRefPruner.context_parts_before_or_between_explicit_parts(match):
                continue
            if ResolvedRefPruner.do_explicit_sections_match_before_context_sections(match):
                continue
            if ResolvedRefPruner.is_single_part_that_cant_match_out_of_order(match):
                continue
            if ResolvedRefPruner.non_named_part_matched_node_with_other_part_out_of_order(match):
                continue
            match.disqualification_reason = None
            fallbacks.append(match)
        return fallbacks

    @staticmethod
    def _get_index_title_context(index: text.Index) -> set[str]:
        return {index.title} | set(getattr(index, "base_text_titles", []))

    @staticmethod
    def _has_relative_part(match: ResolvedRef) -> bool:
        return any(part.type == RefPartType.RELATIVE for part in match.raw_entity.parts_to_match)

    @staticmethod
    def _matches_current_book_context(match: ResolvedRef, book_context_ref: text.Ref | None) -> bool:
        if not match.ref or not book_context_ref:
            return False
        context_titles = ResolvedRefPruner._get_index_title_context(book_context_ref.index)
        match_titles = ResolvedRefPruner._get_index_title_context(match.ref.index)
        return len(context_titles & match_titles) > 0

    @staticmethod
    def prune_relative_ref_matches(
        resolved_refs: list[ResolvedRef], book_context_ref: text.Ref | None
    ) -> list[ResolvedRef]:
        if not book_context_ref or not any(ResolvedRefPruner._has_relative_part(match) for match in resolved_refs):
            return resolved_refs
        temp_resolved_refs = [
            match
            for match in resolved_refs
            if not ResolvedRefPruner._has_relative_part(match)
            or ResolvedRefPruner._matches_current_book_context(match, book_context_ref)
        ]
        return temp_resolved_refs if len(temp_resolved_refs) > 0 else resolved_refs

    @staticmethod
    def get_context_free_matches(resolved_refs: list[ResolvedRef]) -> list[ResolvedRef]:
        def match_is_context_free(match: ResolvedRef) -> bool:
            if match.context_ref is not None:
                return False
            # See matched_all_explicit_sections: a RELATIVE part is just a signal, not a resolvable section, so
            # it shouldn't be required for a match to count as "using all input parts".
            required_parts = {part for part in match.raw_entity.parts_to_match if part.type != RefPartType.RELATIVE}
            return set(match.get_resolved_parts()) == required_parts

        return list(filter(match_is_context_free, resolved_refs))

    @staticmethod
    def get_top_matches_by_order_key(resolved_refs: list[ResolvedRef]) -> list[ResolvedRef]:
        resolved_refs.sort(key=lambda x: x.order_key, reverse=True)
        top_order_key = resolved_refs[0].order_key
        top_resolved_refs = []
        for resolved_ref in resolved_refs:
            if resolved_ref.order_key != top_order_key:
                break
            top_resolved_refs += [resolved_ref]
        return top_resolved_refs

    @staticmethod
    def prune_refined_ref_part_matches(
        thoroughness, resolved_refs: list[ResolvedRef], book_context_ref: text.Ref | None = None
    ) -> list[ResolvedRef]:
        """
        Applies some heuristics to remove false positives
        """
        resolved_refs = ResolvedRefPruner.remove_incorrect_matches(resolved_refs)
        if len(resolved_refs) == 0:
            return resolved_refs
        resolved_refs = ResolvedRefPruner.prune_relative_ref_matches(resolved_refs, book_context_ref)

        # if any context-free match uses all input parts, dont need to try context
        context_free_matches = ResolvedRefPruner.get_context_free_matches(resolved_refs)
        if len(context_free_matches) > 0:
            resolved_refs = context_free_matches

        resolved_refs = ResolvedRefPruner.get_top_matches_by_order_key(resolved_refs)
        resolved_refs = ResolvedRefPruner.prefer_other_books_over_citing_book(resolved_refs, book_context_ref)
        resolved_refs = ResolvedRefPruner.prefer_shortest_title_prefix(resolved_refs)
        resolved_refs = ResolvedRefPruner.remove_superfluous_matches(thoroughness, resolved_refs)

        return resolved_refs

    @staticmethod
    def prefer_other_books_over_citing_book(
        resolved_refs: list[ResolvedRef], book_context_ref: text.Ref | None
    ) -> list[ResolvedRef]:
        """
        A commentary laid out like its base text (e.g. a Mishneh Torah commentary) can match a labelled section
        citation such as "בפ"ג" both in the base text and in itself, now that labels parse on Integer levels
        (`NumberedReferenceableBookNode._parsing_address_class`, `HE_SECTION_NAME_LABELS`). Without a relative
        word (לעיל, לקמן) the author means another book, so drop the citing book's own matches that only those
        labels made possible, when another book also matches. Self-matches that parsed before are kept, so
        e.g. "סימן תצ"ג" in Mishnah Berurah stays ambiguous between Mishnah Berurah and Shulchan Arukh.
        """
        if not book_context_ref or any(ResolvedRefPruner._has_relative_part(match) for match in resolved_refs):
            return resolved_refs
        citing_title = book_context_ref.index.title
        dropped = [
            match
            for match in resolved_refs
            if match.ref
            and match.ref.index.title == citing_title
            and ResolvedRefPruner._needs_new_section_labels(match)
        ]
        if not dropped or len(dropped) == len(resolved_refs):
            return resolved_refs
        dropped_ids = {id(match) for match in dropped}
        return [match for match in resolved_refs if id(match) not in dropped_ids]

    @staticmethod
    def _needs_new_section_labels(match: ResolvedRef) -> bool:
        lang = match.raw_entity.lang
        for part_and_node in match.ref_part_and_node_matches:
            if not isinstance(part_and_node.node, NumberedReferenceableBookNode):
                continue
            for part in part_and_node.parts:
                if isinstance(part, ContextPart) or part.type != RefPartType.NUMBERED:
                    continue
                if not part_and_node.node.parses_without_new_section_labels(lang, part.text):
                    return True
        return False

    @staticmethod
    def prefer_shortest_title_prefix(resolved_refs: list[ResolvedRef]) -> list[ResolvedRef]:
        """
        Among matches that resolved the same parts of the citation, keep those whose title needed the fewest Hebrew
        prefix letters stripped. E.g. "דבר' יא כו" is Deuteronomy, not ד + "בר'" (Genesis), and "בשלח" is
        Beshalach, not ב + "שלח" (Shelach). A reading with a longer prefix still wins when it is the only one
        that resolves, since this runs after every other pruning step.
        A group whose matches are all whole books is left alone: a bare title says too little to choose a reading.
        E.g. a bare "במד'" is usually במדרש (in the midrash), not ב + "מד'" (Mishnah Middot) or Numbers.
        """
        by_parts = defaultdict(list)
        for resolved_ref in resolved_refs:
            by_parts[frozenset(resolved_ref.get_resolved_parts(exclude={ContextPart}))] += [resolved_ref]
        pruned = []
        for group in by_parts.values():
            if all(resolved_ref.ref is not None and resolved_ref.ref.is_book_level() for resolved_ref in group):
                pruned += group
                continue
            min_prefix_len = min(resolved_ref.title_prefix_len for resolved_ref in group)
            pruned += [resolved_ref for resolved_ref in group if resolved_ref.title_prefix_len == min_prefix_len]
        # keep the original order
        kept = {id(resolved_ref) for resolved_ref in pruned}
        return [resolved_ref for resolved_ref in resolved_refs if id(resolved_ref) in kept]

    @staticmethod
    def prune_refined_ref_part_matches_for_debug(thoroughness, resolved_refs: list[ResolvedRef]) -> list[ResolvedRef]:
        """
        Return the same candidate space as normal pruning, but keep candidates that failed correctness checks
        annotated with the reason. Later preference pruning is applied only to valid candidates.
        """
        annotated_refs = ResolvedRefPruner.annotate_disqualified_matches(resolved_refs)
        valid_refs = list(filter(lambda x: x.disqualification_reason is None, annotated_refs))
        if len(valid_refs) == 0:
            merged_refs = ResolvedRefPruner._merge_subset_matches(resolved_refs)
            annotated_refs = ResolvedRefPruner.annotate_disqualified_matches(merged_refs)
            valid_refs = list(filter(lambda x: x.disqualification_reason is None, annotated_refs))
        if len(valid_refs) == 0:
            return annotated_refs

        context_free_matches = ResolvedRefPruner.get_context_free_matches(valid_refs)
        if len(context_free_matches) > 0:
            valid_refs = context_free_matches

        valid_refs = ResolvedRefPruner.get_top_matches_by_order_key(valid_refs)
        valid_refs = ResolvedRefPruner.remove_superfluous_matches(thoroughness, valid_refs)
        valid_set = set(id(match) for match in valid_refs)
        for match in annotated_refs:
            if match.disqualification_reason is not None or id(match) in valid_set:
                continue
            # A match that passed correctness checks but didn't survive preference pruning was
            # dropped for one of three reasons. `remove_superfluous_matches` unconditionally
            # discards matches with no ref at all (e.g. one that only reached a non-addressable
            # intermediate node like an AltStructNode -- AltStructNode.ref() is always None,
            # since the alt-structure itself isn't a location, only its leaves are) as well as
            # matches whose ref points to a non-existent (empty) segment. Neither of those lost
            # to a competing match, so labeling them "pruned in favor of a higher-priority
            # parsing" would be misleading when nothing else actually won.
            if match.ref is None:
                match.disqualification_reason = (
                    "Matched a non-addressable intermediate node (e.g. an AltStructNode) with no concrete ref."
                )
            elif match.ref.is_empty():
                match.disqualification_reason = "Resolved ref does not exist (empty segment)."
            else:
                match.disqualification_reason = "Valid match pruned in favor of a higher-priority parsing."
        return annotated_refs

    @staticmethod
    def _merge_subset_matches(resolved_refs: list[ResolvedRef]) -> list[ResolvedRef]:
        """
        Merge matches where one ref is contained in another ref
        E.g. if matchA.ref == Ref("Genesis 1") and matchB.ref == Ref("Genesis 1:1"), matchA will be deleted and its parts will be appended to matchB's parts
        """

        def get_sort_key(resolved_ref: ResolvedRef) -> str:
            if resolved_ref.ref is None:
                if resolved_ref.node is None:
                    return "N/A"
                if hasattr(resolved_ref.node, "ref_order_id"):
                    return resolved_ref.node.ref_order_id()
                return "N/A"
            return resolved_ref.ref.order_id()

        resolved_refs.sort(key=get_sort_key)
        merged_resolved_refs = []
        next_merged = False
        for imatch, match in enumerate(resolved_refs[:-1]):
            next_match = resolved_refs[imatch + 1]
            if match.is_ambiguous or match.node is None or next_match.node is None or next_merged:
                merged_resolved_refs += [match]
                next_merged = False
                continue
            if match.ref and next_match.ref and match.ref.index.title != next_match.ref.index.title:
                # optimization, the easiest cases to check for
                merged_resolved_refs += [match]
            elif match.contains(next_match):
                next_match.merge_parts(match)
            elif next_match.contains(match):
                # unfortunately Ref.order_id() doesn't consistently put larger refs before smaller ones
                # e.g. Tosafot on Berakhot 2 precedes Tosafot on Berakhot Chapter 1...
                # check if next match actually contains this match
                match.merge_parts(next_match)
                merged_resolved_refs += [match]
                next_merged = True
            else:
                merged_resolved_refs += [match]
        if len(resolved_refs) > 0:
            # never dealt with last resolved_ref
            merged_resolved_refs += [resolved_refs[-1]]
        return merged_resolved_refs


"""
CITATION CONVENTIONS (see CitationConvention)
"""


def _is_bavli_index(index: text.Index) -> bool:
    cats = getattr(index, "categories", []) or []
    return cats[:2] == ["Talmud", "Bavli"] and not getattr(index, "dependence", None)


def _is_mishnah_index(index: text.Index) -> bool:
    cats = getattr(index, "categories", []) or []
    return len(cats) > 0 and cats[0] == "Mishnah" and not getattr(index, "dependence", None)


def _plain_daf_amud_parts(raw_ref: RawRef) -> tuple[int, str] | None:
    """
    If the numbered parts of `raw_ref` are exactly "<daf> <amud>" written without any section markers
    (e.g. "ב א", "קכו ב", but not "פ"ב מ"א" or "פרק ב משנה א"), return (daf, amud letter).
    """
    from sefaria.utils.hebrew import decode_hebrew_numeral

    numbered = [part for part in raw_ref.raw_ref_parts if part.type == RefPartType.NUMBERED]
    if any(part.type in {RefPartType.RANGE, RefPartType.RANGE_SYMBOL} for part in raw_ref.raw_ref_parts):
        return None
    texts = []
    for part in numbered:
        texts += part.text.split()
    if len(texts) != 2:
        return None
    daf_str, amud_str = texts[0].strip(), re.sub(r"[.:,;]$", "", texts[1].strip())
    if not re.fullmatch(r"[\u05d0-\u05ea]{1,3}", daf_str) or amud_str not in ("א", "ב"):
        return None
    try:
        daf = decode_hebrew_numeral(daf_str)
    except Exception:
        return None
    return daf, amud_str


def _prefer_bavli_for_daf_amud(raw_ref: RawRef, resolved_list: list[ResolvedRef]) -> list[ResolvedRef]:
    if len(resolved_list) == 0 or _plain_daf_amud_parts(raw_ref) is None:
        return resolved_list
    with_refs = [r for r in resolved_list if r.ref is not None]
    if len(with_refs) != len(resolved_list):
        return resolved_list
    bavli = [r for r in resolved_list if _is_bavli_index(r.ref.index)]
    mishnah = [r for r in resolved_list if _is_mishnah_index(r.ref.index)]
    if len(bavli) + len(mishnah) != len(resolved_list) or len(mishnah) == 0:
        return resolved_list
    if len(bavli) > 0:
        return bavli
    # only Mishnah matched (e.g. "משנה ב"מ ב א" where "משנה ב"מ" is a single title part). Re-point to the Bavli daf.
    daf, amud = _plain_daf_amud_parts(raw_ref)
    out = []
    for resolved in mishnah:
        talmud_title = resolved.ref.index.title.replace("Mishnah ", "", 1)
        try:
            talmud_index = text.library.get_index(talmud_title)
            if not _is_bavli_index(talmud_index):
                return resolved_list
            new_ref = text.Ref(f"{talmud_index.title} {daf}{'a' if amud == 'א' else 'b'}")
        except Exception:
            return resolved_list
        if resolved.ref.sections[:2] != [daf, 1 if amud == "א" else 2]:
            # Mishnah match didn't come from the same two numbers; don't guess
            return resolved_list
        out.append(resolved.clone(ref=new_ref))
    unique = {r.ref.normal(): r for r in out}
    return list(unique.values())


def _prefer_vilna_tosefta(resolved_list: list[ResolvedRef]) -> list[ResolvedRef]:
    if len(resolved_list) < 2 or any(r.ref is None for r in resolved_list):
        return resolved_list
    titles = [r.ref.index.title for r in resolved_list]
    if not all(t.startswith("Tosefta ") for t in titles):
        return resolved_list
    vilna = [r for r in resolved_list if "(Lieberman)" not in r.ref.index.title]
    if 0 < len(vilna) < len(resolved_list):
        return vilna
    return resolved_list


def _apply_citation_conventions(
    conventions: set[CitationConvention], raw_ref: RawRef, resolved_list: list[ResolvedRef]
) -> list[ResolvedRef]:
    if CitationConvention.DAF_AMUD_MEANS_BAVLI in conventions:
        resolved_list = _prefer_bavli_for_daf_amud(raw_ref, resolved_list)
    if CitationConvention.PREFER_VILNA_TOSEFTA in conventions:
        resolved_list = _prefer_vilna_tosefta(resolved_list)
    return resolved_list
