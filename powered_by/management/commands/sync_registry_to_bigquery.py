"""
Copies the API key registry and the developer answers to BigQuery (powered_by/bigquery_sync.py says what, and what
never leaves the database). Every run replaces each table with a full snapshot, so it is safe to run at any time.

    ./manage.py sync_registry_to_bigquery --dry-run        # row counts and one sample row per table, nothing sent
    ./manage.py sync_registry_to_bigquery
    ./manage.py sync_registry_to_bigquery --table api_projects --table api_keys

Does nothing (and exits 0) until REGISTRY_BIGQUERY_PROJECT and REGISTRY_BIGQUERY_DATASET are set.
"""

import json

from django.core.exceptions import ImproperlyConfigured
from django.core.management.base import BaseCommand, CommandError
from google.auth.exceptions import GoogleAuthError

from powered_by import bigquery_sync


class Command(BaseCommand):
    help = "Copy the API key registry and developer answers (ids and fixed choices only) to BigQuery."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Show what would be sent without sending it.")
        parser.add_argument(
            "--table",
            action="append",
            choices=sorted(bigquery_sync.TABLES),
            help="Only this table; repeat for several. Must be one REGISTRY_BIGQUERY_TABLES enables. Default: all enabled.",
        )

    def handle(self, *args, dry_run=False, table=None, **options):
        config = None
        if not dry_run:
            try:
                config = bigquery_sync.config()
            except bigquery_sync.SyncNotConfigured as e:
                self.stdout.write(f"Registry sync is off. {e}")
                return

        try:
            enabled = bigquery_sync.enabled_tables()
        except ImproperlyConfigured as e:
            raise CommandError(str(e))
        outside = [name for name in table or [] if name not in enabled]
        if outside:
            raise CommandError(
                f"--table {', '.join(outside)} is not enabled by REGISTRY_BIGQUERY_TABLES "
                f"(enabled: {', '.join(enabled)})."
            )
        selected = table or enabled

        if dry_run:
            for name, _, schema, rows in bigquery_sync.iter_snapshot(selected):
                self.stdout.write(f"{name}: {len(rows)} row(s), {len(schema)} column(s)")
                if rows:
                    self.stdout.write("  " + json.dumps(rows[0], sort_keys=True))
            return

        try:
            session = bigquery_sync.authorized_session(config["credentials_file"])
        except (GoogleAuthError, OSError, ValueError) as e:
            raise CommandError(
                "Could not load Google credentials: check the REGISTRY_BIGQUERY_CREDENTIALS_FILE key file "
                f"(exists, readable, valid JSON) or Application Default Credentials ({e})."
            )
        loader = bigquery_sync.Loader(session, config["project"], config["dataset"], config["location"])
        try:
            counts = bigquery_sync.sync(loader, selected)
        except bigquery_sync.BigQueryError as e:
            raise CommandError(str(e))
        target = f"{config['project']}.{config['dataset']}"
        for name, count in counts.items():
            self.stdout.write(f"{target}.{name}: {count} row(s)")
        self.stdout.write(self.style.SUCCESS(f"Synced {len(counts)} table(s) to {target}."))
