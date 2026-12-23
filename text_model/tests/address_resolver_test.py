"""The address resolver (`text_model.repository.addresses`) against Sefaria reading MongoDB as the oracle (read-only).

Needs the loaded `text_model` database (works, structures, texts, refnodes, links) and the local Mongo the load was made
from; skips when the database has no placements.

* Sampled refs over ~60 works of every shape: the resolver's placements, turned back into refs by `chunk_refs`, must
  equal Sefaria's `all_segment_refs()` without the segments that have no text in any version (those have no chunk,
  complete-model 4.1). That checks both directions at once: ref -> chunks and chunk -> normal-form ref.
* Every segment of a few small works round-trips chunk -> ref -> chunk.
* Anchors (link and resource ranges) turn into refs that resolve back to the same chunks.
* Alternative-structure nodes: the ref Sefaria parses for each node covers what the stored REFERENCE_NODE covers.
* The stored `index_offsets_by_depth` (Decided 37) against Mongo's, and against the rebuild from placements.
"""

from __future__ import annotations

import pytest

from text_model.repository.addresses import AddressResolver, format_ref, node_positions, rebuild_index_offsets_by_depth

# (title, extra refs). Shapes: simple depth 1-4, Talmud and other address types, commentaries, complex texts with
# default and named nodes, jagged-array nodes with children, index_offsets_by_depth, dictionaries, alt structures (with
# numbered children, whole-node leaves, leaves into another work, start-only children, first-segment leaves).
WORKS = [
    ("Genesis", ["Genesis 1:3-2:4", "Genesis 50:26", "Genesis 1-2"]),
    ("Psalms", ["Psalms 119:1-96", "Psalms 1-9"]),
    ("Ruth", []),
    ("Berakhot", ["Berakhot 2a-3b", "Berakhot 2a:3-2b:4", "Berakhot 2", "Berakhot 2b-4a", "Berakhot 64a"]),
    ("Shabbat", ["Shabbat 2", "Shabbat 13b:3-14b:3"]),
    ("Tamid", []),
    ("Rashi on Berakhot", ["Rashi on Berakhot 2a", "Rashi on Berakhot 2a:1-2b:3"]),
    ("Steinsaltz on Berakhot", []),
    ("Mishnah Berakhot", ["Mishnah Berakhot 1:1-2:3"]),
    ("Pirkei Avot", []),
    ("Jerusalem Talmud Berakhot", ["Jerusalem Talmud Berakhot 1:1:1-3"]),
    ("Rashi on Genesis", ["Rashi on Genesis 1", "Rashi on Genesis 1:1-2:3"]),
    ("Ramban on Genesis", []),
    ("Amudei Yerushalayim on Jerusalem Talmud Bava Kamma", []),
    ("Penei Moshe on Jerusalem Talmud Berakhot", []),
    ("Bedikat HaSakin", []),
    ("Chazeh Hatenufa", []),
    ("Mishneh Torah, Sabbath", []),
    ("Shulchan Arukh, Orach Chayim", ["Shulchan Arukh, Orach Chayim 1-3"]),
    ("Mishnah Berurah", []),
    ("Kitzur Shulchan Arukh", []),
    ("Rosh on Berakhot", []),
    ("Magen Avraham", []),
    ("Zohar", ["Zohar, Bereshit 2:3", "Zohar, Bereshit 1:2-2:5", "Zohar, Noach"]),
    ("Sulam on Zohar", ["Sulam on Zohar, Idra Zuta 23:1", "Sulam on Zohar, Idra Zuta 23-24"]),
    ("Talmud Eser HaSefirot", []),
    ("Pesach Haggadah", ["Pesach Haggadah, Kadesh", "Pesach Haggadah, Magid"]),
    ("Siddur Ashkenaz", []),
    ("Orot", []),
    ("Likutei Moharan", []),
    ("Sifra", []),
    ("Mekhilta d'Rabbi Yishmael", []),
    ("Ein Yaakov", []),
    ("Guide for the Perplexed", []),
    ("Kuzari", []),
    ("Mesillat Yesharim", []),
    ("Sefer HaChinukh", []),
    ("Seder HaDorot", []),
    ("Likkutei Torah", []),
    ("Ben Ish Hai", []),
    ("Tikkunei Zohar", []),
    ("Notes by Rabbi Yehoshua Hartman on Ner Mitzvah", []),
    ("Ner Mitzvah", []),
    ("Tosafot Rabbi Akiva Eiger on Mishnah Challah", []),
    ("Sefer Puah", []),
    ("Steinsaltz Introductions to Tanakh", []),
    ("Legends of the Jews", []),
    ("Psalm 151", []),
    ("Be'er HaGolah", []),
    ("Mikdash Melekh on Zohar", []),
    ("Kuntres Peleitat Sefarim", []),
    ("Shoel uMeshiv Mahadura I", []),
    ("Rosh on Bava Kamma", []),
    ("Bereshit Rabbah", []),
    ("Tosefta Berakhot", []),
    ("Tanya", []),
    ("Arukh HaShulchan", []),
    ("Jastrow", []),
    ("Ben Yehuda Dictionary", []),
    ("Sefer HaShorashim", []),
    ("Kovetz Yesodot VaChakirot", []),
    ("A Dictionary of the Talmud", []),
]
ROUND_TRIP_WORKS = ["Ruth", "Pirkei Avot", "Tamid", "Psalm 151", "Bedikat HaSakin", "Mishnah Berakhot"]
ALT_WORKS = [
    "Genesis",
    "Berakhot",
    "Jerusalem Talmud Berakhot",
    "Sefer HaChinukh",
    "Seder HaDorot",
    "Sources and References on Likkutei Torah",
    "Sources and References on Torah Ohr",
    "Ben Ish Hai",
    "Tikkunei Zohar",
    "Notes by Rabbi Yehoshua Hartman on Ner Mitzvah",
    "Tosafot Rabbi Akiva Eiger on Mishnah Challah",
    "Sefer Puah",
    "Kitzur Shulchan Arukh",
]
# Oracle and data issues measured on the local dump (see `classify`), allowed per work.
KNOWN_DIFFERENCES = {
    "Rashi on Genesis": ["known_sefaria_state_stale"],  # Rashi on Genesis 2:14:5 has text; vstate misses it
    "Siddur Ashkenaz": ["known_sefaria_state_stale", "known_duplicate_node_title"],
    "Kuntres Peleitat Sefarim": ["known_sefaria_state_stale"],  # Letter Tzadi: 17 segments with text, vstate has 0
    "Orot": ["known_sefaria_cannot_list"],
    "Steinsaltz Introductions to Tanakh": ["known_sefaria_cannot_list"],
}
KNOWN_ALT_DIFFERENCES = {
    "Sources and References on Likkutei Torah": ["known_start_only_child"],
    "Sources and References on Torah Ohr": ["known_start_only_child"],
    "Seder HaDorot": ["known_first_segment_widened"],
    "Sefer Puah": ["known_first_segment_widened"],
}
LEAVES_PER_WORK = 6
DICTIONARY_ENTRIES = 25
ANCHOR_SAMPLE = 400


# ---- fixtures ------------------------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def resolver(text_model_connection, applied_migrations):
    with text_model_connection.cursor() as cur:
        cur.execute("SELECT EXISTS (SELECT 1 FROM placement)")
        loaded = cur.fetchone()[0]
    text_model_connection.rollback()
    if not loaded:
        pytest.skip("the text_model database is not loaded (no placements)")
    yield AddressResolver(text_model_connection)
    text_model_connection.rollback()


# ---- the oracle ----------------------------------------------------------------------------------------------------


def nonempty_segments(index) -> set[str]:
    """Normal refs of segments with text in at least one Mongo version (what the loader turned into chunks)."""
    from sefaria.model import VersionSet
    from text_model.migration.roundtrip import sefaria_version_segments

    out = set()
    for v in VersionSet({"title": index.title}):
        out.update(t for t, _ in sefaria_version_segments(v, index.schema))
    return out


def jagged_leaves(node):
    from sefaria.model.schema import JaggedArrayNode

    if isinstance(node, JaggedArrayNode):
        yield node
    for c in getattr(node, "children", []) or []:
        yield from jagged_leaves(c)


def expected_segments(oref, nonempty) -> list[str] | None:
    """Sefaria's segments of `oref` that have text, or None when Sefaria cannot list them (its version state raises
    `KeyError` on jagged-array nodes that have children: Orot, Steinsaltz Introductions to Tanakh). A ref to a schema
    node covers every jagged-array node under it (Sefaria's `all_segment_refs()` only follows a default child, or
    raises)."""
    from sefaria.model.schema import DictionaryEntryNode, JaggedArrayNode

    node = oref.index_node
    if isinstance(node, DictionaryEntryNode):
        return [r.normal() for r in oref.all_segment_refs()]
    try:
        if isinstance(node, JaggedArrayNode) and (oref.sections or not node.children):
            refs = oref.all_segment_refs()
        else:
            refs = [r for leaf in jagged_leaves(node) for r in leaf.ref().all_segment_refs()]
    except KeyError:
        return None
    return [n for n in (r.normal() for r in refs) if n in nonempty]


def is_subsequence(short, long) -> bool:
    it = iter(long)
    return all(x in it for x in short)


def classify(oref, expected, got, nonempty) -> str | None:
    """None when the resolver agrees with the oracle; else the reason, where `known_*` reasons are oracle or data
    issues measured and reported, not resolver errors:

    * known_sefaria_state_stale: the resolver has every segment Sefaria lists plus segments with text in Mongo that
      Sefaria's version state (vstate, which `all_segment_refs()` reads) does not count;
    * known_duplicate_node_title: two sibling nodes with the same title give the same ref string (Sefaria lists the
      first node's segments twice; only one of them is addressable);
    * known_sefaria_cannot_list: Sefaria raises; the resolver's segments are then compared as a set with Mongo's.
    """
    if expected is None:
        title = oref.index_node.full_title("en")
        mine = {n for n in nonempty if n.startswith((title + " ", title + ", "))}
        return "known_sefaria_cannot_list" if set(got) == mine else "differs"
    if got == expected:
        return None
    if len(set(expected)) < len(expected):
        return "known_duplicate_node_title"
    if is_subsequence(expected, got) and set(got) - set(expected) <= nonempty:
        return "known_sefaria_state_stale"
    return "differs"


def spread(items, n):
    if len(items) <= n:
        return list(items)
    step = (len(items) - 1) / (n - 1)
    return [items[round(i * step)] for i in range(n)]


def sample_refs(resolver, index, extra) -> list:
    """Book, node, section, segment and range refs over a spread of the work's jagged-array leaves."""
    from sefaria.model import Ref
    from sefaria.model.schema import DictionaryNode, JaggedArrayNode

    refs = [Ref(index.title)]
    for leaf in spread(list(jagged_leaves(index.nodes)), LEAVES_PER_WORK):
        node_ref = leaf.ref()
        if leaf is not index.nodes:
            refs.append(node_ref)
        try:
            segs = node_ref.all_segment_refs()
        except KeyError:  # Sefaria's version state fails on jagged-array nodes with children
            segs = []
        if not segs:
            continue
        picks = spread(segs, 3)
        refs += picks
        if leaf.depth > 1:
            refs += [p.section_ref() for p in picks]
        if leaf.depth > 2:
            refs += [p.top_section_ref() for p in picks]
        middle = len(segs) // 2
        refs.append(segs[middle].to(segs[min(middle + 3, len(segs) - 1)]))
        if leaf.depth > 1:
            boundary = next(
                (k for k in range(middle, len(segs) - 1) if segs[k].section_ref() != segs[k + 1].section_ref()), None
            )
            if boundary is not None:
                refs.append(segs[max(boundary - 1, 0)].to(segs[min(boundary + 2, len(segs) - 1)]))
                refs.append(segs[boundary].section_ref().to(segs[boundary + 1].section_ref()))
    for n in index.nodes.children or []:
        if isinstance(n, DictionaryNode):
            refs += dictionary_refs(resolver, n)
        elif not isinstance(n, JaggedArrayNode):
            refs.append(n.ref())
    refs += [Ref(t) for t in extra]
    seen, out = set(), []
    for r in refs:
        if r.normal() not in seen:
            seen.add(r.normal())
            out.append(r)
    return out


def dictionary_refs(resolver, node) -> list:
    """Entry, segment and segment-range refs for a spread of entries (multi-segment entries first)."""
    from sefaria.model import Ref

    with resolver.connection.cursor() as cur:
        cur.execute(
            "SELECT le.ref_headword, le.segment_count FROM lexicon_entry le JOIN lexicon l USING (lexicon_id) "
            "WHERE l.name = %s AND le.ref_headword IS NOT NULL ORDER BY le.segment_count DESC, le.lexicon_entry_id "
            "LIMIT %s",
            (node.lexiconName, DICTIONARY_ENTRIES),
        )
        entries = cur.fetchall()
    title = node.full_title("en")
    out = []
    for headword, count in entries:
        out.append(Ref(f"{title}, {headword}"))
        out.append(Ref(f"{title}, {headword} {count}"))
        if count > 2:
            out.append(Ref(f"{title}, {headword} 2-{count}"))
    return out


def check_refs(resolver, orefs, nonempty) -> tuple[list, dict, dict]:
    """Mismatches (ref, reason, expected, got) between Sefaria and resolve_many + chunk_refs, the query counts, and the
    known (oracle or data) differences by reason. Whole-node refs are compared without the dictionary entries under
    them (Sefaria's lists skip virtual nodes); those are checked against LEXICON_ENTRY.segment_count instead."""
    q0 = resolver.queries
    addresses = resolver.resolve_many(orefs)
    q1 = resolver.queries
    chunk_ids = [c for a in addresses for c in a.chunk_ids]
    names = resolver.chunk_refs(chunk_ids)
    q2 = resolver.queries
    with resolver.connection.cursor() as cur:
        cur.execute(
            "SELECT d.node_id, sum(le.segment_count) FROM dictionary_node d JOIN lexicon_entry le "
            "USING (lexicon_id) GROUP BY 1"
        )
        dictionary_segments = dict(cur.fetchall())
    bad, known = [], {}
    for oref, address in zip(orefs, addresses):
        placements = address.placements
        if address.kind == "node":
            for node_id, count in dictionary_segments.items():
                under = [p for p in placements if p.node_id == node_id]
                if under:
                    if len(under) != count:
                        bad.append((oref.normal(), "dictionary_segments", [count], [len(under)]))
                    placements = tuple(p for p in placements if p.node_id != node_id)
        got = [names[p.chunk_id] for p in placements] if address.ok else [f"unresolved: {address.reason}"]
        expected = expected_segments(oref, nonempty)
        ordinals = [p.ordinal for p in placements]
        reason = classify(oref, expected, got, nonempty) if ordinals == sorted(ordinals) else "not_in_order"
        if reason is None:
            continue
        if reason.startswith("known_"):
            known.setdefault(reason, []).append(oref.normal())
        else:
            bad.append((oref.normal(), reason, expected or [], got))
    return bad, {"resolve": q1 - q0, "chunk_refs": q2 - q1, "refs": len(orefs), "chunks": len(chunk_ids)}, known


def describe(bad, limit=10) -> str:
    lines = []
    for tref, reason, expected, got in bad[:limit]:
        missing = [x for x in expected if x not in got][:3]
        extra = [x for x in got if x not in expected][:3]
        lines.append(f"{tref} ({reason}): expected {len(expected)}, got {len(got)}; missing {missing}; extra {extra}")
    return "\n".join(lines)


# ---- tests ---------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("title,extra", WORKS, ids=[w for w, _ in WORKS])
def test_sampled_refs_match_sefaria(resolver, title, extra):
    from sefaria.model import library

    index = library.get_index(title)
    orefs = sample_refs(resolver, index, extra)
    bad, queries, known = check_refs(resolver, orefs, nonempty_segments(index))
    assert not bad, f"{len(bad)} of {len(orefs)} refs differ:\n{describe(bad)}"
    assert set(known) <= set(KNOWN_DIFFERENCES.get(title, ())), known
    assert queries["resolve"] <= 3, queries
    assert queries["chunk_refs"] <= 3, queries


@pytest.mark.parametrize("title", ROUND_TRIP_WORKS)
def test_every_segment_round_trips(resolver, title):
    from sefaria.model import Ref, library

    index = library.get_index(title)
    with resolver.connection.cursor() as cur:
        cur.execute(
            "SELECT p.chunk_id FROM placement p JOIN structure s ON s.structure_id = p.structure_id AND s.is_canonical "
            "JOIN work w ON w.work_id = s.work_id WHERE w.title = %s ORDER BY p.ordinal",
            (title,),
        )
        chunks = [r[0] for r in cur.fetchall()]
    names = resolver.chunk_refs(chunks)
    trefs = [names[c] for c in chunks]
    nonempty = nonempty_segments(index)
    assert trefs == [r.normal() for r in index.all_segment_refs() if r.normal() in nonempty]
    q0 = resolver.queries
    addresses = resolver.resolve_many([Ref(t) for t in trefs])
    assert resolver.queries - q0 <= 3
    assert [a.chunk_ids for a in addresses] == [[c] for c in chunks]
    assert all(a.kind == "segment" for a in addresses)


def test_single_ref_query_counts(resolver):
    from sefaria.model import Ref

    for tref, queries in [("Genesis 1:1", 2), ("Berakhot 2a-3b", 2), ("Jastrow, א ² 1", 3), ("Zohar, Bereshit 2:3", 2)]:
        q0 = resolver.queries
        address = resolver.resolve(Ref(tref))
        assert resolver.queries - q0 == queries, tref
        assert address.ok and address.placements, tref
        q0 = resolver.queries
        assert resolver.chunk_ref(address.start_chunk_id) == Ref(tref).all_segment_refs()[0].normal()
        assert resolver.queries - q0 <= 3


def test_anchors_round_trip(resolver):
    """Anchors (sampled by id) -> ref string -> resolved again: the same first and last chunk (or the same node)."""
    from sefaria.model import Ref

    with resolver.connection.cursor() as cur:
        cur.execute("SELECT max(anchor_id) FROM anchor")
        top = cur.fetchone()[0] or 0
        step = max(top // ANCHOR_SAMPLE, 1)
        cur.execute(
            "SELECT anchor_id, kind, node_id, start_chunk_id, end_chunk_id FROM anchor WHERE anchor_id %% %s = 0",
            (step,),
        )
        anchors = cur.fetchall()
    names = resolver.anchor_refs([a[0] for a in anchors])
    bad = []
    orefs, rows = [], []
    for anchor_id, kind, node_id, start, end in anchors:
        tref = names[anchor_id]
        try:
            orefs.append(Ref(tref))
            rows.append((anchor_id, kind, node_id, start, end, tref))
        except Exception as exc:
            bad.append((anchor_id, tref, f"does not parse: {type(exc).__name__}"))
    for (anchor_id, kind, node_id, start, end, tref), a in zip(rows, resolver.resolve_many(orefs)):
        if kind == "node":
            if a.node_id != node_id:
                bad.append((anchor_id, tref, f"node {a.node_id} != {node_id}"))
        elif (a.start_chunk_id, a.end_chunk_id) != (start, end):
            bad.append((anchor_id, tref, f"chunks {a.start_chunk_id}-{a.end_chunk_id} != {start}-{end}"))
    assert not bad, bad[:10]


def alt_struct_nodes(index):
    """(struct name, position path, Sefaria node) for every node of every alt structure, and (numbered children)
    (struct name, path, leaf, k) for the items of depth 1 and 2 leaves."""
    out = []

    def visit(name, node, path):
        out.append((name, path, node, None))
        for k, item in enumerate(getattr(node, "refs", None) or []):
            if item:
                out.append((name, (*path, k), node, k))
        for i, c in enumerate(getattr(node, "children", None) or []):
            visit(name, c, (*path, i))

    for name, root in index.get_alt_structures().items():
        visit(name, root, ())
    return out


def alt_mismatches(resolver, title) -> tuple[list, dict, dict]:
    """Checks every alt-structure node of `title` (leaves and numbered children):

    * the ref string the resolver builds for it is Sefaria's: the node's `full_title("en")`, and for a numbered child
      the leaf's full title plus a label that parses back to the child's position;
    * the chunks the stored REFERENCE_NODE covers equal what the node's source ref (`wholeRef`, or the `refs` item)
      resolves to, except where the loader changed the range by an owner ruling: `known_start_only_child` (depth-2
      leaves: items are start points, each child ends before the next) and `known_first_segment_widened` (a leaf
      naming the first segment of a section covers the whole section).

    Returns (mismatches, known differences by reason, Sefaria parse results of the alt ref strings by outcome). The
    last is reported, not asserted: Sefaria cannot parse many of its own alt titles."""
    from sefaria.model import Ref, library
    from sefaria.model.schema import AddressType

    index = library.get_index(title)
    nodes = [n for n in alt_struct_nodes(index) if n[3] is not None or getattr(n[2], "wholeRef", None)]
    ids = resolver.find_nodes([(title, name, path) for name, path, _, _ in nodes])
    stored = resolver.alt_node_addresses([i for i in ids if i is not None])
    names = resolver._namer([i for i in ids if i is not None])
    bad, known, parse = [], {}, {}
    sources, keep = [], []
    for (name, path, node, k), node_id in zip(nodes, ids):
        if node_id is None:
            bad.append((name, path, "node not found"))
            continue
        tref = names.alt_ref(node_id)
        full = node.full_title("en")
        if k is None:
            string_ok = tref == full
        else:
            suffix = tref[len(full) + 1 :]
            at = node.addressTypes[0]
            try:
                number = AddressType.to_class_by_address_type(at).toNumber("en", suffix)
            except Exception:
                number = int(suffix) if suffix.isdigit() else None
            string_ok = tref.startswith(full + " ") and number == k + 1
        if not string_ok:
            bad.append((name, path, f"ref string {tref!r} is not Sefaria's ({full!r}, item {k})"))
        source = node.refs[k] if k is not None else node.wholeRef
        sources.append(Ref(source))
        keep.append((name, path, node, k, node_id, tref, source))
        try:
            parsed = Ref(tref).normal()
            outcome = "parses_to_source" if parsed == Ref(source).normal() else "parses_elsewhere"
        except Exception:
            outcome = "does_not_parse"
        parse.setdefault(outcome, []).append(tref)
    for (name, path, node, k, node_id, tref, source), a in zip(keep, resolver.resolve_many(sources)):
        mine = [p.chunk_id for p in stored[node_id]]
        if a.chunk_ids == mine:
            continue
        same_start = bool(mine) and bool(a.chunk_ids) and a.chunk_ids[0] == mine[0]
        if k is not None and getattr(node, "depth", None) == 2 and mine and (same_start or not a.chunk_ids):
            # a start-only item covers up to the next item's start; when its own segment has no text, its range
            # starts at the first chunk after it
            known.setdefault("known_start_only_child", []).append(tref)
        elif same_start and len(a.chunk_ids) == 1 and a.tref.endswith(":1") and a.kind == "segment":
            known.setdefault("known_first_segment_widened", []).append(tref)
        else:
            bad.append((name, path, f"{source} -> {len(a.chunk_ids)} chunks vs stored {len(mine)} chunks"))
    return bad, known, parse


@pytest.mark.parametrize("title", ALT_WORKS)
def test_alt_structure_nodes(resolver, title):
    bad, known, parse = alt_mismatches(resolver, title)
    assert sum(len(v) for v in parse.values()) > 0, f"no alt-structure node of {title!r} was checked"
    assert not bad, f"{len(bad)}: {bad[:10]}"
    assert set(known) <= set(KNOWN_ALT_DIFFERENCES.get(title, ())), {k: v[:3] for k, v in known.items()}


START_ONLY_WORKS = ["Sources and References on Likkutei Torah", "Sources and References on Torah Ohr"]
# Start-only items whose own start segment has no text in any version (measured on the local dump). Since the entries
# store their written addresses (Decided 52), such an item has a row and covers the chunks from its address up to the
# next item's start (17 chunks here), and the item before it ends just before that address.
START_ONLY_EMPTY_START = {("Sources and References on Torah Ohr", "Daf", (12, 11))}


def start_only_report(resolver, title) -> dict:
    """The "start-only depth-2 leaves get computed ends" rule against the resolver. Items of a depth-2 leaf are
    single-segment start points; child k covers the segments from its start up to (not including) the start of item
    k+1, the last up to the end of the leaf's `wholeRef`. The expected chunks are the leaf's chunks (what its
    `wholeRef` resolves to) whose displayed address falls in that interval; the stored ones are the chunks the child's
    REFERENCE_NODE covers."""
    from sefaria.model import Ref, library

    index = library.get_index(title)
    children = [n for n in alt_struct_nodes(index) if n[3] is not None and getattr(n[2], "depth", None) == 2]
    ids = resolver.find_nodes([(title, name, path) for name, path, _, _ in children])
    stored = resolver.alt_node_addresses([i for i in ids if i is not None])
    leaf_chunks = {}
    report = {"children": len(children), "equal": 0, "empty_start": [], "different": []}
    for (name, path, node, k), node_id in zip(children, ids):
        if node_id is None:
            report["different"].append((name, path, "node not found"))
            continue
        if node.wholeRef not in leaf_chunks:
            chunk_ids = resolver.resolve(Ref(node.wholeRef)).chunk_ids
            with resolver.connection.cursor() as cur:
                cur.execute(
                    "SELECT chunk_id, address_numbers FROM placement WHERE chunk_id = ANY(%s) ORDER BY ordinal",
                    (chunk_ids,),
                )
                leaf_chunks[node.wholeRef] = [(c, tuple(a)) for c, a in cur.fetchall()]
        lo = tuple(Ref(node.refs[k]).sections)
        later = [r for r in node.refs[k + 1 :] if r]  # "" items are placeholders: they have no start
        hi = tuple(Ref(later[0]).sections) if later else None
        expected = [c for c, a in leaf_chunks[node.wholeRef] if a >= lo and (hi is None or a < hi)]
        mine = [p.chunk_id for p in stored[node_id]]
        if mine == expected and mine:
            report["equal"] += 1
            if not resolver.resolve(Ref(node.refs[k])).chunk_ids:
                report["empty_start"].append((title, name, path))
        else:
            report["different"].append((name, path, node.refs[k], len(expected), len(mine)))
    return report


@pytest.mark.parametrize("title", START_ONLY_WORKS)
def test_start_only_children_resolve_to_the_computed_range(resolver, title):
    report = start_only_report(resolver, title)
    assert report["children"] > 0
    assert not report["different"], report["different"][:10]
    assert report["equal"] == report["children"]
    assert set(report["empty_start"]) == {e for e in START_ONLY_EMPTY_START if e[0] == title}


# Works with alternative-structure entries whose range has no text (232 entries in 36 works on the local dump; problem
# `alt_range_without_text`): a sample of every shape (depth-0 leaves, numbered children, section-level refs, whole
# nodes, a Talmud commentary, the Zohar).
NO_TEXT_WORKS = [
    "Torat HaShlamim on Shulchan Arukh, Yoreh De'ah",
    "Minchat Chinukh",
    "Aderet Eliyahu",
    "Rashi on Bava Batra",
    "Jerusalem Talmud Peah",
    "Pele Yoetz",
    "Zohar",
    "Tosafot Rabbi Akiva Eiger on Mishnah Shabbat",
]


@pytest.mark.parametrize("title", NO_TEXT_WORKS)
def test_alt_entries_without_text(resolver, title):
    """Decided 52: an entry whose range has no text is a row (target node and written addresses, no chunks); it covers
    nothing, and the face formats its addresses back into the ref Sefaria reads from Mongo (its normal form)."""
    from sefaria.model import Ref, library
    from text_model.repository import library_docs

    bad, _known, _parse = alt_mismatches(resolver, title)
    assert not bad, bad[:10]
    with resolver.connection.cursor() as cur:
        cur.execute(
            "SELECT count(*) FROM reference_node r JOIN node n USING (node_id) JOIN structure s USING (structure_id) "
            "JOIN work w USING (work_id) WHERE w.title = %s AND r.start_chunk_id IS NULL",
            (title,),
        )
        without_text = cur.fetchone()[0]
        cur.execute("SELECT work_id FROM work WHERE title = %s", (title,))
        work_id = cur.fetchone()[0]
    assert without_text > 0
    doc = library_docs.index_documents(library_docs.Reader(resolver.connection), work_ids=[work_id])[0]
    index = library.get_index(title)
    differ = []
    for name, root in index.get_alt_structures().items():
        mine = {n["path"]: n for n in _alt_leaf_refs(doc["alt_structs"][name])}
        for theirs in _alt_leaf_refs(root.serialize()):
            ours = mine.get(theirs["path"])
            for source, built in zip([theirs["wholeRef"], *theirs["refs"]], [ours["wholeRef"], *ours["refs"]]):
                if source and Ref(source).normal() != built:
                    differ.append((name, theirs["path"], source, built))
    assert not differ, differ[:10]


def _alt_leaf_refs(node, path=()):
    if node.get("nodeType") == "ArrayMapNode" or "wholeRef" in node:
        yield {"path": path, "wholeRef": node.get("wholeRef"), "refs": list(node.get("refs") or [])}
        return
    for i, child in enumerate(node.get("nodes") or []):
        yield from _alt_leaf_refs(child, (*path, i))


def test_alt_refs_of_chunks(resolver):
    """A chunk in Genesis 2:5 is in Bereshit and in its second aliyah (Genesis 2:4-19), in the Parasha structure."""
    from sefaria.model import Ref

    chunk = resolver.resolve(Ref("Genesis 2:5")).start_chunk_id
    with resolver.connection.cursor() as cur:
        cur.execute(
            "SELECT s.structure_id FROM structure s JOIN work w USING (work_id) WHERE w.title = 'Genesis' "
            "AND s.name = 'Parasha'"
        )
        structure_id = cur.fetchone()[0]
    hits = resolver.alt_refs([chunk], structure_id)[chunk]
    assert [h.tref for h in hits] == ["Genesis, Bereshit", "Genesis, Bereshit 2"]
    assert Ref(hits[-1].tref).normal() == "Genesis 2:4-19"


def test_format_ref_matches_sefaria_normal():
    from sefaria.model import Ref
    from text_model.migration.refs import displayed

    for tref in [
        "Genesis 1:1",
        "Genesis 1:1-5",
        "Genesis 1:5-2:3",
        "Genesis 1-2",
        "Berakhot 2a",
        "Berakhot 2a-3b",
        "Berakhot 2b-3a",
        "Berakhot 2a-2b",
        "Berakhot 2a:3-2b:4",
        "Rashi on Berakhot 2a:1:1-2b:3:1",
        "Zohar, Bereshit 2:3",
        "Zohar, Bereshit 2:3-5",
        "Sulam on Zohar, Idra Zuta 23:1-24:2",
        "Jerusalem Talmud Berakhot 1:1:1-3",
    ]:
        oref = Ref(tref)
        node = oref.index_node
        offsets = getattr(node, "index_offsets_by_depth", None)
        got = format_ref(
            node.full_title("en"),
            node.addressTypes,
            displayed(tuple(oref.sections), offsets),
            displayed(tuple(oref.toSections), offsets),
        )
        assert got == oref.normal(), tref


def offset_nodes():
    """(title, position path, stored index_offsets_by_depth, depth) of every Mongo schema node that has offsets."""
    from sefaria.system.database import db

    out = []

    def walk(title, raw, path):
        if "index_offsets_by_depth" in raw:
            out.append((title, path, raw["index_offsets_by_depth"], raw.get("depth")))
        for i, c in enumerate(raw.get("nodes") or []):
            walk(title, c, (*path, i))

    for idx in db.index.find({"schema": {"$exists": True}}, {"title": 1, "schema": 1}):
        walk(idx["title"], idx["schema"], ())
    return out


def raw_positions(addresses, offsets) -> list:
    """Raw (array) indexes of displayed addresses under `offsets` (Sefaria's get_index_offset, level by level)."""
    from sefaria.model.schema import JaggedArrayNode

    out = []
    for a in addresses:
        raw = []
        for level, number in enumerate(a):
            try:
                offset = JaggedArrayNode.get_index_offset(raw, offsets)
            except (IndexError, TypeError):
                offset = None
            if offset is None:
                raw = None
                break
            raw.append(number - 1 - offset)
        out.append(tuple(raw) if raw is not None else None)
    return out


def test_index_offsets_by_depth_is_stored(resolver):
    """The resolver returns the stored offsets: identical to Mongo's for every node that has them, null for the others;
    and they agree with the rebuild from placements (the loader's `index_offsets_rebuild_differs` check)."""
    nodes = offset_nodes()
    assert len(nodes) > 0
    ids = resolver.find_nodes([(t, None, p) for t, p, _, _ in nodes])
    assert None not in ids
    assert len(set(ids)) == len(nodes)
    for (title, path, stored, _depth), node_id in zip(nodes, ids):
        assert resolver.index_offsets_by_depth(node_id) == stored, (title, path)
        with resolver.connection.cursor() as cur:
            cur.execute("SELECT address_numbers FROM placement WHERE node_id = %s", (node_id,))
            addresses = [tuple(r[0]) for r in cur.fetchall()]
        assert rebuild_index_offsets_by_depth(addresses, stored.keys()) == stored, (title, path)
        assert raw_positions(addresses, stored) is not None
    with resolver.connection.cursor() as cur:
        cur.execute("SELECT count(*) FROM jagged_array_node WHERE index_offsets_by_depth IS NOT NULL")
        assert cur.fetchone()[0] == len(nodes)
    plain = resolver.find_nodes([("Genesis", None, ())])[0]
    assert resolver.index_offsets_by_depth(plain) is None


def test_check_stored_offsets_records_a_difference():
    from text_model.migration.texts import check_stored_offsets

    class Ctx:
        def __init__(self):
            self.problems = []

        def problem(self, code, key, detail, **kwargs):
            self.problems.append((code, key))

    ctx = Ctx()
    check_stored_offsets(ctx, {"1": 54}, [(55,), (56,)], "W|0")  # agrees
    check_stored_offsets(ctx, None, [(1,)], "W|1")  # no offsets
    assert ctx.problems == []
    # the first segment is empty: the placements start at 4, the node says its numbering starts at 3
    check_stored_offsets(ctx, {"1": 2}, [(4,), (5,)], "W|2")
    assert ctx.problems == [("index_offsets_rebuild_differs", "W|2")]


def test_rebuild_index_offsets_by_depth_shapes():
    # depth 2, offsets at level 2: section 2 starts at 4, section 3 has no text (continues from 6), section 4 at 9
    addresses = [(1, 1), (1, 2), (1, 3), (2, 4), (2, 6), (4, 9)]
    assert rebuild_index_offsets_by_depth(addresses, ["2"]) == {"2": [0, 3, 6, 8]}
    # depth 1 with a level-1 offset
    assert rebuild_index_offsets_by_depth([(55,), (56,)], ["1"]) == {"1": 54}
    # level-1 offset under a depth-2 node: raw sections start at 0
    assert rebuild_index_offsets_by_depth([(23, 1), (24, 1)], ["1"]) == {"1": 22}
    assert rebuild_index_offsets_by_depth([], ["2"]) == {}


def test_known_duplicate_node_title_allow_list_matches_the_data(resolver):
    """`known_duplicate_node_title` is allowed exactly for the sampled works whose default schema has sibling nodes with
    the same primary title (the loader's `sibling_title_duplicate` problem): Siddur Ashkenaz, Shabbat > Musaf
    LeShabbat (path 1/4), where three siblings share "Mourner's Kaddish"."""
    with resolver.connection.cursor() as cur:
        cur.execute(
            """SELECT split_part(key, '|', 1), split_part(key, '|', 3), detail::jsonb->>'count'
               FROM text_model_migration.problem
               WHERE code = 'sibling_title_duplicate' AND split_part(key, '|', 2) = ''"""
        )
        rows = cur.fetchall()
    resolver.connection.rollback()
    if not rows:
        pytest.skip("the structures domain was loaded without the sibling title check")
    flagged = {title for title, _path, _count in rows}
    sampled = {title for title, _extra in WORKS}
    allowed = {t for t, reasons in KNOWN_DIFFERENCES.items() if "known_duplicate_node_title" in reasons}
    assert allowed == flagged & sampled == {"Siddur Ashkenaz"}
    assert {(p, c) for t, p, c in rows if t == "Siddur Ashkenaz"} == {("1/4", "3")}


def test_check_node_titles_flags_without_changing_anything():
    from text_model.migration.structures import check_node_titles

    class Ctx:
        def __init__(self):
            self.problems = []
            self.options = type("O", (), {"extra": {}})()

        def problem(self, code, key, detail, **kwargs):
            self.problems.append((code, key))

    def node(en, he):
        return {"titles": [{"lang": "en", "text": en, "primary": True}, {"lang": "he", "text": he, "primary": True}]}

    schema = {"nodes": [node("A", "x"), node("A", "y"), node("B\n", "z"), node("C: D", "w")]}
    ctx = Ctx()
    check_node_titles(ctx, "W", "", schema)
    assert sorted(ctx.problems) == [
        ("sibling_title_duplicate", "W||"),
        ("title_contains_colon", "W||3"),
        ("title_surrounding_whitespace", "W||2"),
    ]


def test_node_positions():
    from sefaria.model import Ref

    assert node_positions(Ref("Genesis 1:1").index_node) == ()
    node = Ref("Pesach Haggadah, Kadesh 1").index_node
    assert node.parent.children[node_positions(node)[-1]] is node
