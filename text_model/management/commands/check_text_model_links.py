"""Compare the loaded links with what Sefaria serves from Mongo, for a random sample of refs.

    ./venv/bin/python manage.py check_text_model_links --segments 300 --ranges 50 --report <file.md>

See text_model/migration/links_compare.py for what is compared. Read-only on both databases.
"""

from django.core.management.base import BaseCommand

from text_model.migration.base import Context, Options
from text_model.migration.links_compare import render, run_comparison


class Command(BaseCommand):
    help = "Compare links in Postgres (alias text_model) with Sefaria's links from Mongo for a sample of refs."

    def add_arguments(self, parser):
        parser.add_argument("--segments", type=int, default=300)
        parser.add_argument("--ranges", type=int, default=50)
        parser.add_argument("--seed", type=int, default=None)
        parser.add_argument("--text-checks", type=int, default=150, help="chunk ends whose text is compared")
        parser.add_argument("--report", default=None, help="write the markdown report here")

    def handle(self, *args, **opts):
        ctx = Context(Options(domains=["links"]), out=self.stdout)
        try:
            result = run_comparison(ctx, opts["segments"], opts["ranges"], opts["seed"], opts["text_checks"])
        finally:
            ctx.close()
        text = render(result)
        self.stdout.write(text)
        if opts["report"]:
            with open(opts["report"], "w", encoding="utf-8") as f:
                f.write(text + "\n")
