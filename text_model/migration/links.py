"""Domain 4: link types, links and their ends, end details, passages, address aliases, parasha term anchors
(complete-model.md section 5; schema-reference.md tables `link_type`, `link`, `link_end`, `link_end_detail`, `anchor`,
`passage`, `address_alias`, and `term.anchor_id`).

Needs `works`, `structures` and `texts` (chunks and placements) loaded.

How the 5.2 million links are loaded (all steps are units with checkpoints, so `--resume` continues where a killed run
stopped):

1. `setup`, `address_aliases`, `passages`, `parasha_terms`: small sets (link types, `legacy_ref_data`, `passage`,
   `term.ref`).
2. `refs:<n>`: the distinct ref strings of the links (about 3 million, taken from Mongo in sorted order so that refs of
   one book are neighbours and the placement cache of `RefResolver` stays warm) are resolved once each and stored in a
   cache table `text_model_migration.link_ref` (ref -> chunk id, or the range/section/node to make an anchor from, or
   the reason it does not resolve). The cache is rebuilt by every run that is not `--resume`; it is a cache, so
   `--validate-only` writes it too. Resolving per link instead would cost about 3 ms per ref (placement loads), this
   costs 0.1 ms.
3. `prepare`: a full run empties `link_end_detail`, `link_end`, `link`, `link_source` (TRUNCATE, no CASCADE: it fails
   instead of touching other loaders' tables); a subset run (`--titles`, `--limit`) deletes the links that have an end
   in the subset's works and loads again every Mongo link with an end in them.
4. `links:<n>`: 50,000 Mongo links at a time in `_id` order: refs looked up in the cache, anchors created for ranges,
   sections and nodes (through `refs.AnchorWriter`, under its advisory lock), rows for `link`, `link_end`,
   `link_end_detail`, `link_source` (link id -> Mongo `_id`, for reports) written with COPY. The link-uniqueness
   trigger is disabled for the load (always switched back on at the end).
5. `dedupe`: `text_model_duplicate_links()`; of every group of links with the same two targets one is kept (non-auto
   before auto, typed before untyped, lowest link id), the others are deleted and reported.

Nothing is dropped silently: a link that cannot be migrated gets a problem code (see PROBLEM_CODES). A link whose end
does not resolve to a chunk or an anchor has no place in the schema (LINK_END needs exactly one of them) and is not
loaded: `link_end_unresolved`, counted by reason in the report.
"""

from __future__ import annotations

import json
import math
import re
import time
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

import psycopg2
import psycopg2.extras

from text_model.migration.base import SIDE_SCHEMA, Context, Json, copy_rows
from text_model.migration.refs import AnchorWriter, RefResolver, Resolved
from text_model.migration.works import is_full_run, scope_titles

DESCRIPTION = "link types, links and ends, end details, passages, address aliases, parasha term anchors"
ID_ENTITIES = ["passage"]
LINK_REF = f"{SIDE_SCHEMA}.link_ref"
LINK_SOURCE = f"{SIDE_SCHEMA}.link_source"
MAX_INT = 2**31 - 1

# ---------------------------------------------------------------------------------------------------------------------
# link types (complete-model.md section 5, Decided 43)
# ---------------------------------------------------------------------------------------------------------------------

# The 20 values kept after the merges. `dibur_hamatchil` and the seven small values are "not yet decided": kept.
KEPT_LINK_TYPES = [
    "commentary",
    "reference",
    "ein mishpat / ner mitsvah",
    "mesorat hashas",
    "targum",
    "quotation",
    "related",
    "super_commentary",
    "sifrei mitzvot",
    "midrash",
    "essay",
    "mishnah in talmud",
    "dibur_hamatchil",
    "allusion",
    "liturgy",
    "ellucidation",
    "parshanut",
    "explication",
    "summary",
    "law",
]
# merged-away spelling -> kept value (None: no type, a plain citation link). The write path (the add-connection box,
# import scripts) must map the same spellings on save; this table is that mapping.
LINK_TYPE_MERGES: dict[str, str | None] = {
    "": None,
    "none": None,
    "ein mishpat": "ein mishpat / ner mitsvah",
    "quotation_auto": "quotation",
    "quotation_auto_tanakh": "quotation",
    "related passage": "related",
    "super commentary": "super_commentary",
}


def merge_link_type(raw) -> tuple[str | None, str]:
    """(slug or None, status) for a Mongo `type` value. status: kept, merged, null, unknown, normalized (case or
    spaces differed from a known spelling), bad_type (not a string, becomes null)."""
    if not isinstance(raw, str):
        return None, "bad_type"
    if raw in LINK_TYPE_MERGES:
        slug = LINK_TYPE_MERGES[raw]
        return slug, "null" if slug is None else "merged"
    if raw in KEPT_LINK_TYPES:
        return raw, "kept"
    folded = raw.strip().lower()
    if folded in LINK_TYPE_MERGES:
        return LINK_TYPE_MERGES[folded], "normalized"
    if folded in KEPT_LINK_TYPES:
        return folded, "normalized"
    return raw, "unknown"


# ---------------------------------------------------------------------------------------------------------------------
# problem codes (stable)
# ---------------------------------------------------------------------------------------------------------------------

PROBLEM_CODES = {
    "link_bad_document": "error: refs is not a list of two strings; link not loaded",
    "link_end_unresolved": "error: an end resolves to no chunk or anchor (reason in detail); link not loaded",
    "unknown_field": "error: a field the loader does not know; the link is loaded without it",
    "unknown_link_type": "warning: a type value outside the 27 known spellings; kept as its own link_type",
    "bad_link_type": "warning: type is not a string; link_type null",
    "link_type_normalized": "info: a known type spelled with other case or spaces; mapped",
    "auto_coerced": "warning: `auto` was a string or int, coerced to a bool (counted; first rows listed)",
    "bad_auto_value": "warning: `auto` is not a bool, 'true'/'false' or 0/1; false",
    "bad_generated_by": "warning: generated_by is not a string; null",
    "bad_source_text_oid": "warning: source_text_oid is not an ObjectId or 24-hex string; found_in_edition_id null",
    "source_edition_not_found": "warning: source_text_oid names no migrated version and no recovery rule applies "
    "(found_in.py); found_in_edition_id null",
    "source_edition_recovered": "info: source_text_oid names no migrated version; the edition was recovered by a "
    "rule of found_in.py",
    "bad_score": "warning: score is not a finite number; null",
    "bad_inline_citation": "warning: inline_citation is not a bool; false",
    "bad_inline_reference": "warning: inline_reference is neither an object nor a string; null",
    "bad_char_level_data": "warning: charLevelData is not two dicts with integer offsets; no detail row",
    "char_level_edition_not_found": "warning: charLevelData names no migrated version; detail without edition",
    "char_offsets_converted": "info: HTML offsets converted to plain-text offsets",
    "char_offsets_<status>": "warning: offsets not converted, kept as they are: out_of_range (string edited after the "
    "link), inside_markup, in_dibbur_hamatchil, in_footnote, mismatch, bad_offsets, multi_string",
    "char_level_text_missing": "warning: the end's chunk has no text in the named edition; offsets kept as is",
    "bad_essay_fields": "warning: versions / displayedText of an essay link are not two items; no detail row",
    "essay_version_unresolved": "warning: an essay version title names no migrated version; selector kept, no edition",
    "highlighted_words_dropped": "warning: highlightedWords present (the model has no column); not migrated",
    "self_link": "info: both ends are the same target; migrated (Decided: self-links are loaded)",
    "duplicate_link_dropped": "warning: another link has the same two targets; this one deleted (kept id in detail)",
    "passage_unresolved": "error: full_ref resolves to no chunks; passage not loaded",
    "passage_unknown_type": "warning: type outside Mishnah/Sugya/passage/biblical-story; kept",
    "passage_duplicate_anchor": "error: another passage has the same anchor (PASSAGE.anchor_id is unique); not loaded",
    "passage_same_as_dropped": "warning: same_as present (no column); not migrated",
    "passage_bad_match_template": "error: a match template that is not a dict with term_slugs / scope; not loaded",
    "passage_unknown_linker_term": "error: a match template names a slug that is not a linker term; not loaded",
    "alias_work_not_migrated": "error: legacy_ref_data names an index that is not a work; aliases not loaded",
    "alias_bad_mapping": "error: mapping is not a dict of strings; not loaded",
    "alias_target_unresolved": "warning: new_address resolves to no chunk; alias kept",
    "term_ref_unresolved": "warning: a term ref (parasha) resolves to no chunk; anchor_id stays null",
    "term_not_loaded": "error: term of Mongo is not in the term table; anchor_id not set",
    "unit_failed": "error: framework: the unit raised",
}

KNOWN_LINK_FIELDS = {
    "_id",
    "type",
    "refs",
    "auto",
    "generated_by",
    "source_text_oid",
    "score",
    "inline_citation",
    "inline_reference",
    "charLevelData",
    "versions",
    "displayedText",
    # known, decided not to migrate (complete-model.md section 5, "Not migrated"):
    "expandedRefs0",
    "expandedRefs1",
    "availableLangs",
    "anchorText",
    "is_first_comment",
    "first_comment_indexes",
    "first_comment_section_ref",
    "highlightedWords",
}
# fields not asked for from Mongo (large or not migrated); the rest is read for the closed-set check
SKIPPED_PROJECTION = {"expandedRefs0": 0, "expandedRefs1": 0, "availableLangs": 0}
POSSIBLE_PASSAGE_TYPES = ["Mishnah", "Sugya", "passage", "biblical-story"]
HEX24 = re.compile(r"^[0-9a-fA-F]{24}$")


class Flagger:
    """Problem rows with run-wide counters; `caps` limits the rows written for noisy codes (the counter has the
    total)."""

    CAPS = {"auto_coerced": 1000, "self_link": 2000, "link_type_normalized": 200, "char_offsets_converted": 200}

    def __init__(self, ctx):
        self.ctx = ctx
        store = ctx.options.extra.setdefault("links_flag_counts", Counter())
        self.counts = store

    def __call__(self, code, key=None, detail=None, severity="error", entity="link"):
        self.counts[code] += 1
        self.ctx.stat(f"problem:{code}")
        cap = self.CAPS.get(code)
        if cap is None or self.counts[code] <= cap:
            self.ctx.problem(code, key, detail, entity=entity, severity=severity)


# ---------------------------------------------------------------------------------------------------------------------
# value coercions
# ---------------------------------------------------------------------------------------------------------------------


def coerce_auto(value) -> tuple[bool, str]:
    """(bool, status): `auto` is a bool in 98% of the documents; strings 'True'/'true', ints 0/1 are coerced and
    counted (status 'coerced'); anything else is False with status 'bad'; a bool is 'ok'."""
    if isinstance(value, bool):
        return value, "ok"
    if isinstance(value, int) and value in (0, 1):
        return bool(value), "coerced"
    if isinstance(value, str) and value.strip().lower() in ("true", "false"):
        return value.strip().lower() == "true", "coerced"
    if value is None:
        return False, "ok"
    return False, "bad"


def finite_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    return value


# ---------------------------------------------------------------------------------------------------------------------
# what the ref cache holds for an end
# ---------------------------------------------------------------------------------------------------------------------

LINK_REF_COLUMNS = [
    "ref",
    "work_id",
    "kind",
    "reason",
    "chunk_id",
    "structure_id",
    "node_id",
    "start_chunk_id",
    "end_chunk_id",
    "ordinal_lo",
    "ordinal_hi",
]


@dataclass
class EndInfo:
    ref: str
    work_id: int | None = None
    kind: str = "unresolved"
    reason: str | None = None
    chunk_id: int | None = None
    structure_id: int | None = None
    node_id: int | None = None
    start_chunk_id: int | None = None
    end_chunk_id: int | None = None
    ordinal_lo: int | None = None
    ordinal_hi: int | None = None

    @property
    def ok(self) -> bool:
        return self.kind in ("chunk", "range", "section", "node")

    def resolved(self) -> Resolved:
        return Resolved(
            kind=self.kind,
            tref=self.ref,
            work_id=self.work_id,
            structure_id=self.structure_id,
            node_id=self.node_id,
            chunk_id=self.chunk_id,
            start_chunk_id=self.start_chunk_id,
            end_chunk_id=self.end_chunk_id,
            ordinal_lo=self.ordinal_lo,
            ordinal_hi=self.ordinal_hi,
        )

    def target_key(self) -> str | None:
        """The identity of the target: `c<chunk>` or the anchor key (`r:<structure>:<start>:<end>`, `n:<node>`)."""
        if self.kind == "chunk":
            return f"c{self.chunk_id}"
        return AnchorWriter.key_and_row(self.resolved())[0]


def info_from_resolved(ref: str, r: Resolved) -> EndInfo:
    kind = r.kind
    reason = r.reason
    if kind == "sheet":
        kind, reason = "unresolved", "sheet_ref"
    return EndInfo(
        ref=ref,
        work_id=r.work_id,
        kind=kind,
        reason=reason,
        chunk_id=r.chunk_id,
        structure_id=r.structure_id,
        node_id=r.node_id,
        start_chunk_id=r.start_chunk_id,
        end_chunk_id=r.end_chunk_id,
        ordinal_lo=r.ordinal_lo,
        ordinal_hi=r.ordinal_hi,
    )


def link_ref_row(info: EndInfo) -> tuple:
    reason = info.reason[:200] if info.reason else None
    return (
        info.ref,
        info.work_id,
        info.kind,
        reason,
        info.chunk_id,
        info.structure_id,
        info.node_id,
        info.start_chunk_id,
        info.end_chunk_id,
        info.ordinal_lo,
        info.ordinal_hi,
    )


# ---------------------------------------------------------------------------------------------------------------------
# editions: source_text_oid and versions named by charLevelData / essay links
# ---------------------------------------------------------------------------------------------------------------------


class EditionLookup:
    """Version `_id` -> edition (through EDITION_WORK.public_id) and (index title, versionTitle, language) -> edition.
    Built from `edition_work` and the Mongo `texts` collection (title, versionTitle, language only)."""

    def __init__(
        self, by_public: dict[str, int], versions: dict[tuple, str], work_titles: dict[int, str] | None = None
    ):
        self.by_public = by_public
        self.by_title_lang = {}
        self.by_title = {}
        for (title, vt, lang), oid in versions.items():
            self.by_title_lang[(title, vt, lang)] = oid
            self.by_title.setdefault((title, vt), set()).add(oid)
        self.work_titles = work_titles or {}
        self.recovered: dict[str, tuple[int, str]] = {}  # dangling source_text_oid -> (edition_id, rule), found_in.py

    @classmethod
    def load(cls, ctx) -> EditionLookup:
        rows = ctx.execute("SELECT public_id, edition_id FROM edition_work")
        ctx.conn.rollback()
        versions = {}
        for d in ctx.mongo.texts.find({}, {"title": 1, "versionTitle": 1, "language": 1}):
            versions[(d.get("title"), d.get("versionTitle"), d.get("language"))] = str(d["_id"])
        work_titles = {v: k for k, v in ctx.ids.load("work").items()}
        return cls(dict(rows), versions, work_titles)

    def for_public_id(self, oid: str) -> int | None:
        return self.by_public.get(oid)

    def for_version(self, work_id, version_title, language) -> int | None:
        title = self.work_titles.get(work_id)
        if title is None:
            return None
        oid = self.by_title_lang.get((title, version_title, language))
        if oid is None and not language:
            candidates = self.by_title.get((title, version_title)) or set()
            oid = next(iter(candidates)) if len(candidates) == 1 else None
        return self.by_public.get(oid) if oid else None


# ---------------------------------------------------------------------------------------------------------------------
# one link: Mongo document + its two resolved ends -> a Prepared link
# ---------------------------------------------------------------------------------------------------------------------


@dataclass
class Detail:
    edition_id: int | None = None
    start_offset: int | None = None
    end_offset: int | None = None
    offset_unit: str | None = None
    edition_selector: str | None = None
    display_text_en: str | None = None
    display_text_he: str | None = None
    # the char offsets are MongoDB's HTML offsets, kept as stored: they could not be converted (Decided 57)
    offsets_not_converted: bool = False
    # kept to convert HTML offsets later (not stored)
    version_title: str | None = None
    language: str | None = None
    tref: str | None = None

    def empty(self) -> bool:
        return all(
            getattr(self, f) is None
            for f in (
                "edition_id",
                "start_offset",
                "end_offset",
                "offset_unit",
                "edition_selector",
                "display_text_en",
                "display_text_he",
            )
        )


@dataclass
class Prepared:
    mongo_id: str
    link_type: str | None
    is_auto_generated: bool
    generated_by: str | None
    score: Any
    is_inline_citation: bool
    inline_marker: Any
    found_in_edition_id: int | None
    ends: list  # two EndInfo
    details: list  # two Detail or None
    # filled by the batch writer
    anchor_ids: list = field(default_factory=lambda: [None, None])

    def pair_key(self) -> tuple:
        return tuple(sorted(e.target_key() for e in self.ends))

    def preference(self) -> tuple:
        """Lower wins among links with the same two targets: a hand-made link before an automatic one, a typed one
        before an untyped one."""
        return (self.is_auto_generated, self.link_type is None)


def prepare_link(doc: dict, infos: list, flag: Flagger, editions: EditionLookup | None, ctx=None) -> Prepared | None:
    """Everything about one link except ids; None when the link cannot be loaded (the problem has been flagged).
    `infos` are the two EndInfo of `refs`, already known to resolve."""
    key = str(doc["_id"])
    if ctx is None:
        ctx = flag.ctx
    ctx_stat = ctx.stat
    ctx.check_known_fields(doc, KNOWN_LINK_FIELDS, "link", key)

    slug, status = merge_link_type(doc.get("type"))
    if status == "bad_type":
        flag("bad_link_type", key, {"type": repr(doc.get("type"))}, "warning")
    elif status == "unknown":
        flag("unknown_link_type", key, {"type": doc.get("type")}, "warning")
    elif status == "normalized":
        flag("link_type_normalized", key, {"type": doc.get("type"), "mapped_to": slug}, "info")
    ctx_stat(f"type:{doc.get('type')!r}->{slug!r}")

    is_auto, auto_status = coerce_auto(doc.get("auto"))
    if auto_status == "coerced":
        flag("auto_coerced", key, {"auto": repr(doc.get("auto")), "to": is_auto}, "warning")
    elif auto_status == "bad":
        flag("bad_auto_value", key, {"auto": repr(doc.get("auto"))}, "warning")

    generated_by = doc.get("generated_by")
    if generated_by is not None and not isinstance(generated_by, str):
        flag("bad_generated_by", key, {"generated_by": repr(generated_by)}, "warning")
        generated_by = None

    found = None
    oid = doc.get("source_text_oid")
    if oid is not None:
        oid_s = str(oid)
        if not HEX24.match(oid_s):
            flag("bad_source_text_oid", key, {"source_text_oid": repr(oid)}, "warning")
        else:
            found = editions.for_public_id(oid_s.lower()) if editions else None
            if found is None and editions is not None:
                recovered = editions.recovered.get(oid_s.lower())
                if recovered is not None:
                    found = recovered[0]
                    flag("source_edition_recovered", key, {"source_text_oid": oid_s, "rule": recovered[1]}, "info")
            if found is None:
                flag("source_edition_not_found", key, {"source_text_oid": oid_s}, "warning")

    score = None
    if "score" in doc:
        score = finite_number(doc["score"])
        if score is None:
            flag("bad_score", key, {"score": repr(doc["score"])}, "warning")

    is_inline = False
    if doc.get("inline_citation") is not None:
        if isinstance(doc["inline_citation"], bool):
            is_inline = doc["inline_citation"]
        else:
            flag("bad_inline_citation", key, {"inline_citation": repr(doc["inline_citation"])}, "warning")

    marker = None
    if "inline_reference" in doc and doc["inline_reference"] is not None:
        if isinstance(doc["inline_reference"], (dict, str)):
            marker = doc["inline_reference"]
        else:
            flag("bad_inline_reference", key, {"inline_reference": repr(doc["inline_reference"])[:200]}, "warning")

    if doc.get("highlightedWords"):
        flag("highlighted_words_dropped", key, {"highlightedWords": repr(doc["highlightedWords"])[:200]}, "warning")
    if doc.get("anchorText"):
        ctx_stat("anchor_text_dropped")

    details = build_details(doc, infos, flag, editions, key)

    if infos[0].target_key() == infos[1].target_key():
        flag("self_link", key, {"refs": doc["refs"]}, "info")

    return Prepared(
        mongo_id=key,
        link_type=slug,
        is_auto_generated=is_auto,
        generated_by=generated_by,
        score=score,
        is_inline_citation=is_inline,
        inline_marker=marker,
        found_in_edition_id=found,
        ends=infos,
        details=details,
    )


def _int_offset(v):
    if isinstance(v, bool) or not isinstance(v, int) or v < 0 or v > MAX_INT:
        return None
    return v


def build_details(doc, infos, flag: Flagger, editions: EditionLookup | None, key: str) -> list:
    """link_end_detail content per end: charLevelData (edition + offsets), essay versions / displayedText."""
    details: list[Detail | None] = [None, None]
    cld = doc.get("charLevelData")
    if cld is not None:
        if not (isinstance(cld, list) and len(cld) == 2 and all(isinstance(x, dict) for x in cld)):
            flag("bad_char_level_data", key, {"charLevelData": repr(cld)[:300]}, "warning")
        else:
            for pos, cd in enumerate(cld):
                d = Detail(version_title=cd.get("versionTitle"), language=cd.get("language"), tref=doc["refs"][pos])
                has_char = "startChar" in cd or "endChar" in cd
                has_word = "startWord" in cd or "endWord" in cd
                if has_char and has_word:
                    flag(
                        "bad_char_level_data", key, {"charLevelData": repr(cd)[:300], "why": "char and word"}, "warning"
                    )
                    continue
                unit = "char" if has_char else "word" if has_word else None
                start = _int_offset(cd.get("startChar" if has_char else "startWord"))
                end = _int_offset(cd.get("endChar" if has_char else "endWord"))
                if unit is None or start is None or end is None:
                    flag("bad_char_level_data", key, {"charLevelData": repr(cd)[:300]}, "warning")
                    continue
                d.offset_unit, d.start_offset, d.end_offset = unit, start, end
                vt = cd.get("versionTitle")
                if isinstance(vt, str) and editions is not None:
                    d.edition_id = editions.for_version(infos[pos].work_id, vt, cd.get("language"))
                if d.edition_id is None:
                    flag(
                        "char_level_edition_not_found",
                        key,
                        {"end": pos, "versionTitle": vt, "language": cd.get("language")},
                        "warning",
                    )
                details[pos] = d
    versions = doc.get("versions")
    shown = doc.get("displayedText")
    if versions is not None or shown is not None:
        if not (
            isinstance(versions, list)
            and isinstance(shown, list)
            and len(versions) == 2
            and len(shown) == 2
            and all(isinstance(v, dict) for v in versions)
            and all(isinstance(v, dict) for v in shown)
        ):
            flag(
                "bad_essay_fields",
                key,
                {"versions": repr(versions)[:200], "displayedText": repr(shown)[:200]},
                "warning",
            )
        else:
            for pos in (0, 1):
                d = details[pos] or Detail(tref=doc["refs"][pos])
                title = versions[pos].get("title")
                d.edition_selector = title if isinstance(title, str) else None
                d.display_text_en = shown[pos].get("en")
                d.display_text_he = shown[pos].get("he")
                if isinstance(title, str) and title not in ("ALL", "NONE") and editions is not None:
                    eid = editions.for_version(infos[pos].work_id, title, versions[pos].get("language"))
                    if eid is None:
                        flag("essay_version_unresolved", key, {"end": pos, "title": title}, "warning")
                    elif d.edition_id is None:
                        d.edition_id = eid
                details[pos] = d
    return [None if d is None or d.empty() else d for d in details]


def dedupe_prepared(items: list[Prepared], flag: Flagger) -> list[Prepared]:
    """Within a batch: of links with the same two targets keep the preferred one (first among equals)."""
    best: dict[tuple, Prepared] = {}
    for p in items:
        k = p.pair_key()
        cur = best.get(k)
        if cur is None or p.preference() < cur.preference():
            best[k] = p
    kept = []
    for p in items:
        k = p.pair_key()
        if best[k] is p:
            kept.append(p)
            continue
        flag(
            "duplicate_link_dropped",
            p.mongo_id,
            {
                "kept": best[k].mongo_id,
                "targets": list(k),
                "where": "batch",
                "type": p.link_type,
                "auto": p.is_auto_generated,
            },
            "warning",
        )
    return kept


# ---------------------------------------------------------------------------------------------------------------------
# side tables
# ---------------------------------------------------------------------------------------------------------------------

SIDE_SQL = f"""
CREATE UNLOGGED TABLE IF NOT EXISTS {LINK_REF} (
    ref text PRIMARY KEY, work_id integer, kind text NOT NULL, reason text, chunk_id integer, structure_id integer,
    node_id integer, start_chunk_id integer, end_chunk_id integer, ordinal_lo bigint, ordinal_hi bigint);
CREATE TABLE IF NOT EXISTS {LINK_SOURCE} (link_id integer PRIMARY KEY, mongo_id text NOT NULL);
"""


def ensure_side_tables(ctx: Context):
    with ctx.problem_conn.cursor() as cur:
        cur.execute(SIDE_SQL)


# ---------------------------------------------------------------------------------------------------------------------
# scope
# ---------------------------------------------------------------------------------------------------------------------


@dataclass
class Scope:
    full: bool
    titles: list[str]
    work_ids: set[int]
    query: dict | None  # Mongo filter for the links with an end in the scope; None = every link

    def has_work(self, work_id) -> bool:
        return self.full or work_id in self.work_ids


def scope_signature(scope: Scope) -> str:
    """Identifies the scope of a run, so that `--resume` does not continue the checkpoints of a run over other works."""
    import hashlib

    payload = "all" if scope.full else json.dumps(sorted(scope.titles), ensure_ascii=False)
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:12]


def make_scope(ctx: Context) -> Scope:
    titles = scope_titles(ctx)
    if is_full_run(ctx):
        return Scope(True, titles, set(), None)
    work_ids = {ctx.ids.get("work", t) for t in titles} - {None}
    if not titles:
        return Scope(False, titles, work_ids, {"_id": None})
    alt = "|".join(re.escape(t) for t in titles)
    rx = {"$regex": rf"^(?:{alt})(?:[ ,:.]|$)"}
    return Scope(False, titles, work_ids, {"$or": [{"refs.0": rx}, {"refs.1": rx}]})


# ---------------------------------------------------------------------------------------------------------------------
# unit: setup (link types)
# ---------------------------------------------------------------------------------------------------------------------


def ensure_link_types(cur, slugs) -> dict[str, int]:
    """slug -> link_type_id for every slug, creating the missing ones."""
    slugs = [s for s in dict.fromkeys(slugs) if s is not None]
    if slugs:
        psycopg2.extras.execute_values(
            cur,
            "INSERT INTO link_type (slug) VALUES %s ON CONFLICT (slug) DO NOTHING",
            [(s,) for s in slugs],
        )
    cur.execute("SELECT slug, link_type_id FROM link_type")
    return dict(cur.fetchall())


def load_setup(ctx: Context, unit, payload) -> int:
    with ctx.conn.cursor() as cur:
        types = ensure_link_types(cur, KEPT_LINK_TYPES)
    return len(types)


# ---------------------------------------------------------------------------------------------------------------------
# unit: address aliases
# ---------------------------------------------------------------------------------------------------------------------


def load_aliases(ctx: Context, unit, payload) -> int:
    scope: Scope = payload
    resolver = ctx.options.extra.setdefault("resolver", RefResolver(ctx))
    flag = Flagger(ctx)
    total = 0
    for doc in ctx.mongo.legacy_ref_data.find({}):
        title = doc.get("index_title")
        key = str(title)
        ctx.check_known_fields(doc, {"index_title", "data"}, "address_alias", key)
        work_id = ctx.ids.get("work", title) if isinstance(title, str) else None
        if work_id is None:
            flag("alias_work_not_migrated", key, {"index_title": repr(title)}, "error", "address_alias")
            continue
        if not scope.has_work(work_id):
            continue
        data = doc.get("data")
        mapping = data.get("mapping") if isinstance(data, dict) else None
        if isinstance(data, dict):
            ctx.check_known_fields(data, {"mapping"}, "address_alias", key)
        if not isinstance(mapping, dict) or not all(isinstance(v, str) for v in mapping.values()):
            flag(
                "alias_bad_mapping",
                key,
                {"data_keys": list(data) if isinstance(data, dict) else repr(data)},
                "error",
                "address_alias",
            )
            continue
        rows = []
        unresolved = Counter()
        for old, new in mapping.items():
            rows.append((work_id, old, new))
            first = new.split("-")[0]
            r = resolver.resolve(first)
            if not r.ok:
                unresolved[r.reason or r.kind] += 1
                if sum(unresolved.values()) <= 20:
                    flag(
                        "alias_target_unresolved",
                        key,
                        {"old": old, "new": new, "reason": r.reason},
                        "warning",
                        "address_alias",
                    )
                else:
                    flag.counts["alias_target_unresolved"] += 1
                    ctx.stat("problem:alias_target_unresolved")
        ctx.execute("DELETE FROM address_alias WHERE work_id = %s", (work_id,))
        total += ctx.copy("address_alias", ["work_id", "old_address", "new_address"], rows)
        for reason, n in unresolved.items():
            ctx.stat(f"alias_target_unresolved:{reason}", n)
    return total


# ---------------------------------------------------------------------------------------------------------------------
# unit: passages
# ---------------------------------------------------------------------------------------------------------------------


def as_anchor_resolution(r: Resolved) -> Resolved | None:
    """A chunk is a one-segment range for an anchor (passages are always anchors)."""
    if r.kind == "chunk":
        return Resolved(
            "range",
            tref=r.tref,
            work_id=r.work_id,
            structure_id=r.structure_id,
            start_chunk_id=r.chunk_id,
            end_chunk_id=r.chunk_id,
            ordinal_lo=r.ordinal_lo,
            ordinal_hi=r.ordinal_hi,
        )
    if r.kind in ("range", "section", "node"):
        return r
    return None


def load_passages(ctx: Context, unit, payload) -> int:
    scope: Scope = payload
    resolver = ctx.options.extra.setdefault("resolver", RefResolver(ctx))
    anchors = AnchorWriter(ctx)
    flag = Flagger(ctx)
    linker_slugs = {row[0] for row in ctx.execute("SELECT slug FROM linker_term")}
    passages, templates, seen_anchor = [], [], {}
    docs = ctx.mongo.passage.find({}).sort("_id", 1)
    for doc in docs:
        key = str(doc["_id"])
        ctx.check_known_fields(
            doc, {"full_ref", "type", "ref_list", "same_as", "source", "match_templates"}, "passage", key
        )
        r = resolver.resolve(doc.get("full_ref"))
        ar = as_anchor_resolution(r)
        if ar is None:
            flag("passage_unresolved", key, {"full_ref": doc.get("full_ref"), "reason": r.reason}, "error", "passage")
            continue
        if not scope.has_work(r.work_id):
            continue
        if doc.get("same_as"):
            flag("passage_same_as_dropped", key, {"same_as": repr(doc["same_as"])[:200]}, "warning", "passage")
        ptype = doc.get("type")
        if ptype not in POSSIBLE_PASSAGE_TYPES:
            flag("passage_unknown_type", key, {"type": repr(ptype)}, "warning", "passage")
        anchor_id = anchors.get_or_create(ar)
        if anchor_id in seen_anchor:
            flag(
                "passage_duplicate_anchor",
                key,
                {"full_ref": doc["full_ref"], "kept": seen_anchor[anchor_id]},
                "error",
                "passage",
            )
            continue
        seen_anchor[anchor_id] = key
        passage_id = ctx.ids.get_or_create("passage", key)
        passages.append((passage_id, anchor_id, ptype, doc.get("source")))
        for i, mt in enumerate(doc.get("match_templates") or []):
            slugs = mt.get("term_slugs") if isinstance(mt, dict) else None
            scope_value = mt.get("scope") if isinstance(mt, dict) else None
            if (
                not isinstance(slugs, list)
                or not slugs
                or not all(isinstance(s, str) for s in slugs)
                or scope_value not in (None, "alone", "any")
            ):
                flag("passage_bad_match_template", key, {"match_template": repr(mt)[:200]}, "error", "passage")
                continue
            if isinstance(mt, dict):
                ctx.check_known_fields(mt, {"term_slugs", "scope"}, "match_template", key)
            missing = [s for s in slugs if s not in linker_slugs]
            if missing:
                flag("passage_unknown_linker_term", key, {"slugs": missing}, "error", "passage")
                continue
            templates.append((passage_id, i, scope_value, slugs))
    ids = [p[0] for p in passages]
    if scope.full:
        ctx.execute("DELETE FROM match_template WHERE passage_id IS NOT NULL")
        ctx.execute("DELETE FROM passage")
    else:
        ctx.execute("DELETE FROM match_template WHERE passage_id = ANY(%s)", (ids,))
        ctx.execute("DELETE FROM passage WHERE passage_id = ANY(%s)", (ids,))
    ctx.copy("passage", ["passage_id", "anchor_id", "type", "source_name"], passages)
    ctx.copy("match_template", ["passage_id", "position", "match_scope", "term_slugs"], templates)
    ctx.stat("passage_match_templates", len(templates))
    return len(passages)


# ---------------------------------------------------------------------------------------------------------------------
# unit: parasha term anchors
# ---------------------------------------------------------------------------------------------------------------------


def load_term_anchors(ctx: Context, unit, payload) -> int:
    resolver = ctx.options.extra.setdefault("resolver", RefResolver(ctx))
    anchors = AnchorWriter(ctx)
    flag = Flagger(ctx)
    updates = []
    for doc in ctx.mongo.term.find({"ref": {"$exists": True}}, {"name": 1, "ref": 1}):
        name = doc.get("name")
        term_id = ctx.ids.get("term", name)
        if term_id is None:
            flag("term_not_loaded", name, None, "error", "term")
            continue
        r = resolver.resolve(doc["ref"])
        ar = as_anchor_resolution(r)
        if ar is None:
            flag("term_ref_unresolved", name, {"ref": doc["ref"], "reason": r.reason}, "warning", "term")
            continue
        updates.append((term_id, anchors.get_or_create(ar)))
    if updates:
        ctx.execute_values(
            "UPDATE term SET anchor_id = v.a FROM (VALUES %s) AS v(t, a) WHERE term.term_id = v.t",
            updates,
            template="(%s::integer, %s::integer)",
        )
    return len(updates)


# ---------------------------------------------------------------------------------------------------------------------
# phase 1: resolve the distinct ref strings of the links into the cache
# ---------------------------------------------------------------------------------------------------------------------


def distinct_refs(ctx: Context, scope: Scope, after: str | None):
    pipeline = []
    if scope.query is not None:
        pipeline.append({"$match": scope.query})
    pipeline += [{"$project": {"refs": 1, "_id": 0}}, {"$unwind": "$refs"}, {"$group": {"_id": "$refs"}}]
    if after is not None:
        pipeline.append({"$match": {"_id": {"$gt": after}}})
    pipeline.append({"$sort": {"_id": 1}})
    for d in ctx.mongo.links.aggregate(pipeline, allowDiskUse=True):
        if isinstance(d["_id"], str):
            yield d["_id"]


def resolve_refs_unit(ctx: Context, unit, refs: list[str]) -> int:
    resolver = ctx.options.extra.setdefault("resolver", RefResolver(ctx))
    rows = []
    for ref in refs:
        try:
            r = resolver.resolve(ref)
        except Exception as exc:  # a ref that breaks Sefaria's parser must not stop 3 million others
            r = Resolved("unresolved", ref, f"resolver_error: {type(exc).__name__}")
        rows.append(link_ref_row(info_from_resolved(ref, r)))
    ctx.conn.rollback()  # the resolver only reads; end its transaction
    with ctx.problem_conn.cursor() as cur:  # the cache is written on the autocommit connection
        cur.execute(f"DELETE FROM {LINK_REF} WHERE ref = ANY(%s)", (refs,))
        copy_rows(cur, LINK_REF, LINK_REF_COLUMNS, rows, 100000)
    ctx.unit_counts = {"last": refs[-1], "refs": len(refs), "scope": scope_signature(ctx.options.extra["links_scope"])}
    kinds = Counter(r[2] for r in rows)
    for k, n in kinds.items():
        ctx.stat(f"ref_kind:{k}", n)
    for r in rows:
        if r[2] == "unresolved":
            ctx.stat(f"ref_unresolved:{(r[3] or '').split(':')[0]}")
    return len(rows)


def last_done_unit(ctx: Context, prefix: str, signature: str | None = None):
    """(unit key, detail dict) of the last done unit whose key starts with `prefix`, from the checkpoints; None when
    that unit belongs to a run over another scope (`signature`)."""
    with ctx.problem_conn.cursor() as cur:
        cur.execute(
            f"SELECT unit, detail FROM {SIDE_SCHEMA}.checkpoint WHERE domain = %s AND status = 'done' "
            "AND unit LIKE %s ORDER BY unit DESC LIMIT 1",
            (ctx.domain, prefix + "%"),
        )
        row = cur.fetchone()
    if not row:
        return None, {}
    try:
        detail = json.loads(row[1] or "{}")
    except ValueError:
        detail = {}
    if signature is not None and detail.get("scope") != signature:
        return None, {}
    return row[0], detail


def run_resolve_phase(ctx: Context, scope: Scope):
    start_index, after = 0, None
    if ctx.options.resume:
        unit, detail = last_done_unit(ctx, "refs:", scope_signature(scope))
        if unit:
            start_index, after = int(unit.split(":")[1]) + 1, detail.get("last")
            ctx.log(f"resuming refs after unit {unit}")
    n = ctx.options.batch_size

    def batches():
        index, buf = start_index, []
        for ref in distinct_refs(ctx, scope, after):
            buf.append(ref)
            if len(buf) >= n:
                yield f"refs:{index:07d}", buf
                index, buf = index + 1, []
        if buf:
            yield f"refs:{index:07d}", buf

    ctx.run_units(batches(), resolve_refs_unit, total=None, label="ref batches")


# ---------------------------------------------------------------------------------------------------------------------
# phase 2: links
# ---------------------------------------------------------------------------------------------------------------------


def lookup_refs(ctx: Context, refs: set[str]) -> dict[str, EndInfo]:
    out = {}
    if not refs:
        return out
    cols = ", ".join(LINK_REF_COLUMNS)
    with ctx.conn.cursor() as cur:
        cur.execute(f"SELECT {cols} FROM {LINK_REF} WHERE ref = ANY(%s)", (list(refs),))
        for row in cur.fetchall():
            out[row[0]] = EndInfo(*row)
    missing = [r for r in refs if r not in out]
    if missing:  # not in the cache (data changed since the resolve phase): resolve now and remember
        resolver = ctx.options.extra.setdefault("resolver", RefResolver(ctx))
        rows = []
        for ref in missing:
            try:
                r = resolver.resolve(ref)
            except Exception as exc:
                r = Resolved("unresolved", ref, f"resolver_error: {type(exc).__name__}")
            info = info_from_resolved(ref, r)
            out[ref] = info
            rows.append(link_ref_row(info))
        ctx.stat("refs_resolved_late", len(rows))
        with ctx.problem_conn.cursor() as cur:
            cur.execute(f"DELETE FROM {LINK_REF} WHERE ref = ANY(%s)", (missing,))
            copy_rows(cur, LINK_REF, LINK_REF_COLUMNS, rows, 100000)
    return out


def classify_batch(ctx, scope: Scope, docs: list[dict], infos: dict, editions, flag: Flagger) -> list[Prepared]:
    prepared = []
    for doc in docs:
        key = str(doc["_id"])
        refs = doc.get("refs")
        if not (isinstance(refs, list) and len(refs) == 2 and all(isinstance(r, str) for r in refs)):
            flag("link_bad_document", key, {"refs": repr(refs)[:300]}, "error")
            ctx.stat("links_skipped:bad_document")
            continue
        ends = [infos[refs[0]], infos[refs[1]]]
        if not scope.full and not any(e.work_id in scope.work_ids for e in ends):
            ctx.stat("links_out_of_scope")
            continue
        bad = [(i, e) for i, e in enumerate(ends) if not e.ok]
        if bad:
            flag(
                "link_end_unresolved",
                key,
                {"refs": refs, "ends": [{"end": i, "reason": e.reason} for i, e in bad]},
                "error",
            )
            for i, e in bad:
                ctx.stat(f"links_skipped_end:{(e.reason or e.kind).split(':')[0]}")
            ctx.stat("links_skipped:end_unresolved")
            continue
        p = prepare_link(doc, ends, flag, editions, ctx)
        if p is not None:
            prepared.append(p)
    return prepared


def fetch_strings(ctx, pairs: set) -> dict:
    """(chunk_id, edition_id) -> (status, html, plain_text, dibbur-hamatchil prefix length): the stored string rebuilt
    to its HTML from the markup rows (the offsets of charLevelData count characters of that HTML). status is `ok`, or
    `multi_string` for a chunk-edition made of several strings."""
    from text_model.migration.dh_candidates import dh_rules, source_html
    from text_model.migration.roundtrip import load_parsed

    out = {}
    if not pairs:
        return out
    chunks = sorted({c for c, _ in pairs})
    editions = sorted({e for _, e in pairs})
    with ctx.conn.cursor() as cur:
        cur.execute(
            "SELECT ce.chunk_id, ce.edition_id, ce.string_ids, c.work_id FROM chunk_edition ce JOIN chunk c USING (chunk_id) "
            "WHERE ce.chunk_id = ANY(%s) AND ce.edition_id = ANY(%s)",
            (chunks, editions),
        )
        rows = [r for r in cur.fetchall() if (r[0], r[1]) in pairs]
        rules = dh_rules(
            lambda sql, params: (cur.execute(sql, params), cur.fetchall())[1], "ew.edition_id = ANY(%s)", (editions,)
        )
    parsed = load_parsed(ctx, [i for _, _, ids, _ in rows for i in ids])
    for chunk, edition, ids, work in rows:
        if len(ids) != 1:
            out[(chunk, edition)] = ("multi_string", None, None, 0)
            continue
        p = parsed[ids[0]]
        html, prefix = source_html(
            p, rules.get((edition, work))
        )  # dash-form splits: the Mongo source, not the bold render
        out[(chunk, edition)] = ("ok", html, p.plain_text, prefix)
    return out


def convert_char_offsets(ctx, prepared: list[Prepared], flag: Flagger, fetch=None):
    """Char offsets of charLevelData count characters of the stored segment string including its HTML. They are
    converted to offsets into STRING.plain_text with `offsets.convert_offsets` (the rule of Decided 46 for ref-topic
    links), after rebuilding the HTML of the string from the markup rows. A string with no markup is its own plain
    text (offsets unchanged). Offsets that cannot be converted (past the end of the string: it was edited after the
    link was written; inside a tag, the dibbur hamatchil or a footnote) are kept as they are and flagged
    `char_offsets_<status>`; a chunk with no string in the named edition is `char_level_text_missing`. Both are
    marked `offsets_not_converted` (LINK_END_DETAIL; Decided 57), so the read path serves them as stored."""
    from text_model.migration.offsets import convert_offsets

    pending = []
    for p in prepared:
        for pos, d in enumerate(p.details):
            if d is not None and d.offset_unit == "char" and d.edition_id is not None and p.ends[pos].kind == "chunk":
                pending.append((p, pos, d))
    if not pending:
        return
    strings = (fetch or fetch_strings)(ctx, {(p.ends[pos].chunk_id, d.edition_id) for p, pos, d in pending})
    for p, pos, d in pending:
        key = p.mongo_id
        entry = strings.get((p.ends[pos].chunk_id, d.edition_id))
        if entry is None:
            flag("char_level_text_missing", key, {"end": pos, "ref": d.tref, "edition_id": d.edition_id}, "warning")
            d.offsets_not_converted = True
            continue
        status, html, plain, prefix = entry
        if status != "ok":
            flag(f"char_offsets_{status}", key, {"end": pos, "ref": d.tref}, "warning")
            d.offsets_not_converted = True
            continue
        if html == plain and not prefix:
            if d.end_offset > len(html):
                flag(
                    "char_offsets_out_of_range",
                    key,
                    {"end": pos, "ref": d.tref, "offsets": [d.start_offset, d.end_offset], "length": len(html)},
                    "warning",
                )
                d.offsets_not_converted = True
            else:
                ctx.stat("char_offsets_plain_equal")
            continue
        res = convert_offsets(html, plain, prefix, d.start_offset, d.end_offset)
        if res.status != "ok":
            flag(
                f"char_offsets_{res.status}",
                key,
                {"end": pos, "ref": d.tref, "offsets": [d.start_offset, d.end_offset], "length": len(html)},
                "warning",
            )
            d.offsets_not_converted = True
            continue
        if (res.plain_start, res.plain_end) != (d.start_offset, d.end_offset):
            flag(
                "char_offsets_converted",
                key,
                {"end": pos, "from": [d.start_offset, d.end_offset], "to": [res.plain_start, res.plain_end]},
                "info",
            )
            d.start_offset, d.end_offset = res.plain_start, res.plain_end
        else:
            ctx.stat("char_offsets_checked_unchanged")


LINK_COLUMNS = [
    "link_id",
    "link_type_id",
    "is_auto_generated",
    "generated_by",
    "score",
    "is_inline_citation",
    "inline_marker",
    "display_rule",
    "found_in_edition_id",
]
END_COLUMNS = ["link_end_id", "link_id", "position", "role", "anchor_id", "chunk_id"]
DETAIL_COLUMNS = [
    "link_end_id",
    "edition_id",
    "start_offset",
    "end_offset",
    "offset_unit",
    "edition_selector",
    "display_text_en",
    "display_text_he",
    "offsets_not_converted",
]


def write_batch(ctx: Context, prepared: list[Prepared], type_ids: dict) -> int:
    """Anchors for the ranges, then COPY of link, link_end, link_end_detail, link_source."""
    if not prepared:
        return 0
    anchors = AnchorWriter(ctx)
    needs = [(p, pos) for p in prepared for pos in (0, 1) if p.ends[pos].kind != "chunk"]
    ids = anchors.get_or_create_many([p.ends[pos].resolved() for p, pos in needs])
    for (p, pos), aid in zip(needs, ids):
        p.anchor_ids[pos] = aid
    link_ids = ctx.ids.allocate("link", len(prepared))
    end_ids = ctx.ids.allocate("link_end", 2 * len(prepared))
    links, ends, details, sources = [], [], [], []
    for i, p in enumerate(prepared):
        lid = link_ids[i]
        links.append(
            (
                lid,
                type_ids.get(p.link_type) if p.link_type is not None else None,
                p.is_auto_generated,
                p.generated_by,
                p.score,
                p.is_inline_citation,
                None if p.inline_marker is None else Json(p.inline_marker),
                None,
                p.found_in_edition_id,
            )
        )
        sources.append((lid, p.mongo_id))
        for pos in (0, 1):
            eid = end_ids[2 * i + pos]
            e = p.ends[pos]
            ends.append((eid, lid, pos, None, p.anchor_ids[pos], e.chunk_id if e.kind == "chunk" else None))
            d = p.details[pos]
            if d is not None:
                details.append(
                    (
                        eid,
                        d.edition_id,
                        d.start_offset,
                        d.end_offset,
                        d.offset_unit,
                        d.edition_selector,
                        d.display_text_en,
                        d.display_text_he,
                        d.offsets_not_converted,
                    )
                )
    ctx.copy("link", LINK_COLUMNS, links)
    ctx.copy("link_end", END_COLUMNS, ends)
    if details:
        ctx.copy("link_end_detail", DETAIL_COLUMNS, details)
    with ctx.conn.cursor() as cur:
        copy_rows(cur, LINK_SOURCE, ["link_id", "mongo_id"], sources, 100000)
    ctx.stat("anchor_ends", len(needs))
    ctx.stat("chunk_ends", 2 * len(prepared) - len(needs))
    ctx.stat("end_details", len(details))
    return len(prepared)


def load_link_batch(ctx: Context, unit: str, payload: dict) -> int:
    scope: Scope = payload["scope"]
    docs: list[dict] = payload["docs"]
    flag = Flagger(ctx)
    editions = ctx.options.extra["edition_lookup"]
    refs = {r for d in docs if isinstance(d.get("refs"), list) for r in d["refs"] if isinstance(r, str)}
    infos = lookup_refs(ctx, refs)
    prepared = classify_batch(ctx, scope, docs, infos, editions, flag)
    prepared = dedupe_prepared(prepared, flag)
    convert_char_offsets(ctx, prepared, flag)
    with ctx.conn.cursor() as cur:
        if ctx.options.validate_only:
            cur.execute("ALTER TABLE link_end DISABLE TRIGGER link_end_unique_targets")  # undone by the rollback
        type_ids = ensure_link_types(cur, [p.link_type for p in prepared])
    n = write_batch(ctx, prepared, type_ids)
    ctx.stat("links_loaded", n)
    ctx.unit_counts = {
        "last_id": str(docs[-1]["_id"]),
        "mongo": len(docs),
        "loaded": n,
        "scope": scope_signature(scope),
    }
    return n


def link_projection():
    return dict(SKIPPED_PROJECTION)


def run_link_phase(ctx: Context, scope: Scope):
    import bson

    after = None
    index = 0
    if ctx.options.resume:
        unit, detail = last_done_unit(ctx, "links:", scope_signature(scope))
        if unit:
            index = int(unit.split(":")[1]) + 1
            last = detail.get("last_id")
            after = bson.ObjectId(last) if last and bson.ObjectId.is_valid(last) else last
            ctx.log(f"resuming links after unit {unit}")
    query = dict(scope.query) if scope.query else {}
    if after is not None:
        query = {"$and": [query, {"_id": {"$gt": after}}]} if query else {"_id": {"$gt": after}}
    ctx.options.extra["edition_lookup"] = EditionLookup.load(ctx)
    from text_model.migration.found_in import recover

    recovered = recover(ctx, ctx.options.extra["edition_lookup"])
    ctx.log(f"found-in recovery: {len(recovered):,} dangling version ids recovered")
    n = ctx.options.batch_size
    count = ctx.mongo.links.estimated_document_count() if not query else ctx.mongo.links.count_documents(query)
    total = max(1, -(-count // n))

    def batches():
        i, buf = index, []
        cursor = ctx.mongo.links.find(query, link_projection()).sort("_id", 1).batch_size(5000)
        for doc in cursor:
            buf.append(doc)
            if len(buf) >= n:
                yield f"links:{i:07d}", {"scope": scope, "docs": buf}
                i, buf = i + 1, []
        if buf:
            yield f"links:{i:07d}", {"scope": scope, "docs": buf}

    ctx.run_units(batches(), load_link_batch, total=total, label="link batches")


def prepare_tables(ctx: Context, unit, payload) -> int:
    """Full run: empty the link tables. Subset run: delete the links with an end in the subset's works."""
    scope: Scope = payload
    if scope.full:
        ctx.execute(f"TRUNCATE link_end_detail, link_end, link, {LINK_SOURCE}")
        return 0
    works = sorted(scope.work_ids)
    with ctx.conn.cursor() as cur:
        cur.execute(
            """CREATE TEMP TABLE _scope_links ON COMMIT DROP AS
               SELECT e.link_id FROM link_end e JOIN chunk c ON c.chunk_id = e.chunk_id WHERE c.work_id = ANY(%s)
               UNION SELECT e.link_id FROM link_end e JOIN anchor a ON a.anchor_id = e.anchor_id
               JOIN structure s ON s.structure_id = a.structure_id WHERE s.work_id = ANY(%s)""",
            (works, works),
        )
        cur.execute(
            "DELETE FROM link_end_detail WHERE link_end_id IN (SELECT link_end_id FROM link_end WHERE link_id IN "
            "(SELECT link_id FROM _scope_links))"
        )
        cur.execute("DELETE FROM link_end WHERE link_id IN (SELECT link_id FROM _scope_links)")
        cur.execute("DELETE FROM link WHERE link_id IN (SELECT link_id FROM _scope_links)")
        cur.execute(f"DELETE FROM {LINK_SOURCE} WHERE link_id IN (SELECT link_id FROM _scope_links)")
        deleted = cur.rowcount
    ctx.stat("links_deleted_for_subset", deleted)
    return deleted


# ---------------------------------------------------------------------------------------------------------------------
# dedupe over the whole table
# ---------------------------------------------------------------------------------------------------------------------

DUPLICATES_SQL = f"""
WITH m AS (SELECT d.target_keys, unnest(d.link_ids) AS link_id FROM text_model_duplicate_links() d),
ranked AS (
    SELECT m.target_keys, m.link_id, l.is_auto_generated, l.link_type_id, t.slug,
           row_number() OVER (PARTITION BY m.target_keys
                              ORDER BY l.is_auto_generated, (l.link_type_id IS NULL), m.link_id) AS rn
    FROM m JOIN link l USING (link_id) LEFT JOIN link_type t ON t.link_type_id = l.link_type_id
)
SELECT r.link_id, s.mongo_id, k.link_id, ks.mongo_id, r.target_keys, r.slug, r.is_auto_generated
FROM ranked r JOIN ranked k ON k.target_keys = r.target_keys AND k.rn = 1
LEFT JOIN {LINK_SOURCE} s ON s.link_id = r.link_id LEFT JOIN {LINK_SOURCE} ks ON ks.link_id = k.link_id
WHERE r.rn > 1
"""


def delete_links(cur, link_ids: list[int]):
    cur.execute(
        "DELETE FROM link_end_detail WHERE link_end_id IN (SELECT link_end_id FROM link_end WHERE link_id = ANY(%s))",
        (link_ids,),
    )
    cur.execute("DELETE FROM link_end WHERE link_id = ANY(%s)", (link_ids,))
    cur.execute("DELETE FROM link WHERE link_id = ANY(%s)", (link_ids,))
    cur.execute(f"DELETE FROM {LINK_SOURCE} WHERE link_id = ANY(%s)", (link_ids,))


def dedupe_links(ctx: Context, unit, payload) -> int:
    flag = Flagger(ctx)
    with ctx.conn.cursor() as cur:
        cur.execute(DUPLICATES_SQL)
        rows = cur.fetchall()
        for dropped, dropped_mongo, kept, kept_mongo, keys, slug, auto in rows:
            flag(
                "duplicate_link_dropped",
                dropped_mongo or f"link_id:{dropped}",
                {
                    "kept": kept_mongo or f"link_id:{kept}",
                    "targets": keys,
                    "where": "table",
                    "type": slug,
                    "auto": auto,
                },
                "warning",
            )
        if rows:
            delete_links(cur, [r[0] for r in rows])
    ctx.stat("duplicate_links_dropped_in_table", len(rows))
    return len(rows)


def set_trigger(ctx: Context, enabled: bool):
    with ctx.problem_conn.cursor() as cur:
        cur.execute(f"ALTER TABLE link_end {'ENABLE' if enabled else 'DISABLE'} TRIGGER link_end_unique_targets")


# ---------------------------------------------------------------------------------------------------------------------
# entry points
# ---------------------------------------------------------------------------------------------------------------------


def truncate(ctx: Context):
    ctx.execute(f"TRUNCATE link_end_detail, link_end, link, {LINK_SOURCE}")
    ctx.execute("DELETE FROM match_template WHERE passage_id IS NOT NULL")
    ctx.execute("DELETE FROM passage")
    ctx.execute("DELETE FROM address_alias")
    ctx.execute("UPDATE term SET anchor_id = NULL WHERE anchor_id IS NOT NULL")


def load(ctx: Context):
    ensure_side_tables(ctx)
    scope = make_scope(ctx)
    ctx.options.extra["links_scope"] = scope
    if not ctx.options.resume:  # a fresh run starts the batch checkpoints over; a stale one must not be resumed
        with ctx.problem_conn.cursor() as cur:
            cur.execute(
                f"DELETE FROM {SIDE_SCHEMA}.checkpoint WHERE domain = %s AND (unit LIKE 'refs:%%' OR unit LIKE 'links:%%')",
                (ctx.domain,),
            )
    started = time.time()
    ctx.run_units([("setup", None)], load_setup, total=1, label="setup")
    ctx.run_units([("address_aliases", scope)], load_aliases, total=1, label="address aliases")
    ctx.run_units([("passages", scope)], load_passages, total=1, label="passages")
    ctx.run_units([("parasha_terms", scope)], load_term_anchors, total=1, label="parasha terms")
    ctx.options.extra["links_phase_seconds"] = {"small_sets": time.time() - started}

    t = time.time()
    run_resolve_phase(ctx, scope)
    ctx.options.extra["links_phase_seconds"]["resolve_refs"] = time.time() - t

    if not ctx.options.resume and not ctx.options.validate_only:
        ctx.run_units([("prepare", scope)], prepare_tables, total=1, label="prepare")

    t = time.time()
    trigger_off = False
    try:
        if not ctx.options.validate_only:
            set_trigger(ctx, False)
            trigger_off = True
        run_link_phase(ctx, scope)
    finally:
        if trigger_off:
            set_trigger(ctx, True)
    ctx.options.extra["links_phase_seconds"]["links"] = time.time() - t

    if not ctx.options.validate_only:
        t = time.time()
        with ctx.problem_conn.cursor() as cur:  # always rerun: batches may have been loaded since it last ran
            cur.execute(f"DELETE FROM {SIDE_SCHEMA}.checkpoint WHERE domain = %s AND unit = 'dedupe'", (ctx.domain,))
        ctx.run_units([("dedupe", None)], dedupe_links, total=1, label="dedupe")
        ctx.options.extra["links_phase_seconds"]["dedupe"] = time.time() - t
        ctx.reset_sequences(["link", "link_end", "link_type", "passage", "anchor"])
    for phase, secs in ctx.options.extra["links_phase_seconds"].items():
        ctx.log(f"phase {phase}: {secs / 60:.1f} min")


def reconcile(ctx: Context) -> list[dict]:
    c = ctx.stats.get(ctx.domain, {})
    mongo_links = ctx.mongo.links.estimated_document_count()
    skipped = sum(v for k, v in c.items() if k.startswith("links_skipped:"))
    dropped = c.get("problem:duplicate_link_dropped", 0)
    in_table = c.get("duplicate_links_dropped_in_table", 0)
    rows = [
        {
            "table": "link",
            "mongo": mongo_links,
            "pg": ctx.table_count("link"),
            "note": f"this run: {c.get('links_loaded', 0):,} loaded, {skipped:,} skipped (not loaded), "
            f"{dropped:,} duplicates dropped ({dropped - in_table:,} within a batch before loading + {in_table:,} found "
            f"in the table afterwards; `links_loaded` still counts the {in_table:,}), "
            f"{c.get('links_out_of_scope', 0):,} out of scope",
        },
        {"table": "link_end", "mongo": 2 * mongo_links, "pg": ctx.table_count("link_end")},
        {
            "table": "link_end with a chunk",
            "mongo": None,
            "pg": ctx.table_count("link_end", "WHERE chunk_id IS NOT NULL"),
        },
        {
            "table": "link_end with an anchor",
            "mongo": None,
            "pg": ctx.table_count("link_end", "WHERE anchor_id IS NOT NULL"),
        },
        {
            "table": "link_end_detail",
            "mongo": ctx.mongo.links.count_documents({"$or": [{"charLevelData": {"$exists": True}}, {"type": "essay"}]})
            * 2,
            "pg": ctx.table_count("link_end_detail"),
            "note": "Mongo column = ends of links with charLevelData or type essay",
        },
        {"table": "link_type", "mongo": 27, "pg": ctx.table_count("link_type"), "note": "27 spellings -> 20 + unknown"},
        {"table": "link source map", "mongo": None, "pg": ctx.table_count(LINK_SOURCE)},
        {"table": "anchor", "mongo": None, "pg": ctx.table_count("anchor")},
        {
            "table": "passage",
            "mongo": ctx.mongo.passage.estimated_document_count(),
            "pg": ctx.table_count("passage"),
        },
        {
            "table": "match_template (passage)",
            "mongo": None,
            "pg": ctx.table_count("match_template", "WHERE passage_id IS NOT NULL"),
        },
        {
            "table": "address_alias",
            "mongo": sum(len((d.get("data") or {}).get("mapping") or {}) for d in ctx.mongo.legacy_ref_data.find({})),
            "pg": ctx.table_count("address_alias"),
        },
        {
            "table": "term.anchor_id set",
            "mongo": ctx.mongo.term.count_documents({"ref": {"$exists": True}}),
            "pg": ctx.table_count("term", "WHERE anchor_id IS NOT NULL"),
        },
        {"table": "ref cache rows (distinct refs)", "mongo": None, "pg": ctx.table_count(LINK_REF)},
    ]
    return rows
