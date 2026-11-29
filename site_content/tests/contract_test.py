"""The promotions payload against the browser's own description of it.

`e2e-tests/support/strapi-payload-factory.js` declares every field the frontend reads (its
FIELD_DEFAULTS) with a default of the right type. These tests hold the endpoint's rows to that
declaration, and write the payload of a fixed content state to a JSON fixture that a Jest test
(`static/js/sefaria/tests/siteContentPayloadContract.test.js`) feeds through the real selection
code. Regenerate the fixture with `SITE_CONTENT_WRITE_FIXTURE=1` after an intended shape change.
"""

import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest

from site_content.models import Message, SidebarAd
from site_content.public_api import build_promotions
from site_content.serializers import apply_item

from .helpers import banner_item, modal_item, sidebar_ad_item

pytestmark = pytest.mark.django_db

FACTORY = Path(__file__).resolve().parents[2] / "e2e-tests" / "support" / "strapi-payload-factory.js"
FIXTURE = (
    Path(__file__).resolve().parents[2]
    / "static"
    / "js"
    / "sefaria"
    / "tests"
    / "fixtures"
    / "siteContentPromotions.json"
)

SYNTHETIC_NOW = datetime(2026, 9, 15, 16, 0, tzinfo=UTC)
CREATED = datetime(2026, 8, 16, 16, 0, tzinfo=UTC)
UPDATED = datetime(2026, 9, 14, 16, 0, tzinfo=UTC)
TYPE_KEYS = {"banner": "banners", "modal": "modals", "sidebarAd": "sidebarAds"}

# Fields whose factory default is null, with the JSON types a populated row may carry.
NULL_DEFAULT_TYPES = {
    "documentId": (str,),
    "internalBannerName": (str,),
    "internalModalName": (str,),
    "internalCampaignId": (str,),
    "bannerStartDate": (str,),
    "bannerEndDate": (str,),
    "modalStartDate": (str,),
    "modalEndDate": (str,),
    "startTime": (str,),
    "endTime": (str,),
    "locale": (str,),
    "countriesToTarget": (dict, type(None)),
    "buttonIcon": (dict, type(None)),
    "sidebarAdBackgroundColor": (str, type(None)),
}


def factory_field_defaults():
    """FIELD_DEFAULTS from the factory as {type: {field: python value or Ellipsis for non-literals}}."""
    source = FACTORY.read_text()
    spreads = {}
    for name, body in re.findall(r"const (\w+) = Object\.freeze\(\{([^}]*)\}\);", source):
        spreads[name] = dict(re.findall(r"(\w+):\s*(true|false)", body))
    block = source[source.index("const FIELD_DEFAULTS = {") :]
    block = block[: block.index("\n};\n")]
    result, current = {}, None
    for line in block.splitlines():
        line = re.sub(r"(^|\s)//.*$", "", line).strip()
        header = re.match(r"^(\w+): \{$", line)
        if header:
            current = result.setdefault(header.group(1), {})
            continue
        spread = re.match(r"^\.\.\.(\w+),$", line)
        if spread and current is not None:
            current.update({k: v == "true" for k, v in spreads[spread.group(1)].items()})
            continue
        field = re.match(r"^(\w+): (.+?),?$", line)
        if field and current is not None:
            current[field.group(1)] = _literal(field.group(2))
    return result


def _literal(text):
    if text == "null":
        return None
    if text in ("true", "false"):
        return text == "true"
    if text == "[]":
        return []
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    if re.fullmatch(r"'.*'|\".*\"", text):
        return text[1:-1]
    return ...  # an expression such as daysFromNow(-30), which yields an ISO string


def fixed(instance, document_id):
    type(instance).objects.filter(pk=instance.pk).update(
        strapi_document_id=document_id, created_at=CREATED, updated_at=UPDATED
    )


def window(start, end):
    return {"start_at": start, "end_at": end}


def build_fixture_payload():
    """A fixed content state covering both locales, targeting, audience and every sidebar field."""
    fixed(
        apply_item(
            Message,
            banner_item(
                internal_name="contract-banner-bilingual",
                **window("2026-09-14T16:00:00.000Z", "2026-09-16T16:00:00.000Z"),
                locales={
                    "en": {
                        "text": "English **banner**\nline two",
                        "button_text": "Give",
                        "button_url": "https://example.org/give",
                    },
                    "he": {
                        "text": "באנר",
                        "button_text": "תרמו",
                        "button_url": "https://example.org/he-give",
                        "country_mode": "include",
                        "countries": ["GB"],
                    },
                },
            ),
        ),
        "contract-banner-1",
    )
    fixed(
        apply_item(
            Message,
            banner_item(
                internal_name="contract-banner-logged-in",
                show_to="logged_in_only",
                background_color="",
                **window("2026-09-10T16:00:00.000Z", "2026-09-20T16:00:00.000Z"),
                locales={"en": {"text": "Members only"}},
            ),
        ),
        "contract-banner-2",
    )
    fixed(
        apply_item(
            Message,
            modal_item(
                internal_name="contract-modal",
                show_delay=3,
                show_to_donor=True,
                show_to_non_donor=True,
                **window("2026-09-14T16:00:00.000Z", "2026-09-16T16:00:00.000Z"),
                locales={
                    "en": {"header": "", "text": "Modal body", "button_text": "Read", "button_url": "/texts"},
                    "he": {"header": "כותרת", "text": "גוף", "button_text": "קראו", "button_url": "/texts"},
                },
            ),
        ),
        "contract-modal-1",
    )
    fixed(
        apply_item(
            SidebarAd,
            sidebar_ad_item(
                internal_campaign_id="contract-ad",
                **window("2026-09-14T16:00:00.000Z", "2026-09-16T16:00:00.000Z"),
                locales={
                    "en": {
                        "title": "Learn",
                        "body_text": "Ad **body**",
                        "button_text": "Go",
                        "button_url": "https://example.org/ad",
                        "show_to": "all",
                        "background_color": "#004E5F",
                    },
                    "he": {
                        "title": "ללמוד",
                        "body_text": "גוף",
                        "button_text": "קדימה",
                        "button_url": "https://example.org/ad",
                    },
                },
            ),
        ),
        "contract-ad-1",
    )
    return build_promotions(SYNTHETIC_NOW)


def json_type(value):
    return {bool: "boolean", int: "number", float: "number", str: "string", list: "array", dict: "object"}.get(
        type(value), "null" if value is None else type(value).__name__
    )


def test_factory_parser_reads_every_type():
    defaults = factory_field_defaults()
    assert set(defaults) == set(TYPE_KEYS)
    assert defaults["banner"]["showToDonor"] is False
    assert defaults["sidebarAd"]["newsletterMailingLists"] == []
    assert len(defaults["modal"]) >= 20


@pytest.mark.parametrize("content_type", sorted(TYPE_KEYS))
def test_rows_carry_exactly_the_factory_fields_with_matching_types(content_type):
    defaults = factory_field_defaults()[content_type]
    payload = build_fixture_payload()
    for locale in ("en", "he"):
        rows = payload["data"][f"{locale}_{TYPE_KEYS[content_type]}"]
        assert rows, f"no {locale} {content_type} rows in the fixture"
        for row in rows:
            assert set(row) == set(defaults), (
                f"{content_type}: missing {set(defaults) - set(row)}, unexpected {set(row) - set(defaults)}"
            )
            for field, default in defaults.items():
                value = row[field]
                if default is None:
                    allowed = NULL_DEFAULT_TYPES.get(field, (str, type(None)))
                    assert isinstance(value, allowed), f"{content_type}.{field}={value!r}"
                elif default is ...:
                    assert isinstance(value, str) and value.endswith("Z"), f"{content_type}.{field}={value!r}"
                elif isinstance(default, str) and value is None:
                    continue  # optional text the editor left blank arrives as null, as from Strapi
                else:
                    assert json_type(value) == json_type(default), f"{content_type}.{field}={value!r}"


def test_jest_fixture_matches_the_endpoint():
    payload = build_fixture_payload()
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if os.environ.get("SITE_CONTENT_WRITE_FIXTURE"):
        FIXTURE.parent.mkdir(parents=True, exist_ok=True)
        FIXTURE.write_text(text)
    assert FIXTURE.exists(), "Run with SITE_CONTENT_WRITE_FIXTURE=1 to create the fixture"
    assert json.loads(FIXTURE.read_text()) == payload, "Regenerate with SITE_CONTENT_WRITE_FIXTURE=1"
