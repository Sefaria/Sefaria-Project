from datetime import UTC, datetime, timedelta
from unittest import mock

import pytest
from structlog.testing import capture_logs

from site_content import public_api
from site_content.choices import PageType
from site_content.models import (
    JobPosting,
    Message,
    MessageLocale,
    Product,
    ProductCallToActionLocale,
    SidebarAd,
    SidebarAdLocale,
    TeamMember,
    TeamMemberLocale,
)
from site_content.public_api import (
    build_health,
    build_jobs,
    build_mobile_message,
    build_products,
    build_promotions,
    build_team,
)
from site_content.serializers import apply_item

from .helpers import banner_item, job_posting_item, modal_item, product_item, sidebar_ad_item, team_member_item

pytestmark = pytest.mark.django_db

NOW = datetime(2030, 1, 8, 12, 0, tzinfo=UTC)


def iso(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def window(start_days, end_days, around=NOW):
    return {"start_at": iso(around + timedelta(days=start_days)), "end_at": iso(around + timedelta(days=end_days))}


def make(model, item):
    return apply_item(model, item, updated_by="editor@sefaria.org")


def rows(payload, key):
    return payload["data"][key]


# ---------------------------------------------------------------------------
# Promotions shape
# ---------------------------------------------------------------------------


def test_empty_payload_has_every_key_in_order():
    payload = build_promotions(NOW)
    assert list(payload["data"]) == [
        "en_banners",
        "he_banners",
        "en_modals",
        "he_modals",
        "en_sidebarAds",
        "he_sidebarAds",
    ]
    assert all(value == [] for value in payload["data"].values())
    assert payload["meta"] == {"droppedRowCount": {"banners": 0, "modals": 0, "sidebarAds": 0}}


def test_banner_rows_one_per_locale_with_strapi_field_names():
    banner = make(Message, banner_item(show_to="logged_out_only", show_to_donor=True))
    payload = build_promotions(NOW)
    en, he = rows(payload, "en_banners"), rows(payload, "he_banners")
    assert len(en) == len(he) == 1
    row = en[0]
    assert row == {
        "documentId": str(banner.id),
        "internalBannerName": "test-banner",
        "bannerText": "**Give** today\n\nThanks",
        "buttonText": "Donate",
        "buttonURL": "https://example.org/give",
        "bannerStartDate": "2030-01-01T00:00:00.000Z",
        "bannerEndDate": "2030-01-15T00:00:00.000Z",
        "bannerBackgroundColor": "#18345d",
        "showDelay": 2,
        "showTo": "logged_out_only",
        "showToNewVisitors": True,
        "showToReturningVisitors": True,
        "showToSustainers": True,
        "showToNonSustainers": True,
        "showToDonor": True,
        "showToNonDonor": False,
        "shouldDeployOnMobile": True,
        "countriesToTarget": None,
        "locale": "en",
        "createdAt": public_api.iso_z(banner.created_at),
        "updatedAt": public_api.iso_z(banner.updated_at),
        "publishedAt": public_api.iso_z(banner.updated_at),
    }
    assert he[0]["documentId"] == row["documentId"]
    assert he[0]["locale"] == "he"
    assert he[0]["buttonURL"] == "/donate"
    assert rows(payload, "en_modals") == []


def test_modal_row_fields_and_countries_per_locale():
    modal = make(
        Message,
        modal_item(
            locales={
                "en": {"header": "", "text": "Body", "country_mode": "include", "countries": ["gb", "us"]},
                "he": {"header": "שלום", "text": "גוף", "country_mode": "exclude", "countries": ["IL"]},
            }
        ),
    )
    payload = build_promotions(NOW)
    en, he = rows(payload, "en_modals")[0], rows(payload, "he_modals")[0]
    assert en["internalModalName"] == "test-modal"
    assert en["modalHeader"] is None
    assert he["modalHeader"] == "שלום"
    assert en["modalStartDate"] == "2030-01-01T00:00:00.000Z"
    assert "bannerBackgroundColor" not in en
    assert en["countriesToTarget"] == {
        "countryMode": "include",
        "countries": [{"name": "United Kingdom", "code": "GB"}, {"name": "United States", "code": "US"}],
    }
    assert he["countriesToTarget"]["countryMode"] == "exclude"
    assert he["countriesToTarget"]["countries"][0]["code"] == "IL"
    assert en["buttonText"] is None and en["buttonURL"] is None
    assert en["documentId"] == he["documentId"] == str(modal.id)


def test_imported_rows_keep_the_strapi_document_id():
    banner = make(Message, banner_item())
    Message.objects.filter(pk=banner.pk).update(strapi_document_id="abc123strapi")
    assert rows(build_promotions(NOW), "en_banners")[0]["documentId"] == "abc123strapi"


def test_sidebar_ad_row_fields():
    ad = make(SidebarAd, sidebar_ad_item(debug=True))
    row = rows(build_promotions(NOW), "en_sidebarAds")[0]
    assert row == {
        "documentId": str(ad.id),
        "internalCampaignId": "campaign-1",
        "title": "Learn",
        "bodyText": "Body",
        "buttonText": None,
        "buttonURL": None,
        "buttonAboveOrBelow": "below",
        "buttonIcon": {"url": "https://storage.googleapis.com/bucket/site-content/icon.svg", "alternativeText": None},
        "startTime": "2030-01-01T00:00:00.000Z",
        "endTime": "2030-01-15T00:00:00.000Z",
        "keywords": "genesis,!talmud",
        "pageType": "book_toc",
        "showTo": "loggedIn",
        "debug": True,
        "sidebarAdBackgroundColor": "#fff",
        "isNewsletterSubscriptionInputForm": True,
        "newsletterMailingLists": [{"newsletterName": "Weekly"}, {"newsletterName": "Academic"}],
        "locale": "en",
        "createdAt": public_api.iso_z(ad.created_at),
        "updatedAt": public_api.iso_z(ad.updated_at),
        "publishedAt": public_api.iso_z(ad.updated_at),
    }
    assert rows(build_promotions(NOW), "he_sidebarAds") == []


def test_sidebar_ad_without_icon_or_position_sends_nulls():
    make(SidebarAd, sidebar_ad_item(button_icon_url="", button_position="", keywords=""))
    row = rows(build_promotions(NOW), "en_sidebarAds")[0]
    assert row["buttonIcon"] is None
    assert row["buttonAboveOrBelow"] is None
    assert row["keywords"] == ""
    assert row["sidebarAdBackgroundColor"] == "#fff"


@pytest.mark.parametrize("page_type", PageType.values)
def test_every_page_type_is_sent_verbatim(page_type):
    make(SidebarAd, sidebar_ad_item(page_type=page_type))
    assert rows(build_promotions(NOW), "en_sidebarAds")[0]["pageType"] == page_type


@pytest.mark.parametrize("show_to", ["both_logged_in_and_logged_out", "logged_in_only", "logged_out_only"])
def test_message_show_to_values_match_the_browser(show_to):
    make(Message, banner_item(show_to=show_to))
    assert rows(build_promotions(NOW), "en_banners")[0]["showTo"] == show_to


@pytest.mark.parametrize("show_to", ["all", "loggedIn", "loggedOut"])
def test_sidebar_show_to_values_match_the_browser(show_to):
    make(SidebarAd, sidebar_ad_item(locales={"en": {"body_text": "b", "show_to": show_to}}))
    assert rows(build_promotions(NOW), "en_sidebarAds")[0]["showTo"] == show_to


def test_text_newlines_are_returned_unchanged():
    text = "Line one  \nLine two\n\n**Bold**"
    make(Message, banner_item(locales={"en": {"text": text}}))
    assert rows(build_promotions(NOW), "en_banners")[0]["bannerText"] == text


# ---------------------------------------------------------------------------
# Promotions filtering and order
# ---------------------------------------------------------------------------


def names(payload, key, field="internalBannerName"):
    return [row[field] for row in rows(payload, key)]


def test_window_overlap_includes_long_campaigns_and_near_future():
    make(Message, banner_item(internal_name="year-long", **window(-200, 165)))
    make(Message, banner_item(internal_name="starts-in-13-days", **window(13, 60)))
    make(Message, banner_item(internal_name="ended-13-days-ago", **window(-60, -13)))
    make(Message, banner_item(internal_name="starts-in-15-days", **window(15, 20)))
    make(Message, banner_item(internal_name="ended-15-days-ago", **window(-20, -15)))
    assert set(names(build_promotions(NOW), "en_banners")) == {"year-long", "starts-in-13-days", "ended-13-days-ago"}


def test_disabled_items_are_hidden():
    make(Message, banner_item(internal_name="off", enabled=False))
    make(Message, modal_item(enabled=False))
    make(SidebarAd, sidebar_ad_item(enabled=False))
    payload = build_promotions(NOW)
    assert all(value == [] for value in payload["data"].values())


def test_stable_order_start_then_created_then_id():
    make(Message, banner_item(internal_name="later", **window(-1, 5)))
    make(Message, banner_item(internal_name="first-created", **window(-3, 5)))
    make(Message, banner_item(internal_name="second-created", **window(-3, 5)))
    order = names(build_promotions(NOW), "en_banners")
    assert order == ["first-created", "second-created", "later"]
    assert names(build_promotions(NOW), "en_banners") == order


def test_hebrew_only_document_appears_only_in_hebrew():
    make(Message, banner_item(internal_name="he-only", locales={"he": {"text": "רק עברית"}}))
    payload = build_promotions(NOW)
    assert names(payload, "en_banners") == []
    assert names(payload, "he_banners") == ["he-only"]


# ---------------------------------------------------------------------------
# One bad row never breaks the others
# ---------------------------------------------------------------------------


def test_invalid_document_is_dropped_with_a_warning_and_sentry_message():
    good = make(Message, banner_item(internal_name="good"))
    bad = make(Message, banner_item(internal_name="bad"))
    Message.objects.filter(pk=bad.pk).update(show_to="everyone")
    with capture_logs() as logs, mock.patch("site_content.public_api.sentry_sdk.capture_message") as sentry:
        payload = build_promotions(NOW)
    assert names(payload, "en_banners") == ["good"]
    assert names(payload, "he_banners") == ["good"]
    assert payload["meta"]["droppedRowCount"] == {"banners": 1, "modals": 0, "sidebarAds": 0}
    dropped = [log for log in logs if log["event"] == "site_content_row_dropped"]
    assert len(dropped) == 1
    assert dropped[0]["object_id"] == str(bad.pk)
    assert "show_to" in dropped[0]["errors"]
    assert sentry.call_count == 1
    assert str(bad.pk) in sentry.call_args.args[0]
    assert good.pk != bad.pk


def test_invalid_locale_row_drops_only_that_locale():
    banner = make(Message, banner_item(internal_name="half"))
    MessageLocale.objects.filter(message=banner, locale="he").update(button_url="javascript:alert(1)")
    with capture_logs() as logs, mock.patch("site_content.public_api.sentry_sdk.capture_message"):
        payload = build_promotions(NOW)
    assert names(payload, "en_banners") == ["half"]
    assert names(payload, "he_banners") == []
    assert payload["meta"]["droppedRowCount"]["banners"] == 1
    assert [log["locale"] for log in logs if log["event"] == "site_content_row_dropped"] == ["he"]


def test_bad_countries_and_page_type_are_isolated():
    make(Message, modal_item(internal_name="fine"))
    broken = make(Message, modal_item(internal_name="broken"))
    MessageLocale.objects.filter(message=broken).update(countries=[{"code": "ZZ"}])
    ad_ok = make(SidebarAd, sidebar_ad_item(internal_campaign_id="ok"))
    ad_bad = make(SidebarAd, sidebar_ad_item(internal_campaign_id="bad"))
    SidebarAd.objects.filter(pk=ad_bad.pk).update(page_type="nowhere")
    with mock.patch("site_content.public_api.sentry_sdk.capture_message"):
        payload = build_promotions(NOW)
    assert names(payload, "en_modals", "internalModalName") == ["fine"]
    assert names(payload, "en_sidebarAds", "internalCampaignId") == ["ok"]
    assert payload["meta"]["droppedRowCount"] == {"banners": 0, "modals": 1, "sidebarAds": 1}
    assert ad_ok.pk


def test_unexpected_exception_in_one_row_is_isolated():
    make(Message, banner_item(internal_name="a"))
    make(Message, banner_item(internal_name="b"))
    real = public_api.banner_row

    def flaky(message, row):
        if message.internal_name == "a":
            raise TypeError("boom")
        return real(message, row)

    with (
        mock.patch.object(public_api, "banner_row", flaky),
        mock.patch("site_content.public_api.sentry_sdk.capture_message") as sentry,
    ):
        payload = build_promotions(NOW)
    assert names(payload, "en_banners") == ["b"]
    assert sentry.call_count == 2
    assert payload["meta"]["droppedRowCount"]["banners"] == 2


def test_promotions_query_count_is_constant():
    for index in range(5):
        make(Message, banner_item(internal_name=f"b{index}"))
        make(SidebarAd, sidebar_ad_item(internal_campaign_id=f"ad{index}"))
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    with CaptureQueriesContext(connection) as queries:
        build_promotions(NOW)
    assert len(queries) == 4


# ---------------------------------------------------------------------------
# Mobile message
# ---------------------------------------------------------------------------


def mobile_modal(**overrides):
    item = modal_item(
        internal_name=overrides.pop("internal_name", "mobile-modal"),
        locales=overrides.pop(
            "locales",
            {
                "en": {
                    "header": "Header",
                    "text": "**Give** now&nbsp;\n\n- one\n- two",
                    "button_text": "Give",
                    "button_url": "https://example.org/web",
                    "mobile_button_url": "https://example.org/app",
                }
            },
        ),
    )
    item.update(overrides)
    return make(Message, item)


def test_mobile_modal_output_keys_and_values():
    mobile_modal()
    message = build_mobile_message("en", NOW)
    assert list(message) == ["title", "text", "name", "buttonLink", "buttonText", "schemaVersion"]
    assert message == {
        "title": "Header",
        "text": ["Give now", "one", "two"],
        "name": "mobile-modal",
        "buttonLink": "https://example.org/app",
        "buttonText": "Give",
        "schemaVersion": 1,
    }


def test_mobile_modal_beats_banner_and_banner_title_is_empty():
    make(Message, banner_item(internal_name="banner", **window(-1, 1)))
    assert build_mobile_message("en", NOW)["name"] == "banner"
    assert build_mobile_message("en", NOW)["title"] == ""
    mobile_modal(**window(-1, 1))
    assert build_mobile_message("en", NOW)["name"] == "mobile-modal"


def test_mobile_button_link_falls_back_to_web_url_then_empty():
    mobile_modal(locales={"en": {"text": "t", "button_url": "https://example.org/web"}})
    assert build_mobile_message("en", NOW)["buttonLink"] == "https://example.org/web"
    Message.objects.all().delete()
    mobile_modal(locales={"en": {"header": "", "text": "t"}})
    message = build_mobile_message("en", NOW)
    assert message["buttonLink"] == "" and message["buttonText"] == "" and message["title"] == ""


def test_mobile_requires_enabled_mobile_flag_and_window():
    mobile_modal(internal_name="off", enabled=False)
    mobile_modal(internal_name="web-only", should_deploy_on_mobile=False)
    mobile_modal(internal_name="future", **window(1, 3))
    mobile_modal(internal_name="past", **window(-3, -1))
    assert build_mobile_message("en", NOW) is None


def test_mobile_bounds_are_inclusive():
    start, end = NOW - timedelta(hours=1), NOW + timedelta(hours=1)
    mobile_modal(start_at=iso(start), end_at=iso(end))
    assert build_mobile_message("en", start)["name"] == "mobile-modal"
    assert build_mobile_message("en", end)["name"] == "mobile-modal"
    assert build_mobile_message("en", end + timedelta(seconds=1)) is None


def test_mobile_locale_has_no_fallback():
    mobile_modal()
    assert build_mobile_message("he", NOW) is None
    mobile_modal(internal_name="hebrew", locales={"he": {"text": "שלום\n\nעולם"}})
    message = build_mobile_message("he", NOW)
    assert message["name"] == "hebrew"
    assert message["text"] == ["שלום", "עולם"]


def test_mobile_order_is_latest_start_then_id():
    older = mobile_modal(internal_name="older", **window(-5, 5))
    newer = mobile_modal(internal_name="newer", **window(-2, 5))
    assert build_mobile_message("en", NOW)["name"] == "newer"
    Message.objects.filter(pk=older.pk).update(start_at=newer.start_at)
    expected = min([older, newer], key=lambda m: str(m.id)).internal_name
    assert build_mobile_message("en", NOW)["name"] == expected


def test_mobile_text_is_always_an_array():
    mobile_modal(locales={"en": {"text": "&nbsp;\n**   **"}})
    assert build_mobile_message("en", NOW)["text"] == []


def test_mobile_skips_invalid_candidate():
    mobile_modal(internal_name="good", **window(-5, 5))
    bad = mobile_modal(internal_name="bad", **window(-1, 5))
    Message.objects.filter(pk=bad.pk).update(show_delay=99)
    with mock.patch("site_content.public_api.sentry_sdk.capture_message"):
        assert build_mobile_message("en", NOW)["name"] == "good"


# ---------------------------------------------------------------------------
# Team, jobs, products
# ---------------------------------------------------------------------------


def test_team_shape_filters_and_order():
    second = make(TeamMember, team_member_item(sort_order=2))
    first = make(
        TeamMember,
        team_member_item(
            sort_order=1, is_board_member=False, image_url="", locales={"en": {"name": "Solo", "title": ""}}
        ),
    )
    make(TeamMember, team_member_item(enabled=False, locales={"en": {"name": "Hidden"}}))
    make(TeamMember, team_member_item(locales={"he": {"name": "רק עברית"}}))
    members = build_team()["data"]["teamMembers"]
    assert [m["documentId"] for m in members] == [str(first.id), str(second.id)]
    assert members[0] == {
        "documentId": str(first.id),
        "teamName": "Solo",
        "teamTitle": None,
        "isTeamBoardMember": False,
        "teamMemberImage": None,
        "localizations": [],
    }
    assert members[1] == {
        "documentId": str(second.id),
        "teamName": "Ada Lovelace",
        "teamTitle": "Chair",
        "isTeamBoardMember": True,
        "teamMemberImage": {"url": "https://example.org/a.jpg"},
        "localizations": [{"locale": "he", "teamName": "עדה", "teamTitle": None}],
    }


def test_team_bad_hebrew_row_keeps_english():
    member = make(TeamMember, team_member_item())
    TeamMemberLocale.objects.filter(team_member=member, locale="he").update(name="")
    with mock.patch("site_content.public_api.sentry_sdk.capture_message"):
        members = build_team()["data"]["teamMembers"]
    assert members[0]["teamName"] == "Ada Lovelace"
    assert members[0]["localizations"] == []


def test_jobs_window_with_open_bounds_and_strapi_department_spelling():
    make(JobPosting, job_posting_item(title="Open ended", start_at=None, end_at=None))
    make(JobPosting, job_posting_item(title="Current", department="Engineering", **window(-1, 1)))
    make(JobPosting, job_posting_item(title="Future", start_at=iso(NOW + timedelta(days=1)), end_at=None))
    make(JobPosting, job_posting_item(title="Expired", start_at=None, end_at=iso(NOW - timedelta(seconds=1))))
    make(JobPosting, job_posting_item(title="Disabled", enabled=False, start_at=None))
    jobs = build_jobs(NOW)["data"]["jobPostings"]
    assert [job["jobDescription"] for job in jobs] == ["Current", "Open ended"]
    assert jobs[1]["jobDepartmentCategory"] == "HR_and_Operations"
    assert set(jobs[0]) == {"documentId", "jobLink", "jobDescription", "jobDepartmentCategory"}
    assert jobs[0]["jobLink"] == "https://example.breezy.hr/p/1"


def test_products_shape_rank_order_and_filters():
    low = make(Product, product_item(rank=1))
    high = make(
        Product,
        product_item(
            rank=0.5,
            locales={
                "en": {"title": "Top", "description": "d", "image_url": "https://example.org/t.png"},
                "he": {"title": "עליון", "description": "ת", "image_url": "https://example.org/t.png", "type": "ניסוי"},
            },
            call_to_actions=[],
        ),
    )
    make(Product, product_item(rank=0, enabled=False))
    make(
        Product,
        product_item(rank=0.1, locales={"he": {"title": "ע", "description": "ת", "image_url": "https://e.org/x.png"}}),
    )
    products = build_products()["data"]["published"]
    assert [p["documentId"] for p in products] == [str(high.id), str(low.id)]
    top, linker = products
    assert top["localizations"] == [{"locale": "he", "title": "עליון", "type": "ניסוי", "description": "ת"}]
    assert top["url"] is None and top["type"] is None
    assert top["call_to_actions"] == []
    assert linker["title"] == "Linker"
    assert linker["rank"] == 1
    assert linker["rectanglion"] == {"url": "https://example.org/r.svg", "alternativeText": None}
    assert linker["locale"] == "en"
    assert linker["localizations"] == []
    ctas = linker["call_to_actions"]
    assert [c["text"] for c in ctas] == ["Try", "Learn"]
    assert ctas[0]["icon"] is None
    assert ctas[1]["icon"] == {"url": "https://example.org/i.svg", "alternativeText": None}
    assert ctas[1]["localizations"] == [{"documentId": ctas[1]["documentId"], "locale": "he", "text": "למדו"}]
    assert ctas[1]["url"] == "/b"


def test_product_bad_cta_locale_is_isolated():
    product = make(Product, product_item())
    ProductCallToActionLocale.objects.filter(call_to_action__product=product, text="Try").update(url="ftp://x")
    with mock.patch("site_content.public_api.sentry_sdk.capture_message"):
        products = build_products()["data"]["published"]
    assert [c["text"] for c in products[0]["call_to_actions"]] == ["Learn"]


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------


def test_health_counts_live_items_per_surface():
    make(Message, banner_item(**window(-1, 1)))
    make(Message, banner_item(internal_name="future", **window(2, 3)))
    mobile_modal(**window(-1, 1))
    make(SidebarAd, sidebar_ad_item(**window(-1, 1)))
    ad = make(SidebarAd, sidebar_ad_item(internal_campaign_id="two", **window(-1, 1)))
    SidebarAdLocale.objects.create(sidebar_ad=ad, locale="he", body_text="x")
    make(JobPosting, job_posting_item(start_at=None))
    make(TeamMember, team_member_item())
    make(TeamMember, team_member_item(locales={"he": {"name": "ע", "title": ""}}))
    make(Product, product_item())
    make(Product, product_item(locales={"he": {"title": "ע", "description": "ת", "image_url": "https://e.org/x.png"}}))
    health = build_health(NOW, 42)
    assert health["status"] == "ok" and health["db"] is True
    assert health["contentVersion"] == 42
    assert health["live"] == {
        "banner": {"en": 1, "he": 1},
        "modal": {"en": 1, "he": 0},
        "sidebarAd": {"en": 2, "he": 1},
        "mobile": {"en": True, "he": True},
    }
    Message.objects.filter(kind="banner").update(should_deploy_on_mobile=False)
    assert build_health(NOW, 42)["live"]["mobile"] == {"en": True, "he": False}
    assert health["published"] == {"teamMembers": 1, "jobPostings": 1, "products": 1}
    assert health["lastChangeAt"] is not None


def test_dropped_counts_are_per_build_and_ignore_other_endpoints():
    bad = make(Message, banner_item(internal_name="bad"))
    Message.objects.filter(pk=bad.pk).update(show_to="everyone")
    member = make(TeamMember, team_member_item())
    TeamMemberLocale.objects.filter(team_member=member, locale="he").update(name="")
    with mock.patch("site_content.public_api.sentry_sdk.capture_message"):
        first = build_promotions(NOW)
        build_team()
        second = build_promotions(NOW)
    assert first["meta"] == second["meta"] == {"droppedRowCount": {"banners": 1, "modals": 0, "sidebarAds": 0}}
