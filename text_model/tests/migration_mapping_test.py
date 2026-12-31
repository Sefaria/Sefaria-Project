"""Unit tests on small synthetic inputs for the tricky mappings of the loaders: schema walking (complex and nested
schemas, duplicate keys, dictionary nodes), node levels and address types, depth-3 commentary content with index
offsets, alt-structure numbering, displayed sections, edition grouping, and COPY value encoding.

No database and no Mongo: the loaders' pure functions are called with a stand-in context."""

from datetime import datetime

import pytest

from text_model.migration import editions, refnodes, structures, texts
from text_model.migration.base import Json, Range, copy_value
from text_model.migration.refs import displayed
from text_model.migration.schema_walk import walk_schema
from text_model.tests.migration_helpers import FakeCtx, FakeIds

# ---------------------------------------------------------------------------------------------------------------------
# schema walking
# ---------------------------------------------------------------------------------------------------------------------

COMPLEX = {
    "key": "Book",
    "titles": [{"lang": "en", "text": "Book", "primary": True}],
    "nodes": [
        {
            "nodeType": "JaggedArrayNode",
            "key": "Introduction",
            "depth": 1,
            "addressTypes": ["Integer"],
            "sectionNames": ["Paragraph"],
        },
        {
            "nodeType": "SchemaNode",
            "key": "Part",
            "nodes": [
                {
                    "nodeType": "JaggedArrayNode",
                    "key": "default",
                    "default": True,
                    "depth": 2,
                    "addressTypes": ["Perek", "Pasuk"],
                    "sectionNames": ["Chapter", "Verse"],
                },
                {
                    "nodeType": "JaggedArrayNode",
                    "key": "Kaddish",
                    "depth": 1,
                    "addressTypes": ["Integer"],
                    "sectionNames": ["Line"],
                },
                {
                    "nodeType": "JaggedArrayNode",
                    "key": "Kaddish",
                    "depth": 1,
                    "addressTypes": ["Integer"],
                    "sectionNames": ["Line"],
                },
            ],
        },
        {"nodeType": "DictionaryNode", "lexiconName": "Lex", "firstWord": "a", "lastWord": "b", "headwordMap": []},
        {"nodeType": "Mystery", "key": "x"},
    ],
}


def test_walk_schema_preorder_paths_and_kinds():
    problems = []
    nodes = walk_schema("Book", COMPLEX, lambda c, k, d: problems.append(c))
    assert [n.path for n in nodes] == [
        "Book",
        "Book/Introduction",
        "Book/Part",
        "Book/Part/default",
        "Book/Part/Kaddish",
        "Book/Part/Kaddish#2",
        "Book/#pos2",
    ]
    assert [n.kind for n in nodes] == [
        "schema",
        "jagged_array",
        "schema",
        "jagged_array",
        "jagged_array",
        "jagged_array",
        "dictionary",
    ]
    assert [n.order for n in nodes] == list(range(7))
    dup = nodes[5]
    assert dup.duplicate_of == "Kaddish" and dup.content_key == "Kaddish" and dup.key == "Kaddish#2"
    assert nodes[3].content_path == ("Part", "default")
    assert sorted(problems) == ["duplicate_sibling_key", "unknown_node_type"]


def test_jagged_rows_levels_address_types_and_depth_mismatch(monkeypatch):
    ids = FakeIds({("section_name", "Chapter"): 1, ("section_name", "Verse"): 2})
    ctx = FakeCtx(ids)
    rows = structures.WorkRows()
    structures.jagged_rows(
        ctx,
        rows,
        {
            "depth": 2,
            "addressTypes": ["Perek", "Pasuk"],
            "sectionNames": ["Chapter", "Verse"],
            "referenceableSections": [True, False],
        },
        "k",
        7,
    )
    assert rows.levels == [(7, 0, "Perek", 1, True), (7, 1, "Pasuk", 2, False)]
    rows = structures.WorkRows()
    structures.jagged_rows(
        ctx, rows, {"depth": 3, "addressTypes": ["Perek", "Bogus"], "sectionNames": ["Chapter", "Verse"]}, "k2", 8
    )
    assert rows.levels == [(8, 0, "Perek", 1, None)]
    assert ctx.codes()["depth_mismatch"] == 1 and ctx.codes()["unknown_address_type"] == 1


def test_referenceability_mapping():
    ctx = FakeCtx()
    assert structures.referenceability(ctx, {"referenceable": "optional"}, "k", "n") == "optional"
    assert structures.referenceability(ctx, {"referenceable": True}, "k", "n") == "true"
    assert structures.referenceability(ctx, {"isMapReferenceable": False}, "k", "n") == "false"
    assert structures.referenceability(ctx, {"referenceable": "maybe"}, "k", "n") is None
    assert ctx.codes()["unknown_referenceable"] == 1


def test_match_templates_and_mutations_closed_sets():
    ctx = FakeCtx(FakeIds({("term", "Bereshit"): 5}))
    rows = structures.WorkRows()
    raw = {
        "sharedTitle": "Bereshit",
        "match_templates": [
            {"term_slugs": ["a", "b"], "scope": "alone"},
            {"term_slugs": ["a", "zzz"]},
            {"term_slugs": ["a"], "scope": "combined"},
        ],
        "ref_resolver_context_mutations": [{"op": "swap", "input_terms": ["a"], "output_terms": ["b"]}, {"op": "drop"}],
    }
    structures.node_common(ctx, rows, raw, "k", 1, 2, None, 0, "schema", "key", "node", {"a", "b"})
    assert rows.templates == [(1, 0, "alone", ["a", "b"])]
    assert rows.mutations == [(1, 0, "swap", ["a"], ["b"])]
    assert rows.nodes[0][7] == 5
    assert ctx.codes() == {"match_template_unknown_linker_term": 1, "unknown_match_scope": 1, "bad_context_mutation": 1}


# ---------------------------------------------------------------------------------------------------------------------
# depth-3 content, index offsets, displayed numbers
# ---------------------------------------------------------------------------------------------------------------------


def test_walk_ja_depth_three_commentary():
    ctx, out, stats = FakeCtx(), [], __import__("collections").Counter()
    content = [[["a", "", "  "], []], [[], ["b", "c"]], [["too", ["deep"]]], "shallow", [0, None]]
    texts.walk_ja(ctx, content, 3, (), out, "k", stats)
    # a string where a section belongs is kept at its own (shorter) position (complete-model.md Decided 54)
    assert out == [((0, 0, 0), "a"), ((1, 1, 0), "b"), ((1, 1, 1), "c"), ((2, 0, 0), "too"), ((3,), "shallow")]
    assert stats["empty_placeholders"] == 3 and stats["whitespace_only_strings"] == 1
    assert stats["strings_above_segment_level"] == 1
    assert ctx.codes() == {"content_deeper_than_depth": 1, "string_above_segment_level_kept": 1}


def test_offsets_displayed_numbers_and_refs_agree():
    ctx = FakeCtx()
    offsets = {"2": [0, 2, 13]}
    # chapter index 1 (chapter 2), paragraph index 0 -> displayed 2:3
    assert [a + 1 + texts.offset_for(ctx, offsets, lv, (1, 0)[:lv], "k") for lv, a in enumerate((1, 0))] == [2, 3]
    # Sefaria Ref.sections count array positions; the resolver converts them to displayed numbers
    assert displayed((2, 1), offsets) == (2, 3)
    assert displayed((3, 5), offsets) == (3, 18)
    assert displayed((1, 1), None) == (1, 1)
    assert texts.offset_for(ctx, offsets, 1, (7,), "k") == 0
    assert ctx.codes()["index_offset_missing"] == 1


def test_ordinal_orders_nodes_then_segments():
    a = structures.ordinal(1, 5)
    b = structures.ordinal(1, 6)
    c = structures.ordinal(2, 1)
    assert a < b < c and b - a == structures.ORDINAL_STEP


# ---------------------------------------------------------------------------------------------------------------------
# alternative structures
# ---------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "k", "expected"),
    [
        ({"addressTypes": ["Integer"]}, 0, 1),
        ({"addressTypes": ["Integer"], "startingAddress": 56}, 2, 58),
        ({"addressTypes": ["Talmud"], "startingAddress": "2a"}, 1, 4),
        ({"addressTypes": ["Integer"], "skipped_addresses": [3, 4]}, 2, 4),  # one bisect, as Sefaria does
        ({"addressTypes": ["Integer"], "addresses": [62, 64, 73]}, 1, 64),
    ],
)
def test_alt_child_address_number(raw, k, expected):
    assert refnodes.address_number(FakeCtx(), raw, k, "key") == expected


def test_alt_structure_rows_expand_children_and_skip_empty_items():
    ctx = FakeCtx(FakeIds())
    rows = structures.WorkRows()
    idx = {
        "alt_structs": {
            "Parasha": {
                "nodes": [
                    {
                        "nodeType": "ArrayMapNode",
                        "depth": 1,
                        "wholeRef": "X 1:1-3:4",
                        "addressTypes": ["Aliyah"],
                        "sectionNames": ["Aliyah"],
                        "refs": ["X 1:1-1:5", "", "X 2:1-3:4"],
                        "titles": [{"lang": "en", "text": "One", "primary": True}],
                        "referenceableSections": [False],
                    },
                    {
                        "nodeType": "ArrayMapNode",
                        "depth": 0,
                        "wholeRef": "X 4",
                        "includeSections": "true",
                        "titles": [{"lang": "en", "text": "Two", "primary": True}],
                    },
                ]
            }
        },
        "exclude_structs": ["Parasha", "Nope"],
    }
    structures.alt_structure_rows(ctx, "X", idx, 1, rows, set())
    kinds = [(n[4], n[2] is None, n[3], n[9]) for n in rows.nodes]
    # root grouping (schema), leaf (reference) with 2 numbered children (positions 0 and 2), depth-0 leaf
    assert kinds == [
        ("schema", True, 0, None),
        ("reference", False, 0, None),
        ("reference", False, 0, "false"),
        ("reference", False, 2, "false"),
        ("reference", False, 1, None),
    ]
    assert rows.structures[0][2:] == ("Parasha", "organizational", False, True, 1)
    assert ctx.codes()["exclude_struct_unknown"] == 1


# ---------------------------------------------------------------------------------------------------------------------
# dictionaries
# ---------------------------------------------------------------------------------------------------------------------


def test_dictionary_segment_count_uses_the_lexicon_renderer():
    from sefaria.model.lexicon import LexiconEntrySubClassMapping

    cls = LexiconEntrySubClassMapping.class_factory("Ben Yehuda Dictionary")
    doc = {
        "headword": "אב",
        "parent_lexicon": "Ben Yehuda Dictionary",
        "rid": "1",
        "content": {"definition": ["<p>one</p>", "<p>two</p>", "<p>three</p>"]},
    }
    ctx = FakeCtx()
    assert structures.entry_segments(ctx, cls, doc, "אב") == 3
    assert structures.entry_segments(ctx, cls, {**doc, "content": {"definition": []}}, "x") == 1
    assert structures.entry_segments(ctx, cls, {"headword": "y"}, "y") is None
    assert ctx.codes()["segment_count_failed"] == 1


# ---------------------------------------------------------------------------------------------------------------------
# editions
# ---------------------------------------------------------------------------------------------------------------------


def _v(i, title, vt, lang="he", **kw):
    return {
        "_id": f"id{i}",
        "title": title,
        "versionTitle": vt,
        "language": "he" if lang == "he" else "en",
        "actualLanguage": lang,
        "direction": "rtl" if lang == "he" else "ltr",
        **kw,
    }


INDEX_DOCS = {t: {"title": t, "categories": ["Cat", t]} for t in "ABCDEFG"}


def test_edition_rules_named_publication_generic_and_unreviewed():
    versions = [
        _v(1, "A", "Vilna Press 1880", versionSource="http://x/1"),
        _v(2, "B", "Vilna Press 1880", versionSource="http://x/2"),
        _v(3, "A", "Wikisource", versionSource="http://w/a"),
        _v(4, "B", "Wikisource", versionSource="http://w/a/"),  # same specific URL: joined
        _v(5, "C", "Wikisource", versionSource="http://other/c"),
        _v(6, "A", "Sefaria Community Translation", "en"),
        _v(7, "B", "Sefaria Community Translation", "en"),
        _v(8, "D", "Brand New Title"),
        _v(9, "E", "Brand New Title"),
    ]
    problems = []
    reviewed = {"he|Vilna Press 1880"}
    eds = editions.group_versions(versions, INDEX_DOCS, reviewed, None, lambda *a: problems.append(a[0]))
    keys = sorted((e["key"], len(e["versions"])) for e in eds)
    assert ("he|Vilna Press 1880", 2) in keys  # reviewed named publication: one edition
    assert ("en|Sefaria Community Translation", 2) in keys  # owner ruling 3: one edition per language
    wiki = [k for k in keys if k[0].startswith("he|Wikisource")]
    assert sorted(n for _, n in wiki) == [1, 2]  # family split, joined by the shared URL
    assert sorted(k for k, _ in keys if "Brand New" in k) == ["he|Brand New Title|work=D", "he|Brand New Title|work=E"]
    assert problems == ["edition_group_not_reviewed"]


def test_edition_values_majority_overrides_and_missing_flag():
    vs = [
        _v(1, "A", "T", versionSource="https://site.org/x", license="PD", digitizedBySefaria=True),
        _v(2, "B", "T", versionSource="http://www.site.org/x/", license="PD", digitizedBySefaria=True),
        _v(3, "C", "T", versionSource="https://other.org", license="PD"),
        _v(4, "D", "T", versionSource="https://site.org/x", license=""),
    ]
    values, overrides = editions.edition_values(vs)
    assert values["origin_url"] == "https://site.org/x"  # majority, most common spelling (URL noise ignored)
    assert values["license"] == "PD"
    assert overrides["id3"] == {"origin_url": "https://other.org"}
    assert overrides["id4"] == {"license": ""}  # explicit "no value"
    assert "origin_url" not in overrides["id2"]  # a spelling variant of the edition URL inherits
    # ruling 6: a missing digitized flag stays missing: the edition holds none, the works with a value carry it
    assert values["is_digitized_by_sefaria"] is None
    assert overrides["id1"] == {"is_digitized_by_sefaria": True} and "is_digitized_by_sefaria" not in overrides["id3"]


def test_german_mishnah_rule_changes_only_translation_tractates():
    vt = editions.GERMAN_MISHNAH_RULE["versionTitle"]
    nli = "https://www.nli.org.il/he/books/NNL_ALEPH002378149/NLI"
    url = editions.GERMAN_MISHNAH_RULE["translation_url"]
    tractate = {"title": "Mishnah Berakhot", "versionTitle": vt, "versionSource": nli}
    commentary = {"title": "German Commentary on Mishnah Berakhot", "versionTitle": vt, "versionSource": nli}
    spelled = {"title": "Mishnah Peah", "versionTitle": vt, "versionSource": url + "/"}
    assert editions.apply_owner_value_rules(tractate) == [("versionSource", nli, url, "german_mishnah_translation_url")]
    assert tractate["versionSource"] == url
    assert editions.apply_owner_value_rules(commentary) == [] and commentary["versionSource"] == nli
    assert editions.apply_owner_value_rules(spelled) == [] and spelled["versionSource"] == url + "/"


# ---------------------------------------------------------------------------------------------------------------------
# COPY encoding
# ---------------------------------------------------------------------------------------------------------------------


def test_copy_value_encoding():
    assert copy_value(None) == "\\N"
    assert copy_value(True) == "t"
    assert copy_value("a\tb\nc\\d") == "a\\tb\\nc\\\\d"
    assert copy_value([1, 2]) == "{1,2}"
    assert copy_value(['a"b', "c\\d", None]) == '{"a\\\\"b","c\\\\\\\\d",NULL}'
    assert copy_value({"k": "א\n"}) == '{"k": "א\\\\n"}'
    assert copy_value(Json(["x"])) == '["x"]'
    assert copy_value(Range(3, 9)) == "[3,9]"
    assert copy_value(datetime(2026, 1, 2, 3, 4, 5)) == "2026-01-02T03:04:05+00:00"


# ---------------------------------------------------------------------------------------------------------------------
# dibbur hamatchil candidates (owner rulings of 2026-11-26)
# ---------------------------------------------------------------------------------------------------------------------


def test_is_commentary_from_index_data():
    from text_model.migration.dh_candidates import is_commentary

    assert is_commentary({"dependence": "commentary"}) == ["dependence"]
    assert is_commentary({"dependence": "Midrash", "base_text_titles": ["Esther"]}) == ["base_text_titles"]
    assert is_commentary({"categories": ["Tanakh", "Modern Commentary on Tanakh"]}) == ["category"]
    assert is_commentary({"categories": ["Mishnah", "Acharonim on Mishnah", "X"]}) == ["category"]
    assert is_commentary({"dependence": "Targum", "base_text_titles": ["Genesis"]}) == []
    assert is_commentary({"categories": ["Chasidut", "Early Works"]}) == []


def test_bucket_rules():
    from text_model.migration.dh_candidates import classify, classify_dash

    assert classify(60, 5, 100) and not classify(40, 0, 100) and not classify(60, 25, 100)
    assert classify_dash(10, 60, 100) and not classify_dash(25, 60, 100) and not classify_dash(0, 40, 100)


def test_dash_split_renders_bold_and_keeps_the_body():
    from text_model.markup import EditionRules, render
    from text_model.migration.dh_candidates import dash_pair, dash_split, is_expected_dash_bold

    src = "ויאמר משה - פירוש <i>יפה</i> מאד"
    assert dash_pair(src) == ("", " - ")
    assert dash_split(src, EditionRules(None, None)) is None  # the library default pair does not fit
    rules = EditionRules("", " - ")
    parsed = dash_split(src, rules)
    assert parsed.dibbur_hamatchil == "ויאמר משה" and parsed.plain_text == "פירוש יפה מאד"
    out = render(parsed, edition_rules=rules)
    assert out == "<b>ויאמר משה</b> - פירוש <i>יפה</i> מאד"
    assert is_expected_dash_bold(src, out) and not is_expected_dash_bold(src, out + "x")
    assert dash_pair("<b>x</b> - y") is None and dash_pair("a &amp; b - c") is None


def test_source_html_undoes_the_dash_bold_for_offsets():
    from text_model.markup import EditionRules, parse
    from text_model.migration.dh_candidates import dash_split, source_html

    src = "ויאמר משה - פירוש <i>יפה</i>"
    rules = EditionRules("", " - ")
    assert source_html(dash_split(src, rules), rules) == (src, len("ויאמר משה - "))
    bold_rules = EditionRules(".", " ")
    p = parse("<b>א.</b> ב", is_commentary_candidate=True, edition_rules=bold_rules)
    assert source_html(p, bold_rules) == ("<b>א.</b> ב", len("<b>א.</b> "))


class PlacementCtx(FakeCtx):
    """FakeCtx whose execute() answers the placement queries of refnodes.widen_first_segment_leaves."""

    def __init__(self, placements):
        super().__init__()
        self.placements = placements  # (chunk_id, node_id, address tuple, ordinal), all in structure 1

    def execute(self, sql, params=None):
        if "DISTINCT ON" in sql:
            ends = {}
            for cid, nid, addr, _ in sorted(self.placements, key=lambda p: p[3]):
                if nid == params[1]:
                    ends[addr[:-1]] = cid
            return [(list(sec), cid) for sec, cid in ends.items()]
        if "chunk_id = ANY" in sql:
            return [(c, n, list(a)) for c, n, a, _ in self.placements if c in params[1]]
        if "SELECT DISTINCT node_id" in sql:
            return list({(n,) for c, n, _, _ in self.placements if c in params[1:]})
        raise AssertionError(sql)


def _leaf(i, chunk):
    t = {"target_structure_id": 1, "start": chunk, "end": chunk, "target_node_id": None}
    return ("S", i, f"W|@S|{i}", f"ref {i}", t)


def test_first_segment_leaves_cover_their_section():
    # depth-2 node 7: sections 1 (chunks 10, 11) and 2 (chunk 12); leaves point at 10 and 12
    ctx = PlacementCtx([(10, 7, (1, 1), 1), (11, 7, (1, 2), 2), (12, 7, (2, 1), 3)])
    rows = [(100, 1, 10, 10, None, None, None, False), (101, 1, 12, 12, None, None, None, False)]
    refnodes.widen_first_segment_leaves(ctx, rows, [_leaf(0, 10), _leaf(1, 12)])
    assert rows[0][2:4] == (10, 11)  # start kept, end = the section's last chunk
    assert rows[1][2:4] == (12, 12)
    assert ctx.codes()["alt_first_segment_leaves_cover_section"] == 1


def test_first_segment_rule_skips_per_comment_and_mixed_structures():
    # depth 3 (Tosafot Rabbi Akiva Eiger pattern): 1:1:1 and 1:2:1 are comments, not sections
    deep = PlacementCtx([(10, 7, (1, 1, 1), 1), (11, 7, (1, 1, 2), 2), (12, 7, (1, 2, 1), 3)])
    rows = [(100, 1, 10, 10, None, None, None, False), (101, 1, 12, 12, None, None, None, False)]
    refnodes.widen_first_segment_leaves(deep, rows, [_leaf(0, 10), _leaf(1, 12)])
    assert rows[0][3] == 10 and not deep.problems
    # depth 2 but one leaf names a later segment (1:2): the group does not qualify
    mixed = PlacementCtx([(10, 7, (1, 1), 1), (11, 7, (1, 2), 2), (12, 7, (2, 1), 3), (13, 7, (2, 2), 4)])
    rows = [(100, 1, 10, 10, None, None, None, False), (101, 1, 11, 11, None, None, None, False)]
    refnodes.widen_first_segment_leaves(mixed, rows, [_leaf(0, 10), _leaf(1, 11)])
    assert rows[0][3] == 10 and not mixed.problems


class FakePlacements:
    """The part of RefResolver that refnodes reads: a node's placements in reading order, and spans of them."""

    def __init__(self, placements):
        self._sorted = {}
        for chunk, node, address, ordinal in sorted(placements, key=lambda p: p[3]):
            self._sorted.setdefault(node, []).append((address, chunk, ordinal))

    def placements(self, node_id):
        return {a: (c, o) for a, c, o in self._sorted.get(node_id, [])}

    def _span(self, node_id, lo, hi):
        inside = [p for p in self._sorted.get(node_id, []) if lo <= p[0] <= hi]
        return (inside[0], inside[-1]) if inside else None


def _entry(node, start, end, chunk_start, chunk_end):
    return {
        "target_structure_id": 1,
        "target_node_id": node,
        "start_address": start,
        "end_address": end,
        "start": chunk_start,
        "end": chunk_end,
        "lo": None,
        "hi": None,
    }


def test_start_only_items_cover_up_to_the_next_items_address():
    """Decided 49 with the addresses of Decided 52: item k covers its address up to (not including) item k+1's start;
    an item whose own segment has no text starts at the next chunk; the last ends at the leaf's end address."""
    # node 7: 1:1 1:2 (1:3 empty) 1:4 1:5 2:1
    resolver = FakePlacements([(10, 7, (1, 1), 1), (11, 7, (1, 2), 2), (13, 7, (1, 4), 4), (14, 7, (1, 5), 5),
                               (20, 7, (2, 1), 6)])  # fmt: skip
    leaf = _entry(7, [1, 1], [1, 5], 10, 14)
    items = [
        _entry(7, [1, 1], [1, 1], 10, 10),
        _entry(7, [1, 3], [1, 3], None, None),
        _entry(7, [1, 5], [1, 5], 14, 14),
    ]
    rows = [refnodes.entry_row(100 + i, t, i + 1) for i, t in enumerate(items)]
    ctx = FakeCtx()
    refnodes.set_start_only_ranges(ctx, resolver, rows, list(enumerate(items)), leaf, "W|@Daf|0", "W 1:1-1:5")
    assert [r[2:4] for r in rows] == [(10, 11), (13, 13), (14, 14)]  # 2:1 is outside the leaf
    assert [r[10:12] for r in rows] == [([1, 1], [1, 1]), ([1, 3], [1, 3]), ([1, 5], [1, 5])]  # written, unchanged
    assert not ctx.problems
    refnodes.check_ranges(ctx, resolver, "W", rows, start_only_rows={0, 1, 2}, widened=set())
    # the addresses resolve to one segment (or none); the computed ranges are explained by the start-only ruling
    assert [p[2]["category"] for p in ctx.problems] == ["start_only_item", "start_only_item"]


def test_check_ranges_flags_an_unexplained_difference_and_skips_whole_nodes():
    resolver = FakePlacements([(10, 7, (1, 1), 1), (11, 7, (1, 2), 2), (12, 7, (2, 1), 3)])
    rows = [
        refnodes.entry_row(100, _entry(7, [1], [1], 10, 11)),  # section 1: as resolved
        refnodes.entry_row(101, _entry(7, [1], [2], 10, 11)),  # sections 1-2 but stored without 2:1
        refnodes.entry_row(102, _entry(7, [3], [3], None, None)),  # no text: nothing to resolve to, nothing stored
        refnodes.entry_row(103, _entry(7, None, None, 10, 12)),  # whole node: not checked
    ]
    ctx = FakeCtx()
    refnodes.check_ranges(ctx, resolver, "W", rows, start_only_rows=set(), widened=set())
    assert [(p[0], p[1], p[2]["category"]) for p in ctx.problems] == [
        ("alt_addresses_differ_from_range", "W|node:101", "unexplained")
    ]
    assert ctx.stats["alt_ranges_checked"] == 3


class FakeResolver:
    def __init__(self, resolved):
        self.resolved = resolved

    def resolve(self, tref):
        return self.resolved[tref]


def test_target_keeps_entries_without_text():
    """Decided 52: a ref that names a node but has no text inside it is an entry with addresses and no chunks
    (problem `alt_range_without_text`, info); a ref that names no node is still `alt_ref_unresolved`."""
    from text_model.migration.refs import Resolved

    resolver = FakeResolver(
        {
            "W 3-4": Resolved("unresolved", "W 3-4", "range_has_no_text", 1, 1, 7, sections=(3,), to_sections=(4,)),
            "W 1:2": Resolved("chunk", "W 1:2", None, 1, 1, 7, chunk_id=11, sections=(1, 2), to_sections=(1, 2)),
            "Nowhere 1": Resolved("unresolved", "Nowhere 1", "work_not_migrated"),
        }
    )
    ctx = FakeCtx()
    empty = refnodes.target(ctx, resolver, "W 3-4", "k1")
    assert (empty["target_node_id"], empty["start_address"], empty["end_address"]) == (7, [3], [4])
    assert empty["start"] is None
    one = refnodes.target(ctx, resolver, "W 1:2", "k2")
    assert (one["start_address"], one["end_address"], one["start"], one["end"]) == ([1, 2], [1, 2], 11, 11)
    assert refnodes.target(ctx, resolver, "Nowhere 1", "k3") is None
    assert [(p[0], p[4]) for p in ctx.problems] == [("alt_range_without_text", "info"), ("alt_ref_unresolved", "error")]


def test_dh_pair_resolution_order_is_shared_by_split_render_and_source():
    """One order (owner ruling 2026-11-26): book override, then edition, then library default; the parser's split,
    render and the offsets' source HTML all read the pair through EditionRules.for_work + resolve_dh_pair."""
    from text_model.markup import parse, render
    from text_model.markup.model import EditionRules, resolve_dh_pair
    from text_model.migration.dh_candidates import source_html

    assert resolve_dh_pair(EditionRules.for_work(None, None)) == (".", " ")
    assert resolve_dh_pair(EditionRules.for_work(":", " ")) == (":", " ")
    assert resolve_dh_pair(EditionRules.for_work(":", " ", "", " ")) == ("", " ")
    book = EditionRules.for_work("", " - ", "", " ")  # edition is dash-form, this book is bold-form
    html = "<b>dh</b> body"
    p = parse(html, is_commentary_candidate=True, edition_rules=book)
    assert p.dibbur_hamatchil == "dh"
    assert render(p, edition_rules=book) == html
    assert source_html(p, book) == (html, len("<b>dh</b> "))
    # under the edition's pair alone the bold string does not fit and stays whole
    edition_only = EditionRules.for_work("", " - ")
    assert parse(html, is_commentary_candidate=True, edition_rules=edition_only).dibbur_hamatchil is None
