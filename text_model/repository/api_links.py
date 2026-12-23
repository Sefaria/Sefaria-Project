"""Links for the `/api/tm/links` endpoints (text_model/api/links.py): what a reader needs of the links of a ref, read
from LINK, LINK_END and ANCHOR without building a link document per link.

Which links a ref has is `links.py`'s rule (complete-model.md Decided 55; `links._REF_HITS_SQL`, reused here as it
is): a link is found through what its end points at. What is served of them follows `get_links`
(sefaria/client/wrapper.py), which the old `/api/links` runs:

* the anchor is the found end (the first one when both ends lie in the ref); a link whose anchor is not at segment
  level (a section or node anchor), or names a Talmud chapter or a parasha, is not served;
* the source is the other end; a source above section level is not served;
* category, collective title and `sourceHasEn` as `format_link_object_for_client` gives them.

One statement reads every link of the ref as one lean row (`LEAN_SQL`); names, Hebrew refs and text are read only
for the links an answer lists.
"""

from __future__ import annotations

import functools
from dataclasses import dataclass, field

from text_model.repository import links as links_repo
from text_model.repository import text_plain
from text_model.repository import versions as versions_repo
from text_model.repository.addresses import Placement, format_ref

MAX_INT = 2147483647

# The found ends with what they point at (links._REF_HITS_SQL selects only link and position).
_HITS_SQL = links_repo._REF_HITS_SQL.replace(
    "SELECT e.link_id, e.position FROM", "SELECT e.link_id, e.position, e.chunk_id, e.anchor_id FROM"
)
assert _HITS_SQL.count("e.chunk_id, e.anchor_id FROM") == 3, "links._REF_HITS_SQL changed shape"

# One row per link of the ref: the anchor end (the found end, the first of two), the other end, its work, and
# whether the other end's chunk has text in a left-to-right edition (NULL: no text in any edition).
LEAN_SQL = (
    _HITS_SQL
    + """, picked AS MATERIALIZED (
    SELECT DISTINCT ON (link_id) link_id, position, chunk_id, anchor_id FROM hit ORDER BY link_id, position
)
SELECT p.link_id, t.slug, p.position, p.chunk_id, p.anchor_id, pa.kind, lower(pa.ordinal_range),
       upper(pa.ordinal_range) - 1, pa.start_chunk_id, pa.end_chunk_id,
       s.chunk_id, s.anchor_id, sa.kind, sa.node_id, sa.start_chunk_id, sa.end_chunk_id, sa.structure_id,
       lower(sa.ordinal_range), upper(sa.ordinal_range) - 1,
       coalesce(c.work_id, st.work_id),
       (SELECT bool_or(ed.direction = 'ltr') FROM chunk_edition ce JOIN edition ed ON ed.edition_id = ce.edition_id
        WHERE ce.chunk_id = s.chunk_id)
FROM picked p
JOIN link_end s ON s.link_id = p.link_id AND s.position = 1 - p.position
JOIN link l ON l.link_id = p.link_id
LEFT JOIN link_type t ON t.link_type_id = l.link_type_id
LEFT JOIN chunk c ON c.chunk_id = s.chunk_id
LEFT JOIN anchor pa ON pa.anchor_id = p.anchor_id
LEFT JOIN anchor sa ON sa.anchor_id = s.anchor_id
LEFT JOIN structure st ON st.structure_id = sa.structure_id
"""
)

# LEAN_SQL for the links that lead into some books only (a list filtered to a book, a commentator or a small
# category): the other end's work is tested before the rest is read of a link.
LEAN_IN_BOOKS_SQL = (
    LEAN_SQL
    + "WHERE coalesce(c.work_id, st.work_id) IN (SELECT w.work_id FROM work w WHERE w.title = ANY(%(titles)s))\n"
)

WORK_TITLES_SQL = "SELECT work_id, title FROM work WHERE work_id = ANY(%s)"

# Essay links: the edition selector and display texts of each end.
ESSAY_DETAILS_SQL = """
SELECT e.link_id, e.position, d.edition_selector, d.display_text_en, d.display_text_he
FROM link_end e JOIN link_end_detail d ON d.link_end_id = e.link_end_id
WHERE e.link_id = ANY(%s)
"""

# The editions with text in an address range of a node (a section, or a range of segments).
EDITIONS_IN_SQL = """
SELECT i.k, array_agg(DISTINCT ce.edition_id)
FROM unnest(%s::int[], %s::int[], %s::text[], %s::text[]) AS i(k, node_id, lo, hi)
JOIN placement p ON p.node_id = i.node_id
     AND p.address_numbers >= CASE WHEN i.lo = '' THEN '{}'::int[] ELSE string_to_array(i.lo, '/')::int[] END
     AND p.address_numbers <= string_to_array(i.hi, '/')::int[]
     AND 0 <> ALL(p.address_numbers)
JOIN chunk_edition ce ON ce.chunk_id = p.chunk_id
GROUP BY i.k
"""

CELLS_SQL = """
SELECT ce.chunk_id, ce.edition_id, h.html,
       CASE WHEN h.html IS NULL THEN ce.string_ids END, CASE WHEN h.html IS NULL THEN ce.string_separator END
FROM chunk_edition ce
LEFT JOIN chunk_edition_html h ON h.chunk_id = ce.chunk_id AND h.edition_id = ce.edition_id
WHERE ce.chunk_id = ANY(%s) AND ce.edition_id = ANY(%s)
"""


@dataclass
class Target:
    """What one end of a link points at."""

    chunk_id: int | None
    anchor_id: int | None
    kind: str  # chunk | range | section | node
    node_id: int | None = None
    start_chunk_id: int | None = None
    end_chunk_id: int | None = None
    lo: int | None = None
    hi: int | None = None
    structure_id: int | None = None

    @property
    def key(self):
        return self.chunk_id if self.chunk_id is not None else -self.anchor_id


@dataclass
class Lean:
    """One link of a ref."""

    link_id: int
    type: str
    position: int  # of the anchor end
    anchor: Target
    source: Target
    work_id: int | None
    has_en: bool | None
    segments: list = field(default_factory=list)  # indexes of the ref's segments the anchor covers
    book: Book | None = None
    prefix: str = ""  # a link of the base text shown on a bound commentary (BOUND_TEXTS): what its anchor's refs gain


@dataclass(frozen=True)
class Book:
    """The work a link leads to, as the reader groups links: `category` and `collective` depend on the link type."""

    category: str
    collective_en: str
    collective_he: str
    index_title: str


@dataclass
class SourceName:
    """A link's source as a ref with its parts."""

    ref: str
    node_id: int
    sections: tuple  # displayed address of the ref (of its start, for a range)
    to_sections: tuple
    depth: int  # address levels of its node (0: a node without text of its own)
    dictionary: bool = False


@functools.lru_cache(maxsize=1)
def _unserved_anchor_refs() -> frozenset:
    """Refs `get_links` never serves links of: Talmud chapters and parashot (segment ranges in form)."""
    from sefaria.helper.text import get_parasha_ref_set, get_talmud_perek_ref_set

    return get_talmud_perek_ref_set() | get_parasha_ref_set()


def _book(index, link_type: str) -> Book:
    """`format_link_object_for_client`: category and collective title of a link into `index`."""
    from sefaria.utils.hebrew import hebrew_term

    category = index.get_primary_category()
    if link_type == "commentary":
        en = getattr(index, "collective_title", index.title)
        he = hebrew_term(getattr(index, "collective_title", index.get_title("he")))
    else:
        en, he = index.title, index.get_title("he")
    if link_type == "essay":
        category = "Essay"
    elif link_type != "commentary" and category == "Commentary":
        category = "Quoting Commentary"
    return Book(category, en, he, index.title)


# `get_links`: a commentary bound to its base text also shows the base text's links, as though they were its own
# ("Steinsaltz on Berakhot 2a:1" lists what "Berakhot 2a:1" links to).
BOUND_TEXTS = ("Steinsaltz on ",)


class RefLinks:
    """The links of one ref, read once; the answers of text_model/api/links.py are built from it. `titles`: only
    the links that lead into these books (the statement reads no other)."""

    def __init__(self, oref, titles=None):
        self.oref = oref
        self.titles = None if titles is None else sorted(titles)
        self.reader = links_repo.LinkReader()
        self.fetch = self.reader.reader.fetch
        self.resolver = self.reader.resolver
        self.addr = self.reader.address(oref)
        self.placements = list(self.addr.placements) if self.addr is not None else []
        self.placed: dict[int, Placement] = {p.chunk_id: p for p in self.placements}
        self.namer = None
        self._named_nodes: set = set()
        self._anchored_nodes: set = set()  # nodes that node anchors name
        self.links: list[Lean] = []
        self._read()
        self._add_base_text_links()

    @property
    def statements(self) -> int:
        return self.reader.statements

    # ---- reading ------------------------------------------------------------------------------------------------

    def _read(self):
        params = self.reader._ref_params(self.addr)
        if params is None:
            return
        index_of = {p.chunk_id: i for i, p in enumerate(self.placements)}
        ordinals = [p.ordinal for p in self.placements]
        if self.titles is None:
            rows = self.fetch(LEAN_SQL, params)
        else:
            rows = self.fetch(LEAN_IN_BOOKS_SQL, {**params, "titles": self.titles})
        rows.sort(key=lambda r: r[0])  # link id order: the order the old read lists links in
        links = []
        for (
            link_id,
            slug,
            position,
            a_chunk,
            a_anchor,
            a_kind,
            a_lo,
            a_hi,
            a_start,
            a_end,
            s_chunk,
            s_anchor,
            s_kind,
            s_node,
            s_start,
            s_end,
            s_structure,
            s_lo,
            s_hi,
            work_id,
            has_ltr,
        ) in rows:
            if a_chunk is not None:
                segments = [index_of[a_chunk]] if a_chunk in index_of else []
                anchor = Target(a_chunk, None, "chunk")
            elif a_kind == "range":
                segments = [i for i, o in enumerate(ordinals) if a_lo <= o <= a_hi]
                anchor = Target(None, a_anchor, "range", None, a_start, a_end, a_lo, a_hi)
            else:
                continue  # a section or a node: not a segment-level anchor
            if not segments:
                continue
            if s_chunk is not None:
                source = Target(s_chunk, None, "chunk")
            else:
                source = Target(None, s_anchor, s_kind, s_node, s_start, s_end, s_lo, s_hi, s_structure)
            links.append(Lean(link_id, slug or "", position, anchor, source, work_id, has_ltr, segments))
        self.links = self._served(self._anchored_here(links))

    def _anchored_here(self, links) -> list[Lean]:
        """For a ref below its section: without the links whose first end lies elsewhere in the same section.

        The old read is asked for sections, and there a link between two places of one section is anchored at its
        first end only (`get_links`: "If both sides of the ref are in the same section of a text, only one direction
        will be used"), so the reader shows it on that verse alone. A verse or a range of verses answers the same."""
        from sefaria.system.exceptions import InputError

        oref = self.oref
        try:
            first = oref.starting_ref() if oref.is_range() else oref
            if not first.is_segment_level():
                return links
            section = first.section_ref()
            if oref.is_range() and oref.ending_ref().section_ref() != section:
                return links
            addr = self.reader.address(section)
        except (InputError, AttributeError, links_repo.UnsupportedQuery):
            return links
        if addr is None or not addr.placements or len(addr.placements) == len(self.placements):
            return links
        chunks = set(addr.chunk_ids)
        lo, hi = addr.ordinal_range

        def elsewhere_in_section(end) -> bool:
            if end.chunk_id is not None:
                return end.chunk_id in chunks
            return end.kind != "node" and end.structure_id == addr.structure_id and end.lo <= hi and end.hi >= lo

        return [link for link in links if not (link.position == 1 and elsewhere_in_section(link.source))]

    def _add_base_text_links(self):
        """The links of the base text of a bound commentary (BOUND_TEXTS), anchored at the commentary's segment of the
        same address; not one the commentary has itself (same source and anchor), nor the base text's link to it."""
        from sefaria.model import Ref
        from sefaria.system.exceptions import InputError

        normal = self.oref.normal()
        for prefix in BOUND_TEXTS:
            if not normal.startswith(prefix) or not self.placements:
                continue
            try:
                base = RefLinks(Ref(normal[len(prefix) :]), self.titles)
            except InputError:
                continue
            own = {name: i for i, name in enumerate(self.segment_refs())}
            base_segments = base.segment_refs() if base.placements else []
            names = self.name_sources(self.links)
            taken = {(names[link.link_id].ref, self.anchor_ref(link)) for link in self.links if link.link_id in names}
            base_names = base.name_sources(base.links)
            self.placed.update(base.placed)
            self._place((), base._anchored_nodes)
            for link in base.links:
                name = base_names.get(link.link_id)
                anchor = prefix + base.anchor_ref(link)
                if name is None or (name.ref, anchor) in taken or name.ref == anchor:
                    continue
                link.segments = [
                    own[prefix + base_segments[i]] for i in link.segments if prefix + base_segments[i] in own
                ]
                if link.segments:
                    link.prefix = prefix
                    self.links.append(link)

    def _served(self, links) -> list[Lean]:
        """`get_links`'s rules that need a name or a level, the works, and `sourceHasEn` of the ends SQL did not
        answer."""
        # placements of the chunks that bound anchors (anchor ranges; source ranges and sections)
        bounds = set()
        for link in links:
            for t in (link.anchor, link.source):
                if t.chunk_id is None and t.kind != "node":
                    bounds.update((t.start_chunk_id, t.end_chunk_id))
        self._place(bounds, [link.source.node_id for link in links if link.source.kind == "node"])
        unserved = _unserved_anchor_refs() if any(link.anchor.kind == "range" for link in links) else frozenset()
        kept = []
        for link in links:
            a, s = link.anchor, link.source
            if a.kind == "range":
                name = self._range_name(a)
                if name is None or name in unserved:
                    continue
            if s.kind == "range":
                if self._range_name(s) is None:
                    continue
            elif s.kind == "section":
                # a section above the level that holds segments: `len(sections) + 1 < depth`
                first, last = self.placed.get(s.start_chunk_id), self.placed.get(s.end_chunk_id)
                if first is None or last is None or first.node_id != last.node_id:
                    continue
                if len(self._common(first, last)) + 1 < len(first.address):
                    continue
            elif s.kind == "node":
                node = self.namer.nodes.get(s.node_id) if self.namer else None
                if node is None or len(node["levels"]) != 1:
                    continue  # only a node whose text is one level deep is at section level
            kept.append(link)
        self._works(kept)
        kept = [link for link in kept if link.book is not None]
        self._has_en(kept)
        return kept

    def _works(self, links):
        from sefaria.model import library
        from sefaria.system.exceptions import BookNameError

        ids = sorted({link.work_id for link in links if link.work_id is not None})
        titles = dict(self.fetch(WORK_TITLES_SQL, (ids,))) if ids else {}
        books = {}
        for link in links:
            key = (link.work_id, link.type if link.type in ("commentary", "essay") else "")
            if key not in books:
                try:
                    books[key] = _book(library.get_index(titles[link.work_id]), link.type)
                except (KeyError, BookNameError):
                    books[key] = None
            link.book = books[key]

    def _has_en(self, links):
        """`sourceHasEn` where the statement could not say: dictionary entries (their text is the lexicon's edition)
        and anchors (every chunk they cover must have left-to-right text)."""
        no_text = sorted({link.source.chunk_id for link in links if link.source.chunk_id and link.has_en is None})
        if no_text:
            found = {c: ltr for c, _rtl, ltr in self.fetch(links_repo.DICTIONARY_DIRECTIONS_SQL, {"c": no_text})}
            for link in links:
                if link.source.chunk_id and link.has_en is None:
                    link.has_en = bool(found.get(link.source.chunk_id))
        by_anchor = {}
        for link in links:
            s = link.source
            if s.chunk_id is None and s.anchor_id not in by_anchor:
                by_anchor[s.anchor_id] = links_repo.End(
                    0,
                    None,
                    s.anchor_id,
                    s.kind,
                    None,
                    s.lo,
                    s.hi,
                    s.node_id,
                    s.start_chunk_id,
                    s.end_chunk_id,
                    None,
                    None,
                )
        if by_anchor:
            ends = list(by_anchor.values())
            self.reader._fill_chunks(ends)
            self.reader._fill_langs(ends)
            for link in links:
                if link.source.chunk_id is None:
                    link.has_en = "en" in by_anchor[link.source.anchor_id].langs
        for link in links:
            link.has_en = bool(link.has_en)

    # ---- names --------------------------------------------------------------------------------------------------

    def _place(self, chunk_ids, node_ids=()):
        """Placements and node rows for naming: 1 statement for the chunks not placed yet, 1 for nodes not read in
        this process, 1 when dictionary entries are among them."""
        missing = [c for c in dict.fromkeys(chunk_ids) if c is not None and c not in self.placed]
        if missing:
            self.placed.update(self.resolver._chunk_placements(missing))
        self._anchored_nodes.update(n for n in node_ids if n is not None)
        nodes = {p.node_id for p in self.placed.values()} | self._anchored_nodes
        if self.namer is None or not nodes <= self._named_nodes:
            self.namer = self.resolver._namer(sorted(nodes))
            self._named_nodes = nodes
            self.namer.load_headwords([(p.node_id, p.address[0]) for p in self.placed.values()])
        elif missing:
            self.namer.load_headwords([(p.node_id, p.address[0]) for c in missing if (p := self.placed.get(c))])

    def _range_name(self, target) -> str | None:
        first, last = self.placed.get(target.start_chunk_id), self.placed.get(target.end_chunk_id)
        if first is None or last is None:
            return None
        return self.namer.range(first, last)

    @staticmethod
    def _common(first, last) -> tuple:
        common = []
        for x, y in zip(first.address[:-1], last.address[:-1]):
            if x != y:
                break
            common.append(x)
        return tuple(common)

    def segment_refs(self) -> list[str]:
        self._place(())
        return [self.namer.segment(p) for p in self.placements]

    def anchor_ref(self, link) -> str:
        a = link.anchor
        name = self.namer.segment(self.placed[a.chunk_id]) if a.chunk_id is not None else self._range_name(a)
        return link.prefix + name

    def anchor_verse(self, link) -> int:
        a = link.anchor
        placement = self.placed[a.chunk_id if a.chunk_id is not None else a.start_chunk_id]
        if self.namer.nodes[placement.node_id]["kind"] == "dictionary":
            return placement.address[1]
        return placement.address[-1]

    def name_sources(self, links) -> dict[int, SourceName]:
        """{link id: the source's ref and parts}. Statements as `_place`."""
        self._place([link.source.chunk_id for link in links if link.source.chunk_id is not None])
        out = {}
        for link in links:
            s = link.source
            if s.kind == "node":
                out[link.link_id] = SourceName(self.namer.full_title(s.node_id), s.node_id, (), (), 1)
                continue
            first = self.placed.get(s.chunk_id if s.chunk_id is not None else s.start_chunk_id)
            last = first if s.chunk_id is not None else self.placed.get(s.end_chunk_id)
            if first is None or last is None:
                continue
            node = self.namer.nodes[first.node_id]
            dictionary = node["kind"] == "dictionary"
            depth = len(first.address)
            if s.kind == "chunk":
                ref, sections, to_sections = self.namer.segment(first), first.address, first.address
            elif s.kind == "range":
                ref, sections, to_sections = self.namer.range(first, last), first.address, last.address
            else:
                sections = to_sections = self._common(first, last)
                ref = self.namer.section(first, last)
            if ref is None:
                continue
            out[link.link_id] = SourceName(ref, first.node_id, tuple(sections), tuple(to_sections), depth, dictionary)
        return out

    def section_ref(self, name: SourceName) -> str:
        """The section a source lies in (of its start, for a range): the ref minus its segment level."""
        if name.dictionary or len(name.sections) < name.depth or name.depth < 2:
            return name.ref if not name.dictionary else name.ref.rsplit(" ", 1)[0]
        node = self.namer.nodes[name.node_id]
        return format_ref(self.namer.full_title(name.node_id), node["levels"], name.sections[:-1])

    def expanded(self, links) -> dict[int, list[str]]:
        """{link id: every segment ref the anchor covers} (`anchorRefExpanded`): the segment itself, or for a range
        anchor every segment of the range, also outside the ref asked for. 1-2 statements when there are ranges."""
        ranged = {}
        for link in links:
            a = link.anchor
            if a.chunk_id is None and a.anchor_id not in ranged:
                ranged[a.anchor_id] = links_repo.End(
                    0, None, a.anchor_id, "range", None, a.lo, a.hi, None, a.start_chunk_id, a.end_chunk_id, None, None
                )
        if ranged:
            self.reader._fill_chunks(list(ranged.values()))
            self._place([c for end in ranged.values() for c in end.chunk_ids])
        out = {}
        for link in links:
            a = link.anchor
            chunks = [a.chunk_id] if a.chunk_id is not None else ranged[a.anchor_id].chunk_ids
            out[link.link_id] = [link.prefix + self.namer.segment(self.placed[c]) for c in chunks if c in self.placed]
        return out

    # ---- essays -------------------------------------------------------------------------------------------------

    def essay_details(self, links) -> dict[int, dict]:
        """{link id: {"displayedText": {en, he}, "anchorVersion": {title, language}}} for the essay links that have
        them (`format_link_object_for_client`: the source's display text, the anchor's edition selector)."""
        ids = [link.link_id for link in links if link.type == "essay"]
        if not ids:
            return {}
        details = {}
        for link_id, position, selector, en, he in self.fetch(ESSAY_DETAILS_SQL, (ids,)):
            details.setdefault(link_id, {})[position] = (selector, en, he)
        out = {}
        for link in links:
            ends = details.get(link.link_id)
            if not ends or all(d[0] is None and d[1] is None for d in ends.values()):
                continue
            anchor = ends.get(link.position, (None, None, None))
            source = ends.get(1 - link.position, (None, None, None))
            out[link.link_id] = {
                "displayedText": {"en": source[1], "he": source[2]},
                "anchorVersion": {"title": anchor[0], "language": "en"},
            }
        return out

    # ---- text ---------------------------------------------------------------------------------------------------

    def texts(self, links, names) -> dict[int, dict | None]:
        """{link id: {"primary": side, "translation": side}} for the links' sources, a side being {"versionTitle",
        "lang", "dir", "parts": [html of each segment with text]} or absent; None for a source this cannot serve (a
        dictionary entry: its text is the lexicon's).

        The versions are the ones `/api/v3/texts/<the source's section>?version=primary&version=translation&
        fill_in_missing_segments=1` picks (TextRequestAdapter): of the versions with text in that section, the
        primary one of highest priority and the translation (not a source version) of highest priority; a segment a
        version lacks is filled from the other versions of its language family, in version order. The strings are
        the stored rendering (`chunk_edition_html`). 4 statements, more when a source is an anchor."""
        out: dict[int, dict | None] = {}
        anchors = {}
        for link in links:
            s = link.source
            if s.chunk_id is None and s.anchor_id not in anchors:
                anchors[s.anchor_id] = links_repo.End(
                    0,
                    None,
                    s.anchor_id,
                    s.kind,
                    None,
                    s.lo,
                    s.hi,
                    s.node_id,
                    s.start_chunk_id,
                    s.end_chunk_id,
                    None,
                    None,
                )
        if anchors:
            self.reader._fill_chunks(list(anchors.values()))
        wanted = []  # (link, chunk ids, load key)
        loads = {}  # (node_id, lo, hi) -> k
        for link in links:
            name = names.get(link.link_id)
            if name is None or name.dictionary:
                out[link.link_id] = None
                continue
            s = link.source
            chunks = [s.chunk_id] if s.chunk_id is not None else list(anchors[s.anchor_id].chunk_ids)
            # what the reader loaded for this ref: its section (the ref minus its last level, when it has two or
            # more), or the range itself when it ends in another section
            sections, to_sections = name.sections, name.to_sections
            if len(sections) >= 2 and sections[:-1] != to_sections[:-1]:
                lo, hi = sections, to_sections + (MAX_INT,) * (name.depth - len(to_sections))
            else:
                prefix = sections[:-1] if len(sections) >= 2 else sections
                if len(sections) < 2 and sections != to_sections:
                    lo, hi = sections, to_sections + (MAX_INT,) * (name.depth - len(to_sections))
                else:
                    lo, hi = prefix, prefix + (MAX_INT,) * (name.depth - len(prefix))
            key = (name.node_id, lo, hi)
            wanted.append((link, chunks, loads.setdefault(key, len(loads))))
        if not wanted:
            return out
        keys = list(loads)
        present = dict(
            self.fetch(
                EDITIONS_IN_SQL,
                (
                    list(range(len(keys))),
                    [k[0] for k in keys],
                    ["/".join(map(str, k[1])) for k in keys],
                    ["/".join(map(str, k[2])) for k in keys],
                ),
            )
        )
        # versions of the works, in version order
        by_work = {}
        work_of = {link.link_id: link.work_id for link, _c, _k in wanted}
        titles = sorted({link.book.index_title for link, _c, _k in wanted})
        for row in sorted(versions_repo.version_rows(self.reader.reader, titles=titles), key=versions_repo.order_key):
            by_work.setdefault(row.work_id, []).append(row)
        picks = {}  # k -> {"primary": [rows in merge order], "translation": [...]}
        for (_node, _lo, _hi), k in loads.items():
            picks[k] = None
        for link, _chunks, k in wanted:
            if picks[k] is None:
                editions = set(present.get(k) or ())
                picks[k] = _pick_versions(
                    [r for r in by_work.get(work_of[link.link_id], []) if r.edition_id in editions]
                )
        # the strings of the wanted chunks in the editions any pick may read
        chunk_ids = sorted({c for _l, chunks, _k in wanted for c in chunks})
        edition_ids = sorted({r.edition_id for p in picks.values() for side in p.values() for r in side})
        cells = {}
        if chunk_ids and edition_ids:
            missing = []
            for chunk_id, edition_id, html, string_ids, separator in self.fetch(CELLS_SQL, (chunk_ids, edition_ids)):
                if html is None:
                    missing.append((chunk_id, edition_id, string_ids, separator))
                cells[(chunk_id, edition_id)] = html
            if missing:
                rules = {(r.work_id, r.edition_id): r.rules for rows in by_work.values() for r in rows}
                works = dict(self.fetch(links_repo.CHUNK_WORKS_SQL, (sorted({m[0] for m in missing}),)))
                rendered = text_plain.cells_html(
                    self.reader.reader, [(c, e, sids, sep, rules.get((works.get(c), e))) for c, e, sids, sep in missing]
                )
                for (c, e, _s, _p), html in zip(missing, rendered):
                    cells[(c, e)] = html
        for link, chunks, k in wanted:
            sides = {}
            for side, rows in picks[k].items():
                if not rows:
                    continue
                parts = []
                for c in chunks:
                    html = next((h for h in (cells.get((c, r.edition_id)) for r in rows) if h), "")
                    parts.append((c, html))
                chosen = rows[0].doc
                sides[side] = {
                    "versionTitle": chosen["versionTitle"],
                    "lang": chosen.get("actualLanguage"),
                    "dir": chosen.get("direction"),
                    "language": "he" if chosen.get("direction") == "rtl" else "en",
                    "cells": parts,
                }
            out[link.link_id] = sides
        return out


def _pick_versions(rows) -> dict:
    """{"primary": [rows], "translation": [rows]}: per side the version the reader shows first, then the versions
    that fill its gaps, from the versions with text in one section (in version order). As
    `TextRequestAdapter._append_required_versions` for `primary` and `translation`, then reader-next's `pickVersion`
    over the versions returned."""

    def best(candidates):
        return max(candidates, key=lambda r: r.priority or 0) if candidates else None

    primary = best([r for r in rows if r.doc.get("isPrimary")])
    translation = best([r for r in rows if not r.doc.get("isSource")])
    returned = [r for r in (primary, translation) if r is not None]
    if len(returned) == 2 and returned[0] is returned[1]:
        returned.pop()
    shown_primary = next((r for r in returned if r.doc.get("isPrimary")), None) or next(
        (r for r in returned if r.doc.get("isSource")), None
    )
    shown_translation = next((r for r in returned if not r.doc.get("isPrimary")), None)

    def merge_order(chosen):
        if chosen is None:
            return []
        family = chosen.doc.get("languageFamilyName")
        return [chosen] + [r for r in rows if r is not chosen and r.doc.get("languageFamilyName") == family]

    return {"primary": merge_order(shown_primary), "translation": merge_order(shown_translation)}
