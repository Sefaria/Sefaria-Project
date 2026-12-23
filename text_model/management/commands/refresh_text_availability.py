"""Refresh text availability: the materialised view `text_availability_node` and the stored version state of each
work, `work_availability_state` (derived data, complete-model.md Decided 57), built from the view with VersionState's
own code.

    TEXT_STORAGE_BACKEND=postgres ./venv/bin/python manage.py refresh_text_availability            # view + every work
    TEXT_STORAGE_BACKEND=postgres ./venv/bin/python manage.py refresh_text_availability --titles "Genesis,Exodus" --no-view
    TEXT_STORAGE_BACKEND=postgres ./venv/bin/python manage.py refresh_text_availability --check     # read-only

The states are computed over the Index the Postgres face builds, so the command runs with the `availability` domain
on Postgres. The end of a `texts`, `markup` or `structures` load runs it (text_model.migration.end_of_run_maintenance).

`--check` recomputes every work (or `--titles`) from the view and compares it with its stored row: each work whose
row is missing, differs or should not exist is printed and recorded in `text_model_migration.problem` (domain
`availability`, code `availability_state_differs`, severity `error`; the previous check's rows are replaced); exit
status 3 when there is any.
"""

import json
import sys
import time

from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Refresh text_availability_node and the stored version states (work_availability_state)."

    def add_arguments(self, parser):
        parser.add_argument("--titles", default=None, help="comma-separated work titles (default: every work)")
        parser.add_argument("--no-view", action="store_true", help="do not refresh text_availability_node first")
        parser.add_argument("--check", action="store_true", help="compare stored with recomputed; writes nothing else")

    def handle(self, *args, **opts):
        from text_model.backend import uses_postgres

        if not uses_postgres("availability"):
            raise CommandError("run with TEXT_STORAGE_BACKEND=postgres: states are built over the Postgres index")
        from text_model.migration.base import connect_text_model
        from text_model.repository import availability, library_docs

        titles = [t.strip() for t in opts["titles"].split(",") if t.strip()] if opts["titles"] else None
        reader = library_docs.Reader()
        conn = connect_text_model()
        try:
            if opts["check"]:
                self._check(reader, conn, availability, titles)
                return
            if not opts["no_view"]:
                started = time.time()
                with conn.cursor() as cur:
                    availability.rebuild_node_rows(cur.execute)
                conn.commit()
                conn.autocommit = True
                with conn.cursor() as cur:
                    cur.execute("VACUUM (ANALYZE) text_availability_node")
                conn.autocommit = False
                self.stdout.write(f"rewrote text_availability_node in {time.time() - started:.1f}s")
            started = time.time()
            counts = availability.rebuild_stored_states(reader, conn, titles, log=self.stdout.write)
            self.stdout.write(
                f"stored states: {counts['written']:,} of {counts['works']:,} works written, {counts['no_index']:,} "
                f"without an index (no state), in {time.time() - started:.1f}s"
            )
        finally:
            conn.close()

    def _check(self, reader, conn, availability, titles):
        nodes = availability.node_rows_differing(reader)
        self.stdout.write(f"text_availability_node: {len(nodes):,} node rows differ from their derivation")
        for node_id in nodes[:50]:
            self.stdout.write(f"availability_node_row_differs: node {node_id}")
        found = availability.check_stored_states(reader, titles)
        for title, what in found:
            self.stdout.write(f"availability_state_differs: {title}: {what}")
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM text_model_migration.problem WHERE domain = 'availability' "
                "AND code = 'availability_state_differs'"
            )
            for title, what in found:
                cur.execute(
                    "INSERT INTO text_model_migration.problem (domain, unit, entity, key, code, severity, detail) "
                    "VALUES ('availability', 'state_check', 'work', %s, 'availability_state_differs', 'error', %s)",
                    (title, json.dumps({"differs": what})),
                )
        conn.commit()
        self.stdout.write(f"checked: {len(found)} state difference(s), {len(nodes)} node row difference(s)")
        if found or nodes:
            sys.exit(3)
