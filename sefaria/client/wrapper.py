import contextlib
import re

import structlog

from sefaria.helper.text import get_parasha_ref_set, get_talmud_perek_ref_set

logger = structlog.get_logger(__name__)

from sefaria.constants.model import get_direction_from_legacy_lang
from sefaria.datatype.jagged_array import JaggedTextArray
from sefaria.model import *
from sefaria.model.user_profile import public_user_data, user_link
from sefaria.sheets import get_sheets_for_ref
from sefaria.system.exceptions import InputError, NoVersionFoundError
from sefaria.utils.hebrew import hebrew_term


def format_link_object_for_client(link, with_text, ref, pos=None):
    """
    :param link: Link object
    :param ref: Ref object of the source of the link
    :param pos: Position of the Ref in the Link.  If not passed, it will be derived from the first two arguments.
    :return: Dict
    """
    com = {}

    # The text we're asked to get links to
    anchorTref = link.refs[pos]
    anchorRef = Ref(anchorTref)
    anchorTrefExpanded = getattr(link, f"expandedRefs{pos}")

    # The link we found to anchorRef
    linkPos = (pos + 1) % 2
    linkTref = link.refs[linkPos]
    linkRef = Ref(linkTref)
    langs = getattr(link, "availableLangs", [[], []])
    linkLangs = langs[linkPos]

    com["_id"] = str(link._id)
    com["index_title"] = linkRef.index.title
    com["category"] = linkRef.primary_category  # usually the index's categories[0] or "Commentary".
    com["type"] = link.type
    com["ref"] = linkTref
    com["anchorRef"] = anchorTref
    com["anchorRefExpanded"] = anchorTrefExpanded
    com["sourceRef"] = linkTref
    com["sourceHeRef"] = linkRef.he_normal()
    com["anchorVerse"] = anchorRef.sections[-1] if len(anchorRef.sections) else 0
    com["sourceHasEn"] = "en" in linkLangs
    # com["anchorText"]        = getattr(link, "anchorText", "") # not currently used
    if getattr(link, "inline_reference", None):
        com["inline_reference"] = getattr(link, "inline_reference", None)
    if getattr(link, "highlightedWords", None):
        com["highlightedWords"] = getattr(link, "highlightedWords", None)
    if getattr(link, "versions", None) and link.type == "essay" and getattr(link, "displayedText", None):
        com["anchorVersion"] = {
            "title": link.versions[pos]["title"],
            "language": link.versions[pos].get("language", None),
        }
        com["sourceVersion"] = {
            "title": link.versions[linkPos]["title"],
            "language": link.versions[linkPos].get("language", None),
        }
        com["displayedText"] = link.displayedText[linkPos]  # we only want source displayedText

    compDate = getattr(linkRef.index, "compDate", None)  # default comp date to in the future
    if compDate:
        com["compDate"] = compDate

    com["commentaryNum"] = _commentary_num(linkRef)

    if with_text:
        en_text = linkRef.text(direction="ltr").text
        he_text = linkRef.text(direction="rtl").text
        com["text"] = en_text if isinstance(en_text, str) else JaggedTextArray(en_text).flatten_to_array()
        com["he"] = he_text if isinstance(he_text, str) else JaggedTextArray(he_text).flatten_to_array()

    com["collectiveTitle"] = _collective_title(linkRef.index, com["type"])
    com["category"] = _link_category(com["category"], com["type"])

    if linkRef.index_node.primary_title("he"):
        com["heTitle"] = linkRef.index_node.primary_title("he")

    return com


def _commentary_num(ref):
    """A decimal comment number based on the last two digits of the section array, padded out, so that comparison between
    comment numbers are apples-to-apples."""
    lsections = ref.sections[:] + [0] * (ref.index_node.depth - len(ref.sections))
    if len(lsections) == 1:
        return lsections[-1]
    return float("{}.{:04d}".format(*lsections[-2:])) if len(lsections) > 1 else 0


def _collective_title(index, link_type):
    """If the link is commentary, strip redundant info (e.g. "Rashi on Genesis 4:2" -> "Rashi"): there is explicit data
    on the index record for it."""
    if link_type != "commentary":
        return {"en": index.title, "he": index.get_title("he")}
    return {
        "en": getattr(index, "collective_title", index.title),
        "he": hebrew_term(getattr(index, "collective_title", index.get_title("he"))),
    }


def _link_category(category, link_type):
    if link_type == "essay":
        return "Essay"
    if link_type != "commentary" and category == "Commentary":
        return "Quoting Commentary"
    return category


def format_object_for_client(obj, with_text=True, ref=None, pos=None):
    """
    Assumption here is that if obj is a Link, and ref and pos are not specified, then position 0 is the root ref.
    :param obj:
    :param ref:
    :param pos:
    :return:
    """
    if isinstance(obj, Note):
        return format_note_object_for_client(obj)
    if isinstance(obj, Link):
        if not ref and not pos:
            ref = obj.refs[0]
            pos = 0
        return format_link_object_for_client(obj, with_text, ref, pos)
    raise InputError(f"{obj.__class__.__name__} not valid for format_object_for_client")


def format_note_object_for_client(note):
    """
    Returns an object that represents note in the format expected by the reader client,
    matching the format of links, which are currently handled together.
    """
    anchor_oref = Ref(note.ref).padded_ref()
    ownerData = public_user_data(note.owner)

    com = {
        "category": "Notes",
        "type": "note",
        "owner": note.owner,
        "_id": str(note._id),
        "anchorRef": note.ref,
        "anchorVerse": anchor_oref.sections[-1],
        "anchorText": getattr(note, "anchorText", ""),
        "public": getattr(note, "public", False),
        "commentator": user_link(note.owner),
        "text": note.text,
        "title": getattr(note, "title", ""),
        "ownerName": ownerData["name"],
        "ownerProfileUrl": ownerData["profileUrl"],
        "ownerImageUrl": ownerData["imageUrl"],
    }
    return com


def format_sheet_as_link(sheet):
    sheet["category"] = sheet["collectionTOC"].get("dependence", sheet["collectionTOC"]["categories"][0])
    sheet["collectiveTitle"] = (
        sheet["collectionTOC"]["collectiveTitle"]
        if "collectiveTitle" in sheet["collectionTOC"]
        else {"en": sheet["collectionTOC"]["title"], "he": sheet["collectionTOC"]["heTitle"]}
    )
    sheet["index_title"] = sheet["collectiveTitle"]["en"]
    sheet["sourceRef"] = sheet["title"]
    sheet["sourceHeRef"] = sheet["title"]
    sheet["isSheet"] = True
    return sheet


def get_notes(oref, public=True, uid=None, context=1):
    """
    Returns a list of notes related to ref.
    If public, include any public note.
    If uid is set, return private notes of uid.
    """
    noteset = oref.noteset(public, uid)
    notes = [format_object_for_client(n) for n in noteset]

    return notes


def _texts_read_in_bulk(trefs, with_text, splits):
    """On Postgres (the `text` domain), with text: a context in which the text of every section the refs `trefs` name is
    read in one bulk read (text_model.repository.versions.prefetched_sections) instead of one `TextChunk` read per
    section and language below. Elsewhere it does nothing."""
    from text_model.backend import uses_postgres

    if not with_text or not uses_postgres("text"):
        return contextlib.nullcontext()
    from text_model.repository.versions import prefetched_sections

    # below, a section's text is only cut to the positions of the links' refs in it (`subarray`, `distance`): only
    # those strings are rendered
    needed = {}
    for tref in trefs:
        try:
            oref = Ref(tref)
            if oref.is_spanning():
                splits[oref] = oref.split_spanning_ref()  # reused below: it reads the version state
            for oref in splits.get(oref, [oref]):
                positions = needed.setdefault(oref.top_section_ref(), [])
                positions.append(([i - 1 for i in oref.sections], [i - 1 for i in oref.toSections]))
        except (InputError, AttributeError):
            continue  # skipped below as well
    return prefetched_sections(list(needed), needed)


def _is_shown_anchor(tref):
    """Does get_links show links of this ref?"""
    # Skip any anchor refs that aren't segment level.  Unrolling the call to is_segment_level() here, just to save the N function calls.
    anchor_ref = Ref(tref)
    node_depth = getattr(anchor_ref.index_node, "depth", None)
    if node_depth is None or len(anchor_ref.sections) != node_depth:
        return False
    # don't return links to perek level talmud or parasha refs even though they are technically segment level.
    return tref not in get_talmud_perek_ref_set() and tref not in get_parasha_ref_set()


def _is_shown_source(tref):
    """Does get_links show links to this ref?"""
    # Skip any related refs that are super section level
    source_ref = Ref(tref)
    node_depth = getattr(source_ref.index_node, "depth", None)
    return node_depth is not None and len(source_ref.sections) + 1 >= node_depth


def _is_shown_link(refs, pos):
    """Does get_links show a link between these refs, `refs[pos]` being the one it was asked about?"""
    try:
        return _is_shown_anchor(refs[pos]) and _is_shown_source(refs[0 if pos == 1 else 1])
    except InputError:
        logger.warning(f"Bad link: {refs[0]} - {refs[1]}")
    except AttributeError as e:
        logger.error(f"AttributeError in presenting link: {refs[0]} - {refs[1]} : {e}")
    return False


def _links_for_client(linkset, in_ref, nref):
    """The links get_links shows, in client format."""
    # For all links that mention ref (in any position)
    for link in linkset:
        # each link contains 2 refs in a list
        # find the position (0 or 1) of "anchor", the one we're getting links for
        # If both sides of the ref are in the same section of a text, only one direction will be used.  bug? maybe not.
        pos = 0 if any(in_ref(tref) for tref in link.expandedRefs0) else 1
        if not _is_shown_link(link.refs, pos):
            continue
        try:
            yield format_link_object_for_client(link, False, nref, pos)
        except InputError:
            logger.warning(f"Bad link: {link.refs[0]} - {link.refs[1]}")
        except AttributeError as e:
            logger.error(f"AttributeError in presenting link: {link.refs[0]} - {link.refs[1]} : {e}")


def _worked_out_once(function):
    """`function(tref, ...)`, called once for the same arguments; None for a ref it cannot be worked out for."""
    known = {}

    def get(*args):
        if args not in known:
            known[args] = None
            try:
                known[args] = function(*args)
            except InputError:
                logger.warning(f"Bad link: {args[0]}")
            except AttributeError as e:
                logger.error(f"AttributeError in presenting link: {args[0]} : {e}")
        return known[args]

    return get


def _links_for_client_from_rows(oref, in_ref):
    """`_links_for_client` of the links of `oref` on Postgres: the same dicts, made from rows that hold only what they show
    (`LinkReader.client_links`), without a Link object per link. What they say of a ref is worked out once per ref, and of
    a book once per book."""
    from text_model.repository.links import LinkReader

    books = {}  # (index title, link type) -> (category, collective title)

    def source_fields(tref, link_type):
        """(the fields before the link's own, the ones after them) of a link of this type to `tref`."""
        ref = Ref(tref)
        index = ref.index
        key = (index.title, link_type)
        if key not in books:
            books[key] = _link_category(ref.primary_category, link_type), _collective_title(index, link_type)
        category, collective_title = books[key]
        last = {"commentaryNum": _commentary_num(ref), "collectiveTitle": collective_title}
        if getattr(index, "compDate", None):
            last = {"compDate": index.compDate, **last}
        if ref.index_node.primary_title("he"):
            last["heTitle"] = ref.index_node.primary_title("he")
        return index.title, category, ref.he_normal(), last

    def anchor_verse(tref):
        sections = Ref(tref).sections
        return sections[-1] if len(sections) else 0

    source_of, verse_of = _worked_out_once(source_fields), _worked_out_once(anchor_verse)
    rows = LinkReader().client_links(
        oref, in_ref, _worked_out_once(_is_shown_anchor), _worked_out_once(_is_shown_source)
    )
    links = []
    for link_id, link_type, marker, anchor_tref, anchor_expanded, source_tref, has_en, essay in rows:
        source, verse = source_of(source_tref, link_type), verse_of(anchor_tref)
        if source is None or verse is None:
            continue
        index_title, category, he_ref, last = source
        com = {
            "_id": str(link_id),
            "index_title": index_title,
            "category": category,
            "type": link_type,
            "ref": source_tref,
            "anchorRef": anchor_tref,
            "anchorRefExpanded": anchor_expanded,
            "sourceRef": source_tref,
            "sourceHeRef": he_ref,
            "anchorVerse": verse,
            "sourceHasEn": has_en,
        }
        if marker:
            com["inline_reference"] = marker
        if essay:
            (anchor_version, _en, _he), (source_version, en, he) = essay
            com["anchorVersion"] = {"title": anchor_version, "language": "en"}
            com["sourceVersion"] = {"title": source_version, "language": "en"}
            com["displayedText"] = {"en": en, "he": he}  # we only want source displayedText
        com.update(last)
        links.append(com)
    return links


def _reads_rows():
    """Links on Postgres, unless a parity oracle hooks the full documents."""
    from text_model.backend import uses_postgres

    if not uses_postgres("links"):
        return False
    from text_model.repository.links import MONGO_FORMS

    return not MONGO_FORMS


def get_links(tref, with_text=True, with_sheet_links=False, categories=None, public_sheets=None):
    """
    Return a list of links tied to 'ref' in client format.
    If `with_text`, retrieve texts for each link.
    If `with_sheet_links` include sheet results for sheets in collections which are listed in the TOC.
    If `public_sheets` (the result of get_sheets_for_ref(tref), full or slim) is given, those sheet results are taken
    from it instead of querying again - they are its subset.
    If `categories` is provided, only include links whose derived client-facing category matches.
    """
    links = []
    categories = set(categories) if categories else None
    oref = Ref(tref)
    nRef = oref.normal()
    lenRef = len(nRef)
    reRef = oref.regex() if oref.is_range() else None

    # for storing all the section level texts that need to be looked up
    texts = {}

    def in_ref(segment_tref):
        return bool(re.match(reRef, segment_tref)) if reRef else segment_tref[:lenRef] == nRef

    if _reads_rows():
        shown = _links_for_client_from_rows(oref, in_ref)
        trefs = (com["ref"] for com in shown)
    else:
        linkset = LinkSet(oref)
        shown = _links_for_client(linkset, in_ref, nRef)
        trefs = (link_tref for link in linkset for link_tref in link.refs)
    splits = {}  # Ref -> its split_spanning_ref(), when computed for the bulk read
    with _texts_read_in_bulk(trefs, with_text, splits):
        for com in shown:
            # Rather than getting text with each link, walk through all links here,
            # caching text so that redundant DB calls can be minimized
            # If link is spanning, split into section refs and rejoin
            try:
                if with_text:
                    original_com_oref = Ref(com["ref"])
                    com_orefs = splits.get(original_com_oref) or original_com_oref.split_spanning_ref()
                    for com_oref in com_orefs:
                        top_oref = com_oref.top_section_ref()
                        # Lookup and save top level text, only if we haven't already
                        top_nref = top_oref.normal()
                        if top_nref not in texts:
                            for lang in ("en", "he"):
                                direction = get_direction_from_legacy_lang(lang)
                                top_nref_tc = top_oref.text(direction=direction)
                                if (
                                    not top_nref_tc._version_candidates
                                    and VersionSet({"title": top_oref.index.title}).count() == 0
                                ):
                                    raise NoVersionFoundError(f"No text record found for '{top_oref.index.title}'")
                                ja = top_nref_tc.ja()
                                versionInfoMap = (
                                    None
                                    if not top_nref_tc._version_candidates
                                    else {
                                        v.versionTitle: {
                                            "license": getattr(v, "license", ""),
                                            "versionTitleInHebrew": getattr(v, "versionTitleInHebrew", ""),
                                        }
                                        for v in top_nref_tc._version_candidates
                                    }
                                )
                                real_sources = (
                                    [s for s in top_nref_tc.sources if s] if top_nref_tc.sources is not None else None
                                )
                                if real_sources is not None and len(set(real_sources)) > 1:
                                    # genuinely merged from multiple distinct versions
                                    version = top_nref_tc.sources
                                elif real_sources:
                                    # one candidate supplied everything, among several candidates
                                    version = real_sources[0]
                                elif top_nref_tc.sources is None and top_nref_tc._version_candidates:
                                    # no merge was needed: exactly one candidate existed
                                    version = top_nref_tc.version().versionTitle
                                else:
                                    # no version exists in this language, or none had content here
                                    version = None

                                if isinstance(version, list):
                                    license = [
                                        versionInfoMap[vtitle]["license"] if vtitle else None for vtitle in version
                                    ]
                                    versionTitleInHebrew = [
                                        versionInfoMap[vtitle]["versionTitleInHebrew"] if vtitle else None
                                        for vtitle in version
                                    ]
                                elif version:
                                    license = versionInfoMap[version]["license"]
                                    versionTitleInHebrew = versionInfoMap[version]["versionTitleInHebrew"]
                                else:
                                    license = None
                                    versionTitleInHebrew = None
                                if top_nref not in texts:
                                    texts[top_nref] = {}
                                texts[top_nref][lang] = {
                                    "ja": ja,
                                    "version": version,
                                    "license": license,
                                    "versionTitleInHebrew": versionTitleInHebrew,
                                }
                        com_sections = [i - 1 for i in com_oref.sections]
                        com_toSections = [i - 1 for i in com_oref.toSections]
                        for lang, (attr, versionAttr, licenseAttr, vtitleInHeAttr) in (
                            ("he", ("he", "heVersionTitle", "heLicense", "heVersionTitleInHebrew")),
                            ("en", ("text", "versionTitle", "license", "versionTitleInHebrew")),
                        ):
                            temp_nref_data = texts[top_nref][lang]
                            # Because of how the jagged arrays work, res may be either a single line or a list of lines
                            res = temp_nref_data["ja"].subarray(com_sections[1:], com_toSections[1:]).array()
                            if (
                                attr not in com
                            ):  # If this is the first com_oref, and so the object doesn't contain any data in this field,
                                com[attr] = res  # Set the text directly in the object
                            else:  # This is not the first oref (this was a spanning ref, e.g. "Ketubot 110b:25-111a:1".
                                # We'll want to connect the texts from all pages together. As mentioned, each can be either a string or a list.
                                if isinstance(com[attr], str):
                                    com[attr] = [com[attr]]
                                if isinstance(res, str):
                                    res = [res]
                                com[attr] += res  # Once they're both definitely lists, merge the lists together.
                            temp_version = temp_nref_data["version"]
                            if isinstance(temp_version, str) or temp_version is None:
                                com[versionAttr] = temp_version
                                com[licenseAttr] = temp_nref_data["license"]
                                com[vtitleInHeAttr] = temp_nref_data["versionTitleInHebrew"]
                            else:
                                # merged. find exact version titles for each segment
                                start_sources = temp_nref_data["ja"].distance([], com_sections[1:])
                                if com_sections == com_toSections:
                                    # simplify for the common case
                                    versions = (
                                        temp_version[start_sources] if start_sources < len(temp_version) - 1 else None
                                    )
                                    licenses = (
                                        temp_nref_data["license"][start_sources]
                                        if start_sources < len(temp_nref_data["license"]) - 1
                                        else None
                                    )
                                    versionTitlesInHebrew = (
                                        temp_nref_data["versionTitleInHebrew"][start_sources]
                                        if start_sources < len(temp_nref_data["versionTitleInHebrew"]) - 1
                                        else None
                                    )
                                else:
                                    end_sources = temp_nref_data["ja"].distance([], com_toSections[1:])
                                    versions = temp_version[start_sources : end_sources + 1]
                                    licenses = temp_nref_data["license"][start_sources : end_sources + 1]
                                    versionTitlesInHebrew = temp_nref_data["versionTitleInHebrew"][
                                        start_sources : end_sources + 1
                                    ]
                                com[versionAttr] = versions
                                com[licenseAttr] = licenses
                                com[vtitleInHeAttr] = versionTitlesInHebrew
                links.append(com)
            except NoVersionFoundError:
                logger.warning(
                    f"Trying to get non existent text for ref '{top_nref}'. Link refs were: {com['anchorRef']}, {com['ref']}"
                )
                continue

    # Hard-coding automatic display of links to an underlying text. bound_texts = ("Rashba on ",)
    # E.g., when requesting "Steinsaltz on X" also include links to "X" as though they were connected directly to Steinsaltz.
    bound_texts = ("Steinsaltz on ",)
    for prefix in bound_texts:
        if nRef.startswith(prefix):
            base_ref = nRef[len(prefix) :]
            base_links = get_links(
                base_ref, with_text=with_text, with_sheet_links=with_sheet_links, categories=categories
            )

            def add_prefix(link):
                link["anchorRef"] = prefix + link["anchorRef"]
                link["anchorRefExpanded"] = [prefix + l for l in link["anchorRefExpanded"]]
                return link

            base_links = [add_prefix(link) for link in base_links]
            orig_links_refs = [(origlink["sourceRef"], origlink["anchorRef"]) for origlink in links]
            base_links = [
                x
                for x in base_links
                if ((x["sourceRef"], x["anchorRef"]) not in orig_links_refs) and (x["sourceRef"] != x["anchorRef"])
            ]
            links += base_links

    collections = library.get_collections_in_library()
    if with_sheet_links and len(collections):
        if public_sheets is not None:
            collection_sheet_ids = CollectionSet({"slug": {"$in": collections}}).sheet_ids()
            # Copy, since format_sheet_as_link mutates and public_sheets is also returned as is.
            sheet_links = [dict(sheet) for sheet in public_sheets if int(sheet["id"]) in collection_sheet_ids]
            if sheet_links and "title" not in sheet_links[0]:
                # Slim sheets lack the fields links are made of, so these few are loaded in full.
                sheet_links = get_sheets_for_ref(tref, sheet_ids={int(sheet["id"]) for sheet in sheet_links})
        else:
            sheet_links = get_sheets_for_ref(tref, in_collection=collections)
        formatted_sheet_links = [format_sheet_as_link(sheet) for sheet in sheet_links]
        links += formatted_sheet_links

    if categories is not None:
        links = [link for link in links if link["category"] in categories]

    return links
