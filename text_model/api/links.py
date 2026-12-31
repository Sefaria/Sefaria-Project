"""`/api/tm/links/...`: the links of a ref as the reader uses them (docs/text-data-model/new-apis.md).

* `links/<ref>/summary`: how many links each segment of the ref has per linked book, and the books; the dots beside
  the verses and the connections panel's category / book summary are sums of it.
* `links/<ref>`: the links of a segment, range or section for one category, book or essay, sorted as the panel
  lists them, a page at a time, each with its source's ref in parts and (with `text=1`) the source's text.

Sheets are not links of the text model: a reader that mixes library sheets into connections asks the sheets API.
"""

import functools

from django.urls import path

from sefaria.system.exceptions import InputError
from text_model.api.common import TmNotFound, flag, int_param, tm_json, tm_view
from text_model.repository.api_links import RefLinks

PAGE = 20
MAX_PAGE = 1000


def ref_links(tref, titles=None) -> RefLinks:
    """The links of the ref a URL names (`titles`: those into these books only). 404 for a ref that does not exist,
    400 for one links cannot be read of."""
    from sefaria.model import Ref
    from sefaria.system.exceptions import BookNameError, PartialRefInputError
    from text_model.repository.mongo_face import UnsupportedQuery

    try:
        oref = Ref.instantiate_ref_with_legacy_parse_fallback(tref, fallback_to_partial_match=False)
    except (BookNameError, PartialRefInputError):
        raise
    except InputError as error:
        raise TmNotFound(str(error)) from None
    try:
        return RefLinks(oref, titles)
    except UnsupportedQuery as error:
        raise InputError(str(error)) from None


def _head(read: RefLinks) -> dict:
    oref = read.oref
    return {"ref": oref.normal(), "heRef": oref.he_normal(), "book": oref.index.title}


def _book_json(book, count=None, has_en=None) -> dict:
    out = {
        "category": book.category,
        "collectiveTitle": {"en": book.collective_en, "he": book.collective_he},
        "indexTitle": book.index_title,
    }
    if count is not None:
        out["count"] = count
        out["hasEn"] = has_en
    return out


@tm_view
def links_summary(request, tref):
    """Counts of the links of `tref`:

    * `segments`: the segment refs of the ref, in reading order;
    * `books`: every (category, collective title, book) that has a link here that is not an essay, with `count`, the
      links of the whole ref, and `hasEn`, whether one of them leads to text with an English (left-to-right) version;
    * `cells`: `[segment, book, count, hasEn]` (indexes into the two lists) for every segment and book with a link;
      a fifth number, when present, is the count for the dot beside the segment (two links between the same two
      places, one stored each way, are one connection in a list and two in the old dots);
    * `essays`: the essay links of the ref (a handful at most), as `links/<ref>` lists links, without
      `anchorRefExpanded` (an essay on a tractate is anchored to every segment of it).
    """
    read = ref_links(tref)
    books, cells, totals, essays = {}, {}, [], []
    seen = set()
    english = read.sources_with_english()
    for link in read.links:
        if link.type == "essay":
            essays.append(link)
            continue
        b = books.setdefault(link.book, len(books))
        if b == len(totals):
            totals.append([0, False])
        source = link.source.key
        has_en = source in english
        key = (link.anchor.key, source, link.type)
        repeated = key in seen
        seen.add(key)
        if not repeated:
            totals[b][0] += 1
            totals[b][1] = totals[b][1] or has_en
        for i in link.segments:
            cell = cells.get((i, b))
            if cell is None:
                cell = cells[(i, b)] = [0, False, 0]
            cell[2] += 1
            if not repeated:
                cell[0] += 1
                cell[1] = cell[1] or has_en
    # books in the order their first link comes in the old list (link id order), and the cells of a segment likewise:
    # where the reader takes "the first link named Rashi" (its book for a description, its category for a filter)
    # it finds the same one
    out = _head(read)
    out["segments"] = read.segment_refs() if read.placements else []
    out["books"] = [_book_json(book, *totals[b]) for book, b in books.items()]
    out["cells"] = [
        [i, b, count, int(any_en)] + ([dots] if dots != count else [])
        for (i, b), (count, any_en, dots) in sorted(cells.items(), key=lambda c: c[0][0])
    ]
    out["essays"] = _rows(read, essays, read.essay_details(essays), expanded=False) if essays else []
    return tm_json(out)


# A filter that can name at most this many books is applied in the statement that reads the links.
BOOKS_IN_STATEMENT = 500


def _books_of_filter(name, category, index) -> set | None:
    """The titles of the books whose links a list filter can keep, or None when the filter is none or names too many
    books to be worth sending (a whole category of commentaries). A superset is enough: `links_list` still applies
    the filter to each link, where category and collective title also depend on the link's type (`_book`)."""
    from sefaria.model import library

    if index:
        return {index}
    if not name and not category:
        return None

    def primary(record):
        try:
            return record.get_primary_category()
        except (IndexError, AttributeError):
            return None

    def category_names(value):
        # a link that is not a commentary into a book of commentary is listed as "Quoting Commentary"
        return {value, "Commentary"} if value == "Quoting Commentary" else {value}

    # the library's index records, as it holds them in memory (no statement); one pass over them
    names, categories = category_names(name) if name else None, category_names(category) if category else None
    titles = set()
    for record in library._index_map.values():
        title = record.title
        of_category = None
        if names is not None and title != name and getattr(record, "collective_title", None) != name:
            of_category = primary(record)
            if of_category not in names:
                continue
        if categories is not None and (primary(record) if of_category is None else of_category) not in categories:
            continue
        titles.add(title)
        if len(titles) > BOOKS_IN_STATEMENT:
            return None
    return titles


def _commentary_num(name) -> float:
    """`format_link_object_for_client`: a decimal of the last two levels of the source's address, padded to depth."""
    sections = list(name.sections[1:] if name.dictionary else name.sections)
    depth = 1 if name.dictionary else name.depth
    sections += [0] * (depth - len(sections))
    if len(sections) == 1:
        return sections[0]
    if len(sections) > 1:
        return float(f"{sections[-2]}.{sections[-1]:04d}")
    return 0


def _rows(read: RefLinks, links, details, names=None, texts=None, expanded=True) -> list[dict]:
    """The links as the answer lists them (`expanded=False`: without `anchorRefExpanded`)."""
    from sefaria.model import Ref

    names = names if names is not None else read.name_sources(links)
    covered = read.expanded(links) if expanded else {}
    rows = []
    for link in links:
        name = names.get(link.link_id)
        if name is None:
            continue
        row = {
            "id": str(link.link_id),
            "type": link.type,
            **_book_json(link.book),
            "anchorRef": read.anchor_ref(link),
            "anchorRefExpanded": covered.get(link.link_id),
            "anchorVerse": read.anchor_verse(link),
            "sourceRef": name.ref,
            "sourceHeRef": Ref(name.ref).he_normal(),
            "source": {
                "book": link.book.index_title,
                "sections": list(name.sections),
                "toSections": list(name.to_sections),
                "sectionRef": read.section_ref(name),
            },
            "commentaryNum": _commentary_num(name),
        }
        if not expanded:
            del row["anchorRefExpanded"]
        row.update(details.get(link.link_id, {}))
        if texts is not None:
            row["text"] = texts.get(link.link_id)
        rows.append(row)
    return rows


def _apply_linker_spans(read: RefLinks, texts):
    """The linker's citation and entity spans of each string (`return_format=wrap_all_entities` of the old text
    API, which the reader asks for): MongoDB's `marked_up_text_chunks`, a domain that did not move, read once for
    all the strings; then each side becomes `parts`, the strings with text."""
    from sefaria.model.marked_up_text_chunk import MarkedUpTextChunkSet
    from text_model.repository.text_content import apply_linker_spans

    sides = [side for text in texts.values() if text for side in text.values()]
    chunk_ids = {c for side in sides for c, html in side["cells"] if html}
    read._place(chunk_ids)
    refs = {c: read.namer.segment(read.placed[c]) for c in chunk_ids if c in read.placed}
    spans = {}
    if refs:
        titles = sorted({side["versionTitle"] for side in sides})
        for chunk in MarkedUpTextChunkSet(
            {"ref": {"$in": sorted(set(refs.values()))}, "versionTitle": {"$in": titles}}
        ):
            spans[(chunk.ref, chunk.versionTitle, chunk.language)] = chunk
    for side in sides:
        parts = []
        for c, html in side.pop("cells"):
            if not html:
                continue
            chunk = spans.get((refs.get(c), side["versionTitle"], side["language"]))
            parts.append(apply_linker_spans(chunk, html) if chunk is not None else html)
        del side["language"]
        side["parts"] = parts
    for text in texts.values():
        for name in [name for name, side in (text or {}).items() if not side["parts"]]:
            del text[name]  # a version with nothing at these segments is no side


def _compare(hebrew):
    """reader-next's `sortLinks`: by anchor verse; within one book by the commentary number; else by the source's
    ref (its Hebrew ref for a Hebrew list)."""
    ref = "sourceHeRef" if hebrew else "sourceRef"

    def compare(a, b):
        if a["anchorVerse"] != b["anchorVerse"]:
            return a["anchorVerse"] - b["anchorVerse"]
        if a["indexTitle"] == b["indexTitle"]:
            return (a["commentaryNum"] > b["commentaryNum"]) - (a["commentaryNum"] < b["commentaryNum"])
        return (a[ref] > b[ref]) - (a[ref] < b[ref])

    return functools.cmp_to_key(compare)


def _page(read: RefLinks, links, offset, limit, hebrew) -> tuple[list, dict]:
    """(the links at `offset` in the order of `_compare`, their `name_sources`).

    The order is by anchor verse, then by the source's ref, and which links a page falls among is known from the verse
    and the book alone (`RefLinks.in_title_order`): the sources are named, and sorted by what only the name tells, for
    those links, not for the whole list."""
    from sefaria.model import Ref

    def key_of(link, source):
        key = {
            "anchorVerse": read.anchor_verse(link),
            "indexTitle": link.book.index_title,
            "commentaryNum": _commentary_num(source),
            "sourceRef": source.ref,
            "link": link,
        }
        if hebrew:
            key["sourceHeRef"] = Ref(source.ref).he_normal()
        return key

    by_verse = {}
    for link in links:
        by_verse.setdefault(read.anchor_verse(link), []).append(link)
    touched, skipped, seen = [], 0, 0  # the groups the page falls in; the links before them; the links up to here
    for verse in sorted(by_verse):
        here = by_verse[verse]
        if seen + len(here) <= offset:  # before the page: no need to order its books
            seen += len(here)
            skipped = seen
            continue
        for group in read.in_title_order(here, hebrew):
            if seen >= offset + limit:
                break
            seen += len(group)
            if seen <= offset:
                skipped = seen
            else:
                touched.append(group)
        if seen >= offset + limit:
            break
    names = read.name_sources([link for group in touched for link in group])
    ordered = []
    for group in touched:
        keys = [key_of(link, names[link.link_id]) for link in group if link.link_id in names]
        keys.sort(key=_compare(hebrew))
        ordered += [key["link"] for key in keys]
    return ordered[offset - skipped : offset - skipped + limit], names


@tm_view
def links_list(request, tref):
    """The links of `tref` (a segment, a range or a section), filtered and sorted, a page at a time.

    * `name`: a category ("Commentary") or a collective title ("Rashi"); `category` narrows a title to one category
      ("Quoting Commentary"); `index`: a book by its title; `essay`: the essay links with that display title. Without
      `essay`, essay links are left out.
    * `sort=he`: sources in Hebrew ref order (default English); `offset`, `limit` (default 20, at most 1000).
    * `text=1`: each link with the text of its source in the default primary and translation versions.
    """
    name, category = request.GET.get("name"), request.GET.get("category")
    index, essay = request.GET.get("index"), request.GET.get("essay")
    # the books the filter names, when they are few, are all the statement reads links into
    read = ref_links(tref, None if essay is not None else _books_of_filter(name, category, index))
    offset = int_param(request, "offset", 0, lo=0)
    limit = int_param(request, "limit", PAGE, lo=1, hi=MAX_PAGE)

    # one link per anchor, source and type (two links stored one each way are one connection): the later one, in the
    # earlier one's place, as the reader's `dedupeLinks`
    unique = {}
    for link in read.links:
        unique[(link.anchor.key, link.source.key, link.type)] = link
    links = list(unique.values())
    details = read.essay_details(links) if essay is not None else {}

    def matches(link):
        book = link.book
        if essay is not None:
            return link.type == "essay" and details.get(link.link_id, {}).get("displayedText", {}).get("en") == essay
        if link.type == "essay":
            return False
        if category and book.category != category:
            return False
        if index and book.index_title != index:
            return False
        return not name or name in (book.category, book.collective_en)

    links = [link for link in links if matches(link)]
    page, names = _page(read, links, offset, limit, request.GET.get("sort") == "he")
    texts = None
    if flag(request, "text"):
        texts = read.texts(page, names)
        _apply_linker_spans(read, texts)
    out = _head(read)
    out.update(total=len(links), offset=offset, limit=limit)
    out["links"] = _rows(read, page, details, names=names, texts=texts)
    return tm_json(out)


urlpatterns = [
    path("links/<path:tref>/summary", links_summary),
    path("links/<path:tref>", links_list),
]
