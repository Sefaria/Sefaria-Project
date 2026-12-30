"""Remove asset files that no version refers to, left by a failed save or a failed delete. Dry run unless --delete."""

import datetime

from django.core.management.base import BaseCommand
from django.utils import timezone

from library_assets.models import AssetVersion
from library_assets.storage import get_store


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser):
        parser.add_argument("--delete", action="store_true", help="Delete the files instead of listing them.")

    def handle(self, *_args, **options):
        store = get_store()
        # A save writes its file before its row, so a young file may still be getting its row.
        before = timezone.now() - datetime.timedelta(days=1)
        old = [key for key, changed in store.keys_and_times() if changed < before]
        known = set(AssetVersion.objects.values_list("storage_key", flat=True))
        orphans = [key for key in old if key not in known]
        for key in orphans:
            if options["delete"]:
                store.delete(key)
            self.stdout.write(key)
        self.stdout.write(f"{len(orphans)} orphaned files {'deleted' if options['delete'] else 'found'}")
