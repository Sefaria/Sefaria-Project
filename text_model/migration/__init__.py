"""Mongo -> Postgres loaders for the relational text model.

Run through the management command `load_text_model` (see docs/text-data-model/migration-runbook.md). A domain is a
module `text_model.migration.<name>` exposing `load(ctx)`; other agents' domains (for example `topics`) plug in the
same way and are named with `--domain`.
"""

from __future__ import annotations

import importlib
import time

# The default order of `--domain all`. Each domain needs the ones before it.
DEFAULT_ORDER = ["works", "structures", "texts", "refnodes", "history", "links"]
# Domains whose rows depend on a given domain, most dependent first: `--truncate` of a domain empties these, in
# this order, and clears their checkpoints and problems.
DOWNSTREAM = {
    "works": ["word_forms", "links", "history", "refnodes", "texts", "structures", "works"],
    "structures": ["word_forms", "links", "history", "refnodes", "texts", "structures"],
    "texts": ["word_forms", "links", "history", "refnodes", "texts"],
    "refnodes": ["refnodes"],
    "links": ["links"],
    "markup": [],
    "history": ["history"],
    "resources": ["resources"],
    "ref_topic_links": ["ref_topic_links"],
    "word_forms": ["word_forms"],  # its rows name chunks (attested_chunk_ids) and lexicon entries
}


# A rerun of the first domain deletes rows that only the second writes, so the second always runs after it: the
# structures loader rewrites every node subtype row of a work, REFERENCE_NODE included, and only refnodes writes those
# back (after texts, since it needs chunks). `resolve_domains` adds the follower; `run_domains` resets its checkpoints
# (so `--resume` cannot skip it) and says so in the end-of-run summary.
REQUIRED_FOLLOWERS = {"structures": ("refnodes", ("texts",))}


def domain_module(name: str):
    return importlib.import_module(f"text_model.migration.{name}")


def resolve_domains(spec: str) -> list[str]:
    names = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if part == "all":
            names.extend(DEFAULT_ORDER)
        else:
            names.append(part)
    return add_required_followers(list(dict.fromkeys(names)))[0]


def add_required_followers(names: list[str]) -> tuple[list[str], list[str]]:
    """`names` with every REQUIRED_FOLLOWERS domain added after its leader (and after the domains it needs, when
    they run too), and the list of what was added."""
    names = list(names)
    added = []
    for leader, (follower, after) in REQUIRED_FOLLOWERS.items():
        if leader in names and follower not in names:
            last = max(names.index(d) for d in (leader, *after) if d in names)
            names.insert(last + 1, follower)
            added.append(follower)
        elif leader in names and names.index(follower) < names.index(leader):
            names.remove(follower)
            last = max(names.index(d) for d in (leader, *after) if d in names)
            names.insert(last + 1, follower)
    return names, added


def truncate_domain(ctx, name: str):
    """Empty the domain and every domain downstream of it (each module's `truncate(ctx)`), in one transaction, with
    DELETE (never TRUNCATE ... CASCADE, which would silently empty other loaders' tables, e.g. topics through
    anchor). If rows of another loader still point at these rows the commit fails and nothing is emptied."""
    from text_model.migration.base import SIDE_SCHEMA

    for d in DOWNSTREAM.get(name, [name]):
        module = domain_module(d)
        if hasattr(module, "truncate"):
            ctx.log(f"--truncate: emptying domain {d}")
            module.truncate(ctx)
        ctx.clear_checkpoints(d)
        ctx.execute(f"DELETE FROM {SIDE_SCHEMA}.problem WHERE domain = %s", (d,))
        if ctx.options.reset_ids:
            for entity in getattr(module, "ID_ENTITIES", []):
                ctx.execute(f"DELETE FROM {SIDE_SCHEMA}.id_map WHERE entity = %s", (entity,))
                ctx.ids.forget(entity)
    for notice in ctx.conn.notices:
        ctx.log(f"--truncate: {notice.strip()}")
    del ctx.conn.notices[:]
    ctx.conn.commit()


# End of a run (not after --validate-only): `VACUUM (ANALYZE)` of every table a domain of the run declares in its
# `REWRITTEN_TABLES` and that holds at least this many dead rows (a rerun deletes and rewrites rows: dead tuples bloat
# the tables and the planner's statistics go stale), and a rewrite of the availability table after a domain that
# changes placements or chunk-editions (migration-runbook.md).
VACUUM_MIN_DEAD_ROWS = 1000
REFRESHES_AVAILABILITY = {"texts", "markup", "structures"}
# Derived data of read performance round 2 (complete-model.md Decided 65), rewritten at the end of a run of these
# domains: the stored rendering of every chunk-edition (`chunk_edition_html`; a rerun of a work deletes its rows with
# its chunk-editions) and the stored served offsets of link ends and topic-link targets (new rows have none; a
# reloaded text changes the string they count in). Readers fall back to computing either on read, so a failed
# step costs speed, not content; `manage.py check_rendered_text` / `check_served_offsets` report what is missing.
REWRITES_RENDERED_TEXT = {"texts", "markup"}
REWRITES_SERVED_OFFSETS = {"texts", "markup", "links", "ref_topic_links"}


def end_of_run_maintenance(ctx, domains) -> None:
    """VACUUM (ANALYZE) the tables the run rewrote, and rewrite `text_availability_node` when text moved. Runs on its
    own autocommit connection (VACUUM cannot run inside a transaction)."""
    tables = list(dict.fromkeys(t for d in domains for t in getattr(domain_module(d), "REWRITTEN_TABLES", ())))
    refresh = any(d in REFRESHES_AVAILABILITY for d in domains)
    _vacuum_and_refresh_availability(ctx, tables, refresh)
    rebuild_read_derived_data(ctx, domains)


def rebuild_read_derived_data(ctx, domains) -> None:
    """The stored rendering and the stored served offsets (Decided 65), by their own commands with `--repair`, in a
    child process each (they read through the Postgres face). A failure is logged, not raised: the readers compute
    what is missing on read."""
    titles = getattr(ctx.options, "titles", None)
    if any(d in REWRITES_RENDERED_TEXT for d in domains):
        args = ["check_rendered_text", "--repair"]
        if titles:
            args += ["--titles", ",".join(titles)]
        _run_manage(ctx, args, "the stored rendering (chunk_edition_html)")
    if any(d in REWRITES_SERVED_OFFSETS for d in domains):
        args = ["check_served_offsets", "--repair"]
        if titles and all(d in REWRITES_RENDERED_TEXT for d in domains if d in REWRITES_SERVED_OFFSETS):
            args += ["--titles", ",".join(titles)]  # only text was reloaded: the rows that point into these works
        _run_manage(ctx, args, "the stored served offsets")


def _run_manage(ctx, args, what) -> bool:
    import os
    import subprocess
    import sys
    from pathlib import Path

    manage = Path(__file__).resolve().parents[2] / "manage.py"
    started = time.time()
    done = subprocess.run(
        [sys.executable, str(manage), *args],
        env={**os.environ, "TEXT_STORAGE_BACKEND": "postgres"},
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode != 0:
        ctx.log(
            f"end of run: {what.upper()} NOT REBUILT (run `manage.py {' '.join(args)}`): "
            f"{(done.stderr.strip() or done.stdout.strip())[-500:]}"
        )
        return False
    ctx.log(f"end of run: rebuilt {what} in {time.time() - started:.1f}s")
    return True


def _vacuum_and_refresh_availability(ctx, tables, refresh) -> None:
    from text_model.migration.base import connect_text_model

    if not tables and not refresh:
        return
    conn = connect_text_model()
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT relname, n_dead_tup FROM pg_stat_user_tables WHERE schemaname = 'public' AND relname = ANY(%s)",
                (tables,),
            )
            dead = dict(cur.fetchall())
            for table in tables:
                n = dead.get(table, 0)
                if n < VACUUM_MIN_DEAD_ROWS:
                    continue
                started = time.time()
                cur.execute(f"VACUUM (ANALYZE) {table}")
                ctx.log(f"end of run: VACUUM (ANALYZE) {table} ({n:,} dead rows) in {time.time() - started:.1f}s")
            if refresh:
                started = time.time()
                from text_model.repository.availability import rebuild_node_rows

                # a table since migration 0019: every row rewritten, in one transaction (readers keep the old rows)
                cur.execute("BEGIN")
                rebuild_node_rows(cur.execute)
                cur.execute("COMMIT")
                cur.execute("VACUUM (ANALYZE) text_availability_node")
                ctx.log(f"end of run: rewrote text_availability_node in {time.time() - started:.1f}s")
                rebuild_stored_states(ctx)
    finally:
        conn.close()


def rebuild_stored_states(ctx) -> None:
    """Rewrite `work_availability_state` (the stored version states, Decided 57) from the refreshed view: `manage.py
    refresh_text_availability --no-view` in a child process, because the states are computed over the Postgres face's
    Index (TEXT_STORAGE_BACKEND=postgres), which a loader process does not build. Only the works of `--titles` when
    given. A failure is logged, not raised: reads compute a work's state from the view when its row is missing, but a
    stale row stays until the command is run again (its `--check` finds it)."""
    import os
    import subprocess
    import sys
    from pathlib import Path

    manage = Path(__file__).resolve().parents[2] / "manage.py"
    args = [sys.executable, str(manage), "refresh_text_availability", "--no-view"]
    titles = getattr(ctx.options, "titles", None)
    if titles:
        args += ["--titles", ",".join(titles)]
    started = time.time()
    done = subprocess.run(
        args, env={**os.environ, "TEXT_STORAGE_BACKEND": "postgres"}, capture_output=True, text=True, check=False
    )
    if done.returncode != 0:
        ctx.log(
            "end of run: STORED STATES NOT REBUILT (run `TEXT_STORAGE_BACKEND=postgres manage.py "
            f"refresh_text_availability --no-view`): {done.stderr.strip()[-500:]}"
        )
        return
    ctx.log(f"end of run: rebuilt the stored version states in {time.time() - started:.1f}s")


def run_domains(ctx) -> dict:
    """Run the domains named in ctx.options.domains; returns {domain: seconds}. Reports are written per domain."""
    from text_model.migration.base import failure_banner
    from text_model.migration.report import write_report

    timings = {}
    followers = {f: leader for leader, (f, _after) in REQUIRED_FOLLOWERS.items() if leader in ctx.options.domains}
    for follower, leader in followers.items():
        ctx.log(f"domain {follower} runs after {leader}: {leader} rewrites rows only {follower} writes back")
    for name in ctx.options.domains:
        module = domain_module(name)
        # a validation run keeps its checkpoints and problems apart from the real load's (domain "<name>_validate")
        ctx.domain = f"{name}_validate" if ctx.options.validate_only else name
        if ctx.options.truncate and not ctx.options.validate_only:
            truncate_domain(ctx, name)
        started = time.time()
        ctx.log(f"start ({getattr(module, 'DESCRIPTION', '')})")
        if name in followers and not ctx.options.validate_only:
            ctx.clear_checkpoints(name)  # a resumed run must not skip it: its rows were just deleted
            ctx.conn.commit()
        module.load(ctx)
        if ctx.options.validate_only:
            ctx.conn.rollback()
        else:
            ctx.conn.commit()  # domains that manage no units of their own (e.g. topics) leave the commit to us
        ctx.flush_problems()
        timings[name] = time.time() - started
        ctx.timings[name] = timings[name]
        ctx.log(f"finished in {timings[name] / 60:.1f} min")
        if ctx.options.report_dir != "-":
            path = write_report(ctx, ctx.domain, module)
            ctx.log(f"report: {path}")
    if not ctx.options.validate_only:
        ctx.domain = ""
        end_of_run_maintenance(ctx, list(timings))
    for line in failure_banner(ctx.failed_units):
        ctx.log(line)
    for follower, leader in followers.items():
        state = "ran" if follower in timings else "DID NOT RUN"
        ctx.log(
            f"summary: {leader} rewrote the {follower} rows; {follower} {state} after it"
            + ("" if follower in timings else f" -- run `--domain {follower}` before using the database")
        )
    return timings
