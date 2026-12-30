"""
./manage.py export_experiment_data <slug> [--out PATH]

Writes the experiment's experiment_data rows as JSON Lines, one {"uid", "key", "value", "updated"} object per line (value as the
JSON the client saved; updated in ISO 8601, UTC), ordered by uid then key. To stdout, or to PATH with --out. For the migration
script of the feature that replaces a graduated experiment; run it before purge_experiment.
"""

from django.core.management.base import BaseCommand, CommandError

from experiments import ending
from experiments.models import is_valid_slug


class Command(BaseCommand):
    help = "Write one experiment's saved data (experiment_data) as JSON Lines."

    def add_arguments(self, parser):
        parser.add_argument("slug")
        parser.add_argument("--out", help="write to this file instead of stdout")

    def handle(self, *args, slug, out=None, **options):
        if not is_valid_slug(slug):
            raise CommandError(f"Not an experiment slug: {slug!r}")
        count = 0
        if out:
            with open(out, "w", encoding="utf-8") as handle:
                for line in ending.export_lines(slug):
                    handle.write(line + "\n")
                    count += 1
            self.stderr.write(f"{count} row(s) written to {out}")
        else:
            for line in ending.export_lines(slug):
                self.stdout.write(line)
                count += 1
            self.stderr.write(f"{count} row(s) written")
