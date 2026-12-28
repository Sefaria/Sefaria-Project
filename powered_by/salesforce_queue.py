"""
Asks a Celery worker to bring accounts or projects up to date in Salesforce. Called from the code that changes them,
so it never raises and never waits long. Without Celery nothing is queued and the scheduled run of
sync_developers_to_salesforce sends the change.
"""

import logging

from django.conf import settings
from django.db import transaction

logger = logging.getLogger(__name__)

BROKER_TIMEOUT = 2


def sync_enabled():
    return bool(
        getattr(settings, "SALESFORCE_DEVELOPER_SYNC_ENABLED", False)
        and getattr(settings, "CRM_TYPE", None) == "SALESFORCE"
        and getattr(settings, "SALESFORCE_BASE_URL", None)
    )


def queue_salesforce_sync(user_ids=(), project_ids=(), countdown=0):
    """Once the current transaction commits. project_ids are powered_by_project ids."""
    if not sync_enabled() or not getattr(settings, "CELERY_ENABLED", False):
        return
    user_ids, project_ids = list(user_ids), list(project_ids)
    transaction.on_commit(lambda: _send(user_ids, project_ids, countdown), robust=True)


def _send(user_ids, project_ids, countdown):
    try:
        from sefaria.celery_setup.app import app
        from sefaria.celery_setup.config import CeleryQueue

        from .tasks import sync_to_salesforce

        # Celery's shared connection has no socket timeout, so an unreachable Redis would hold the request.
        timeouts = {"socket_connect_timeout": BROKER_TIMEOUT, "socket_timeout": BROKER_TIMEOUT}
        options = {**(app.conf.broker_transport_options or {}), **timeouts, "max_retries": 0}
        if "sentinel_kwargs" in options:
            options["sentinel_kwargs"] = {**options["sentinel_kwargs"], **timeouts}
        with app.connection_for_write(transport_options=options, connect_timeout=BROKER_TIMEOUT) as connection:
            sync_to_salesforce.apply_async(
                args=[user_ids, project_ids],
                queue=CeleryQueue.TASKS.value,
                countdown=countdown,
                connection=connection,
                retry=False,
            )
    except Exception as e:
        logger.error(
            "Could not queue the Salesforce sync of accounts %s, projects %s: %s",
            user_ids,
            project_ids,
            type(e).__name__,
        )
