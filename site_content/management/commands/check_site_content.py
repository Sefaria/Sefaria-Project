import os
import time
from datetime import timedelta

import requests
import sentry_sdk
import structlog
from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from site_content.monitoring import DEFAULT_GRACE, MOBILE_PATH, alert_text, confirmed, find_problems

logger = structlog.get_logger(__name__)

WEBHOOK_ENV = "SITE_CONTENT_ALERT_WEBHOOK_URL"


def http_fetch(url):
    response = requests.get(url, timeout=20, headers={"User-Agent": "sefaria-site-content-check"})
    return response.status_code, response.text


class Command(BaseCommand):
    help = (
        "Alert when the database has live banners, modals, sidebar ads or app messages that the running site "
        "serves empty. Checks twice before alerting. Posts to the Slack webhook in "
        f"{WEBHOOK_ENV} when set, reports to Sentry, and exits 1 on a confirmed problem."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--base-url", required=True, help="The site as visitors reach it, e.g. https://www.sefaria.org"
        )
        parser.add_argument("--confirm-after", type=int, default=120, help="Seconds before the second check.")
        parser.add_argument(
            "--grace-minutes",
            type=int,
            default=int(DEFAULT_GRACE.total_seconds() // 60),
            help="Ignore items that started or changed this recently.",
        )
        parser.add_argument("--mobile-path", default=MOBILE_PATH, help="App message path, with {locale}.")
        parser.add_argument("--dry-run", action="store_true", help="Print what would be sent; send nothing.")
        parser.add_argument("--force", action="store_true", help="Check even while SITE_CONTENT_SOURCE is not sefaria.")

    def handle(self, *args, **options):
        if getattr(settings, "SITE_CONTENT_SOURCE", "strapi") != "sefaria" and not options["force"]:
            self.stdout.write("skipped: SITE_CONTENT_SOURCE is not sefaria")
            return
        base_url = options["base_url"]
        grace = timedelta(minutes=options["grace_minutes"])

        def run():
            return find_problems(base_url, http_fetch, timezone.now(), grace, options["mobile_path"])

        first = run()
        if not first:
            self.stdout.write("ok")
            return
        time.sleep(options["confirm_after"])
        problems = confirmed(first, run())
        if not problems:
            self.stdout.write("ok (a first-check problem cleared on the second check)")
            logger.info("site_content_check_cleared", problems=[p.key for p in first])
            return

        text = alert_text(base_url, problems)
        self.stdout.write(text)
        if options["dry_run"]:
            return
        logger.error("site_content_expected_but_empty", base_url=base_url, problems=[p.key for p in problems])
        sentry_sdk.capture_message(text, level="error")
        webhook = os.environ.get(WEBHOOK_ENV)
        if webhook:
            try:
                requests.post(webhook, json={"text": text}, timeout=20).raise_for_status()
            except Exception:
                logger.exception("site_content_alert_post_failed")
        raise SystemExit(1)
