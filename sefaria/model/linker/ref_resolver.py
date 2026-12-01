import re
from collections import defaultdict
from collections.abc import Iterable
from enum import Enum, IntEnum
from functools import reduce
from typing import Optional, Union

import re

import structlog
from ne_span import NESpan

from sefaria.model import abstract as abst
from sefaria.model import schema, text
from sefaria.model.linker.abstract_resolved_entity import AbstractResolvedEntity
from sefaria.model.linker.context_mutation import ContextMutation, ContextMutationOp, ContextMutationSet
from sefaria.model.linker.match_template import LEAF_TRIE_ENTRY, MatchTemplateTrie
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
from sefaria.model.linker.referenceable_book_node import NamedReferenceableBookNode, ReferenceableBookNode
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
    INTERNAL_FOOTNOTE = "INTERNAL_FOOTNOTE"  # footnote cross-reference within the same book, see InternalFootnoteRefResolver


# maps ContextTypes that will always (I believe) map to certain RefPartTypes
# they don't necessarily need to map to any RefPart but if they do, they will match these types
CONTEXT_TO_REF_PART_TYPE = {ContextType.CURRENT_BOOK: {RefPartType.RELATIVE}, ContextType.IBID: {RefPartType.IBID}}


class CitationConvention(str, Enum):  # noqa: UP042 -- keep str()/format() output stable
    """
    Opt-in citation conventions declared on a book's schema node via `ref_resolver_citation_conventions`.
    They apply when that book is passed as `book_context_ref`, i.e. while linking the text OF that book.
    """

    # bare "<tractate> <daf> <amud>" (e.g. "ב"מ ב א", "משנה ב"מ ב א") always means a Bavli daf.
    # Mishnah citations in such a book always carry explicit markers (פ"ב מ"א).
    DAF_AMUD_MEANS_BAVLI = "daf_amud_means_bavli"
    # "ע"ע X" / "וע' X" (עיין ערך) refers to another entry of the same encyclopedia, not to a book titled X
    ENTRY_CROSS_REFERENCES = "entry_cross_references"
    # when Tosefta (Vilna) and Tosefta (Lieberman) both match, prefer the Vilna edition
    PREFER_VILNA_TOSEFTA = "prefer_vilna_tosefta"
    # "שו"ע שם ה" right after "טור או"ח תסא" means Shulchan Arukh OC 461:5: Tur / Beit Yosef / Shulchan Arukh and
    # their commentaries share siman numbering, so an explicit שם inherits the siman across these books.
    PARALLEL_SIMAN_IBID = "parallel_siman_ibid"


class ResolutionThoroughness(IntEnum):
    NORMAL = 1
    HIGH = 2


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
    ) -> None:
        self._raw_entity = _raw_entity
        self.ref_part_and_node_matches = ref_part_and_node_matches
        self.ref = ref
        self.context_ref = context_ref
        self.context_type = context_type
        self.context_parts = context_parts[:] if context_parts else []
        self._thoroughness = _thoroughness
        self._matched_dh_map = _matched_dh_map or {}
        self.disqualification_reason = disqualification_reason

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
        for dh_span in self._matched_dh_map.values():
            temp_start, temp_end = dh_span.get_range_relative_to_doc()
            curr_start = temp_start if temp_start < curr_start else curr_start
            curr_end = temp_end if temp_end > curr_end else curr_end
        # a matched DH continuation may end in punctuation ('תד"ה טלית:'); don't extend the span over it
        _, orig_end = curr_span.range
        doc_text = curr_span.doc.text
        while curr_end > orig_end and not doc_text[curr_end - 1].isalnum() and doc_text[curr_end - 1] not in "\"'״׳":
            curr_end -= 1

        return curr_span.doc.subspan(slice(curr_start, curr_end))

    @staticmethod
    def _get_pretty_end_paren_span(curr_span: NESpan) -> NESpan:
        import re

        curr_start, curr_end = curr_span.range

        # Check for opening delimiters without closing ones
        has_open_paren = re.search(r"\([^)]+$", curr_span.text) is not None
        has_open_bracket = re.search(r"\[[^]]+$", curr_span.text) is not None

        if has_open_paren or has_open_bracket:
            for temp_end in range(curr_end, curr_end + 5):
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
                self._str2term_map[title] += [term]

    def match_term(self, ref_part: RawRefPart) -> list[schema.NonUniqueTerm]:
        from sefaria.utils.hebrew import get_matches_with_prefixes

        if ref_part.type != RefPartType.NAMED:
            return []
        return get_matches_with_prefixes(ref_part.text, lang=self.lang, matches_map=self._str2term_map)

    def match_terms(self, ref_parts: list[RawRefPart]) -> list[schema.NonUniqueTerm]:
        matches = []
        for part in ref_parts:
            matches += self.match_term(part)
        matches = list({m.slug: m for m in matches}.values())  # unique
        return matches


class IbidHistory:
    def __init__(self, last_n_titles: int = 10, last_n_refs: int = 3):
        self.last_n_titles = last_n_titles
        self.last_n_refs = last_n_refs
        self._last_refs: list[text.Ref] = []
        self._last_titles: list[str] = []
        self._title_ref_map: dict[str, text.Ref] = {}
        # refs recorded before the most recent unresolved citation. They are only offered to citations that
        # explicitly name a book (e.g. "רש\"י שם"), never to bare ibids ("שם ס\"ק יא") which may well refer
        # to the citation that failed to resolve.
        self._stale_refs: list[text.Ref] = []
        self._stale_title_ref_map: dict[str, text.Ref] = {}
        self._stale_titles: list[str] = []
        self._num_recorded = 0
        self._recency: dict[str, int] = {}

    def _get_last_refs(self) -> list[text.Ref]:
        return self._last_refs

    def _set_last_match(self, oref: text.Ref):
        self._num_recorded += 1
        self._recency[oref.normal()] = self._num_recorded
        self._last_refs += [oref]
        title = oref.index.title
        if title in self._title_ref_map:
            # keep titles in order of most recent use so the least recently cited title is evicted first
            self._last_titles.remove(title)
            del self._title_ref_map[title]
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

    def get_ref_by_title(self, title: str, include_stale: bool = False) -> text.Ref | None:
        oref = self._title_ref_map.get(title, None)
        if oref is None and include_stale:
            oref = self._stale_title_ref_map.get(title, None)
        return oref

    def get_last_refs(self, include_stale: bool = False) -> list[text.Ref]:
        if not include_stale:
            return self._last_refs
        fresh = set(self._last_refs)
        return [r for r in self._stale_refs if r not in fresh] + self._last_refs

    def get_all_refs_by_recency(self, include_stale: bool = False) -> list[text.Ref]:
        """
        All distinct refs this history can offer, most recent first
        """
        refs = [self._title_ref_map[title] for title in reversed(self._last_titles)]
        if include_stale:
            refs += [
                self._stale_title_ref_map[title]
                for title in reversed(self._stale_titles)
                if title not in self._title_ref_map
            ]
        return refs

    def is_fresh(self, oref: text.Ref) -> bool:
        """
        Was `oref` recorded after the most recent unresolved citation?
        """
        return oref in self._last_refs or oref in self._title_ref_map.values()

    def get_recency(self, oref: text.Ref | None) -> int:
        """
        Higher is more recent. -1 if `oref` was never recorded.
        """
        if oref is None:
            return -1
        return self._recency.get(oref.normal(), -1)

    def mark_failure(self) -> None:
        """
        A citation failed to resolve. Move the current history to the stale history instead of forgetting it.
        """
        if len(self._last_refs) == 0 and len(self._title_ref_map) == 0:
            return
        for oref in self._last_refs:
            if oref in self._stale_refs:
                self._stale_refs.remove(oref)
            self._stale_refs += [oref]
        self._stale_refs = self._stale_refs[-self.last_n_refs:]
        for title in self._last_titles:
            if title in self._stale_titles:
                self._stale_titles.remove(title)
            self._stale_titles += [title]
            self._stale_title_ref_map[title] = self._title_ref_map[title]
        while len(self._stale_titles) > self.last_n_titles:
            del self._stale_title_ref_map[self._stale_titles.pop(0)]
        self._last_refs = []
        self._last_titles = []
        self._title_ref_map = {}


class RefResolver:
    def __init__(self, lang: str, ref_part_title_trie: MatchTemplateTrie, term_matcher: TermMatcher) -> None:

        self._lang = lang
        self._ref_part_title_trie = ref_part_title_trie
        self._term_matcher = term_matcher
        self._ibid_history = IbidHistory()
        self._thoroughness = ResolutionThoroughness.NORMAL
        from sefaria.model.linker.lexicon_xref_resolver import LexiconXrefResolver

        self._lexicon_xref_resolver = LexiconXrefResolver(lang)
        # (doc text, end char) of the previous citation, see _is_detached_numbered_continuation
        self._prev_raw_ref_end: tuple[str, int] | None = None

    def reset_ibid_history(self):
        self._ibid_history = IbidHistory()
        self._prev_raw_ref_end = None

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
        The NER model sometimes labels a book title as RELATIVE (e.g. "ע\"ז" in "ע\"ז עה ב", "יד רמה").
        A RELATIVE part is never matched against titles, so such citations always fail. If a RELATIVE part isn't a
        relative expression (לעיל, להלן, הנ"ל...) but is a known term title, treat it as NAMED.
        """
        from sefaria.model.linker.relative_ref_resolver import is_relative_expression

        for part in raw_ref.raw_ref_parts:
            if part.type != RefPartType.RELATIVE or is_relative_expression(part.text):
                continue
            part.type = RefPartType.NAMED
            if not self._term_matcher.match_term(part):
                part.type = RefPartType.RELATIVE

    def _resolve_raw_ref_and_update_ibid_history(
        self, raw_ref: RawRef, book_context_ref: text.Ref
    ) -> PossiblyAmbigResolvedRef:
        try:
            return self._resolve_raw_ref_and_update_ibid_history_inner(raw_ref, book_context_ref)
        finally:
            try:
                self._prev_raw_ref_end = (raw_ref.span.doc.text, raw_ref.span.range[1])
            except Exception:
                self._prev_raw_ref_end = None

    # Hebrew "and N" continuation of a numbered list ("גיטין כב ב וכג א", "פ"ג ה"ב והי"ג")
    _HE_NUMBERED_CONT_GAP_RE = re.compile(r'^[\s,;:.־\-]{0,4}$')
    # numbered-looking abbreviations that are far more often words: ד' = דברי, ט"ז = Turei Zahav
    _HE_NUMBERED_LOOKALIKES = {"ד'", "ד׳", 'ט"ז', "ט״ז"}

    def _is_numbered_continuation(self, raw_ref: RawRef) -> bool:
        """Hebrew citation made only of numbers whose first number starts with vav ("וטו", "וכג א", "והי\"ג")"""
        if self._lang != "he":
            return False
        parts = [part for part in raw_ref.parts_to_match if not part.is_context]
        return bool(parts) and all(p.type == RefPartType.NUMBERED for p in parts) and parts[0].text.strip().startswith("ו")

    def _is_detached_numbered_continuation(self, raw_ref: RawRef) -> bool:
        """
        A Hebrew citation made only of numbers that starts with vav ("וטו", "וכג א") or is a single letter ("א")
        continues the citation right before it. When that citation isn't directly adjacent (it wasn't recognized,
        e.g. "דברים כז יד וטו" where the verse wasn't tagged; or the "number" is really a word, e.g. "לשון א",
        "ע\"ע הזאה (א)"), applying it to whatever is in the ibid history produces wrong links, so ibid context
        is not offered.
        """
        if self._lang != "he":
            return False
        parts = [part for part in raw_ref.parts_to_match if not part.is_context]
        if not parts or any(part.type != RefPartType.NUMBERED for part in parts):
            return False
        first = parts[0].text.strip()
        if first.lstrip("ו") in self._HE_NUMBERED_LOOKALIKES:
            return True
        is_short = len(parts) == 1 and len(re.sub(r"[^א-ת]", "", first)) <= 1
        if not (first.startswith("ו") or is_short):
            return False
        try:
            doc_text = raw_ref.span.doc.text
            start, _ = raw_ref.span.range
        except Exception:
            return False
        if self._prev_raw_ref_end is None or self._prev_raw_ref_end[0] != doc_text:
            return True
        prev_end = self._prev_raw_ref_end[1]
        if prev_end > start:
            return False
        return not self._HE_NUMBERED_CONT_GAP_RE.match(doc_text[prev_end:start])

    def _resolve_raw_ref_and_update_ibid_history_inner(
        self, raw_ref: RawRef, book_context_ref: text.Ref
    ) -> PossiblyAmbigResolvedRef:
        conventions = self._collect_citation_conventions(book_context_ref)
        is_entry_xref = CitationConvention.ENTRY_CROSS_REFERENCES in conventions and _is_entry_cross_reference(raw_ref)
        xref = self._lexicon_xref_resolver.resolve(raw_ref, book_context_ref)
        resolved_ref = self.resolve_raw_ref(book_context_ref, raw_ref)
        if resolved_ref is None or resolved_ref.resolution_failed:
            truncated_raw_ref = self._truncate_trailing_conjunction_parts(raw_ref)
            if truncated_raw_ref is not None:
                truncated_resolved_ref = self.resolve_raw_ref(book_context_ref, truncated_raw_ref)
                if truncated_resolved_ref is not None and not truncated_resolved_ref.resolution_failed:
                    raw_ref, resolved_ref = truncated_raw_ref, truncated_resolved_ref
        if xref is not None or is_entry_xref:
            # "ע\"ע X" inside a dictionary (e.g. Encyclopedia Talmudit) points at the entry X, never at another work,
            # so the book resolution is never output. It still feeds the ibid history when it resolved: in practice X
            # is often the tractate/topic the next "שם" continues ("וע' קדושין. ... שם יח ב"). A failed book
            # resolution leaves the history untouched, since a later "שם" refers to the last cited source.
            if resolved_ref is not None:
                self._update_ibid_history(raw_ref, resolved_ref)
            if xref is not None:
                return xref
            return ResolvedRef(raw_ref, [], None, context_ref=book_context_ref)
        self._update_ibid_history(raw_ref, resolved_ref)
        if resolved_ref is None:
            return ResolvedRef(raw_ref, [], None, context_ref=book_context_ref)
        return resolved_ref

    def _update_ibid_history(self, raw_ref: RawRef, resolved_ref: PossiblyAmbigResolvedRef | None):
        if resolved_ref is None:
            self._ibid_history.mark_failure()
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

    def _is_sectionless_ibid_match(self, match: ResolvedRef) -> bool:
        """
        A match that used ibid context but ended up with no sections at all (e.g. "Tur, Yoreh De'ah" from context
        "Tur, Yoreh De'ah 288", or "Kiddushin" from an older "Ran on Kiddushin 19a") means the context's sections
        couldn't be carried over. Such matches are rarely what the author meant, so they are discarded unless the
        context itself was a sectionless ref recorded after the last unresolved citation.
        """
        if match.context_type != ContextType.IBID or match.context_ref is None or match.ref is None:
            return False
        if len(match.ref.sections) > 0:
            return False
        return len(match.context_ref.sections) > 0 or not self._ibid_history.is_fresh(match.context_ref)

    _BARE_NUMBER_RE = re.compile(r'[\u05d0-\u05ea]{1,3}|[\u05d0-\u05ea]+["\'\u05f3\u05f4][\u05d0-\u05ea]?')
    _EXPLICIT_ADDRESS_RE = re.compile(r'(פ[\u05d0-\u05ea]?["\u05f4]|פרק|סי|ס["\u05f4]|דף|ריש|סוף)')

    @staticmethod
    def _is_unanchored_ibid_number_match(match: ResolvedRef) -> bool:
        """
        An ibid match with exactly one bare number (e.g. "רמ\"א בשו\"ע שם יג", "גמ' שם ב", "ושו\"ע שם ה") where no
        section was taken from the ibid context. A lone bare number after "שם" denotes a subsection of the cited place
        (seif 13 of the same siman, amud b of the same daf), so reading it as a top-level section of the book
        ("Shulchan Arukh, Choshen Mishpat 13", "Bekhorot 2") is almost always wrong. Explicitly marked addresses
        ("שם פ\"ג", "שם פי\"ב", "שם קו:", "שם צו א") are kept.
        """
        if match.context_type != ContextType.IBID or match.ref is None:
            return False
        if any(isinstance(part, SectionContext) for part in match.resolved_parts):
            return False
        raw_parts = [part for part in match.raw_entity.parts_to_match if not part.is_context]
        if not any(part.type == RefPartType.IBID for part in raw_parts):
            # e.g. "ערוך השולחן תצג" after "Arukh HaShulchan, Orach Chaim 400" legitimately replaces the siman
            return False
        numbered = [part for part in raw_parts if part.type == RefPartType.NUMBERED]
        if len(numbered) != 1:
            return False
        num_text = numbered[0].text.strip()
        if num_text.startswith("ו") and len(num_text) > 1:
            num_text = num_text[1:]
        if RefResolver._EXPLICIT_ADDRESS_RE.match(num_text):
            return False
        return RefResolver._BARE_NUMBER_RE.fullmatch(num_text) is not None

    def _prefer_most_recent_ibid_context(self, resolved_refs: list[ResolvedRef]) -> list[ResolvedRef]:
        """
        When every remaining candidate was resolved using ibid context, an ibid refers to the most recently cited
        source that fits it. Keep only candidates whose context ref is the most recent one.
        """
        if not all(r.context_type == ContextType.IBID and r.context_ref is not None for r in resolved_refs):
            return resolved_refs
        recencies = [self._ibid_history.get_recency(r.context_ref) for r in resolved_refs]
        max_recency = max(recencies)
        if max_recency < 0:
            return resolved_refs
        return [r for r, rec in zip(resolved_refs, recencies) if rec == max_recency]

    @staticmethod
    def _can_use_stale_ibid(raw_ref: RawRef) -> bool:
        """
        Refs recorded before the last unresolved citation may only be used by citations that both name a book and
        explicitly say "ibid" (e.g. "רש\"י שם", "רמב\"ם שם ה\"ב"). The named book anchors which earlier citation
        is meant, so an intervening unresolved citation of some other book doesn't matter.
        """
        part_types = {part.type for part in raw_ref.parts_to_match if not part.is_context}
        return RefPartType.NAMED in part_types and RefPartType.IBID in part_types

    def _get_ibid_ref_for_match(self, match: "ResolvedRef") -> text.Ref | None:
        """
        Return the ibid ref that can supply section context to `match`.
        First choice is the most recent ref to the same book. Otherwise, the most recent ref
        that shares a base text with `match`, e.g. "Beitzah 35a" for a match on "Rashi on Beitzah".
        """
        include_stale = self._can_use_stale_ibid(match.raw_entity)
        title = match.ref.index.title
        oref = self._ibid_history.get_ref_by_title(title, include_stale=include_stale)
        if oref is not None:
            return oref
        match_titles = {title} | set(getattr(match.ref.index, "base_text_titles", []) or [])
        for oref in self._ibid_history.get_all_refs_by_recency(include_stale=include_stale):
            context_titles = {oref.index.title} | set(getattr(oref.index, "base_text_titles", []) or [])
            if context_titles & match_titles:
                return oref
        return None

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
        parallel_rewritten = set()
        if CitationConvention.PARALLEL_SIMAN_IBID in conventions and not keep_disqualified:
            # rewrite before the ibid filters: "ושו\"ע שם ח" after "טור יו\"ד פז" is a bare-number ibid that the
            # unanchored-number filter would otherwise drop, though the parallel Tur siman anchors it (SA YD 87:8)
            rewritten_list = []
            for r in temp_resolved_list:
                new_r = _apply_parallel_siman_ibid(raw_ref, r, self._ibid_history.last_refs)
                if new_r is not r:
                    parallel_rewritten.add(id(new_r))
                rewritten_list.append(new_r)
            temp_resolved_list = rewritten_list
        temp_resolved_list = [
            r for r in temp_resolved_list
            if id(r) in parallel_rewritten
            or (not self._is_sectionless_ibid_match(r) and not self._is_unanchored_ibid_number_match(r))
        ]
        if conventions and not keep_disqualified:
            temp_resolved_list = _apply_citation_conventions(conventions, raw_ref, temp_resolved_list)
        if len(temp_resolved_list) > 1:
            temp_resolved_list = self._prefer_most_recent_ibid_context(temp_resolved_list)
        if CitationConvention.PARALLEL_SIMAN_IBID in conventions and len(temp_resolved_list) == 1 and not keep_disqualified:
            temp_resolved_list = [
                _apply_parallel_siman_ibid(raw_ref, temp_resolved_list[0], self._ibid_history.last_refs)
            ]
        if len(temp_resolved_list) > 1:
            return AmbiguousResolvedRef(temp_resolved_list)
        if len(temp_resolved_list) == 0:
            split_raw_ref = self._split_leading_term_off_part(raw_ref)
            if split_raw_ref is not None:
                resolved = self.resolve_raw_ref(book_context_ref, split_raw_ref, keep_disqualified=keep_disqualified)
                if resolved is not None:
                    return resolved
            return self.resolve_raw_ref_using_ref_instantiation(raw_ref)
        return temp_resolved_list[0]

    # Terms that are commonly glued by the NER to the following word in one part, and that only resolve when they
    # are matched as a part of their own:
    # - "mishnah": names the Mishnah passages inside a Bavli tractate, but "משנה מנחות" as one part fully matches the
    #   title of Mishnah Menachot, so "משנה מנחות כח א" (the Mishnah as printed in the Bavli, cited by daf) fails.
    # - "positive-commandments"/"negative-commandments": named child nodes of Sefer HaMitzvot / SMaG; the NER often
    #   tags "ל"ת קנג" / "עשין כג" as a single NUMBERED part.
    SPLITTABLE_LEADING_TERM_SLUGS = ("mishnah", "positive-commandments", "negative-commandments")

    def _split_leading_term_off_part(self, raw_ref: RawRef) -> RawRef | None:
        """
        Fallback used only when nothing resolved: split a leading word that is a title of one of
        SPLITTABLE_LEADING_TERM_SLUGS off its (NAMED or NUMBERED) part, so it can be matched on its own.
        Returns None if there is nothing to split.
        """
        if self._lang != "he":
            return None
        titles = self._get_splittable_leading_term_titles()
        if not titles:
            return None
        from sefaria.utils.hebrew import get_prefixless_inds

        for part in raw_ref.raw_ref_parts:
            if part.type not in (RefPartType.NAMED, RefPartType.NUMBERED) or isinstance(part, ContextPart):
                continue
            words = part.text.split()
            if len(words) < 2:
                continue
            first = words[0]
            candidates = [first] + [first[i:] for i in get_prefixless_inds(first)]
            if not any(c in titles for c in candidates):
                continue
            rest = part.text[len(first) :].lstrip()
            try:
                split_raw_ref, _, _ = raw_ref.split_part(part, rest)
            except (InputError, AssertionError, IndexError):
                return None
            return split_raw_ref
        return None

    def _get_splittable_leading_term_titles(self) -> set[str]:
        if getattr(self, "_splittable_leading_term_titles", None) is None:
            titles = set()
            for slug in self.SPLITTABLE_LEADING_TERM_SLUGS:
                term = schema.NonUniqueTerm.init(slug)
                if term:
                    titles |= set(term.get_titles("he"))
            self._splittable_leading_term_titles = titles
        return self._splittable_leading_term_titles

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
        if not self._is_detached_numbered_continuation(raw_ref):
            ibid_refs = self._ibid_history.get_last_refs(include_stale=self._can_use_stale_ibid(raw_ref))
            if self._is_numbered_continuation(raw_ref) and ibid_refs:
                # "and N" continues the citation right before it, never an older one
                max_recency = max(self._ibid_history.get_recency(r) for r in ibid_refs)
                ibid_refs = [r for r in ibid_refs if self._ibid_history.get_recency(r) == max_recency]
            contexts += [(ibid_ref, ContextType.IBID) for ibid_ref in ibid_refs]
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
                    logger.warning("ref_resolver.unknown_citation_convention", value=value)
            curr_node = curr_node.parent
        return conventions

    @staticmethod
    def _parse_context_mutation_data(raw_mutations: Iterable[dict]) -> list[ContextMutation]:
        parsed: list[ContextMutation] = []
        for raw_mutation in raw_mutations:
            op = ContextMutationOp(raw_mutation["op"])
            parsed.append(ContextMutation(op, raw_mutation["input_terms"], raw_mutation["output_terms"]))
        return parsed

    def _get_unrefined_ref_part_matches_recursive(
        self, raw_ref: RawRef, title_trie: MatchTemplateTrie = None, ref_parts: list = None, prev_ref_parts: list = None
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
            temp_raw_ref = raw_ref
            temp_title_trie, partial_key_end = title_trie.get_continuations(part.key(), allow_partial=True)
            if temp_title_trie is None:
                continue
            if partial_key_end is None:
                matched_part = part
            elif part.type == RefPartType.NAMED and not isinstance(part, RawRefPartPair):
                try:
                    temp_raw_ref, apart, bpart = raw_ref.split_part(part, partial_key_end)
                    matched_part = apart
                except InputError:
                    matched_part = part  # fallback on original part
            else:
                continue
            matched_parts = list(matched_part.part_pair) if isinstance(matched_part, RawRefPartPair) else [matched_part]
            temp_prev_ref_parts = tuple(list(prev_ref_parts) + matched_parts)
            if LEAF_TRIE_ENTRY in temp_title_trie:
                for node in temp_title_trie[LEAF_TRIE_ENTRY]:
                    try:
                        ref = node.ref()
                    except InputError:
                        continue
                    part_and_node_matches = [RefPartAndNodeMatch(temp_prev_ref_parts, node, True)]
                    matches += [ResolvedRef(temp_raw_ref, part_and_node_matches, ref, _thoroughness=self._thoroughness)]
            used_parts = set(part.part_pair) if isinstance(part, RawRefPartPair) else {part}
            temp_ref_parts = [temp_part for temp_part in ref_parts if temp_part not in used_parts]
            matches += self._get_unrefined_ref_part_matches_recursive(
                temp_raw_ref, temp_title_trie, ref_parts=temp_ref_parts, prev_ref_parts=temp_prev_ref_parts
            )

        return ResolvedRefPruner.prune_unrefined_ref_part_matches(matches)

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
        context_ref: text.Ref, match_index: text.Index, common_index: text.Index, match_ref: text.Ref | None = None
    ) -> list[SectionContext]:
        """
        Currently doesn't work if any of the indexes are complex texts
        Returns list section contexts extracted from `context_node`
        :param context_ref: context ref where we are searching
        :param match_index: Index of current match we are trying to refine
        :param common_index: Index
        """

        def get_section_set(index: text.Index, node=None) -> set[tuple[str, str, bool]]:
            root_node = node or index.nodes.get_default_child() or index.nodes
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
        common_index_sec_set = get_section_set(common_index)
        if (
            match_ref is not None
            and common_index.title == context_ref.index.title == match_ref.index.title
            and match_ref.index_node.full_title("en") == context_node.full_title("en")
        ):
            # complex text (e.g. "Tur, Yoreh De'ah" in context "Tur, Yoreh De'ah 288"): the index root has no
            # sections but the match and context share the same jagged array node, so use its sections
            match_sec_set = get_section_set(match_index, context_node)
            common_index_sec_set = match_sec_set
        common_sec_set = common_index_sec_set & match_sec_set & set(context_sec_list)
        if len(common_sec_set) == 0:
            return []
        sec_contexts = []
        for isec, sec_tuple in enumerate(context_sec_list):
            if (
                isec < len(context_ref.sections)
                and isec < len(context_ref.toSections)
                and context_ref.sections[isec] != context_ref.toSections[isec]
            ):
                addr_type = schema.AddressType.to_class_by_address_type(sec_tuple[0])
                lacks_amud = hasattr(addr_type, "sections_lack_amud") and addr_type.sections_lack_amud(
                    context_ref.sections[isec], context_ref.toSections[isec]
                )
                if not lacks_amud:
                    # the context spans several sections at this depth (e.g. "Leviticus 1:1-5:26"), so neither this
                    # section nor any deeper one can be inferred from it
                    break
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
            sec_contexts = RefResolver._get_section_contexts(
                context_ref, ref_part_match.ref.index, common_index, ref_part_match.ref
            )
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
                i for i, part in enumerate(parts_to_match)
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
    def collapse_dh_ambiguity(resolved_refs: list[ResolvedRef]) -> list[ResolvedRef]:
        """
        Abbreviated DHs (often a single word) can prefix-match several comments on the same section, e.g.
        "Tosafot Yoma 61b s.v. Mah" matches comments 7 and 8 on 61b. Rather than returning an ambiguous result, return
        the deepest section that contains every candidate, as long as the candidates only differ in what their DH
        part matched.
        """
        if len(resolved_refs) < 2:
            return resolved_refs
        refs = [match.ref for match in resolved_refs]
        if any(r is None or r.is_range() for r in refs):
            return resolved_refs
        if len({r.index_node.full_title() for r in refs}) != 1:
            return resolved_refs

        def non_dh_parts(match):
            return frozenset(part for part in match.get_resolved_parts() if part.type != RefPartType.DH)

        if len({non_dh_parts(match) for match in resolved_refs}) != 1:
            return resolved_refs
        if not all(any(part.type == RefPartType.DH for part in match.get_resolved_parts()) for match in resolved_refs):
            return resolved_refs
        common = 0
        while all(len(r.sections) > common for r in refs) and len({r.sections[common] for r in refs}) == 1:
            common += 1
        if common == 0:
            return resolved_refs
        section_ref = refs[0].context_ref(len(refs[0].sections) - common)
        return [resolved_refs[0].clone(ref=section_ref)]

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
        resolved_refs = ResolvedRefPruner.remove_superfluous_matches(thoroughness, resolved_refs)
        resolved_refs = ResolvedRefPruner.prefer_bavli_daf_over_mishnah(resolved_refs)
        # DH ties: first try a tight range of sibling comments, else fall back to their deepest common section
        resolved_refs = ResolvedRefPruner.collapse_dh_sibling_matches(resolved_refs)
        resolved_refs = ResolvedRefPruner.collapse_dh_ambiguity(resolved_refs)

        return resolved_refs

    _AMUD_PART_TEXTS = {"א", "ב", 'ע"א', 'ע"ב', "ע״א", "ע״ב", "עמוד א", "עמוד ב"}

    @staticmethod
    def _is_bavli_ref(ref: text.Ref) -> bool:
        return ref is not None and ref.index.categories[:2] == ["Talmud", "Bavli"] and not ref.is_commentary()

    @staticmethod
    def _is_mishnah_ref(ref: text.Ref) -> bool:
        return ref is not None and ref.index.categories[:1] == ["Mishnah"] and not ref.is_commentary()

    @staticmethod
    def prefer_bavli_daf_over_mishnah(resolved_refs: list[ResolvedRef]) -> list[ResolvedRef]:
        """
        A Hebrew citation like "זבחים ב א" (tractate + two bare numbers) fits both Mishnah Zevachim 2:1 and
        Zevachim 2a. Hebrew citations of the Mishnah mark chapter and mishnah ("זבחים פ"ב מ"א"), so when the
        second number is an amud (א / ב) and the only competitors are a Bavli daf and the Mishnah of the same
        tractate, prefer the Bavli daf.
        """
        if len(resolved_refs) < 2:
            return resolved_refs
        bavli = [r for r in resolved_refs if ResolvedRefPruner._is_bavli_ref(r.ref)]
        mishnah = [r for r in resolved_refs if ResolvedRefPruner._is_mishnah_ref(r.ref)]
        if not bavli or not mishnah or len(bavli) + len(mishnah) != len(resolved_refs):
            return resolved_refs
        if any(len(r.ref.sections) < 1 for r in bavli):
            return resolved_refs
        numbered_parts = [
            p for p in bavli[0].raw_entity.raw_ref_parts if p.type == RefPartType.NUMBERED
        ]
        if len(numbered_parts) < 2 or numbered_parts[1].text.strip() not in ResolvedRefPruner._AMUD_PART_TEXTS:
            return resolved_refs
        bavli_titles = {r.ref.index.title for r in bavli}
        mishnah_titles = {r.ref.index.title.replace("Mishnah ", "", 1) for r in mishnah}
        if not mishnah_titles <= bavli_titles:
            return resolved_refs
        return bavli

    MAX_DH_SIBLING_RANGE_SEGMENTS = 12

    @staticmethod
    def collapse_dh_sibling_matches(resolved_refs: list[ResolvedRef]) -> list[ResolvedRef]:
        """
        A short dibur hamatchil (e.g. 'ד"ה מה') often matches several comments on the same daf / verse equally well.
        Instead of giving up (ambiguous), return one match whose ref is the range spanning those comments: the
        intended comment is certainly inside it, so the link is correct, if less specific.
        Only applies when every candidate matched the same DH part to a segment of the same index and the
        candidates all fall under the same section (e.g. the same daf for Rashi on Talmud).
        """
        if len(resolved_refs) < 2:
            return resolved_refs
        refs = [r.ref for r in resolved_refs]
        if any(ref is None or not ref.is_segment_level() for ref in refs):
            return resolved_refs
        if len({ref.index.title for ref in refs}) != 1:
            return resolved_refs
        dh_parts = [{p for p in r.resolved_parts if p.type == RefPartType.DH} for r in resolved_refs]
        if not dh_parts[0] or any(parts != dh_parts[0] for parts in dh_parts[1:]):
            return resolved_refs
        # the DH must contain at least one real word (two Hebrew letters); 'ד"ה (' matches anything
        dh_text = " ".join(p.text for p in dh_parts[0])
        if not re.search(r"[א-ת]{2}", re.sub(r'^\s*ד["״”]ה', "", dh_text)):
            return resolved_refs
        if any(r.context_ref is not None for r in resolved_refs):
            return resolved_refs
        depth = len(refs[0].sections)
        if depth < 2 or any(len(ref.sections) != depth for ref in refs):
            return resolved_refs
        shared_prefix_len = max(depth - 2, 1)
        if len({tuple(ref.sections[:shared_prefix_len]) for ref in refs}) != 1:
            return resolved_refs
        ordered = sorted(resolved_refs, key=lambda r: r.ref.order_id())
        try:
            range_ref = ordered[0].ref.to(ordered[-1].ref)
            if len(range_ref.all_segment_refs()) > ResolvedRefPruner.MAX_DH_SIBLING_RANGE_SEGMENTS:
                return resolved_refs
        except Exception:
            return resolved_refs
        return [ordered[0].clone(ref=range_ref)]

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

_HEB_QUOTES = "\"'\u05f3\u05f4\u2018\u2019\u201c\u201d"
_ENTRY_XREF_PREFIX_RE = None
_PLAIN_DAF_RE = None
_PLAIN_AMUD_RE = None


def _root_doc_text_before(raw_ref: RawRef, max_chars: int = 30) -> str:
    span = raw_ref.span
    start, _ = span.get_range_relative_to_doc()
    root = span.doc
    while hasattr(root, "range"):
        root = root.doc
    return root.text[max(0, start - max_chars) : start]


def _is_entry_cross_reference(raw_ref: RawRef) -> bool:
    """
    True for "ע"ע X", "וע"ע X", "וע' X", "עיין ערך X" where X consists only of named parts.
    In an encyclopedia these point at another entry (e.g. "ע"ע מנחות" = see the entry Menachot), not at a book.
    """
    import re

    global _ENTRY_XREF_PREFIX_RE
    if _ENTRY_XREF_PREFIX_RE is None:
        q = _HEB_QUOTES
        _ENTRY_XREF_PREFIX_RE = re.compile(
            rf"(?:^|[\s(\[>,;.:|\-–])(?:ו?ע[{q}]{{1,2}}ע|וע[{q}]|ו?עיין\s+ערך|ו?עי[{q}]\s+ערך|ו?ב?ערך)\s*$"
        )
    if len(raw_ref.raw_ref_parts) == 0 or any(part.type != RefPartType.NAMED for part in raw_ref.raw_ref_parts):
        return False
    try:
        prefix = _root_doc_text_before(raw_ref)
    except Exception:
        return False
    return _ENTRY_XREF_PREFIX_RE.search(prefix) is not None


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
    import re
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


_SA_CHELEKS = ("Orach Chayim", "Yoreh De'ah", "Even HaEzer", "Choshen Mishpat")
_SIMAN_SHARING_PREFIXES = ("Shulchan Arukh, ", "Tur, ", "Beit Yosef, ", "Bach, ", "Darkhei Moshe, ", "Prisha, ", "Drisha, ")


def _sa_chelek(oref: text.Ref) -> str | None:
    """Return the Arba'ah Turim section (Orach Chayim etc.) whose siman numbering `oref` follows, if any."""
    names = [oref.normal()] + list(getattr(oref.index, "base_text_titles", []) or [])
    for name in names:
        if not name.startswith(_SIMAN_SHARING_PREFIXES) and name not in names[1:]:
            continue
        for chelek in _SA_CHELEKS:
            if chelek in name:
                return chelek
    return None


def _apply_parallel_siman_ibid(raw_ref: RawRef, resolved: ResolvedRef, ibid_refs: list[text.Ref]) -> ResolvedRef:
    """
    "שו"ע שם ה" / "רמ"א שם" right after a Tur/Beit Yosef/... citation: the linker can only use ibid context from the
    same index, so it reads "ה" as siman 5 (or links the whole book). Re-anchor on the siman of the most recent
    ibid ref that shares siman numbering (same chelek), reading the remaining number as a seif.
    """
    import re
    from sefaria.utils.hebrew import decode_hebrew_numeral

    oref = resolved.ref
    if oref is None or any(isinstance(part, SectionContext) for part in resolved.resolved_parts):
        return resolved
    if not any(part.type == RefPartType.IBID for part in raw_ref.raw_ref_parts):
        return resolved
    target_title = oref.index_node.full_title("en") if hasattr(oref.index_node, "full_title") else oref.index.title
    if not target_title.startswith(("Shulchan Arukh, ", "Tur, ")):
        return resolved
    chelek = _sa_chelek(oref)
    if chelek is None:
        return resolved
    if any(r.index.title == oref.index.title for r in ibid_refs):
        return resolved  # same-book ibid is handled by the normal context mechanism
    parallel = [r for r in ibid_refs if len(r.sections) > 0 and _sa_chelek(r) == chelek]
    if len(parallel) == 0:
        return resolved
    siman = parallel[-1].sections[0]
    numbered = [part for part in raw_ref.raw_ref_parts if part.type == RefPartType.NUMBERED]
    if any(part.type in {RefPartType.RANGE, RefPartType.RANGE_SYMBOL, RefPartType.DH} for part in raw_ref.raw_ref_parts):
        return resolved
    try:
        if len(numbered) == 0:
            if not oref.is_book_level() and oref.index_node.parent is not None and len(oref.sections) > 0:
                return resolved
            new_ref = text.Ref(f"{target_title} {siman}")
        elif len(numbered) == 1 and len(oref.sections) == 1:
            num_text = numbered[0].text.strip()
            if re.match(r"^(?:ב?סי(?:מן|['\u05f3\"\u05f4])|ס[\"\u05f4]ס)", num_text):
                return resolved  # explicit siman marker: a new siman was intended
            num_text = re.sub(r"^(?:סעיף\s+|סע['\u05f3]\s*|ס(?=[\"\u05f4][\u05d0-\u05ea]$))", "", num_text)
            num_text = re.sub(r"[\"\u05f4'\u05f3.,]", "", num_text)
            seif = decode_hebrew_numeral(num_text)
            new_ref = text.Ref(f"{target_title} {siman}:{seif}")
        else:
            return resolved
    except Exception:
        return resolved
    return resolved.clone(ref=new_ref)
