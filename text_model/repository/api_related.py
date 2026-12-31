"""Related resources for the `/api/tm/related` endpoints (text_model/api/related.py): the topics, manuscript pages,
audio clips, guides and web pages attached to a ref, read from RESOURCE_TARGET, ANCHOR and the subtype tables without
building a document per resource.

Which resources a ref has is the rule of `topics.REF_HITS_SQL` (complete-model.md Decided 55-57 and 63; reused here
as it is): a resource is found through what its target points at, a chunk of the ref, a range or section anchor that
holds one, or a node anchor on an ancestor of one. One statement reads the found targets of every kind asked for;
which of the ref's segments a target covers is computed from the placements of the ref (no expansion of an anchor
into its segments, which may be a whole book). What is served of them follows the old `/api/related` and
`/api/related/<ref>/websites` (reader/views.py `related_api`, `websites_api`), in the same order.
"""

from __future__ import annotations

import bisect
import datetime
import json
from dataclasses import dataclass

from text_model.repository import library_docs
from text_model.repository.topics import REF_HITS_SQL

# The found targets themselves (REF_HITS_SQL selects the resource of one kind), with what each points at.
_HEAD, _TAIL = REF_HITS_SQL.split("SELECT external_resource_id FROM hit")
assert _HEAD.count("SELECT rt.external_resource_id FROM") == 3, "topics.REF_HITS_SQL changed shape"
assert _HEAD.count("rt.resource_kind = %(kind)s") == 3 and not _TAIL.strip(), "topics.REF_HITS_SQL changed shape"
TARGETS_SQL = (
    _HEAD.replace("SELECT rt.external_resource_id FROM", "SELECT rt.resource_target_id FROM").replace(
        "rt.resource_kind = %(kind)s", "rt.resource_kind = ANY(%(kinds)s)"
    )
    + """
SELECT rt.resource_kind, rt.external_resource_id, rt.position, rt.chunk_id, rt.anchor_id, a.kind, a.node_id, a.start_chunk_id,
       a.end_chunk_id, lower(a.ordinal_range), upper(a.ordinal_range) - 1, rt.start_seconds, rt.end_seconds
FROM hit
JOIN resource_target rt ON rt.resource_target_id = hit.resource_target_id
LEFT JOIN anchor a ON a.anchor_id = rt.anchor_id
-- a ref-topic link with character offsets is a citation inside the text, not a topic of the passage
-- (`Ref.topiclinkset()` without `with_char_level_links`); a guide is anchored by its target of role `anchor`
WHERE (rt.resource_kind <> 'ref_topic_link' OR rt.matched_text IS NULL)
  AND (rt.resource_kind <> 'guide' OR rt.role = 'anchor')
"""
)

TOPIC_LINKS_SQL = """
SELECT l.external_resource_id, l.public_id, l.topic_id, l.curated_rank_en, l.ranking_scores,
       ds.slug, ds.display_name_en, ds.display_name_he
FROM ref_topic_link l LEFT JOIN topic_data_source ds ON ds.topic_data_source_id = l.topic_data_source_id
WHERE l.external_resource_id = ANY(%s)
"""

# A topic as the panel shows it: its titles (the primary ones are picked by `_primary_title`) and, when published,
# its description.
TOPICS_SQL = """
SELECT t.topic_id, t.slug,
       (SELECT json_agg(json_build_array(tt.language, tt.title_text, tt.is_primary, tt.disambiguation)
                        ORDER BY tt.topic_title_id)
        FROM topic_title tt WHERE tt.topic_id = t.topic_id),
       CASE WHEN t.is_description_published THEN t.description_en END,
       CASE WHEN t.is_description_published THEN t.description_he END,
       t.is_ambiguous
FROM django_topics_topic t WHERE t.topic_id = ANY(%s)
"""

MANUSCRIPT_PAGES_SQL = """
SELECT p.external_resource_id, p.page_key, p.image_url, p.thumbnail_url, m.slug, m.title, m.title_he, m.description,
       m.description_he, m.license, m.source_name
FROM manuscript_page p JOIN manuscript m ON m.manuscript_id = p.manuscript_id
WHERE p.external_resource_id = ANY(%s)
"""

MEDIA_SQL = """
SELECT external_resource_id, media_url, source_name, source_name_he, source_site_url, license, description,
       description_he
FROM media WHERE external_resource_id = ANY(%s)
"""

# The web pages the old endpoint serves: with a title, updated in the last year. `signature` names the set of places
# a page cites, for telling two copies of one page apart from two pages.
WEBPAGES_SQL = """
SELECT w.external_resource_id, w.url, w.title, w.description, w.updated_at, w.linker_hits, w.authors, w.article_source,
       (SELECT string_agg(k.place, '|' ORDER BY k.place)
        FROM (SELECT coalesce('c' || t.chunk_id, 's' || t.sheet_id, t.unresolved_ref,
                              a.kind || coalesce(a.node_id::text, a.start_chunk_id || '-' || a.end_chunk_id)) AS place
              FROM resource_target t LEFT JOIN anchor a ON a.anchor_id = t.anchor_id
              WHERE t.external_resource_id = w.external_resource_id) k) AS signature
FROM webpage w
WHERE w.external_resource_id = ANY(%(ids)s) AND w.title IS DISTINCT FROM '' AND w.updated_at >= %(since)s
"""

SECTION_KINDS = ("ref_topic_link", "manuscript_page", "media", "guide")


@dataclass
class Found:
    """One target of a resource that lies in the ref."""

    kind: str  # of the resource
    resource_id: int
    position: int | None
    ref: str  # the target as a ref
    segments: list  # indexes of the ref's segments it covers, in reading order
    start: object = None  # seconds, of an audio clip
    end: object = None
    detail: dict | None = None  # of a ref-topic link: its topic, ranking and data source


def _primary_title(titles, lang, ambiguous) -> str:
    """`Topic.get_primary_title(lang)`: the first title of the language marked primary, with the disambiguation of the
    first title of that text when it has one ("Peah (a halakhic term)"), else marked as ambiguous when the topic is."""
    title = next((text for language, text, primary, _d in titles if language == lang and primary), "")
    disambiguation = next((d for language, text, _p, d in titles if language == lang and text == title), None)
    if disambiguation:
        return f"{title} ({disambiguation})"
    return f"{title} [Ambiguous]" if ambiguous and title else title


class RefResources:
    """The targets of resources of `kinds` that lie in one ref, read once; `text_model/api/related.py` builds its
    answers from it. Statements: 2 to resolve the ref (3 for a dictionary), 1 for the targets, and 1 for the
    placements that bound anchors reaching out of the ref (plus node rows not read before in this process).

    A target kept as written (`unresolved_ref`: a ref with no text when it was loaded) is not read: it covers no
    segment with text, so no reader of the ref files anything under it. The old endpoint lists such items, under
    segment refs no text has."""

    def __init__(self, oref, kinds=SECTION_KINDS):
        from text_model.repository.addresses import AddressResolver

        self.oref = oref
        self.kinds = list(kinds)
        self.reader = library_docs.Reader()
        self.resolver = AddressResolver(self.reader.connection)
        self.fetch = self.reader.fetch
        self.placements = []
        self.segments: list[str] = []
        self.found: list[Found] = []
        if oref.is_sheet():
            return
        addr = self.resolver.resolve(oref)
        if not addr.ok:
            from text_model.repository.mongo_face import UnsupportedQuery

            msg = f"resources of {addr.tref!r}: the ref does not resolve on Postgres ({addr.reason})"
            raise UnsupportedQuery(msg)
        self.addr = addr
        self.placements = list(addr.placements)
        if self.placements:
            self._read()

    @property
    def statements(self) -> int:
        return self.reader.statements + self.resolver.queries

    def _read(self):
        placements = self.placements
        ordinals = [p.ordinal for p in placements]
        params = {
            "nodes": sorted({p.node_id for p in placements}),
            "chunks": [p.chunk_id for p in placements],
            "s": self.addr.structure_id,
            "lo": ordinals[0],
            "hi": ordinals[-1],
            "ords": ordinals,
            "kinds": self.kinds,
        }
        rows = self.fetch(TARGETS_SQL, params)
        placed = {p.chunk_id: p for p in placements}
        bounds = {c for r in rows if r[5] in ("range", "section") for c in (r[7], r[8])} - set(placed)
        if bounds:
            placed.update(self.resolver._chunk_placements(sorted(bounds)))
        namer = self.resolver._namer(
            [p.node_id for p in placed.values()] + [r[6] for r in rows if r[5] == "node" and r[6] is not None]
        )
        namer.load_headwords([(p.node_id, p.address[0]) for p in placed.values()])
        self.segments = [namer.segment(p) for p in placements]
        index_of = {p.chunk_id: i for i, p in enumerate(placements)}
        under = {}  # node id -> indexes of the segments in or below the node

        def below(node_id):
            if not under:
                for i, p in enumerate(placements):
                    for n in namer.ancestors(p.node_id):
                        under.setdefault(n, []).append(i)
            return under.get(node_id, [])

        for kind, rid, position, chunk, _anchor, a_kind, node, start, end, lo, hi, s0, s1 in rows:
            if chunk is not None:
                ref, segments = self.segments[index_of[chunk]], [index_of[chunk]]
            elif a_kind == "node":
                ref, segments = namer.full_title(node), below(node)
            else:
                a, b = placed.get(start), placed.get(end)
                if a is None or b is None:
                    continue
                ref = namer.section(a, b) if a_kind == "section" else namer.range(a, b)
                segments = list(range(bisect.bisect_left(ordinals, lo), bisect.bisect_right(ordinals, hi)))
            if ref and segments:
                self.found.append(Found(kind, rid, position, ref, segments, s0, s1))

    # ---- the old read's order ---------------------------------------------------------------------------------

    def in_served_order(self, kind, ids=None) -> list[Found]:
        """The found targets of one kind in the order the old endpoint lists their items: resources as MongoDB
        returned them from the index on the stored segment refs (by the smallest of their segment refs in the ref,
        as a string, then by id as a string: `topics.index_order`), the targets of one resource by position.
        `ids`: the ids MongoDB knew the resources by, when they are not the resource ids."""
        of_kind = [f for f in self.found if f.kind == kind]
        first = {}
        for f in of_kind:
            name = min(self.segments[i] for i in f.segments)
            if f.resource_id not in first or name < first[f.resource_id]:
                first[f.resource_id] = name
        ids = ids or {}
        return sorted(
            of_kind,
            key=lambda f: (first[f.resource_id], str(ids.get(f.resource_id, f.resource_id)), f.position or 0),
        )

    # ---- what the answers show of each kind -------------------------------------------------------------------

    def topic_links(self) -> tuple[list[dict], list[Found]]:
        """(topics, links): the ref-topic links in the old order (index order, then `sort_refs_by_relevance` for
        the English interface), each `Found` with `detail` = its row here; and the topics they lead to."""
        from functools import cmp_to_key

        from sefaria.helper.topic import sort_refs_by_relevance

        found = [f for f in self.found if f.kind == "ref_topic_link"]
        if not found:
            return [], []
        rows = {r[0]: r for r in self.fetch(TOPIC_LINKS_SQL, (sorted({f.resource_id for f in found}),))}
        topics = {}
        for tid, slug, titles, d_en, d_he, ambiguous in self.fetch(
            TOPICS_SQL, (sorted({r[2] for r in rows.values()}),)
        ):
            titles = json.loads(titles) if isinstance(titles, str) else titles or []
            en, he = (_primary_title(titles, lang, ambiguous) for lang in ("en", "he"))
            topics[tid] = (tid, slug, en, he, d_en, d_he)
        links = []
        for f in self.in_served_order("ref_topic_link", {rid: r[1] for rid, r in rows.items()}):
            _rid, _public, topic_id, rank_en, scores, ds_slug, ds_en, ds_he = rows[f.resource_id]
            if topic_id not in topics:
                continue
            order = dict(scores or {})
            if rank_en is not None:
                order["curatedPrimacy"] = {**order.get("curatedPrimacy", {}), "en": rank_en}
            order["numSources"] = 0  # `annotate_topic_link` adds it: no link is without `order` when sorted
            f.detail = {
                "topic_id": topic_id,
                "order": order,
                "source": None if ds_slug is None else (ds_slug, ds_en, ds_he),
            }
            links.append(f)
        links.sort(key=cmp_to_key(lambda a, b: sort_refs_by_relevance(a.detail, b.detail, lang="english")))
        return [topics[t] for t in dict.fromkeys(f.detail["topic_id"] for f in links)], links

    def manuscript_pages(self) -> dict:
        ids = sorted({f.resource_id for f in self.found if f.kind == "manuscript_page"})
        return {r[0]: r for r in self.fetch(MANUSCRIPT_PAGES_SQL, (ids,))} if ids else {}

    def media(self) -> dict:
        ids = sorted({f.resource_id for f in self.found if f.kind == "media"})
        return {r[0]: r for r in self.fetch(MEDIA_SQL, (ids,))} if ids else {}

    def webpages(self) -> list[tuple]:
        """(found target, row) of each web page the old endpoint serves, in its order: pages of sites on the allow
        list, with a title, updated in the last year; of the copies of one page (same title, same places cited) the
        latest; each page anchored at the last of its targets in the ref."""
        from sefaria.helper.webpages import domain_for_url, site_data_for_domain

        found = self.in_served_order("webpage")
        if not found:
            return []
        # the old query compares the stored time, read as naive UTC, with the server's local `now()`: kept as it is
        since = (datetime.datetime.now() - datetime.timedelta(days=365)).replace(tzinfo=datetime.UTC)  # noqa: DTZ005
        rows = {
            r[0]: r for r in self.fetch(WEBPAGES_SQL, {"ids": sorted({f.resource_id for f in found}), "since": since})
        }
        sites, picked = {}, {}
        for f in found:
            row = rows.get(f.resource_id)
            if row is None:
                continue
            domain = domain_for_url(row[1])
            if domain not in sites:
                sites[domain] = site_data_for_domain(domain)
            if not (sites[domain] or {}).get("is_whitelisted"):
                continue
            key = (row[2], row[8])
            previous = picked.get(key)
            if previous is None or previous[1][0] == row[0] or previous[1][4] < row[4]:
                picked[key] = (f, row, domain, sites[domain])
        return list(picked.values())
