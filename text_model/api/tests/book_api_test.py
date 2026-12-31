"""`/api/tm/book/<title>` and `/api/tm/book-meta/<title>` against the old endpoints, in one process on Postgres.

    SEFARIA_TEXT_BACKEND=postgres python -m pytest text_model/api/tests/book_api_test.py -q -p no:cacheprovider

The truth is what the OLD endpoints answer (Django's test client): `/api/v2/index/<title>?with_content_counts=1&
with_related_topics=1` (the request reader-next makes) and `/api/v2/raw/index/<title>`. The table of contents is
checked by deriving, from the old answer's schema and content counts, the refs the reader's old code links to
(`old_structures`, the rules of reader-next's `src/lib/toc/model.ts`) and comparing them with the refs of the resolved
tree. Labels and the reader's whole model are compared by reader-next's own live test. Nothing is written.
"""

import json

import pytest

pytestmark = pytest.mark.django_db

# The books of reader-next/fixtures/api/manifest.json (one per book type) and the edge cases of the brief.
TITLES = [
    "Genesis",  # Torah: the Parasha alternate structure
    "Psalms",
    "Isaiah",
    "Song of Songs",
    "Onkelos Genesis",
    "Berakhot",  # Talmud: the schema is excluded, Chapters is the default structure
    "Jerusalem Talmud Berakhot",
    "Mishnah Berakhot",
    "Tosefta Berakhot",
    "Pirkei Avot",
    "Rashi on Genesis",  # depth 3
    "Rashi on Berakhot",  # depth 3 over dafs, with an alternate structure that lists sections
    "Tosafot on Berakhot",
    "Ramban on Genesis",
    "Mishneh Torah, Foundations of the Torah",
    "Shulchan Arukh, Orach Chayim",
    "Mishnah Berurah",
    "Kitzur Shulchan Arukh",
    "Arukh HaShulchan",
    "Siddur Ashkenaz",  # a deep complex schema
    "Pesach Haggadah",
    "Zohar",  # complex, two large alternate structures
    "Sefer Yetzirah",
    "Bereshit Rabbah",
    "Sefer HaChinukh",
    "Guide for the Perplexed",
    "Kuzari",
    "Teshuvot haRashba part I",
    "Ben Sira",
    "On the Account of the World's Creation",
    "Peri Megadim on Orach Chayim",
    "Jastrow",  # a dictionary
    "Amudei Yerushalayim on Jerusalem Talmud Berakhot",  # depth 4 with toc_zoom
    "Talmud Eser HaSefirot",  # index_offsets_by_depth at the first level
    "Orot HaKodesh",  # depth 4
]

OLD_PARAMS = {"with_content_counts": "1", "with_related_topics": "1"}


def path_of(title):
    return title.replace(" ", "_")


@pytest.fixture(scope="module")
def answers(api):
    """title -> (old answer, new answer), asked once per module."""
    cache = {}

    def get(title):
        if title not in cache:
            old_status, old = api.get(f"/api/v2/index/{path_of(title)}", **OLD_PARAMS)
            new_status, new = api.get(f"/api/tm/book/{path_of(title)}")
            assert (old_status, new_status) == (200, 200), (title, old_status, new_status, new)
            assert "error" not in old, old
            cache[title] = (old, new)
        return cache[title]

    return get


# ---------------------------------------------------------------------------------------------------------------------
# the refs the old client links to, from the old answer
# ---------------------------------------------------------------------------------------------------------------------


def _empty(count):
    if isinstance(count, list):
        return all(_empty(c) for c in count)
    return not count


def _terminal(count):
    if not isinstance(count, list):
        return ""
    for i, c in enumerate(count):
        if not _empty(c):
            return f":{i + 1}{_terminal(c)}"
    return ":"


def _address(kind, i):
    if kind in ("Talmud", "Folio"):
        sides = "ab" if kind == "Talmud" else "abcd"
        return f"{i // len(sides) + 1}{sides[i % len(sides)]}"
    if kind == "Year":
        return str(i + 1241)
    return str(i + 1)


def _jagged_refs(node, ref_path):
    depth = node.get("depth", 1)
    kinds = node.get("addressTypes") or ["Integer"]
    counts = node.get("content_counts", [])
    offset = (node.get("index_offsets_by_depth") or {}).get("1")
    offset = offset if isinstance(offset, int) else 0
    zoom = node["toc_zoom"] - 1 if node.get("toc_zoom") is not None else 0
    out = []

    def walk(counts, level, base, remaining):
        if remaining > 2:
            for i, count in enumerate(counts if isinstance(counts, list) else []):
                if not _empty(count):
                    walk(count, level + 1, f"{base}{':' if level else ' '}{_address(kinds[level], i)}", remaining - 1)
            return
        if depth == 1 and isinstance(counts, int):
            counts = [1] * counts
        for i, count in enumerate(counts if isinstance(counts, list) else []):
            if not _empty(count):
                label = _address(kinds[level], i + (offset if level == 0 else 0))
                out.append(f"{base}{':' if level else ' '}{label}{_terminal(count)}")

    walk(counts, 0, ref_path, depth - zoom)
    return out


def _old_refs(node, ref_path, out, root=False):
    """Every ref the old table of contents links to under `node`, in order."""
    kind = node.get("nodeType")
    if "nodes" not in node:
        if kind == "ArrayMapNode":
            if node.get("refs") and node.get("includeSections", True):
                out.extend(r for r in node["refs"] if r)
            else:
                out.append(node["wholeRef"])
        elif kind == "DictionaryNode":
            out.extend(ref for _, ref in node.get("headwordMap") or [])
        elif kind == "JaggedArrayNode":
            if not root and node.get("depth") == 1 and not node.get("default"):
                out.append(ref_path)
            else:
                out.extend(_jagged_refs(node, ref_path))
        return
    for child in node["nodes"]:
        path = (
            ref_path
            if child.get("default") or child.get("nodeType") == "ArrayMapNode"
            else f"{ref_path}, {child['title']}"
        )
        _old_refs(child, path, out)


def _link_refs(links):
    """The refs of a list of links; a run `[label, base, number, count]` stands for `count` consecutive numbers."""
    for link in links:
        if len(link) == 4:
            _label, base, number, count = link
            assert count >= 2
            yield from (f"{base}{number + j}" for j in range(count))
        else:
            yield link[-1]


def _new_refs(item, out):
    """Every ref of a resolved node, in order."""
    kind = item["t"]
    if kind == "group":
        for child in item["nodes"]:
            _new_refs(child, out)
    elif kind == "link":
        out.append(item["ref"])
    elif kind == "map":
        out.extend(_link_refs(item["links"])) if "links" in item else out.append(item["whole"])
    elif kind == "letters":
        out.extend(_link_refs(item["links"]))
    elif kind == "jagged" and "body" in item:
        _body_refs(item["body"], out)


def _body_refs(body, out):
    if "sections" in body:
        for _i, _en, _he, child in body["sections"]:
            _body_refs(child, out)
    else:
        out.extend(_link_refs(body["links"]))


def _titles(node, out):
    for child in node.get("nodes", []):
        out.append((child.get("title") or "", child.get("heTitle") or ""))
        _titles(child, out)


def _new_titles(item, out):
    for child in item.get("nodes", []):
        title = child.get("title") or {"en": "", "he": ""}
        out.append((title["en"], title["he"]))
        _new_titles(child, out)


# ---------------------------------------------------------------------------------------------------------------------
# tests
# ---------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("title", TITLES)
def test_table_of_contents_links_the_same_refs(answers, title):
    old, new = answers(title)
    excluded = set(old.get("exclude_structs") or [])
    expected = {}
    if "schema" not in excluded:
        expected["schema"] = old["schema"]
    for key, alt in (old.get("alts") or {}).items():
        if key not in excluded or key == "Parasha":
            expected[key] = alt
    structures = new["toc"]["structures"]
    assert [s["key"] for s in structures] == list(expected)
    for structure in structures:
        node = expected[structure["key"]]
        old_refs, new_refs, old_titles, new_titles = [], [], [], []
        _old_refs(node, old["title"], old_refs, root=True)
        _new_refs(structure["root"], new_refs)
        assert new_refs == old_refs, (title, structure["key"])
        _titles(node, old_titles)
        _new_titles(structure["root"], new_titles)
        assert new_titles == old_titles, (title, structure["key"])
    default = old.get("default_struct")
    assert new["toc"]["default"] == (default if default in (old.get("alts") or {}) else "schema")


@pytest.mark.parametrize("title", TITLES)
def test_metadata_is_the_old_answers(answers, title):
    old, new = answers(title)
    same = ("title", "heTitle", "categories", "heCategories", "enDesc", "heDesc", "enShortDesc")
    same += ("heShortDesc", "compPlace", "pubPlace", "compDate", "pubDate", "compDateString", "pubDateString")
    same += ("compPlaceString", "pubPlaceString", "dedication", "firstSectionRef", "titleVariants")
    for name in same:
        assert new.get(name) == old.get(name), (title, name)
    assert new["heTitleVariants"] == old.get("heTitleVariants", [])
    assert new.get("authors", []) == old.get("authors", [])  # absent when the book has none
    assert new.get("dependence") == (old.get("dependence") or None)
    assert new["corpus"] == (old.get("corpora") or [None])[0]
    assert new["baseTextTitles"] == [t["en"] for t in old.get("base_text_titles", [])]
    assert new.get("heBaseTextTitles", []) == [t["he"] for t in old.get("base_text_titles", [])]
    assert new.get("collectiveTitle") == (old.get("collective_title") or {}).get("en")
    assert new.get("heCollectiveTitle") == (old.get("collective_title") or {}).get("he")
    assert new.get("baseTextMapping") == old.get("base_text_mapping")


SPANNING_TITLES = ["Berakhot", "Shabbat", "Bava Metzia", "Tamid", "Niddah", "Rashi on Berakhot", "Tosafot on Shabbat"]
SPANNING_TITLES += ["Rashbam on Bava Batra", "Rif Berakhot", "Jerusalem Talmud Berakhot", "Mishneh Torah, Repentance"]


@pytest.mark.parametrize("title", SPANNING_TITLES)
def test_sections_of_a_whole_ref_are_split_as_ref_does(api, title):
    """An alternate-structure node that lists its sections names a whole ref; the endpoint splits it into sections
    with its own copy of `Ref.split_spanning_ref` (which reads where a section ends from the rows it already has)."""
    from sefaria.model import Ref, library
    from sefaria.model.schema import ArrayMapNode
    from text_model.api.book import Toc
    from text_model.repository import api_book, library_docs

    index = library.get_index(title)
    reader = library_docs.Reader()
    toc = Toc(index, api_book.sections_with_text(reader, api_book.work_id_of(reader, title)))
    checked = 0
    for struct in index.get_alt_structures().values():
        for node in struct.get_leaf_nodes():
            if isinstance(node, ArrayMapNode) and getattr(node, "includeSections", None):
                oref = Ref(node.wholeRef)
                expected = [r.normal() for r in oref.split_spanning_ref()]
                assert [r.normal() for r in toc._split(oref)] == expected, node.wholeRef
                checked += 1
    if title in ("Berakhot", "Rashi on Berakhot"):
        assert checked >= 9


def _old_lexicon(node):
    if node.get("lexiconName"):
        return node["lexiconName"]
    for child in node.get("nodes", []):
        found = _old_lexicon(child)
        if found:
            return found
    return None


def test_dictionary_names_its_lexicon(answers):
    old, new = answers("Jastrow")
    assert new["lexiconName"] == (old.get("lexiconName") or _old_lexicon(old["schema"])) == "Jastrow Dictionary"
    assert "lexiconName" not in answers("Genesis")[1]


@pytest.mark.parametrize(
    "title",
    # Orot HaKodesh: its links point at refs with no text, kept as written
    ["Genesis", "Berakhot", "Rashi on Genesis", "Pesach Haggadah", "Jastrow", "Kuzari", "Orot HaKodesh", "Zohar"],
)
def test_related_topics_are_a_top_list_of_the_old_votes(answers, title):
    """The old list is the 18 topics with the most votes over the book's ref-topic links, ties in the order the links
    happened to be sorted. The new list must be a top list of the same votes (ties may fall differently)."""
    from collections import defaultdict

    from sefaria.helper.topic import get_topics_for_ref

    old, new = answers(title)
    votes = defaultdict(float)
    titles = {}
    for link in get_topics_for_ref(title, annotate=True):
        if not link["topic"].startswith("parashat-"):
            votes[link["topic"]] += link["order"].get("user_votes", 1)
            titles[link["topic"]] = link["title"]
    best = sorted(votes.values(), reverse=True)[:18]
    got = new["relatedTopics"]
    assert [votes[t["slug"]] for t in got] == pytest.approx(best), title
    assert len(got) == len(old["relatedTopics"])
    for topic in got:
        assert topic["title"] == titles[topic["slug"]]
    # where the old list has no tie at its cut, the two lists hold the same topics
    if len(votes) <= 18 or best[-1] > sorted(votes.values(), reverse=True)[18]:
        assert {t["slug"] for t in got} == {t["slug"] for t in old["relatedTopics"]}


@pytest.mark.parametrize("title", ["Genesis", "Rashi on Genesis", "Berakhot", "Jastrow", "Zohar", "Onkelos Genesis"])
def test_book_meta_is_the_raw_index(api, title):
    _, old = api.get(f"/api/v2/raw/index/{path_of(title)}")
    status, new = api.get(f"/api/tm/book-meta/{path_of(title)}")
    assert status == 200
    assert new == {
        "title": old["title"],
        "corpus": (old.get("corpora") or [None])[0],
        "dependence": old.get("dependence") or None,
        "baseTextTitles": old.get("base_text_titles", []),
        "baseTextMapping": old.get("base_text_mapping"),
        "collectiveTitle": old.get("collective_title"),
    }


def test_parts_can_be_left_out(api):
    status, new = api.get("/api/tm/book/Genesis", toc="0", topics="0")
    assert status == 200
    assert "toc" not in new and "relatedTopics" not in new and "firstSectionRef" not in new
    assert new["title"] == "Genesis" and new["corpus"] == "Tanakh"


def test_a_title_variant_names_the_book(api):
    for asked in ("Gen", "Bereshit", "Pesach_Haggadah,_Kadesh"):
        status, new = api.get(f"/api/tm/book/{asked}", toc="0", topics="0")
        assert status == 200
        assert new["title"] == ("Pesach Haggadah" if "Pesach" in asked else "Genesis")


def test_large_books_stay_small(api, answers):
    """The Zohar's old answer is 1.4 MB. A text three levels deep is the one shape that grows: its sections come as
    labelled links and runs where the old answer has bare counts (30 KB for Rashi on Berakhot)."""
    sizes = {}
    for title in ("Zohar", "Siddur Ashkenaz", "Rashi on Berakhot", "Genesis"):
        old, new = answers(title)
        sizes[title] = tuple(len(json.dumps(x, ensure_ascii=False, separators=(",", ":")).encode()) for x in (new, old))
    print(sizes)
    assert sizes["Zohar"][0] < 500_000
    assert sizes["Siddur Ashkenaz"][0] < 150_000
    assert sizes["Rashi on Berakhot"][0] < 50_000
    for title in ("Zohar", "Siddur Ashkenaz", "Genesis"):
        assert sizes[title][0] < sizes[title][1], title


def test_errors(api):
    status, body = api.get("/api/tm/book/No_Such_Book")
    assert status == 404 and body["code"] == "not_found" and body["error"]
    status, body = api.get("/api/tm/book-meta/No_Such_Book")
    assert status == 404 and body["code"] == "not_found"
    assert api.client.post("/api/tm/book/Genesis").status_code == 405
