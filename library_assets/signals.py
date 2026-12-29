"""Delete a version's file once its row is gone for good, however it went: the API, the admin or an account's deletion."""

import structlog
from django.db import transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver

from .models import AssetVersion
from .storage import get_store

logger = structlog.get_logger(__name__)


def _delete_file(key):
    try:
        get_store().delete(key)
    except Exception as error:  # the row is gone; `sweep_library_assets` removes what is left behind
        logger.error("library_asset_file_not_deleted", key=key, error_type=type(error).__name__)


@receiver(post_delete, sender=AssetVersion, dispatch_uid="library_assets_delete_file")
def delete_file_after_commit(instance, using, **_kwargs):
    key = instance.storage_key
    transaction.on_commit(lambda: _delete_file(key), using=using)
