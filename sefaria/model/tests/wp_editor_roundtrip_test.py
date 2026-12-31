"""
Editor round trip on Postgres (complete-model.md Decided 58): every editor of step4_surface_inventory.md 2.1 posts back
the HTML it loaded. For a sample of real strings covering every markup feature, the string is read as the API serves
it, saved unchanged through the real save path (`tracker.modify_text`) into a fixture work whose node, edition pair and
candidacy match the source's, and then

* the stored pieces (STRING, STRING_STYLE / FOOTNOTE / MARKER rows, footnote bodies, citation targets) must equal the
  pieces the loader stored for the source string, and
* the text read back must be the HTML that was posted.

The sample is a repeatable TABLESAMPLE of CHUNK_EDITION plus targeted picks for the rare kinds. The per-kind results
are written to docs/text-data-model/reports/editor_roundtrip.md when WP_EDITOR_ROUNDTRIP_REPORT is set.
"""

import os
from collections import Counter, defaultdict

import pytest

import sefaria.model as model
import sefaria.tracker as tracker
from sefaria.model.tests.write_path_support import BACKEND, TEST_UID, TitleRegistry, simple_index_dict, vtitle

pytestmark = pytest.mark.skipif(BACKEND != "postgres", reason="the stored pieces are Postgres rows")

PER_KIND = 6
REPORT = os.environ.get("WP_EDITOR_ROUNDTRIP_REPORT")


def _reader():
    from text_model.repository.library_docs import Reader

    return Reader()


def _kinds(parsed, dash_pair):
    """The markup features one parsed string shows (`dash_pair`: the pair in force is a dash-form pair)."""
    out = set()
    if parsed.raw_html is not None:
        return {"raw_html"}
    if parsed.dibbur_hamatchil is not None:
        out.add("dh_dash_form" if dash_pair else "dh_bold_form")
    for s in parsed.styles:
        out.add(f"style:{s.style}")
    for m in parsed.markers:
        out.add(f"marker:{m.kind}")
    for f in parsed.footnotes:
        out.add("footnote")
        if f.body is not None and (f.body.styles or f.body.markers or f.body.footnotes or f.body.raw_html):
            out.add("footnote_nested_markup")
        if f.body is None:
            out.add("footnote_marker_only")
    if not out:
        out.add("plain")
    return out


def _sample():
    """[(kind, html, source pieces, is candidate, dash work, (close, separator))]: real strings, PER_KIND per kind."""
    from text_model.markup.model import resolve_dh_pair
    from text_model.migration.dh_candidates import DASH_SEPARATOR
    from text_model.repository import text_content

    reader = _reader()
    rows = reader.fetch(
        """SELECT ce.chunk_id, ce.edition_id, ce.string_ids, c.work_id, n.is_segment_level_dibbur_hamatchil,
                  coalesce(d.is_candidate, false), coalesce(d.is_dash_candidate, false), p.address_numbers
           FROM chunk_edition ce TABLESAMPLE SYSTEM (1) REPEATABLE (42)
           JOIN chunk c ON c.chunk_id = ce.chunk_id
           JOIN placement p ON p.chunk_id = c.chunk_id
           JOIN node n ON n.node_id = p.node_id
           JOIN work w ON w.work_id = c.work_id
           LEFT JOIN text_model_migration.dh_candidate_index d ON d.title = w.title
           WHERE array_length(ce.string_ids, 1) = 1 AND 0 <> ALL(p.address_numbers)"""
    )
    parsed = text_content.load_parsed(reader, [r[2][0] for r in rows])
    rules_cache = {}
    picked = defaultdict(list)
    for chunk_id, edition_id, ids, work_id, flagged, widened, dash, _addr in rows:
        p = parsed.get(ids[0])
        if p is None:
            continue
        if work_id not in rules_cache:
            rules_cache[work_id] = text_content.rules_for(reader, work_id, [r[1] for r in rows if r[3] == work_id])
        rules = rules_cache[work_id].get(edition_id)
        cand = bool(flagged or widened)
        is_dash = bool(dash)
        close, sep = resolve_dh_pair(rules)
        for kind in _kinds(p, is_dash and close == "" and bool(DASH_SEPARATOR.match(sep))):
            if len(picked[kind]) < PER_KIND:
                html = text_content.render_cells(reader, [(ids, None, rules)])[0]
                picked[kind].append((kind, html, p, cand, is_dash, resolve_dh_pair(rules), (chunk_id, edition_id)))
    return [x for v in picked.values() for x in v]


def _pieces(p):
    """A comparable form of a parsed string (no ids)."""
    return (
        p.plain_text,
        p.dibbur_hamatchil,
        p.raw_html,
        [(s.char_start, s.char_end, s.position, s.depth, s.style, s.html_attrs, s.tag_raw, s.html_attrs_raw,
          s.is_unclosed) for s in p.styles],
        [(m.char_start, m.char_end, m.position, m.depth, m.kind, m.marker_data, m.html_attrs_raw,
          m.target_chunk_id, m.target_anchor_id) for m in p.markers],
        [(f.char_start, f.position, f.depth, f.marker_label, f.html_attrs_raw, _pieces(f.body) if f.body else None)
         for f in p.footnotes],
    )  # fmt: skip


def _pieces_no_targets(p):
    """_pieces without citation targets (a fresh parse has none: they are resolved after the strings are written)."""
    return (
        p.plain_text,
        p.dibbur_hamatchil,
        p.raw_html,
        [(s.char_start, s.char_end, s.position, s.depth, s.style, s.html_attrs, s.tag_raw, s.html_attrs_raw,
          s.is_unclosed) for s in p.styles],
        [(m.char_start, m.char_end, m.position, m.depth, m.kind, m.marker_data, m.html_attrs_raw) for m in p.markers],
        [(f.char_start, f.position, f.depth, f.marker_label, f.html_attrs_raw,
          _pieces_no_targets(f.body) if f.body else None) for f in p.footnotes],
    )  # fmt: skip


def test_editor_round_trip():
    from text_model.repository import text_content
    from text_model.repository.addresses import AddressResolver

    sample = _sample()
    assert sample, "no strings sampled"
    reg = TitleRegistry()
    results = Counter()
    failures = defaultdict(list)
    try:
        groups = defaultdict(list)  # one fixture work per (candidacy, dash, pair)
        for item in sample:
            groups[(item[3], item[4], item[5])].append(item)
        for (cand, dash, pair), items in groups.items():
            title, he = reg.new("EditorRT")
            d = simple_index_dict(title, he, depth=2)
            if cand:
                d["schema"]["isSegmentLevelDiburHamatchil"] = True
            model.Index(d).save()
            vt = vtitle("EditorRT")
            tracker.modify_text(TEST_UID, model.Ref(f"{title} 1:1"), vt, "en", "seed", direction="ltr")
            _execute_pair(title, vt, pair, dash)
            for i, (kind, html, source, *_rest) in enumerate(items, start=2):  # noqa: B007
                ref = f"{title} 1:{i}"
                tracker.modify_text(TEST_UID, model.Ref(ref), vt, "en", html)
                back = model.Ref(ref).text("en", vtitle=vt).text
                reader = _reader()
                chunk = AddressResolver(reader.connection).resolve(model.Ref(ref)).placements[0].chunk_id
                (ids,) = reader.fetch(
                    "SELECT ce.string_ids FROM chunk_edition ce JOIN edition e USING (edition_id) "
                    "WHERE ce.chunk_id = %s AND e.title = %s",
                    (chunk, vt),
                )[0]
                stored = text_content.load_parsed(reader, ids)[ids[0]]
                sanitized = model.TextChunk.sanitize_text(html)
                if sanitized != html:
                    # the save path's sanitiser (bleach, before any storage: the same on MongoDB) changed the
                    # posted string; the stored pieces must then be a fresh loader parse of what was stored
                    from text_model.markup import parse
                    from text_model.markup.model import EditionRules

                    fresh = parse(sanitized, is_commentary_candidate=cand, edition_rules=EditionRules(*pair))
                    ok = _pieces_no_targets(stored) == _pieces_no_targets(fresh) and back == sanitized
                    results[(f"{kind} (changed by the sanitiser)", ok)] += 1
                    if not ok:
                        failures[kind].append({"html": html[:200], "sanitized": sanitized[:200], "read_back": back})
                    continue
                same_pieces = _pieces(stored) == _pieces(source)
                same_html = back == html
                results[(kind, same_pieces and same_html)] += 1
                if not (same_pieces and same_html):
                    failures[kind].append({"html": html[:200], "read_back": back[:200] if isinstance(back, str)
                                           else back, "pieces_equal": same_pieces})  # fmt: skip
    finally:
        reg.purge()
        _execute_pair(None, None, None, None, cleanup=True)
    lines = ["| Kind | Round-trips | Does not |", "|---|---:|---:|"]
    for kind in sorted({k for k, _ in results}):
        lines.append(f"| `{kind}` | {results[(kind, True)]} | {results[(kind, False)]} |")
    report = "\n".join(lines)
    print(report)
    for kind, fs in failures.items():
        print(kind, fs[:2])
    if REPORT:
        with open(REPORT, "w", encoding="utf-8") as f:
            f.write(report + "\n\n")
            for kind, fs in failures.items():
                f.write(f"* `{kind}`: {fs[:3]}\n")
    assert not failures, dict(failures)


_FIXTURE_CANDIDATES = []


def _execute_pair(title, vt, pair, dash, cleanup=False):
    """The fixture edition's dibbur hamatchil pair (an EDITION_WORK override, as the dh_pairs unit sets one) and,
    for a dash-form source, the fixture's row in the candidate table (removed at the end)."""
    from text_model.markup.constants import DEFAULT_DH_CLOSE, DEFAULT_DH_SEPARATOR
    from text_model.repository.write_unit import connect as connect_text_model

    conn = connect_text_model()
    try:
        with conn.cursor() as cur:
            if cleanup:
                for t in _FIXTURE_CANDIDATES:
                    cur.execute("DELETE FROM text_model_migration.dh_candidate_index WHERE title = %s", (t,))
            else:
                if pair != (DEFAULT_DH_CLOSE, DEFAULT_DH_SEPARATOR):
                    cur.execute(
                        "UPDATE edition_work SET dibbur_hamatchil_close = %s, dibbur_hamatchil_separator = %s "
                        "WHERE work_id = (SELECT work_id FROM work WHERE title = %s)",
                        (pair[0], pair[1], title),
                    )
                if dash:
                    cur.execute(
                        "INSERT INTO text_model_migration.dh_candidate_index (title, is_flagged, commentary_reasons, "
                        "strings, bold_start, dash_form, is_candidate, is_dash_candidate) "
                        "VALUES (%s, false, '{}', 1, 0, 1, false, true)",
                        (title,),
                    )
                    _FIXTURE_CANDIDATES.append(title)
        conn.commit()
    finally:
        conn.close()
