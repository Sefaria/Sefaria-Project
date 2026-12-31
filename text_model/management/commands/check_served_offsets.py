"""Check the stored served offsets against their derivation (complete-model.md Decided 65):
`link_end_detail.html_start_offset` / `html_end_offset` and `resource_target.html_start_offset` / `html_end_offset` /
`html_matched_text` hold what the API serves as `charLevelData` (positions in the rendered HTML string), derived from
the plain-text offsets and the strings by the readers' own conversion (`text_model/repository/served_offsets.py`).

    ./venv/bin/python manage.py check_served_offsets            # read-only; about 4 minutes on the local library
    ./venv/bin/python manage.py check_served_offsets --repair   # rewrites the rows that differ or are missing
    ./venv/bin/python manage.py check_served_offsets --titles "Genesis" --repair   # only rows that point into Genesis

Every row that can be converted (a char-offset link end on a chunk in an edition, converted at load; a target on a
chunk with offsets and matched text) is converted again and compared. A row whose stored values differ is
`served_offsets_differ` (error); a row without stored values is `served_offsets_missing` (warning: the readers convert
it on read, so it costs speed, not content). Counts are recorded in `text_model_migration.problem` (domain `links` /
`topics`, the rows of the previous check replaced). Exit status 3 when a row differs (after `--repair`: when any is
left).
"""

import json
import sys
import time

from django.core.management.base import BaseCommand

SLICES = 40  # the targets are checked in this many slices of their id space (memory, and progress)


class Command(BaseCommand):
    help = "Compare the stored served offsets of link ends and topic-link targets with their conversion."

    def add_arguments(self, parser):
        parser.add_argument("--repair", action="store_true", help="rewrite the rows that differ or are missing")
        parser.add_argument("--titles", default=None, help="only rows that point into these works (comma-separated)")
        parser.add_argument("--limit", type=int, default=10, help="differences printed per table (default 10)")

    def handle(self, *args, **opts):
        import psycopg2.extras

        from text_model.repository import library_docs, served_offsets
        from text_model.repository.write_unit import connect

        reader = library_docs.Reader()
        conn = connect()
        started = time.time()

        def execute_values(sql, rows, template):
            with conn.cursor() as cur:
                psycopg2.extras.execute_values(cur, sql, rows, template=template, page_size=5000)
            conn.commit()

        scope, scope_params = "", ()
        if opts["titles"]:
            titles = [t.strip() for t in opts["titles"].split(",") if t.strip()]
            works = [w for (w,) in reader.fetch("SELECT work_id FROM work WHERE title = ANY(%s)", (titles,))]
            scope, scope_params = "AND c.work_id = ANY(%s)", (works,)

        def run():
            links = served_offsets.link_differences(reader, scope, scope_params)
            if opts["repair"]:
                served_offsets.store_links(execute_values, links)
            (top,) = reader.fetch("SELECT coalesce(max(resource_target_id), 0) FROM resource_target")[0]
            step = top // SLICES + 1
            targets = []
            for lo in range(0, top + 1, step):
                found = served_offsets.target_differences(
                    reader,
                    f"AND rt.resource_target_id >= %s AND rt.resource_target_id < %s {scope}",
                    (lo, lo + step, *scope_params),
                )
                if opts["repair"]:
                    served_offsets.store_targets(execute_values, found)
                targets.extend(found)
            return links, targets

        try:
            links, targets = run()
            self._report("found", links, targets, opts["limit"])
            if opts["repair"] and (links or targets):
                opts["repair"] = False
                links, targets = run()
                self._report("left after the repair", links, targets, opts["limit"])
            if not scope:  # a partial check does not replace the record of a whole one
                self._record(conn, "links", "link_end_detail", links)
                self._record(conn, "topics", "resource_target", targets)
        finally:
            conn.close()
        self.stdout.write(f"checked in {time.time() - started:.0f}s")
        if any(stored[0] is not None for _id, stored, _derived in links + targets):
            sys.exit(3)

    def _report(self, label, links, targets, limit):
        for name, found in (("link_end_detail", links), ("resource_target", targets)):
            differ = [d for d in found if d[1][0] is not None]
            self.stdout.write(f"{name} ({label}): {len(differ):,} differ, {len(found) - len(differ):,} missing")
            for row_id, stored, derived in differ[:limit]:
                self.stdout.write(f"  {name} {row_id}: stored {stored}, derived {derived}")

    def _record(self, conn, domain, entity, found):
        differ = [d for d in found if d[1][0] is not None]
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM text_model_migration.problem WHERE domain = %s AND unit = 'served_offsets_check'",
                (domain,),
            )
            for code, severity, rows in (
                ("served_offsets_differ", "error", differ),
                ("served_offsets_missing", "warning", [d for d in found if d[1][0] is None]),
            ):
                if rows:
                    cur.execute(
                        "INSERT INTO text_model_migration.problem (domain, unit, entity, key, code, severity, detail) "
                        "VALUES (%s, 'served_offsets_check', %s, NULL, %s, %s, %s)",
                        (
                            domain,
                            entity,
                            code,
                            severity,
                            json.dumps({"count": len(rows), "ids": [r[0] for r in rows[:50]]}),
                        ),
                    )
        conn.commit()
