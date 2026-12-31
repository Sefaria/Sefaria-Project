"""Round-trip check: rebuild from Postgres what Sefaria (reading Mongo) says, for a set of works.

For each work:
1. Segment list. Postgres: the chunks placed under the jagged-array nodes of the default structure, in ordinal order,
   each turned into a ref string from Postgres data only (work title, node titles or term titles, default nodes
   skipped, NODE_LEVEL address types, displayed address numbers; Sefaria's AddressType.toStr formats a number).
   Sefaria: `library.get_index(title).all_segment_refs()` (normal strings). Codes: `segment_missing_in_pg`
   (`expected_empty_in_all_versions` when every version is empty there: empty placeholders are not migrated),
   `segment_extra_in_pg`, `segment_order_mismatch`.
2. Text per version. Sefaria: `Version.walk_thru_contents` over each version (virtual dictionary nodes left out),
   non-empty strings only. Postgres: the version's edition (EDITION_WORK.public_id), its chunk_edition rows, each
   string rebuilt with `text_model.markup.render` from STRING + STRING_STYLE / FOOTNOTE / MARKER rows (footnote bodies
   recursively) and the edition's dibbur hamatchil pair. Codes: `text_mismatch`, `version_segment_missing_in_pg`,
   `version_segment_extra_in_pg`, `version_missing_in_pg`.
3. Dictionaries (works with a DictionaryNode): for up to `--dictionary-sample` entries, `<node title>, <headword> <n>`
   for every segment n resolves through the RefResolver to the chunk placed at (position, n), and
   segment_count = len(as_strings()). Codes: `dictionary_ref_unresolved`, `dictionary_segment_count_mismatch`.

Reported by code with examples; nothing is written to the database.
"""

from __future__ import annotations

import copy
import time
from collections import Counter, defaultdict

from text_model.migration.base import Context
from text_model.migration.dh_candidates import is_expected_dash_bold
from text_model.migration.refs import RefResolver


class PgWork:
    def __init__(self, ctx: Context, title: str):
        self.ctx = ctx
        self.title = title
        r = ctx.execute(
            "SELECT w.work_id, s.structure_id FROM work w JOIN structure s ON s.work_id = w.work_id "
            "AND s.is_canonical WHERE w.title = %s",
            (title,),
        )
        self.work_id, self.structure_id = r[0] if r else (None, None)
        self.node_titles = {}
        if self.work_id is None:
            return
        nodes = ctx.execute(
            """SELECT n.node_id, n.parent_id, n.is_default,
                      coalesce((SELECT title_text FROM title t WHERE t.node_id = n.node_id AND t.language = 'en'
                                AND t.is_primary LIMIT 1),
                               (SELECT title_text FROM title t WHERE t.term_id = n.term_id AND t.language = 'en'
                                AND t.is_primary LIMIT 1))
               FROM node n WHERE n.structure_id = %s""",
            (self.structure_id,),
        )
        info = {nid: (parent, is_default, t) for nid, parent, is_default, t in nodes}
        for nid in info:
            parts = []
            cur = nid
            while cur is not None:
                parent, is_default, t = info[cur]
                if parent is None:
                    parts.append(title)
                elif not is_default:
                    parts.append(t or "?")
                cur = parent
            self.node_titles[nid] = ", ".join(reversed(parts))
        self.levels = defaultdict(list)
        for nid, level, at in ctx.execute(
            "SELECT node_id, level, address_type FROM node_level WHERE node_id IN "
            "(SELECT node_id FROM node WHERE structure_id = %s) ORDER BY node_id, level",
            (self.structure_id,),
        ):
            self.levels[nid].append(at)

    def tref(self, node_id, addr) -> str:
        from sefaria.model.schema import AddressType

        ats = self.levels.get(node_id, [])
        parts = []
        for i, n in enumerate(addr):
            at = ats[i] if i < len(ats) else "Integer"
            parts.append(AddressType.to_str_by_address_type(at, "en", n))
        return f"{self.node_titles[node_id]} {':'.join(parts)}"

    def segments(self):
        """[(tref, chunk_id)] in ordinal order (jagged-array nodes only)."""
        rows = self.ctx.execute(
            "SELECT p.node_id, p.address_numbers, p.chunk_id FROM placement p JOIN jagged_array_node j "
            "ON j.node_id = p.node_id AND 0 <> ALL(p.address_numbers) WHERE p.structure_id = %s ORDER BY p.ordinal",
            (self.structure_id,),
        )
        return [(self.tref(nid, addr), cid) for nid, addr, cid in rows]


def load_parsed(ctx: Context, string_ids: list[int]) -> dict:
    """string_id -> ParsedString rebuilt from the rows (footnote bodies recursively)."""
    from text_model.markup import FootnoteRow, MarkerRow, ParsedString, StyleRow

    out = {}
    pending = list(set(string_ids))
    while pending:
        rows = ctx.execute(
            "SELECT string_id, plain_text, dibbur_hamatchil, raw_html FROM string WHERE string_id = ANY(%s)", (pending,)
        )
        for sid, plain, dh, raw in rows:
            out[sid] = ParsedString(plain_text=plain, dibbur_hamatchil=dh, raw_html=raw)
        for r in ctx.execute(
            "SELECT string_id, char_start, char_end, position, depth, style, html_attrs, tag_raw, html_attrs_raw, "
            "is_unclosed FROM string_style WHERE string_id = ANY(%s) ORDER BY string_id, position",
            (pending,),
        ):
            out[r[0]].styles.append(StyleRow(*r[1:]))
        for r in ctx.execute(
            "SELECT string_id, char_start, char_end, position, depth, kind, marker_data, html_attrs_raw, "
            "target_chunk_id, target_anchor_id FROM string_marker WHERE string_id = ANY(%s) "
            "ORDER BY string_id, position",
            (pending,),
        ):
            out[r[0]].markers.append(MarkerRow(*r[1:]))
        bodies = []
        fns = []
        for r in ctx.execute(
            "SELECT string_id, char_start, position, depth, marker_label, html_attrs_raw, body_string_id "
            "FROM string_footnote WHERE string_id = ANY(%s) ORDER BY string_id, position",
            (pending,),
        ):
            fn = FootnoteRow(char_start=r[1], position=r[2], depth=r[3], marker_label=r[4], html_attrs_raw=r[5])
            out[r[0]].footnotes.append(fn)
            if r[6] is not None:
                bodies.append(r[6])
                fns.append((fn, r[6]))
        pending = [b for b in bodies if b not in out]
        # attach after the bodies are loaded (next loop iteration fills them)
        out.setdefault("_attach", []).extend(fns)
    for fn, bid in out.pop("_attach", []):
        fn.body = out.get(bid)
    return out


def sefaria_version_segments(version, schema) -> list[tuple[str, str]]:
    from sefaria.model.schema import DictionaryNode

    def strip_virtual(n):
        n = dict(n)
        if "nodes" in n:
            n["nodes"] = [strip_virtual(c) for c in n["nodes"] if c.get("nodeType") != DictionaryNode.__name__]
        return n

    out = []
    version.walk_thru_contents(
        lambda s, tref, he, v: out.append((tref, s)), schema=strip_virtual(copy.deepcopy(schema))
    )
    return [(t, s) for t, s in out if isinstance(s, str) and s.strip()]


def check_work(
    ctx: Context, title: str, counts: Counter, examples: dict, dictionary_sample: int = 300, max_examples: int = 8
):
    from sefaria.model import Version, library
    from text_model.markup import EditionRules, render

    def bad(code, detail):
        counts[code] += 1
        lst = examples.setdefault(code, [])
        if len(lst) < max_examples:
            lst.append(f"{title}: {detail}")

    pg = PgWork(ctx, title)
    if pg.work_id is None:
        bad("work_missing_in_pg", "")
        return
    index = library.get_index(title)
    # 1. segment list
    pg_segs = pg.segments()
    pg_refs = [t for t, _ in pg_segs]
    try:
        sef_refs = [r.normal() for r in index.all_segment_refs()]
    except Exception as exc:
        # Sefaria's index-level call fails on some works (e.g. with a DictionaryNode); fall back to its per-node call
        from sefaria.model.schema import JaggedArrayNode

        counts["sefaria_index_all_segment_refs_failed_used_per_node"] += 1
        sef_refs = []
        try:
            for leaf in index.nodes.get_leaf_nodes():
                if isinstance(leaf, JaggedArrayNode):
                    sef_refs += [r.normal() for r in leaf.ref().all_segment_refs()]
        except Exception as exc2:
            sef_refs = None
            bad("sefaria_all_segment_refs_failed", f"{type(exc).__name__}: {exc}; per node: {exc2}")
    # 2. text per version, one version in memory at a time
    chunk_ref = {cid: t for t, cid in pg_segs}
    ew = dict(ctx.execute("SELECT public_id, edition_id FROM edition_work WHERE work_id = %s", (pg.work_id,)))
    from text_model.migration.dh_candidates import dh_rules

    rules = {e: r for (e, _w), r in dh_rules(ctx.execute, "ew.work_id = %s", (pg.work_id,)).items()}
    nonempty_anywhere = set()
    for d in ctx.mongo.texts.find({"title": title}, {"_id": 1}):
        v = Version().load({"_id": d["_id"]})
        pid = str(v._id)
        try:
            sef = dict(sefaria_version_segments(v, index.schema))
        except Exception as exc:
            bad("sefaria_walk_failed", f"{v.versionTitle}: {type(exc).__name__}: {exc}")
            continue
        nonempty_anywhere.update(sef)
        eid = ew.get(pid)
        if eid is None:
            bad("version_missing_in_pg", v.versionTitle)
            continue
        ce = ctx.execute(
            "SELECT ce.chunk_id, ce.string_ids FROM chunk_edition ce WHERE ce.edition_id = %s AND "
            "ce.chunk_id = ANY(%s)",
            (eid, list(chunk_ref)),
        )
        parsed = load_parsed(ctx, [s for _, sids in ce for s in sids])
        pg_text = {}
        for cid, sids in ce:
            pg_text[chunk_ref[cid]] = "".join(render(parsed[s], edition_rules=rules.get(eid)) for s in sids)
        del parsed, v
        counts["version_segments_sefaria"] += len(sef)
        counts["version_segments_pg"] += len(pg_text)
        for t, s in sef.items():
            if t not in pg_text:
                bad("version_segment_missing_in_pg", f"{t} [{d['_id']}]")
            elif pg_text[t] != s:
                if is_expected_dash_bold(s, pg_text[t]):
                    # named expected difference (owner ruling E): a split dash-form DH renders bold
                    counts["expected_dash_dh_rendered_bold"] += 1
                    lst = examples.setdefault("expected_dash_dh_rendered_bold", [])
                    if len(lst) < 8:
                        lst.append(f"{title}: {t}: sefaria {s[:50]!r} pg {pg_text[t][:57]!r}")
                else:
                    bad("text_mismatch", f"{t} [{d['_id']}]: sefaria {s[:60]!r} pg {pg_text[t][:60]!r}")
            else:
                counts["text_identical"] += 1
        for t in pg_text:
            if t not in sef:
                bad("version_segment_extra_in_pg", f"{t} [{d['_id']}]")
    # 1b. compare the segment lists (needs the union of non-empty segments over all versions)
    counts["segments_pg"] += len(pg_refs)
    if sef_refs is not None:
        counts["segments_sefaria"] += len(sef_refs)
        pg_set, sef_set = set(pg_refs), set(sef_refs)
        if len(pg_set) != len(pg_refs):
            bad("duplicate_ref_in_pg", [r for r, n in Counter(pg_refs).items() if n > 1][:3])
        for r in sef_refs:
            if r not in pg_set:
                if r in nonempty_anywhere:
                    bad("segment_missing_in_pg", r)
                else:
                    counts["expected_empty_in_all_versions"] += 1
        for r in pg_refs:
            if r not in sef_set:
                # text exists in some version but Sefaria's (vstate-based) segment list omits it: a stale state
                bad("segment_extra_in_pg_text_exists_in_mongo" if r in nonempty_anywhere else "segment_extra_in_pg", r)
        common_pg = [r for r in pg_refs if r in sef_set]
        common_sef = [r for r in sef_refs if r in pg_set]
        if common_pg != common_sef:
            diffs = [i for i, (x, y) in enumerate(zip(common_pg, common_sef)) if x != y]
            first = diffs[0] if diffs else min(len(common_pg), len(common_sef))
            bad(
                "segment_order_mismatch",
                f"first difference at {first}: pg {common_pg[first : first + 1]} "
                f"sefaria {common_sef[first : first + 1]}",
            )
    # 3. dictionaries
    check_dictionaries(ctx, title, index, counts, bad, dictionary_sample)


def check_dictionaries(ctx, title, index, counts, bad, sample):
    from sefaria.model.lexicon import LexiconEntrySubClassMapping
    from sefaria.model.schema import DictionaryNode

    resolver = RefResolver(ctx)
    for node in index.nodes.get_leaf_nodes() if hasattr(index.nodes, "get_leaf_nodes") else []:
        if not isinstance(node, DictionaryNode):
            continue
        name = node.lexiconName
        cls = LexiconEntrySubClassMapping.class_factory(name)
        lid = ctx.ids.get("lexicon", name)
        rows = ctx.execute(
            "SELECT e.ref_headword, e.segment_count, e.first_chunk_id, p.address_numbers[1] FROM lexicon_entry e "
            "JOIN placement p ON p.chunk_id = e.first_chunk_id WHERE e.lexicon_id = %s ORDER BY p.ordinal",
            (lid,),
        )
        step = max(1, len(rows) // sample) if sample else 1
        for hw, n, _first, position in rows[::step]:
            doc = ctx.mongo.lexicon_entry.find_one({"parent_lexicon": name, "headword": hw})
            if doc is None:
                bad("dictionary_entry_missing_in_mongo", hw)
                continue
            expected = len(cls(doc).as_strings())
            counts["dictionary_entries_checked"] += 1
            if expected != n:
                bad("dictionary_segment_count_mismatch", f"{hw}: pg {n} sefaria {expected}")
            for s in range(1, n + 1):
                tref = f"{node.full_title('en')}, {hw} {s}"
                r = resolver.resolve(tref)
                pl = (
                    ctx.execute("SELECT address_numbers FROM placement WHERE chunk_id = %s", (r.chunk_id,))
                    if r.kind == "chunk"
                    else None
                )
                if r.kind != "chunk" or not pl or list(pl[0][0]) != [position, s]:
                    bad("dictionary_ref_unresolved", f"{tref}: {r.kind} {r.reason}")
                else:
                    counts["dictionary_refs_resolved"] += 1


def run_check(ctx: Context, titles: list[str], report_path: str | None, dictionary_sample: int = 300) -> Counter:
    counts, examples = Counter(), {}
    started = time.time()
    for i, t in enumerate(titles, 1):
        try:
            check_work(ctx, t, counts, examples, dictionary_sample)
        except Exception:
            import traceback

            counts["check_failed"] += 1
            examples.setdefault("check_failed", []).append(f"{t}: {traceback.format_exc()[-600:]}")
        ctx.conn.rollback()
        ctx.log(f"round trip {i}/{len(titles)} {t}")
    info_codes = {
        "expected_dash_dh_rendered_bold",
        "sefaria_index_all_segment_refs_failed_used_per_node",
        "segments_pg",
        "segments_sefaria",
        "version_segments_sefaria",
        "version_segments_pg",
        "text_identical",
        "expected_empty_in_all_versions",
        "dictionary_entries_checked",
        "dictionary_refs_resolved",
    }
    lines = [
        "# Round-trip check",
        "",
        f"Generated {time.strftime('%Y-%m-%d %H:%M:%S')} by `check_text_model_roundtrip` in "
        f"{(time.time() - started) / 60:.1f} min over {len(titles)} works: {', '.join(titles)}.",
        "",
        "## Totals",
        "",
        "| Counter | Value |",
        "|---|---:|",
    ]
    for k in sorted(info_codes):
        lines.append(f"| {k} | {counts.get(k, 0):,} |")
    lines += [
        "",
        "## Expected differences (named rules)",
        "",
        "`expected_dash_dh_rendered_bold`: a dash-form dibbur hamatchil split in bucket D renders inside "
        "`<b>`...`</b>` (owner ruling E, `dh_candidates.DASH_DH_SPLIT`); the rest of the string is unchanged.",
        "",
    ]
    for e in examples.get("expected_dash_dh_rendered_bold", []):
        lines.append(f"* {e.replace('|', '/')[:300]}")
    lines += ["", "## Mismatches by code", "", "| Code | Count | Examples |", "|---|---:|---|"]
    mism = [(k, v) for k, v in counts.most_common() if k not in info_codes]
    for k, v in mism:
        ex = "<br>".join(e.replace("|", "/").replace("\n", " ")[:250] for e in examples.get(k, []))
        lines.append(f"| `{k}` | {v:,} | {ex} |")
    if not mism:
        lines.append("| (none) | 0 | |")
    if report_path:
        with open(report_path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    return counts
