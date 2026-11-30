"""
Copies the API key registry and the developer answers to BigQuery (powered_by/bigquery_sync.py says what, and what
never leaves the database). Every run replaces each table with a full snapshot, so it is safe to run at any time.

    ./manage.py sync_registry_to_bigquery --dry-run        # row counts and one sample row per table, nothing sent
    ./manage.py sync_registry_to_bigquery
    ./manage.py sync_registry_to_bigquery --table api_projects --table api_keys

Does nothing (and exits 0) until REGISTRY_BIGQUERY_PROJECT and REGISTRY_BIGQUERY_DATASET are set.
"""

import json

from django.core.management.base import BaseCommand, CommandError

from powered_by import bigquery_sync


class Command(BaseCommand):
    help = "Copy the API key registry and developer answers (ids and fixed choices only) to BigQuery."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Show what would be sent without sending it.")
        parser.add_argument(
            "--table",
            action="append",
            choices=sorted(bigquery_sync.TABLES),
            help="Only this table; repeat for several. Default: all.",
        )

    def handle(self, *args, dry_run=False, table=None, **options):
        if dry_run:
            for name, (_, schema, rows) in bigquery_sync.snapshot(table).items():
                self.stdout.write(f"{name}: {len(rows)} row(s), {len(schema)} column(s)")
                if rows:
                    self.stdout.write("  " + json.dumps(rows[0], sort_keys=True))
            return

        try:
            config = bigquery_sync.config()
        except bigquery_sync.SyncNotConfigured as e:
            self.stdout.write(f"Registry sync is off. {e}")
            return

        loader = bigquery_sync.Loader(
            bigquery_sync.authorized_session(config["credentials_file"]),
            config["project"],
            config["dataset"],
            config["location"],
        )
        try:
            counts = bigquery_sync.sync(loader, table)
        except bigquery_sync.BigQueryError as e:
            raise CommandError(str(e))
        target = f"{config['project']}.{config['dataset']}"
        for name, count in counts.items():
            self.stdout.write(f"{target}.{name}: {count} row(s)")
        self.stdout.write(self.style.SUCCESS(f"Synced {len(counts)} table(s) to {target}."))
