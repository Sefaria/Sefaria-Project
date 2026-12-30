"""
./manage.py purge_retired_experiments

Runs purge_experiment for every retired experiment whose ends_at is more than 30 days past, printing the counts. Run daily by
the experiments-purge-retired CronJob. A retired experiment with no ends_at is not purged: the command names it on stderr and
exits with an error after purging the others (set its ends_at in the admin).
"""

from django.core.management.base import BaseCommand, CommandError

from experiments import ending


class Command(BaseCommand):
    help = "Purge every retired experiment whose ends_at is more than 30 days past."

    def handle(self, *args, **options):
        purged = ending.purge_retired()
        for slug, counts in sorted(purged.items()):
            self.stdout.write(slug + ": " + ", ".join(f"{name}={count}" for name, count in counts.items()))
        self.stdout.write(f"{len(purged)} experiment(s) purged.")
        if purged.missing_ends_at:
            raise CommandError(
                "Retired with no ends_at, not purged (set ends_at in the admin): " + ", ".join(purged.missing_ends_at)
            )
