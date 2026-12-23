"""Text endpoints of `/api/tm/` (contract and examples: docs/text-data-model/new-apis.md, "Text").

* `passage/<ref>`: everything the reader needs to open a text, in one request: the resolved ref and its parts, the
  two versions shown (chosen by the old texts endpoint's rules), a flat list of addressed segments with their HTML
  (the stored rendering with the linker's spans applied), the book-shape fields, alt-structure markers, the previous
  and next sections with text, and an explicit `empty` answer for an address with no text.
* `versions/<ref>`: the metadata of the versions with text at a ref, optionally with each version's text there.
* `translations/<lang>`: the texts with a version in a language, by corpus and category (the translations page).
* `random`: a random segment with text (`/random/link`).

Rows are read through `text_model.repository.api_text`; `Ref` and the in-memory library give names and shapes.
"""

import urllib.parse

from django.urls import path

from sefaria.system.exceptions import InputError
from text_model.api.common import TmNotFound, flag, tm_json, tm_view
from text_model.repository import api_text

# The version fields the reader reads (reader-next `VersionMeta`); an absent one is "", as the old endpoints answer.
VERSION_FIELDS = (
    "versionTitle",
    "versionTitleInHebrew",
    "shortVersionTitle",
    "shortVersionTitleInHebrew",
    "language",
    "actualLanguage",
    "languageFamilyName",
    "direction",
    "isSource",
    "isPrimary",
    "license",
    "versionSource",
    "versionNotes",
    "versionNotesInHebrew",
    "digitizedBySefaria",
    "priority",
    "status",
    "purchaseInformationURL",
    "purchaseInformationImage",
)


def version_key(doc) -> str:
    """How a version is named in requests and answers: `<language family>|<version title>`."""
    return f"{doc.get('languageFamilyName')}|{doc['versionTitle']}"


def version_meta(row) -> dict:
    doc = row.doc
    out = {"key": version_key(doc)}
    for name in VERSION_FIELDS:
        out[name] = doc.get(name, "")
    if "versionSource" not in doc:
        out["versionSource"] = None  # as `Version` holds it
    return out


def parse_ref(tref):
    """The `Ref` a URL names (a book or ref that does not exist is a 404), at its default child node."""
    from sefaria.model import Ref

    try:
        return Ref.instantiate_ref_with_legacy_parse_fallback(tref, fallback_to_partial_match=False).default_child_ref()
    except InputError as error:
        raise TmNotFound(getattr(error, "message", None) or str(error)) from None
    except (AssertionError, AttributeError, IndexError, KeyError, ValueError) as error:  # a malformed address
        raise TmNotFound(f"Could not understand the ref {tref}: {error}") from None


# ---------------------------------------------------------------------------------------------------------------------
# names of places
# ---------------------------------------------------------------------------------------------------------------------


class Names:
    """Refs of addresses under the nodes of one work, as `Ref.normal()` writes them, from the schema in memory."""

    def __init__(self, reader, index, work_id):
        self.reader, self.index, self.work_id = reader, index, work_id
        self._nodes = None

    def node(self, node_id):
        """The Sefaria leaf node stored as `node_id` (None for a node this work's schema in memory lacks)."""
        if self._nodes is None:
            from text_model.repository import text_content

            layout = text_content.work_layout(self.reader, self.work_id)
            self._nodes = {}
            for leaf in self.index.nodes.get_leaf_nodes():
                stored = layout.node_for_path(leaf.version_address()) if hasattr(leaf, "version_address") else None
                if stored is not None:
                    self._nodes[stored.node_id] = leaf
        return self._nodes.get(node_id)

    def leaf_ids(self, node) -> list:
        """Stored ids of the jagged-array leaves under a schema node, in reading order."""
        self.node(None)
        by_leaf = {id(leaf): node_id for node_id, leaf in self._nodes.items()}
        return [by_leaf[id(leaf)] for leaf in node.get_leaf_nodes() if id(leaf) in by_leaf]

    @staticmethod
    def address(node, numbers) -> list:
        """Displayed numbers as the strings of a ref (`2a`, `13`)."""
        return [node.address_class(level).toStr("en", number) for level, number in enumerate(numbers)]

    @staticmethod
    def ref(title, parts) -> str:
        return f"{title} {':'.join(parts)}" if parts else title

    def section(self, node, numbers) -> str:
        """The display section of a segment address under a node: all but its last level."""
        return self.ref(node.full_title("en"), self.address(node, numbers[: max(node.depth - 1, 0)]))


# ---------------------------------------------------------------------------------------------------------------------
# which versions are shown
# ---------------------------------------------------------------------------------------------------------------------


def choose_version(param: str, available: list):
    """The version a `primary=` / `translation=` value names among those with text here (`available`, in version
    order), by the rules of the old texts endpoint (`TextRequestAdapter._append_required_versions`): `primary` is
    the primary version, `source` a source-language one, `translation` one that is not a source, any other word a
    language family; with `|<version title>` exactly that version, else the one of highest priority. None when
    there is none."""
    lang, _, vtitle = param.partition("|")
    vtitle = vtitle.replace("_", " ")
    if lang == "primary":
        candidates = [r for r in available if r.doc.get("isPrimary")]
    elif lang == "source":
        candidates = [r for r in available if r.doc.get("isSource")]
    elif lang == "translation":
        candidates = [r for r in available if not r.doc.get("isSource")]
    elif lang:
        candidates = [r for r in available if (r.doc.get("languageFamilyName") or "").lower() == lang]
    else:
        candidates = list(available)
    if vtitle:
        candidates = [r for r in candidates if r.doc["versionTitle"] == vtitle]
        return candidates[0] if candidates else None
    return max(candidates, key=lambda r: r.priority or 0) if candidates else None


def _warning(slot, param, oref):
    lang, _, vtitle = param.partition("|")
    if vtitle:
        return {"slot": slot, "code": "no_version", "message": f"No version {vtitle} in {lang} for {oref}"}
    code = {"primary": "no_source_text", "source": "no_source_text", "translation": "no_translation"}.get(lang)
    return {"slot": slot, "code": code or "no_language", "message": f"No {lang} text for {oref}"}


# ---------------------------------------------------------------------------------------------------------------------
# alt-structure markers
# ---------------------------------------------------------------------------------------------------------------------


def _starts_inside(start, oref, sole=None) -> bool:
    """Is the point `start` inside `oref` without being all of it (`oref.contains(start) and not
    start.contains(oref)`, which reads the book's stored availability for a section-level `oref`), by address.
    `sole` is the ref of the passage's only segment when it has one: a passage that is one segment gets no marker,
    as before."""
    if start.index_node != oref.index_node:
        return False
    at, lo, hi = start.sections, oref.sections, oref.toSections
    if len(at) < len(lo):
        return False
    if not (lo <= at[: len(lo)] and at[: len(hi)] <= hi) or lo == hi == at:
        return False
    return sole is None or start.normal() != sole


def alt_markers(index, oref, sole=None) -> dict:
    """{segment ref: marker} for the segments of `oref` where a node of an alternative structure starts (a parasha, an
    aliyah, a chapter of a tractate): `Index.get_trimmed_alt_structs_for_ref`, keyed by the segment's ref instead of
    its position in a jagged array.

    Where a node starts is its `wholeRef`'s start, at segment level. The old function asks the stored availability of
    the book for every node of every structure to find where each *ends* (`as_ranged_segment_ref`: Zohar, 40
    statements and 150 ms per request); the end only says whether the node lies before the passage, which the ref as
    written already says, so no node costs a read here."""
    from sefaria.model import Ref

    out: dict = {}
    for struct in index.get_alt_structures().values():
        for n in struct.get_leaf_nodes():
            whole = Ref(n.wholeRef).default_child_ref()
            if whole.precedes(oref):
                continue
            if whole.follows(oref):
                break
            start = whole.starting_ref()
            missing = getattr(start.index_node, "depth", 0) - len(start.sections)
            if missing > 0:
                # a section (or the node) as a whole: its first segment
                start = start.subref([1] * missing) if start.sections else whole.as_ranged_segment_ref().starting_ref()
            if start.follows(oref):
                break
            if _starts_inside(start, oref, sole):
                val = out.setdefault(start.normal(), {"en": [], "he": []})
                val["en"].append(n.primary_title("en"))
                val["he"].append(n.primary_title("he"))
                val["whole"] = True
            for i, r in enumerate(getattr(n, "refs", None) or []):
                if not r:
                    continue
                sub = Ref(r).starting_ref()
                if _starts_inside(sub, oref, sole):
                    val = out.setdefault(sub.normal(), {"en": [], "he": []})
                    if i != 0:
                        val["en"].append(n.sectionString([i + 1], "en", title=False))
                        val["he"].append(n.sectionString([i + 1], "he", title=False))
                    val["aliyah_en"] = n.sectionString([i + 1], "en", title=False)
                    val["aliyah_he"] = n.sectionString([i + 1], "he", title=False)
                    val["parasha_en"] = n.primary_title("en")
                    val["parasha_he"] = n.primary_title("he")
                elif sub.follows(oref):
                    break
    return out


# ---------------------------------------------------------------------------------------------------------------------
# passage
# ---------------------------------------------------------------------------------------------------------------------


def _first_section(reader, names, oref, location):
    """Where a ref above section level opens: its first display section with text (None: it has none, or it is
    already a section)."""
    from sefaria.model import Ref
    from sefaria.model.schema import DictionaryEntryNode, JaggedArrayNode

    node = oref.index_node
    if location is not None:
        if len(oref.sections) >= location.depth - 1:
            return None
        hit = api_text.first_placement(reader, [location.node_id], location.lo, location.hi)
    elif isinstance(node, (JaggedArrayNode, DictionaryEntryNode)) or node.is_virtual:
        hit = None
    else:
        hit = api_text.first_placement(reader, names.leaf_ids(node))
    if hit is None:
        if node.is_virtual and not isinstance(node, DictionaryEntryNode):  # a dictionary: its first entry
            try:
                return oref.first_available_section_ref()
            except Exception:  # noqa: BLE001 -- no entry to open: answered as an empty address
                return None
        return None
    leaf = names.node(hit[0])
    return Ref(names.section(leaf, hit[1])) if leaf is not None else None


def _neighbour_refs(reader, names, oref, location) -> tuple:
    """(prev, next): the display sections with text before and after the ref."""
    if location is None or oref.index_node.is_virtual:
        try:
            p, n = oref.prev_section_ref(), oref.next_section_ref()
        except Exception:  # noqa: BLE001 -- a node the old navigation cannot walk has no neighbours
            return None, None
        return (p.normal() if p else None), (n.normal() if n else None)
    found = api_text.neighbours(reader, location)
    out = []
    for side in ("prev", "next"):
        hit = found.get(side)
        leaf = names.node(hit[0]) if hit else None
        out.append(names.section(leaf, hit[1]) if leaf is not None else None)
    return out[0], out[1]


def _book_fields(oref) -> dict:
    index, node = oref.index, oref.index_node
    corpora = getattr(index, "corpora", None) or []
    return {
        "book": oref.book,
        "indexTitle": index.title,
        "heIndexTitle": index.get_title("he"),
        "categories": index.categories,
        "primaryCategory": oref.primary_category,
        "corpus": corpora[0] if corpora else None,
        "isComplex": index.is_complex(),
        "isDependant": index.is_dependant_text(),
        "collectiveTitle": getattr(index, "collective_title", "") or "",
        "textDepth": getattr(node, "depth", None),
        "sectionNames": getattr(node, "sectionNames", None),
        "addressTypes": getattr(node, "addressTypes", None),
    }


def _ref_fields(oref) -> dict:
    section = oref.section_ref()
    return {
        "ref": oref.normal(),
        "heRef": oref.he_normal(),
        "sectionRef": section.normal(),
        "heSectionRef": section.he_normal(),
        "sections": oref.normal_sections(),
        "toSections": oref.normal_toSections(),
        "isSpanning": oref.is_spanning(),
    }


def _dictionary_strings(oref) -> list:
    """[(number, html)] of a dictionary entry (or the lines of it the ref names): the lexicon's strings."""
    strings = oref.index_node.get_text()
    if not getattr(oref.index_node, "has_word_match", True):
        return []
    first, last = (oref.sections[0], oref.toSections[0]) if oref.sections else (1, len(strings))
    return [(n, strings[n - 1]) for n in range(first, min(last, len(strings)) + 1) if strings[n - 1]]


def _pick_editions(cells, shown, available, fill) -> list:
    """Per segment, {slot: (chunk_id, edition_id)}: the edition whose string a slot shows there. The version's own,
    else (`fill`) the first version of the same language family, in version order, that has the segment (the old
    endpoint's `fill_in_missing_segments`: `merge_texts` with the asked version first)."""
    fallback = {}
    for row in shown.values():
        family = row.doc.get("languageFamilyName")
        fallback[row.edition_id] = (
            [r.edition_id for r in available if r.doc.get("languageFamilyName") == family and r is not row]
            if fill
            else []
        )
    picks = []
    for _address, chunk_id, editions in cells:
        here = set(editions)
        pick = {}
        for slot, row in shown.items():
            if row.edition_id in here:
                pick[slot] = (chunk_id, row.edition_id)
            else:
                other = next((e for e in fallback[row.edition_id] if e in here), None)
                if other is not None:
                    pick[slot] = (chunk_id, other)
        picks.append(pick)
    return picks


def build_passage(oref, primary="primary", translation="translation", fill=True, spans=True, reader=None) -> dict:
    """The answer of `passage/<ref>` for a `Ref` (see the module documentation)."""
    from sefaria.model.schema import DictionaryEntryNode
    from text_model.repository import library_docs
    from text_model.repository.text_content import apply_linker_spans

    reader = reader or library_docs.Reader()
    index = oref.index
    rows = api_text.work_versions(reader, index.title)
    work_id = api_text.work_id_of(reader, index.title, rows)
    if work_id is None:
        raise TmNotFound(f"No text is stored for {index.title}")
    names = Names(reader, index, work_id)
    location = api_text.locate(reader, oref, work_id)

    asked = None
    if not oref.is_range():
        first = _first_section(reader, names, oref, location)
        if first is not None and first != oref:
            asked, oref = oref.normal(), first.default_child_ref()
            location = api_text.locate(reader, oref, work_id)

    node = oref.index_node
    entry = _dictionary_strings(oref) if isinstance(node, DictionaryEntryNode) else None
    cells = api_text.cells(reader, location) if location is not None else []
    answer = _ref_fields(oref)
    if asked:
        answer["asked"] = asked
    if not cells and not entry:
        prev, nxt = _neighbour_refs(reader, names, oref, location)
        has_text = False
        if location is not None:
            has_text = bool(
                api_text.first_placement(reader, [location.node_id], location.section_lo, location.section_hi)
            )
        answer.update({"empty": True, "sectionHasText": has_text, "prev": prev, "next": nxt})
        return answer

    if entry:  # a dictionary entry is in the one version its lexicon names
        try:
            lexicon_version = node.parent.lexicon.version_title
        except AttributeError:
            lexicon_version = None
        available = [r for r in rows if r.doc["versionTitle"] == lexicon_version] or rows
    else:
        with_text = {e for _a, _c, editions in cells for e in editions}
        available = [r for r in rows if r.edition_id in with_text]
    warnings, chosen = [], []
    for slot, param in (("primary", primary), ("translation", translation)):
        row = choose_version(param, available)
        if row is None:
            warnings.append(_warning(slot, param, oref))
        elif row not in chosen:
            chosen.append(row)
    # the roles, as the reader has always read them off the two versions returned
    slots = {
        "primary": next((r for r in chosen if r.doc.get("isPrimary")), None)
        or next((r for r in chosen if r.doc.get("isSource")), None),
        "translation": next((r for r in chosen if not r.doc.get("isPrimary")), None),
    }
    shown = {slot: row for slot, row in slots.items() if row is not None}

    title = oref.book
    segments = []
    if entry:
        for number, string in entry:
            parts = [str(number)]
            segment = {"ref": names.ref(title, parts), "address": parts, "sectionRef": title}
            segment.update(dict.fromkeys(shown, string))
            segments.append(segment)
    else:
        picks = _pick_editions(cells, shown, available, fill)
        rules = {r.edition_id: r.rules for r in rows}
        htmls = api_text.html(reader, [pair for pick in picks for pair in pick.values()], rules)
        for (address, _chunk_id, _editions), pick in zip(cells, picks):
            if not pick:
                continue
            parts = names.address(node, address)
            segment = {"ref": names.ref(title, parts), "address": parts, "sectionRef": names.ref(title, parts[:-1])}
            for slot, pair in pick.items():
                segment[slot] = htmls.get(pair, "")
            segments.append(segment)

    if spans:
        chunks = api_text.linker_chunks(
            [s["ref"] for s in segments], {row.doc["versionTitle"] for row in shown.values()}
        )
        if chunks:
            for segment in segments:
                for slot, row in shown.items():
                    language = "he" if row.doc.get("direction") == "rtl" else "en"
                    chunk = chunks.get((segment["ref"], row.doc["versionTitle"], language))
                    if chunk is not None and slot in segment:
                        segment[slot] = apply_linker_spans(chunk, segment[slot])

    markers = alt_markers(index, oref, segments[0]["ref"] if len(segments) == 1 else None)
    if markers:
        for segment in segments:
            marker = markers.get(segment["ref"])
            if marker:
                segment["alt"] = marker

    prev, nxt = _neighbour_refs(reader, names, oref, location)
    answer.update({"prev": prev, "next": nxt})
    answer.update(_book_fields(oref))
    answer["versions"] = {slot: version_meta(row) for slot, row in slots.items() if row is not None}
    answer["availableVersions"] = [version_meta(r) for r in available]
    answer["segments"] = segments
    answer["warnings"] = warnings
    return answer


@tm_view
def passage(request, tref):
    """GET /api/tm/passage/<ref>?primary=<version>&translation=<version>[&fill=0][&spans=0]"""
    oref = parse_ref(tref)
    return tm_json(
        build_passage(
            oref,
            request.GET.get("primary") or "primary",
            request.GET.get("translation") or "translation",
            fill=flag(request, "fill", True),
            spans=flag(request, "spans", True),
        )
    )


# ---------------------------------------------------------------------------------------------------------------------
# versions
# ---------------------------------------------------------------------------------------------------------------------


def build_versions(oref, role=None, text=False, reader=None) -> dict:
    """The answer of `versions/<ref>`: the versions with text at the ref (for a book or a node with children: every
    version of the book, as the old endpoint), in version order; `role` "translation" / "source" keeps those;
    `text` adds each version's own strings there (no filling from other versions, no linker spans)."""
    from text_model.repository import library_docs

    reader = reader or library_docs.Reader()
    index = oref.index
    rows = api_text.work_versions(reader, index.title)
    work_id = api_text.work_id_of(reader, index.title, rows)
    location = api_text.locate(reader, oref, work_id) if work_id is not None else None
    by_edition = None
    if location is not None:
        if text:
            wanted = [r for r in rows if _has_role(r, role)]
            rules = {r.edition_id: r.rules for r in rows}
            by_edition = api_text.editions_text(reader, location, [r.edition_id for r in wanted], rules)
            rows = [r for r in wanted if r.edition_id in by_edition]
        elif location.lo is None:
            with_text = api_text.editions_in_node(reader, location.node_id, [r.edition_id for r in rows])
            rows = [r for r in rows if r.edition_id in with_text]
        else:
            with_text = {e for _a, _c, editions in api_text.cells(reader, location) for e in editions}
            rows = [r for r in rows if r.edition_id in with_text]
    out = []
    for row in rows:
        if not _has_role(row, role):
            continue
        meta = version_meta(row)
        if by_edition is not None:
            meta["text"] = [html for _address, html in by_edition[row.edition_id]]
        out.append(meta)
    return {"ref": oref.normal(), "versions": out}


def _has_role(row, role) -> bool:
    if role == "translation":
        return not row.doc.get("isSource")
    if role == "source":
        return bool(row.doc.get("isSource"))
    return True


@tm_view
def versions(request, tref):
    """GET /api/tm/versions/<ref>[?role=translation|source][&text=1]"""
    role = request.GET.get("role")
    if role not in (None, "translation", "source"):
        msg = "role must be translation or source"
        raise InputError(msg)
    return tm_json(build_versions(parse_ref(tref), role, flag(request, "text")))


# ---------------------------------------------------------------------------------------------------------------------
# the translations page of a language
# ---------------------------------------------------------------------------------------------------------------------

# In these languages the commentaries of one commentator are listed once, by the commentator's name.
BUNDLED_COMMENTARY_LANGUAGES = ("en", "he")


def build_translations(lang: str, reader=None) -> dict:
    """The texts that have a version in `lang`, each once (its first version in the order of
    `api_text.translation_rows`), by corpus and second category, as `translations_api` (reader/views.py) groups
    them, each with the `url` the page links to (the reader at the first section in that version, or a bundled
    commentator's category page)."""
    from sefaria.model import Ref, library
    from text_model.repository import library_docs

    reader = reader or library_docs.Reader()
    corpora, seen = {}, set()
    for title, vtitle, family, first_section in api_text.translation_rows(reader, lang):
        if title in seen:
            continue
        try:
            index = library.get_index(title)
        except Exception:  # noqa: BLE001 -- no index record: not a text of the library
            continue
        categories = list(index.categories)
        if "Reference" in categories:
            continue
        seen.add(title)
        categories += ["Uncategorized"] * (2 - len(categories))
        texts = corpora.setdefault(categories[0], {}).setdefault(categories[1], [])
        collective = getattr(index, "collective_title", None)
        if getattr(index, "dependence", None) == "Commentary" and collective is not None:
            bundled = lang in BUNDLED_COMMENTARY_LANGUAGES
        else:
            bundled = False
        if bundled:
            if any(text["title"] == collective for text in texts):
                continue
            if collective not in categories:  # no category page of the commentator: not listed, as before
                continue
            url = "/texts/" + "/".join(categories[: categories.index(collective) + 1])
            item = {"title": collective, "url": url}
        else:
            if not first_section:  # a version with no text (the old endpoint fails on it)
                continue
            params = urllib.parse.urlencode({"ven": f"{family}|{vtitle}", "lang": "bi"})
            item = {"title": index.title, "url": f"/{Ref(first_section).url()}?{params}"}
        order = getattr(index, "order", None)
        if order:
            item["order"] = order[0]
        texts.append(item)
    return {"lang": lang, "corpora": corpora}


@tm_view
def translations(request, lang):
    """GET /api/tm/translations/<lang>"""
    return tm_json(build_translations(lang))


# ---------------------------------------------------------------------------------------------------------------------
# a random segment
# ---------------------------------------------------------------------------------------------------------------------

RANDOM_TRIES = 20


def build_random(categories=None, titles=None, reader=None, rng=None) -> dict:
    """A random segment with text: a book picked among all (or among those named by title or by first category),
    then one of its addresses with text, as `random_ref` (reader/views.py) picks; a book with nothing to pick (no
    text, a dictionary) is passed over."""
    import random

    from sefaria.model import library
    from text_model.repository import api_book, library_docs

    rng = rng or random
    reader = reader or library_docs.Reader()
    indexes = library.all_index_records()
    if categories is not None or titles is not None:
        categories, titles = categories or set(), titles or set()
        indexes = [x for x in indexes if x.title in titles or x.get_primary_category() in categories]
    if not indexes:
        msg = "No book matches the categories or titles given"
        raise TmNotFound(msg)
    for _ in range(RANDOM_TRIES):
        index = rng.choice(indexes)
        work_id = api_book.work_id_of(reader, index.title)
        hit = api_text.random_address(reader, work_id, rng.randrange) if work_id is not None else None
        if hit is None:
            continue
        leaf = Names(reader, index, work_id).node(hit[0])
        if leaf is None or len(hit[1]) != leaf.depth or min(hit[1]) < 1:
            continue
        tref = Names.ref(leaf.full_title("en"), Names.address(leaf, hit[1]))
        return {"ref": tref, "book": index.title, "sections": Names.address(leaf, hit[1])}
    msg = "No text found in the books tried"
    raise TmNotFound(msg)


@tm_view
def random_segment(request):
    """GET /api/tm/random[?categories=a|b][&titles=x|y]"""
    categories = set(request.GET["categories"].split("|")) if "categories" in request.GET else None
    titles = set(request.GET["titles"].split("|")) if "titles" in request.GET else None
    response = tm_json(build_random(categories, titles))
    response["Cache-Control"] = "no-store"
    return response


urlpatterns = [
    path("passage/<path:tref>", passage),
    path("versions/<path:tref>", versions),
    path("translations/<str:lang>", translations),
    path("random", random_segment),
]
