"""The "expected but empty" check: live content in the database that visitors are not being served.

`find_problems` compares what the database says is live against what a running site actually
serves (through nginx, the CDN and Django), so it catches a broken chain as well as a broken
endpoint. It only counts items that have been live and unchanged for `grace`, which covers the
caches' lag after an edit and keeps a just-started campaign from firing. `check_site_content`
runs it twice, `confirm_after` apart, and alerts only on problems seen both times.
"""

import json
from dataclasses import dataclass
from datetime import timedelta

from .choices import LOCALES, MessageKind
from .models import Message, SidebarAd

PROMOTIONS_PATH = "/api/site-content/promotions"
MOBILE_PATH = "/static/mobile/message-{locale}.json"
DEFAULT_GRACE = timedelta(minutes=10)

# Health surface name -> (queryset factory, key suffix in the promotions payload).
SURFACES = {
    "banner": (lambda: Message.objects.filter(kind=MessageKind.BANNER), "banners"),
    "modal": (lambda: Message.objects.filter(kind=MessageKind.MODAL), "modals"),
    "sidebarAd": (lambda: SidebarAd.objects.all(), "sidebarAds"),
}


@dataclass(frozen=True)
class Problem:
    key: str
    message: str


def _settled_live(queryset, now, grace):
    """Enabled items live at `now` that started, and were last saved, at least `grace` ago."""
    settled = now - grace
    return queryset.filter(enabled=True, start_at__lte=settled, end_at__gte=now, updated_at__lte=settled)


def expected_live(now, grace=DEFAULT_GRACE):
    """{surface: {locale: count}} of settled live items, and {locale: bool} for the app message."""
    web = {
        surface: {
            locale: _settled_live(factory(), now, grace).filter(locales__locale=locale).distinct().count()
            for locale in LOCALES
        }
        for surface, (factory, _) in SURFACES.items()
    }
    mobile = {
        locale: _settled_live(Message.objects.all(), now, grace)
        .filter(should_deploy_on_mobile=True, locales__locale=locale)
        .exists()
        for locale in LOCALES
    }
    return web, mobile


def _get_json(fetch, url):
    """(body, None) or (None, reason). `fetch(url)` returns (status, text)."""
    try:
        status, text = fetch(url)
    except Exception as exc:
        return None, f"request failed: {exc!r}"
    if status != 200:
        return None, f"HTTP {status}"
    try:
        return json.loads(text), None
    except ValueError:
        return None, "the body is not JSON"


def find_problems(base_url, fetch, now, grace=DEFAULT_GRACE, mobile_path=MOBILE_PATH):
    """Every live surface the running site at `base_url` serves empty, or cannot serve at all."""
    base = base_url.rstrip("/")
    web, mobile = expected_live(now, grace)
    problems = []

    if any(count for by_locale in web.values() for count in by_locale.values()):
        payload, error = _get_json(fetch, base + PROMOTIONS_PATH)
        data = payload.get("data") if isinstance(payload, dict) else None
        if error or not isinstance(data, dict):
            problems.append(Problem("promotions", f"{PROMOTIONS_PATH} is failing ({error or 'no data object'})"))
        else:
            for surface, (_, suffix) in SURFACES.items():
                for locale in LOCALES:
                    expected = web[surface][locale]
                    if expected and not data.get(f"{locale}_{suffix}"):
                        problems.append(
                            Problem(
                                f"promotions:{locale}_{suffix}",
                                f"{expected} live {locale} {surface}(s) in the database, none served",
                            )
                        )

    for locale in LOCALES:
        if not mobile[locale]:
            continue
        path = mobile_path.format(locale=locale)
        body, error = _get_json(fetch, base + path)
        if error:
            problems.append(Problem(f"mobile:{locale}", f"{path} is failing ({error})"))
        elif not body:
            problems.append(
                Problem(f"mobile:{locale}", f"a live {locale} app message in the database, {path} serves none")
            )

    return problems


def confirmed(first, second):
    """Problems present in both runs, keyed as in the second."""
    keys = {p.key for p in first}
    return [p for p in second if p.key in keys]


def alert_text(base_url, problems):
    lines = [f"Site content: visitors on {base_url} are missing live content (checked twice)."]
    lines += [f"• {p.message}" for p in problems]
    lines.append("Runbook: wiki projects/modals-rebuild/switchover-runbook (rollback is SITE_CONTENT_SOURCE=strapi).")
    return "\n".join(lines)
