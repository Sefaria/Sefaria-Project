"""Reports failed Salesforce syncs to Sentry, with ids and error codes only."""

from collections import Counter

import sentry_sdk
from django.conf import settings

from sefaria.settings_utils import ALWAYS_REPORT_TAG


class SalesforceSyncFailed(Exception):
    pass


def report_failures(summary, failures):
    """
    One Sentry event for all of `failures`, (kind, id, error text) tuples, whatever the sample rate. The summary has
    no ids in it, so repeats group together. The exception is made here and has no traceback, breadcrumbs are
    dropped, and nothing else about the run is attached.
    """
    with sentry_sdk.isolation_scope() as isolation, sentry_sdk.new_scope() as scope:
        isolation.clear_breadcrumbs()
        own_client = None
        if not sentry_sdk.is_initialized():
            # Celery workers and management commands don't start Sentry.
            own_client = sentry_sdk.Client(
                dsn=getattr(settings, "SENTRY_DSN", None),
                environment=getattr(settings, "SENTRY_ENVIRONMENT", None),
                release=getattr(settings, "SENTRY_CODE_VERSION", None),
                default_integrations=False,
                auto_enabling_integrations=False,
                send_default_pii=False,
            )
            scope.set_client(own_client)
        scope.set_tag(ALWAYS_REPORT_TAG, "true")
        # Joined into strings: Sentry keeps only the first ten items of a list.
        ids = {
            f"failed_{kind}s": ", ".join(str(i) for k, i, _ in failures if k == kind) for kind in ("account", "project")
        }
        errors = "; ".join(f"{error} (x{count})" for error, count in Counter(e for *_, e in failures).most_common())
        scope.set_context("salesforce_sync", {"failed": len(failures), **ids, "errors": errors})
        sentry_sdk.capture_exception(SalesforceSyncFailed(summary))
        if own_client:
            own_client.close(timeout=10)
