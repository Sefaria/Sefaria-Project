"""Retry the Library Assistant personalization deletion for accounts already deleted.

Account deletion calls the chatbot once (sefaria.utils.chatbot.delete_chatbot_personalization) and,
when that fails, logs `chatbot_personalization_delete_failed` with the uid and this command. The
chatbot deletion is idempotent, so a uid can be retried any number of times.
"""

from django.core.management.base import BaseCommand, CommandError

from sefaria.utils.chatbot import delete_chatbot_personalization


class Command(BaseCommand):
    help = "Delete the Library Assistant personalization data of deleted accounts (retry)."

    def add_arguments(self, parser):
        parser.add_argument("uids", nargs="+", type=int)

    def handle(self, *args, **options):
        failed = [uid for uid in options["uids"] if not delete_chatbot_personalization(uid)]
        if failed:
            raise CommandError(f"Not deleted (see the log): {' '.join(map(str, failed))}")
        self.stdout.write(f"Deleted for {len(options['uids'])} account(s).")
