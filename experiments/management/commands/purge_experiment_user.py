"""
./manage.py purge_experiment_user <uid>

Deletes every row of one user in the experiment collections (experiment_enrollments, experiment_votes, experiment_feedback,
experiment_data) and prints the count per collection. Account deletion (sefaria.utils.user.delete_user_account) does this itself;
this command is the cleanup when that step failed, or for an account removed some other way. Cannot be undone.
"""

from django.core.management.base import BaseCommand

from experiments import store


class Command(BaseCommand):
    help = "Delete every row of one user (by uid) in the experiment collections."

    def add_arguments(self, parser):
        parser.add_argument("uid", type=int)

    def handle(self, *args, uid, **options):
        for name, count in store.delete_user(uid).items():
            self.stdout.write(f"{name}: {count} deleted")
