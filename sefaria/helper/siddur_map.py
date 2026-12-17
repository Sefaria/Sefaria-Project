"""
The siddur section map, and the one function that reads it: ``resolve_switch``.

The map (``data/siddur/siddur-section-map.json``) records, for each siddur offered in My Siddur,
where every prayer starts. Switching siddur asks it where the reader's place lands in the other
book. It is a draft made with machine help, not yet reviewed by content, and will be replaced by
later versions of the same format, so nothing here depends on particular entries.

Nothing else in the codebase reads the map. Keep it that way: the map may later move to the
database, and only this module should have to change. It is loaded once per process, lazily, and
is never sent to the browser.

``Map.resolve_path`` is a port of ``Map.resolve`` in ``data/siddur/check_section_map.py`` (the
map's checker), and must keep giving the same answers; a test compares the two. The one deliberate
difference is in how a ref is split into section and paragraph: the checker reads a trailing
paragraph only as ``N`` or ``N-M``, so a deeper ref such as
``Siddur Sefard, Shabbat Mincha, Pirkei Avot 2:3`` matched no section. ``resolve_switch`` parses
the ref with ``Ref`` instead and matches on its section.
"""

import functools
import json
import re
from pathlib import Path

from sefaria.helper.siddur import SIDDUR_BOOKS
from sefaria.system.exceptions import InputError

MAP_PATH = Path(__file__).resolve().parents[2] / "data" / "siddur" / "siddur-section-map.json"

# How a switch landed. Only BOOK is not a text: the client opens that book's table of contents.
SAME, PRAYER, FALLBACK, SERVICE, BOOK = "same", "prayer", "fallback", "service", "book"


def norm(ref):
    """The checker's normal form: underscores to spaces, runs of spaces collapsed, no space before a comma."""
    return re.sub(r"\s+", " ", (ref or "").replace("_", " ")).replace(" ,", ",").strip()


class Map:
    def __init__(self, data):
        self.books = data["books"]
        self.prayers = {p["key"]: p for p in data["prayers"]}
        self.positions = data["positions"]

    def source_book(self, path):
        """The book whose title `path` starts with, or None."""
        return next((t for t in self.books if path == t or path.startswith(t + ", ")), None)

    def resolve_path(self, path, para, target):
        """
        Where section `path` (normalized), paragraph `para` (or None), lands in `target`:
        (ref, how). Ported from the checker's Map.resolve, minus its ref splitting; a SAME result
        returns `path` and the caller substitutes the reader's own ref.
        """
        source = self.source_book(path)
        if source == target:
            return path, SAME
        poss = self.positions.get(source, [])
        # An exact section, else a parent node: its first child position.
        pos = next((p for p in poss if norm(p["ref"]) == path), None) or next(
            (p for p in poss if norm(p["ref"]).startswith(path + ", ")), None
        )
        if not pos:
            return target, BOOK
        key = pos.get("anchor")
        for start, k, *_ in pos.get("segAnchors") or []:
            if start <= (para or 1):
                key = k
        service, seen, hops = None, set(), 0
        while key and key in self.prayers and key not in seen:
            seen.add(key)
            p = self.prayers[key]
            service = service or p["service"]
            r = p["refs"].get(target)
            if r:
                return r, PRAYER if hops == 0 else FALLBACK
            hops += 1
            start_key = f"{p['service']}/start"
            key = p.get("fallback") or (start_key if start_key in self.prayers and start_key not in seen else None)
        start = self.books[target].get("services", {}).get(service)
        return (start, SERVICE) if start else (target, BOOK)


@functools.cache
def get_map():
    """The map, loaded on first use and kept for the life of the process."""
    with open(MAP_PATH, encoding="utf-8") as f:
        return Map(json.load(f))


def _section_and_paragraph(oref):
    """(normalized section path, first paragraph or None) of a parsed Ref."""
    node_ref = oref.index_node.ref() if oref.index_node is not None else oref
    para = oref.sections[0] if oref.sections else None
    return norm(node_ref.normal()), para


def _as_text(ref):
    """`ref` itself when it opens as a text; a parent schema node's first leaf section otherwise."""
    from sefaria.model.text import Ref

    try:
        oref = Ref(ref)
    except InputError:
        # Not in this library (e.g. a local database without the book). Return the map's ref.
        return ref
    node = oref.index_node
    if node is None or not node.has_children():
        return ref
    first = oref.first_available_section_ref()
    if first is None:
        leaf = node.first_leaf()
        first = leaf.ref() if leaf else None
    return first.normal() if first is not None else ref


def resolve_switch(current_ref, target_book):
    """
    Where the reader at `current_ref` lands in siddur `target_book`: (ref, how), `how` one of
    same, prayer, fallback, service, book. For `book` the ref is the target's title, to open its
    table of contents; every other ref opens as a text. Raises InputError for a target that is
    not offered or a ref that does not parse.
    """
    from sefaria.model.text import Ref

    if target_book not in SIDDUR_BOOKS:
        raise InputError(f"'{target_book}' is not a siddur offered in My Siddur.")
    if not isinstance(current_ref, str) or not current_ref.strip():
        raise InputError("A ref is required.")
    oref = Ref(current_ref)  # raises InputError when it does not parse
    path, para = _section_and_paragraph(oref)
    ref, how = get_map().resolve_path(path, para, target_book)
    if how == SAME:
        return current_ref, SAME
    if how == BOOK:
        return target_book, BOOK
    return _as_text(ref), how
