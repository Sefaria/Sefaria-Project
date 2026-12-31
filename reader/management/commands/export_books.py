"""
Validate new books on this deployment (a cauldron) and write them, with the terms, categories and links they
need, to one file for `import_books` on prod. Changes nothing here. How to run it: docs/agent_docs/scripts.md.

    ./manage.py export_books --category "Mishnah/Modern Commentary on Mishnah/Kehati"
    ./manage.py export_books --titles "Book A" "Book B" --out /tmp/books.bson.gz
"""

import os

from django.core.management.base import BaseCommand, CommandError

from sefaria.helper import book_copy


class Command(BaseCommand):
    help = "Validate new books and write them to one file, to publish on prod with import_books."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("--titles", nargs="*", default=[])
        parser.add_argument("--category", help="slash-separated path: every book under it")
        parser.add_argument("--out", help="a file or gs:// URL (default: a new file in the BOOK_COPY_BUCKET bucket)")

    def handle(self, *args, titles, category, out, **options):
        if not (titles or category):
            raise CommandError("give --titles or --category")
        env, bucket = os.environ.get("ENV_NAME", "local"), os.environ.get("BOOK_COPY_BUCKET")
        if not (out or bucket):
            raise CommandError("give --out, or set BOOK_COPY_BUCKET (bookCopy.bucket in the Helm values)")
        out = out or f"gs://{bucket}/{book_copy.export_name(env)}"

        from sefaria.helper import book_export  # loads the library
        from sefaria.system.database import db

        titles = list(dict.fromkeys(titles + (book_export.books_in(category.split("/")) if category else [])))
        if not titles:
            raise CommandError(f"no books under {category}")
        books = book_export.check_books(titles, log=lambda message: self.stdout.write(message))
        for title, info in books.items():
            for error in info["errors"]:
                self.stdout.write(self.style.WARNING(f"INVALID {title}: {error}"))
        docs = book_copy.collect(books, db)
        self.stdout.write(f"documents: { {coll: len(d) for coll, d in docs.items()} }")
        book_copy.write_bundle(out, env, books, docs)
        self.stdout.write(
            self.style.SUCCESS(
                f"Next, a dry run on prod:\n  scripts/k8s/run-book-copy.sh prod production import_books {out}"
            )
        )
