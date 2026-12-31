"""`/api/tm/topic`, `/api/tm/topics`, `/api/tm/texts` against the old endpoints on Postgres, in the same process.

    SEFARIA_TEXT_BACKEND=postgres python -m pytest text_model/api/tests/topics_api_test.py -q -p no:cacheprovider

The truth of a topic page is what reader-next reads of `/api/v2/topics/<slug>` (asked with its parameters), of the
topics table of contents (`/api/topics-toc`) and of `/api/bulktext` for the sources' text; of a popup, the same topic
endpoint asked the old sidebar's way. Under pytest Django's pool tables are the test database's (empty), so the A-Z
list is compared with pools given in memory for the duration of one test; the local pool tables (filled by
scripts/migrations/migrate_good_to_promote_to_topic_pools.py) are compared live (tm-topics.tm-live.test.ts). (`Topic.get_pools` of the old classes is
replaced by a fixed map for the whole run, sefaria/conftest.py, so the old answers' `pools` are that map's.)
"""

import pytest

OLD_PAGE = {
    "annotate_time_period": 1,
    "with_html": 1,
    "with_links": 1,
    "annotate_links": 1,
    "with_refs": 1,
    "group_related": 1,
    "with_indexes": 1,
}
OLD_ENTITY = {
    "annotate_time_period": 1,
    "with_html": 0,
    "with_links": 0,
    "annotate_links": 0,
    "with_refs": 0,
    "group_related": 0,
    "with_indexes": 0,
}
BULK = {"asSizedString": "true", "minChar": 500, "maxChar": 600}

# people, an author directly under Authors (only its Top Citations), a parasha (its ref), a category, an ambiguous
# name, topics with a portal, with links kept as written (no text at their address), with sources on whole sections
# and nodes, with a dictionary entry among the sources, without sources, with a Hebrew slug, and the largest ones
SLUGS = [
    "moses",
    "shabbat",
    "torah-portions",
    "rashi",
    "rambam",
    "parashat-bereshit",
    "rav-adda-(ambiguous)",
    "jonathan-sacks",
    "torah",
    "prayer",
    "actuality",
    "laws-of-judges-and-courts",
    "laws-of-mourning",
    "adam-and-eve",
    "seven-species",
    "halakhic-principles",
    "desire-(חשק-אבה)",
    "level",
    "abraham",
    "jewish-calendar2",
]
TEXT_SLUGS = ["moses", "shabbat", "rashi", "parashat-bereshit", "laws-of-judges-and-courts", "adam-and-eve", "torah"]
LEARN_MORE = ("enWikiLink", "heWikiLink", "jeLink", "enNliLink", "heNliLink")

REFS = [
    "Genesis 1:1",
    "Genesis 1",
    "Genesis 1:1-3",
    "Genesis 1:30-2:3",
    "Exodus 20:8-10",
    "Psalms 119",
    "Berakhot 2a",
    "Berakhot 2a:1",
    "Berakhot 2a:5-2b:3",
    "Shabbat 31a:6",
    "Mishnah Berakhot 1:1",
    "Pirkei Avot 1:1",
    "Rashi on Genesis 1:1:1",
    "Rashi on Genesis 1:1",
    "Ramban on Exodus 6:2",
    "Shulchan Arukh, Orach Chayim 1:1",
    "Mishneh Torah, Foundations of the Torah 1:1-3",
    "Pesach Haggadah, Kadesh 2",
    "Pesach Haggadah, Magid, The Ten Plagues 18",
    "Zohar, Bereshit 1:1",
    "Zohar, Shemot 51:376",
    "Bereshit Rabbah 1:1",
    "Sefer HaChinukh 1:1-2",
    "Jastrow, אַבָּא I",
    "Siddur Ashkenaz, Weekday, Shacharit, Amidah, Patriarchs 1",
    "Rashi on Genesis 1:3",  # an address without text
    "Genesis 60",  # no such chapter
    "Not A Book 3:4",
]


@pytest.fixture(scope="module")
def toc(api):
    status, tree = api.get("/api/topics-toc")
    assert status == 200
    paths, nodes = {}, {}

    def walk(node, above):
        paths[node["slug"]] = above
        nodes.setdefault(node["slug"], node)
        here = [*above, {"slug": node["slug"], "en": node["primaryTitle"]["en"], "he": node["primaryTitle"]["he"]}]
        for child in node.get("children") or []:
            walk(child, here)

    for node in tree:
        walk(node, [])
    return {"tree": tree, "paths": paths, "nodes": nodes}


def _old_page(api, slug, lang, toc):
    """The old answer as reader-next asks it: the link types by the topic's category, the order by the interface
    language (a cookie)."""
    above = toc["paths"].get(slug) or []
    filters = "popular-writing-of" if above and above[-1]["slug"] == "authors" else "about|popular-writing-of"
    api.client.cookies["interfaceLang"] = "hebrew" if lang == "he" else "english"
    try:
        status, old = api.get(f"/api/v2/topics/{slug}", ref_link_type_filters=filters, **OLD_PAGE)
    finally:
        del api.client.cookies["interfaceLang"]
    assert status == 200
    return old


def _order(o):
    """reader-next `normalizeOrder` of an old row's `order`, in the new answer's keys."""
    if o is None:
        return None
    primacy = o.get("curatedPrimacy") or {}
    out = {
        "availableLangs": o.get("availableLangs") or [],
        "numDatasource": o.get("numDatasource") or 1,
        "tfidf": o.get("tfidf") or 0,
        "pr": o.get("pr") or 0,
        "curatedPrimacy": {"en": primacy.get("en") or 0, "he": primacy.get("he") or 0},
    }
    if "comp_date" in o:
        out["compDate"] = o["comp_date"]
    if "order_id" in o:
        out["orderId"] = o["order_id"]
    return out


def _description(d):
    """reader-next `trimDescription` of an old row's description, in the new answer's keys."""
    out = {}
    for old, new in (
        ("title", "title"),
        ("prompt", "prompt"),
        ("ai_title", "aiTitle"),
        ("review_state", "reviewState"),
    ):
        if d.get(old):
            out[new] = d[old]
    if d.get("published") is not None:
        out["published"] = d["published"]
    if d.get("ai_context"):
        out["hasAiContext"] = True
    return out


@pytest.mark.parametrize("lang", ["en", "he"])
@pytest.mark.parametrize("slug", SLUGS)
def test_topic_page(api, toc, slug, lang):
    from sefaria.model import Ref, library

    status, new = api.get(f"/api/tm/topic/{slug}", lang=lang)
    assert status == 200, new
    old = _old_page(api, slug, lang, toc)

    assert new["slug"] == old["slug"]
    assert new["primaryTitle"] == old["primaryTitle"]
    assert new.get("description") == old.get("description")
    assert new.get("timePeriod") == old.get("timePeriod")
    image = old.get("image")
    assert new.get("image") == (image and {"uri": image["image_uri"], "caption": image["image_caption"]})
    assert new.get("ref") == old.get("ref")
    assert new.get("parasha") == old.get("parasha")
    assert new.get("portalSlug") == old.get("portal_slug")
    properties = old.get("properties") or {}
    assert new["learnMore"] == {k: properties[k]["value"] for k in LEARN_MORE if (properties.get(k) or {}).get("value")}
    assert new["pools"] == old["pools"]
    # reader-next's rule for a topic outside the A-Z list (`Topic.get_pools` is the fixed map here)
    described = bool((old.get("description") or {}).get("en") or (old.get("description") or {}).get("he"))
    shown = old.get("shouldDisplay") is not False and (
        (old.get("numSources") or 0) >= 3 or described or old.get("data_source") == "sefaria"
    )
    assert new["noindex"] == (not shown)

    above = toc["paths"].get(slug) or []
    assert new["categories"] == above
    siblings = toc["nodes"][above[-1]["slug"]].get("children") if above else toc["tree"]
    assert new["siblings"] == [
        {"slug": n["slug"], "en": n["primaryTitle"]["en"], "he": n["primaryTitle"]["he"]} for n in siblings[:20]
    ]

    # the link types the side column shows, their links in the old order
    shown_groups = {k: g for k, g in (old.get("links") or {}).items() if g.get("shouldDisplay")}
    assert [g["slug"] for g in new["linkGroups"]] == list(shown_groups)
    for group in new["linkGroups"]:
        was = shown_groups[group["slug"]]
        assert group["title"] == was["title"]
        assert group.get("pluralTitle") == was.get("pluralTitle")
        assert [link["topic"] for link in group["links"]] == [link["topic"] for link in was["links"]]
        for link, old_link in zip(group["links"], was["links"]):
            assert link["title"] == old_link["title"]
            assert link.get("tfidf") == old_link["order"].get("tfidf")
            assert link["shouldDisplay"] == old_link["shouldDisplay"]
            assert link["pools"] == old_link["pools"]

    # the sources: the same refs in the same order, with the same ranking and curation
    old_groups = {k: [r for r in g["refs"] if not r["is_sheet"]] for k, g in (old.get("refs") or {}).items()}
    old_groups = {k: rows for k, rows in old_groups.items() if rows}
    assert [g["linkType"] for g in new["sourceGroups"]] == list(old_groups)
    for group in new["sourceGroups"]:
        rows = old_groups[group["linkType"]]
        assert len(group["sources"]) == len(rows)
        unsure = 0
        for source, row in zip(group["sources"], rows):
            if source["ref"] != row["ref"]:
                # a source overlapping several sources before it: which ref of the merged ones is shown depends, in
                # the old code, on the order it walks a set of segment-ref strings (`iterate_and_merge`), i.e. on the
                # process's string hash seed (`abraham`, PYTHONHASHSEED=1); the new read walks chunk ids. The group
                # is the same: the two refs overlap
                assert Ref(source["ref"]).overlaps(Ref(row["ref"])), (source["ref"], row["ref"])
                unsure += 1
                continue
            assert source.get("order") == _order(row.get("order")), source["ref"]
            was = {k: _description(d) for k, d in (row.get("descriptions") or {}).items() if k in ("en", "he")}
            assert (source.get("descriptions") or {}) == was, source["ref"]
            assert "text" not in source
            index = Ref(source["ref"]).index
            book = new["books"][source["book"]]
            assert book["title"] == index.title
            assert book["categories"] == index.categories
            assert book.get("primaryCategory") == index.get_primary_category()
        assert unsure <= 3
    for book in new["books"]:
        term = library.get_term(book["primaryCategory"]) if book.get("primaryCategory") else None
        assert book.get("heCategory") == (term.get_primary_title("he") if term else None)

    assert new["works"] == [
        {"url": w["url"], "title": w["title"], "description": w["description"]} for w in old.get("indexes") or []
    ]


def _bulk(api, refs, **params):
    status, old = api.get("/api/bulktext/" + "|".join(refs), **BULK, **params)
    assert status == 200
    return old


@pytest.mark.parametrize("slug", TEXT_SLUGS)
def test_topic_page_texts(api, slug):
    """`text=70`: the first 70 sources of each list carry the text `/api/bulktext` gives of them, and the answer is
    otherwise the one without text."""
    status, new = api.get(f"/api/tm/topic/{slug}", text=70)
    assert status == 200
    _status, bare = api.get(f"/api/tm/topic/{slug}")
    for group in new["sourceGroups"]:
        for source in group["sources"]:
            source.pop("_text", None)
    with_text = [s for g in new["sourceGroups"] for s in g["sources"] if "text" in s]
    assert with_text
    for group in new["sourceGroups"]:
        sources = group["sources"]
        if group["linkType"] == "about":
            # the Sources list: the notable ones (a published title or prompt in the interface language) first
            def notable(s):
                d = (s.get("descriptions") or {}).get("en") or {}
                return bool(d.get("title") or d.get("prompt")) and d.get("published") is not False

            sources = [s for s in sources if notable(s)] + [s for s in sources if not notable(s)]
        assert all("text" in s for s in sources[:70])
        assert not any("text" in s for s in sources[70:])
    refs = [s["ref"] for s in with_text]
    old = {}
    for i in range(0, len(refs), 35):
        old.update(_bulk(api, refs[i : i + 35]))
    for source in with_text:
        was = old[source["ref"]]
        assert source["text"] == {"heRef": was["heRef"], "he": was["he"], "en": was["en"]}, source["ref"]
    for group in new["sourceGroups"]:
        for source in group["sources"]:
            source.pop("text", None)
    assert new == bare


@pytest.mark.parametrize("translation", [None, "en", "fr", "de", "he"])
def test_texts(api, translation):
    """`/api/tm/texts` against `/api/bulktext` for every book type and the edge cases, in the default translation
    and with a reader's translation language."""
    params = {"translation": translation} if translation else {}
    old_params = {"transLangPref": translation} if translation else {}
    status, new = api.get("/api/tm/texts", ref=REFS, **params)
    assert status == 200, new
    old = _bulk(api, REFS, **old_params)
    assert [t["asked"] for t in new["texts"]] == REFS
    for text in new["texts"]:
        was = old[text["asked"]]
        if was.get("error"):
            assert text == {"asked": text["asked"], "error": True}
        else:
            expected = {k: was[k] for k in ("ref", "heRef", "he", "en")}
            assert {k: v for k, v in text.items() if k != "asked"} == expected, text["asked"]


def test_texts_of_a_topic_in_a_translation_language(api):
    status, new = api.get("/api/tm/topic/parashat-bereshit", text=70, translation="fr")
    assert status == 200
    with_text = [s for g in new["sourceGroups"] for s in g["sources"] if "text" in s]
    old = _bulk(api, [s["ref"] for s in with_text], transLangPref="fr")
    for source in with_text:
        was = old[source["ref"]]
        assert source["text"] == {"heRef": was["heRef"], "he": was["he"], "en": was["en"]}, source["ref"]
    assert any(s["text"]["en"] for s in with_text) and not all(s["text"]["en"] for s in with_text)


@pytest.mark.parametrize("slug", [*SLUGS, "cahana-(ambiguous)", "כהנא-(ambiguous)", "rabbi-eliezer-b-hyrcanus"])
def test_topic_brief(api, slug):
    """The popup's topic: the four fields reader-next reads of the old answer, and of each possibility."""
    status, new = api.get(f"/api/tm/topic/{slug}/brief")
    assert status == 200, new
    status, old = api.get(f"/api/v2/topics/{slug}", **OLD_ENTITY)
    assert status == 200

    def read(topic):
        return {k: topic[k] for k in ("slug", "primaryTitle", "description", "timePeriod") if k in topic}

    assert {k: v for k, v in new.items() if k != "possibilities"} == read(old)
    assert ("possibilities" in new) == ("possibilities" in old)
    assert new.get("possibilities", []) == [read(p) for p in old.get("possibilities", [])]


def test_ambiguous_topics_are_covered(api):
    _status, new = api.get("/api/tm/topic/rav-adda-(ambiguous)/brief")
    assert len(new["possibilities"]) >= 2


def test_topic_toc(api, toc):
    status, new = api.get("/api/tm/topics/toc")
    assert status == 200
    keys = ("slug", "primaryTitle", "shouldDisplay", "displayOrder", "pools", "description", "categoryDescription")

    def read(node):
        out = {k: node[k] for k in keys if k in node}
        if "children" in node:
            out["children"] = [read(child) for child in node["children"]]
        return out

    assert new["toc"] == [read(node) for node in toc["tree"]]
    assert len(new["toc"]) > 5


def test_topic_list(api, monkeypatch):
    """The A-Z list against `get_all_topics` as `/api/topics?limit=0` runs it (uncached), with every second topic
    put in the library's pool in memory: the same topics in the same order, with the fields reader-next reads."""
    from django_topics.models import Topic as DjangoTopic
    from sefaria.helper.topic import _iter_topics_by_total_sources
    from text_model.repository import library_docs

    slugs = [s for (s,) in library_docs.Reader().fetch("SELECT slug FROM django_topics_topic ORDER BY topic_id")]
    pools = {slug: (["library", "general_en"] if i % 2 else ["sheets"]) for i, slug in enumerate(slugs)}
    monkeypatch.setattr(DjangoTopic.objects, "slug_to_pools", pools)
    monkeypatch.setattr(
        DjangoTopic.objects, "get_topic_slugs_by_pool", lambda pool: [s for s, names in pools.items() if pool in names]
    )

    query = {"shouldDisplay": {"$ne": False}, "$or": [{"numSources": {"$gt": 0}}, {"numSourceSheets": {"$gt": 0}}]}
    expected = [
        t
        for t in _iter_topics_by_total_sources(query)
        # `get_all_topics`'s filter; `Topic.get_pools` is the pools of Django's manager, read here directly because
        # sefaria/conftest.py replaces it with a fixed map for the whole test run
        if "library" in pools.get(t.slug, []) and t.should_display(min_sources=3, textual_only=True)
    ]
    status, new = api.get("/api/tm/topics")
    assert status == 200
    assert new["columns"] == ["slug", "en", "he", "titlesEn", "titlesHe", "description"]
    assert len(expected) > 1000
    assert [row[0] for row in new["topics"]] == [t.slug for t in expected]
    for row, topic in zip(new["topics"], expected):
        slug, en, he, titles_en, titles_he, description = row
        old = topic.contents(minify=True, with_html=True)
        assert {"en": en, "he": he} == old["primaryTitle"], slug
        assert old["shouldDisplay"] is True
        assert titles_en == [t["text"] for t in topic.titles if t["lang"] == "en"], slug
        assert titles_he == [t["text"] for t in topic.titles if t["lang"] == "he"], slug
        assert (description or {}) == {k: v for k, v in (old.get("description") or {}).items() if v}, slug


def test_topic_pool(api, monkeypatch):
    """The landing page's cloud against `/api/topics/pools/<pool>`, with the random sample fixed (the local pool
    sample is random): the same topics in the sample's order, with the titles the cloud reads."""
    from django_topics.models import Topic as DjangoTopic

    sample = ["moses", "shabbat", "torah-portions", "rav-adda-(ambiguous)", "abraham", "prayer"]
    asked = []

    def sample_topic_slugs(order, pool=None, limit=10):
        asked.append((order, pool, limit))
        return sample[:limit]

    monkeypatch.setattr(DjangoTopic.objects, "sample_topic_slugs", sample_topic_slugs)
    status, new = api.get("/api/tm/topics/pool/general_en", n=5)
    assert status == 200
    status, old = api.get("/api/topics/pools/general_en", n=5)
    assert status == 200
    assert asked == [("random", "general_en", 5)] * 2
    assert new["topics"] == [{"slug": t["slug"], "primaryTitle": t["primaryTitle"]} for t in old]
    assert len(new["topics"]) == 5
    status, body = api.get("/api/tm/topics/pool/general_en", n="many")
    assert (status, body["code"]) == (400, "bad_request")


def test_topic_list_without_pools_is_empty(api):
    """As the old list under pytest: no topic is in the library's pool of the test database."""
    status, new = api.get("/api/tm/topics")
    _status, old = api.get("/api/topics", limit=0)
    assert status == 200
    assert [row[0] for row in new["topics"]] == [t["slug"] for t in old]


def test_errors(api):
    for path in ("/api/tm/topic/no-such-topic-at-all", "/api/tm/topic/no-such-topic-at-all/brief"):
        status, body = api.get(path)
        assert status == 404
        assert body["code"] == "not_found" and "no-such-topic-at-all" in body["error"]
    status, body = api.get("/api/tm/topic/moses", lang="fr")
    assert (status, body["code"]) == (400, "bad_request")
    status, body = api.get("/api/tm/topic/moses", text="many")
    assert (status, body["code"]) == (400, "bad_request")
    status, body = api.get("/api/tm/texts")
    assert (status, body["code"]) == (400, "bad_request")
    status, body = api.get("/api/tm/texts", ref=["Genesis 1:1"] * 101)
    assert (status, body["code"]) == (400, "bad_request")
    assert api.client.post("/api/tm/topic/moses").status_code == 405
