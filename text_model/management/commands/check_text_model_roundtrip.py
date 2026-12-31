"""Round-trip check of the loaded text model against Sefaria's own Ref/library output (read-only on both sides).

    ./venv/bin/python manage.py check_text_model_roundtrip --titles "Genesis,Rashi on Genesis" \
        --report docs/text-data-model/reports/roundtrip_subset.md

Exit status 0 when no mismatch code was counted, 4 otherwise.
"""

import sys

from django.core.management.base import BaseCommand

from text_model.migration.base import Context, Options
from text_model.migration.roundtrip import run_check

INFO = {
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


class Command(BaseCommand):
    help = "Compare the text model in Postgres with Sefaria's Mongo-backed library for a set of works."

    def add_arguments(self, parser):
        parser.add_argument("--titles", default=None)
        parser.add_argument("--titles-file", default=None)
        parser.add_argument("--report", default=None)
        parser.add_argument("--dictionary-sample", type=int, default=300)

    def handle(self, *args, **opts):
        titles = [t.strip() for t in (opts["titles"] or "").split(",") if t.strip()]
        if opts["titles_file"]:
            with open(opts["titles_file"], encoding="utf-8") as f:
                titles += [line.strip() for line in f if line.strip()]
        ctx = Context(Options(report_dir="-"), out=self.stdout)
        counts = run_check(ctx, titles, opts["report"], opts["dictionary_sample"])
        bad = {k: v for k, v in counts.items() if k not in INFO and v}
        for k, v in sorted(counts.items()):
            self.stdout.write(f"{k}: {v}")
        ctx.close()
        if bad:
            sys.exit(4)
