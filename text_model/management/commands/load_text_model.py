"""Load the relational text model from Mongo (read-only) into the `text_model` Postgres database.

    ./venv/bin/python manage.py load_text_model --domain all
    ./venv/bin/python manage.py load_text_model --domain works,structures --titles "Genesis,Rashi on Genesis"
    ./venv/bin/python manage.py load_text_model --domain texts --resume

See docs/text-data-model/migration-runbook.md. Exit status: 0 when every unit ran; 1 when the framework itself failed;
3 when any unit of work failed (the other units still run; the failures are listed at the end and recorded as problem
`unit_failed`); with --strict also 3 when any error-severity problem was recorded.
"""

import sys
import traceback

from django.core.management.base import BaseCommand

from text_model.migration import resolve_domains, run_domains
from text_model.migration.base import EXIT_UNIT_FAILED, SIDE_SCHEMA, Context, FrameworkError, Options, failure_banner

DEFAULT_DROP_SAMPLE = 20_000


class Command(BaseCommand):
    help = "Load the relational text model (Postgres alias text_model) from Mongo."

    def add_arguments(self, parser):
        parser.add_argument(
            "--domain",
            default="all",
            help="comma-separated domains in order (works, structures, texts, refnodes, markup, "
            "history, resources, ref_topic_links, or another loader module such as topics); 'all' = the default order",
        )
        parser.add_argument(
            "--titles",
            default=None,
            help='comma-separated index titles for a subset, e.g. "Genesis,Rashi on Genesis" '
            "(alternative titles are resolved)",
        )
        parser.add_argument("--titles-file", default=None, help="file with one index title per line")
        parser.add_argument("--limit", type=int, default=None, help="only the first N works (Mongo order)")
        parser.add_argument(
            "--truncate",
            action="store_true",
            help="empty the domain's tables (CASCADE) and its checkpoints before loading",
        )
        parser.add_argument("--reset-ids", action="store_true", help="with --truncate: also forget the id maps")
        parser.add_argument("--batch-size", type=int, default=50000, help="rows per COPY batch")
        parser.add_argument("--resume", action="store_true", help="skip units whose checkpoint is done")
        parser.add_argument(
            "--validate-only",
            action="store_true",
            help="run every transform and check, write only the problem log (model rows rolled back)",
        )
        parser.add_argument(
            "--strict",
            action="store_true",
            help="exit non-zero when a unit failed or an error-severity problem was recorded",
        )
        parser.add_argument(
            "--sample",
            type=int,
            default=None,
            help="with --drop-after-batch: keep only N rows per stream (domains that support it)",
        )
        parser.add_argument(
            "--drop-after-batch",
            action="store_true",
            help="insert and verify every batch, then delete all rows beyond the --sample",
        )
        parser.add_argument(
            "--edition-decisions-csv",
            default=None,
            help="optional override of the edition-identity rules: a CSV with version_id and edition_group_key per "
            "version (e.g. docs/text-data-model/reports/edition_identity_decisions.csv); default: rules only",
        )
        parser.add_argument(
            "--report-dir",
            default=None,
            help="where load_<domain>.md is written (default docs/text-data-model/reports; '-' = none)",
        )
        parser.add_argument("--log-every", type=float, default=30.0, help="seconds between progress lines")
        parser.add_argument("--no-markup", action="store_true", help="texts: do not compute dibbur hamatchil stats")
        parser.add_argument(
            "--batch-docs",
            type=int,
            default=None,
            help="resources, ref_topic_links: Mongo documents per unit (transaction); default 4000 (links 3000)",
        )
        parser.add_argument(
            "--max-db-gb",
            type=float,
            default=None,
            help="resources: stop (cleanly, after the current unit) when the database passes this size in GB",
        )
        parser.add_argument(
            "--vacuum-every",
            type=int,
            default=40,
            help="resources, sample mode: VACUUM the churned tables every N webpage units (0 = never)",
        )
        parser.add_argument(
            "--only",
            default=None,
            help="resources / ref_topic_links: run only these steps (comma-separated; see the domain's docstring)",
        )

    def handle(self, *args, **opts):
        titles = None
        if opts["titles"]:
            titles = [t.strip() for t in opts["titles"].split(",") if t.strip()]
        if opts["titles_file"]:
            with open(opts["titles_file"], encoding="utf-8") as f:
                titles = (titles or []) + [line.strip() for line in f if line.strip()]
        options = Options(
            domains=resolve_domains(opts["domain"]),
            titles=titles,
            limit=opts["limit"],
            truncate=opts["truncate"],
            batch_size=opts["batch_size"],
            resume=opts["resume"],
            validate_only=opts["validate_only"],
            strict=opts["strict"],
            sample=opts["sample"],
            drop_after_batch=opts["drop_after_batch"],
            report_dir=opts["report_dir"],
            log_every=opts["log_every"],
            reset_ids=opts["reset_ids"],
            markup=not opts["no_markup"],
            extra={
                "edition_decisions_csv": opts["edition_decisions_csv"],
                "batch_docs": opts["batch_docs"],
                "max_db_gb": opts["max_db_gb"],
                "vacuum_every": opts["vacuum_every"],
                "only": opts["only"],
            },
        )
        if options.drop_after_batch and options.sample is None:
            options.sample = DEFAULT_DROP_SAMPLE  # 20,000 webpages: keeps a local database small
            self.stderr.write(f"--drop-after-batch without --sample: keeping {DEFAULT_DROP_SAMPLE:,} rows per stream")
        if options.sample is not None and not options.drop_after_batch:
            self.stderr.write("--sample N only takes effect with --drop-after-batch (without it nothing is dropped)")
        ctx = None
        status = "ok"
        try:
            ctx = Context(options, out=self.stdout)
            ctx.start_run()
            ctx.log(f"run {ctx.run_id}: domains {', '.join(options.domains)}")
            run_domains(ctx)
        except (FrameworkError, Exception):
            status = "framework_error"
            self.stderr.write(traceback.format_exc())
        finally:
            if ctx is not None:
                ctx.flush_problems()
                ctx.finish_run("units_failed" if status == "ok" and ctx.failed_units else status)
        if status != "ok":
            sys.exit(1)
        if ctx is not None and ctx.failed_units:
            for line in failure_banner(ctx.failed_units):
                self.stderr.write(line)
            ctx.close()
            sys.exit(EXIT_UNIT_FAILED)
        if options.strict and ctx is not None:
            with ctx.problem_conn.cursor() as cur:
                failed = 0
                cur.execute(
                    f"SELECT count(*) FROM {SIDE_SCHEMA}.problem WHERE severity = 'error' AND domain = ANY(%s)",
                    (options.domains,),
                )
                errors = cur.fetchone()[0]
            if failed or errors:
                self.stderr.write(f"--strict: {failed} failed units, {errors} error problems")
                ctx.close()
                sys.exit(EXIT_UNIT_FAILED)
        if ctx is not None:
            ctx.close()
