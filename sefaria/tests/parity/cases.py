"""
The request corpus for the text read-path parity tests, defined as data: (endpoint x ref list x parameter variants).

Every ref below was checked against the local library snapshot when the corpus was built. Refs that do not resolve are
there on purpose, to pin error payloads and status codes (see BAD_REFS).

Left out on purpose:
  * /api/texts/random, /api/texts/random-by-topic, /random -- random by design.
  * /api/texts/parashat_hashavua, /api/calendars/next-read/<parasha> -- depend on today's date and take no date param.
    /api/calendars is covered with a fixed date.
  * /api/search-wrapper* -- needs Elasticsearch. (/api/search-path-filter is kept: it only maps a title to a path.)
  * /api/texts/version-status/ -- computes the word count of every version in the library on each call (over three
    minutes locally); /api/texts/translations/he -- a whole-collection aggregation, and today it 500s on a data
    problem (PartialRefInputError "Psalm CLIV"). Both too slow for this suite; the /fr and no-language forms stay.
  * /api/preview of a large complex node (e.g. "Zohar, Bereshit") -- minutes per call; the book-level previews stay.
  * /api/related/<ref>/websites -- only returns webpages updated in the last 365 days counted from now, so entries age
    out between runs (seen: one dropped between record and compare). Webpages are not text storage either.
  * /api/find-refs -- POST only and asynchronous (Celery).
  * /api/history/*, /api/notes/*, /api/sheets/* -- not text storage, and other suites write to them concurrently.
  * /api/counts/links/<cat1>/<cat2>, /api/links/bare/<book>/<cat> -- served only from the persistent django_cache
    collection (default_on_miss), never computed from text storage; one case each pins that behaviour.
"""

from sefaria.tests.parity.harness import Case

# ---------------------------------------------------------------------------------------------------------------------
# Refs
# ---------------------------------------------------------------------------------------------------------------------

# Broad set used by the texts APIs. Comments say what each one exercises.
TEXT_REFS = [
    "Genesis 1:1",  # Tanakh segment, many versions (~50)
    "Genesis 1",  # section
    "Genesis 1:1-2:3",  # range spanning sections
    "Genesis 1:31-2:3",  # short spanning range
    "Genesis",  # whole book (depth-2 book level)
    "Genesis.2.4",  # URL form
    "Psalms 119",  # very large section (176 verses)
    "Numbers 7",  # large section
    "Berakhot 2a",  # Talmud amud
    "Berakhot 2a:1",  # Talmud line
    "Berakhot 2a:1-2b:3",  # range across amudim
    "Berakhot 64a",  # last daf
    "Rashi on Genesis 1:1",  # commentary section (depth 3), base_text_mapping
    "Rashi on Genesis 1:1:2",  # commentary segment
    "Rashi on Genesis 1:1:2-4",  # commentary segment range
    "Rashi on Berakhot 2a:1",  # Talmud commentary
    "Tosafot on Berakhot 2a:1:1",
    "Ramban on Genesis, Introduction",  # complex schema, named depth-1 node
    "Ramban on Genesis 1:1",  # complex schema, default node
    "Pesach Haggadah, Kadesh",  # complex schema leaf
    "Pesach Haggadah, Magid",  # complex schema non-leaf node
    "Pesach Haggadah, Magid, Ha Lachma Anya",  # nested leaf
    "Siddur Ashkenaz, Weekday, Shacharit, Preparatory Prayers, Modeh Ani",  # deep node path
    "Zohar, Bereshit 1:1",  # Zohar named node
    "Mishneh Torah, Repentance 1",
    "Mishneh Torah, Repentance 1:1",
    "Mishnah Berakhot 1:1",
    "Shulchan Arukh, Orach Chayim 1",
    "Jerusalem Talmud Berakhot 1:1:1",  # depth 3
    "Likutei Moharan 1:1",  # depth 3 section
    "Orot HaKodesh 1",  # depth 4
    "Sefer HaBahir 1",  # depth-1 text, segment
    "Sefer HaBahir",  # depth-1 text, whole book
    "Kabbalat Shabbat",  # Hebrew-only text (no English version), depth 1
    "Genesis, Bereshit",  # alt-struct (parasha) node address
    "Parashat Noach",  # parasha term resolved to a ref
    "Jastrow, אָב I",  # dictionary entry
    "Klein Dictionary, א",  # dictionary entry
    "בראשית א:א",  # Hebrew ref
    "ברכות ב.",  # Hebrew Talmud ref
    "Shemoneh Perakim 1",  # alternate title -> Eight Chapters 1
]

BAD_REFS = [
    "Notabook 1:1",  # unknown book
    "Genesis 99",  # chapter out of range
    "Genesis 1:999",  # segment out of range (parses, but empty)
    "Berakhot 99a",  # daf out of range
    "Genesis 1:x",  # malformed section
    "Genesis 1:1:1:1",  # too deep
    "Zohar 1:1a",  # alt-struct style address that does not parse
    "Jerusalem Talmud Berakhot 2a",  # Venice/Vilna page address that does not parse
    "Jastrow, notaword",  # unknown dictionary headword
]

# A smaller, still diverse subset used where the full list would be slow or redundant.
CORE_REFS = [
    "Genesis 1:1",
    "Genesis 1",
    "Genesis 1:1-2:3",
    "Berakhot 2a",
    "Berakhot 2a:1-2b:3",
    "Rashi on Genesis 1:1",
    "Rashi on Genesis 1:1:2",
    "Ramban on Genesis, Introduction",
    "Pesach Haggadah, Magid",
    "Siddur Ashkenaz, Weekday, Shacharit, Preparatory Prayers, Modeh Ani",
    "Mishneh Torah, Repentance 1:1",
    "Jerusalem Talmud Berakhot 1:1:1",
    "Orot HaKodesh 1",
    "Kabbalat Shabbat",
    "Jastrow, אָב I",
    "בראשית א:א",
]

INDEX_TITLES = [
    "Genesis",
    "Berakhot",
    "Rashi on Genesis",
    "Ramban on Genesis",
    "Pesach Haggadah",
    "Zohar",
    "Mishneh Torah, Repentance",
    "Jerusalem Talmud Berakhot",
    "Shulchan Arukh, Orach Chayim",
    "Kabbalat Shabbat",
    "Jastrow",
    "Sefer HaBahir",
    "Orot HaKodesh",
    "Shemoneh Perakim",  # alternate title
    "בראשית",  # Hebrew title
    "Notabook",  # unknown
]

INDEX_TITLES_CORE = [
    "Genesis",
    "Berakhot",
    "Rashi on Genesis",
    "Pesach Haggadah",
    "Zohar",
    "Jerusalem Talmud Berakhot",
    "Kabbalat Shabbat",
    "Jastrow",
    "בראשית",
    "Notabook",
]

GENESIS_EN = "The Contemporary Torah, Jewish Publication Society, 2006"
GENESIS_HE = "Miqra according to the Masorah"
GENESIS_HE_2 = "Tanach with Ta'amei Hamikra"
GENESIS_FR = "Bible du Rabbinat 1899 [fr]"
BERAKHOT_EN = "William Davidson Edition - English"
BERAKHOT_HE = "William Davidson Edition - Vocalized Aramaic"
RASHI_EN = "Pentateuch with Rashi's commentary by M. Rosenbaum and A.M. Silbermann, 1929-1934"
MT_EN = "The Mishneh Torah by Maimonides. trans. by Moses Hyamson, 1937-1949"


def _cases(family, paths, variants=((),), **kwargs):
    return [Case(family, path, tuple(params), **kwargs) for path in paths for params in variants]


# ---------------------------------------------------------------------------------------------------------------------
# Texts v1: /api/texts/<ref>
# ---------------------------------------------------------------------------------------------------------------------

TEXTS_V1 = (
    _cases("texts_v1", [f"/api/texts/{r}" for r in TEXT_REFS + BAD_REFS])
    # Parameter variants on a diverse subset.
    + _cases(
        "texts_v1",
        [f"/api/texts/{r}" for r in ["Genesis 1", "Berakhot 2a", "Pesach Haggadah, Kadesh"]],
        # No commentary=1 here: on a whole section it inlines every linked text (Genesis 1 -> a 50 MB response,
        # minutes per request). It is covered below on single segments.
        [
            (("context", "0"),),
            (("pad", "0"),),
            (("wrapLinks", "1"),),
            (("stripItags", "1"),),
            (("alts", "0"),),
            (("multiple", "2"),),
            (("multiple", "-2"),),
        ],
    )
    + _cases(
        "texts_v1",
        ["/api/texts/Genesis 1:1"],
        [
            (("ven", GENESIS_EN), ("vhe", GENESIS_HE)),
            (("ven", GENESIS_FR),),
            (("ven", "No Such Version"),),
            (("vhe", GENESIS_HE_2), ("stripItags", "1")),
            (("transLangPref", "fr"),),
            (("fallbackOnDefaultVersion", "1"), ("ven", "No Such Version")),
            (("layer", "no-such-layer"),),
        ],
    )
    + _cases(
        "texts_v1",
        [
            "/api/texts/Genesis 2:5",
            "/api/texts/Berakhot 2a:5",
            "/api/texts/Rashi on Genesis 1:1:2",
            "/api/texts/Pesach Haggadah, Kadesh 1",
            "/api/texts/Mishnah Berakhot 1:1",
        ],
        [(("commentary", "1"), ("context", "0"))],
    )
    + _cases("texts_v1", ["/api/texts/Berakhot 2a"], [(("ven", BERAKHOT_EN), ("vhe", BERAKHOT_HE))])
    + _cases("texts_v1", ["/api/texts/Rashi on Genesis 1"], [(("ven", RASHI_EN),)])
    + _cases("texts_v1", ["/api/texts/Mishneh Torah, Repentance 1"], [(("ven", MT_EN),)])
    + _cases(
        "texts_v1",
        ["/api/texts/Genesis", "/api/texts/Zohar", "/api/texts/Pesach Haggadah"],
        [(("firstAvailableRef", "1"),), (("commentary", "1"), ("pad", "0"))],
    )
    # Old URL form /api/texts/<ref>/<lang>/<version> redirects to the query-string form.
    + _cases("texts_v1", [f"/api/texts/Genesis 1/en/{GENESIS_EN}"], kind="status")
)

# ---------------------------------------------------------------------------------------------------------------------
# Texts v3: /api/v3/texts/<ref>
# ---------------------------------------------------------------------------------------------------------------------

TEXTS_V3 = (
    _cases("texts_v3", [f"/api/v3/texts/{r}" for r in TEXT_REFS + BAD_REFS])
    + _cases(
        "texts_v3", [f"/api/v3/texts/{r}" for r in CORE_REFS], [(("version", "english"),), (("version", "source"),)]
    )
    + _cases(
        "texts_v3",
        [f"/api/v3/texts/{r}" for r in ["Genesis 1", "Berakhot 2a", "Rashi on Genesis 1:1", "Kabbalat Shabbat"]],
        [(("version", "hebrew"),), (("version", "translation"),), (("version", "primary"), ("version", "translation"))],
    )
    + _cases(
        "texts_v3",
        [f"/api/v3/texts/{r}" for r in ["Genesis 1:1", "Berakhot 2a:1", "Rashi on Genesis 1:1:2"]],
        [(("version", "all"),)],
    )
    + _cases(
        "texts_v3",
        ["/api/v3/texts/Genesis 1"],
        [
            (("version", f"english|{GENESIS_EN}"),),
            (("version", f"hebrew|{GENESIS_HE}"), ("version", f"english|{GENESIS_EN}")),
            (("version", "french|all"),),
            (("version", "english|No Such Version"),),
            (("version", "klingon"),),
            (("version", "translation"), ("return_format", "text_only")),
            (("version", "translation"), ("return_format", "wrap_all_entities")),
            (("version", "translation"), ("return_format", "strip_only_footnotes")),
            (("return_format", "no_such_format"),),
            (("version", "translation"), ("fill_in_missing_segments", "1")),
        ],
    )
    + _cases(
        "texts_v3",
        ["/api/v3/texts/Berakhot 2a", "/api/v3/texts/Rashi on Genesis 1", "/api/v3/texts/Kabbalat Shabbat"],
        [
            (("version", "translation"), ("fill_in_missing_segments", "1")),
            (("version", "source"), ("return_format", "text_only")),
            (("version", "source"), ("return_format", "wrap_all_entities")),
        ],
    )
    + _cases(
        "texts_v3",
        ["/api/v3/texts/Berakhot 2a"],
        [(("version", f"english|{BERAKHOT_EN}"),), (("version", f"hebrew|{BERAKHOT_HE}"),)],
    )
)

# ---------------------------------------------------------------------------------------------------------------------
# Index, titles, table of contents, shape, preview, category, terms
# ---------------------------------------------------------------------------------------------------------------------

INDEX = (
    _cases("index", ["/api/index", "/api/index/titles"])
    + _cases("index", ["/api/index"], [(("include_authors", "1"),)])
    + _cases("index", [f"/api/v2/index/{t}" for t in INDEX_TITLES])
    + _cases(
        "index",
        [f"/api/v2/index/{t}" for t in ["Genesis", "Rashi on Genesis", "Pesach Haggadah", "Zohar"]],
        [(("with_content_counts", "1"),), (("with_related_topics", "1"),)],
    )
    + _cases("index", [f"/api/v2/raw/index/{t}" for t in INDEX_TITLES_CORE])
    + _cases("index", [f"/api/index/{t}" for t in ["Genesis", "Berakhot", "Pesach Haggadah", "Notabook"]])
    # Ref-shaped input to the index API.
    + _cases("index", ["/api/v2/index/Genesis 1", "/api/v2/index/Genesis_1"])
)

SHAPE = (
    _cases("shape", [f"/api/shape/{t}" for t in INDEX_TITLES_CORE])
    + _cases("shape", [f"/api/shape/{t}" for t in ["Pesach Haggadah, Magid", "Mishneh Torah", "Tanakh/Torah"]])
    + _cases("shape", ["/api/shape/Torah", "/api/shape/Mishnah"], [(), (("dependents", "1"),)])
)

PREVIEW = _cases("preview", [f"/api/preview/{t}" for t in INDEX_TITLES_CORE + ["Pesach Haggadah, Magid"]])

CATEGORY = _cases(
    "category",
    [
        "/api/category/Tanakh",
        "/api/category/Tanakh/Torah",
        "/api/category/Talmud/Bavli/Seder Zeraim",
        "/api/category/Tanakh/Torah/Genesis",
        "/api/category/Liturgy",
        "/api/category/No Such Category",
        "/api/category",
    ],
)

TERMS = _cases(
    "terms",
    [
        "/api/terms/Torah",
        "/api/terms/Bereshit",
        "/api/terms/Rashi",
        "/api/terms/Berakhot",
        "/api/terms/בראשית",
        "/api/terms/No Such Term",
    ],
)

# ---------------------------------------------------------------------------------------------------------------------
# Versions, version status, counts, downloads
# ---------------------------------------------------------------------------------------------------------------------

VERSIONS = (
    _cases(
        "versions",
        [
            f"/api/texts/versions/{r}"
            for r in [
                "Genesis",
                "Genesis 1:1",
                "Berakhot 2a",
                "Rashi on Genesis 1:1",
                "Pesach Haggadah, Magid",
                "Zohar",
                "Kabbalat Shabbat",
                "Jastrow, אָב I",
                "בראשית",
                "Notabook",
            ]
        ],
    )
    + _cases(
        "versions",
        ["/api/texts/translations", "/api/texts/translations/fr"],
        # Unordered: translations without a language is db.texts.distinct("actualLanguage"), whose order is Mongo's.
        unordered=("",),
    )
    # Served only from the persistent cache (default_on_miss): pins today's behaviour, not text storage.
    + _cases("versions", ["/api/texts/version-status/tree/", "/api/texts/version-status/tree/en"])
)

COUNTS = (
    _cases(
        "counts",
        [
            f"/api/counts/{t}"
            for t in [
                "Genesis",
                "Berakhot",
                "Rashi on Genesis",
                "Pesach Haggadah",
                "Zohar",
                "Kabbalat Shabbat",
                "Notabook",
            ]
        ],
    )
    + _cases(
        "counts",
        [
            f"/api/counts/words/Genesis/{GENESIS_EN}/en",
            f"/api/counts/words/Genesis/{GENESIS_HE}/he",
            f"/api/counts/words/Berakhot/{BERAKHOT_HE}/he",
            "/api/counts/words/Genesis/No Such Version/en",
        ],
    )
    + _cases("counts", ["/api/counts/links/Tanakh/Bavli", "/api/links/bare/Genesis/Commentary"])
)

DOWNLOADS = _cases(
    "downloads",
    [
        f"/download/version/Genesis - en - {GENESIS_EN}.json",
        f"/download/version/Genesis - he - {GENESIS_HE}.csv",
        f"/download/version/Genesis - en - {GENESIS_EN}.txt",
        f"/download/version/Genesis - en - {GENESIS_EN}.plain.txt",
        "/download/version/Pesach Haggadah - he - merged.json",
        "/download/version/Pesach Haggadah - en - merged.csv",
        "/download/version/Kabbalat Shabbat - he - merged.txt",
        "/download/version/Genesis - en - No Such Version.json",
    ],
    kind="text",
)

# ---------------------------------------------------------------------------------------------------------------------
# Links and related content
# ---------------------------------------------------------------------------------------------------------------------

LINK_REFS = [
    "Genesis 1:1",
    "Genesis 1",
    "Genesis 1:1-2:3",
    "Berakhot 2a",
    "Berakhot 2a:1-2b:3",
    "Rashi on Genesis 1:1:2",
    "Ramban on Genesis, Introduction",
    "Pesach Haggadah, Kadesh",
    "Mishneh Torah, Repentance 1:1",
    "Kabbalat Shabbat 1",
    "בראשית א:א",
    "Notabook 1:1",
    "Genesis 99",
]

LINK_TEXT_REFS = [
    "Genesis 2:5",
    "Berakhot 2a:5",
    "Rashi on Genesis 1:1:2",
    "Pesach Haggadah, Kadesh 1",
    "Kabbalat Shabbat 1",
    "Notabook 1:1",
]

LINKS = (
    _cases("links", [f"/api/links/{r}" for r in LINK_REFS], [(("with_text", "0"),)])
    # with_text=1 inlines every linked text; kept to segments with few links (Genesis 1:1 alone has thousands).
    + _cases("links", [f"/api/links/{r}" for r in LINK_TEXT_REFS], [(("with_text", "1"),)])
    + _cases(
        "links",
        ["/api/links/Genesis 1:1"],
        [
            (("with_text", "0"), ("with_sheet_links", "1")),
            (("with_text", "0"), ("category", "Commentary")),
            (("with_text", "0"), ("categories", "Talmud|Midrash")),
        ],
    )
    # Not Genesis 1: other suites attach throwaway links to Genesis 1:1, which change its per-category counts.
    + _cases("links", [f"/api/link-summary/{r}" for r in ["Exodus 20", "Berakhot 2a", "Rashi on Genesis 1:1"]])
)

# Unordered: a manuscript page's anchorRefExpanded is built by iterating a set of segment refs
# (Ref.get_all_anchor_refs), so its order changes with PYTHONHASHSEED from one process to the next.
MANUSCRIPT_ANCHORS = "*.anchorRefExpanded"
MANUSCRIPT_ANCHORS_RELATED = "manuscripts.*.anchorRefExpanded"

RELATED = _cases(
    "related",
    [
        f"/api/related/{r}"
        for r in [
            "Genesis 1:1",
            "Genesis 1",
            "Berakhot 2a",
            "Mishnah Berakhot 1:1",
            "Rashi on Genesis 1:1:2",
            "Pesach Haggadah, Kadesh",
            "Kabbalat Shabbat 1",
            "Numbers 7",
        ]
    ],
    unordered=(MANUSCRIPT_ANCHORS_RELATED,),
    # Not compared: source sheets are user content, not text storage, and other suites create and publish sheets in the
    # same database while this one runs (seen: sheet 1102 appearing under Genesis 1:1 between two compare runs).
    ignore=("sheets",),
)

REF_TOPIC_LINKS = _cases(
    "ref_topic_links",
    [f"/api/ref-topic-links/{r}" for r in ["Genesis 1:1", "Genesis 1", "Berakhot 2a", "Pesach Haggadah, Kadesh"]],
)

MANUSCRIPTS_PASSAGES = _cases(
    "manuscripts_passages",
    [
        "/api/manuscripts/Mishnah Berakhot 1:1",
        "/api/manuscripts/Mishnah Berakhot 2",
        "/api/manuscripts/Genesis 1:1",
        "/api/manuscripts/Notabook 1",
    ],
    unordered=(MANUSCRIPT_ANCHORS,),
) + _cases(
    "manuscripts_passages",
    [
        "/api/passages/Bava Batra 2a:1",
        "/api/passages/Bava Batra 2a:1|Bava Batra 2b:8|Genesis 1:1",
        "/api/passages/Notabook 1",
    ],
)

BULKTEXT = _cases(
    "bulktext",
    [
        "/api/bulktext/Genesis 1:1",
        "/api/bulktext/Genesis 1:1|Berakhot 2a:1|Rashi on Genesis 1:1:2",
        "/api/bulktext/Genesis 1:1-3|Pesach Haggadah, Kadesh|Kabbalat Shabbat 1",
        "/api/bulktext/Genesis 1:1|Notabook 1:1",
    ],
    [(), (("useTextFamily", "1"),), (("asSizedString", "1"), ("minChar", "10"), ("maxChar", "100"))],
) + _cases(
    "bulktext",
    ["/api/bulktext/Genesis 1:1|Berakhot 2a:1"],
    [(("ven", GENESIS_EN), ("vhe", GENESIS_HE)), (("transLangPref", "fr"),)],
)

# ---------------------------------------------------------------------------------------------------------------------
# Names, refs, dictionary, linker helpers
# ---------------------------------------------------------------------------------------------------------------------

NAME = _cases(
    "name",
    [
        "/api/name/Genesis",
        "/api/name/Genesis 1:1",
        "/api/name/Gen",
        "/api/name/Rashi on Gen",
        "/api/name/Berakhot 2a",
        "/api/name/בראשית",
        "/api/name/Pesach Haggadah, Magid",
        "/api/name/Notabook",
    ],
) + _cases("name", ["/api/name/Gen"], [(("limit", "3"),), (("type", "ref"),), (("exact_continuations", "1"),)])

REF_API = _cases("ref", [f"/api/ref/{r}" for r in CORE_REFS + BAD_REFS[:5]])

DICTIONARY = _cases(
    "dictionary",
    [
        "/api/words/אב",
        "/api/words/אָב",
        "/api/words/בית",
        "/api/words/notaword",
        "/api/words/completion/אב",
        "/api/words/completion/אב/Jastrow Dictionary",
    ],
) + _cases(
    "dictionary",
    ["/api/words/בראשית ברא"],
    [(("lookup_ref", "Genesis 1:1"),), (("never_split", "1"),), (("always_split", "1"),)],
)

LINKER_HELPERS = (
    _cases("linker_helpers", ["/api/regexs/Genesis|Berakhot|Rashi on Genesis|בראשית"])
    + _cases("linker_helpers", ["/api/regexs/Genesis"], [(("parentheses", "1"),)])
    + _cases("linker_helpers", ["/api/linker-data/Genesis|Berakhot"], [(("url", "https://example.com/page"),)])
    + _cases(
        "linker_helpers",
        ["/api/search-path-filter/Genesis", "/api/search-path-filter/Rashi on Genesis", "/api/search-path-filter/X"],
    )
    + _cases("linker_helpers", ["/api/opensearch-suggestions"], [(("q", "Gen"),), (("q", "בראש"),)])
)

CALENDARS = _cases(
    "calendars",
    ["/api/calendars"],
    [
        (("year", "2024"), ("month", "1"), ("day", "6"), ("diaspora", "1")),
        (("year", "2024"), ("month", "1"), ("day", "6"), ("diaspora", "0")),
        (("year", "2025"), ("month", "4"), ("day", "12"), ("diaspora", "1")),
    ],
)

# ---------------------------------------------------------------------------------------------------------------------
# HTML reader: status code (and redirect target) only
# ---------------------------------------------------------------------------------------------------------------------

READER_HTML = _cases(
    "reader_html",
    [
        "/Genesis.1",
        "/Genesis 1:1",
        "/Berakhot.2a",
        "/Pesach_Haggadah,_Magid",
        "/Genesis",
        "/Notabook.1",
        "/Genesis.99",
    ],
    kind="status",
)

# ---------------------------------------------------------------------------------------------------------------------
# Topics and lexicon entries
# ---------------------------------------------------------------------------------------------------------------------

# Slugs checked against the local dump (Nov 2026). Comments say what each one exercises.
TOPIC_SLUGS = [
    "moses",  # PersonTopic with a description, ~800 source links and ~200 intra-topic links
    "rashi",  # AuthorTopic: `indexes` (aggregated author works), few source links
    "shabbat",  # plain topic, ~800 source links, alt_ids with an old slug
    "passover",  # plain topic with properties (NLI links) and a description
    "independent-continuant",  # ontology topic with alt_ids (bfo), no description
    "pesach",  # no description published, no links at all
    "no-such-topic",  # unknown slug: get_topic returns {}
]

# The exact parameter set the Mobile app sends.
TOPIC_MOBILE_PARAMS = (
    ("with_links", "1"),
    ("annotate_links", "1"),
    ("with_refs", "1"),
    ("group_related", "1"),
    ("with_indexes", "1"),
)

# The intra-topic links inside each group of `links` come from an unsorted Mongo query (natural order), so their order
# is not defined by the implementation. Sorting by canonical JSON keeps the comparison on content.
TOPIC_LINK_LISTS = ("links.*.links",)

# The grouped source links (`refs`) merge links in an order that depends on the per-process hash seed, so they are
# compared in the canonical form of harness.canonical_topic_refs (what is kept and what is masked is documented there).
TOPIC_CANONICALIZE = ("topic_refs",)

TOPICS_API = (
    _cases("topics", [f"/api/topics/{s}" for s in TOPIC_SLUGS])
    + _cases(
        "topics",
        [f"/api/topics/{s}" for s in TOPIC_SLUGS],
        [
            (TOPIC_MOBILE_PARAMS),
        ],
        unordered=TOPIC_LINK_LISTS,
        canonicalize=TOPIC_CANONICALIZE,
    )
    # Parameter variants. The whole-topic responses of the big topics are several MB each, so only the light and the
    # filtered forms are repeated for them.
    + _cases(
        "topics",
        [f"/api/topics/{s}" for s in ["moses", "rashi", "shabbat", "passover"]],
        [
            (("with_html", "1"),),
            (("with_links", "1"),),
            (("with_refs", "1"), ("ref_link_type_filters", "about")),
            (("with_links", "1"), ("annotate_links", "1"), ("group_related", "1")),
            (("with_indexes", "1"), ("annotate_time_period", "1")),
        ],
        unordered=TOPIC_LINK_LISTS,
        canonicalize=TOPIC_CANONICALIZE,
    )
    + _cases(
        "topics",
        [f"/api/topics/{s}" for s in ["rashi", "passover"]],
        [(("with_refs", "1"),), (TOPIC_MOBILE_PARAMS + (("with_html", "1"), ("annotate_time_period", "1")))],
        unordered=TOPIC_LINK_LISTS,
        canonicalize=TOPIC_CANONICALIZE,
    )
    + _cases(
        "topics_v2",
        [f"/api/v2/topics/{s}" for s in TOPIC_SLUGS],
        [(), TOPIC_MOBILE_PARAMS],
        unordered=TOPIC_LINK_LISTS,
        canonicalize=TOPIC_CANONICALIZE,
    )
    + _cases(
        "topics_list",
        ["/api/topics"],
        [(("limit", "25"),), (("limit", "25"), ("minify", "0")), (("limit", "0"),)],
    )
    + _cases(
        "topics_graph",
        ["/api/topics-graph/shabbat", "/api/topics-graph/moses"],
        [(), (("link-type", "displays-above"),)],
    )
    + _cases(
        "recommend_topics",
        [
            "/api/recommend/topics",
            "/api/recommend/topics/Genesis 1:1",
            "/api/recommend/topics/Genesis 1:1+Exodus 20:2",
            "/api/recommend/topics/Berakhot 2a:1",
            "/api/recommend/topics/Genesis 1",
            "/api/recommend/topics/Notabook 1:1",
        ],
    )
)

LEXICON_ENTRY = _cases(
    "lexicon_entry",
    [
        "/api/lexicon-entry/Jastrow Dictionary/א",
        "/api/lexicon-entry/Klein Dictionary/א",
        "/api/lexicon-entry/BDB Dictionary/א",
        "/api/lexicon-entry/Halachic Terminology/עם הארץ",  # lookup-only lexicon with no Index of its own
        "/api/lexicon-entry/BDB Augmented Strong/בַּד",  # three entries share this headword: 409
        "/api/lexicon-entry/Jastrow Dictionary/notaword",  # 404
        "/api/lexicon-entry/No Such Lexicon/א",  # 404
    ],
)

CASES = (
    TEXTS_V1
    + TEXTS_V3
    + INDEX
    + SHAPE
    + PREVIEW
    + CATEGORY
    + TERMS
    + VERSIONS
    + COUNTS
    + DOWNLOADS
    + LINKS
    + RELATED
    + REF_TOPIC_LINKS
    + MANUSCRIPTS_PASSAGES
    + BULKTEXT
    + NAME
    + REF_API
    + DICTIONARY
    + LINKER_HELPERS
    + CALENDARS
    + READER_HTML
    + TOPICS_API
    + LEXICON_ENTRY
)

_ids = [case.id for case in CASES]
assert len(_ids) == len(set(_ids)), "Duplicate parity case ids"
