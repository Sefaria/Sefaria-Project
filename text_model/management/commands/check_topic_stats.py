"""Check the derived data of topics against its derivation (complete-model.md Decided 62): TOPIC_STAT (the counters
`numSources` / `numSourceSheets`) and the `library` / `sheets` pool memberships, both derived from the ref-topic links
and rewritten by every write of a ref-topic link (`text_model/repository/write_topics.py`).

    ./venv/bin/python manage.py check_topic_stats            # read-only; about 3 s on the local library
    ./venv/bin/python manage.py check_topic_stats --repair   # rewrites the rows that differ

Every topic whose stored row differs is printed; exit status 3 when there is any (after `--repair`: when any is left).
"""

import sys

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Compare topic_stat and the library / sheets topic pools with what the ref-topic links give."

    def add_arguments(self, parser):
        parser.add_argument("--repair", action="store_true", help="rewrite the rows that differ")
        parser.add_argument("--limit", type=int, default=20, help="differences printed per kind (default 20)")

    def handle(self, *args, **opts):
        from text_model.repository import write_topics
        from text_model.repository.write_unit import connect, write_unit

        def differences():
            conn = connect()
            try:
                return write_topics.check_topic_stats(conn), write_topics.check_link_pools(conn)
            finally:
                conn.close()

        stats, pools = differences()
        self._report(stats, pools, opts["limit"])
        if opts["repair"] and (stats or pools):
            ids = sorted({r[0] for r in stats} | {r[0] for r in pools})
            with write_unit("check-topic-stats:repair") as unit:
                write_topics.refresh_derived(unit, ids, pools=True)
            self.stdout.write(f"rewrote the derived rows of {len(ids)} topics")
            stats, pools = differences()
            self._report(stats, pools, opts["limit"])
        if stats or pools:
            sys.exit(3)

    def _report(self, stats, pools, limit):
        self.stdout.write(f"topic_stat: {len(stats)} differences; link pools: {len(pools)} differences")
        for topic_id, stored, derived in stats[:limit]:
            self.stdout.write(f"  topic {topic_id}: topic_stat stored {stored}, derived {derived}")
        for topic_id, name, stored, derived in pools[:limit]:
            self.stdout.write(f"  topic {topic_id}: pool {name!r} stored {stored}, derived {derived}")
