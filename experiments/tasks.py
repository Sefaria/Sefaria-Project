"""
Celery tasks of Reader Experiments. The project runs no Celery beat: the schedule is the Helm CronJobs
(helm-chart/sefaria/templates/cronjob/experiments-*.yaml), which run the matching management commands. These tasks run the same
code when something wants to queue it instead (e.g. ``compute_stats.delay()`` from a shell).
"""

from typing import Any

from experiments import ending, stats
from sefaria.celery_setup.app import app


@app.task(bind=True, name="experiments.compute_stats", acks_late=True, ignore_result=True)
def compute_stats(self: Any) -> None:
    """Rewrites experiment_stats for every live experiment (hourly)."""
    stats.compute_stats()


@app.task(bind=True, name="experiments.purge_retired", acks_late=True, ignore_result=True)
def purge_retired(self: Any) -> None:
    """Purges every retired experiment whose ends_at is more than 30 days past (daily)."""
    ending.purge_retired()
