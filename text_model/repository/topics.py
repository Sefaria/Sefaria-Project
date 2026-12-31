"""Topics (domain `topics`): MongoDB's `topics`, `topic_links`, `topic_link_types` and `topic_data_sources`
documents rebuilt from TOPIC (`django_topics_topic`), TOPIC_TITLE, TOPIC_ALT_ID, PERSON_TOPIC, TOPIC_STAT,
TOPIC_LINK, REF_TOPIC_LINK (+ RESOURCE_TARGET, REF_TOPIC_LINK_DESCRIPTION), TOPIC_LINK_TYPE and TOPIC_DATA_SOURCE
(complete-model.md section 6.2), for the existing classes of sefaria/model/topic.py.

Document shapes (the reverse of text_model/migration/topics.py and ref_topic_links.py):

* topic: `slug`, `titles` (TOPIC_TITLE in id order), `subclass`, `alt_ids`, `properties` (external links, the typed
  person columns with their `property_sources`, `extra_properties`), `description` / `categoryDescription` (the
  languages with a value), the flags, `displayOrder`, `image`, `numSources` / `numSourceSheets` (TOPIC_STAT), `ref`
  of a parasha topic (its anchor as `{en, he, url}`). `_id` is the integer `topic_id`.
* intra-topic link (`class: intraTopic`): `fromTopic`, `toTopic`, `linkType`, `dataSource`, `generatedBy`,
  `isJudgementCall`, `order` (`ranking_scores`). `_id` is the integer `topic_link_id`.
* ref-topic link (`class: refTopic`): `toTopic`, `linkType`, `dataSource`, `ref` (the target formatted from its chunk
  or anchor; `Sheet N` for a sheet; an unresolved ref as written), `expandedRefs` (not stored: the segment refs of the
  target's chunks), `is_sheet`, `order` (the editorial columns merged back into `ranking_scores`), `descriptions`,
  `unambiguousToTopic`, `generatedBy`, `isJudgementCall`, `charLevelData` (plain-text offsets converted back to
  positions in the rendered HTML, as `links.py` does; offsets that could not be converted at load are served as the
  stored `original_start_char` / `original_end_char`, the HTML numbers MongoDB had). `_id` is `public_id` (the Mongo
  ObjectId).

How a ref finds its ref-topic links (`Ref.topiclinkset()`, `expandedRefs: {$in: [...]}`): through the target, as for
links: a chunk among the ref's chunks, a range or section anchor whose ordinal range overlaps the ref's, a node anchor
on a node containing one of the ref's chunks; an unresolved target whose ref as written matches.

Only the query shapes the code base sends are served (see `TopicLinksCollection.find_documents` and
`TopicsCollection.find_documents`); any other raises `UnsupportedQuery`. The collections take no writes
(`PostgresWriteNotImplemented`) except `delete_many`, which is `Set.delete(bulk_delete=True)` (Decided 64): the model
classes write through `write_topics.py` (Decided 62). Nothing here reads MongoDB.
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from bson import ObjectId

from text_model.repository import library_docs
from text_model.repository.addresses import shared
from text_model.repository.mongo_face import (
    Cursor,
    PostgresWriteNotImplemented,
    UnsupportedQuery,
    matches,
)

# A test-only hook (sefaria/tests/parity/topic_oracle.py): while an object is pushed here, ref-topic link documents
# are passed through it. Empty in the application.
MONGO_FORMS: list = []

EXTERNAL_LINK_KINDS = {
    "en_wiki": "enWikiLink",
    "he_wiki": "heWikiLink",
    "de_wiki": "deWikiLink",
    "fr_wiki": "frWikiLink",
    "es_wiki": "esWikiLink",
    "ru_wiki": "ruWikiLink",
    "je": "jeLink",
    "en_nli": "enNliLink",
    "he_nli": "heNliLink",
}
PERSON_COLUMNS = {
    "birth_year": "birthYear",
    "death_year": "deathYear",
    "birth_year_is_approx": "birthYearIsApprox",
    "death_year_is_approx": "deathYearIsApprox",
    "birth_place_key": "birthPlace",
    "death_place_key": "deathPlace",
    "era": "era",
    "generation": "generation",
    "sex": "sex",
    "bio_en": "enBio",
    "bio_he": "heBio",
}


def _number(value):
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() and value.as_tuple().exponent >= 0 else float(value)
    return value


def _lang_dict(en, he, keep_empty=False):
    out = {k: v for k, v in (("en", en), ("he", he)) if v is not None}
    return out if out or keep_empty else None


# ---------------------------------------------------------------------------------------------------------------------
# topics
# ---------------------------------------------------------------------------------------------------------------------

_TOPIC_SQL = """
SELECT t.topic_id, t.slug, t.subclass, t.description_en, t.description_he, t.category_description_en,
       t.category_description_he, t.is_description_published, t.is_top_level, t.display_position, t.is_displayed,
       t.is_ambiguous, t.is_promotable, t.data_source_slug, t.parasha_name, t.parasha_anchor_id, t.portal_slug,
       t.image_url, t.image_caption_en, t.image_caption_he, t.secondary_image_url, t.extra_properties,
       t.external_links, s.num_text_links, s.num_sheet_links
FROM django_topics_topic t LEFT JOIN topic_stat s ON s.topic_id = t.topic_id
{where} ORDER BY t.topic_id
"""


# A few topics with their titles, alternative ids and person row in one statement (a `Topic.init(slug)`, the topics
# of a page): the same columns as _TOPIC_SQL, then what `documents` reads from TOPIC_TITLE, TOPIC_ALT_ID and
# PERSON_TOPIC with one statement each for a long list or every topic. `Topic.init` is called per author of every
# work when the table of contents is serialized (12,060 loads: 5 statements each before, 1 now; read performance
# round 2).
_PERSON_SELECT = ", ".join(f"p.{c}" for c in PERSON_COLUMNS)
_TOPIC_ONE_SQL = (
    _TOPIC_SQL.split("FROM django_topics_topic t")[0].rstrip()
    + f""",
       (SELECT json_agg(json_build_array(tt.language, tt.title_text, tt.is_primary, tt.is_transliteration,
                                         tt.disambiguation, tt.is_from_term) ORDER BY tt.topic_title_id)
        FROM topic_title tt WHERE tt.topic_id = t.topic_id),
       (SELECT json_agg(json_build_array(a.scheme, a.value) ORDER BY a.scheme)
        FROM topic_alt_id a WHERE a.topic_id = t.topic_id),
       (SELECT json_build_array({_PERSON_SELECT}, p.property_sources) FROM person_topic p
        WHERE p.topic_id = t.topic_id)
FROM django_topics_topic t LEFT JOIN topic_stat s ON s.topic_id = t.topic_id
{{where}} ORDER BY t.topic_id
"""
)
# Topics read with _TOPIC_ONE_SQL; a longer list takes the four bulk statements (measured on the topic table of
# contents, which reads the children of each topic as a list: the per-topic subselects do not pay for a list).
ONE_STATEMENT_MAX = 8


def _title(lang, text, primary, translit, disamb, from_term) -> dict:
    t = {"text": text, "lang": lang}
    if primary:
        t["primary"] = True
    if translit:
        t["transliteration"] = True
    if disamb is not None:
        t["disambiguation"] = disamb
    if from_term:
        t["fromTerm"] = True
    return t


def _alt_value(scheme, value):
    return (value == "true") if scheme == "rav_rabi" else value


class TopicReader:
    """Builds topic documents. `statements` counts SQL statements (with the address resolver's)."""

    def __init__(self, reader=None):
        self.reader = reader or library_docs.Reader()
        self._resolver = None

    @property
    def resolver(self):
        if self._resolver is None:
            from text_model.repository.addresses import AddressResolver

            self._resolver = AddressResolver(self.reader.connection)
        return self._resolver

    @property
    def statements(self) -> int:
        return self.reader.statements + (self._resolver.queries if self._resolver else 0)

    def fetch(self, sql, params=()):
        return self.reader.fetch(sql, params)

    # ---- which topics a query names ------------------------------------------------------------------------------

    def pinned_ids(self, query) -> list[int] | None:
        """The topic ids a query pins (by `_id`, `slug`, a title, the parasha, an alt id, top level), or None."""
        cond = query.get("_id")
        if isinstance(cond, int) or (isinstance(cond, dict) and set(cond) == {"$in"}):
            ids = cond["$in"] if isinstance(cond, dict) else [cond]
            return [i for i in ids if isinstance(i, int)]
        # (any other `_id` condition, such as the `$ne` of a slug's uniqueness check, is matched on the documents)
        slugs = _pinned_strings(query, "slug")
        if slugs is not None:
            return [i for (i,) in self.fetch("SELECT topic_id FROM django_topics_topic WHERE slug = ANY(%s)", (slugs,))]
        if isinstance(query.get("titles.text"), str):
            return [
                i
                for (i,) in self.fetch(
                    "SELECT DISTINCT topic_id FROM topic_title WHERE title_text = %s", (query["titles.text"],)
                )
            ]
        if isinstance(query.get("parasha"), str):
            return [
                i
                for (i,) in self.fetch(
                    "SELECT topic_id FROM django_topics_topic WHERE parasha_name = %s", (query["parasha"],)
                )
            ]
        for key, cond in query.items():
            if key.startswith("alt_ids.") and isinstance(cond, str):
                return [
                    i
                    for (i,) in self.fetch(
                        "SELECT topic_id FROM topic_alt_id WHERE scheme = %s AND value = %s", (key[8:], cond)
                    )
                ]
        if query.get("isTopLevelDisplay") is True:
            return [i for (i,) in self.fetch("SELECT topic_id FROM django_topics_topic WHERE is_top_level")]
        return None

    # ---- documents ------------------------------------------------------------------------------------------------

    def documents(self, ids=None, slugs=None) -> list[dict]:
        """Topic documents of `ids` or of the topics named `slugs` (neither: every topic), in topic id order: 1
        statement for up to ONE_STATEMENT_MAX topics, else 4 (5 for slugs); + the parasha refs."""
        if slugs is not None:
            if not slugs:
                return []
            if len(slugs) <= ONE_STATEMENT_MAX:
                return self._documents_one("WHERE t.slug = ANY(%s)", (list(slugs),))
            ids = [i for (i,) in self.fetch("SELECT topic_id FROM django_topics_topic WHERE slug = ANY(%s)", (slugs,))]
        if ids is not None and not ids:
            return []
        if ids is not None and len(ids) <= ONE_STATEMENT_MAX:
            return self._documents_one("WHERE t.topic_id = ANY(%s)", (list(ids),))
        where, params = ("WHERE t.topic_id = ANY(%s)", (list(ids),)) if ids is not None else ("", ())
        rows = self.fetch(_TOPIC_SQL.format(where=where), params)
        ids = [r[0] for r in rows]
        filt, fp = ("WHERE topic_id = ANY(%s)", (ids,)) if where else ("", ())
        titles = defaultdict(list)
        for tid, lang, text, primary, translit, disamb, from_term in self.fetch(
            "SELECT topic_id, language, title_text, is_primary, is_transliteration, disambiguation, is_from_term "
            f"FROM topic_title {filt} ORDER BY topic_title_id",
            fp,
        ):
            titles[tid].append(_title(lang, text, primary, translit, disamb, from_term))
        alts = defaultdict(dict)
        for tid, scheme, value in self.fetch(f"SELECT topic_id, scheme, value FROM topic_alt_id {filt}", fp):
            alts[tid][scheme] = _alt_value(scheme, value)
        cols = list(PERSON_COLUMNS)
        people = {
            r[0]: (dict(zip(cols, r[1:-1], strict=True)), r[-1] or {})
            for r in self.fetch(f"SELECT topic_id, {', '.join(cols)}, property_sources FROM person_topic {filt}", fp)
        }
        anchors = {r[15]: None for r in rows if r[15] is not None}
        parasha_refs = self._anchor_refs(list(anchors)) if anchors else {}
        return [self._document(r, titles, alts, people, parasha_refs) for r in rows]

    def _documents_one(self, where, params) -> list[dict]:
        """`documents` for a few topics, from one statement (_TOPIC_ONE_SQL)."""
        import json

        def loaded(value):
            return json.loads(value) if isinstance(value, str) else value

        cols = list(PERSON_COLUMNS)
        rows, titles, alts, people = [], {}, {}, {}
        for *row, title_rows, alt_rows, person in self.fetch(_TOPIC_ONE_SQL.format(where=where), params):
            tid = row[0]
            rows.append(row)
            if title_rows:
                titles[tid] = [_title(*t) for t in loaded(title_rows)]
            if alt_rows:
                alts[tid] = {scheme: _alt_value(scheme, value) for scheme, value in loaded(alt_rows)}
            if person is not None:
                person = loaded(person)
                people[tid] = (dict(zip(cols, person[:-1], strict=True)), person[-1] or {})
        anchors = {r[15]: None for r in rows if r[15] is not None}
        parasha_refs = self._anchor_refs(list(anchors)) if anchors else {}
        return [self._document(r, titles, alts, people, parasha_refs) for r in rows]

    def _anchor_refs(self, anchor_ids) -> dict:
        from sefaria.model.text import Ref

        out = {}
        for aid, tref in self.resolver.anchor_refs(anchor_ids).items():
            if tref is None:
                continue
            oref = Ref(tref)
            out[aid] = {"en": oref.normal(), "he": oref.he_normal(), "url": oref.url()}
        return out

    @staticmethod
    def _document(r, titles, alts, people, parasha_refs) -> dict:
        (tid, slug, subclass, d_en, d_he, cd_en, cd_he, published, top, pos, shown, ambiguous, promotable,
         data_source, parasha, anchor_id, portal, img, cap_en, cap_he, sec_img, extra, ext, n_text, n_sheet) = r  # fmt: skip
        doc = {"_id": tid, "slug": slug, "titles": titles.get(tid, [])}
        if subclass:
            doc["subclass"] = subclass
        if tid in alts:
            doc["alt_ids"] = alts[tid]
        props = {}
        for kind, e in (ext or {}).items():
            props[EXTERNAL_LINK_KINDS.get(kind, kind)] = {
                "value": e.get("url"),
                "dataSource": e.get("data_source_slug"),
            }
        if tid in people:
            values, sources = people[tid]
            for col, key in PERSON_COLUMNS.items():
                if values[col] is not None:
                    props[key] = {"value": values[col], "dataSource": sources.get(key)}
        for k, v in (extra or {}).items():
            props[k] = v
        if props:
            doc["properties"] = props
        # An empty description is stored as no columns: served as `{}`, MongoDB's form for 31,480 of the 38,141 topics
        # without one (6,661 have no field; nothing in the columns tells them apart: topic_oracle.py,
        # `topic_empty_description_vs_missing`). The same for the category description (33,461 `{}`, 7,181 absent).
        doc["description"] = _lang_dict(d_en, d_he, keep_empty=True)
        doc["categoryDescription"] = _lang_dict(cd_en, cd_he, keep_empty=True)
        for key, value in (
            ("description_published", published),
            ("isTopLevelDisplay", top),
            ("shouldDisplay", shown),
            ("isAmbiguous", ambiguous),
            ("good_to_promote", promotable),
            ("data_source", data_source),
            ("parasha", parasha),
            ("portal_slug", portal),
            ("secondary_image_uri", sec_img),
        ):
            if value is not None:
                doc[key] = value
        if pos is not None:
            doc["displayOrder"] = _number(pos)
        if img is not None:
            doc["image"] = {"image_uri": img, "image_caption": {"en": cap_en, "he": cap_he}}
        if n_text is not None:
            doc["numSources"] = n_text
        if n_sheet is not None:
            doc["numSourceSheets"] = n_sheet
        if anchor_id is not None and anchor_id in parasha_refs:
            doc["ref"] = parasha_refs[anchor_id]
        return doc


def _pinned_strings(query, field) -> list[str] | None:
    """The strings a query pins `field` to: equal to a string, `$in` strings, or a top-level `$or` of such."""
    cond = query.get(field)
    if isinstance(cond, str):
        return [cond]
    if isinstance(cond, dict) and set(cond) == {"$in"} and all(isinstance(x, str) for x in cond["$in"]):
        return list(cond["$in"])
    ors = query.get("$or")
    if isinstance(ors, list) and ors and all(isinstance(q, dict) and set(q) == {field} for q in ors):
        values = [q[field] for q in ors]
        # a null slug (a link end that names no topic) matches no topic: every topic has a slug
        if all(isinstance(v, str) or v is None for v in values):
            return [v for v in values if v is not None]
    return None


# ---------------------------------------------------------------------------------------------------------------------
# link types and data sources (37 and 11 rows: built whole)
# ---------------------------------------------------------------------------------------------------------------------


def link_type_documents(reader) -> list[dict]:
    out = []
    for r in reader.fetch(
        """SELECT topic_link_type_id, slug, inverse_slug, display_name_en, display_name_he, inverse_display_name_en,
                  inverse_display_name_he, plural_display_name_en, plural_display_name_he,
                  inverse_plural_display_name_en, inverse_plural_display_name_he, is_displayed, is_inverse_displayed,
                  is_group_related, is_inverse_group_related, dev_description, alt_ids, scope
           FROM topic_link_type ORDER BY topic_link_type_id"""
    ):
        (lid, slug, inv, dn_en, dn_he, idn_en, idn_he, pdn_en, pdn_he, ipdn_en, ipdn_he, shown, ishown, grp, igrp,
         dev, alt_ids, scope) = r  # fmt: skip
        doc = {
            "_id": lid,
            "slug": slug,
            "inverseSlug": inv,
            "displayName": _lang_dict(dn_en, dn_he, keep_empty=True),
            "inverseDisplayName": _lang_dict(idn_en, idn_he, keep_empty=True),
        }
        for key, value in (
            ("pluralDisplayName", _lang_dict(pdn_en, pdn_he)),
            ("inversePluralDisplayName", _lang_dict(ipdn_en, ipdn_he)),
            ("shouldDisplay", shown),
            ("inverseShouldDisplay", ishown),
            ("groupRelated", grp),
            ("inverseGroupRelated", igrp),
            ("devDescription", dev),
        ):
            if value is not None:
                doc[key] = value
        for key, value in (alt_ids or {}).items():
            doc[key] = value
        if scope:
            if "from" in scope:
                doc["validFrom"] = scope["from"]
            if "to" in scope:
                doc["validTo"] = scope["to"]
        out.append(doc)
    return out


def data_source_documents(reader) -> list[dict]:
    out = []
    for sid, slug, en, he, url, description in reader.fetch(
        "SELECT topic_data_source_id, slug, display_name_en, display_name_he, url, description "
        "FROM topic_data_source ORDER BY topic_data_source_id"
    ):
        # a display name stored as a plain string in MongoDB (one data source) keeps no Hebrew: served as that string
        doc = {"_id": sid, "slug": slug, "displayName": en if he is None else _lang_dict(en, he)}
        if url is not None:
            doc["url"] = url
        if description is not None:
            doc["description"] = description
        out.append(doc)
    return out


# ---------------------------------------------------------------------------------------------------------------------
# topic links
# ---------------------------------------------------------------------------------------------------------------------

_INTRA_SQL = """
SELECT l.topic_link_id, f.slug, t.slug, lt.slug, ds.slug, l.generated_by, l.is_judgement_call, l.ranking_scores
FROM topic_link l
LEFT JOIN django_topics_topic f ON f.topic_id = l.from_topic_id
LEFT JOIN django_topics_topic t ON t.topic_id = l.to_topic_id
JOIN topic_link_type lt ON lt.topic_link_type_id = l.topic_link_type_id
LEFT JOIN topic_data_source ds ON ds.topic_data_source_id = l.topic_data_source_id
{where}
ORDER BY l.topic_link_id
"""

_INTRA_OF_TOPICS = "FROM (SELECT * FROM topic_link WHERE from_topic_id = ANY(%s) OR to_topic_id = ANY(%s) OFFSET 0) l"
assert "FROM topic_link l" in _INTRA_SQL

_REF_LINK_SQL = """
SELECT l.external_resource_id, l.public_id, t.slug, lt.slug, ds.slug, u.slug, l.generated_by, l.is_judgement_call,
       l.curated_rank_en, l.curated_rank_he, l.editorial_position, l.user_votes, l.ranking_scores,
       l.original_start_char, l.original_end_char,
       rt.chunk_id, rt.anchor_id, rt.sheet_id, rt.sheet_node_number, rt.unresolved_ref, rt.start_offset,
       rt.end_offset, rt.matched_text, rt.edition_id, a.kind, a.node_id, a.start_chunk_id, a.end_chunk_id, c.work_id,
       rt.html_start_offset, rt.html_end_offset, rt.html_matched_text
FROM ref_topic_link l
JOIN django_topics_topic t ON t.topic_id = l.topic_id
JOIN topic_link_type lt ON lt.topic_link_type_id = l.topic_link_type_id
LEFT JOIN topic_data_source ds ON ds.topic_data_source_id = l.topic_data_source_id
LEFT JOIN django_topics_topic u ON u.topic_id = l.unambiguous_topic_id
JOIN resource_target rt ON rt.external_resource_id = l.external_resource_id
LEFT JOIN anchor a ON a.anchor_id = rt.anchor_id
LEFT JOIN chunk c ON c.chunk_id = rt.chunk_id
WHERE {where}
ORDER BY l.public_id
"""

# The resources of one kind whose target lies in a ref: its chunks, range/section anchors overlapping its ordinal range,
# node anchors on a node containing one of its chunks (an ancestor of a placement's node). The kind is read from the target
# (`resource_kind`), in the index: a verse may have thousands of web page targets and a few of another kind.
REF_HITS_SQL = """
WITH RECURSIVE up AS (
    SELECT unnest(%(nodes)s::int[]) AS node_id
  UNION
    SELECT n.parent_id FROM node n JOIN up ON n.node_id = up.node_id WHERE n.parent_id IS NOT NULL
), ranges AS MATERIALIZED (
    SELECT a.anchor_id FROM anchor a
    WHERE a.structure_id = %(s)s AND a.ordinal_range && int8range(%(lo)s, %(hi)s, '[]')
      -- several refs in one statement: an anchor that holds one of their placements, not one in a gap between them
      AND EXISTS (SELECT 1 FROM unnest(%(ords)s::bigint[]) o WHERE a.ordinal_range @> o)
), hit AS (
    SELECT rt.external_resource_id FROM resource_target rt
    WHERE rt.chunk_id = ANY(%(chunks)s) AND rt.resource_kind = %(kind)s
  UNION
    SELECT rt.external_resource_id FROM ranges JOIN resource_target rt ON rt.anchor_id = ranges.anchor_id
    WHERE rt.resource_kind = %(kind)s
  UNION
    SELECT rt.external_resource_id FROM anchor a JOIN resource_target rt ON rt.anchor_id = a.anchor_id
    WHERE a.node_id IN (SELECT node_id FROM up) AND rt.resource_kind = %(kind)s
)
SELECT external_resource_id FROM hit
"""

# The same for several kinds at once, with the kind of each resource (`addresses.shared_lookups`).
REF_HITS_BY_KIND_SQL = REF_HITS_SQL.replace(
    "SELECT rt.external_resource_id FROM", "SELECT rt.resource_kind, rt.external_resource_id FROM"
).replace("rt.resource_kind = %(kind)s", "rt.resource_kind = ANY(%(kinds)s)").replace(
    "SELECT external_resource_id FROM hit", "SELECT resource_kind, external_resource_id FROM hit"
)  # fmt: skip
# The kinds `/api/related` asks about, one collection after the other.
SHARED_KINDS = ("ref_topic_link", "manuscript_page", "media", "guide")

UNRESOLVED_SQL = """
SELECT rt.external_resource_id, rt.unresolved_ref FROM resource_target rt
WHERE rt.resource_kind = %(kind)s AND rt.unresolved_ref IS NOT NULL AND ({prefixes})
"""


def like_prefix(text: str) -> str:
    """The LIKE pattern of the strings that start with `text`, taken literally."""
    return text.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_") + "%"


def unresolved_statement(kind: str, patterns) -> tuple[str, dict]:
    """(sql, params): the targets of one resource kind kept as written whose ref matches one of the LIKE `patterns`.

    One LIKE per pattern, joined by OR: the planner turns each into a range of `resource_target_kind_unres`, which it
    never does for `LIKE ANY(array)` (that read every target kept as written)."""
    params = {f"p{i}": pattern for i, pattern in enumerate(patterns)}
    prefixes = " OR ".join(f"rt.unresolved_ref LIKE %({name})s" for name in params) or "FALSE"
    return UNRESOLVED_SQL.format(prefixes=prefixes), {"kind": kind, **params}


ANCHOR_CHUNKS_SQL = None  # from links.py (imported lazily)

CHUNK_STRINGS_SQL = """
SELECT ce.chunk_id, ce.edition_id, ce.string_ids FROM chunk_edition ce
WHERE (ce.chunk_id, ce.edition_id) IN (SELECT * FROM unnest(%s::int[], %s::int[]))
"""


def index_order(docs, values_of, query) -> list[dict]:
    """`docs` in the order MongoDB returns a query answered by a multikey index on the stored segment refs (an `$or`
    of `$regex` clauses, or `$in`): by the smallest stored value that matches, then by `_id`. MongoDB's order is that
    of the index scan, not data; this keeps call sites that depend on it (`get_media_for_ref` takes the last
    document's metadata; tie order of sorted lists) as close to it as the computed refs allow."""
    import re

    patterns, values = [], None
    for clause in query.get("$or", []) if isinstance(query, dict) else []:
        for cond in clause.values() if isinstance(clause, dict) else []:
            if isinstance(cond, dict) and "$regex" in cond:
                patterns.append(re.compile(cond["$regex"]))
    for cond in query.values() if isinstance(query, dict) else []:
        if isinstance(cond, dict) and "$in" in cond:
            values = set(cond["$in"])

    def key(doc):
        found = [
            v
            for v in values_of(doc)
            if isinstance(v, str) and ((values is not None and v in values) or any(p.match(v) for p in patterns))
        ]
        return (min(found) if found else "\U0010ffff", str(doc.get("_id")))

    return sorted(docs, key=key)


class RefTopicQuery(dict):
    """The MongoDB query `Ref.topiclinkset()` sends (`expandedRefs` regexes), carrying the Ref it was built from."""

    def __init__(self, query: dict, oref, with_char_level_links=False):
        super().__init__(query)
        self.oref = oref
        self.with_char_level_links = with_char_level_links


class TargetHits:
    """Ids of external resources of one kind whose target lies in refs (shared with the resources domain)."""

    def __init__(self, reader, resolver, kind: str):
        self.reader, self.resolver, self.kind = reader, resolver, kind

    def for_refs(self, orefs) -> list[int]:
        """1 statement per structure the refs lie in, plus 1 for targets kept as written (and the address
        resolver's)."""
        orefs = list(orefs)
        by_structure = {}
        for addr in self.resolver.resolve_many(orefs):
            if addr.ok and addr.placements:
                by_structure.setdefault(addr.structure_id, []).extend(addr.placements)
        found = []
        for structure_id, placements in by_structure.items():
            ordinals = sorted({p.ordinal for p in placements})
            params = {
                "nodes": sorted({p.node_id for p in placements}),
                "chunks": sorted({p.chunk_id for p in placements}),
                "s": structure_id,
                "lo": ordinals[0],
                "hi": ordinals[-1],
                "ords": ordinals,
            }
            found.extend(self._resolved(params))
        found.extend(self._unresolved(orefs))
        return list(dict.fromkeys(found))

    def _resolved(self, params) -> list[int]:
        """The resources whose chunk or anchor lies in one structure's placements; inside `shared_lookups` one
        statement reads those of every shared kind."""
        lookups = shared()
        if lookups is None or self.kind not in SHARED_KINDS:
            return [i for (i,) in self.reader.fetch(REF_HITS_SQL, {**params, "kind": self.kind})]
        key = (params["s"], *(tuple(params[name]) for name in ("nodes", "chunks", "ords")))
        if key not in lookups["hits"]:
            by_kind = lookups["hits"][key] = defaultdict(list)
            for kind, i in self.reader.fetch(REF_HITS_BY_KIND_SQL, {**params, "kinds": list(SHARED_KINDS)}):
                by_kind[kind].append(i)
        return lookups["hits"][key].get(self.kind, [])

    def _unresolved(self, orefs) -> list[int]:
        """Targets kept as written (no text at load): matched as MongoDB matched their stored `expandedRefs`."""
        import re

        titles = sorted({o.index.title for o in orefs})
        if not titles:
            return []
        rows = self.reader.fetch(*unresolved_statement(self.kind, [like_prefix(t) for t in titles]))
        if not rows:
            return []
        patterns = [re.compile(r) for o in orefs for r in o.regex(as_list=True)]
        out = []
        for rid, tref in rows:
            if any(p.match(x) for x in expanded_of_unresolved(tref) for p in patterns):
                out.append(rid)
        return out


def expanded_of_unresolved(tref: str) -> list[str]:
    """The segment refs MongoDB stored for a ref without text (what `Ref.all_segment_refs()` gives for it)."""
    from sefaria.model.text import Ref

    try:
        return [r.normal() for r in Ref(tref).all_segment_refs()]
    except Exception:  # noqa: BLE001 -- an unparseable ref (72 links) expands to nothing
        return []


class TopicLinkReader(TopicReader):
    # ---- intra-topic links -----------------------------------------------------------------------------------------

    def intra_documents(self, topic_ids=None, link_type=None, link_ids=None) -> list[dict]:
        conds, params = [], []
        if link_ids is not None:
            conds.append("l.topic_link_id = ANY(%s)")
            params.append(list(link_ids))
        sql = _INTRA_SQL
        if topic_ids is not None:
            # The links of the topics first (the two topic indexes), then the other conditions: with the link type
            # in the same WHERE the planner also walked the index of every link of that type on each call (the topic
            # table of contents asks once per topic: 2,549 calls).
            sql = sql.replace("FROM topic_link l", _INTRA_OF_TOPICS)
            params = [list(topic_ids), list(topic_ids), *params]
        if link_type is not None:
            conds.append("lt.slug = ANY(%s)")
            params.append(list(link_type))
        where = ("WHERE " + " AND ".join(conds)) if conds else ""
        out = []
        for lid, f, t, lt, ds, gen, judge, order in self.fetch(sql.format(where=where), params):
            doc = {"_id": lid, "toTopic": t, "linkType": lt, "class": "intraTopic", "dataSource": ds, "fromTopic": f}
            if gen is not None:
                doc["generatedBy"] = gen
            if judge is not None:
                doc["isJudgementCall"] = judge
            if order is not None:
                doc["order"] = order
            out.append(doc)
        return out

    # ---- ref-topic links -------------------------------------------------------------------------------------------

    def ref_ids_for_refs(self, orefs) -> list[int]:
        return TargetHits(self.reader, self.resolver, "ref_topic_link").for_refs(orefs)

    def ref_documents(self, where: str, params) -> list[dict]:
        rows = self.fetch(_REF_LINK_SQL.format(where=where), params)
        if not rows:
            return []
        ids = [r[0] for r in rows]
        descriptions = defaultdict(dict)
        for rid, lang, title, prompt, ai_title, ai_prompt, ai_context, published, state in self.fetch(
            """SELECT external_resource_id, language, title, learning_prompt, ai_draft_title, ai_draft_learning_prompt,
                      ai_draft_context, is_published, review_state
               FROM ref_topic_link_description WHERE external_resource_id = ANY(%s)""",
            (ids,),
        ):
            d = {}
            for key, value in (
                ("title", title),
                ("prompt", prompt),
                ("ai_title", ai_title),
                ("ai_prompt", ai_prompt),
                ("ai_context", ai_context),
                ("published", published),
                ("review_state", state),
            ):
                if value is not None:
                    d[key] = value
            descriptions[rid][lang] = d
        refs, expanded = self._target_refs(rows)
        char_level = self._char_level(rows)
        docs = []
        for r in rows:
            (rid, public_id, topic, lt, ds, unamb, gen, judge, cp_en, cp_he, position, votes, scores, _os, _oe,
             chunk, anchor, sheet, sheet_node, unresolved, *_rest) = r  # fmt: skip
            is_sheet = sheet is not None
            doc = {
                "_id": ObjectId(public_id),
                "toTopic": topic,
                "linkType": lt,
                "class": "refTopic",
                "dataSource": ds,
                "ref": refs.get(rid),
                "expandedRefs": expanded.get(rid, []),
                "is_sheet": is_sheet,
            }
            order = dict(scores or {})
            if cp_en is not None or cp_he is not None:
                order["curatedPrimacy"] = {**order.get("curatedPrimacy", {}), **_lang_dict(cp_en, cp_he)}
            if position is not None:
                order["custom_order"] = _number(position)
            if votes is not None:
                order["user_votes"] = _number(votes)
            if order or scores is not None:
                doc["order"] = order
            if rid in descriptions:
                doc["descriptions"] = descriptions[rid]
            if unamb is not None:
                doc["unambiguousToTopic"] = unamb
            if gen is not None:
                doc["generatedBy"] = gen
            if judge is not None:
                doc["isJudgementCall"] = judge
            if rid in char_level:
                doc["charLevelData"] = char_level[rid]
            docs.append(doc)
        return docs

    def _target_refs(self, rows):
        from text_model.repository.links import ANCHOR_CHUNKS_SQL

        chunk_ids, anchors, refs, expanded = set(), {}, {}, {}
        for r in rows:
            rid, chunk, anchor, sheet, sheet_node, unresolved = r[0], r[15], r[16], r[17], r[18], r[19]
            kind, node, a0, a1 = r[24], r[25], r[26], r[27]
            if chunk is not None:
                chunk_ids.add(chunk)
            elif anchor is not None:
                anchors[anchor] = (anchor, kind, node, a0, a1)
            elif sheet is not None:
                refs[rid] = f"Sheet {sheet}" if sheet_node is None else f"Sheet {sheet}:{sheet_node}"
                expanded[rid] = [refs[rid]]
            else:
                refs[rid] = unresolved
                expanded[rid] = expanded_of_unresolved(unresolved)
        covered = defaultdict(list)
        if anchors:
            ranges = sorted(a for a, (_, k, *_x) in anchors.items() if k != "node")
            nodes = sorted(a for a, (_, k, *_x) in anchors.items() if k == "node")
            found = self.fetch(ANCHOR_CHUNKS_SQL, {"ranges": ranges, "nodes": nodes})
            for anchor_id, chunk_id, _ordinal in sorted(found, key=lambda x: (x[0], x[2])):
                covered[anchor_id].append(chunk_id)
            chunk_ids |= {c for cs in covered.values() for c in cs}
        names, anchor_names = (
            self.resolver.refs_for(sorted(chunk_ids), anchors.values()) if chunk_ids or anchors else ({}, {})
        )
        for r in rows:
            rid, chunk, anchor = r[0], r[15], r[16]
            if chunk is not None:
                refs[rid] = names.get(chunk)
                expanded[rid] = [names[chunk]] if names.get(chunk) else []
            elif anchor is not None:
                refs[rid] = anchor_names.get(anchor)
                expanded[rid] = [names[c] for c in covered.get(anchor, []) if names.get(c)]
        return refs, expanded

    def _char_level(self, rows) -> dict:
        """{external_resource_id: charLevelData} for the links that have it (`matched_text` is kept for every one)."""
        editions = sorted({r[23] for r in rows if r[22] is not None and r[23] is not None})
        meta = {}
        if editions:
            meta = {
                e: (title, direction)
                for e, title, direction in self.fetch(
                    "SELECT edition_id, title, direction FROM edition WHERE edition_id = ANY(%s)", (editions,)
                )
            }
        # the values as served are stored (served_offsets.py, Decided 65): only a row without them is converted
        # here, and every row while a parity oracle replaces the renderer (the string the offsets count in changes)
        from text_model.repository import text_content

        use_stored = not text_content.RENDER_OVERRIDE
        converted = [
            r
            for r in rows
            if r[22] is not None and r[20] is not None and r[15] is not None and not (use_stored and r[29] is not None)
        ]
        strings = self._strings({(r[15], r[23], r[28]) for r in converted})
        out = {}
        for r in rows:
            rid, o_start, o_end, chunk, start, end, matched, edition = (
                r[0],
                r[13],
                r[14],
                r[15],
                r[20],
                r[21],
                r[22],
                r[23],
            )
            if matched is None:
                continue
            d = {}
            if start is None:
                d["startChar"], d["endChar"] = o_start, o_end
                text = matched
            elif use_stored and chunk is not None and r[29] is not None:
                d["startChar"], d["endChar"] = r[29], r[30]
                text = matched if r[31] is None else r[31]
            else:
                d["startChar"], d["endChar"], text = served_char(strings.get((chunk, edition)), start, end, matched)
            if edition is not None:
                title, direction = meta[edition]
                d["versionTitle"] = title
                d["language"] = "he" if direction == "rtl" else "en"
            d["text"] = text
            out[rid] = d
        return out

    def _strings(self, triples) -> dict:
        """{(chunk, edition): (html, offsets function, plain)} for chunk-editions holding one string."""
        from text_model.repository import text_content
        from text_model.repository.links import rendered_with_prefix

        if not triples:
            return {}
        pairs = sorted({(c, e) for c, e, _ in triples})
        cells = {
            (c, e): ids for c, e, ids in self.fetch(CHUNK_STRINGS_SQL, ([c for c, _ in pairs], [e for _, e in pairs]))
        }
        single = {k: ids[0] for k, ids in cells.items() if len(ids) == 1}
        parsed = text_content.load_parsed(self.reader, sorted(set(single.values())))
        rules = {}
        for work_id in {w for _, _, w in triples}:
            eds = sorted({e for _, e, w in triples if w == work_id})
            for e, rule in text_content.rules_for(self.reader, work_id, eds).items():
                rules[(work_id, e)] = rule
        out = {}
        for c, e, w in triples:
            sid = single.get((c, e))
            if sid is None or sid not in parsed:
                continue
            p = parsed[sid]
            html, prefix = rendered_with_prefix(p, rules.get((w, e)))
            out[(c, e)] = (html, OffsetMap(html, p.plain_text, prefix).html_offsets, p.plain_text)
        return out


_PUA_FIRST = 0xF0000


def served_char(entry, start, end, matched) -> tuple:
    """(startChar, endChar, text) served for plain-text offsets [start, end) and their matched text, given the
    string's entry of `TopicLinkReader._strings` ((html, offsets function, plain) or None: no single string in that
    edition): the HTML offsets and the HTML between them when the conversion is defined, else the stored values."""
    html_offsets = entry[1](start, end) if entry else None
    if html_offsets is None:
        return start, end, matched  # no single string: served as stored
    html, plain = entry[0], entry[2]
    text = html[html_offsets[0] : html_offsets[1]] if plain[start:end] == matched else matched
    return html_offsets[0], html_offsets[1], text


class OffsetMap:
    """Plain-text offsets of one rendered string -> HTML offsets, computed once per string (the same rule as
    `links.plain_to_html`, which computes it per link)."""

    def __init__(self, html: str, plain: str, prefix: int):
        from text_model.markup import parse
        from text_model.repository.links import outside_markup_positions

        self.by_plain = None
        body = html[prefix:]
        # one pass (tested equal to `offsets.inside_markup` per position, which searches backwards from each one)
        positions = outside_markup_positions(body)
        if len(positions) > 65_000 or any(_PUA_FIRST <= ord(ch) < _PUA_FIRST + 65_534 for ch in body):
            return
        marked, last = [], 0
        for k, q in enumerate(positions):
            marked.append(body[last:q])
            marked.append(chr(_PUA_FIRST + k))
            last = q
        marked.append(body[last:])
        text = parse("".join(marked)).plain_text
        by_plain = defaultdict(list)
        offset = 0
        stripped = []
        for ch in text:
            k = ord(ch) - _PUA_FIRST
            if 0 <= k < len(positions):
                by_plain[offset].append(positions[k] + prefix)
            else:
                offset += 1
                stripped.append(ch)
        if "".join(stripped) != plain:
            return
        self.by_plain = by_plain

    def html_offsets(self, plain_start, plain_end):
        if self.by_plain is None or plain_start is None or plain_end is None or plain_start > plain_end:
            return None
        starts, ends = self.by_plain.get(plain_start), self.by_plain.get(plain_end)
        if not starts or not ends:
            return None
        start = max(starts)
        after = [q for q in ends if q >= start]
        return start, (min(after) if after else min(ends))


# ---------------------------------------------------------------------------------------------------------------------
# collections
# ---------------------------------------------------------------------------------------------------------------------


def _refuse(name):
    def refuse(*_args, **_kwargs):
        raise PostgresWriteNotImplemented(f"writing {name!r} is not implemented on Postgres yet")

    return refuse


class _ReadOnly:
    name = ""

    def find(self, query=None, projection=None):
        return Cursor(self, query, projection)

    def find_one(self, query=None, projection=None):
        for doc in self.find(query, projection).limit(1):
            return doc
        return None

    def count_documents(self, query, skip=0, limit=0, hint=None):
        if hint:
            raise UnsupportedQuery("index hints are not supported on Postgres")
        counted = self.count_fast(query or {}) if not skip and not limit else None
        if counted is not None:
            return counted
        return len(self.find(query).skip(skip).limit(limit)._materialize())

    def count_fast(self, query):
        return None

    def aggregate(self, *_args, **_kwargs):
        raise UnsupportedQuery(f"aggregate on {self.name!r} is not supported on Postgres")

    def __getattr__(self, attr):
        if attr in (
            "insert_one",
            "insert_many",
            "replace_one",
            "update_one",
            "update_many",
            "delete_one",
            "delete_many",
            "find_one_and_update",
            "find_one_and_replace",
            "find_one_and_delete",
            "bulk_write",
        ):
            return _refuse(self.name)
        raise AttributeError(attr)


class TopicsCollection(_ReadOnly):
    name = "topics"

    def find_documents(self, query, with_trees=True):
        query = query or {}
        if not isinstance(query, dict):
            raise UnsupportedQuery(f"topics query {query!r} is not supported on Postgres")
        query, total_min = _total_sources_expr(query)
        reader = TopicReader()
        cond = query.get("_id")
        slugs = _pinned_strings(query, "slug")
        if slugs is not None and not (isinstance(cond, int) or (isinstance(cond, dict) and set(cond) == {"$in"})):
            docs = reader.documents(slugs=slugs)  # (what pinned_ids would find by these slugs, without asking)
        elif "slug" in query and query["slug"] is None:
            # `Topic().load({"slug": None})` (a link whose topic is gone: the topic table of contents asks 4 times):
            # every topic has a slug (NOT NULL), so nothing matches; without this every topic was read and compared
            docs = []
        else:
            docs = reader.documents(reader.pinned_ids(query))
        if total_min is not None:
            docs = [d for d in docs if d.get("numSources", 0) + d.get("numSourceSheets", 0) >= total_min]
        if not (set(query) <= {"slug", "$or"} and _pinned_strings(query, "slug") is not None):
            # (a query that only names slugs is answered exactly by the id lookup: an `$or` of thousands of slugs,
            # as get_topics_for_ref sends, is not matched again document by document)
            docs = [d for d in docs if matches(d, query)]
        for hook in MONGO_FORMS:
            docs = hook.topic_documents(query, docs)
        return docs

    def delete_many(self, query):
        """`TopicSet.delete(bulk_delete=True)`: the topics the query finds, deleted in one unit (Decided 64)."""
        from text_model.repository.write_topics import delete_topics_bulk

        return delete_topics_bulk([d["_id"] for d in self.find_documents(query)])


_TOTAL_SOURCES_EXPR = {"$add": [{"$ifNull": ["$numSources", 0]}, {"$ifNull": ["$numSourceSheets", 0]}]}


def _total_sources_expr(query):
    """The one `$expr` the code base sends to `topics` (autospell's topic completions: `Topic.TOTAL_SOURCES_EXPR >=
    n`): (the query without it, n), or (query, None). Any other `$expr` stays and raises."""
    expr = query.get("$expr")
    if (
        isinstance(expr, dict)
        and set(expr) == {"$gte"}
        and isinstance(expr["$gte"], list)
        and len(expr["$gte"]) == 2
        and expr["$gte"][0] == _TOTAL_SOURCES_EXPR
        and isinstance(expr["$gte"][1], (int, float))
    ):
        return {k: v for k, v in query.items() if k != "$expr"}, expr["$gte"][1]
    return query, None


class _WholeCollection(_ReadOnly):
    build = None

    def find_documents(self, query, with_trees=True):
        if not isinstance(query or {}, dict):
            raise UnsupportedQuery(f"{self.name} query {query!r} is not supported on Postgres")
        return [d for d in type(self).build(library_docs.Reader()) if matches(d, query or {})]


class TopicLinkTypesCollection(_WholeCollection):
    name = "topic_link_types"
    build = staticmethod(link_type_documents)

    def delete_many(self, query):
        """`TopicLinkTypeSet.delete(bulk_delete=True)`: each by `delete_link_type` (a type in use is refused)."""
        from text_model.repository.write_topics import delete_link_type
        from text_model.repository.write_unit import write_unit

        with write_unit("topic-link-types-bulk-delete"):
            for d in self.find_documents(query):
                delete_link_type(d["_id"])


class TopicDataSourcesCollection(_WholeCollection):
    name = "topic_data_sources"
    build = staticmethod(data_source_documents)

    def delete_many(self, query):
        """`TopicDataSourceSet.delete(bulk_delete=True)`: each by `delete_data_source`."""
        from text_model.repository.write_topics import delete_data_source
        from text_model.repository.write_unit import write_unit

        with write_unit("topic-data-sources-bulk-delete"):
            for d in self.find_documents(query):
                delete_data_source(d["_id"])


class TopicLinksCursor(Cursor):
    """The default `TopicLinkSetHelper.find` sort `_id` over both classes: each class in its own `_id` order (intra
    links have integer ids, ref links their ObjectId), intra links first (callers split the classes)."""

    def sort(self, key_or_list, direction=1):
        super().sort(key_or_list, direction)
        if [f for f, _ in self._sort] == ["_id"]:
            d = self._sort[0][1]
            self._sort = [("_class_id", d)]
        return self

    def _materialize(self, with_trees=True):
        if self._docs is None and self._sort and self._sort[0][0] == "_class_id":
            d = self._sort[0][1]
            docs = self._collection.find_documents(self._query)
            docs = sorted(docs, key=lambda x: (x["class"] != "intraTopic", x["_id"]), reverse=d == -1)
            docs = docs[self._skip :]
            if self._limit:
                docs = docs[: self._limit]
            from text_model.repository.mongo_face import _project

            self._docs = [_project(x, self._proj) for x in docs]
            return self._docs
        return super()._materialize(with_trees)


INTRA_KEYS = {"class", "fromTopic", "toTopic", "linkType", "dataSource", "generatedBy", "$or", "_id"}


class TopicLinksCollection(_ReadOnly):
    name = "topic_links"

    def find(self, query=None, projection=None):
        return TopicLinksCursor(self, query, projection)

    def count_fast(self, query):
        reader = library_docs.Reader()
        if isinstance(query, RefTopicQuery) and not MONGO_FORMS and set(query) <= {"$or", "class", "charLevelData"}:
            # Ref.topiclinkset().count(): the target search alone, without building the documents
            ids = TopicLinkReader(reader).ref_ids_for_refs([query.oref])
            if not ids:
                return 0
            extra = "" if query.with_char_level_links else " AND matched_text IS NULL"
            return reader.fetch(
                f"SELECT count(*) FROM resource_target WHERE external_resource_id = ANY(%s){extra}", (ids,)
            )[0][0]
        if query == {"class": "refTopic"}:
            return reader.fetch("SELECT count(*) FROM ref_topic_link")[0][0]
        if query == {"class": "intraTopic"}:
            return reader.fetch("SELECT count(*) FROM topic_link")[0][0]
        if not MONGO_FORMS and set(query) == {"class", "is_sheet"} and query["class"] == "refTopic":
            if isinstance(query["is_sheet"], bool):
                return reader.fetch(f"SELECT count(*) FROM ref_topic_link l WHERE {_is_sheet_sql(query['is_sheet'])}")[
                    0
                ][0]
        return None

    def delete_many(self, query):
        """`IntraTopicLinkSet.delete(bulk_delete=True)`, `RefTopicLinkSet.delete(bulk_delete=True)` and the jobs that
        delete links by a query (`update_authors_data`): the links the query finds, deleted in one unit, without the
        model's notifications; the derived rows of their topics follow (Decided 64)."""
        from text_model.repository.write_topics import delete_links_bulk

        docs = self.find_documents(query)
        return delete_links_bulk(
            [d["_id"] for d in docs if d["class"] == "intraTopic"], [d["_id"] for d in docs if d["class"] == "refTopic"]
        )

    def find_documents(self, query, with_trees=True):
        query = query if query is not None else {}
        if not isinstance(query, dict):
            raise UnsupportedQuery(f"topic_links query {query!r} is not supported on Postgres")
        cls = query.get("class")
        docs = []
        if cls in (None, "intraTopic"):
            docs += _matching(self._intra(query), query, _answered_by_intra_sql(query))
        if cls in (None, "refTopic"):
            docs += _matching(self._ref(query), query, _answered_by_ref_sql(query))
        if cls not in (None, "intraTopic", "refTopic"):
            return []
        for hook in MONGO_FORMS:
            docs = hook.documents(query, docs)
        return docs

    @staticmethod
    def _topic_slugs(query) -> list[str] | None:
        """Slugs a query pins at an end (`fromTopic` / `toTopic`, or an `$or` of them)."""
        out = []
        for key in ("fromTopic", "toTopic"):
            v = query.get(key)
            if isinstance(v, str):
                return [v]
            if isinstance(v, dict) and set(v) == {"$in"}:
                return list(v["$in"])
        ors = query.get("$or")
        if isinstance(ors, list) and ors:
            for q in ors:
                if not (isinstance(q, dict) and len(q) == 1 and set(q) <= {"fromTopic", "toTopic"}):
                    return None
                v = next(iter(q.values()))
                if not isinstance(v, str):
                    return None
                out.append(v)
            return out
        return None

    def _intra(self, query) -> list[dict]:
        reader = TopicLinkReader()
        slugs = self._topic_slugs(query)
        link_type = query.get("linkType")
        types = [link_type] if isinstance(link_type, str) else None
        if slugs is None and types is None and "_id" not in query and set(query) - {"class"} - {"generatedBy"}:
            raise UnsupportedQuery(f"intra-topic link query {query!r} is not supported on Postgres")
        ids = None
        if slugs is not None:
            ids = [
                i for (i,) in reader.fetch("SELECT topic_id FROM django_topics_topic WHERE slug = ANY(%s)", (slugs,))
            ]
            if not ids:
                return []
        # a link named by its id (the write path loads the link it updates or deletes)
        cond = query.get("_id")
        link_ids = cond["$in"] if isinstance(cond, dict) and set(cond) == {"$in"} else [cond]
        link_ids = [i for i in link_ids if isinstance(i, int) and not isinstance(i, bool)]
        if "_id" not in query or isinstance(cond, dict) and set(cond) != {"$in"}:
            link_ids = None  # no id, or a condition such as `$ne`: matched on the documents
        return reader.intra_documents(ids, types, link_ids)

    def _ref(self, query) -> list[dict]:
        reader = TopicLinkReader()
        if isinstance(query, RefTopicQuery):
            ids = reader.ref_ids_for_refs([query.oref])
            docs = reader.ref_documents("l.external_resource_id = ANY(%s)", (ids,)) if ids else []
            return index_order(docs, lambda d: d.get("expandedRefs", []), query)
        expanded = query.get("expandedRefs")
        if isinstance(expanded, dict) and set(expanded) == {"$in"}:
            from sefaria.model.text import Ref

            orefs = []
            for tref in expanded["$in"]:
                try:
                    orefs.append(Ref(tref))
                except Exception:  # noqa: BLE001 -- MongoDB matches nothing for a string that is no ref
                    continue
            ids = reader.ref_ids_for_refs(orefs) if orefs else []
            docs = reader.ref_documents("l.external_resource_id = ANY(%s)", (ids,)) if ids else []
            return index_order(docs, lambda d: d.get("expandedRefs", []), query)
        if "_id" in query:
            cond = query["_id"]
            oids = cond["$in"] if isinstance(cond, dict) and set(cond) == {"$in"} else [cond]
            return reader.ref_documents("l.public_id = ANY(%s)", ([str(o) for o in oids],))
        if isinstance(query.get("$and"), list) and set(query) <= {"$and", "class"}:
            # the topic-prompt admin list (sefaria/helper/topic_prompts_admin.py): candidates by the clause that
            # names an id or topics, else the links that have a description; the matcher applies every clause
            clauses = [c for c in query["$and"] if isinstance(c, dict)]
            for clause in clauses:
                if (set(clause) == {"_id"} and isinstance(clause["_id"], ObjectId)) or set(clause) == {"toTopic"}:
                    return self._ref({**clause, "class": "refTopic"})
            if any(k.startswith("descriptions.") for c in clauses for k in c):
                return reader.ref_documents(
                    "EXISTS (SELECT 1 FROM ref_topic_link_description d "
                    "WHERE d.external_resource_id = l.external_resource_id)",
                    (),
                )
        to_topic = query.get("toTopic")
        if isinstance(to_topic, str):
            to_topic = [to_topic]
        elif isinstance(to_topic, dict) and set(to_topic) == {"$in"}:
            to_topic = list(to_topic["$in"])
        else:
            slugs = self._topic_slugs(query)
            to_topic = slugs
        if to_topic is not None:
            types = _strings(query.get("linkType"))
            if types is not None:  # a topic page asks for two of the types (1,215 of the 6,418 links of `moses`)
                return reader.ref_documents("t.slug = ANY(%s) AND lt.slug = ANY(%s)", (to_topic, types))
            return reader.ref_documents("t.slug = ANY(%s)", (to_topic,))
        # the batch jobs (Decided 64): the links of one generator, every link to text or to a sheet, every link
        generated_by = query.get("generatedBy")
        if isinstance(generated_by, str):
            return reader.ref_documents("l.generated_by = %s", (generated_by,))
        if isinstance(query.get("is_sheet"), bool):
            return reader.ref_documents(_is_sheet_sql(query["is_sheet"]), ())
        if set(query) <= {"class"}:
            return reader.ref_documents("TRUE", ())
        raise UnsupportedQuery(f"ref-topic link query {query!r} is not supported on Postgres")


def _is_sheet_sql(is_sheet: bool) -> str:
    """`is_sheet` of a ref-topic link as a condition on `l`: its target is a sheet."""
    exists = "EXISTS (SELECT 1 FROM resource_target s WHERE s.external_resource_id = l.external_resource_id AND s.sheet_id IS NOT NULL)"
    return exists if is_sheet else f"NOT {exists}"


def _strings(cond) -> list[str] | None:
    """The strings a condition names: a string, or `$in` strings; None for any other condition."""
    if isinstance(cond, str):
        return [cond]
    if isinstance(cond, dict) and set(cond) == {"$in"} and all(isinstance(x, str) for x in cond["$in"]):
        return list(cond["$in"])
    return None


def _ends_of_or(query) -> tuple[set, set] | None:
    """The slugs of `$or: [{"fromTopic": slug}, {"toTopic": slug}, ...]`: (at the from end, at the to end), or None
    for another `$or`, or none."""
    ors = query.get("$or")
    if not isinstance(ors, list) or not ors:
        return None
    ends = {"fromTopic": set(), "toTopic": set()}
    for clause in ors:
        if not (isinstance(clause, dict) and len(clause) == 1 and set(clause) <= set(ends)):
            return None
        ((end, slug),) = clause.items()
        if not isinstance(slug, str):
            return None
        ends[end].add(slug)
    return ends["fromTopic"], ends["toTopic"]


def _answered_by_ref_sql(query) -> set:
    """The conditions of a query that the statement of `_ref` applied exactly, so its documents (1,300 for a large
    topic) are not matched against them again. Only the queries by topic; every other one is matched whole."""
    if isinstance(query, RefTopicQuery) or set(query) - {"class", "toTopic", "$or", "linkType"}:
        return set()
    answered = {"class"} if query.get("class") == "refTopic" else set()
    if "toTopic" in query:
        if _strings(query["toTopic"]) is None:
            return set()
        answered.add("toTopic")  # `_ref` reads by it alone: an `$or` beside it is still to be matched
    else:
        ends = _ends_of_or(query)
        if ends is None:
            return set()
        if ends[0] <= ends[1]:  # `_ref` reads the links to every slug named, at either end
            answered.add("$or")
    if _strings(query.get("linkType")) is not None:
        answered.add("linkType")
    return answered


def _answered_by_intra_sql(query) -> set:
    """The same for the statement of `_intra`: it reads the links that have one of the slugs at either end."""
    if set(query) - {"class", "$or", "linkType"}:
        return set()
    ends = _ends_of_or(query)
    if ends is None:
        return set()
    answered = {"class"} if query.get("class") == "intraTopic" else set()
    if ends[0] == ends[1]:
        answered.add("$or")
    if isinstance(query.get("linkType"), str):
        answered.add("linkType")
    return answered


def _matching(docs, query, answered) -> list[dict]:
    rest = {field: cond for field, cond in _plain(query).items() if field not in answered}
    return [d for d in docs if matches(d, rest)] if rest else docs


def _plain(query):
    """The query as the document matcher sees it (a RefTopicQuery is matched by its ref already; `expandedRefs`
    conditions are what the target search answered)."""
    if isinstance(query, RefTopicQuery):
        q = {k: v for k, v in query.items() if k not in ("$or",)}
        return q
    return {k: v for k, v in query.items() if k != "expandedRefs"}


def collection_for(name: str):
    return {
        "topics": TopicsCollection,
        "topic_links": TopicLinksCollection,
        "topic_link_types": TopicLinkTypesCollection,
        "topic_data_sources": TopicDataSourcesCollection,
    }[name]()
