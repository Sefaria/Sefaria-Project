"""
./manage.py purge_retired_experiments

Runs purge_experiment for every retired experiment whose ends_at is more than 30 days past, printing the counts. Run daily by
the experiments-purge-retired CronJob.
"""

from django.core.management.base import BaseCommand

from experiments import ending


class Command(BaseCommand):
    help = "Purge every retired experiment whose ends_at is more than 30 days past."

    def handle(self, *args, **options):
        purged = ending.purge_retired()
        for slug, counts in sorted(purged.items()):
            self.stdout.write(slug + ": " + ", ".join(f"{name}={count}" for name, count in counts.items()))
        self.stdout.write(f"{len(purged)} experiment(s) purged.")
