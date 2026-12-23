"""Which strings are dibbur hamatchil candidates, and the dash-form split (owner rulings of 2026-11-26, widening
complete-model.md 4.2).

Bold form. A string is a bold-form candidate when either:

* it sits under a jagged-array node flagged `isSegmentLevelDiburHamatchil` (the original rule), or
* its index has no flagged node, is a commentary (`is_commentary` below), and most of its text opens with bold:
  bold-start share >= 0.50 and dash-form share < 0.20 over all its non-empty strings (bucket B of
  `reports/dh_candidate_indexes.md`; the thresholds are that report's `T_BOLD` and `T_MIX`). Every jagged-array node
  of such an index is then a candidate node.

"Is a commentary" is decided from the index itself, not only from a top-level "Commentary" category:

* `dependence` is Commentary (any case);
* `base_text_titles` is not empty (the index is written on other texts), unless `dependence` is Targum;
* a category path element names commentary: it contains "commentar", or starts with "Rishonim on" / "Acharonim on",
  or is "Mefarshim".

Dash form (`DASH_DH_SPLIT`, one switch). In bucket D only (dash-form share >= 0.50 and bold-start share < 0.20 over
the index's candidate base: its flagged strings when it has flagged nodes, else all its strings), a string that does
not open with `<b>` and opens with `text - ` is split: the text before the dash is the dibbur hamatchil, the original
separator (`\\s*[-–—]\\s`) is the edition's separator with an empty close, so the body is unchanged. The split DH
renders BOLD like every other DH: the rendered string gains `<b>`...`</b>` around the DH, a deliberate, owner-approved
visible change ("experiment, may be revised"). `DASH_DH_SPLIT = False` reverts it: no dash string is split and every
string renders exactly as in Mongo.

The decision per index is stored in `text_model_migration.dh_candidate_index` so it can be audited and so the texts
and markup steps read it without rescanning Mongo.
"""

from __future__ import annotations

import re

from text_model.migration.base import SIDE_SCHEMA, Context
from text_model.migration.schema_walk import walk_schema

DASH_DH_SPLIT = True  # owner ruling E (2026-11-26); False reverts to "dash strings stay unsplit"

# The dibbur hamatchil pair in force for (edition, work) is resolved in ONE place: `EditionRules.for_work` (override,
# then edition) and `resolve_dh_pair` (then the library default), text_model/markup/model.py. This query only reads
# the stored columns; `dh_rules` builds the rules from them.
DH_PAIR_COLUMNS_SQL = """SELECT ew.edition_id, ew.work_id, e.dibbur_hamatchil_close, e.dibbur_hamatchil_separator,
       ew.dibbur_hamatchil_close, ew.dibbur_hamatchil_separator
  FROM edition_work ew JOIN edition e USING (edition_id)"""


def dh_rules(execute, where: str, params) -> dict:
    """{(edition_id, work_id): EditionRules} for the edition_work rows matching `where` (e.g. "ew.work_id = %s").
    `execute(sql, params)` returns rows (ctx.execute, or a cursor wrapper)."""
    from text_model.markup.model import EditionRules

    return {
        (e, w): EditionRules.for_work(ec, es, wc, ws)
        for e, w, ec, es, wc, ws in execute(f"{DH_PAIR_COLUMNS_SQL} WHERE {where}", params)
    }


T_BOLD = 0.50
T_MIX = 0.20
T_DASH = 0.50
COMMENTARY_CATEGORY = re.compile(r"commentar|^rishonim on|^acharonim on|^mefarshim$", re.I)
DASH_FORM = re.compile(r"^.{1,80}?\s*[-–—]\s")
DASH_SPLIT = re.compile(r"^(.{1,80}?)(\s*[-–—]\s)")
DASH_SEPARATOR = re.compile(r"^\s*[-–—]\s$")
TABLE_SQL = f"""
CREATE TABLE IF NOT EXISTS {SIDE_SCHEMA}.dh_candidate_index (
    title text PRIMARY KEY,
    is_flagged boolean NOT NULL DEFAULT false,
    commentary_reasons text[] NOT NULL,
    strings integer NOT NULL,
    bold_start integer NOT NULL,
    dash_form integer NOT NULL,
    is_candidate boolean NOT NULL,
    is_dash_candidate boolean NOT NULL DEFAULT false
)"""


def is_commentary(idx: dict) -> list[str]:
    """The reasons an index counts as a commentary (empty list: it does not)."""
    dep = (idx.get("dependence") or "").lower() if isinstance(idx.get("dependence"), str) else ""
    reasons = []
    if dep == "commentary":
        reasons.append("dependence")
    if idx.get("base_text_titles") and dep != "targum":
        reasons.append("base_text_titles")
    cats = idx.get("categories") or []
    if any(isinstance(c, str) and COMMENTARY_CATEGORY.search(c) for c in cats):
        reasons.append("category")
    return reasons


def is_flagged(raw: dict) -> bool:
    return raw.get("isSegmentLevelDiburHamatchil") in (True, "true", "True")


def _strings(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, list):
        for y in x:
            yield from _strings(y)


def _content_at(chapter, path):
    x = chapter
    for k in path:
        if not isinstance(x, dict):
            return None
        x = x.get(k)
    return x


def classify(bold: int, dash: int, strings: int) -> bool:
    """Bucket B rule (for an unflagged commentary)."""
    if not strings:
        return False
    return bold / strings >= T_BOLD and dash / strings < T_MIX


def classify_dash(bold: int, dash: int, strings: int) -> bool:
    """Bucket D rule: dash-form majority, bold-start under T_MIX."""
    if not strings:
        return False
    return dash / strings >= T_DASH and bold / strings < T_MIX


def base_paths(nodes, flagged: bool):
    """Content paths of the candidate base: the flagged nodes of a flagged index, else every jagged-array node."""
    return [
        n.content_path
        for n in nodes
        if n.kind == "jagged_array" and n.duplicate_of is None and (is_flagged(n.raw) or not flagged)
    ]


def load_candidate_indexes(ctx: Context, unit, payload) -> int:
    """Scan every index with text: bucket B for unflagged commentaries, bucket D for all."""
    ctx.execute(f"DROP TABLE IF EXISTS {SIDE_SCHEMA}.dh_candidate_index")
    ctx.execute(TABLE_SQL)
    rows = []
    proj = {"title": 1, "schema": 1, "dependence": 1, "base_text_titles": 1, "categories": 1}
    for idx in ctx.mongo.index.find({}, proj):
        title = idx["title"]
        nodes = walk_schema(title, idx.get("schema") or {})
        flagged = any(n.kind == "jagged_array" and is_flagged(n.raw) for n in nodes)
        reasons = [] if flagged else is_commentary(idx)
        paths = base_paths(nodes, flagged)
        if not paths:
            continue
        n = bold = dash = 0
        # project the top-level keys only (nested paths of a jagged-array node with children would collide)
        vproj = {"chapter": 1} if any(len(p) == 0 for p in paths) else {f"chapter.{p[0]}": 1 for p in paths}
        for v in ctx.mongo.texts.find({"title": title}, vproj):
            for p in paths:
                for s in _strings(_content_at(v.get("chapter"), p) if p else v.get("chapter")):
                    if not s.strip():
                        continue
                    n += 1
                    if s.startswith("<b>"):
                        bold += 1
                    elif DASH_FORM.match(s):
                        dash += 1
        if not n:
            continue
        rows.append(
            (title, flagged, reasons, n, bold, dash, bool(reasons) and classify(bold, dash, n),
             classify_dash(bold, dash, n))
        )  # fmt: skip
    ctx.execute_values(
        f"INSERT INTO {SIDE_SCHEMA}.dh_candidate_index (title, is_flagged, commentary_reasons, strings, bold_start, "
        "dash_form, is_candidate, is_dash_candidate) VALUES %s",
        rows,
    )
    cand = [r for r in rows if r[6]]
    dashc = [r for r in rows if r[7]]
    ctx.stat("dh_widened_candidate_indexes", len(cand))
    ctx.stat("dh_widened_candidate_strings", sum(r[3] for r in cand))
    ctx.stat("dh_dash_bucket_d_indexes", len(dashc))
    ctx.stat("dh_dash_bucket_d_dash_strings", sum(r[5] for r in dashc))
    for r in rows:
        if r[6] and "dependence" not in r[2]:
            ctx.problem(
                "dh_candidate_by_index_data",
                r[0],
                {"reasons": r[2], "strings": r[3], "bold_start": r[4]},
                entity="dh_candidate_index",
                severity="info",
            )
    return len(rows)


def candidate_titles(ctx: Context) -> set[str]:
    ctx.execute(TABLE_SQL)
    titles = {r[0] for r in ctx.execute(f"SELECT title FROM {SIDE_SCHEMA}.dh_candidate_index WHERE is_candidate")}
    ctx.conn.commit()
    return titles


def dash_titles(ctx: Context) -> set[str]:
    if not DASH_DH_SPLIT:
        return set()
    ctx.execute(TABLE_SQL)
    titles = {r[0] for r in ctx.execute(f"SELECT title FROM {SIDE_SCHEMA}.dh_candidate_index WHERE is_dash_candidate")}
    ctx.conn.commit()
    return titles


def dash_pair(html: str):
    """('', separator) for a dash-form string that can be split, else None. The DH must be plain text (no `<`, `>`,
    `&`) so that it renders back unchanged inside the added bold."""
    if not isinstance(html, str) or html.startswith("<b>"):
        return None
    m = DASH_SPLIT.match(html)
    if not m:
        return None
    dh, sep = m.group(1), m.group(2)
    if not dh.strip() or any(c in dh for c in "<>&"):
        return None
    return "", sep


def dash_split(html: str, rules):
    """The ParsedString of a dash-form string split with the edition's pair, or None when it does not fit."""
    from text_model.markup import parse
    from text_model.markup.model import resolve_dh_pair

    pair = dash_pair(html)
    if pair is None:
        return None
    close, sep = resolve_dh_pair(rules)
    if (close, sep) != pair:
        return None
    m = DASH_SPLIT.match(html)
    body = html[m.end() :]
    parsed = parse(body)
    if parsed.raw_html is not None:
        return None
    parsed.dibbur_hamatchil = m.group(1)
    parsed.dh_close, parsed.dh_separator = close, sep
    return parsed


def is_expected_dash_bold(source_html: str, rendered: str) -> bool:
    """The named expected difference of the round-trip check (`expected_dash_dh_rendered_bold`): the rendered string
    is the source with `<b>`...`</b>` added around a split dash-form DH, nothing else changed."""
    if not DASH_DH_SPLIT or dash_pair(source_html) is None:
        return False
    m = DASH_SPLIT.match(source_html)
    return rendered == f"<b>{m.group(1)}</b>{source_html[len(m.group(1)) :]}"


def source_html(parsed, rules) -> tuple[str, int]:
    """(HTML as stored in Mongo, length of its dibbur-hamatchil prefix) for a string rebuilt from its rows. It is the
    rendered string, except for a dash-form split, whose rendering adds `<b>`...`</b>` (owner ruling E): offsets kept
    from Mongo (link charLevelData) count characters of the source, so they are converted against the source."""
    from text_model.markup.model import resolve_dh_pair
    from text_model.markup.renderer import _render_body, render

    html = render(parsed, edition_rules=rules)
    if parsed.dibbur_hamatchil is None or parsed.raw_html is not None:
        return html, 0
    body = _render_body(parsed)
    close, sep = resolve_dh_pair(rules)
    if close == "" and DASH_SEPARATOR.match(sep):
        prefix = parsed.dibbur_hamatchil + sep
        return prefix + body, len(prefix)
    return html, len(html) - len(body)
