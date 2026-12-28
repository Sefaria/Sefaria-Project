import logging

from sefaria.celery_setup.app import app

logger = logging.getLogger(__name__)

MAX_RETRIES = 6


@app.task(
    bind=True,
    name="powered_by.sync_to_salesforce",
    max_retries=MAX_RETRIES,
    acks_late=True,
    ignore_result=True,
)
def sync_to_salesforce(self, user_ids, project_ids):
    """Brings the accounts and projects up to date in Salesforce, from the database as it is when this runs."""
    from .salesforce_client import SalesforceClient
    from .salesforce_queue import sync_enabled
    from .salesforce_report import report_failures
    from .salesforce_sync import describe_error, sync_account, sync_project

    if not sync_enabled():
        return
    # One attempt per call: the waiting is done between task retries, not on the shared worker.
    client = SalesforceClient(fail_fast=True)
    retry = False
    failures = []
    targets = [(sync_account, "account", i) for i in user_ids] + [(sync_project, "project", i) for i in project_ids]
    for position, (sync, kind, object_id) in enumerate(targets):
        try:
            sync(client, object_id)
        except Exception as e:
            can_retry = getattr(e, "retryable", False) and self.request.retries < self.max_retries
            retry = retry or can_retry
            # No traceback: its frames hold names, emails and answers.
            log = logger.warning if can_retry else logger.error
            log("Salesforce sync of %s %s failed: %s", kind, object_id, describe_error(e))
            if not can_retry:
                failures.append((kind, object_id, describe_error(e)))
            if getattr(e, "retryable", False) or getattr(e, "stop", False):
                failures += [(kind, object_id, "not tried") for _, kind, object_id in targets[position + 1 :]]
                break
    if retry:
        # 1, 2, 4 ... 32 minutes. After the last one the nightly run takes over.
        raise self.retry(countdown=60 * 2**self.request.retries)
    if failures:
        report_failures("A Salesforce sync task failed", failures)
