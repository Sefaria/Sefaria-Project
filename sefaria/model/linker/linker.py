import dataclasses
import time
from collections.abc import Iterable
from typing import Optional, Union

import structlog
from ne_span import NEDoc
from tqdm import tqdm

from sefaria.helper.normalization import AbstractNormalizer, NormalizerFactory
from sefaria.model.linker.abstract_resolved_entity import AbstractResolvedEntity
from sefaria.model.linker.category_resolver import CategoryResolver, ResolvedCategory
from sefaria.model.linker.linker_entity_recognizer import LinkerEntityRecognizer
from sefaria.model.linker.named_entity_resolver import NamedEntityResolver, ResolvedNamedEntity
from sefaria.model.linker.raw_ref_cleaner import clean_raw_refs, reject_impossible_resolutions
from sefaria.model.linker.ref_part import RawNamedEntity, RawRef
from sefaria.model.linker.internal_footnote_ref_resolver import InternalFootnoteRefResolver
from sefaria.model.linker.ref_part_and_node_match import RefPartAndNodeMatch
from sefaria.model.linker.relative_ref_resolver import resolve_entry_headings_and_filter
from sefaria.model.linker.ref_resolver import (
    ContextType,
    PossiblyAmbigResolvedRef,
    RefResolver,
    ResolutionThoroughness,
    ResolvedRef,
)
from sefaria.model.text import Ref

logger = structlog.get_logger(__name__)


@dataclasses.dataclass
class LinkedDoc:
    text: str
    resolved_refs: list[PossiblyAmbigResolvedRef]
    resolved_named_entities: list[ResolvedNamedEntity]
    resolved_categories: list[ResolvedCategory]

    @property
    def all_resolved(self) -> list[AbstractResolvedEntity]:
        return self.resolved_refs + self.resolved_named_entities + self.resolved_categories

    def merge(self, other: "LinkedDoc") -> "LinkedDoc":
        """
        Merge another LinkedDoc into this one
        @param other:
        @return:
        """
        return LinkedDoc(
            text=self.text,
            resolved_refs=self.resolved_refs + other.resolved_refs,
            resolved_named_entities=self.resolved_named_entities + other.resolved_named_entities,
            resolved_categories=self.resolved_categories + other.resolved_categories,
        )

    def align_to_new_doc(self, new_doc: NEDoc, offset: int) -> None:
        """
        Align all resolved entities to a new NEDoc with an offset
        No need to align the ref parts since they are relative to the raw ref which hasn't changed
        @param new_doc:
        @param offset:
        @return:
        """
        for resolved in self.all_resolved:
            named_entity = resolved.raw_entity
            named_entity.align_to_new_doc(new_doc, offset)


class Linker:
    def __init__(
        self,
        ner: LinkerEntityRecognizer,
        ref_resolver: RefResolver,
        ne_resolver: NamedEntityResolver,
        cat_resolver: CategoryResolver,
    ):
        self._ner = ner
        self._ref_resolver = ref_resolver
        self._ne_resolver = ne_resolver
        self._cat_resolver = cat_resolver
        self._internal_fn_resolver = InternalFootnoteRefResolver(ref_resolver._lang) if ref_resolver else None

    def bulk_link(
        self,
        inputs: list[str],
        book_context_refs: list[Ref | None] | None = None,
        with_failures=False,
        verbose=False,
        thoroughness=ResolutionThoroughness.NORMAL,
        type_filter="all",
    ) -> list[LinkedDoc]:
        """
        Bulk operation to link every string in `inputs` with citations and named entities
        `bulk_link()` is faster than running `link()` in a loop because it can pass all strings to the relevant models
        at once.
        @param inputs: String inputs. Each input is processed independently.
        @param book_context_refs: Additional context references that represents the source book that the input came from.
        @param with_failures: True to return all recognized entities, even if they weren't linked.
        @param verbose: True to print progress to the console
        @param thoroughness: How thorough the search to link entities should be. HIGH increases the processing time.
        @param type_filter: Type of entities to return, either 'all', 'citation' or 'named entity'
        @return: list of LinkedDocs
        """
        self._ref_resolver.reset_ibid_history()
        all_named_entities = self._ner.bulk_recognize(inputs)
        docs = []

        start = time.perf_counter()
        book_context_refs = book_context_refs or [None] * len(all_named_entities)
        iterable = _get_bulk_link_iterable(inputs, all_named_entities, book_context_refs, verbose)
        for input_str, book_context_ref, inner_named_entities in iterable:
            raw_refs, named_entities = _partition_raw_refs_and_named_entities(inner_named_entities)
            resolved_refs, resolved_named_entities, resolved_cats = [], [], []
            if type_filter in {"all", "citation"}:
                resolved_refs, resolved_cats = self._bulk_resolve_refs_and_cats(
                    raw_refs, book_context_ref, thoroughness, False
                )
            if type_filter in {"all", "named entity"}:
                resolved_named_entities = self._ne_resolver.bulk_resolve(named_entities)
            if not with_failures:
                resolved_refs, resolved_named_entities, resolved_cats = _remove_failures(
                    resolved_refs, resolved_named_entities, resolved_cats
                )
            docs += [LinkedDoc(input_str, resolved_refs, resolved_named_entities, resolved_cats)]
        logger.info("bulk_link: resolution completed", elapsed_time=time.perf_counter() - start)

        start = time.perf_counter()
        named_entity_list_list = [[rr.raw_entity for rr in doc.all_resolved] for doc in docs]
        _bulk_map_normal_output_to_original_input(self._ner.normalizer, inputs, named_entity_list_list)
        logger.info("bulk_link: mapping completed", elapsed_time=time.perf_counter() - start)

        return docs

    def link(
        self,
        input_str: str,
        book_context_ref: Ref | None = None,
        with_failures=False,
        thoroughness=ResolutionThoroughness.NORMAL,
        type_filter="all",
    ) -> LinkedDoc:
        """
        Link `input_str` with citations and named entities
        @param input_str:
        @param book_context_ref: Additional context reference that represents the source book that the input came from.
        @param with_failures: True to return all recognized entities, even if they weren't linked.
        @param thoroughness: How thorough the search to link entities should be. HIGH increases the processing time.
        @param type_filter: Type of entities to return, either 'all', 'citation' or 'named entity'
        @return:
        """
        raw_refs, named_entities = self._ner.recognize(input_str)
        resolved_refs, resolved_named_entities, resolved_cats = [], [], []
        if type_filter in {"all", "citation"}:
            resolved_refs, resolved_cats = self._bulk_resolve_refs_and_cats(raw_refs, book_context_ref, thoroughness)
        if type_filter in {"all", "named entity"}:
            resolved_named_entities = self._ne_resolver.bulk_resolve(named_entities)
        if not with_failures:
            resolved_refs, resolved_named_entities, resolved_cats = _remove_failures(
                resolved_refs, resolved_named_entities, resolved_cats
            )
        doc = LinkedDoc(input_str, resolved_refs, resolved_named_entities, resolved_cats)
        _map_normal_output_to_original_input(self._ner.normalizer, input_str, [x.raw_entity for x in doc.all_resolved])
        return doc

    def link_with_footnotes(
        self, input_str: str, book_context_ref: Ref | None = None, *link_args, **link_kwargs
    ) -> LinkedDoc:
        """
        Similar to `link()` but does two passes through text
        1) text without footnotes
        2) just the footnotes
        Merges results and adjusts char locations so they are consistent with original input text

        :param input_str:
        :param book_context_ref:
        @param link_args: *args to be passed to link()
        @param link_kwargs: **kwargs to be passed to link()
        :return:
        """

        resolve_internal = self._internal_fn_resolver is not None and self._internal_fn_resolver.applies_to(
            book_context_ref
        )
        # always keep failures while linking: internal footnote refs ("ציון 5") and relative citations
        # ("לעיל: <chapter>") are resolved from failures below; failures are stripped at the end if not requested
        with_failures = link_kwargs.pop("with_failures", False)
        link_kwargs["with_failures"] = True

        # link text without footnotes
        fn_normalizer = NormalizerFactory.get("footnote")
        normalized_input = fn_normalizer.normalize(input_str)
        linked_doc = self.link(normalized_input, book_context_ref, *link_args, **link_kwargs)
        _map_normal_output_to_original_input(fn_normalizer, input_str, [x.raw_entity for x in linked_doc.all_resolved])

        # link footnotes only
        footnote_ranges = fn_normalizer.find_text_to_remove(input_str)
        if len(footnote_ranges) > 0:
            footnotes_text_list = []
            footnotes_offsets = []
            for (start, end), _ in footnote_ranges:
                footnotes_text_list.append(input_str[start:end])
                footnotes_offsets.append(start)
            footnotes_doc_list = self.bulk_link(
                footnotes_text_list, [book_context_ref] * len(footnotes_text_list), *link_args, **link_kwargs
            )

            # adjust char indices of footnote resolved entities to be in context of original input_str
            for offset, fn_doc in zip(footnotes_offsets, footnotes_doc_list):
                fn_doc.align_to_new_doc(NEDoc(input_str), offset)
                linked_doc = linked_doc.merge(fn_doc)

        if resolve_internal:
            self._resolve_internal_footnote_refs(
                linked_doc, input_str, [r for r, _ in footnote_ranges], book_context_ref
            )
        linked_doc.resolved_refs = resolve_entry_headings_and_filter(
            linked_doc.resolved_refs, input_str, book_context_ref
        )
        if not with_failures:
            linked_doc.resolved_refs, linked_doc.resolved_named_entities, linked_doc.resolved_categories = (
                _remove_failures(
                    linked_doc.resolved_refs, linked_doc.resolved_named_entities, linked_doc.resolved_categories
                )
            )
        return linked_doc

    def _resolve_internal_footnote_refs(
        self, linked_doc: LinkedDoc, input_str: str, footnote_ranges: list[tuple[int, int]], book_context_ref: Ref
    ) -> None:
        """
        Replace failed citations that are internal footnote cross-references ("ציון 5") with ResolvedRefs to the
        segment containing that footnote. See InternalFootnoteRefResolver.
        """
        new_resolved_refs = []
        for resolved in linked_doc.resolved_refs:
            entry_xref = self._get_entry_xref_with_footnote_pointer(resolved, book_context_ref)
            if (resolved.resolution_failed and not resolved.is_ambiguous) or entry_xref:
                start, end = resolved.raw_entity.char_indices
                fn_range = next((r for r in footnote_ranges if r[0] <= start < r[1]), None)
                try:
                    oref = self._internal_fn_resolver.resolve(input_str, (start, end), fn_range, book_context_ref)
                except Exception:
                    logger.exception("internal footnote ref resolution failed", text=resolved.raw_entity.text)
                    oref = None
                if oref is not None:
                    raw_ref = resolved.raw_entity
                    resolved = ResolvedRef(
                        raw_ref,
                        [RefPartAndNodeMatch(tuple(raw_ref.raw_ref_parts), None, True)],
                        oref,
                        context_ref=book_context_ref,
                        context_type=ContextType.INTERNAL_FOOTNOTE,
                    )
            new_resolved_refs.append(resolved)
        linked_doc.resolved_refs = new_resolved_refs

    @staticmethod
    def _get_entry_xref_with_footnote_pointer(resolved, book_context_ref: Ref) -> bool:
        """
        True if `resolved` is a see-entry cross reference already resolved to whole entries of the current book
        ("ע\"ע הקטרה (א) ציון 118" -> "Encyclopedia Talmudit, הקטרה (א)") whose text also points at a footnote.
        The internal footnote resolver then refines it to the segment holding that footnote (and, when the entry
        name only prefix-matched a shorter headword, picks the right entry).
        """
        if resolved.resolution_failed or book_context_ref is None:
            return False
        if "ציו" not in resolved.raw_entity.text:
            return False
        candidates = resolved.resolved_raw_refs if resolved.is_ambiguous else [resolved]
        for cand in candidates:
            oref = getattr(cand, "ref", None)
            if oref is None or oref.index.title != book_context_ref.index.title or oref.is_segment_level():
                return False
        return True

    def link_by_paragraph(
        self, input_str: str, book_context_ref: Ref | None = None, *link_args, **link_kwargs
    ) -> LinkedDoc:
        """
        Similar to `link()` except model is run on each paragraph individually (via a bulk operation)
        This better mimics the way the underlying ML models were trained and tends to lead to better results
        Paragraphs are delineated by new line characters
        @param input_str:
        @param book_context_ref:
        @param link_args: *args to be passed to link()
        @param link_kwargs: **kwargs to be passed to link()
        @return:
        """
        inputs, paragraph_break_spans = _break_input_into_paragraphs(input_str)
        paragraph_break_spans += [(0, 0)]  # pad to be same length as inputs for zip()
        linked_docs = self.bulk_link(inputs, [book_context_ref] * len(inputs), *link_args, **link_kwargs)
        resolved_refs = []
        resolved_named_entities = []
        resolved_categories = []
        full_ne_doc = NEDoc(input_str)
        offset = 0
        for curr_input, linked_doc, curr_par_break in zip(inputs, linked_docs, paragraph_break_spans):
            resolved_refs += linked_doc.resolved_refs
            resolved_named_entities += linked_doc.resolved_named_entities
            resolved_categories += linked_doc.resolved_categories
            linked_doc.align_to_new_doc(full_ne_doc, offset)
            offset = curr_par_break[1]  # Update offset to the end of the current paragraph break
        return LinkedDoc(input_str, resolved_refs, resolved_named_entities, resolved_categories)

    def get_ner(self) -> LinkerEntityRecognizer:
        return self._ner

    def reset_ibid_history(self) -> None:
        """
        Reflecting this function out
        @return:
        """
        self._ref_resolver.reset_ibid_history()

    def _bulk_resolve_refs_and_cats(
        self, raw_refs, book_context_ref, thoroughness, reset_ibids=True
    ) -> tuple[list[ResolvedRef], list[ResolvedCategory]]:
        """
        First match categories, then resolve refs for anything that didn't match a category
        This prevents situations where a category is parsed as a ref using ibid (e.g. Talmud with context Berakhot 2a)
        @param raw_refs:
        @param book_context_ref:
        @param thoroughness:
        @param reset_ibids:
        @return:
        """
        if raw_refs:
            # drop NER false positives (e.g. "ראשונים") and strip glued discourse words (e.g. "בד' הרמב"ם")
            raw_refs = clean_raw_refs(raw_refs, raw_refs[0].lang)
        possibly_resolved_cats = self._cat_resolver.bulk_resolve(raw_refs)
        unresolved_raw_refs = [r.raw_entity for r in filter(lambda r: r.resolution_failed, possibly_resolved_cats)]
        resolved_cats = list(filter(lambda r: not r.resolution_failed, possibly_resolved_cats))
        # try to resolve only unresolved categories (unresolved_raw_refs) as refs:
        resolved_refs = self._ref_resolver.bulk_resolve(
            unresolved_raw_refs, book_context_ref, thoroughness, reset_ibids=reset_ibids
        )
        resolved_refs = reject_impossible_resolutions(resolved_refs)
        return resolved_refs, resolved_cats


"""
HELPER FUNCTIONS
"""


def _map_normal_output_to_original_input(
    normalizer: AbstractNormalizer, input: str, named_entities: list[RawNamedEntity]
) -> None:
    """
    Ref resolution ran on normalized input. Remap raw refs to original (non-normalized) input
    """
    unnorm_doc = NEDoc(input)
    mapping, subst_end_indices = normalizer.get_mapping_after_normalization(input)
    conv = normalizer.norm_to_unnorm_indices_with_mapping
    norm_inds = [named_entity.char_indices for named_entity in named_entities]
    unnorm_inds = conv(norm_inds, mapping, subst_end_indices)
    unnorm_part_inds = []
    for named_entity, (norm_raw_ref_start, _) in zip(named_entities, norm_inds):
        raw_ref_parts = named_entity.raw_ref_parts if isinstance(named_entity, RawRef) else []
        unnorm_part_inds += [
            conv(
                [[norm_raw_ref_start + i for i in part.char_indices] for part in raw_ref_parts],
                mapping,
                subst_end_indices,
            )
        ]
    for named_entity, temp_unnorm_inds, temp_unnorm_part_inds in zip(named_entities, unnorm_inds, unnorm_part_inds):
        named_entity.map_new_char_indices(unnorm_doc, temp_unnorm_inds)
        if isinstance(named_entity, RawRef):
            named_entity.map_new_part_char_indices(temp_unnorm_part_inds)


def _bulk_map_normal_output_to_original_input(
    normalizer: AbstractNormalizer, input_list: list[str], raw_ref_list_list: list[list[RawRef]]
):
    for temp_input, raw_ref_list in zip(input_list, raw_ref_list_list):
        _map_normal_output_to_original_input(normalizer, temp_input, raw_ref_list)


def _partition_raw_refs_and_named_entities(
    raw_refs_and_named_entities: list[RawNamedEntity],
) -> tuple[list[RawRef], list[RawNamedEntity]]:
    raw_refs = [ne for ne in raw_refs_and_named_entities if isinstance(ne, RawRef)]
    named_entities = [ne for ne in raw_refs_and_named_entities if not isinstance(ne, RawRef)]
    return raw_refs, named_entities


def _get_bulk_link_iterable(
    inputs: list[str],
    all_named_entities: list[list[RawNamedEntity]],
    book_context_refs: list[Ref | None] | None = None,
    verbose=False,
) -> Iterable[tuple[str, Ref, list[RawNamedEntity]]]:
    iterable = zip(inputs, book_context_refs, all_named_entities)
    if verbose:
        iterable = tqdm(iterable, total=len(book_context_refs))
    return iterable


def _remove_failures(*args):
    out = []
    for arg in args:
        out.append(list(filter(lambda x: not x.resolution_failed, arg)))
    return out


def _break_input_into_paragraphs(input_str: str) -> tuple[list[str], list[tuple[int, int]]]:
    """
    Breaks the input string into paragraphs based on new line characters.
    Returns a list of paragraphs and their corresponding spans.
    @param input_str: The input string to be broken into paragraphs.
    @return: A tuple containing a list of paragraphs and a list of spans.
    """
    import re

    paragraph_break_spans = [m.span() for m in re.finditer(r"\s*\n+\s*", input_str)]
    inputs = []
    offset = 0
    for start, end in paragraph_break_spans:
        inputs.append(input_str[offset:start])
        offset = end
    inputs.append(input_str[offset:])
    return inputs, paragraph_break_spans
