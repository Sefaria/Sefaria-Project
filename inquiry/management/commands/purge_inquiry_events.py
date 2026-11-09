from datetime import timedelta
from django.core.management.base import BaseCommand
from django.utils import timezone
from inquiry.models import Observation


class Command(BaseCommand):
    help = 'Purge raw pilot observations older than 90 days. Dry run unless --apply is passed.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')

    def handle(self, *args, **options):
        stale = Observation.objects.filter(received_at__lt=timezone.now() - timedelta(days=90))
        count = stale.count()
        if options['apply']:
            stale.delete()
        self.stdout.write(f'{"Deleted" if options["apply"] else "Would delete"} {count} expired observations. Assessment retention follows the approved study protocol.')
