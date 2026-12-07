"""
./manage.py compute_experiment_stats

Rewrites experiment_stats for every live experiment (experiments/stats.py) and prints each row's counts. Run hourly by the
experiments-compute-stats CronJob.
"""

from django.core.management.base import BaseCommand

from experiments import stats

FIELDS = ("tried", "came_back", "votes", "votes_14d", "tried_14d", "loved", "up", "down")


class Command(BaseCommand):
    help = "Recompute the leaderboard numbers (experiment_stats) for every live experiment."

    def handle(self, *args, **options):
        written = stats.compute_stats()
        for slug, row in sorted(written.items()):
            self.stdout.write(slug + ": " + ", ".join(f"{field}={row[field]}" for field in FIELDS))
        self.stdout.write(f"{len(written)} experiment(s) computed.")
