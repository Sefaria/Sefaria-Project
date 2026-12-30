"""
./manage.py purge_experiment <slug> [--force]

Deletes the experiment's rows in all five collections (experiment_enrollments, experiment_votes, experiment_feedback,
experiment_data, experiment_stats) and prints the count per collection. Refuses unless the catalogue row is retired or graduated;
--force purges whatever the status, or rows of a slug with no catalogue row. Export a graduated experiment's data first
(export_experiment_data). Cannot be undone.
"""

from django.core.management.base import BaseCommand, CommandError

from experiments import ending
from experiments.models import is_valid_slug


class Command(BaseCommand):
    help = (
        "Delete every row of one experiment in the experiment collections (retired or graduated only, unless --force)."
    )

    def add_arguments(self, parser):
        parser.add_argument("slug")
        parser.add_argument("--force", action="store_true", help="purge whatever the experiment's status")

    def handle(self, *args, slug, force=False, **options):
        if not is_valid_slug(slug):
            raise CommandError(f"Not an experiment slug: {slug!r}")
        try:
            counts = ending.purge(slug, force=force)
        except ending.PurgeRefused as exc:
            raise CommandError(str(exc)) from exc
        for name, count in counts.items():
            self.stdout.write(f"{name}: {count} deleted")
