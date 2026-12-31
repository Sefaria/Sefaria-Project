"""Topics for the `/api/tm/topic` and `/api/tm/topics` endpoints (text_model/api/topics.py): a topic page, the
topic lists and the sized text of refs, read from TOPIC (`django_topics_topic`), TOPIC_TITLE, PERSON_TOPIC,
TOPIC_STAT, TOPIC_LINK, REF_TOPIC_LINK (+ RESOURCE_TARGET, REF_TOPIC_LINK_DESCRIPTION) and CHUNK_EDITION_HTML,
without building a topic or link document per row.

What is served follows `get_topic` (sefaria/helper/topic.py) as the old `/api/v2/topics/<slug>` runs it, and
`bundle_many_texts` (sefaria/views.py) as `/api/bulktext` runs it for the topic page:

* the sources of a topic are its ref-topic links to texts, in the old order (`sort_and_group_similar_refs`, reused as
  it is: by relevance for the interface language, links on overlapping places merged into one);
* the text of a source is, per direction, each segment in the first version (version order) that has it, cut to
  500-600 characters (`TextChunk.as_sized_string`).

Topic pools are Django's (`django_topics`), read through its manager's in-memory map.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from text_model.repository import library_docs
from text_model.repository.api_related import _primary_title

MIN_SOURCES_FOR_TOPIC_DISPLAY = 3  # reader/views.py
SIZED_MIN, SIZED_MAX = 500, 600  # Sefaria.getBulkText(refs, true, 500, 600): what the topic page asks
CHUNKS_FIRST = 60  # chunks of a long source read at first: a sized string rarely needs more

# A topic as a page, a card or a link shows it: its row, its titles and, for a person, the columns its period is
# derived from.
TOPICS_SQL = """
SELECT t.topic_id, t.slug, t.subclass, t.description_en, t.description_he, t.category_description_en,
       t.category_description_he, t.is_description_published, t.is_displayed, t.is_ambiguous, t.data_source_slug,
       t.parasha_name, t.parasha_anchor_id, t.portal_slug, t.image_url, t.image_caption_en, t.image_caption_he,
       t.extra_properties, t.external_links, s.num_text_links, s.num_sheet_links, t.display_position,
       (SELECT json_agg(json_build_array(tt.language, tt.title_text, tt.is_primary, tt.disambiguation)
                        ORDER BY tt.topic_title_id)
        FROM topic_title tt WHERE tt.topic_id = t.topic_id),
       (SELECT json_build_array(p.birth_year, p.death_year, p.birth_year_is_approx, p.death_year_is_approx, p.era,
                                p.generation)
        FROM person_topic p WHERE p.topic_id = t.topic_id)
FROM django_topics_topic t LEFT JOIN topic_stat s ON s.topic_id = t.topic_id
WHERE {where}
"""

# The links between a topic and other topics, in id order (the order the old read groups them in).
INTRA_SQL = """
SELECT l.from_topic_id, l.to_topic_id, lt.slug, l.ranking_scores
FROM (SELECT * FROM topic_link WHERE from_topic_id = %(t)s OR to_topic_id = %(t)s OFFSET 0) l
JOIN topic_link_type lt ON lt.topic_link_type_id = l.topic_link_type_id
ORDER BY l.topic_link_id
"""

# The ref-topic links of a topic to texts (not to sheets), of some link types, with what each points at.
SOURCES_SQL = """
SELECT l.external_resource_id, lt.slug, ds.slug, l.curated_rank_en, l.curated_rank_he, l.editorial_position,
       l.user_votes, l.ranking_scores, rt.chunk_id, rt.anchor_id, rt.unresolved_ref, a.kind, a.node_id,
       a.start_chunk_id, a.end_chunk_id, w.title
FROM ref_topic_link l
JOIN topic_link_type lt ON lt.topic_link_type_id = l.topic_link_type_id
LEFT JOIN topic_data_source ds ON ds.topic_data_source_id = l.topic_data_source_id
JOIN resource_target rt ON rt.external_resource_id = l.external_resource_id
LEFT JOIN anchor a ON a.anchor_id = rt.anchor_id
LEFT JOIN chunk c ON c.chunk_id = coalesce(rt.chunk_id, a.start_chunk_id)
LEFT JOIN work w ON w.work_id = c.work_id
WHERE l.topic_id = %s AND rt.sheet_id IS NULL AND lt.slug = ANY(%s)
ORDER BY l.public_id
"""

# The segments of anchors (ranges, sections, nodes) in reading order, with the node and address each is placed at:
# `ANCHOR_CHUNKS_SQL` of links.py, with the place (a sized text is built section by section).
ANCHOR_SEGMENTS_SQL = """
SELECT a.anchor_id, p.chunk_id, p.ordinal, p.node_id, p.address_numbers
FROM anchor a JOIN LATERAL (
    SELECT p.chunk_id, p.ordinal, p.node_id, p.address_numbers FROM placement p
    WHERE p.structure_id = a.structure_id AND p.ordinal BETWEEN lower(a.ordinal_range) AND upper(a.ordinal_range) - 1
) p ON TRUE
WHERE a.anchor_id = ANY(%(ranges)s) AND 0 <> ALL(p.address_numbers)
UNION ALL
SELECT * FROM (
    WITH RECURSIVE t AS (
        SELECT a.anchor_id, a.node_id FROM anchor a WHERE a.anchor_id = ANY(%(nodes)s)
      UNION ALL
        SELECT t.anchor_id, n.node_id FROM t JOIN node n ON n.parent_id = t.node_id
    )
    SELECT t.anchor_id, p.chunk_id, p.ordinal, p.node_id, p.address_numbers FROM t JOIN placement p ON p.node_id = t.node_id
    WHERE 0 <> ALL(p.address_numbers)
) sub
"""

DESCRIPTIONS_SQL = """
SELECT external_resource_id, language, title, learning_prompt, ai_draft_title, ai_draft_context, is_published,
       review_state
FROM ref_topic_link_description WHERE external_resource_id = ANY(%s)
"""

# Per chunk and side, the string of the first version in version order (versions.order_key) that has one. A side is
# the versions of one direction, or of one language (a reader's translation language).
_SIDE_SQL = """
(SELECT DISTINCT ON (ce.chunk_id) ce.chunk_id, {side}::text, ce.edition_id, h.html,
        CASE WHEN h.html IS NULL THEN ce.string_ids END, CASE WHEN h.html IS NULL THEN ce.string_separator END,
        c.work_id
 FROM chunk_edition ce
 JOIN chunk c ON c.chunk_id = ce.chunk_id
 JOIN edition e ON e.edition_id = ce.edition_id
 JOIN edition_work ew ON ew.edition_id = ce.edition_id AND ew.work_id = c.work_id
 LEFT JOIN chunk_edition_html h ON h.chunk_id = ce.chunk_id AND h.edition_id = ce.edition_id
 WHERE ce.chunk_id = ANY(%(chunks)s) AND {cond} AND (h.html IS NULL OR h.html <> '')
 ORDER BY ce.chunk_id, ew.priority IS NULL, ew.priority DESC, NOT ew.is_primary_edition, e.title)
"""
TEXT_SQL = (
    _SIDE_SQL.format(side="'he'", cond="e.direction = 'rtl'")
    + "UNION ALL"
    + _SIDE_SQL.format(side="'en'", cond="{translation}")
)

LIST_SQL = """
SELECT t.topic_id, t.slug, t.description_en, t.description_he, t.category_description_en, t.category_description_he,
       t.is_description_published, t.is_displayed, t.is_ambiguous, t.data_source_slug, t.display_position,
       s.num_text_links, s.num_sheet_links
FROM django_topics_topic t LEFT JOIN topic_stat s ON s.topic_id = t.topic_id
WHERE t.is_displayed IS DISTINCT FROM FALSE AND (s.num_text_links > 0 OR s.num_sheet_links > 0)
"""

LIST_TITLES_SQL = """
SELECT topic_id, language, title_text, is_primary, disambiguation FROM topic_title
WHERE topic_id = ANY(%s) ORDER BY topic_title_id
"""


def _loaded(value):
    return json.loads(value) if isinstance(value, str) else value


def pools_by_slug() -> dict:
    """slug -> its pools: the map `Topic.get_pools` reads (Django's topic pool management, `TopicManager.slug_to_pools`),
    built here at most once per request (the manager rebuilds it on every lookup while it is empty, as on a database
    without pools: one statement per topic)."""
    from django_topics.models import Topic as DjangoTopic

    manager = DjangoTopic.objects
    if not manager.slug_to_pools:
        manager.build_slug_to_pools_cache()
    return manager.slug_to_pools


def _has_text(*values) -> bool:
    return any(isinstance(v, str) and len(v) > 0 for v in values)


@dataclass
class TopicRow:
    """One topic, as read by TOPICS_SQL."""

    topic_id: int
    slug: str
    subclass: str | None
    description: dict
    category_description: dict
    description_published: bool
    displayed: bool | None
    ambiguous: bool | None
    data_source: str | None
    parasha: str | None
    parasha_anchor_id: int | None
    portal_slug: str | None
    image: dict | None
    properties: dict
    num_text: int
    num_sheets: int
    display_position: object
    titles: list = field(default_factory=list)
    person: list | None = None

    def title(self, lang) -> str:
        return _primary_title(self.titles, lang, self.ambiguous)

    @property
    def primary_title(self) -> dict:
        return {"en": self.title("en"), "he": self.title("he")}

    def should_display(self, min_sources=1, textual_only=False) -> bool:
        """`Topic.should_display`."""
        count = self.num_text if textual_only else self.num_text + self.num_sheets
        described = _has_text(*self.description.values(), *self.category_description.values())
        return self.displayed is not False and (count >= min_sources or described or self.data_source == "sefaria")

    def served_description(self) -> dict | None:
        """The description `get_topic` serves: only a published one."""
        return self.description if self.description_published else None

    def time_period(self) -> dict | None:
        """`PersonTopic.contents(annotate_time_period=True)`: the most accurate period of a person's life, named."""
        if self.subclass not in ("person", "author"):
            return None
        from sefaria.model.timeperiod import LifePeriod

        def prop(key, default=None):
            return (self.properties.get(key) or {}).get("value", default)

        if prop("birthYear") and prop("deathYear"):
            period = LifePeriod(
                {
                    "start": prop("birthYear"),
                    "startIsApprox": prop("birthYearIsApprox", False),
                    "end": prop("deathYear"),
                    "endIsApprox": prop("deathYearIsApprox", False),
                }
            )
        elif prop("birthYear") and prop("era", "CO"):
            period = LifePeriod({"start": prop("birthYear"), "startIsApprox": prop("birthYearIsApprox", False)})
        elif prop("deathYear"):
            period = LifePeriod({"end": prop("deathYear"), "endIsApprox": prop("deathYearIsApprox", False)})
        elif prop("generation"):
            period = LifePeriod().load({"symbol": prop("generation")})
        elif prop("era"):
            period = LifePeriod().load({"symbol": prop("era")})
        else:
            period = None
        if period is None:
            return None
        return {
            "name": {"en": period.primary_name("en"), "he": period.primary_name("he")},
            "yearRange": {
                "en": re.sub(r"[()]", "", period.period_string("en")),
                "he": re.sub(r"[()]", "", period.period_string("he")),
            },
        }


_PERSON_KEYS = ("birthYear", "deathYear", "birthYearIsApprox", "deathYearIsApprox", "era", "generation")
_LINK_KEYS = {"en_wiki": "enWikiLink", "he_wiki": "heWikiLink", "je": "jeLink", "en_nli": "enNliLink", "he_nli": "heNliLink"}  # fmt: skip


def _lang(en, he) -> dict:
    return {k: v for k, v in (("en", en), ("he", he)) if v is not None}


def _topic_row(r) -> TopicRow:
    (tid, slug, subclass, d_en, d_he, cd_en, cd_he, published, shown, ambiguous, data_source, parasha, anchor,
     portal, img, cap_en, cap_he, extra, external, n_text, n_sheet, position, titles, person) = r  # fmt: skip
    props = {}
    for kind, link in (_loaded(external) or {}).items():
        if kind in _LINK_KEYS:
            props[_LINK_KEYS[kind]] = {"value": link.get("url")}
    person = _loaded(person)
    if person is not None:
        for key, value in zip(_PERSON_KEYS, person, strict=True):
            if value is not None:
                props[key] = {"value": value}
    for key, value in (_loaded(extra) or {}).items():
        props[key] = value
    return TopicRow(
        tid,
        slug,
        subclass,
        _lang(d_en, d_he),
        _lang(cd_en, cd_he),
        bool(published),
        shown,
        ambiguous,
        data_source,
        parasha,
        anchor,
        portal,
        None if img is None else {"uri": img, "caption": {"en": cap_en, "he": cap_he}},
        props,
        n_text or 0,
        n_sheet or 0,
        position,
        [tuple(t) for t in _loaded(titles) or []],
        person,
    )


@dataclass
class Source:
    """One source of a topic: a place in a text, with how it is ranked and described for this topic."""

    resource_id: int
    link_type: str
    order: dict | None
    descriptions: dict
    ref: str | None = None
    book: str | None = None
    # its segments in reading order, each `(chunk, section, number)` (`section`: the node and the address above the
    # segment; `number`: the segment's); empty for an address without text
    segments: list = field(default_factory=list)


class TopicRead:
    """Reads for the topic endpoints on one connection; `statements` counts them."""

    def __init__(self):
        from text_model.repository.addresses import AddressResolver

        self.reader = library_docs.Reader()
        self.resolver = AddressResolver(self.reader.connection)
        self.fetch = self.reader.fetch

    @property
    def statements(self) -> int:
        return self.reader.statements + self.resolver.queries

    # ---- topics ---------------------------------------------------------------------------------------------------

    def topics(self, slugs=None, ids=None) -> list[TopicRow]:
        """The topics named `slugs`, or with `ids`: 1 statement."""
        if slugs is not None:
            where, values = "t.slug = ANY(%s)", list(slugs)
        else:
            where, values = "t.topic_id = ANY(%s)", list(ids)
        if not values:
            return []
        return [_topic_row(r) for r in self.fetch(TOPICS_SQL.format(where=where), (values,))]

    def topic(self, slug: str) -> TopicRow | None:
        found = self.topics(slugs=[slug])
        return found[0] if found else None

    def parasha_ref(self, topic: TopicRow) -> dict | None:
        """`ref` of a parasha topic: its anchor as `{en, he, url}`."""
        if topic.parasha_anchor_id is None:
            return None
        from sefaria.model.text import Ref

        tref = self.resolver.anchor_refs([topic.parasha_anchor_id]).get(topic.parasha_anchor_id)
        if tref is None:
            return None
        oref = Ref(tref)
        return {"en": oref.normal(), "he": oref.he_normal(), "url": oref.url()}

    # ---- links to other topics --------------------------------------------------------------------------------

    def link_groups(self, topic: TopicRow) -> tuple[list[dict], list[TopicRow]]:
        """(groups, possibilities). The groups are `group_links_by_type("intraTopic", links, annotate_links=True,
        group_related=True)` of the topic's links, in the old order, each `{slug, title, pluralTitle, shouldDisplay,
        links: [(topic row, tfidf or None)]}`; `possibilities` are the topics an ambiguous name may mean. 2
        statements (1 when the topic has no links)."""
        from sefaria.model import library
        from sefaria.model.topic import TopicLinkType

        rows = self.fetch(INTRA_SQL, {"t": topic.topic_id})
        if not rows:
            return [], []
        others = {}
        for from_id, to_id, _type, _scores in rows:
            others[from_id if to_id == topic.topic_id else to_id] = None
        found = {t.topic_id: t for t in self.topics(ids=[i for i in others if i is not None])}
        groups, seen, possibilities = {}, {}, []
        for from_id, to_id, type_slug, scores in rows:
            inverse = to_id == topic.topic_id
            other = found.get(from_id if inverse else to_id)
            if type_slug == TopicLinkType.possibility_type and other is not None:
                possibilities.append(other)
            link_type = library.get_topic_link_type(type_slug)
            if link_type.get("groupRelated", inverse, False):
                link_type = library.get_topic_link_type(TopicLinkType.related_type)
            slug = link_type.get("slug", inverse)
            other_id = from_id if inverse else to_id
            if other_id in seen.setdefault(slug, set()):
                continue
            seen[slug].add(other_id)
            if other is None:
                continue
            tfidf = None if scores is None else scores.get("fromTfidf" if inverse else "toTfidf", 0)
            if slug not in groups:
                groups[slug] = {
                    "slug": slug,
                    "title": link_type.get("displayName", inverse),
                    "pluralTitle": link_type.get("pluralDisplayName", inverse, None) or None,
                    "shouldDisplay": link_type.get("shouldDisplay", inverse, False),
                    "links": [],
                }
            groups[slug]["links"].append((other, tfidf))
        return list(groups.values()), possibilities

    # ---- sources ----------------------------------------------------------------------------------------------

    def sources(self, topic: TopicRow, link_types, lang: str) -> list[Source]:
        """The topic's sources of `link_types`, as `get_topic(ref_link_type_filters=link_types)` lists its refs that
        are not sheets, in that order: sorted for the interface language `lang` ("english" / "hebrew"), links on
        overlapping places merged into the first (`sort_and_group_similar_refs`). 4 to 6 statements."""
        from sefaria.helper.topic import sort_and_group_similar_refs
        from sefaria.model.text import Ref
        from sefaria.system.exceptions import InputError
        from text_model.repository.topics import _number, expanded_of_unresolved

        rows = self.fetch(SOURCES_SQL, (topic.topic_id, list(link_types)))
        if not rows:
            return []
        descriptions = {}
        for rid, language, title, prompt, ai_title, ai_context, published, state in self.fetch(
            DESCRIPTIONS_SQL, ([r[0] for r in rows],)
        ):
            d = {"title": title, "prompt": prompt, "ai_title": ai_title, "ai_context": ai_context,
                 "published": published, "review_state": state}  # fmt: skip
            descriptions.setdefault(rid, {})[language] = {k: v for k, v in d.items() if v is not None}
        ranges = sorted({r[9] for r in rows if r[9] is not None and r[11] != "node"})
        nodes = sorted({r[9] for r in rows if r[9] is not None and r[11] == "node"})
        covered, placed = {}, {}
        if ranges or nodes:
            found = self.fetch(ANCHOR_SEGMENTS_SQL, {"ranges": ranges, "nodes": nodes})
            for anchor_id, chunk_id, _ordinal, node_id, address in sorted(found, key=lambda x: (x[0], x[2])):
                covered.setdefault(anchor_id, []).append(chunk_id)
                placed[chunk_id] = ((node_id, tuple(address[:-1])), address[-1])
        targets, links = {}, []
        for r in rows:
            (rid, link_type, data_source, rank_en, rank_he, position, votes, scores, chunk, anchor, unresolved,
             _kind, _node, _start, _end, _work) = r  # fmt: skip
            if chunk is not None:
                expanded = [chunk]
            elif anchor is not None:
                expanded = covered.get(anchor, [])
            else:
                try:  # `ref_topic_link_is_displayable`: a link on a ref the library does not know is not served
                    Ref(unresolved)
                except InputError:
                    continue
                expanded = expanded_of_unresolved(unresolved)
            targets[rid] = (r, expanded)
            link = {"topic": topic.slug, "linkType": link_type, "ref": rid, "expandedRefs": expanded, "is_sheet": False}
            if data_source is not None:
                link["dataSource"] = data_source
            order = dict(scores or {})
            if rank_en is not None or rank_he is not None:
                order["curatedPrimacy"] = {**order.get("curatedPrimacy", {}), **_lang(rank_en, rank_he)}
            if position is not None:
                order["custom_order"] = _number(position)
            if votes is not None:
                order["user_votes"] = _number(votes)
            if order or scores is not None:
                link["order"] = order
            if rid in descriptions:
                link["descriptions"] = descriptions[rid]
            links.append(link)
        merged = sort_and_group_similar_refs(links, lang)
        kept = [targets[link["ref"]][0] for link in merged]
        names, anchor_names = self.resolver.refs_for(
            [r[8] for r in kept if r[8] is not None],
            {r[9]: (r[9], r[11], r[12], r[13], r[14]) for r in kept if r[9] is not None}.values(),
        )
        out = []
        for link in merged:
            r, _expanded = targets[link["ref"]]
            chunk, anchor, unresolved, work = r[8], r[9], r[10], r[15]
            if chunk is not None:
                ref, chunks = names.get(chunk), [(chunk, None, None)]
            elif anchor is not None:
                ref, chunks = anchor_names.get(anchor), [(c, *placed[c]) for c in covered.get(anchor, [])]
            else:
                ref, chunks = unresolved, []
            if work is None and ref:
                try:
                    work = Ref(ref).index.title
                except InputError:
                    work = None
            out.append(
                Source(r[0], link["linkType"], link.get("order"), link.get("descriptions") or {}, ref, work, chunks)
            )
        return out

    # ---- text ---------------------------------------------------------------------------------------------------

    def sized_texts(self, chunk_lists, translation=None) -> list[dict]:
        """For each `(segments, start)`, the segments of a ref as `(chunk, section, number)` in reading order and the
        number its first section starts at: `{"he", "en"}`, the text
        `/api/bulktext?asSizedString=true&minChar=500&maxChar=600` gives of it. `he` is read from the right-to-left
        versions, `en` from the left-to-right ones or, with `translation` (a language code), from the versions in
        that language. 1 statement (2 when a long ref needs more of its chunks; the pieces of a cell with no stored
        rendering are read besides)."""
        out = [None] * len(chunk_lists)
        cells = self._cells({c for chunks, _n in chunk_lists for c, *_p in chunks[:CHUNKS_FIRST]}, translation)
        late = []
        for i, (chunks, start) in enumerate(chunk_lists):
            out[i] = _sized_sides(chunks[:CHUNKS_FIRST], start, cells)
            if len(chunks) > CHUNKS_FIRST and any(len(out[i][side]) < SIZED_MAX for side in ("he", "en")):
                late.append(i)
        if late:
            cells.update(self._cells({c for i in late for c, *_p in chunk_lists[i][0][CHUNKS_FIRST:]}, translation))
            for i in late:
                out[i] = _sized_sides(*chunk_lists[i], cells)
        return out

    def _cells(self, chunk_ids, translation) -> dict:
        """{(chunk, side): html} of the chunks."""
        if not chunk_ids:
            return {}
        from text_model.repository import text_content, text_plain

        cond = "e.direction = 'ltr'" if not translation else "e.language = %(translation)s"
        rows = self.fetch(
            TEXT_SQL.format(translation=cond), {"chunks": sorted(chunk_ids), "translation": translation or None}
        )
        cells, missing = {}, []
        for chunk, side, edition, html, string_ids, separator, work in rows:
            if html is None:
                missing.append((chunk, side, edition, string_ids, separator, work))
            else:
                cells[(chunk, side)] = html
        if missing:
            rules = {}
            for work in {m[5] for m in missing}:
                editions = sorted({m[2] for m in missing if m[5] == work})
                for edition, rule in text_content.rules_for(self.reader, work, editions).items():
                    rules[(work, edition)] = rule
            rendered = text_plain.cells_html(
                self.reader, [(c, e, sids, sep, rules.get((w, e))) for c, _s, e, sids, sep, w in missing]
            )
            for (chunk, side, *_rest), html in zip(missing, rendered):
                cells[(chunk, side)] = html
        return cells

    def ref_chunks(self, orefs) -> list[list[tuple]]:
        """The segments of each ref as `(chunk, section, number)`, in reading order (empty for a ref without text): 2
        statements for all of them."""
        return [
            [(p.chunk_id, (p.node_id, tuple(p.address[:-1])), p.address[-1]) for p in a.placements] if a.ok else []
            for a in self.resolver.resolve_many(list(orefs))
        ]

    # ---- the list ---------------------------------------------------------------------------------------------

    def listed(self, pool: str) -> list[TopicRow]:
        """`get_all_topics(limit=0, min_sources=MIN_SOURCES_FOR_TOPIC_DISPLAY, textual_only=True)`: the topics of
        `pool` a list shows, most sources first. 3 statements (1 when the pool is empty)."""
        from django_topics.models import Topic as DjangoTopic

        # the slugs of the pool in one statement on Django's tables (the manager's map is rebuilt on every call while
        # it is empty, as on a database without pools)
        in_pool = set(DjangoTopic.objects.get_topic_slugs_by_pool(pool))
        rows = []
        for r in self.fetch(LIST_SQL) if in_pool else ():
            tid, slug, d_en, d_he, cd_en, cd_he, published, shown, ambiguous, source, position, n_text, n_sheet = r
            if slug not in in_pool:
                continue
            row = TopicRow(
                tid, slug, None, _lang(d_en, d_he), _lang(cd_en, cd_he), bool(published), shown, ambiguous, source,
                None, None, None, None, {}, n_text or 0, n_sheet or 0, position,
            )  # fmt: skip
            if row.should_display(MIN_SOURCES_FOR_TOPIC_DISPLAY, textual_only=True):
                rows.append(row)
        rows.sort(key=lambda t: (-(t.num_text + t.num_sheets), t.topic_id))
        by_id = {t.topic_id: t for t in rows}
        for tid, language, text, primary, disambiguation in self.fetch(LIST_TITLES_SQL, (list(by_id),)):
            by_id[tid].titles.append((language, text, primary, disambiguation))
        return rows


def _sized_sides(chunks, start, cells) -> dict:
    """The sized string of each side, over the segments as the old text array holds them: a list per section, from
    its first segment (the ref's first one in the first section) to its last one with text in the side's versions,
    with `""` where the versions lack a segment (a segment no version has is no chunk: counted from the numbers). A
    section without text adds nothing. `start` None: the numbers are not positions (a text numbered with offsets), so
    the empty segments before a section's first chunk are not counted."""
    out = {}
    for side in ("he", "en"):
        segments, section, expected = [], [], start
        for i, (chunk, key, number) in enumerate(chunks):
            if isinstance(number, int) and isinstance(expected, int) and number > expected:
                section += [""] * (number - expected)
            section.append(cells.get((chunk, side), ""))
            expected = number + 1 if isinstance(number, int) else None
            if i + 1 == len(chunks) or chunks[i + 1][1] != key:
                expected = None if start is None else 1
                while section and not section[-1]:
                    section.pop()
                segments += section
                section = []
        out[side] = sized_string(segments)
    return out


def sized_string(segments, min_char=SIZED_MIN, max_char=SIZED_MAX) -> str:
    """`TextChunk.as_sized_string` over the strings of a ref's segments ("" for a segment the versions lack; those
    after the last one with text are not part of the old array): the text up to a segment boundary between the two
    lengths, else cut at a period, semicolon, comma or space, footnotes removed."""
    from bs4 import BeautifulSoup

    from sefaria.model.text import TextChunk
    from sefaria.utils.util import truncate_string

    segments = list(segments)
    while segments and not segments[-1]:
        segments.pop()
    previous, accumulator = None, ""
    for segment in segments:
        segment = TextChunk.strip_itags(segment)
        joiner = " " if previous is not None else ""
        previous = accumulator
        accumulator += joiner + segment
        if len(accumulator) > max_char >= len(previous) >= min_char:
            return previous[:-1] + "…" if previous[-1] == "." else previous + "…"
        if len(accumulator) > max_char and min_char > len(previous):
            cut = truncate_string(segment, min_char - len(previous), max_char - len(previous))
            return str(BeautifulSoup(previous + joiner + cut, "html.parser"))
    return accumulator


# ---- the topics table of contents (the library's, in memory) ------------------------------------------------------

_TOC_INDEX: dict = {}


def toc_index() -> dict:
    """{"paths": slug -> the categories above it, outermost first ([{slug, en, he}]), "nodes": slug -> its node,
    "top": the top level}, of `library.get_topic_toc()`; kept while the library serves the same tree. The rules are
    reader-next's `topicTocCategoryPaths` and `findTopicTocNode` (a topic under two categories: the path of the last
    one walked, the node of the first one found)."""
    from sefaria.model import library

    toc = library.get_topic_toc()
    if _TOC_INDEX.get("toc") is not toc:
        paths, nodes = {}, {}

        def walk(node, above):
            paths[node["slug"]] = above
            nodes.setdefault(node["slug"], node)
            title = node.get("primaryTitle") or {}
            here = [*above, {"slug": node["slug"], "en": title.get("en", ""), "he": title.get("he", "")}]
            for child in node.get("children") or []:
                walk(child, here)

        for node in toc:
            walk(node, [])
        _TOC_INDEX.clear()
        _TOC_INDEX.update(toc=toc, paths=paths, nodes=nodes, top=toc)
    return _TOC_INDEX
