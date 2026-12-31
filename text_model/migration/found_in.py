"""Recovering `link.found_in_edition_id` for links whose `source_text_oid` names a version that no longer exists
(owner ruling 13, 2026-11-26).

A link generated from a text (`add_links_from_text`) records the `_id` of the version it was found in. When a version
is deleted and re-uploaded (or replaced), the id dangles. The edition is recovered only where it can be done
confidently, by these rules, tried in order for each dangling id:

* `history_record`: a `history` document records the id as a version (old or new values) of a version that still
  exists (renames and replacements recorded by the site).
* `single_version_of_source_work`: the work the citations were found in has exactly one migrated version. The source
  work is the work common to one end of every link carrying that id (a single link with ends in two works is
  ambiguous and not recovered).
* `only_version_with_text_at_all_sources`: exactly one migrated version of the source work has text at every source
  end of the id's links (the deleted version had text there; a version without it cannot be the one).

Everything else keeps `found_in_edition_id` null and is reported (`source_edition_not_found`) with the reason.
The full result is written to `reports/found_in_recovery.md`.
"""

from __future__ import annotations

import os
import time
from collections import Counter, defaultdict

import bson

from text_model.migration.base import Context

RULES = ("history_record", "single_version_of_source_work", "only_version_with_text_at_all_sources")


def dangling_ids(ctx: Context, by_public: dict) -> dict[str, list]:
    """{dangling id (lower-case hex): [link docs (refs only)]} for ids that name no migrated version."""
    out = defaultdict(list)
    query = {"source_text_oid": {"$nin": [None, ""]}}
    for d in ctx.mongo.links.find(query, {"source_text_oid": 1, "refs": 1}):
        oid = str(d["source_text_oid"]).lower()
        if len(oid) != 24 or oid in by_public:
            continue
        out[oid].append(d)
    return out


def _work_of(tref, cache):
    if tref in cache:
        return cache[tref]
    from sefaria.model import Ref

    try:
        title = Ref(tref).index.title
    except Exception:
        title = None
    cache[tref] = title
    return title


def recover(ctx: Context, lookup) -> dict[str, tuple[int, str]]:
    """{dangling id: (edition_id, rule)}; also writes the report and records the counts as stats."""
    from text_model.migration.refs import RefResolver

    by_public = lookup.by_public
    dangling = dangling_ids(ctx, by_public)
    mongo_ids = set()
    if dangling:
        oids = [bson.ObjectId(o) for o in dangling if bson.ObjectId.is_valid(o)]
        mongo_ids = {str(d["_id"]) for d in ctx.mongo.texts.find({"_id": {"$in": oids}}, {"_id": 1})}
    resolver = RefResolver(ctx)
    ref_cache = {}
    result, outcome = {}, {}
    rule_counts, rule_links = Counter(), Counter()
    examples = defaultdict(list)
    work_editions = {}
    for wid, eid in ctx.execute("SELECT work_id, edition_id FROM edition_work"):
        work_editions.setdefault(wid, set()).add(eid)
    ctx.conn.rollback()
    for oid, links in sorted(dangling.items(), key=lambda kv: -len(kv[1])):
        if oid in mongo_ids:
            outcome[oid] = ("version_exists_but_not_migrated", None)
            continue
        # rule 1: history
        hits = list(
            ctx.mongo.history.find(
                {"$or": [{"old._id": oid}, {"new._id": oid}, {"old._id": _oid(oid)}, {"new._id": _oid(oid)}]},
                {"old._id": 1, "new._id": 1},
            ).limit(5)
        )
        found = None
        for h in hits:
            for side in ("new", "old"):
                vid = str((h.get(side) or {}).get("_id", "")).lower()
                if vid and vid != oid and vid in by_public:
                    found = by_public[vid]
        if found is not None:
            result[oid] = (found, "history_record")
            continue
        # the source work: common to one end of every link
        common = None
        for d in links:
            works = {_work_of(r, ref_cache) for r in d.get("refs") or [] if isinstance(r, str)} - {None}
            common = works if common is None else common & works
        if not common or len(common) != 1:
            outcome[oid] = ("source_work_ambiguous" if common else "source_work_unknown", sorted(common or []))
            continue
        work = next(iter(common))
        wid = ctx.ids.get("work", work)
        editions = work_editions.get(wid, set())
        if len(editions) == 1:
            result[oid] = (next(iter(editions)), "single_version_of_source_work")
            continue
        if not editions:
            outcome[oid] = ("source_work_has_no_versions", work)
            continue
        # rule 3: exactly one edition with text at every source end
        candidates = set(editions)
        for d in links:
            src = [r for r in d.get("refs") or [] if isinstance(r, str) and _work_of(r, ref_cache) == work]
            if not src:
                continue
            r = resolver.resolve(src[0])
            chunks = [r.chunk_id] if r.kind == "chunk" else []
            if r.kind in ("range", "section") and r.start_chunk_id is not None:
                chunks = [r.start_chunk_id]
            if not chunks:
                continue
            have = {e for (e,) in ctx.execute("SELECT edition_id FROM chunk_edition WHERE chunk_id = %s", (chunks[0],))}
            candidates &= have
            if not candidates:
                break
        ctx.conn.rollback()
        if len(candidates) == 1:
            result[oid] = (next(iter(candidates)), "only_version_with_text_at_all_sources")
        else:
            outcome[oid] = ("several_candidate_versions" if candidates else "no_candidate_version", work)
    for oid, (eid, rule) in result.items():
        rule_counts[rule] += 1
        rule_links[rule] += len(dangling[oid])
        if len(examples[rule]) < 5:
            examples[rule].append((oid, len(dangling[oid]), eid, dangling[oid][0].get("refs")))
    lookup.recovered = result
    for rule, n in rule_counts.items():
        ctx.stat(f"found_in_recovered_ids:{rule}", n)
        ctx.stat(f"found_in_recovered_links:{rule}", rule_links[rule])
    write_report(ctx, dangling, result, outcome, rule_counts, rule_links, examples)
    return result


def _oid(s):
    return bson.ObjectId(s) if bson.ObjectId.is_valid(s) else s


def write_report(ctx, dangling, result, outcome, rule_counts, rule_links, examples):
    from text_model.migration.report import DEFAULT_REPORT_DIR

    if ctx.options.report_dir == "-" or ctx.options.validate_only:
        return
    report_dir = ctx.options.report_dir or DEFAULT_REPORT_DIR
    edition_title = dict(ctx.execute("SELECT edition_id, title || ' [' || language || ']' FROM edition"))
    ctx.conn.rollback()
    n_links = sum(len(v) for v in dangling.values())
    lines = [
        "# Found-in edition recovery",
        "",
        f"Generated {time.strftime('%Y-%m-%d %H:%M:%S')} by the `links` loader (`text_model/migration/found_in.py`). "
        "Links whose `source_text_oid` names no migrated version, and the edition recovered for them where it can be "
        "done confidently (owner ruling 13).",
        "",
        f"{len(dangling):,} dangling version ids on {n_links:,} links; recovered {len(result):,} ids on "
        f"{sum(len(dangling[o]) for o in result):,} links.",
        "",
        "| Rule | Version ids | Links |",
        "|---|---:|---:|",
    ]
    for rule in RULES:
        lines.append(f"| `{rule}` | {rule_counts[rule]:,} | {rule_links[rule]:,} |")
    reasons = Counter(r for r, _ in outcome.values())
    reason_links = Counter()
    for oid, (r, _) in outcome.items():
        reason_links[r] += len(dangling[oid])
    for r, n in reasons.most_common():
        lines.append(f"| not recovered: `{r}` | {n:,} | {reason_links[r]:,} |")
    lines += [
        "",
        "## Examples per rule",
        "",
        "| Rule | Dangling id | Links | Recovered edition | Example link |",
        "|---|---|---:|---|---|",
    ]
    for rule in RULES:
        for oid, n, eid, refs in examples.get(rule, []):
            lines.append(f"| `{rule}` | `{oid}` | {n:,} | {edition_title.get(eid, eid)} | {' / '.join(refs or [])} |")
    lines += [
        "",
        "## Not recovered",
        "",
        "| Dangling id | Links | Created | Reason | Source work | Example link |",
        "|---|---:|---|---|---|---|",
    ]
    for oid, (r, detail) in sorted(outcome.items(), key=lambda kv: -len(dangling[kv[0]])):
        created = bson.ObjectId(oid).generation_time.strftime("%Y-%m-%d") if bson.ObjectId.is_valid(oid) else ""
        refs = dangling[oid][0].get("refs") or []
        lines.append(
            f"| `{oid}` | {len(dangling[oid]):,} | {created} | `{r}` | "
            f"{detail if isinstance(detail, str) else ', '.join(detail or [])} | {' / '.join(refs)} |"
        )
    os.makedirs(report_dir, exist_ok=True)
    with open(os.path.join(report_dir, "found_in_recovery.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
