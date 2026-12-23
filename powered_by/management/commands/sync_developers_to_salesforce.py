"""
Brings Salesforce up to date with every developer and Powered by submission (powered_by/salesforce_sync.py says what
is sent). The backfill and the nightly run are both this command; what is already up to date is not sent again.

    ./manage.py sync_developers_to_salesforce --dry-run     # reads Salesforce, writes nothing; counts and field names
    ./manage.py sync_developers_to_salesforce --limit 5     # stop after 5 accounts or projects had something to send
    ./manage.py sync_developers_to_salesforce
    ./manage.py sync_developers_to_salesforce --user 123 --project 45
    ./manage.py sync_developers_to_salesforce --retry-failed

Does nothing (and exits 0) while SALESFORCE_DEVELOPER_SYNC_ENABLED is off or CRM_TYPE is not SALESFORCE; --dry-run
works with the switch off, as long as the Salesforce credentials are set. If anything failed it exits 1 and sends one
report to Sentry (not in a dry run).
"""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from powered_by import salesforce_sync
from powered_by.salesforce_client import SalesforceClient
from powered_by.salesforce_queue import sync_enabled
from powered_by.salesforce_report import report_failures
from powered_by.salesforce_sync import APP_USER, CONTACT, PROJECT, describe_error

# This many accounts or projects in a row met an outage: stop instead of waiting out the retries of every one.
MAX_OUTAGES_IN_A_ROW = 5


class Command(BaseCommand):
    help = "Send developers, API-key status and Powered by submissions to Salesforce."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Count what would be sent without sending it.")
        parser.add_argument("--user", type=int, action="append", help="Only this account id; repeat for several.")
        parser.add_argument("--project", type=int, action="append", help="Only this powered_by_project id; repeatable.")
        parser.add_argument("--retry-failed", action="store_true", help="Only what failed last time.")
        parser.add_argument("--limit", type=int, help="Stop after this many accounts or projects were sent or failed.")

    def handle(self, *args, dry_run=False, user=None, project=None, retry_failed=False, limit=None, **options):
        if limit is not None and limit < 1:
            raise CommandError("--limit must be at least 1.")
        if retry_failed and (user or project):
            raise CommandError("Use --retry-failed without --user and --project.")
        if not dry_run and not sync_enabled():
            self.stdout.write("Salesforce developer sync is off.")
            return
        if not settings.SALESFORCE_BASE_URL:
            raise CommandError("SALESFORCE_BASE_URL is not set.")

        try:
            if user or project:
                accounts, projects = user or [], project or []
            elif retry_failed:
                accounts, projects = salesforce_sync.failed_targets()
            else:
                accounts, projects = salesforce_sync.all_targets()
        except Exception as e:
            if not dry_run:
                report_failures("The Salesforce sync run could not start", [("run", 0, describe_error(e))])
            raise

        client = SalesforceClient(dry_run=dry_run)
        self.stdout.write(f"{len(accounts)} account(s) and {len(projects)} other project(s) to check.")
        targets = [("account", salesforce_sync.sync_account, i) for i in accounts]
        targets += [("project", salesforce_sync.sync_project, i) for i in projects]
        checked = sent = outages = 0
        failures = []
        for kind, sync, object_id in targets:
            if limit is not None and sent + len(failures) >= limit:
                break
            writes_before = client.writes.total()
            checked += 1
            try:
                sync(client, object_id)
            except Exception as e:
                error = describe_error(e)
                failures.append((kind, object_id, error))
                self.stderr.write(f"{kind} {object_id}: {error}")
                outages = outages + 1 if getattr(e, "retryable", False) else 0
                if getattr(e, "stop", False) or outages >= MAX_OUTAGES_IN_A_ROW:
                    self.stderr.write("Stopped: Salesforce is refusing or not answering requests.")
                    break
            else:
                outages = 0
                sent += client.writes.total() > writes_before
        self._summary(client, dry_run, len(targets), checked, sent, len(failures))
        if failures:
            if not dry_run:
                report_failures("A Salesforce sync run had failures", failures)
            raise CommandError(f"{len(failures)} failed.")

    def _summary(self, client, dry_run, total, checked, sent, failed):
        would = "would be " if dry_run else ""
        self.stdout.write(f"Checked {checked} of {total}: {sent} {would}sent, {failed} failed, the rest up to date.")
        if dry_run:
            for label, count in (
                ("app users to create", client.writes[("create", APP_USER)]),
                ("Contacts to create", client.writes[("create", CONTACT)]),
                ("imported Powered by records to adopt", client.writes[("adopt", PROJECT)]),
                (salesforce_sync.SEVERAL_CONTACTS, client.notes[salesforce_sync.SEVERAL_CONTACTS]),
                (salesforce_sync.EMAIL_DIFFERS, client.notes[salesforce_sync.EMAIL_DIFFERS]),
                (salesforce_sync.SUBSCRIBE, client.notes[salesforce_sync.SUBSCRIBE]),
                (salesforce_sync.UNSUBSCRIBE, client.notes[salesforce_sync.UNSUBSCRIBE]),
            ):
                self.stdout.write(f"  {label}: {count}")
        self.stdout.write(f"  {salesforce_sync.UNVERIFIED}: {client.notes[salesforce_sync.UNVERIFIED]}")
        for (action, object_name), count in sorted(client.writes.items()):
            self.stdout.write(f"  {action} {object_name}: {count}")
        for (object_name, field), count in sorted(client.fields.items()):
            self.stdout.write(f"    {object_name}.{field}: {count}")
