import structlog
from django.core.management.base import BaseCommand

from sefaria.helper.user_id_sequence import advance_user_id_sequence_past_profiles

logger = structlog.get_logger(__name__)


class Command(BaseCommand):
    help = "Move the auth_user id sequence past the highest Mongo profile id. Safe to run repeatedly."

    def handle(self, *args, **options):
        try:
            result = advance_user_id_sequence_past_profiles()
        except Exception:
            # Never block startup: the caller treats this as best effort.
            logger.exception("advance_user_id_sequence failed")
            self.stderr.write("advance_user_id_sequence failed; see log")
            return
        self.stdout.write(f"advance_user_id_sequence: {'advanced to ' + str(result) if result else 'no change'}")
