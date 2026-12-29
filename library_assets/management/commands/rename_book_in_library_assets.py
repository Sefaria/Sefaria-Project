from django.core.management.base import BaseCommand

from library_assets.refs import rename_book


class Command(BaseCommand):
    help = "Rewrite assets' refs after a book's rename, if that failed at the time (library_assets_book_rename_failed)."

    def add_arguments(self, parser):
        parser.add_argument("old", help="the book's old title")
        parser.add_argument("new", help="its new title")

    def handle(self, *args, **options):
        rename_book(options["old"], options["new"])
