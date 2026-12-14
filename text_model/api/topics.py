"""`/api/tm/topic/...`, `/api/tm/topics...`, `/api/tm/texts`: topics for the reader (docs/text-data-model/new-apis.md).

* `topic/<slug>`: a topic page in one answer: the topic, its place in the topics table of contents, the topics it is
  linked to, every source with how it is ranked and described, the books of the sources, and (`text=N`) the text of
  the first N sources of each list the page can open on.
* `topic/<slug>/brief`: the topic as a named-entity popup shows it (an ambiguous name: the topics it may mean).
* `topics`: the topics the A-Z list shows, with every title (the list page filters on them).
* `topics/toc`: the topics table of contents, with the fields the reader reads.
* `topics/pool/<pool>?n=`: a random sample of a pool's topics, with their titles (the landing page's cloud).
* `texts?ref=...&ref=...`: the sized text of refs (what `/api/bulktext` gave the topic page).

Not here: the sheets of a topic (sheets did not move), the featured topic and the trending topics (Django's topic of
the day and Google Analytics): they stay on the old endpoints.
"""

import json

from django.urls import path

from sefaria.system.exceptions import InputError
from text_model.api.common import TmNotFound, int_param, tm_json, tm_view
from text_model.repository.api_topics import (
    MIN_SOURCES_FOR_TOPIC_DISPLAY,
    TopicRead,
    TopicRow,
    pools_by_slug,
    toc_index,
)

LIBRARY_POOL = "library"
SIBLINGS = 20  # the side column's fallback list
MAX_TEXTS = 100  # sources with text in a topic answer; refs in a texts request
LINK_TYPES = ("about", "popular-writing-of")  # the page's source lists
ORDER_KEYS = {"comp_date": "compDate", "order_id": "orderId"}  # optional keys of a source's order
LIST_MAX_AGE = 3600


def _present(**fields) -> dict:
    return {k: v for k, v in fields.items() if v is not None}


def _lang(request) -> str:
    """`lang`: the interface language an order is computed for (en, the default, or he)."""
    lang = request.GET.get("lang", "en")
    if lang not in ("en", "he"):
        msg = "lang must be en or he"
        raise InputError(msg)
    return lang


def _translation(request) -> str | None:
    value = request.GET.get("translation") or None
    if value is not None and not (value.replace("-", "").isalnum() and len(value) <= 20):
        msg = "translation must be a language code"
        raise InputError(msg)
    return value


def _topic(read: TopicRead, slug: str) -> TopicRow:
    topic = read.topic(slug)
    if topic is None:
        msg = f"Topic {slug!r} does not exist"
        raise TmNotFound(msg)
    return topic


def _head(read: TopicRead, topic: TopicRow) -> dict:
    """What a page and a popup both show of a topic."""
    return _present(
        slug=topic.slug,
        primaryTitle=topic.primary_title,
        description=topic.served_description(),
        timePeriod=topic.time_period(),
    )


def _noindex(topic: TopicRow, pools) -> bool:
    """reader/views.py `topic_page`: a page is not indexed unless the topic would show in a list. As the reader
    computed it: in the A-Z list (`get_all_topics`), or displayable with three text sources, a published
    description or Sefaria's own data source."""
    listed = (
        LIBRARY_POOL in pools
        and topic.displayed is not False
        and (topic.num_text > 0 or topic.num_sheets > 0)
        and topic.should_display(MIN_SOURCES_FOR_TOPIC_DISPLAY, textual_only=True)
    )
    described = any((topic.served_description() or {}).get(k) for k in ("en", "he"))
    shown = topic.displayed is not False and (
        topic.num_text >= MIN_SOURCES_FOR_TOPIC_DISPLAY or described or topic.data_source == "sefaria"
    )
    return not (listed or shown)


def _book(title: str) -> dict:
    """A source's book as a source card reads it: its categories, its primary category and that one's Hebrew name."""
    from sefaria.model import library

    index = library.get_index(title)
    primary = index.get_primary_category()
    he = (library.get_simple_term_mapping().get(primary) or {}).get("he") if primary else None
    return _present(title=title, categories=index.categories, primaryCategory=primary or None, heCategory=he or None)


def _order(order) -> dict | None:
    """A source's order with the numbers the page sorts by (`processTopicsTabsData`: a missing one is its default)."""
    if order is None:
        return None
    primacy = order.get("curatedPrimacy") or {}
    out = {
        "availableLangs": order.get("availableLangs") or [],
        "numDatasource": order.get("numDatasource") or 1,
        "tfidf": order.get("tfidf") or 0,
        "pr": order.get("pr") or 0,
        "curatedPrimacy": {"en": primacy.get("en") or 0, "he": primacy.get("he") or 0},
    }
    for key, name in ORDER_KEYS.items():
        if key in order:
            out[name] = order[key]
    return out


def _description(d) -> dict | None:
    if d is None:
        return None
    return _present(
        title=d.get("title") or None,
        prompt=d.get("prompt") or None,
        aiTitle=d.get("ai_title") or None,
        published=d.get("published"),
        reviewState=d.get("review_state") or None,
        hasAiContext=True if d.get("ai_context") else None,
    )


def _is_notable(source, lang) -> bool:
    """The page's Notable Sources (`bucketTabs`): a title or prompt in the interface language, not unpublished."""
    d = source.descriptions.get(lang) or {}
    return bool(d.get("title") or d.get("prompt")) and d.get("published") is not False


def _with_text(groups, lang, count) -> list:
    """The sources a page shows first, whichever of its lists it opens on: the first `count` of each link type, the
    notable ones of "about" before the others (the Sources list; Notable Sources is its beginning)."""
    picked = []
    for link_type, sources in groups.items():
        if link_type == "about":
            sources = [s for s in sources if _is_notable(s, lang)] + [s for s in sources if not _is_notable(s, lang)]
        picked += sources[:count]
    return picked


def _texts(read: TopicRead, refs_and_chunks, translation) -> list[dict]:
    """`{heRef, he, en}` of each (ref, chunks): the sized text of a ref. A dictionary entry's text is the lexicon's,
    read as the old endpoint does."""
    from sefaria.model import Ref

    out, plain, positions = [], [], []
    for i, (tref, chunks) in enumerate(refs_and_chunks):
        oref = Ref(tref)
        out.append({"heRef": oref.he_normal()})
        if oref.index_node.is_virtual:
            from sefaria.views import bundle_many_texts

            old = bundle_many_texts([tref], False, True, 500, 600, translation)[tref]
            out[i].update(he=old.get("he", ""), en=old.get("en", ""))
        else:
            # the number the first section starts at: the ref's first segment, when it names one (unknown where the
            # displayed numbers are not positions: a text numbered with offsets)
            depth = getattr(oref.index_node, "depth", None)
            if getattr(oref.index_node, "index_offsets_by_depth", None):
                start = None
            else:
                start = oref.sections[-1] if oref.sections and len(oref.sections) == depth else 1
            plain.append((chunks, start))
            positions.append(i)
    for i, sides in zip(positions, read.sized_texts(plain, translation)):
        out[i].update(sides)
    return out


def _works(topic: TopicRow) -> list[dict]:
    """An author's works on Sefaria, grouped by category where a whole category is theirs
    (`AuthorTopic.get_aggregated_urls_for_authors_indexes`, run on a bare author). Its two reads of index records
    (`IndexSet({"authors": slug})` and the books of a category path, each a scan of every index document on the
    Postgres face: 1.5 s for Rashi) are answered from the library's index records in memory; the grouping is the old
    code's."""
    if topic.subclass != "author":
        return []
    from sefaria.model import Ref, library
    from sefaria.model.topic import AuthorTopic

    records = library.all_index_records()
    titles = [
        {"text": text, "lang": lang, **({"primary": True} if primary else {})}
        for lang, text, primary, _d in topic.titles
    ]
    author = AuthorTopic({"slug": topic.slug, "titles": titles})

    def authored():
        mine = [i for i in records if topic.slug in (getattr(i, "authors", None) or [])]
        return sorted(mine, key=lambda i: Ref(i.title).order_id())

    def in_path(path, include_dependant):
        # `library.get_indexes_in_category_path(path, include_dependant, full_records=True)`
        path = list(path)
        return [
            i
            for i in records
            if i.categories[: len(path)] == path and (include_dependant or not getattr(i, "dependence", None))
        ]

    def fill_category(indexes, path, include_dependant):
        # `AuthorTopic._authors_indexes_fill_category`, on the records in memory
        titles_set = {i.title for i in indexes}
        found = in_path(path, include_dependant) or in_path(path, True)
        if not found:
            return False
        ends = {tuple(i.categories[len(path) :]) for i in indexes}
        return not any(
            tuple(i.categories[len(path) :]) in ends
            and i.title not in titles_set
            and topic.slug not in set(getattr(i, "authors", None) or [])
            for i in found
        )

    author.get_authored_indexes = authored
    author._authors_indexes_fill_category = fill_category
    return [
        {"url": w["url"], "title": w["title"], "description": w["description"]}
        for w in author.get_aggregated_urls_for_authors_indexes()
    ]


@tm_view
def topic_page(request, slug):
    """A topic page. `lang` (en / he): the interface language the sources are ordered for. `text=N` (at most 100):
    with the text of the first N sources of each list the page can open on, `translation` naming the language of
    the translation side (default: the left-to-right versions)."""
    lang = _lang(request)
    count = int_param(request, "text", 0, lo=0, hi=MAX_TEXTS)
    translation = _translation(request)
    read = TopicRead()
    topic = _topic(read, slug)
    pool_map = pools_by_slug()
    pools = list(pool_map.get(topic.slug, []))
    toc = toc_index()
    above = toc["paths"].get(topic.slug) or []
    out = _head(read, topic)
    props = topic.properties
    out.update(
        _present(
            image=topic.image,
            ref=read.parasha_ref(topic),
            parasha=topic.parasha,
            portalSlug=topic.portal_slug,
        )
    )
    out["learnMore"] = {
        key: props[key]["value"]
        for key in ("enWikiLink", "heWikiLink", "jeLink", "enNliLink", "heNliLink")
        if (props.get(key) or {}).get("value")
    }
    out["pools"] = pools
    out["noindex"] = _noindex(topic, pools)
    out["categories"] = above
    siblings = toc["nodes"][above[-1]["slug"]].get("children") if above else toc["top"]
    out["siblings"] = [
        {"slug": n["slug"], "en": n["primaryTitle"]["en"], "he": n["primaryTitle"]["he"]}
        for n in (siblings or [])[:SIBLINGS]
    ]

    groups, _possibilities = read.link_groups(topic)
    out["linkGroups"] = [
        _present(
            slug=g["slug"],
            title=g["title"],
            pluralTitle=g["pluralTitle"],
            links=[
                _present(
                    topic=other.slug,
                    title=other.primary_title,
                    tfidf=tfidf,
                    shouldDisplay=other.should_display(),
                    pools=list(pool_map.get(other.slug, [])),
                )
                for other, tfidf in g["links"]
            ],
        )
        for g in groups
        if g["shouldDisplay"]
    ]

    # Sefaria._CAT_REF_LINK_TYPE_FILTER_MAP: an author directly under Authors shows only its Top Citations
    link_types = ["popular-writing-of"] if above and above[-1]["slug"] == "authors" else list(LINK_TYPES)
    by_type = {}
    for source in read.sources(topic, link_types, "hebrew" if lang == "he" else "english"):
        by_type.setdefault(source.link_type, []).append(source)
    texts = {}
    if count:
        picked = [s for s in _with_text(by_type, lang, count) if s.ref]
        for source, text in zip(picked, _texts(read, [(s.ref, s.segments) for s in picked], translation)):
            texts[source.resource_id] = text
    books = {}
    out["sourceGroups"] = []
    for link_type, sources in by_type.items():
        rows = []
        for s in sources:
            if s.book is not None and s.book not in books:
                books[s.book] = len(books)
            descriptions = {k: d for k in ("en", "he") if (d := _description(s.descriptions.get(k)))}
            rows.append(
                _present(
                    ref=s.ref,
                    book=books.get(s.book),
                    order=_order(s.order),
                    descriptions=descriptions or None,
                    text=texts.get(s.resource_id),
                )
            )
        out["sourceGroups"].append({"linkType": link_type, "sources": rows})
    out["books"] = [_book(title) for title in books]
    out["works"] = _works(topic)
    return tm_json(out)


@tm_view
def topic_brief(request, slug):
    """A topic as a popup on a name in the text shows it: its title, description and, for a person, when they
    lived. An ambiguous name has `possibilities`, the topics it may mean, each the same way."""
    read = TopicRead()
    topic = _topic(read, slug)
    out = _head(read, topic)
    if topic.ambiguous:
        _groups, possibilities = read.link_groups(topic)
        out["possibilities"] = [
            # `get_topic` lists a possibility with its description as stored (published or not)
            _present(slug=p.slug, primaryTitle=p.primary_title, description=p.description, timePeriod=p.time_period())
            for p in possibilities
        ]
    return tm_json(out)


@tm_view
def topic_list(request):
    """The topics of the library's A-Z list, most sources first: `[slug, English title, Hebrew title, other titles
    in English, other titles in Hebrew, description]` rows named by `columns` (a description only when published;
    the list page shows the titles and the description and filters on every title)."""
    read = TopicRead()
    rows = []
    for t in read.listed(LIBRARY_POOL):
        primary = t.primary_title
        described = {k: v for k, v in (t.served_description() or {}).items() if v}
        rows.append(
            [
                t.slug,
                primary["en"],
                primary["he"],
                [text for lang, text, _p, _d in t.titles if lang == "en"],
                [text for lang, text, _p, _d in t.titles if lang == "he"],
                described or None,
            ]
        )
    return tm_json(
        {"columns": ["slug", "en", "he", "titlesEn", "titlesHe", "description"], "topics": rows}, max_age=LIST_MAX_AGE
    )


TOC_KEYS = ("slug", "primaryTitle", "shouldDisplay", "displayOrder", "pools", "description", "categoryDescription")
_TOC_JSON: dict = {}


def _toc_node(node) -> dict:
    out = {k: node[k] for k in TOC_KEYS if k in node}
    if "children" in node:
        out["children"] = [_toc_node(child) for child in node["children"]]
    return out


@tm_view
def topic_toc(request):
    """The topics table of contents (the library's tree, kept in memory): a tree of `{slug, primaryTitle,
    shouldDisplay, displayOrder, pools, description, categoryDescription, children}`."""
    from django.http import HttpResponse

    toc = toc_index()["toc"]
    if _TOC_JSON.get("toc") is not toc:
        body = json.dumps({"toc": [_toc_node(n) for n in toc]}, ensure_ascii=False, separators=(",", ":"))
        _TOC_JSON.clear()
        _TOC_JSON.update(toc=toc, body=body)
    return HttpResponse(_TOC_JSON["body"], content_type="application/json; charset=utf-8")


@tm_view
def texts(request):
    """The sized text of refs (`ref`, repeated; at most 100): each `{asked, ref, heRef, he, en}`, `he` from the
    right-to-left versions and `en` from the left-to-right ones (or, with `translation`, from the versions in that
    language), each segment from the first version that has it, cut to 500-600 characters. A ref that does not
    exist is `{asked, error: true}`."""
    from sefaria.model import Ref

    asked = request.GET.getlist("ref")
    if not asked or len(asked) > MAX_TEXTS:
        msg = f"between 1 and {MAX_TEXTS} ref parameters are needed"
        raise InputError(msg)
    translation = _translation(request)
    read = TopicRead()
    rows, orefs = [], []
    for tref in asked:
        try:
            oref = Ref(tref)
            if not oref.index_node.is_virtual and not hasattr(oref.index_node, "depth"):
                oref = oref.default_child_ref() if oref.has_default_child() else None
        except (InputError, ValueError, AttributeError, KeyError):
            oref = None
        rows.append({"asked": tref, "error": True} if oref is None else {"asked": tref, "ref": Ref(tref).normal()})
        if oref is not None:
            orefs.append((len(rows) - 1, oref))
    chunks = read.ref_chunks([oref for _i, oref in orefs if not oref.index_node.is_virtual])
    plain = iter(chunks)
    pairs = [(oref.normal(), [] if oref.index_node.is_virtual else next(plain)) for _i, oref in orefs]
    for (i, _oref), text in zip(orefs, _texts(read, pairs, translation)):
        rows[i].update(text)
        rows[i]["heRef"] = Ref(rows[i]["asked"]).he_normal()
    return tm_json({"texts": rows})


POOL_MAX = 200


@tm_view
def topic_pool(request, pool):
    """A random sample of `n` (default 10, kept within 1 to 200) topics of a pool, as the topics landing page's cloud shows them: `{"topics":
    [{slug, primaryTitle}]}` in the sample's order. The sample is Django's (`TopicManager.sample_topic_slugs`, as the
    old `/api/topics/pools/<pool>`); the titles are read in one statement instead of a topic built per slug."""
    from django_topics.models import Topic as DjangoTopic
    from django_topics.utils import get_topic_pool_name_for_module

    n = int_param(request, "n", 10, lo=1, hi=POOL_MAX)
    slugs = list(DjangoTopic.objects.sample_topic_slugs("random", get_topic_pool_name_for_module(pool), n))
    found = {t.slug: t for t in TopicRead().topics(slugs=slugs)}
    rows = [{"slug": slug, "primaryTitle": found[slug].primary_title} for slug in slugs if slug in found]
    return tm_json({"topics": rows})


urlpatterns = [
    path("topic/<path:slug>/brief", topic_brief),
    path("topic/<path:slug>", topic_page),
    path("topics/toc", topic_toc),
    path("topics/pool/<str:pool>", topic_pool),
    path("topics", topic_list),
    path("texts", texts),
]
