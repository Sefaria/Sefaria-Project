import re
import time
from collections.abc import Generator
from typing import Any, Optional, Union

import requests
import structlog
from ne_span import NamedEntityType, NEDoc, NESpan, RefPartType

from sefaria.helper.normalization import AbstractNormalizer, NormalizerComposer
from sefaria.model.linker.ref_part import RawNamedEntity, RawRef, RawRefPart
from sefaria.settings import GPU_SERVER_URL
from sefaria.system.exceptions import InputError

logger = structlog.get_logger(__name__)


def get_linker_normalizer(lang: str) -> NormalizerComposer:
    """
    The normalizer the linker applies to input text server-side. Must match ML Repo
    library_exporter.py:TextWalker's normalization (the models were trained on it). Module-level
    so other code (e.g. the linker editor, for NonUniqueTerm titles) can normalize identically.
    """
    normalizer_steps = ["unidecode", "fn-marker", "html", "double-space"]
    if lang == "he":
        normalizer_steps += ["maqaf", "cantillation"]
    return NormalizerComposer(normalizer_steps)


class LinkerEntityRecognizer:
    """
    Wrapper around AbstractNER
    Given AbstractNER for NER and Raw Ref parts, runs them and returns parsed RawNamedEntity including RawRefs.
    Currently, named entities include:
    - refs
    - people
    - groups of people
    """

    def __init__(self, lang: str):
        """

        @param lang: language that the Recognizer understands (based on how the models were trained)
        """
        self._lang = lang
        self._normalizer = self.__init_normalizer()

    def __init_normalizer(self) -> NormalizerComposer:
        return get_linker_normalizer(self._lang)

    @property
    def normalizer(self) -> AbstractNormalizer:
        return self._normalizer

    def bulk_recognize(self, inputs: list[str]) -> list[list[RawNamedEntity]]:
        """
        Return all RawNamedEntity's in `inputs`. If the entity is a citation, parse out the inner RawRefParts and create
        RawRefs.
        @param inputs: List of strings to search for named entities in.
        @return: 2D list of RawNamedEntity's. Includes RawRefs which are a subtype of RawNamedEntity
        """
        normalized_inputs = self._normalize_input(inputs)
        start_time = time.perf_counter()
        data = self._bulk_recognize_entities_api_request(normalized_inputs)
        elapsed_time = time.perf_counter() - start_time
        logger.info(
            "bulk_recognize GPU server post completed", elapsed_time=elapsed_time, num_inputs=len(normalized_inputs)
        )
        merged_entities = []
        for input_str, result in zip(normalized_inputs, data["results"]):
            raw_refs, non_citations = self._parse_recognize_response(input_str, result)
            merged_entities += [raw_refs + non_citations]
        return merged_entities

    def recognize(self, input_str: str) -> [list[RawRef], list[RawNamedEntity]]:
        normalized_input = self._normalize_input([input_str])[0]
        start_time = time.perf_counter()
        data = self._recognize_entities_api_request(normalized_input)
        elapsed_time = time.perf_counter() - start_time
        logger.info("recognize GPU server post completed", elapsed_time=elapsed_time)
        return self._parse_recognize_response(normalized_input, data)

    def _recognize_entities_api_request(self, input_str: str):
        resp = requests.post(f"{GPU_SERVER_URL}/recognize-entities", json={"text": input_str, "lang": self._lang})
        return self._parse_api_response(resp, "recognize-entities")

    def _bulk_recognize_entities_api_request(self, inputs: list[str]):
        resp = requests.post(f"{GPU_SERVER_URL}/bulk-recognize-entities", json={"texts": inputs, "lang": self._lang})
        return self._parse_api_response(resp, "bulk-recognize-entities")

    @staticmethod
    def _parse_api_response(resp: requests.Response, endpoint: str) -> dict:
        response_preview = (resp.text or "")[:500]
        if not resp.ok:
            raise InputError(
                f"Linker NER server error from {endpoint}: HTTP {resp.status_code}. Response: {response_preview}"
            )
        try:
            return resp.json()
        except requests.exceptions.JSONDecodeError:
            content_type = resp.headers.get("content-type", "")
            raise InputError(
                f"Linker NER server returned non-JSON from {endpoint}: HTTP {resp.status_code}, content-type '{content_type}'. Response: {response_preview}"
            )

    def _parse_recognize_response(self, input_str: str, data: dict) -> (list[RawRef], list[RawNamedEntity]):
        all_citations, non_citations = [], []
        all_raw_ref_parts = []
        doc = NEDoc(input_str)
        for raw_entity in data["entities"]:
            if NamedEntityType.span_label_to_enum(raw_entity["label"]) == NamedEntityType.CITATION:
                temp_cit, raw_ref_parts = self._deserialize_raw_ref(doc, raw_entity)
                all_citations.append(temp_cit)
                all_raw_ref_parts.append(raw_ref_parts)
            else:
                non_citations.append(self._deserialize_raw_named_entity(doc, raw_entity))
        raw_refs = self._bulk_make_raw_refs(all_citations, all_raw_ref_parts)
        return raw_refs, non_citations

    def _deserialize_raw_ref(self, doc: NEDoc, raw: dict) -> (RawNamedEntity, list[NESpan]):
        """
        Deserialize a RawRef from a dictionary representation.
        @param raw: Dictionary representation of the RawRef.
        @return: A RawRef object.
        """
        citation_entity = self._deserialize_raw_named_entity(doc, raw)
        span_doc = NEDoc(citation_entity.span.text)
        part_span_list = []
        for part in raw["parts"]:
            part_span = NESpan(span_doc, part["range"][0], part["range"][1], part["label"])
            part_span_list.append(part_span)
        return citation_entity, part_span_list

    @staticmethod
    def _deserialize_raw_named_entity(doc: NEDoc, raw: dict) -> RawNamedEntity:
        span = NESpan(doc, raw["range"][0], raw["range"][1], raw["label"])
        return RawNamedEntity(span, NamedEntityType.span_label_to_enum(raw["label"]))

    def _normalize_input(self, input: list[str]):
        """
        Normalize input text to match normalization that happened at training time
        """
        return [self._normalizer.normalize(s) for s in input]

    # TODO the following four functions are very loosely coupled to the LinkerEntityRecognizer and should be moved out
    def _bulk_make_raw_refs(
        self, named_entities: list[RawNamedEntity], raw_ref_part_spans: list[list[NESpan]]
    ) -> list[RawRef]:
        raw_refs = []
        if self._lang == "he":
            raw_ref_part_spans = [_split_merged_numbered_part_spans(part_spans) for part_spans in raw_ref_part_spans]
        dh_continuations = self._bulk_make_dh_continuations(named_entities, raw_ref_part_spans)
        for named_entity, part_span_list, temp_dh_continuations in zip(
            named_entities, raw_ref_part_spans, dh_continuations
        ):
            raw_refs += [self._make_raw_ref(named_entity.span, part_span_list, temp_dh_continuations)]
        return raw_refs

    def _make_raw_ref(self, span: NESpan, part_span_list: list[NESpan], dh_continuations: list[NESpan]) -> RawRef:
        raw_ref_parts = []
        for part_span, dh_continuation in zip(part_span_list, dh_continuations):
            part_type = RefPartType.span_label_to_enum(part_span.label)
            raw_ref_parts += [RawRefPart(part_type, part_span, dh_continuation)]
        return RawRef(span, self._lang, raw_ref_parts)

    @staticmethod
    def _bulk_make_dh_continuations(named_entities: list[RawNamedEntity], raw_ref_part_spans) -> list[list[NESpan]]:
        dh_continuations = []
        for ispan, (named_entity, part_span_list) in enumerate(zip(named_entities, raw_ref_part_spans)):
            temp_dh_continuations = []
            for ipart, part_span in enumerate(part_span_list):
                part_type = RefPartType.span_label_to_enum(part_span.label)
                dh_continuation = None
                if part_type == RefPartType.DH:
                    dh_continuation = LinkerEntityRecognizer._get_dh_continuation(
                        ispan, ipart, named_entities, part_span_list, named_entity.span, part_span
                    )
                temp_dh_continuations += [dh_continuation]
            dh_continuations += [temp_dh_continuations]
        return dh_continuations

    @staticmethod
    def _get_dh_continuation(
        ispan: int,
        ipart: int,
        named_entities: list[RawNamedEntity],
        part_span_list: list[NESpan],
        span: NESpan,
        part_span: NESpan,
    ) -> NESpan | None:
        # NOTE: part spans are relative to the citation's own text (see `_deserialize_raw_ref`), while `span` is
        # relative to the full input doc. Offsets must be converted before slicing the full doc.
        if ipart == len(part_span_list) - 1:
            curr_doc = span.doc
            span_start, _ = span.range
            _, part_span_end = part_span.range
            part_span_end_in_doc = span_start + part_span_end
            if ispan == len(named_entities) - 1:
                dh_cont = curr_doc.subspan(slice(part_span_end_in_doc, None))
            else:
                next_span_start, _ = named_entities[ispan + 1].span.range
                dh_cont = curr_doc.subspan(slice(part_span_end_in_doc, next_span_start))
        else:
            _, part_span_end = part_span.range
            next_part_span_start, _ = part_span_list[ipart + 1].range
            dh_cont = part_span.doc.subspan(slice(part_span_end, next_part_span_start))

        return dh_cont


_HEB_NUMERAL_TOKEN_RE = re.compile(r"^(?:\d+|ט[וז]|ת*[קרשת]?[יכלמנסעפצ]?[א-ט]?)$")
# words that spell a valid numeral but are section names / ibid markers ("רמז תתקנז" = remez 957, "שם" = ibid)
_NUMERAL_LOOKALIKE_WORDS = {"רמז", "שם"}


def _is_bare_hebrew_numeral_token(token: str) -> bool:
    """
    True if `token` is a bare (no geresh/gershayim) Hebrew numeral like "קסז" or "לו", or an arabic number.
    Tokens with punctuation are excluded on purpose: "מ' רלו", "פ"ג ה"ב" etc. are section-name abbreviations
    or are already handled by the address-type regexes.
    """
    return bool(token) and token not in _NUMERAL_LOOKALIKE_WORDS and _HEB_NUMERAL_TOKEN_RE.match(token) is not None


def _split_merged_numbered_part_spans(part_spans: list[NESpan]) -> list[NESpan]:
    """
    The NER model sometimes merges two consecutive bare numbers into one NUMBERED part, e.g. "וקסז ו" (siman 167
    seif 6) or "ולו א" (daf 36 amud a). Address types only parse one section per part, so such parts never resolve.
    Split them into one NUMBERED part per whitespace-separated token, matching how the model usually labels them.
    A leading vav ("and") on the first token is allowed.
    """
    if any(RefPartType.span_label_to_enum(part_span.label) == RefPartType.IBID for part_span in part_spans):
        # "רש"י שם צו א" resolves via ibid only while "צו א" stays one daf+amud part; keep NER's segmentation
        return part_spans
    out = []
    for part_span in part_spans:
        if RefPartType.span_label_to_enum(part_span.label) != RefPartType.NUMBERED:
            out.append(part_span)
            continue
        text = part_span.text
        token_matches = list(re.finditer(r"\S+", text))
        if len(token_matches) < 2:
            out.append(part_span)
            continue
        tokens = [m.group() for m in token_matches]
        first = tokens[0][1:] if tokens[0].startswith("ו") and len(tokens[0]) > 1 else tokens[0]
        if not all(_is_bare_hebrew_numeral_token(tok) for tok in [first] + tokens[1:]):
            out.append(part_span)
            continue
        start, _ = part_span.range
        for m in token_matches:
            out.append(NESpan(part_span.doc, start + m.start(), start + m.end(), part_span.label))
    return out
