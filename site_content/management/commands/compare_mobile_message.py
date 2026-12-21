import json

import requests
from django.core.management.base import BaseCommand
from django.utils import timezone

from site_content.choices import LOCALES, MessageKind
from site_content.public_api import _mobile_candidates, build_mobile_message

STRAPI_PATHS = {"en": "/api/mobile-message", "he": "/api/mobile-message-he"}


def strapi_mobile_message(strapi_url, locale):
    response = requests.get(
        strapi_url.rstrip("/") + STRAPI_PATHS[locale],
        timeout=30,
        headers={"User-Agent": "sefaria-site-content-compare"},
    )
    response.raise_for_status()
    return response.json()


def candidates(locale, now):
    """Every message the app could get for `locale` now, in the order the new endpoint ranks them."""
    return [
        f"{kind}: {message.internal_name} (start {message.start_at:%Y-%m-%d %H:%M})"
        for kind in (MessageKind.MODAL, MessageKind.BANNER)
        for message in _mobile_candidates(kind, locale, now)
    ]


class Command(BaseCommand):
    help = (
        "Compare the app's interrupting message as Strapi serves it with the one built from this database, "
        "per locale, and list every message that qualifies. Run it after a fresh import. Read-only. Exits 1 "
        "on any difference."
    )

    def add_arguments(self, parser):
        parser.add_argument("--strapi-url", required=True, help="Strapi base URL, e.g. https://cms.sefaria.org")

    def handle(self, *args, **options):
        now = timezone.now()
        differs = False
        for locale in LOCALES:
            theirs = strapi_mobile_message(options["strapi_url"], locale)
            ours = build_mobile_message(locale, now)
            qualifying = candidates(locale, now)
            same = theirs == ours
            differs |= not same
            self.stdout.write(f"== {locale}: {'same' if same else 'DIFFERENT'}; {len(qualifying)} qualifying")
            for line in qualifying:
                self.stdout.write(f"   {line}")
            if not same:
                self.stdout.write("   strapi: " + json.dumps(theirs, ensure_ascii=False))
                self.stdout.write("   ours:   " + json.dumps(ours, ensure_ascii=False))
                if theirs and ours:
                    for key in sorted(set(theirs) | set(ours)):
                        if theirs.get(key) != ours.get(key):
                            self.stdout.write(f"   field {key}: strapi={theirs.get(key)!r} ours={ours.get(key)!r}")
        if differs:
            raise SystemExit(1)
