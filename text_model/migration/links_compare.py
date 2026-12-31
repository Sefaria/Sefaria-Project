"""Compare the links Postgres holds with the links Sefaria serves from Mongo, for a random sample of refs.

    ./venv/bin/python manage.py check_text_model_links --segments 300 --ranges 50 --report <file.md>

For each sampled ref (a segment, or a range or section) the Mongo side is what Sefaria does today: `LinkSet(Ref(tref))`
(the links with an end at or below the ref, matched through `expandedRefs0/1`), every link read as the client would
get it (type, auto, generated_by, inline reference, essay versions and displayed text, ...). The Postgres side is
rebuilt from the tables alone: the links with an end on one of the ref's chunks, or on an anchor whose ordinal range
covers them or whose node contains them, with the link type slug, provenance, inline marker and the detail rows.

A link is identified by its two targets (a chunk, or an anchor's range / node), taken for the Mongo link from the
ref cache of the load and for the Postgres link from its ends. Differences are listed by kind:

* `missing_in_pg_unresolved_end` / `missing_in_pg_duplicate_dropped`: the Mongo link was not loaded for a reason the
  loader flagged (`link_end_unresolved`, `duplicate_link_dropped`);
* `missing_in_pg_unexplained`: not loaded and not flagged (a loader bug or a stale load);
* `extra_in_pg`: Postgres links the ref touches that Sefaria does not return;
* `position_mismatch`, `type_mismatch` (after the merge mapping), `auto_mismatch`, `generated_by_mismatch`,
  `inline_reference_mismatch`, `found_in_edition_mismatch`, `score_mismatch`, `detail_mismatch` (charLevelData,
  essay versions and displayedText);
* `chunk_text_mismatch`: for a sample of chunk ends the text Sefaria returns for the Mongo ref is not the text of the
  Postgres chunk (checks the ref resolution independently of the loader's own resolver);
* `anchor_span_mismatch`: an anchor covers more chunks than the Mongo ref has segments, or none.

The "other end's normalized ref" of the task is compared as its target identity, not as a string: building a
Sefaria ref string from a chunk is the job of the read layer, not of the loader.
"""

from __future__ import annotations

import random
import re
from collections import Counter, defaultdict

from text_model.migration.base import SIDE_SCHEMA
from text_model.migration.links import (
    LINK_REF,
    EditionLookup,
    EndInfo,
    coerce_auto,
    lookup_refs,
    merge_link_type,
)

KINDS = [
    "missing_in_pg_unresolved_end",
    "missing_in_pg_duplicate_dropped",
    "missing_in_pg_unexplained",
    "extra_in_pg",
    "position_mismatch",
    "type_mismatch",
    "auto_mismatch",
    "generated_by_mismatch",
    "inline_reference_mismatch",
    "found_in_edition_mismatch",
    "score_mismatch",
    "detail_mismatch",
    "chunk_text_mismatch",
    "anchor_span_mismatch",
]


def sample_refs(ctx, n_segments: int, n_ranges: int, rng: random.Random):
    """Random segment refs and range / section refs, taken from random link ends (the cache tells which is which)."""
    segments, ranges = [], []
    tries = 0
    while (len(segments) < n_segments or len(ranges) < n_ranges) and tries < 20:
        tries += 1
        docs = list(ctx.mongo.links.aggregate([{"$sample": {"size": 2000}}, {"$project": {"refs": 1}}]))
        refs = {r for d in docs for r in d["refs"] if isinstance(r, str)}
        infos = lookup_refs(ctx, refs)
        pool = sorted(refs)
        rng.shuffle(pool)
        for r in pool:
            info = infos[r]
            if info.kind == "chunk" and len(segments) < n_segments and r not in segments:
                segments.append(r)
            elif info.kind in ("range", "section") and len(ranges) < n_ranges and r not in ranges:
                ranges.append(r)
    return segments, ranges


def span_of(ctx, info: EndInfo):
    """(structure_id, ordinal_lo, ordinal_hi) of the sampled ref."""
    return info.structure_id, info.ordinal_lo, info.ordinal_hi


TOUCHING_SQL = """
WITH RECURSIVE q AS (
    SELECT chunk_id, node_id FROM placement WHERE structure_id = %(s)s AND ordinal BETWEEN %(lo)s AND %(hi)s
), up AS (
    SELECT DISTINCT node_id FROM q
    UNION
    SELECT n.parent_id FROM node n JOIN up ON n.node_id = up.node_id WHERE n.parent_id IS NOT NULL
)
SELECT link_id FROM link_end WHERE chunk_id IN (SELECT chunk_id FROM q)
UNION
SELECT e.link_id FROM link_end e JOIN anchor a ON a.anchor_id = e.anchor_id
 WHERE a.structure_id = %(s)s AND a.ordinal_range && int8range(%(lo)s, %(hi)s, '[]')
UNION
SELECT e.link_id FROM link_end e JOIN anchor a ON a.anchor_id = e.anchor_id WHERE a.node_id IN (SELECT node_id FROM up)
"""

LINKS_SQL = f"""
SELECT l.link_id, t.slug, l.is_auto_generated, l.generated_by, l.score, l.inline_marker, ew.public_id,
       s.mongo_id,
       e.position, e.chunk_id, a.anchor_id, a.node_id, a.structure_id, a.start_chunk_id, a.end_chunk_id,
       d.edition_id, d.start_offset, d.end_offset, d.offset_unit, d.edition_selector, d.display_text_en,
       d.display_text_he
FROM link l
JOIN link_end e ON e.link_id = l.link_id
LEFT JOIN anchor a ON a.anchor_id = e.anchor_id
LEFT JOIN link_type t ON t.link_type_id = l.link_type_id
LEFT JOIN link_end_detail d ON d.link_end_id = e.link_end_id
LEFT JOIN {SIDE_SCHEMA}.link_source s ON s.link_id = l.link_id
LEFT JOIN LATERAL (SELECT public_id FROM edition_work WHERE edition_id = l.found_in_edition_id
                   ORDER BY public_id LIMIT 1) ew ON TRUE
WHERE l.link_id = ANY(%(ids)s)
ORDER BY l.link_id, e.position
"""


def anchor_key(node_id, structure_id, start, end):
    return f"n:{node_id}" if node_id is not None else f"r:{structure_id}:{start}:{end}"


def pg_links(ctx, link_ids: list[int]) -> dict:
    out = {}
    if not link_ids:
        return out
    with ctx.conn.cursor() as cur:
        cur.execute(LINKS_SQL, {"ids": link_ids})
        for row in cur.fetchall():
            (lid, slug, auto, gen, score, marker, public, mongo_id, pos, chunk, anchor, node, struct, a0, a1) = row[:15]
            detail = row[15:]
            rec = out.setdefault(
                lid,
                {
                    "link_id": lid,
                    "type": slug,
                    "auto": auto,
                    "generated_by": gen,
                    "score": float(score) if score is not None else None,
                    "marker": marker,
                    "found_in_public": public,
                    "mongo_id": mongo_id,
                    "ends": {},
                    "details": {},
                },
            )
            rec["ends"][pos] = f"c{chunk}" if chunk is not None else anchor_key(node, struct, a0, a1)
            if any(v is not None for v in detail):
                rec["details"][pos] = tuple(detail)
    return out


def mongo_record(doc, infos, editions: EditionLookup):
    refs = doc["refs"]
    ends = [infos[refs[0]], infos[refs[1]]]
    slug, _ = merge_link_type(doc.get("type"))
    auto, _ = coerce_auto(doc.get("auto"))
    details = {}
    cld = doc.get("charLevelData")
    if isinstance(cld, list) and len(cld) == 2:
        for pos, cd in enumerate(cld):
            unit = "char" if "startChar" in cd else "word"
            eid = editions.for_version(ends[pos].work_id, cd.get("versionTitle"), cd.get("language"))
            details[pos] = {
                "edition_id": eid,
                "start": cd.get("startChar", cd.get("startWord")),
                "end": cd.get("endChar", cd.get("endWord")),
                "unit": unit,
            }
    if doc.get("versions") and doc.get("displayedText"):
        for pos in (0, 1):
            d = details.setdefault(pos, {})
            d["selector"] = doc["versions"][pos].get("title")
            d["en"] = doc["displayedText"][pos].get("en")
            d["he"] = doc["displayedText"][pos].get("he")
    score = doc.get("score")
    return {
        "mongo_id": str(doc["_id"]),
        "refs": refs,
        "keys": [e.target_key() if e.ok else f"unresolved:{e.ref}" for e in ends],
        "ends": ends,
        "type": slug,
        "auto": auto,
        "generated_by": doc.get("generated_by"),
        "score": float(score) if isinstance(score, (int, float)) and not isinstance(score, bool) else None,
        "marker": doc.get("inline_reference"),
        "found_in_public": str(doc["source_text_oid"]).lower() if doc.get("source_text_oid") else None,
        "details": details,
    }


def compare_details(m_details: dict, pg_details: dict):
    """True when equal, False when different, None when equal except for the one expected difference: the rule
    `char_offsets_converted_to_plain_text`. Mongo detail dicts vs Postgres tuples
    (edition_id, start, end, unit, selector, en, he).

    Rule `char_offsets_converted_to_plain_text` (Decided 46): Mongo's `startChar`/`endChar` count characters of the
    stored HTML string; Postgres counts characters of `string.plain_text`, so tags, footnotes and the dibbur
    hamatchil no longer count. Either offset (or both) may move, the start staying put when no markup precedes it
    (e.g. Psalms 99 `[0, 82]` -> `[0, 60]`: `<b>`, `</b>`, `<small>`, `</small>` are 22 characters before the end). Taken
    as this rule only when everything else is equal and neither offset grew (removing markup only shrinks them)."""
    converted = False
    for pos in (0, 1):
        m, p = m_details.get(pos), pg_details.get(pos)
        if m is None and p is None:
            continue
        if m is None or p is None:
            return False
        want = (
            m.get("edition_id"),
            m.get("start"),
            m.get("end"),
            m.get("unit"),
            m.get("selector"),
            m.get("en"),
            m.get("he"),
        )
        if want == tuple(p):
            continue
        if (
            m.get("unit") == "char"
            and p[3] == "char"
            and want[:1] + want[4:] == p[:1] + tuple(p[4:])
            and None not in (want[1], want[2], p[1], p[2])
            and p[1] <= want[1]
            and p[2] <= want[2]
        ):
            converted = True
            continue
        return False
    return None if converted else True


def explained_by_problems(ctx, mongo_ids: list[str]) -> dict[str, str]:
    """mongo id -> problem code of the load that explains why the link is not in Postgres."""
    out = {}
    if not mongo_ids:
        return out
    with ctx.problem_conn.cursor() as cur:
        cur.execute(
            f"SELECT key, code FROM {SIDE_SCHEMA}.problem WHERE domain = 'links' AND "
            "code IN ('link_end_unresolved', 'duplicate_link_dropped', 'link_bad_document') AND key = ANY(%s)",
            (mongo_ids,),
        )
        for key, code in cur.fetchall():
            out[key] = code
    return out


def strip_text(s) -> str:
    """Text without tags, footnotes and whitespace."""
    if isinstance(s, list):
        s = " ".join(str(x) for x in s)
    s = re.sub(r'<sup[^>]*class="footnote-marker"[^>]*>.*?</sup>|<i class="footnote">.*?</i>', "", s or "", flags=re.S)
    return re.sub(r"\s+", "", re.sub(r"<[^>]*>", "", s))


def chunk_texts(ctx, chunk_id: int) -> list[str]:
    """The stripped texts of the chunk's strings: the body, the dibbur hamatchil, and dibbur hamatchil + body (the
    stored string is the bold dibbur hamatchil followed by the body)."""
    with ctx.conn.cursor() as cur:
        cur.execute(
            "SELECT s.plain_text, s.dibbur_hamatchil FROM chunk_edition ce JOIN string s "
            "ON s.string_id = ANY(ce.string_ids) WHERE ce.chunk_id = %s",
            (chunk_id,),
        )
        out = []
        for p, d in cur.fetchall():
            out += [strip_text(p or ""), strip_text(d or ""), strip_text((d or "") + (p or ""))]
        return out


def check_chunk_text(ctx, info: EndInfo) -> bool | None:
    """Does the text Sefaria returns for the ref appear among the texts of the chunk the loader chose?"""
    from sefaria.model import Ref

    try:
        oref = Ref(info.ref)
        texts = []
        for lang in ("he", "en"):
            t = strip_text(oref.text(lang).text)
            if t:
                texts.append(t)
    except Exception:
        return None
    if not texts:
        return None
    pg = [t for t in chunk_texts(ctx, info.chunk_id) if t]
    if not pg:
        return None  # no stored string (a dictionary entry is rendered from JSON): nothing to compare
    # the first 40 characters: the strings can differ at the end (footnotes, edited text) without being another segment
    return any(a[:40] in b or b[:40] in a for a in texts for b in pg)


def compare_ref(ctx, tref: str, editions, rng, result, text_budget):
    from sefaria.model import Ref
    from sefaria.model.link import LinkSet

    info = lookup_refs(ctx, {tref})[tref]
    if not info.ok or info.structure_id is None:
        result["skipped_refs"][tref] = info.reason or info.kind
        return
    structure, lo, hi = span_of(ctx, info)
    oref = Ref(tref)
    docs = [{**link.contents(), "_id": link._id} for link in LinkSet(oref)]
    ref_set = {r for d in docs for r in d["refs"] if isinstance(r, str)}
    infos = lookup_refs(ctx, ref_set)
    mrecs = defaultdict(list)
    for d in docs:
        if isinstance(d.get("refs"), list) and len(d["refs"]) == 2 and all(isinstance(r, str) for r in d["refs"]):
            r = mongo_record(d, infos, editions)
            mrecs[tuple(sorted(r["keys"]))].append(r)
    with ctx.conn.cursor() as cur:
        cur.execute(TOUCHING_SQL, {"s": structure, "lo": lo, "hi": hi})
        touching = [r[0] for r in cur.fetchall()]
    precs = defaultdict(list)
    for rec in pg_links(ctx, touching).values():
        precs[tuple(sorted(rec["ends"][p] for p in (0, 1) if p in rec["ends"]))].append(rec)
    result["links_mongo"] += len(docs)
    result["links_pg"] += len(touching)

    def note(kind, detail):
        result["kinds"][kind] += 1
        if len(result["examples"][kind]) < 6:
            result["examples"][kind].append(f"{tref}: {detail}")

    for key, ms in mrecs.items():
        ps = precs.get(key)
        if not ps:
            why = explained_by_problems(ctx, [m["mongo_id"] for m in ms])
            for m in ms:
                code = why.get(m["mongo_id"])
                kind = {
                    "link_end_unresolved": "missing_in_pg_unresolved_end",
                    "link_bad_document": "missing_in_pg_unresolved_end",
                    "duplicate_link_dropped": "missing_in_pg_duplicate_dropped",
                }.get(code, "missing_in_pg_unexplained")
                note(kind, f"{m['mongo_id']} {m['refs']}")
            continue
        by_mongo = {p["mongo_id"]: p for p in ps}
        for m in ms:
            p = by_mongo.get(m["mongo_id"])
            if p is None:
                why = explained_by_problems(ctx, [m["mongo_id"]])
                note(
                    "missing_in_pg_duplicate_dropped"
                    if why.get(m["mongo_id"]) == "duplicate_link_dropped"
                    else "missing_in_pg_unexplained",
                    f"{m['mongo_id']} {m['refs']}",
                )
                continue
            result["links_compared"] += 1
            if [p["ends"].get(0), p["ends"].get(1)] != m["keys"]:
                note("position_mismatch", f"{m['mongo_id']} pg {p['ends']} mongo {m['keys']}")
            if p["type"] != m["type"]:
                note("type_mismatch", f"{m['mongo_id']} mongo {m['type']!r} pg {p['type']!r}")
            if p["auto"] != m["auto"]:
                note("auto_mismatch", f"{m['mongo_id']} mongo {m['auto']} pg {p['auto']}")
            if p["generated_by"] != m["generated_by"]:
                note("generated_by_mismatch", f"{m['mongo_id']} mongo {m['generated_by']!r} pg {p['generated_by']!r}")
            if p["marker"] != m["marker"]:
                note("inline_reference_mismatch", f"{m['mongo_id']} mongo {m['marker']!r} pg {p['marker']!r}")
            want_found = (
                m["found_in_public"] if m["found_in_public"] and editions.for_public_id(m["found_in_public"]) else None
            )
            if (p["found_in_public"] is not None) != (want_found is not None) or (
                want_found and editions.for_public_id(want_found) != editions.for_public_id(p["found_in_public"])
            ):
                note(
                    "found_in_edition_mismatch",
                    f"{m['mongo_id']} mongo {m['found_in_public']} pg {p['found_in_public']}",
                )
            if (p["score"] is None) != (m["score"] is None) or (
                m["score"] is not None and abs(p["score"] - m["score"]) > 1e-9
            ):
                note("score_mismatch", f"{m['mongo_id']} mongo {m['score']} pg {p['score']}")
            same = compare_details(m["details"], p["details"])
            if same is False:
                note("detail_mismatch", f"{m['mongo_id']} mongo {m['details']} pg {p['details']}")
            elif same is None:
                result["char_offsets_differ"] += 1
            if text_budget[0] > 0 and rng.random() < 0.2:
                for e in m["ends"]:
                    if e.kind == "chunk" and e.ref != tref and text_budget[0] > 0:
                        text_budget[0] -= 1
                        ok = check_chunk_text(ctx, e)
                        result["chunk_text_checked"] += 1
                        if ok is False:
                            note("chunk_text_mismatch", f"{m['mongo_id']} {e.ref} chunk {e.chunk_id}")
                        elif ok is None:
                            result["chunk_text_unchecked"] += 1
    for key, ps in precs.items():
        if key not in mrecs:
            for p in ps:
                note("extra_in_pg", f"link {p['link_id']} mongo {p['mongo_id']} ends {p['ends']}")
    # anchor spans of the other ends
    for ms in mrecs.values():
        for m in ms[:2]:
            for e in m["ends"]:
                if e.kind in ("range", "section") and e.start_chunk_id is not None:
                    try:
                        seg = len(Ref(e.ref).all_segment_refs())
                    except Exception:
                        continue
                    with ctx.conn.cursor() as cur:
                        cur.execute(
                            "SELECT count(*) FROM placement WHERE structure_id = %s AND ordinal BETWEEN %s AND %s",
                            (e.structure_id, e.ordinal_lo, e.ordinal_hi),
                        )
                        n = cur.fetchone()[0]
                    result["anchor_spans_checked"] += 1
                    if n > seg or (seg > 0 and n == 0):
                        note("anchor_span_mismatch", f"{e.ref}: {n} chunks, {seg} segment refs")


def run_comparison(ctx, n_segments=300, n_ranges=50, seed=None, text_checks=150):
    rng = random.Random(seed)
    segments, ranges = sample_refs(ctx, n_segments, n_ranges, rng)
    editions = EditionLookup.load(ctx)
    result = {
        "kinds": Counter(dict.fromkeys(KINDS, 0)),
        "examples": defaultdict(list),
        "skipped_refs": {},
        "links_mongo": 0,
        "links_pg": 0,
        "links_compared": 0,
        "char_offsets_differ": 0,
        "chunk_text_checked": 0,
        "chunk_text_unchecked": 0,
        "anchor_spans_checked": 0,
        "segments": len(segments),
        "ranges": len(ranges),
        "seed": seed,
        "sampled": {"segments": segments, "ranges": ranges},
    }
    budget = [text_checks]
    for tref in segments + ranges:
        compare_ref(ctx, tref, editions, rng, result, budget)
        ctx.conn.rollback()
    return result


def render(result: dict) -> str:
    lines = [
        "# Links: Postgres vs Mongo comparison",
        "",
        f"Sample: {result['segments']} segment refs and {result['ranges']} range / section refs taken from random link "
        f"ends (seed {result['seed']}). {len(result['skipped_refs'])} sampled refs skipped (they do not resolve).",
        "",
        f"Mongo links returned by `LinkSet(ref)`: {result['links_mongo']:,}; Postgres links touching the refs: "
        f"{result['links_pg']:,}; compared field by field (same two targets and same Mongo `_id`): "
        f"{result['links_compared']:,}. Chunk text checks: {result['chunk_text_checked']:,} "
        f"({result['chunk_text_unchecked']:,} with no text to check); anchor span checks: "
        f"{result['anchor_spans_checked']:,}. Char offsets that differ from Mongo's (converted to plain text): "
        f"{result['char_offsets_differ']:,} (expected rule `char_offsets_converted_to_plain_text`: "
        "an HTML offset becomes a plain-text offset, so it can only shrink; they are not counted as `detail_mismatch`).",
        "",
        "| Difference | Count |",
        "|---|---:|",
    ]
    for k in KINDS:
        lines.append(f"| `{k}` | {result['kinds'][k]:,} |")
    lines.append("")
    for k in KINDS:
        if result["examples"][k]:
            lines += [f"### `{k}` examples", ""] + [f"* {e}" for e in result["examples"][k]] + [""]
    if result["skipped_refs"]:
        lines += ["### Skipped sampled refs", ""] + [
            f"* {r}: {why}" for r, why in list(result["skipped_refs"].items())[:10]
        ]
    return "\n".join(lines)


__all__ = ["run_comparison", "render", "LINK_REF"]
