"""`/api/tm/related/...`: what is attached to a ref besides its links (docs/text-data-model/new-apis.md).

* `related/<ref>`: the topics, manuscript pages, audio clips and guides of a section (or any ref), each with the
  segments of the ref it is anchored to, as the connections panel's Resources, Topics, Manuscripts and Torah Readings
  views read them.
* `related/<ref>/websites`: the web pages that cite a segment (or a range of segments), a page at a time.

Sheets and a reader's own notes are not here: sheets did not move to the text model and notes are user data (both
stay on `/api/related`).
"""

from django.urls import path

from sefaria.system.exceptions import InputError
from text_model.api.common import TmNotFound, int_param, tm_json, tm_view
from text_model.repository.api_related import RefResources

WEB_PAGE = 500
MAX_WEB_PAGE = 1000


def _resources(tref, kinds=None, check=None) -> RefResources:
    """The resources of the ref a URL names. 404 for a ref that does not exist, 400 for one that cannot be read."""
    from sefaria.model import Ref
    from sefaria.system.exceptions import BookNameError, PartialRefInputError
    from text_model.repository.mongo_face import UnsupportedQuery

    try:
        oref = Ref.instantiate_ref_with_legacy_parse_fallback(tref, fallback_to_partial_match=False)
    except (BookNameError, PartialRefInputError):
        raise
    except InputError as error:
        raise TmNotFound(str(error)) from None
    if check is not None:
        check(oref)
    try:
        return RefResources(oref, kinds) if kinds else RefResources(oref)
    except UnsupportedQuery as error:
        raise InputError(str(error)) from None


def _head(read: RefResources) -> dict:
    oref = read.oref
    return {"ref": oref.normal(), "heRef": oref.he_normal(), "book": oref.index.title, "segments": read.segments}


def _table(rows: dict, key, build) -> int:
    """The index of `key` in a table of distinct rows, adding `build()` for a new one."""
    if key not in rows:
        rows[key] = (len(rows), build())
    return rows[key][0]


def _present(**fields) -> dict:
    return {k: v for k, v in fields.items() if v is not None}


@tm_view
def related(request, tref):
    """What is attached to `tref`. Every item names the place it is anchored to (`anchorRef`) and `segments`, the
    indexes into `segments` (the segment refs of the ref, in reading order) of the segments it covers:

    * `topics`, `dataSources`, `topicLinks`: the ref-topic links, most relevant first; a link names its topic and who
      made the connection by index, and `pr`, its rank;
    * `manuscripts`, `manuscriptPages`: the pages of manuscripts, a page once per place it is anchored to;
    * `media`, `mediaClips`: the recordings and their clips (`start`, `end` in seconds, as strings);
    * `guides`: the learning guides, as anchors (the reader only counts them).
    """
    read = _resources(tref)
    out = _head(read)

    topics, links = read.topic_links()
    sources = {}
    topic_index = {row[0]: i for i, row in enumerate(topics)}
    out["topics"] = [
        _present(slug=slug, title={"en": en or "", "he": he or ""}, description=_present(en=d_en, he=d_he) or None)
        for _tid, slug, en, he, d_en, d_he in topics
    ]
    out["topicLinks"] = []
    for f in links:
        source = f.detail["source"]
        row = {"topic": topic_index[f.detail["topic_id"]]}
        if source is not None:
            row["dataSource"] = _table(sources, source[0], lambda s=source: {"en": s[1], "he": s[2]})
        row.update(_present(pr=f.detail["order"].get("pr")), anchorRef=f.ref, segments=f.segments)
        out["topicLinks"].append(row)
    out["dataSources"] = [row for _i, row in sources.values()]

    pages, manuscripts = read.manuscript_pages(), {}
    out["manuscriptPages"] = []
    for f in read.in_served_order("manuscript_page"):
        page = pages.get(f.resource_id)
        if page is None:
            continue
        _rid, page_key, image, thumbnail, slug, title, title_he, desc, desc_he, license_, source = page
        manuscript = _table(
            manuscripts,
            slug,
            lambda m=(slug, title, title_he, desc, desc_he, license_, source): _present(
                slug=m[0], title=m[1], heTitle=m[2], description=m[3], heDescription=m[4], license=m[5], source=m[6]
            ),
        )
        out["manuscriptPages"].append(
            {
                "manuscript": manuscript,
                "pageId": page_key,
                "image": image,
                "thumbnail": thumbnail,
                "anchorRef": f.ref,
                "segments": f.segments,
            }
        )
    out["manuscripts"] = [row for _i, row in manuscripts.values()]

    recordings, media = read.media(), {}
    out["mediaClips"] = []
    for f in read.in_served_order("media"):
        recording = recordings.get(f.resource_id)
        if recording is None:
            continue
        _rid, url, source, source_he, site, license_, desc, desc_he = recording
        index = _table(
            media,
            f.resource_id,
            lambda m=(url, source, source_he, site, license_, desc, desc_he): _present(
                url=m[0],
                source=m[1],
                sourceHe=m[2],
                sourceSite=m[3],
                license=m[4],
                description=m[5],
                descriptionHe=m[6],
            ),
        )
        out["mediaClips"].append(
            {
                "media": index,
                "start": None if f.start is None else str(f.start),
                "end": None if f.end is None else str(f.end),
                "anchorRef": f.ref,
                "segments": f.segments,
            }
        )
    out["media"] = [row for _i, row in media.values()]

    out["guides"] = [{"anchorRef": f.ref, "segments": f.segments} for f in read.in_served_order("guide")]
    return tm_json(out)


def _segments_only(oref):
    """`get_webpages_for_ref`: web pages are read of a segment or of a range of segments of one section."""
    if not (oref.is_segment_level() or (oref.is_range() and oref.range_depth() == 1)):
        msg = "web pages are read of a segment or of a range of segments of one section"
        raise InputError(msg)


@tm_view
def related_websites(request, tref):
    """The web pages citing `tref` (a segment, or a range of segments of one section), in the old endpoint's order,
    a page of them at a time (`offset`, `limit`: default 500, at most 1000; `total` counts them all). A page names its
    site by index into `sites` (the sites of the pages listed) and, in `segments`, the segments of the ref its
    `anchorRef` covers."""
    from remote_config import remoteConfigCache
    from remote_config.keys import ENABLE_WEBPAGES
    from sefaria.model.webpage import WebPage

    offset = int_param(request, "offset", 0, lo=0)
    limit = int_param(request, "limit", WEB_PAGE, lo=1, hi=MAX_WEB_PAGE)
    read = _resources(tref, ["webpage"], _segments_only)
    found = read.webpages() if remoteConfigCache.get(ENABLE_WEBPAGES, True) else []
    out = _head(read)
    out.update(total=len(found), offset=offset, limit=limit)
    sites, pages = {}, []
    for f, row, domain, site in found[offset : offset + limit]:
        _rid, url, title, description, _updated, hits, authors, article_source, _signature = row
        name = site["name"] if site else domain
        favicon = f"https://www.google.com/s2/favicons?domain={site['domains'][0]}" if site else None
        page = {
            "site": _table(
                sites, (name, domain), lambda n=name, d=domain, i=favicon: {"name": n, "domain": d, "favicon": i}
            ),
            "url": url,
            "title": WebPage.clean_title(title, site, name),
            "description": WebPage.clean_description(description or ""),
            "linkerHits": hits or 0,
        }
        page.update(_present(authors=authors, articleSource=article_source), anchorRef=f.ref, segments=f.segments)
        pages.append(page)
    out["sites"] = [row for _i, row in sites.values()]
    out["pages"] = pages
    return tm_json(out)


urlpatterns = [
    path("related/<path:tref>/websites", related_websites),
    path("related/<path:tref>", related),
]
