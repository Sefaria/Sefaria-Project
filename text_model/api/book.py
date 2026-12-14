"""Book endpoints of `/api/tm/` (contract and examples: docs/text-data-model/new-apis.md, "Book, catalog, names").

* `book/<title>`: what the book page, the About box and the reader's navigation pane read of a book, in one request:
  its metadata, its related topics, the first section with text, and its table of contents RESOLVED: every structure
  (the schema and each alternate structure), every node with its titles, and for each content node the sections that
  have text, each with its label in both languages and its ref. The client draws it; it derives no address, no daf
  number, no skipped address and no zoom.
* `book-meta/<title>`: the few fields the reader needs of a book on every page (its corpus, and how a commentary maps
  to its base text). Answered from memory.

The schema nodes come from the in-memory library; which sections have text and the related topics are rows
(`text_model.repository.api_book`).
"""

import re

from django.urls import path

from text_model.api.common import flag, tm_json, tm_view
from text_model.repository import api_book

# ---------------------------------------------------------------------------------------------------------------------
# labels of sections: the reader's forms (reader-next src/lib/toc/labels.ts)
# ---------------------------------------------------------------------------------------------------------------------

_ONES = ["", "א", "ב", "ג", "ד", "ה", "ו", "ז", "ח", "ט"]
_TENS = ["", "י", "כ", "ל", "מ", "נ", "ס", "ע", "פ", "צ"]
_HUNDREDS = ["", "ק", "ר", "ש", "ת", "תק", "תר", "תש", "תת", "תתק"]
_SIDES = {"Talmud": "ab", "Folio": "abcd"}


def _below_thousand(n: int) -> str:
    out = _HUNDREDS[n // 100]
    rest = n % 100
    if rest == 15:
        return out + "טו"
    if rest == 16:
        return out + "טז"
    return out + _TENS[rest // 10] + _ONES[rest % 10]


def hebrew_number(n: int) -> str:
    """A positive integer in Hebrew letters without punctuation; thousands as a letter and a geresh (5786: ה׳תשפו)."""
    thousands, rest = divmod(n, 1000)
    return (_below_thousand(thousands) + "׳" if thousands else "") + _below_thousand(rest)


_label_cache: dict = {}


def section_label(address_type, position: int, offset: int = 0) -> tuple:
    """(English, Hebrew) label of the section at 0-based `position` (plus the node's offset): a daf for Talmud
    ("2a", "ב."), a folio column ("2c"), a year (1241 + n), else the number and its Hebrew numeral."""
    key = (address_type if address_type in ("Talmud", "Folio", "Year") else None, position + offset)
    hit = _label_cache.get(key)
    if hit is not None:
        return hit
    number = position + offset + 1
    if key[0] in _SIDES:
        sides = _SIDES[key[0]]
        daf, side = (number - 1) // len(sides) + 1, sides[(number - 1) % len(sides)]
        en = f"{daf}{side}"
        he = hebrew_number(daf) + ("." if side == "a" else ":") if side in "ab" else en
    elif key[0] == "Year":
        letters = hebrew_number(number)
        en, he = str(number + 1240), f'{letters[:-1]}"{letters[-1:]}'
    else:
        en, he = str(number), hebrew_number(number) if number > 0 else str(number)
    if len(_label_cache) < 50000:
        _label_cache[key] = (en, he)
    return en, he


# ---------------------------------------------------------------------------------------------------------------------
# the table of contents
# ---------------------------------------------------------------------------------------------------------------------

# Long lists of plain numbers come as runs. A grid of sections inside a section (a text three or more levels deep: a
# commentary on a tractate has thousands) and the sections an alternate-structure node lists (the Zohar's essays:
# 17,000) hold, in place of two or more consecutive `[label, Hebrew label, ref]` links, one run of four items
# `[first label (a number), text before the number of the ref, first number of the ref, count]`: link j of the run is
# labelled label + j and its ref is text + (number + j). Lists at the top of a node are never runs.
_LETTERED = ("Talmud", "Folio", "Year")
_NUMBERED_REF = re.compile(r"^(.*[: ])(\d+)$")
_RUN_MIN = 2


def _with_runs(links: list) -> list:
    """`links` ([English label, Hebrew label, ref]) with every stretch of consecutive plain numbers as one run."""
    out, i = [], 0
    while i < len(links):
        en, _he, ref = links[i]
        found = _NUMBERED_REF.match(ref) if en.isdigit() else None
        j = i + 1
        if found:
            base, start, label = found.group(1), int(found.group(2)), int(en)
            while j < len(links) and links[j][0] == str(label + j - i) and links[j][2] == f"{base}{start + j - i}":
                j += 1
        if found and j - i >= _RUN_MIN:
            out.append([label, base, start, j - i])
        else:
            out.extend(links[i:j] if found else [links[i]])
            j = j if found else i + 1
        i = j
    return out


def _title(node) -> dict:
    group = node.title_group
    return {"en": group.primary_title("en") or "", "he": group.primary_title("he") or ""}


class Toc:
    """The resolved table of contents of one index. `positions` is `api_book.sections_with_text` of its work (None:
    the schema is not asked for)."""

    def __init__(self, index, positions, load=None):
        # `load(key path)`: the positions of one node, for a structure that needs them when `positions` lacks them
        self.index, self.positions, self.load = index, positions, load

    def _positions_of(self, node) -> list:
        path_ = tuple(node.version_address())
        if path_ not in self.positions:
            self.positions[path_] = self.load(path_).get(path_, []) if self.load else []
        return self.positions[path_]

    def _split(self, oref) -> list:
        """`Ref.split_spanning_ref()`: the refs, one per section, that cover a ref spanning sections. The same steps,
        with the one thing it reads (where the first section ends) taken from the positions with text: the method
        loads the work's whole state document on every call, 2 ms each for the nine chapters of a tractate."""
        from sefaria.model import Ref
        from sefaria.system.exceptions import InputError

        if oref.index_node.depth == 1 or not oref.is_spanning():
            return [oref]
        positions = self._positions_of(oref.index_node)

        def length(prefix):  # of the array at `prefix`, up to its last place with text
            n, prefix = len(prefix), tuple(prefix)
            return max((p[n] for p in positions if p[:n] == prefix), default=-1) + 1

        at = oref.range_index()
        start, end = oref.sections[at], oref.toSections[at]
        refs = []
        for n in range(start, end + 1):
            d = oref._core_dict()
            if n == start:
                d["toSections"] = oref.sections[0 : at + 1]
                for i in range(at + 1, len(oref.sections)):
                    d["toSections"] += [length([s - 1 for s in d["toSections"][0:i]])]
            elif n == end:
                d["sections"] = oref.toSections[0 : at + 1] + [1] * (len(oref.toSections) - at - 1)
            else:
                d["sections"] = oref.sections[0:at] + [n]
                d["toSections"] = oref.sections[0:at] + [n]
            if d["toSections"][-1]:  # no ref for a section with nothing in it
                try:
                    refs.append(Ref(_obj=d))
                except InputError:
                    pass
        if oref.range_depth() > 2:
            return [part for ref in refs for part in self._split(ref)]
        return refs

    # ---- jagged arrays ----------------------------------------------------------------------------------------------

    def _trie(self, node):
        """Nested {position: {...}} of the sections of `node` with text (levels above the segments), and for a node
        one level deep the number of segments up to the last one with text."""
        depth = node.depth
        positions = self._positions_of(node)
        if depth <= 1:
            return {}, (positions[-1][0] + 1 if positions and depth == 1 else 0)
        root = {}
        for position in positions:
            cur = root
            for i in position[: depth - 1]:
                cur = cur.setdefault(i, {})
        return root, 0

    def _jagged(self, node, ref_path):
        """The sections of a jagged-array node: `sections` (each with its own sections or grid) while more than two
        levels remain, then a grid of links."""
        depth = node.depth
        address_types = list(node.addressTypes or []) or ["Integer"]
        zoom = (node.toc_zoom - 1) if getattr(node, "toc_zoom", None) is not None else 0
        offsets = getattr(node, "index_offsets_by_depth", None) or {}
        offset = offsets.get("1") if isinstance(offsets.get("1"), int) else 0
        trie, count = self._trie(node)

        def address_type(level):
            return address_types[level] if level < len(address_types) else None

        def terminal(sub, level):
            """ ":1" down to the first section with text, for a grid above the node's section level (toc_zoom)."""
            out = ""
            while level < depth - 2 and sub:
                first = min(sub)
                out += f":{first + 1}"
                sub, level = sub[first], level + 1
            return out

        def grid(sub, level, base, nested):
            if depth == 1:
                entries = [(i, None) for i in range(count)]
            else:
                entries = sorted(sub.items())
            kind = address_type(level)
            links = []
            for i, below in entries:
                en, he = section_label(kind, i, offset if level == 0 else 0)
                tail = terminal(below, level) if below else ""
                links.append([en, he, f"{base}{':' if nested else ' '}{en}{tail}"])
            return {"links": _with_runs(links) if nested and kind not in _LETTERED else links}

        def level_of(sub, level, base, remaining):
            if remaining <= 2:
                return grid(sub, level, base, level > 0)
            sections = []
            for i, below in sorted(sub.items()):
                en, he = section_label(address_type(level), i)
                child = level_of(below, level + 1, f"{base}{':' if level else ' '}{en}", remaining - 1)
                sections.append([i, en, he, child])
            return {"sections": sections}

        out = {"depth": depth, "sectionNames": list(node.sectionNames or [])}
        if getattr(node, "toc_zoom", None) is not None:
            out["tocZoom"] = node.toc_zoom
        out["body"] = level_of(trie, 0, ref_path, depth - zoom)
        return out

    # ---- alternate structure leaves and dictionaries ----------------------------------------------------------------

    def _map(self, node):
        """A leaf of an alternate structure: its title and whole ref, and its sections when it lists them."""
        from sefaria.model import Ref

        whole = node.wholeRef
        out = {"t": "map", "title": _title(node), "whole": whole, "ref": whole.split("-")[0]}
        include = getattr(node, "includeSections", None)
        refs = getattr(node, "refs", None)
        address_types = getattr(node, "addressTypes", None)
        offset = 0
        if include:
            # the sections the whole ref spans, numbered as the text numbers them
            orefs = self._split(Ref(whole))
            first = orefs[0]
            offset = (first.sections[-2] if first.is_segment_level() else first.sections[-1]) - 1
            refs = [r.normal() for r in orefs]
            address_types = first.index_node.addressTypes[-2:-1]
        elif getattr(node, "startingAddress", False):
            offset = node.address_class(0).toIndex("en", node.startingAddress)
        if not refs or include is False:
            return out
        addresses = getattr(node, "addresses", None)
        skipped = getattr(node, "skipped_addresses", None)
        kind = address_types[0] if address_types else None
        links, skip = [], 0
        for idx, ref in enumerate(refs):
            if addresses:
                i = addresses[idx] - 1
            else:
                i = idx + offset
                if skipped:
                    i += skip
                    while i + 1 in skipped:
                        skip += 1
                        i += 1
            if ref == "":
                continue
            en, he = section_label(kind, i)
            links.append([en, he, ref])
        out["links"] = links if kind in _LETTERED else _with_runs(links)
        return out

    @staticmethod
    def _letters(node) -> dict:
        title = _title(node)
        out = {"t": "letters", "links": [[letter, ref] for letter, ref in (getattr(node, "headwordMap", None) or [])]}
        if title["en"]:
            out["title"] = title
        return out

    # ---- nodes ------------------------------------------------------------------------------------------------------

    def _leaf(self, node, ref_path, own_path):
        """A node without children. `own_path` is None for the root of a structure."""
        from sefaria.model.schema import ArrayMapNode, DictionaryNode, JaggedArrayNode

        if isinstance(node, ArrayMapNode):
            return self._map(node)
        if isinstance(node, DictionaryNode):
            return self._letters(node)
        default = bool(getattr(node, "default", False))
        if own_path is not None and isinstance(node, JaggedArrayNode) and node.depth == 1 and not default:
            return {"t": "link", "title": _title(node), "ref": own_path}  # a title that points straight to its text
        out = {"t": "jagged"}
        if own_path is not None:
            out.update(title=_title(node), ref=own_path)
            if default:
                out["default"] = True
        if isinstance(node, JaggedArrayNode):
            out.update(self._jagged(node, ref_path if own_path is None else own_path))
        return out

    def _children(self, node, ref_path) -> list:
        from sefaria.model.schema import ArrayMapNode

        out = []
        for child in node.children:
            default = bool(getattr(child, "default", False))
            title = _title(child)
            own_path = ref_path if default else f"{ref_path}, {title['en']}"
            if isinstance(child, ArrayMapNode) or not child.children:
                item = self._leaf(child, ref_path, own_path)
            else:
                item = {"t": "group", "title": title, "ref": own_path, "nodes": self._children(child, own_path)}
            if item["t"] in ("group", "jagged") and (default or getattr(child, "includeSections", None)):
                item["open"] = True  # never shown collapsed
            out.append(item)
        return out

    def root(self, node) -> dict:
        title = self.index.title
        if node.children:
            return {"t": "group", "nodes": self._children(node, title)}
        return self._leaf(node, title, None)

    def structures(self) -> list:
        """The schema first, then the alternate structures in their stored order. A structure the index excludes from
        its table of contents is left out (the Torah's `Parasha` is kept: the reader shows it beside the chapters)."""
        index = self.index
        excluded = set(getattr(index, "exclude_structs", None) or [])
        out = []
        if "schema" not in excluded:
            out.append({"key": "schema", "root": self.root(index.nodes)})
        for key, struct in index.get_alt_structures().items():
            if key in excluded and key != "Parasha":
                continue
            item = {"key": key, "root": self.root(struct)}
            if key in excluded:
                item["excluded"] = True
            out.append(item)
        return out


def _first_section_ref(index, positions, only=None):
    """The first section with text in schema order (the first segment, for a node one level deep); a dictionary
    opens at its first word. `only`: look at that node alone."""
    from sefaria.model.schema import DictionaryNode, JaggedArrayNode

    for leaf in [only] if only is not None else index.nodes.get_leaf_nodes():
        if isinstance(leaf, DictionaryNode):
            return f"{leaf.full_title('en')}, {leaf.firstWord}"
        if not isinstance(leaf, JaggedArrayNode):
            continue
        found = positions.get(tuple(leaf.version_address()))
        if found:
            if leaf.depth == 1 and leaf is not index.nodes:
                return leaf.ref().normal()  # a titled node one level deep is its own section
            first = found[0]
            return leaf.ref().subref([i + 1 for i in (first[:-1] if leaf.depth > 1 else first)]).normal()
    return None


def _availability(index, reader, work_id):
    """(the first section with text, the positions with text of the content nodes read). An index that leaves its
    schema out of the table of contents (the Zohar: 17,000 segments) needs only the first: its nodes are read one at a
    time until one has text."""
    from sefaria.model.schema import JaggedArrayNode

    if work_id is None:
        return None, {}
    if "schema" not in (getattr(index, "exclude_structs", None) or []):
        positions = api_book.sections_with_text(reader, work_id)
        return _first_section_ref(index, positions), positions
    for leaf in index.nodes.get_leaf_nodes():
        path_ = tuple(leaf.version_address()) if isinstance(leaf, JaggedArrayNode) else None
        positions = api_book.sections_with_text(reader, work_id, path_) if path_ is not None else {}
        first = _first_section_ref(index, positions, only=leaf)
        if first:
            return first, positions
    return None, {}


# ---------------------------------------------------------------------------------------------------------------------
# metadata
# ---------------------------------------------------------------------------------------------------------------------


def _lexicon_name(index):
    from sefaria.model.schema import DictionaryNode

    name = getattr(index, "lexiconName", None)
    if name:
        return name
    for leaf in index.nodes.get_leaf_nodes():
        if isinstance(leaf, DictionaryNode):
            return leaf.lexiconName
    return None


def book_meta(index) -> dict:
    """What the reader needs of a book wherever a ref of it is opened: no statement."""
    corpora = getattr(index, "corpora", None) or []
    return {
        "title": index.title,
        "corpus": corpora[0] if corpora else None,
        "dependence": getattr(index, "dependence", None) or None,
        "baseTextTitles": list(getattr(index, "base_text_titles", None) or []),
        "baseTextMapping": getattr(index, "base_text_mapping", None) or None,
        "collectiveTitle": getattr(index, "collective_title", None) or None,
    }


# Optional fields of the index record that the book page, the About box and the index editor read, as stored.
_STORED = ("enDesc", "heDesc", "enShortDesc", "heShortDesc", "compPlace", "pubPlace", "compDate", "pubDate")
# The same, as the library expands them (authors with names, places and dates as text, Hebrew names).
_EXPANDED = ("authors", "compDateString", "pubDateString", "compPlaceString", "pubPlaceString", "heCategories")


def _get_index(title):
    from sefaria.model import library

    return library.get_index(title.replace("_", " "))


def book_answer(index, reader, with_toc=True, with_topics=True) -> dict:
    out = book_meta(index)
    out["heTitle"] = index.get_title("he")
    out["categories"] = list(index.categories)
    expanded = index.expand_metadata_on_contents({})
    for name in _EXPANDED:
        if name in expanded:
            out[name] = expanded[name]
    for name in _STORED:
        value = getattr(index, name, None)
        if value is not None:
            out[name] = value
    if out["collectiveTitle"]:
        out["heCollectiveTitle"] = expanded["collective_title"]["he"]
    if expanded.get("base_text_titles"):
        out["heBaseTextTitles"] = [t["he"] for t in expanded["base_text_titles"]]
    dedication = getattr(index, "dedication", None)
    if dedication:
        out["dedication"] = dedication
    if not index.nodes.children and getattr(index.nodes, "sectionNames", None):
        out["sectionNames"] = list(index.nodes.sectionNames)
    lexicon = _lexicon_name(index)
    if lexicon:
        out["lexiconName"] = lexicon
    out["titleVariants"] = index.nodes.full_titles("en")
    out["heTitleVariants"] = index.nodes.full_titles("he") if index.nodes.all_node_titles("he") else []

    work_id = api_book.work_id_of(reader, index.title)
    if with_topics:
        out["relatedTopics"] = (
            [
                {"slug": slug, "title": {"en": en, "he": he}}
                for slug, _votes, en, he in api_book.related_topics(reader, work_id, index.title)
            ]
            if work_id is not None
            else []
        )
    if with_toc:
        out["firstSectionRef"], positions = _availability(index, reader, work_id)

        def load(path_):
            return api_book.sections_with_text(reader, work_id, path_) if work_id is not None else {}

        default = getattr(index, "default_struct", None)
        out["toc"] = {
            "default": default if default and default in index.get_alt_structures() else "schema",
            "structures": Toc(index, positions, load).structures(),
        }
    return out


# ---------------------------------------------------------------------------------------------------------------------
# views
# ---------------------------------------------------------------------------------------------------------------------


@tm_view
def book(request, title, reader=None):
    from text_model.repository import library_docs

    index = _get_index(title)
    reader = reader or library_docs.Reader()
    answer = book_answer(index, reader, with_toc=flag(request, "toc", True), with_topics=flag(request, "topics", True))
    return tm_json(answer)


@tm_view
def meta(request, title):
    return tm_json(book_meta(_get_index(title)))


urlpatterns = [
    path("book/<path:title>", book),
    path("book-meta/<path:title>", meta),
]
