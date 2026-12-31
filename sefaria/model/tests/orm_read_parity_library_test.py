"""
Whole-library ORM read parity: every Index in the library gets a compact fingerprint (hashes of its raw and
expanded contents, its schema nodes, alt structs, version-state, section/segment refs, and for every Version
its metadata, word count, non-empty segment count and a hash of its full text), so a migration error in any
single book is caught. Fingerprints are stored per shard (16 shards by a stable hash of the title).

Each Version's text is loaded exactly once and each VersionState once per index.

Markers: ``parity``, ``deep`` and ``parity_library`` (select this pass alone with ``-m parity_library``).

    SEFARIA_PARITY_MODE=record venv/bin/pytest sefaria/model/tests/orm_read_parity_library_test.py -m parity_library
    venv/bin/pytest sefaria/model/tests/orm_read_parity_library_test.py -m parity_library

Records whose titles match the harness exclusion regex (other suites' test records) are left out.
"""

import hashlib

import pytest

from sefaria.model.tests import orm_read_parity_cases as cases
from sefaria.model.tests.parity_harness import capture, check, document, exception_record, is_excluded, multiset, sha
from sefaria.tests.parity.expected_rules import dash_dh_normal_form, text_normal_form, version_meta_normal_form

pytestmark = [pytest.mark.parity, pytest.mark.deep, pytest.mark.parity_library]

SUITE = "orm_read_library"
SHARDS = 16


def _shard_of(title):
    return int(hashlib.sha1(title.encode("utf-8")).hexdigest(), 16) % SHARDS


def _walk(node):
    yield node
    for child in getattr(node, "children", []) or []:
        yield from _walk(child)


def _nonempty_leaves(x):
    if isinstance(x, list):
        return sum(_nonempty_leaves(y) for y in x)
    if isinstance(x, dict):
        return sum(_nonempty_leaves(y) for y in x.values())
    return 1 if x else 0


def _content_normal_form(content):
    """A version's `chapter` under rule `empty_placeholders_not_stored` (each jagged array without its empty
    placeholders; complex contents per node)."""
    if isinstance(content, dict):
        return {k: _content_normal_form(v) for k, v in content.items()}
    if isinstance(content, list):
        return text_normal_form(content)
    return content


def _version_row(v):
    from sefaria.model import Version

    meta = v.contents()
    chapter = meta.pop("chapter", None)
    return {
        "versionTitle": getattr(v, "versionTitle", None),
        "language": getattr(v, "language", None),
        "actualLanguage": getattr(v, "actualLanguage", None),
        "priority": getattr(v, "priority", None),
        "meta_sha": capture(sha, meta),
        # the same hashes under the rules that may explain a difference (sefaria/tests/parity/expected_rules.py)
        "meta_sha_normal_form": capture(lambda: sha(version_meta_normal_form(meta))),
        "text_sha": capture(sha, chapter),
        "text_sha_without_placeholders": capture(lambda: sha(_content_normal_form(chapter))),
        "text_sha_normal_form": capture(lambda: sha(dash_dh_normal_form(_content_normal_form(chapter)))),
        "nonempty_segments": capture(_nonempty_leaves, chapter),
        "nonempty_segments_without_placeholders": capture(lambda: _nonempty_leaves(_content_normal_form(chapter))),
        "word_count": capture(v.word_count),
        "word_count_without_placeholders": capture(
            lambda: Version({"title": v.title, "chapter": _content_normal_form(chapter)}).word_count()
        ),
    }


def _refs_from_state(idx, vs, out):
    """`section_refs` and `segment_refs` of an index as the state `vs` gives them (into `out`)."""

    def section_refs():
        # Reuse the one VersionState instead of reloading it (all_section_refs calls idx.versionState()).
        idx.versionState = lambda: vs
        try:
            return idx.all_section_refs()
        finally:
            del idx.versionState

    try:
        refs = section_refs()
    except Exception as e:  # noqa: BLE001 -- pinned
        out["section_refs"] = exception_record(e)
        return
    out["section_refs"] = {"n": len(refs), "sha": sha([r.normal() for r in refs])}

    def segment_refs():
        state_jas = {}  # schema nodes are unhashable: key by identity
        normals = []
        for sec in refs:
            node = sec.index_node
            if id(node) not in state_jas:
                state_jas[id(node)] = vs.state_node(node).ja("all")
            normals += [r.normal() for r in sec.all_subrefs(state_ja=state_jas[id(node)])]
        return {"n": len(normals), "sha": sha(normals)}

    out["segment_refs"] = capture(segment_refs)


def _state_recounts(idx, versions):
    """The version state recomputed now by VersionState's own code from the versions' text (as loaded on the backend
    under test), raw and with each version's empty placeholders dropped first (complete-model.md 4.1), with what
    is derived from it; and the link count counted now. Nothing is loaded from or saved to the state store. On
    MongoDB the stored state can be stale; on Postgres the recounts must equal the served state (the rules in
    expected_rules.py name which one explains a difference)."""
    from sefaria.datatype.jagged_array import JaggedIntArray, JaggedTextArray
    from sefaria.model import LinkSet, Ref
    from sefaria.model.version_state import VersionState

    def recount(normalise):
        class _Recount(VersionState):
            def __init__(self):  # noqa: D107 -- nothing is loaded
                self.index = idx
                self.flags = {}
                self.content = {}

            def _node_count(self, snode, lang="en"):
                counts = JaggedIntArray()
                for v in versions:
                    if getattr(v, "language", None) != lang:
                        continue
                    node = v.content_node(snode)
                    counts = counts + JaggedTextArray(text_normal_form(node) if normalise else node).mask()
                return counts

        vs = _Recount()
        vs.content = idx.nodes.visit_content(vs._content_node_visitor, idx.nodes.create_content(lambda n: {}))
        idx.nodes.visit_structure(vs._aggregate_structure_state, vs)
        first = vs._first_section_ref()
        out = {"content": sha(capture(lambda: vs.content)), "first_section_ref": first.normal() if first else None}
        _refs_from_state(idx, vs, out)
        return out

    return {
        "raw": capture(recount, False),
        "without_placeholders": capture(recount, True),
        "links_count": capture(lambda: LinkSet(Ref(idx.title)).count()),
    }


def _node_row(n):
    return [
        type(n).__name__,
        getattr(n, "key", None),
        n.full_title("en"),
        n.full_title("he"),
        getattr(n, "depth", None),
        getattr(n, "addressTypes", None),
        getattr(n, "sectionNames", None),
        n.is_default(),
    ]


def _index_fingerprint(idx):
    from sefaria.model import VersionSet
    from sefaria.model.version_state import VersionState

    title = idx.title
    out = {
        # whole documents, not hashes, so that the index rules of expected_rules.py apply inside them
        "contents_raw": document(capture(idx.contents, raw=True)),
        "contents": document(capture(idx.contents)),
        "nodes": capture(lambda: sha([_node_row(n) for n in _walk(idx.nodes)])),
        "node_count": capture(lambda: sum(1 for _ in _walk(idx.nodes))),
        # stored key order on purpose (see orm_read_parity_cases module docstring)
        "alt_structs": capture(lambda: list(idx.get_alt_structures().keys())),
        "alt_leaves": document(
            capture(
                lambda: [
                    {
                        "title": leaf.full_title("en"),
                        "wholeRef": getattr(leaf, "wholeRef", None),
                        "refs": getattr(leaf, "refs", None),
                    }
                    for leaf in idx.get_alt_struct_leaves()
                ]
            )
        ),
    }

    all_versions = list(VersionSet({"title": title}))  # the state counts every version, whatever its title
    versions = [v for v in all_versions if not is_excluded(v.versionTitle)]
    vs = None
    try:
        vs = VersionState(title)
        out["vstate"] = {
            "content": sha(capture(lambda: vs.content)),
            "flags": capture(lambda: getattr(vs, "flags", None)),
            "first_section_ref": capture(lambda: getattr(vs, "first_section_ref", None)),
            "linksCount": capture(lambda: getattr(vs, "linksCount", None)),
            # recomputed now from the versions' text: what the availability rules compare (expected_rules.py)
            "recount": capture(_state_recounts, idx, all_versions),
        }
    except Exception as e:  # noqa: BLE001 -- pin it (e.g. a write attempted by VersionState() on a missing record)
        out["vstate"] = exception_record(e)

    if vs is not None:
        _refs_from_state(idx, vs, out)

    out["versions"] = capture(lambda: [_version_row(v) for v in versions])
    return out


def _shard(shard):
    from sefaria.model import library

    indexes = sorted(
        (i for i in library.all_index_records() if not is_excluded(i.title) and _shard_of(i.title) == shard),
        key=lambda i: i.title,
    )
    return {idx.title: capture(_index_fingerprint, idx) for idx in indexes}


@pytest.mark.parametrize("shard", range(SHARDS))
def test_library_fingerprints(shard):
    check(SUITE, "fingerprints", f"shard-{shard:02d}-of-{SHARDS}", lambda: _shard(shard))


@pytest.mark.parametrize("subject", cases.LINK_AGGREGATE_SUBJECTS)
def test_link_aggregates(subject):
    check(SUITE, "link_aggregates", subject, lambda: cases.library_call(subject))


def test_library_orphan_records():
    """Version / VersionState records whose title matches no Index (reachable only through the raw sets)."""
    from sefaria.model import IndexSet, VersionSet
    from sefaria.model.version_state import VersionStateSet

    def orphans():
        titles = set(IndexSet().distinct("title"))
        return {
            # distinct() order is undefined
            "version_titles": multiset(
                t for t in VersionSet().distinct("title") if t not in titles and not is_excluded(t)
            ),
            "vstate_titles": multiset(
                t for t in VersionStateSet().distinct("title") if t not in titles and not is_excluded(t)
            ),
        }

    check(SUITE, "orphans", "all", orphans)
