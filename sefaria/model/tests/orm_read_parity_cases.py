"""
Data for the ORM read-path parity suite (orm_read_parity_test.py): explicit subject lists and the case
callables run against them. Not collected by pytest on its own.

Every case is ``name -> (callable(subject) -> canonical value, subjects)``. Callables only READ: the harness
runs them inside ``parity_harness.read_only()``, which turns any Mongo write into a pinned
``$write_blocked`` result instead of letting it through.

Subjects were checked against the full library snapshot (Nov 2026); a subject that stops resolving does
not break the suite, it just pins the resulting exception.

Ordering notes (what is compared as an ordered list vs a sorted multiset):
* VersionSet's default sort is ``(priority desc, _id asc)`` -- the ``_id`` tie-break is insertion order,
  and it decides merge priority and default-version choice, so version lists stay ORDERED: a new backend
  must reproduce insertion order for equal priorities.
* LinkSet, ``IndexSet.distinct`` and other unsorted Mongo queries return natural (undefined) order: those
  are compared as multisets (``multiset``).
* Lists built from schema / alt-struct dict iteration keep Mongo's stored key order (e.g. alt struct order).
  PostgreSQL JSONB does not preserve key order, so those lists are kept ORDERED on purpose.
"""

import json
from functools import cache, lru_cache

from sefaria.model.tests.parity_harness import capture, is_excluded, multiset, probe, sha
from sefaria.tests.parity.harness import canonical_topic_refs

# ---------------------------------------------------------------------------------------------------------
# Subjects
# ---------------------------------------------------------------------------------------------------------

INDEX_SUBJECTS = [
    # Tanakh, depth 2, Parasha alt struct, the most versions in the library (54)
    "Genesis",
    "Psalms",  # two alt structs (30 Day Cycle, Book)
    # Talmud: Talmud addressing (daf/amud), Chapters alt struct
    "Berakhot",
    "Tikkunei Zohar",  # Talmud addressing outside the Bavli, Tikkunim alt struct
    "Jerusalem Talmud Berakhot",  # depth 3, Venice + Vilna page alt structs
    "Mishnah Berakhot",
    "Pirkei Avot",
    # depth 1
    "Sefer HaBahir",
    "Mishneh Torah, Transmission of the Oral Law",
    # depth 3 / depth 4
    "Shir HaShirim Rabbah",
    "Legends of the Jews",  # English only, depth 3
    "Orot HaKodesh",
    "Etz Yosef on Kohelet Rabbah",  # depth-4 commentary
    # commentaries, one per base_text_mapping value in use
    "Rashi on Genesis",  # many_to_one, sparse
    "Rashi on Berakhot",  # many_to_one on a Talmud base
    "Tosafot on Berakhot",  # many_to_one, text with holes
    "Steinsaltz on Genesis",  # one_to_one
    "Onkelos Genesis",  # one_to_one (Targum)
    "Ramban on Genesis",  # many_to_one_default_only, complex (Introduction + default node)
    "Ibn Ezra on Song of Songs",  # many_to_one_default_only
    "Mishnah Berurah",  # base_text_mapping None, complex
    "Benayahu on Berakhot",  # base_text_mapping "" (empty string)
    "Biur Halacha",  # commentary_increment_base_text_depth (the only one)
    # NB: one_to_one_default_only has no index in the library snapshot.
    # complex schemas
    "Siddur Ashkenaz",  # deep nesting
    "Pesach Haggadah",
    "Zohar",  # index_offsets_by_depth on every node, Daf + Essay alt structs
    "Sulam on Zohar",
    "Shulchan Arukh, Orach Chayim",  # Siman/Seif, Topic alt struct
    "Kitzur Shulchan Arukh",
    "Sifra",  # sharedTitle (Term-titled) nodes
    "Chizkuni",  # sharedTitle nodes, commentary on several books
    "Sefer HaChinukh",  # named nodes + default node, Parasha alt struct
    "Likutei Moharan",  # 31 versions, complex
    "Midrash Tanchuma",
    "Abarbanel on Torah",
    "Peninei Halakhah, Shabbat",
    # dictionaries / virtual nodes
    "Jastrow",
    "Klein Dictionary",
    "BDB",
    # language coverage
    "Ein Ayah",  # Hebrew only
    "Saadia Gaon on Exodus",  # English only
    "Tosefta Berakhot (Lieberman)",
    "Steinsaltz on Daniel",  # index with no versions at all
]

REF_SUBJECTS = [
    # Tanakh
    "Genesis",
    "Genesis 1",
    "Genesis 1:1",
    "Genesis 1:1-5",
    "Genesis 1:31-2:3",
    "Genesis 1-3",
    "Genesis 50:26",
    "Genesis 1:40",  # beyond the end of the chapter: parses, no text
    "Genesis 51",  # beyond the end of the book: InputError
    "Psalms 23",
    "Psalms 119:1-176",
    "Parashat Bereshit",  # alt-struct (Term) title resolving to Genesis 1:1-6:8
    "Psalms, Book 1",
    # Hebrew input
    "בראשית א:א",
    "בראשית א",
    "תהלים כג",
    "ברכות ב.",
    "ברכות ב א",
    'רש"י על בראשית א:א',
    "משנה ברכות א:א",
    # Talmud
    "Berakhot",
    "Berakhot 2",
    "Berakhot 2a",
    "Berakhot 2a:1",
    "Berakhot 2a:1-5",
    "Berakhot 2a-3b",
    "Berakhot 2a:3-2b:4",
    "Berakhot 2b:5-7",
    "Berakhot 64a",
    "Tikkunei Zohar 1a",
    "Jerusalem Talmud Berakhot 1:1",
    "Jerusalem Talmud Berakhot 1:1:3",
    "Jerusalem Talmud Berakhot 1:1:3-1:2:2",
    "Jerusalem Talmud Berakhot, Venice 2a",  # alt-struct page addressing: currently not parseable
    "Mishnah Berakhot 1",
    "Mishnah Berakhot 1:1",
    "Pirkei Avot 1",
    "Pirkei Avot 6:11",
    # depth 1 / 3 / 4
    "Sefer HaBahir",
    "Sefer HaBahir 5",
    "Mishneh Torah, Transmission of the Oral Law 3",
    "Shir HaShirim Rabbah 1",
    "Shir HaShirim Rabbah 1:1:1",
    "Legends of the Jews 1:1:1",
    "Orot HaKodesh 1",
    "Orot HaKodesh 1:1:1:1",
    "Etz Yosef on Kohelet Rabbah 1:1:1:1",
    # commentaries
    "Rashi on Genesis 1",
    "Rashi on Genesis 1:1",
    "Rashi on Genesis 1:1:1",
    "Rashi on Berakhot 2a",
    "Rashi on Berakhot 2a:1:1",
    "Tosafot on Berakhot 2a",
    "Tosafot on Berakhot 2a:1-3a:5",
    "Steinsaltz on Genesis 1:1",
    "Onkelos Genesis 1:1",
    "Ramban on Genesis",
    "Ramban on Genesis, Introduction",
    "Ramban on Genesis 1:1",
    "Ibn Ezra on Song of Songs 1:1",
    "Biur Halacha 1:1",
    "Benayahu on Berakhot 2a",
    "Chizkuni, Genesis 1:1",
    # complex
    "Pesach Haggadah, Kadesh",
    "Pesach Haggadah, Magid",
    "Pesach Haggadah, Magid, Ha Lachma Anya 1",
    "Siddur Ashkenaz, Weekday, Shacharit, Preparatory Prayers, Modeh Ani",
    "Zohar, Bereshit 1",
    "Zohar, Bereshit 1:1",
    "Zohar, Lech Lecha 1:1",
    "Mishnah Berurah",
    "Mishnah Berurah 1:1",
    "Shulchan Arukh, Orach Chayim 1",
    "Shulchan Arukh, Orach Chayim 1:1",
    "Kitzur Shulchan Arukh 1:1",
    "Sefer HaChinukh 1",
    "Likutei Moharan 1",
    "Likutei Moharan 1:1:1",
    "Sifra, Vayikra Dibbura DeNedavah, Chapter 1 1",
    # dictionaries
    "Jastrow",
    "Jastrow, א 1",
    "Jastrow, Preface 1",
    "Klein Dictionary, א",
    "BDB, אָב",
    # no versions
    "Steinsaltz on Daniel 1:1",
]

# Refs for which links are also fetched WITH their texts (TextFamily(commentary=True), get_links(with_text=True)).
# Kept to refs with few links: on Genesis 1:1 (thousands of links) one such call takes over a minute.
WITH_TEXT_LINK_REFS = {"Onkelos Genesis 1:1", "Sefer HaBahir 5"}

# Hebrew-input and alias refs resolve to the very same (cached) Ref objects as English subjects above, so the
# text-reading cases skip them; they still run through the parse/derive/navigation/versions cases.
ALIAS_SUBJECTS = {
    "בראשית א:א",
    "בראשית א",
    "תהלים כג",
    "ברכות ב.",
    "ברכות ב א",
    'רש"י על בראשית א:א',
    "משנה ברכות א:א",
    "Parashat Bereshit",
    "Psalms, Book 1",
}
TEXT_REF_SUBJECTS = [t for t in REF_SUBJECTS if t not in ALIAS_SUBJECTS]

# The costliest cases (LinkSet regex queries over ~5M links, TextFamily, one TextChunk per version) run on a
# smaller set that still covers every text shape: segment / section / spanning range, Talmud, Yerushalmi,
# depth 1/3/4, each commentary mapping, complex, dictionary, offsets (Zohar), no versions.
HEAVY_REF_SUBJECTS = [
    "Genesis 1",
    "Genesis 1:1",
    "Genesis 1:31-2:3",
    "Psalms 23",
    "Berakhot 2a",
    "Berakhot 2a:1",
    "Berakhot 2a:3-2b:4",
    "Jerusalem Talmud Berakhot 1:1:3",
    "Mishnah Berakhot 1:1",
    "Sefer HaBahir 5",
    "Shir HaShirim Rabbah 1:1:1",
    "Legends of the Jews 1:1:1",
    "Orot HaKodesh 1:1:1:1",
    "Rashi on Genesis 1:1",
    "Rashi on Berakhot 2a:1:1",
    "Tosafot on Berakhot 2a",
    "Steinsaltz on Genesis 1:1",
    "Onkelos Genesis 1:1",
    "Ramban on Genesis, Introduction",
    "Ramban on Genesis 1:1",
    "Biur Halacha 1:1",
    "Pesach Haggadah, Kadesh",
    "Zohar, Bereshit 1:1",
    "Shulchan Arukh, Orach Chayim 1:1",
    "Likutei Moharan 1:1:1",
    "Jastrow, א 1",
    "Klein Dictionary, א",
    "Steinsaltz on Daniel 1:1",
]

# (lang, vtitle) parameter sets for TextRequestAdapter (the v3 texts API adapter)
ADAPTER_PARAM_SETS = {
    "primary": [["primary", ""]],
    "source+translation": [["source", ""], ["translation", ""]],
    "english": [["english", ""]],
    "hebrew_all": [["hebrew", "all"]],
    "missing_vtitle": [["english", "No Such Version Title"]],
}
ADAPTER_REFS = [
    "Genesis 1:1",
    "Genesis 1",
    "Genesis 1:31-2:3",
    "Berakhot 2a",
    "Rashi on Genesis 1:1",
    "Ramban on Genesis, Introduction",
    "Pesach Haggadah, Kadesh",
    "Zohar, Bereshit 1:1",
    "Jastrow, א 1",
    "Steinsaltz on Daniel 1:1",
    "Sefer HaChinukh 1",
]

LIBRARY_SUBJECTS = [
    "get_index:Genesis",
    "get_index:בראשית",
    "get_index:Bereishit",
    "get_index:Gen",
    "get_index:Rashi on Genesis",
    "get_index:Zohar",
    "get_index:Jastrow",
    "get_index:No Such Book",
    "get_schema_node:Pesach Haggadah, Magid",
    "get_schema_node:Ramban on Genesis, Introduction",
    "get_schema_node:Zohar, Bereshit",
    "get_schema_node:רמב״ן על בראשית",
    "full_title_list:en",
    "full_title_list:he",
    "full_title_list_with_terms:en",
    "citing_title_list:en",
    "citing_title_list:he",
    "build_text_titles_json:en",
    "build_text_titles_json:he",
    "title_node_dict:en",
    "title_node_dict:he",
    "all_index_records",
    "get_text_categories",
    "toc_tree",
    "toc_tree_with_authors",
    "get_indexes_in_category:Tanakh",
    "get_indexes_in_category:Bavli",
    "get_indexes_in_category_dependant:Torah",
    "get_indexes_in_category_path:Tanakh/Torah",
    "get_indexes_in_category_path_dependant:Talmud/Bavli/Seder Zeraim",
    "get_indexes_in_corpus:Tanakh",
    "get_indices_by_collective_title:Rashi",
    "get_dependant_indices:Genesis",
    "get_dependant_indices_commentary_structure:Berakhot",
    "get_virtual_books",
    "get_term:Bereshit",
    "get_term:Rashi",
    "simple_term_mapping",
    "get_refs_in_string:en",
    "get_refs_in_string:he",
    "get_titles_in_string:he",
    "talmud_perek_ref_set",
    "parasha_ref_set",
]

# Link aggregations over the whole links collection (regex queries on `refs`, minutes each): run with the
# whole-library pass (orm_read_parity_library_test.py), not with the targeted cases.
LINK_AGGREGATE_SUBJECTS = [
    "get_link_counts:Pirkei Avot|Tanakh",
    "get_book_link_collection:Pirkei Avot|Tanakh",
    "first_ref_in_linkset:Genesis|Rashi on Genesis",
]

REFS_IN_STRING = {
    "en": "As it says (Genesis 1:1) and see Berakhot 2a, Rashi on Genesis 1:1:1 and Mishnah Berakhot 1:1-2.",
    "he": "כמו שכתוב (בראשית א, א) ועיין (ברכות ב.) וגם (שמות כ:ב-ג) ו(משנה ברכות א:א)",
}

ADDRESS_TYPES = [
    "Integer",
    "Perek",
    "Pasuk",
    "Mishnah",
    "Halakhah",
    "Siman",
    "Seif",
    "SeifKatan",
    "Volume",
    "Aliyah",
    "Year",
    "Section",
    "Talmud",
    "Folio",
    "Amud",
]


# ---------------------------------------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------------------------------------


def _model():
    from sefaria import model

    return model


def _index(title):
    return _model().library.get_index(title)


def _ref(tref):
    return _model().Ref(tref)


def _normals(refs):
    return [r.normal() for r in refs] if refs is not None else None


def _versions(index_title):
    """Versions of an index in VersionSet's default order, minus records created by other test suites."""
    return [v for v in _model().VersionSet({"title": index_title}) if not is_excluded(getattr(v, "versionTitle", ""))]


def _version_meta(v):
    d = v.contents()
    d.pop("chapter", None)
    return d


def _walk_nodes(node):
    yield node
    for child in getattr(node, "children", []) or []:
        yield from _walk_nodes(child)


def _without_placeholders(content):
    """`content` (a jagged array, or a dict of them) without empty placeholders: the form the expected-difference rule
    `empty_placeholders_not_stored` compares (sefaria/tests/parity/expected_rules.py)."""
    from sefaria.tests.parity.expected_rules import text_normal_form

    if isinstance(content, dict):
        return {k: _without_placeholders(v) for k, v in content.items()}
    if isinstance(content, list):
        return text_normal_form(content)
    return content


def _jagged_summary(content, normal_form=True):
    """Small, loss-free-by-hash summary of a jagged array (or dict of them) of strings, with the same summary of its
    placeholder-free form."""
    if content is None:
        return None
    summary = _jagged_summary_raw(content)
    if normal_form:
        summary["without_placeholders"] = _jagged_summary_raw(_without_placeholders(content))
    return summary


def _walked_summary(walked):
    """Summary of the [ref, he ref, segment] triples walk_thru_contents visits, and of those whose segment is not an
    empty placeholder (rule `empty_placeholders_not_stored`; MongoDB also visits empty strings)."""
    summary = _jagged_summary(walked, normal_form=False)
    summary["without_placeholders"] = _jagged_summary_raw([w for w in walked if isinstance(w[2], str) and w[2].strip()])
    return summary


def _jagged_summary_raw(content):
    flat = []

    def walk(x):
        if isinstance(x, list):
            for y in x:
                walk(y)
        elif isinstance(x, dict):
            for k in sorted(x):
                walk(x[k])
        else:
            flat.append(x)

    walk(content)
    nonempty = [s for s in flat if s]
    return {
        "sha": sha(content),
        "leaves": len(flat),
        "nonempty": len(nonempty),
        "chars": sum(len(s) for s in nonempty if isinstance(s, str)),
    }


def _node_summary(node):
    from sefaria.model.schema import JaggedArrayNode, SchemaNode

    attrs = {
        "class": lambda: type(node).__name__,
        "key": lambda: getattr(node, "key", None),
        "full_title_en": lambda: node.full_title("en"),
        "full_title_he": lambda: node.full_title("he"),
        "primary_title_en": lambda: node.primary_title("en"),
        "primary_title_he": lambda: node.primary_title("he"),
        "all_node_titles_en": lambda: node.all_node_titles("en"),
        "all_node_titles_he": lambda: node.all_node_titles("he"),
        "sharedTitle": lambda: getattr(node, "sharedTitle", None),
        "is_default": lambda: node.is_default(),
        "is_virtual": lambda: getattr(node, "is_virtual", None),
        "has_default_child": lambda: node.has_default_child(),
        "has_numeric_continuation": lambda: node.has_numeric_continuation(),
        "has_titled_continuation": lambda: node.has_titled_continuation(),
        "is_leaf": lambda: node.is_leaf(),
        "depth": lambda: getattr(node, "depth", None),
        "addressTypes": lambda: getattr(node, "addressTypes", None),
        "sectionNames": lambda: getattr(node, "sectionNames", None),
        "lengths": lambda: getattr(node, "lengths", None),
        "index_offsets_by_depth": lambda: getattr(node, "index_offsets_by_depth", None),
        "ref": lambda: node.ref(),
    }
    if isinstance(node, SchemaNode):
        attrs.update(
            address=lambda: node.address(),
            version_address=lambda: node.version_address(),
            first_section_ref=lambda: node.first_section_ref(),
            last_section_ref=lambda: node.last_section_ref(),
        )
    if isinstance(node, JaggedArrayNode):
        attrs.update(serialize=lambda: node.serialize())
    return probe(**attrs)


# ---------------------------------------------------------------------------------------------------------
# Index cases
# ---------------------------------------------------------------------------------------------------------


def index_contents(title):
    idx = _index(title)
    return probe(
        raw=lambda: idx.contents(raw=True),
        default=lambda: idx.contents(),
        with_content_counts=lambda: idx.contents(with_content_counts=True),
        abstract_contents_with_content_counts=lambda: idx.contents_with_content_counts(),
    )


def index_toc(title):
    from sefaria.model.text import TocSerializationOptions

    idx = _index(title)
    return probe(
        toc_contents=lambda: idx.toc_contents(),
        toc_contents_full=lambda: idx.toc_contents(TocSerializationOptions(True, True, True, True)),
        slim_toc_contents=lambda: idx.slim_toc_contents(),
        toc_index_order=lambda: idx.get_toc_index_order(),
        base_text_order=lambda: idx.get_base_text_order(),
    )


def index_metadata(title):
    idx = _index(title)
    return probe(
        title_en=lambda: idx.get_title("en"),
        title_he=lambda: idx.get_title("he"),
        is_complex=lambda: bool(idx.is_complex()),
        is_new_style=lambda: idx.is_new_style(),
        is_dependant_text=lambda: idx.is_dependant_text(),
        versions_are_sparse=lambda: idx.versions_are_sparse(),
        primary_category=lambda: idx.get_primary_category(),
        primary_corpus=lambda: idx.get_primary_corpus(),
        all_titles_en=lambda: idx.all_titles("en"),
        all_titles_he=lambda: idx.all_titles("he"),
        author_slugs=lambda: [a.slug for a in idx.author_objects()],
        composition_time_period=lambda: idx.composition_time_period(),
        publication_time_period=lambda: idx.publication_time_period(),
        best_time_period=lambda: idx.best_time_period(),
        composition_place=lambda: idx.composition_place(),
        publication_place=lambda: idx.publication_place(),
    )


def index_nodes(title):
    idx = _index(title)
    return [_node_summary(n) for n in _walk_nodes(idx.nodes)]


def index_alt_structs(title):
    idx = _index(title)
    structs = idx.get_alt_structures()
    out = {
        # stored (Mongo document) key order -- see module docstring
        "order": list(structs.keys()),
        "has_alt_structures": idx.has_alt_structures(),
        "roots": [capture(lambda n=n: n.full_title("en")) for n in idx.get_alt_struct_roots()],
        "alt_titles_en": sorted(idx.alt_titles_dict("en").keys()),
        "alt_titles_he": sorted(idx.alt_titles_dict("he").keys()),
        "structs": {},
    }
    for name, struct in structs.items():
        out["structs"][name] = {
            "serialize": capture(struct.serialize),
            "leaves": [
                probe(
                    class_=lambda leaf=leaf: type(leaf).__name__,
                    full_title_en=lambda leaf=leaf: leaf.full_title("en"),
                    full_title_he=lambda leaf=leaf: leaf.full_title("he"),
                    wholeRef=lambda leaf=leaf: getattr(leaf, "wholeRef", None),
                    refs=lambda leaf=leaf: getattr(leaf, "refs", None),
                    ref=lambda leaf=leaf: leaf.ref(),
                )
                for leaf in struct.get_leaf_nodes()
            ],
        }
    out["get_alt_struct_leaves"] = [capture(lambda n=n: n.full_title("en")) for n in idx.get_alt_struct_leaves()]
    return out


def index_refs(title):
    idx = _index(title)
    return probe(
        all_section_refs=lambda: _normals(idx.all_section_refs()),
        all_top_section_refs=lambda: _normals(idx.all_top_section_refs()),
        all_segment_refs=lambda: _normals(idx.all_segment_refs()),
        referenceable_children=lambda: idx.referenceable_children(),
        referenceable_alone_nodes=lambda: idx.get_referenceable_alone_nodes(),
    )


def index_versions(title):
    out = []
    for v in _versions(title):
        out.append(
            {
                "meta": capture(_version_meta, v),
                **probe(
                    first_section_ref=v.first_section_ref,
                    is_copyrighted=v.is_copyrighted,
                    word_count=v.word_count,
                    char_count=v.char_count,
                    verse_count=v.verse_count,
                    is_empty=v.is_empty,
                    get_index=v.get_index,
                    counts_without_placeholders=lambda v=v: _counts_without_placeholders(v),
                ),
            }
        )
    return out


def _counts_without_placeholders(v):
    """word, char and verse counts of a version's text without its empty placeholders (rule
    `empty_placeholders_not_stored`)."""
    from sefaria.model import Version

    copy = Version({"title": v.title, "chapter": _without_placeholders(v.chapter)})
    return {"word_count": copy.word_count(), "char_count": copy.char_count(), "verse_count": copy.verse_count()}


def index_version_texts(title):
    idx = _index(title)
    leaves = [n for n in idx.nodes.get_leaf_nodes() if not getattr(n, "is_virtual", False)]
    out = []
    for v in _versions(title):
        walked = []

        def collect(segment, tref, heTref, version, walked=walked):
            walked.append([tref, heTref, segment])

        entry = {
            "version": [v.versionTitle, v.language],
            "leaves": {
                leaf.full_title("en"): capture(lambda leaf=leaf, v=v: _jagged_summary(v.content_node(leaf)))
                for leaf in leaves
            },
            "walk_thru_contents": capture(lambda v=v: v.walk_thru_contents(collect) or _walked_summary(walked)),
            "walk_thru_first_refs": capture(lambda: [w[:2] for w in walked[:3]]),
            "walk_thru_first_refs_without_placeholders": capture(
                lambda: [w[:2] for w in walked if isinstance(w[2], str) and w[2].strip()][:3]
            ),
        }
        if not idx.is_complex():
            entry["ja"] = capture(lambda v=v: _jagged_summary(v.ja().array()))
        out.append(entry)
    return out


def index_vstate(title):
    from sefaria.model.version_state import StateNode, VersionState

    idx = _index(title)
    vs = VersionState(title)
    out = probe(
        content=lambda: vs.content,
        flags=lambda: getattr(vs, "flags", None),
        linksCount=lambda: getattr(vs, "linksCount", None),
        first_section_ref=lambda: getattr(vs, "first_section_ref", None),
        is_new_state=lambda: getattr(vs, "is_new_state", None),
        meta=lambda: StateNode(title, meta=True).contents(),
    )
    nodes = {}
    for leaf in idx.nodes.get_leaf_nodes():
        if getattr(leaf, "is_virtual", False):
            continue
        sn = vs.state_node(leaf)
        unit = (getattr(leaf, "sectionNames", None) or [None])[0]
        nodes[leaf.full_title("en")] = probe(
            percent_en=lambda sn=sn: sn.get_percent_available("en"),
            percent_he=lambda sn=sn: sn.get_percent_available("he"),
            counts_en=lambda sn=sn: sn.get_available_counts("en"),
            counts_he=lambda sn=sn: sn.get_available_counts("he"),
            counts_dict_en=lambda sn=sn: sn.get_available_counts_dict("en"),
            counts_dict_he=lambda sn=sn: sn.get_available_counts_dict("he"),
            ja_all=lambda sn=sn: sn.ja("all"),
            ja_en=lambda sn=sn: sn.ja("en"),
            ja_he=lambda sn=sn: sn.ja("he"),
            flag_heComplete=lambda sn=sn: sn.get_flag("heComplete"),
            untranslated_by_unit=lambda sn=sn, unit=unit: sn.get_untranslated_count_by_unit(unit),
            translated_by_unit=lambda sn=sn, unit=unit: sn.get_translated_count_by_unit(unit),
            by_title=lambda leaf=leaf: StateNode(leaf.full_title("en")).contents(),
        )
    out["nodes"] = nodes
    return out


# ---------------------------------------------------------------------------------------------------------
# Ref cases
# ---------------------------------------------------------------------------------------------------------


def ref_parse(tref):
    r = _ref(tref)
    return probe(
        normal=r.normal,
        he_normal=r.he_normal,
        normal_he=lambda: r.normal("he"),
        url=r.url,
        uid=r.uid,
        str=lambda: str(r),
        book=lambda: r.book,
        he_book=r.he_book,
        index=lambda: r.index,
        index_node=lambda: r.index_node,
        primary_category=lambda: r.primary_category,
        sections=lambda: r.sections,
        toSections=lambda: r.toSections,
        normal_sections=r.normal_sections,
        normal_toSections=r.normal_toSections,
        normal_sections_he=lambda: r.normal_sections("he"),
        is_talmud=r.is_talmud,
        is_bavli=r.is_bavli,
        is_commentary=r.is_commentary,
        is_dependant=r.is_dependant,
        is_range=r.is_range,
        is_spanning=r.is_spanning,
        is_book_level=r.is_book_level,
        is_section_level=r.is_section_level,
        is_segment_level=r.is_segment_level,
        is_sheet=r.is_sheet,
        range_size=r.range_size,
        range_index=r.range_index,
        range_depth=r.range_depth,
        span_size=r.span_size,
        has_default_child=r.has_default_child,
        default_child_ref=r.default_child_ref,
        order_id=r.order_id,
        storage_address=r.storage_address,
        part_projection=r.part_projection,
        condition_query=r.condition_query,
        condition_query_en=lambda: r.condition_query("en"),
        regex=r.regex,
        regex_list=lambda: r.regex(as_list=True),
        ref_regex_query=r.ref_regex_query,
        is_ref=lambda: _model().Ref.is_ref(tref),
    )


def ref_derive(tref):
    r = _ref(tref)
    ctx = capture(r.context_ref)

    def relations():
        others = {"context": r.context_ref(), "first_of_book": _ref(r.index.title).first_available_section_ref()}
        return {
            name: probe(
                contains=lambda o=o: r.contains(o),
                contained_by=lambda o=o: o.contains(r),
                overlaps=lambda o=o: r.overlaps(o),
                precedes=lambda o=o: r.precedes(o),
                follows=lambda o=o: r.follows(o),
                in_terms_of=lambda o=o: r.in_terms_of(o),
                distance=lambda o=o: r.starting_ref().distance(o.starting_ref()),
            )
            for name, o in others.items()
        }

    return {
        "context_ref": ctx,
        **probe(
            context_ref_2=lambda: r.context_ref(2),
            top_section_ref=r.top_section_ref,
            section_ref=r.section_ref,
            starting_ref=r.starting_ref,
            ending_ref=r.ending_ref,
            padded_ref=r.padded_ref,
            surrounding_ref=r.surrounding_ref,
            first_spanned_ref=r.first_spanned_ref,
            all_context_refs=r.all_context_refs,
            all_context_refs_with_book=lambda: r.all_context_refs(include_book=True),
            starting_refs_of_span=r.starting_refs_of_span,
            split_spanning_ref=r.split_spanning_ref,
            range_list=r.range_list,
            as_ranged_segment_ref=r.as_ranged_segment_ref,
            pad_to_last_segment_ref=r.pad_to_last_segment_ref,
            get_padded_sections=r.get_padded_sections,
            subref_1=lambda: r.subref(1),
            to_self=lambda: r.starting_ref().to(r.ending_ref()),
            relations=relations,
        ),
    }


def ref_navigation(tref):
    r = _ref(tref)
    return probe(
        next_section_ref=r.next_section_ref,
        prev_section_ref=r.prev_section_ref,
        next_segment_ref=r.next_segment_ref,
        prev_segment_ref=r.prev_segment_ref,
        last_segment_ref=r.last_segment_ref,
        first_available_section_ref=r.first_available_section_ref,
        recalibrate_next_prev_refs=r.recalibrate_next_prev_refs,
        all_subrefs=r.all_subrefs,
        all_subrefs_en=lambda: r.all_subrefs("en"),
        all_segment_refs=r.all_segment_refs,
        get_subrefs_count=r.get_subrefs_count,
        state_ja_all=lambda: r.get_state_ja("all"),
        state_ja_en=lambda: r.get_state_ja("en"),
        state_ja_he=lambda: r.get_state_ja("he"),
        state_node_contents=lambda: r.get_state_node().contents(),
        is_text_fully_available_en=lambda: r.is_text_fully_available("en"),
        is_text_fully_available_he=lambda: r.is_text_fully_available("he"),
        is_text_translated=r.is_text_translated,
        is_empty=r.is_empty,
        is_empty_en=lambda: r.is_empty("en"),
        is_empty_he=lambda: r.is_empty("he"),
        word_count_he=lambda: r.word_count("he"),
        word_count_en=lambda: r.word_count("en"),
    )


def ref_versions(tref):
    r = _ref(tref)

    def version_list():
        return [d for d in r.version_list() if not is_excluded(d.get("versionTitle", ""))]

    def versionset(lang=None):
        return [[v.versionTitle, v.language] for v in r.versionset(lang) if not is_excluded(v.versionTitle)]

    return probe(
        version_list=version_list,
        versionset=versionset,
        versionset_en=lambda: versionset("en"),
        versionset_he=lambda: versionset("he"),
    )


TEXT_VARIANTS = {
    "primary": {},
    "en": {"lang": "en"},
    "he": {"lang": "he"},
    "fr": {"lang": "fr"},
    "family_english": {"lang_family": "english"},
    "rtl": {"direction": "rtl"},
    "en_single": {"lang": "en", "merge_versions": False},
}


def _chunk_summary(make_chunk, segment_refs=True):
    tc = make_chunk()
    fns = {
        "text": lambda: tc.text,
        "sources": lambda: tc.sources,
        "version": tc.version,
        "word_count": tc.word_count,
        "as_string": tc.as_string,
        "is_empty": tc.is_empty,
    }
    if segment_refs:
        # re-reads text once per range element: only on the variants that need it (runtime)
        fns["nonempty_segment_refs"] = tc.nonempty_segment_refs
    return probe(**fns)


def ref_text(tref):
    r = _ref(tref)
    if r.is_book_level() and not r.index_node.is_virtual and r.index.is_complex():
        # TextChunk refuses complex book-level refs; pin that once rather than per variant
        return capture(lambda: _chunk_summary(lambda: r.text("en")))
    return {
        name: capture(_chunk_summary, lambda kw=kw: r.text(**kw), segment_refs=name in ("primary", "en", "he"))
        for name, kw in TEXT_VARIANTS.items()
    }


def ref_text_by_version(tref):
    r = _ref(tref)
    if r.is_book_level():
        return {"$skipped": "book level"}
    out = []
    for v in r.versionset():
        if is_excluded(v.versionTitle):
            continue
        out.append(
            {
                "version": [v.versionTitle, v.language, getattr(v, "actualLanguage", None)],
                "chunk": capture(
                    _chunk_summary,
                    lambda v=v: r.text(lang=getattr(v, "actualLanguage", None), vtitle=v.versionTitle),
                    segment_refs=False,
                ),
            }
        )
    return out


def _legacy_summary(make_chunk):
    tc = make_chunk()
    return probe(
        class_=lambda: type(tc).__name__,
        text=lambda: tc.text,
        is_merged=lambda: getattr(tc, "is_merged", None),
        sources=lambda: getattr(tc, "sources", None),
        version=tc.version,
        n_version_ids=lambda: len(tc.version_ids()),
        nonempty_segment_refs=lambda: tc.nonempty_segment_refs() if hasattr(tc, "nonempty_segment_refs") else None,
    )


def ref_legacy_text(tref):
    from sefaria.model.legacy_text import LegacyTextChunk, TextFamily

    r = _ref(tref)
    if r.is_book_level():
        return {"$skipped": "book level"}

    def first_vtitle(lang):
        for v in r.versionset(lang):
            if not is_excluded(v.versionTitle):
                return v.versionTitle

    def family(**kw):
        d = TextFamily(r, **kw).contents()
        if "commentary" in d:
            # built from LinkSet iteration: undefined order
            d["commentary"] = multiset(_drop_excluded_client_links(d["commentary"]))
        d["versions"] = [x for x in d.get("versions", []) if not is_excluded(x.get("versionTitle", ""))]
        return d

    out = {
        "en": capture(_legacy_summary, lambda: LegacyTextChunk(r, "en")),
        "he": capture(_legacy_summary, lambda: LegacyTextChunk(r, "he")),
        "en_vtitle": capture(_legacy_summary, lambda: LegacyTextChunk(r, "en", vtitle=first_vtitle("en"))),
        "he_actual_lang_fr": capture(_legacy_summary, lambda: LegacyTextChunk(r, "en", actual_lang="fr")),
        "family_no_commentary": capture(family, commentary=False, alts=True),
        "family_context_0": capture(family, context=0, commentary=False, pad=False),
    }
    if tref in WITH_TEXT_LINK_REFS:
        out["family_with_commentary"] = capture(family, context=0, commentary=True)
    return out


def _link_canon(link):
    d = link.contents()
    return d


def ref_links(tref):
    from sefaria.client.wrapper import get_links
    from sefaria.model.link import LinkSet

    r = _ref(tref)
    ls = LinkSet(r)
    # Links to other suites' throwaway records come and go while this runs: drop them from the loaded set
    # before every LinkSet method that iterates it (so counts are len() of the filtered set, not count()).
    ls._read_records()
    ls.records = [link for link in ls.records if not any(is_excluded(t) for t in link.refs)]
    ls.max = len(ls.records)
    out = probe(
        count=lambda: len(ls),
        # LinkSet has no sort: Mongo natural order is undefined, so everything below is a multiset
        links=lambda: multiset(_link_canon(link) for link in ls),
        refs_from=lambda: multiset(ls.refs_from(r)),
        refs_from_tuples=lambda: multiset(ls.refs_from(r, as_tuple=True)),
        summary=lambda: multiset(ls.summary(r)),
        filter_tanakh=lambda: multiset(_link_canon(link) for link in ls.filter("Tanakh")),
        client_links=lambda: multiset(_drop_excluded_client_links(get_links(tref, with_text=False))),
    )
    if tref in WITH_TEXT_LINK_REFS:
        out["client_links_with_text"] = capture(
            lambda: multiset(_drop_excluded_client_links(get_links(tref, with_text=True)))
        )
    return out


def _drop_excluded_client_links(links):
    return [d for d in links if not any(is_excluded(d.get(k) or "") for k in ("ref", "sourceRef", "anchorRef"))]


def ref_alts(tref):
    r = _ref(tref)
    return capture(lambda: r.index.get_trimmed_alt_structs_for_ref(r))


def ref_adapter(subject):
    from sefaria.model.text_request_adapter import TextRequestAdapter

    tref, params_name = subject.split(" || ")

    def run():
        obj = TextRequestAdapter(_ref(tref), ADAPTER_PARAM_SETS[params_name]).get_versions_for_query()
        obj["available_versions"] = [
            v for v in obj.get("available_versions", []) if not is_excluded(v.get("versionTitle", ""))
        ]
        return obj

    return capture(run)


ADAPTER_SUBJECTS = [f"{tref} || {params}" for tref in ADAPTER_REFS for params in ADAPTER_PARAM_SETS]


# ---------------------------------------------------------------------------------------------------------
# Library-level cases
# ---------------------------------------------------------------------------------------------------------


def _strip_excluded_toc(node):
    if isinstance(node, list):
        return [
            _strip_excluded_toc(n)
            for n in node
            if not (isinstance(n, dict) and (is_excluded(n.get("title", "")) or is_excluded(n.get("category", ""))))
        ]
    if isinstance(node, dict):
        return {k: _strip_excluded_toc(v) for k, v in node.items()}
    return node


def _excluded_titles():
    """Every title (all languages, all nodes) of indexes created by other test suites."""
    out = set()
    for idx in _model().library.all_index_records():
        if is_excluded(idx.title):
            for lang in ("en", "he"):
                out.update(idx.nodes.all_tree_titles(lang) or [])
    return out


def _titles(ts):
    excluded = _excluded_titles()
    return multiset(t for t in ts if not is_excluded(t) and t not in excluded)


@cache
def _library_dispatch():
    lib = _model().library

    def title_node_dict(lang):
        d = lib.get_title_node_dict(lang)
        return multiset([t, n] for t, n in d.items() if not is_excluded(getattr(n.index, "title", "")))

    def text_titles_json(lang):
        # get_text_titles_json() returns the JSON *string* last stored in the shared Redis cache; build the list
        # fresh instead (same builder the cache is filled from)
        return _titles(lib.build_text_titles_json(lang))

    def link_counts(arg):
        a, b = arg.split("|")
        from sefaria.model.link import get_link_counts

        return multiset(get_link_counts(a, b))

    def book_link_collection(arg):
        a, b = arg.split("|")
        from sefaria.model.link import get_book_link_collection

        return multiset(get_book_link_collection(a, b))

    def first_ref_in_linkset(arg):
        a, b = arg.split("|")
        from sefaria.model.link import LinkSet

        link = LinkSet.get_first_ref_in_linkset(a, b)
        return link.contents() if link else None

    def perek_set(_):
        from sefaria.helper.text import get_talmud_perek_ref_set

        return get_talmud_perek_ref_set()

    def parasha_set(_):
        from sefaria.helper.text import get_parasha_ref_set

        return get_parasha_ref_set()

    def toc_tree():
        from sefaria.model.category import TocTree

        return TocTree(lib)

    def simple_term_mapping(_):
        return {k: v for k, v in lib.get_simple_term_mapping().items() if not is_excluded(k)}

    return {
        "get_index": lambda a: lib.get_index(a),
        "get_schema_node": lambda a: _node_summary(lib.get_schema_node(a)),
        "full_title_list": lambda a: _titles(lib.full_title_list(a)),
        "full_title_list_with_terms": lambda a: _titles(lib.full_title_list(a, with_terms=True)),
        "citing_title_list": lambda a: _titles(lib.citing_title_list(a)),
        "build_text_titles_json": text_titles_json,
        "title_node_dict": title_node_dict,
        "all_index_records": lambda _: _titles(i.title for i in lib.all_index_records()),
        "get_text_categories": lambda _: _titles(lib.get_text_categories()),
        # A fresh TocTree built from storage. library.get_toc() reads whatever ToC the last process put in the
        # shared Redis cache (rebuilt concurrently, with or without flags), so it is not a stable parity target.
        "toc_tree": lambda _: _strip_excluded_toc(toc_tree().get_serialized_toc()),
        "toc_tree_with_authors": lambda _: _strip_excluded_toc(toc_tree().get_serialized_toc_with_authors()),
        "get_indexes_in_category": lambda a: _titles(lib.get_indexes_in_category(a)),
        "get_indexes_in_category_dependant": lambda a: _titles(lib.get_indexes_in_category(a, include_dependant=True)),
        "get_indexes_in_category_path": lambda a: _titles(lib.get_indexes_in_category_path(a.split("/"))),
        "get_indexes_in_category_path_dependant": lambda a: _titles(
            lib.get_indexes_in_category_path(a.split("/"), include_dependant=True)
        ),
        "get_indexes_in_corpus": lambda a: _titles(lib.get_indexes_in_corpus(a)),
        "get_indices_by_collective_title": lambda a: _titles(lib.get_indices_by_collective_title(a)),
        "get_dependant_indices": lambda a: _titles(lib.get_dependant_indices(a)),
        "get_dependant_indices_commentary_structure": lambda a: _titles(
            lib.get_dependant_indices(a, dependence_type="Commentary", structure_match=True)
        ),
        "get_virtual_books": lambda _: multiset(lib.get_virtual_books()),
        "get_term": lambda a: lib.get_term(a),
        "simple_term_mapping": simple_term_mapping,
        # documented "Order is not guaranteed": the Hebrew path iterates a set of titles (hash-seed dependent)
        "get_refs_in_string": lambda a: multiset(lib.get_refs_in_string(REFS_IN_STRING[a], lang=a)),
        "get_titles_in_string": lambda a: multiset(lib.get_titles_in_string(REFS_IN_STRING[a], lang=a)),
        "get_link_counts": link_counts,
        "get_book_link_collection": book_link_collection,
        "first_ref_in_linkset": first_ref_in_linkset,
        "talmud_perek_ref_set": perek_set,
        "parasha_ref_set": parasha_set,
    }


def library_call(subject):
    name, _, arg = subject.partition(":")
    return capture(_library_dispatch()[name], arg)


# ---------------------------------------------------------------------------------------------------------
# Schema address types (stored as strings in every schema; their parsing/printing is part of ref identity)
# ---------------------------------------------------------------------------------------------------------


def address_type(name):
    from sefaria.model.schema import AddressType

    inst = AddressType.to_class_by_address_type(name)  # returns an instance, despite its name
    out = {"class": type(inst).__name__, "storage_offset": capture(inst.storage_offset)}
    for lang in ("en", "he"):
        rows = []
        for n in (1, 2, 3, 10, 15, 16, 99, 100, 101, 270, 499, 500):
            s = capture(inst.toStr, lang, n)
            back = capture(inst.toNumber, lang, s) if isinstance(s, str) else None
            rows.append([n, s, back])
        out[lang] = rows
    out["format_count"] = capture(inst.format_count, "Chapter", 5)
    return out


# ---------------------------------------------------------------------------------------------------------
# Topic cases: Topic / AuthorTopic, IntraTopicLink / RefTopicLink sets, helper.topic read functions
# ---------------------------------------------------------------------------------------------------------

# Slugs checked against the local dump (Nov 2026).
TOPIC_SUBJECTS = [
    "moses",  # PersonTopic: description, alt_ids, ~800 source links, ~200 intra-topic links
    "rashi",  # AuthorTopic: authored indexes, few source links
    "abraham",  # PersonTopic
    "shabbat",  # plain topic with the most source links of the spread, alt_ids with an old slug
    "passover",  # plain topic: properties (NLI links), description, alt_ids
    "independent-continuant",  # ontology topic: alt_ids with an external id (bfo), no description
    "pesach",  # no published description, no links
    "creation",  # description; the topic behind most Genesis 1:1 links
    "no-such-topic",  # unknown slug
]

TOPIC_REF_SUBJECTS = [
    "Genesis 1:1",  # 12 expanded-ref links
    "Genesis 1",  # section: expands to its segments
    "Genesis 1:1-3",  # range
    "Exodus 20:2",
    "Deuteronomy 6:4",
    "Pirkei Avot 1:1",
    "Berakhot 2a:1",  # Talmud segment
    "Mishneh Torah, Repentance 1:1",
    "Genesis",  # whole book: very large link set
    "Pesach Haggadah, Kadesh",  # complex-schema node
    "Notabook 1:1",  # unparseable
]

# get_topic() variants: (v2, lang, kwargs)
GET_TOPIC_VARIANTS = {
    # the exact parameter set the Mobile app sends
    "mobile": (
        False,
        "english",
        {"with_links": True, "annotate_links": True, "with_refs": True, "group_related": True, "with_indexes": True},
    ),
    "mobile_he": (
        False,
        "hebrew",
        {"with_links": True, "annotate_links": True, "with_refs": True, "group_related": True, "with_indexes": True},
    ),
    "mobile_v2": (
        True,
        "english",
        {"with_links": True, "annotate_links": True, "with_refs": True, "group_related": True, "with_indexes": True},
    ),
    "bare": (
        False,
        "english",
        {
            "with_links": False,
            "annotate_links": False,
            "with_refs": False,
            "group_related": False,
            "with_indexes": False,
        },
    ),
    "html_time_period": (
        False,
        "english",
        {"with_html": True, "with_links": False, "with_refs": False, "annotate_time_period": True},
    ),
    "links_only": (
        False,
        "english",
        {"with_links": True, "annotate_links": False, "with_refs": False, "group_related": False},
    ),
    "refs_only_about": (False, "english", {"with_links": False, "with_refs": True, "ref_link_type_filters": {"about"}}),
    "refs_only_all_types": (False, "english", {"with_links": False, "with_refs": True}),
}
TOPIC_API_SUBJECTS = [f"{slug} || {variant}" for slug in TOPIC_SUBJECTS for variant in GET_TOPIC_VARIANTS]
# The big topics repeat the same multi-MB payloads; keep a thinner spread for them.
_HEAVY_TOPICS = {"moses", "shabbat", "abraham"}
TOPIC_API_SUBJECTS = [
    subject
    for subject in TOPIC_API_SUBJECTS
    if subject.split(" || ")[0] not in _HEAVY_TOPICS
    or subject.split(" || ")[1] in ("mobile", "mobile_v2", "bare", "links_only")
]


def _topic(slug):
    from sefaria.model.topic import Topic

    return Topic.init(slug)


def _unorder_topic_response(response):
    """
    get_topic() builds the intra-topic `links` from an unsorted Mongo query: pin their content as multisets. The grouped
    source links (`refs`) merge in an order that depends on the per-process hash seed: they go through the HTTP
    suite's canonical form (sefaria.tests.parity.harness.canonical_topic_refs, which documents what it masks).
    """
    if not isinstance(response, dict):
        return response
    out = canonical_topic_refs(response)
    links = out.get("links")
    if isinstance(links, dict):
        out["links"] = {
            k: {**v, "links": multiset(v["links"])} if isinstance(v, dict) and isinstance(v.get("links"), list) else v
            for k, v in links.items()
        }
    return out


def topic_get_topic(subject):
    """helper.topic.get_topic: what /api/topics/<slug> and /api/v2/topics/<slug> serve."""
    from sefaria.helper.topic import get_topic

    slug, variant = subject.split(" || ")
    v2, lang, kwargs = GET_TOPIC_VARIANTS[variant]
    kwargs = {"ref_link_type_filters": set(), **kwargs}
    return capture(lambda: _unorder_topic_response(get_topic(v2, slug, lang, **kwargs)))


def topic_contents(slug):
    """Topic.init and its direct attributes (what the topic page and the TOC builders read)."""
    t = _topic(slug)
    if t is None:
        return {"topic": None}
    return {
        "class": type(t).__name__,
        "contents": capture(t.contents),
        "contents_minify": capture(lambda: t.contents(minify=True)),
        "contents_html": capture(lambda: t.contents(with_html=True)),
        "contents_time_period": capture(lambda: t.contents(annotate_time_period=True)),
        "record": capture(lambda: t),
        **probe(
            primary_en=lambda: t.get_primary_title("en"),
            primary_he=lambda: t.get_primary_title("he"),
            primary_he_no_disambiguation=lambda: t.get_primary_title("he", with_disambiguation=False),
            titles_en=lambda: t.get_titles("en"),
            titles_all=lambda: t.get_titles(),
            title_is_transliteration=lambda: [
                t.title_is_transliteration(t.get_primary_title(lang), lang) for lang in ("en", "he")
            ],
            pools=lambda: t.get_pools(),
            types=lambda: t.get_types(),
            should_display=lambda: [t.should_display(), t.should_display(min_sources=3, textual_only=True)],
            num_text_sources=lambda: t.num_text_sources,
            total_sources=lambda: t.total_sources,
            has_description=lambda: t.has_description(),
            alt_ids=lambda: getattr(t, "alt_ids", None),
            properties=lambda: getattr(t, "properties", None),
            property_nli=lambda: t.get_property("enNliLink"),
            property_nli_full=lambda: t.get_property("enNliLink", value_only=False),
            is_author=lambda: type(t).is_author(slug) if hasattr(type(t), "is_author") else None,
            authored_indexes=lambda: (
                multiset(i.title for i in t.get_authored_indexes()) if hasattr(t, "get_authored_indexes") else None
            ),
            aggregated_urls=lambda: (
                t.get_aggregated_urls_for_authors_indexes()
                if hasattr(t, "get_aggregated_urls_for_authors_indexes")
                else None
            ),
            time_period=lambda: t.most_accurate_time_period() if hasattr(t, "most_accurate_time_period") else None,
            life_period=lambda: t.most_accurate_life_period() if hasattr(t, "most_accurate_life_period") else None,
            is_a_ancestors=lambda: multiset(x.slug for x in t.topics_by_link_type_recursively(linkType="is-a")),
            is_a_leaves=lambda: multiset(
                x.slug for x in t.topics_by_link_type_recursively(linkType="is-a", only_leaves=True)
            ),
            displays_under_reverse=lambda: multiset(
                x.slug for x in t.topics_by_link_type_recursively(linkType="displays-under", reverse=True, max_depth=2)
            ),
        ),
    }


def _link_contents(links):
    return multiset(
        link.contents()
        for link in links
        if not any(is_excluded(x) for x in (getattr(link, "toTopic", ""), getattr(link, "fromTopic", "")))
    )


def topic_links(slug):
    """Topic.link_set in its three forms, plus the link sets queried directly."""
    from sefaria.model.topic import IntraTopicLinkSet, RefTopicLinkSet

    t = _topic(slug)
    if t is None:
        return {"topic": None}
    return probe(
        intra=lambda: _link_contents(t.link_set(_class="intraTopic")),
        intra_count=lambda: t.link_set(_class="intraTopic").count(),
        intra_inverse_flags=lambda: multiset(
            [link.topic, link.linkType, link.get_is_inverse()] for link in t.link_set(_class="intraTopic")
        ),
        intra_is_a=lambda: _link_contents(t.link_set(_class="intraTopic", query_kwargs={"linkType": "is-a"})),
        ref=lambda: _link_contents(t.link_set(_class="refTopic")),
        ref_count=lambda: t.link_set(_class="refTopic").count(),
        ref_about=lambda: _link_contents(t.link_set(_class="refTopic", query_kwargs={"linkType": "about"})),
        ref_by_type=lambda: multiset(
            [k, v] for k, v in _group_count(t.link_set(_class="refTopic"), "linkType").items()
        ),
        ref_by_data_source=lambda: multiset(
            [k, v] for k, v in _group_count(t.link_set(_class="refTopic"), "dataSource").items()
        ),
        ref_non_sheet=lambda: _link_contents(t.get_ref_links(False)),
        ref_sheet_count=lambda: t.get_ref_links(True).count(),
        mixed=lambda: _link_contents(t.link_set(_class=None)),
        direct_intra_from=lambda: IntraTopicLinkSet({"fromTopic": slug}).count(),
        direct_intra_to=lambda: IntraTopicLinkSet({"toTopic": slug}).count(),
        direct_ref_to=lambda: RefTopicLinkSet({"toTopic": slug}).count(),
        direct_ref_limit=lambda: _link_contents(RefTopicLinkSet({"toTopic": slug}, limit=5, sort=[("_id", 1)])),
    )


def _group_count(link_set, attr):
    counts = {}
    for link in link_set:
        key = str(getattr(link, attr, None))
        counts[key] = counts.get(key, 0) + 1
    return counts


def topic_ref(tref):
    """Ref -> topics: Ref.topiclinkset, RefTopicLinkSet by expandedRefs, get_topics_for_ref, recommend_topics."""
    from sefaria.helper.topic import get_topics_for_ref, recommend_topics
    from sefaria.model.topic import RefTopicLinkSet

    def segment_refs():
        return [r.normal() for r in _ref(tref).all_segment_refs()]

    def by_expanded_refs():
        return _link_contents(RefTopicLinkSet({"expandedRefs": {"$in": segment_refs()}}))

    def serialized(lang, annotate):
        return multiset(get_topics_for_ref(tref, lang=lang, annotate=annotate))

    return probe(
        topiclinkset=lambda: _link_contents(_ref(tref).topiclinkset()),
        topiclinkset_count=lambda: _ref(tref).topiclinkset().count(),
        by_expanded_refs=by_expanded_refs,
        topics_for_ref_en=lambda: serialized("english", False),
        topics_for_ref_he=lambda: serialized("hebrew", False),
        topics_for_ref_annotated_en=lambda: serialized("english", True),
        topics_for_ref_annotated_he=lambda: serialized("hebrew", True),
        topics_for_ref_order_en=lambda: [
            [x["topic"], x["ref"] if "ref" in x else x.get("anchorRef")]
            for x in get_topics_for_ref(tref, lang="english")
        ],
        recommend=lambda: recommend_topics([tref]),
        distinct_topics=lambda: multiset(sorted({link.toTopic for link in _ref(tref).topiclinkset()})),
    )


BOOK_TOPIC_SUBJECTS = ["Genesis", "Berakhot", "Pesach Haggadah", "Rashi on Genesis", "Notabook"]


def topic_book(title):
    """get_topics_for_book: the book-level topics shown on a book's table-of-contents page (SSR panel props)."""
    from sefaria.helper.topic import get_topics_for_book

    # The views call it with annotate=True (reader/views.py:712, :2590). The un-annotated form raises KeyError today
    # (links carry no `title`): pinned too.
    return probe(
        annotated=lambda: get_topics_for_book(title, annotate=True),
        annotated_top_5=lambda: get_topics_for_book(title, annotate=True, n=5),
        plain=lambda: get_topics_for_book(title),
    )


LIBRARY_TOPIC_SUBJECTS = [
    "topic_toc",
    "topic_toc_json",
    "topic_toc_category_mapping",
    "topic_mapping",
    "topic_link_types",
    "topic_data_sources",
    "get_topic_link_type:is-a",
    "get_topic_link_type:displays-under",
    "get_topic_data_source:sefaria",
    "get_topic_data_source:aspaklaria",
    "get_all_topics:library:25",
    "get_all_topics:voices:25",
    "get_bulk_topics",
    "topic_set_counts",
    "topic_set_by_type",
    "load_by_title:Moses",
    "load_by_title:רש״י",
    "get_topic_by_parasha:Noach",
    "get_author_indexes:rashi",
    "get_author_indexes:moses",
    "get_author_indexes:no-such-topic",
    "ref_topic_link_stats",
]


def topic_library(name):
    """Library-level topic lookups (TOC, mappings, link types, data sources, sets)."""
    from sefaria.helper.topic import get_all_topics, get_author_indexes, get_bulk_topics, get_topic_by_parasha
    from sefaria.model.topic import (
        AuthorTopicSet,
        IntraTopicLinkSet,
        PersonTopicSet,
        RefTopicLinkSet,
        TopicDataSourceSet,
        TopicLinkTypeSet,
        TopicSet,
    )

    lib = _model().library
    kind, _, arg = name.partition(":")
    if kind == "topic_toc":
        return capture(lib.get_topic_toc)
    if kind == "topic_toc_json":
        return capture(lambda: json.loads(lib.get_topic_toc_json()))
    if kind == "topic_toc_category_mapping":
        return capture(lib.get_topic_toc_category_mapping)
    if kind == "topic_mapping":
        return capture(lib.get_topic_mapping)
    if kind == "topic_link_types":
        return capture(lambda: multiset(TopicLinkTypeSet()))
    if kind == "topic_data_sources":
        return capture(lambda: multiset(TopicDataSourceSet()))
    if kind == "get_topic_link_type":
        return capture(lambda: lib.get_topic_link_type(arg))
    if kind == "get_topic_data_source":
        return capture(lambda: lib.get_topic_data_source(arg))
    if kind == "get_all_topics":
        module, limit = arg.split(":")
        return capture(lambda: [t.slug for t in get_all_topics(limit=int(limit), active_module=module)])
    if kind == "get_bulk_topics":
        return capture(
            lambda: multiset(t.slug for t in get_bulk_topics(["moses", "rashi", "no-such-topic", "shabbat"]))
        )
    if kind == "topic_set_counts":
        return capture(
            lambda: {
                "topics": TopicSet().count(),
                "persons": PersonTopicSet().count(),
                "authors": AuthorTopicSet().count(),
                "intra_links": IntraTopicLinkSet().count(),
                "ref_links": RefTopicLinkSet().count(),
            }
        )
    if kind == "topic_set_by_type":
        return capture(lambda: multiset(t.slug for t in TopicSet({"subclass": "author", "numSources": {"$gt": 150}})))
    if kind == "load_by_title":
        return capture(lambda: [t.slug for t in TopicSet.load_by_title(arg)])
    if kind == "get_topic_by_parasha":
        return capture(lambda: get_topic_by_parasha(arg))
    if kind == "get_author_indexes":
        return capture(
            lambda: {
                "plain": get_author_indexes(arg),
                "full": get_author_indexes(arg, include_aggregations=True, include_descriptions=True),
            }
        )
    if kind == "ref_topic_link_stats":
        from sefaria.system.database import db

        def stats():
            return {
                "by_link_type": multiset(
                    [d["_id"], d["n"]]
                    for d in db.topic_links.aggregate(
                        [{"$match": {"class": "refTopic"}}, {"$group": {"_id": "$linkType", "n": {"$sum": 1}}}]
                    )
                ),
                "by_data_source": multiset(
                    [d["_id"], d["n"]]
                    for d in db.topic_links.aggregate(
                        [{"$match": {"class": "refTopic"}}, {"$group": {"_id": "$dataSource", "n": {"$sum": 1}}}]
                    )
                ),
            }

        return capture(stats)
    raise KeyError(name)


# ---------------------------------------------------------------------------------------------------------
# Registry: case name -> (callable, subjects)
# ---------------------------------------------------------------------------------------------------------

CASES = {
    "index.contents": (index_contents, INDEX_SUBJECTS),
    "index.toc": (index_toc, INDEX_SUBJECTS),
    "index.metadata": (index_metadata, INDEX_SUBJECTS),
    "index.nodes": (index_nodes, INDEX_SUBJECTS),
    "index.alt_structs": (index_alt_structs, INDEX_SUBJECTS),
    "index.refs": (index_refs, INDEX_SUBJECTS),
    "index.versions": (index_versions, INDEX_SUBJECTS),
    "index.version_texts": (index_version_texts, INDEX_SUBJECTS),
    "index.vstate": (index_vstate, INDEX_SUBJECTS),
    "ref.parse": (ref_parse, REF_SUBJECTS),
    "ref.derive": (ref_derive, REF_SUBJECTS),
    "ref.navigation": (ref_navigation, REF_SUBJECTS),
    "ref.versions": (ref_versions, REF_SUBJECTS),
    "ref.text": (ref_text, TEXT_REF_SUBJECTS),
    "ref.text_by_version": (ref_text_by_version, HEAVY_REF_SUBJECTS),
    "ref.legacy_text": (ref_legacy_text, HEAVY_REF_SUBJECTS),
    "ref.links": (ref_links, HEAVY_REF_SUBJECTS),
    "ref.alts": (ref_alts, TEXT_REF_SUBJECTS),
    "ref.text_request_adapter": (ref_adapter, ADAPTER_SUBJECTS),
    "library": (library_call, LIBRARY_SUBJECTS),
    "schema.address_type": (address_type, ADDRESS_TYPES),
    "topic.get_topic": (topic_get_topic, TOPIC_API_SUBJECTS),
    "topic.contents": (topic_contents, TOPIC_SUBJECTS),
    "topic.links": (topic_links, TOPIC_SUBJECTS),
    "topic.ref": (topic_ref, TOPIC_REF_SUBJECTS),
    "topic.book": (topic_book, BOOK_TOPIC_SUBJECTS),
    "topic.library": (topic_library, LIBRARY_TOPIC_SUBJECTS),
}


def all_cases():
    """[(case name, subject)] in a stable order."""
    return [(name, subject) for name, (_, subjects) in CASES.items() for subject in subjects]
