"""Reconciliation report per domain: Mongo count vs Postgres count per table, unit status, problem codes ranked by
count with examples. Written to `<report_dir>/load_<domain>.md` (default docs/text-data-model/reports)."""

from __future__ import annotations

import os
import time

from text_model.migration.base import SIDE_SCHEMA

DEFAULT_REPORT_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "docs", "text-data-model", "reports"
)


def _fmt(n):
    if n is None:
        return ""
    if isinstance(n, (int, float)):
        return f"{n:,}"
    return str(n)


def problem_summary(ctx, domain: str, examples: int = 3):
    with ctx.problem_conn.cursor() as cur:
        cur.execute(
            f"""SELECT code, severity, count(*) AS n, count(DISTINCT unit) AS units,
                       (array_agg(coalesce(key, '') || CASE WHEN detail IS NULL THEN '' ELSE ': ' || left(detail, 160)
                        END ORDER BY problem_id))[1:{examples}]
                FROM {SIDE_SCHEMA}.problem WHERE domain = %s
                GROUP BY code, severity ORDER BY count(*) DESC, code""",
            (domain,),
        )
        return cur.fetchall()


def legacy_problem_summary(ctx, domain: str, examples: int = 3):
    """Problems written by loaders that keep their own table (`public.migration_problem`, the topics loader)."""
    with ctx.problem_conn.cursor() as cur:
        cur.execute("SELECT to_regclass('public.migration_problem')")
        if cur.fetchone()[0] is None:
            return []
        cur.execute(
            f"""SELECT code, 'error', count(*), 1,
                       (array_agg(coalesce(key, '') || ': ' || left(coalesce(detail::text, ''), 160)))[1:{examples}]
                FROM migration_problem WHERE domain = %s GROUP BY code ORDER BY count(*) DESC""",
            (domain,),
        )
        return cur.fetchall()


def unit_summary(ctx, domain: str):
    with ctx.problem_conn.cursor() as cur:
        cur.execute(
            f"SELECT status, count(*), sum(rows), sum(seconds) FROM {SIDE_SCHEMA}.checkpoint WHERE domain = %s "
            "GROUP BY status ORDER BY status",
            (domain,),
        )
        rows = cur.fetchall()
        cur.execute(
            f"SELECT unit, detail FROM {SIDE_SCHEMA}.checkpoint WHERE domain = %s AND status = 'failed' "
            "ORDER BY unit LIMIT 50",
            (domain,),
        )
        failed = cur.fetchall()
    return rows, failed


def failure_section(ctx, domain: str) -> list[str]:
    """The banner at the top of a report: units of this run that failed, and units still `failed` from earlier runs
    (nothing when every unit is done). A failed unit wrote none of its rows, so the counts below may be stale."""
    this_run = [(unit, err) for d, unit, err in ctx.failed_units if d == domain]
    _, failed = unit_summary(ctx, domain)
    earlier = [(unit, detail or "") for unit, detail in failed if unit not in {u for u, _ in this_run}]
    if not this_run and not earlier:
        return []
    lines = [
        f"> **FAILED UNITS: {len(this_run) + len(earlier)}. This load is INCOMPLETE.** A failed unit wrote none of "
        "its rows; whatever an earlier load left for it is still in place, so the counts below can look right "
        "while being stale.",
        ">",
    ]
    for unit, err in this_run:
        lines.append(f"> * `{unit}` (this run): {err.replace('|', '/')[:300]}")
    for unit, detail in earlier:
        lines.append(f"> * `{unit}` (still failed from an earlier run): {detail.replace('|', '/')[:300]}")
    lines += [">", f"> Problem code `unit_failed` in `{SIDE_SCHEMA}.problem`; rerun with `--resume` once fixed.", ""]
    return lines


def database_size(ctx) -> str:
    with ctx.problem_conn.cursor() as cur:
        cur.execute("SELECT pg_size_pretty(pg_database_size(current_database()))")
        return cur.fetchone()[0]


def write_report(ctx, domain: str, module) -> str:
    report_dir = ctx.options.report_dir or DEFAULT_REPORT_DIR
    os.makedirs(report_dir, exist_ok=True)
    path = os.path.join(report_dir, f"load_{domain}.md")
    lines = [f"# Load report: {domain}", ""]
    lines.append(f"Generated {time.strftime('%Y-%m-%d %H:%M:%S')} by `load_text_model` (run {ctx.run_id}).")
    o = ctx.options
    scope = (
        "full library"
        if not o.titles and not o.limit
        else (
            f"subset: {len(ctx.options.extra.get('scope_titles') or [])} works"
            + (f" ({', '.join(o.titles)})" if o.titles else "")
            + (f", limit {o.limit}" if o.limit else "")
        )
    )
    lines.append(
        f"Scope: {scope}. Mode: {'validate-only' if o.validate_only else 'load'}"
        f"{', resume' if o.resume else ''}{f', sample {o.sample}' if o.sample else ''}."
    )
    if domain in ctx.timings:
        lines.append(
            f"Duration: {ctx.timings[domain] / 60:.1f} min. Database size after the domain: {database_size(ctx)}."
        )
    lines.append("")
    lines += failure_section(ctx, domain)
    if hasattr(module, "reconcile"):
        lines += ["## Reconciliation", "", "| Table | Mongo | Postgres | Note |", "|---|---:|---:|---|"]
        try:
            for r in module.reconcile(ctx):
                lines.append(f"| {r['table']} | {_fmt(r.get('mongo'))} | {_fmt(r.get('pg'))} | {r.get('note', '')} |")
        except Exception as exc:
            lines.append(f"| (reconcile failed) | | | {type(exc).__name__}: {exc} |")
        lines.append("")
    stats = ctx.stats.get(domain)
    if stats:
        lines += ["## Counters (this run)", "", "| Counter | Value |", "|---|---:|"]
        for k, v in sorted(stats.items()):
            lines.append(f"| {k} | {_fmt(v)} |")
        lines.append("")
    units, failed = unit_summary(ctx, domain)
    lines += ["## Units", "", "| Status | Units | Rows | Seconds |", "|---|---:|---:|---:|"]
    for status, n, rows, secs in units:
        lines.append(f"| {status} | {_fmt(n)} | {_fmt(rows)} | {_fmt(round(float(secs or 0), 1))} |")
    if failed:
        lines += ["", "Failed units (first 50):", ""]
        for unit, detail in failed:
            lines.append(f"* `{unit}`: {(detail or '').replace('|', '/')[:300]}")
    lines.append("")
    problems = problem_summary(ctx, domain) + legacy_problem_summary(ctx, domain)
    total = sum(p[2] for p in problems)
    lines += [
        "## Problems by code",
        "",
        f"{total:,} problem rows. Full list: "
        f"`SELECT * FROM {SIDE_SCHEMA}.problem WHERE domain = '{domain}' AND code = '<code>'`.",
        "",
        "| Code | Severity | Rows | Units | Examples |",
        "|---|---|---:|---:|---|",
    ]
    for code, sev, n, nunits, ex in problems:
        exs = "<br>".join((e or "").replace("|", "/").replace("\n", " ")[:200] for e in ex)
        lines.append(f"| `{code}` | {sev} | {n:,} | {nunits:,} | {exs} |")
    lines.append("")
    if hasattr(module, "report_sections"):
        lines += module.report_sections(ctx, domain)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return path
