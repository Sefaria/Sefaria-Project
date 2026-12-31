"""
Publish the books in a file written by `export_books`: insert them, then restart this deployment's pods one at
a time so they learn the books. Runs as a job in the cluster. How to run it: docs/agent_docs/scripts.md.

    ./manage.py import_books gs://<bucket>/<file>              # dry run: what would go in, and what can't
    ./manage.py import_books gs://<bucket>/<file> --execute
    ./manage.py import_books --latest <cauldron>               # its newest export, instead of a file name
    ./manage.py import_books --list                            # past runs
    ./manage.py import_books --resume <run>                    # finish a run that stopped part way
    ./manage.py import_books --undo <run> [--execute]          # remove what a run inserted
"""

import os
import signal
import sys
import urllib.parse

from django.core.management.base import BaseCommand, CommandError

from sefaria.helper import book_copy, book_refresh


class Command(BaseCommand):
    help = "Publish books exported from a cauldron, without a fleet-wide cache rebuild."
    requires_system_checks = []

    def add_arguments(self, parser):
        what = parser.add_mutually_exclusive_group(required=True)
        what.add_argument("file", nargs="?", help="the file export_books wrote")
        what.add_argument("--latest", metavar="CAULDRON", help="that cauldron's newest export in BOOK_COPY_BUCKET")
        what.add_argument("--undo", metavar="RUN", help="remove the books that run inserted")
        what.add_argument("--resume", metavar="RUN", help="finish a run that stopped part way")
        what.add_argument("--list", action="store_true", help="list past runs")
        parser.add_argument("--execute", action="store_true", help="really insert, or undo (default: a dry run)")

    def log(self, message):
        self.stdout.write(message)
        self.stdout.flush()

    def command(self, arguments):
        """The full command to paste: through the launcher, if it started this job."""
        return f"\n  {os.environ.get('BOOK_COPY_LAUNCHER', './manage.py')} import_books {arguments}"

    def handle(self, *args, file, latest, undo, resume, execute, **options):
        from sefaria.system.database import db

        self.db, self.env = db, os.environ.get("ENV_NAME", "local")
        # So a deleted or evicted job still releases the lock.
        signal.signal(signal.SIGTERM, lambda *_: sys.exit("stopped"))
        try:
            if options["list"]:
                for run in db[book_copy.RUNS].find().sort("_id", 1):
                    self.log(f"{run['_id']}  {run['status']}  from {run['source']}: {', '.join(run['books'])}")
            elif resume:
                self.resume(resume)
            elif undo:
                self.undo(undo, execute)
            else:
                if latest:
                    bucket = os.environ.get("BOOK_COPY_BUCKET")
                    if not bucket:
                        raise CommandError("--latest needs BOOK_COPY_BUCKET (bookCopy.bucket in the Helm values)")
                    file = book_copy.latest_export(bucket, latest)
                    self.log(f"Newest export from {latest}: {file}")
                self.copy(file, execute)
        except book_copy.BookCopyError as e:
            raise CommandError(str(e))

    def refresher(self):
        """Built before anything is written, so a job that can't reach the cluster changes nothing."""
        from django.conf import settings

        cluster = book_refresh.Cluster(self.env, os.environ.get("K8S_NAMESPACE", "default"))
        if not cluster.pods(book_refresh.WEB):
            raise book_copy.BookCopyError(f"no web pods found for {self.env}")
        host = urllib.parse.urlparse(settings.FRONT_END_URL).netloc
        return lambda run: book_refresh.Refresh(run, cluster, book_refresh.Caches(), host, self.log)

    def copy(self, file, execute):
        bundle = book_copy.read_bundle(file)
        if not execute:
            self.plan_copy(bundle)
            self.log(f"Dry run: nothing was inserted. To insert exactly this:{self.command(f'{file} --execute')}")
            return
        if not self.db.client.admin.command("hello").get("isWritablePrimary"):
            raise book_copy.BookCopyError("Mongo is not a writable primary here; nothing was inserted")
        refresher = self.refresher()
        with book_copy.Lock(self.db) as lock:
            plan = self.plan_copy(bundle)
            dropped = list(map(list, plan.dropped.items()))
            run = book_copy.Run.create(
                self.db, lock, source=bundle["source"], file=file, books=plan.books, dropped=dropped
            )
            self.log(f"Run {run.id}")
            try:
                book_copy.execute(plan, self.db, run.record, run.beat)
            except Exception as e:
                raise book_copy.BookCopyError(f"insert failed: {e}. Remove what went in: --undo {run.id} --execute")
            run.set(status="refreshing copy")
            refresher(run).go(expect_present=True, done_status="done")
        self.log(f"Done. If the books look wrong on the site:{self.command(f'--undo {run.id}')}")

    def plan_copy(self, bundle):
        # First: a half-copied run's books would otherwise only be reported as "already there".
        book_copy.Run.refuse_if_unfinished(self.db)
        plan = book_copy.build_plan(bundle, self.db, dest=self.env)
        self.log(plan.summary())
        if plan.errors:
            raise book_copy.BookCopyError("fix the errors above first; nothing was inserted")
        if not plan.books:
            raise book_copy.BookCopyError("nothing to copy")
        return plan

    def undo(self, run_id, execute):
        if not execute:
            self.plan_undo(book_copy.Run(self.db, run_id))
            self.log(f"Dry run: nothing was deleted. To delete these:{self.command(f'--undo {run_id} --execute')}")
            return
        refresher = self.refresher()
        with book_copy.Lock(self.db) as lock:
            run = book_copy.Run(self.db, run_id, lock)
            inserted, plan = self.plan_undo(run)
            before = {k: run.doc().get(k) for k in ("status", "refresh_started")}
            # refresh_started: pods the copy restarted hold the books too, so every pod restarts again.
            run.set(status="undoing", refresh_started=None)
            try:
                self.log(f"deleted: {book_copy.undo(self.db, inserted, plan.keep, run.beat)}")
            except book_copy.EditedMeanwhile:
                run.set(**before)
                raise
            run.set(status="refreshing undo")
            refresher(run).go(expect_present=False, done_status="undone")
        self.log("Undone. Segments the search cron already indexed drop out at the next full search rebuild.")

    def plan_undo(self, run):
        """(what the run inserted, the undo plan), or an error if undoing isn't safe."""
        book_copy.Run.refuse_if_unfinished(self.db, but=run.id)
        status = run.doc()["status"]
        if status in ("undone", "refreshing undo"):
            raise book_copy.BookCopyError(f"run {run.id} is {status}")
        inserted = run.inserted()
        plan = book_copy.plan_undo(self.db, inserted)
        for warning in plan.warnings:
            self.log(f"WARNING {warning}")
        if plan.blockers:
            shown = "\n  ".join(plan.blockers[:50])
            raise book_copy.BookCopyError(
                f"nothing {'more ' if status == 'undoing' else ''}was deleted: undoing would lose or break work done since the copy "
                f"({len(plan.blockers)}):\n  {shown}\nTo remove such a book anyway, delete it on the site, then undo."
            )
        if plan.kept_names:
            self.log(f"keeping, edited since or used outside this run: {', '.join(plan.kept_names)}")
        self.log(f"to delete: { {coll: len(ids) - len(plan.keep.get(coll, [])) for coll, ids in inserted.items()} }")
        return inserted, plan

    def resume(self, run_id):
        refresher = self.refresher()
        with book_copy.Lock(self.db) as lock:
            book_copy.Run.refuse_if_unfinished(self.db, but=run_id)
            run = book_copy.Run(self.db, run_id, lock)
            status = run.doc()["status"]
            if status in ("copying", "undoing"):
                raise book_copy.BookCopyError(f"it stopped while {status}; run --undo {run_id} --execute")
            if status not in ("refreshing copy", "refreshing undo"):
                raise book_copy.BookCopyError(f"nothing to resume: the run is {status}")
            copied = status == "refreshing copy"
            refresher(run).go(expect_present=copied, done_status="done" if copied else "undone")
        self.log("Done.")
