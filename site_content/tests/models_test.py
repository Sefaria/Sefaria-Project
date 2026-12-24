from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone

from site_content.models import (
    ContentChange,
    JobPosting,
    Message,
    MessageLocale,
    Product,
    ProductCallToAction,
    ProductCallToActionLocale,
    SidebarAd,
    SidebarAdLocale,
)

pytestmark = pytest.mark.django_db

NOW = timezone.now()


def make_message(**kwargs):
    defaults = {"kind": "banner", "internal_name": "n", "start_at": NOW, "end_at": NOW + timedelta(days=1)}
    defaults.update(kwargs)
    return Message(**defaults)


def errors_of(instance, exclude=None):
    with pytest.raises(ValidationError) as exc:
        instance.full_clean(exclude=exclude)
    return exc.value.message_dict


def test_message_defaults_match_strapi():
    message = make_message()
    message.full_clean()
    assert message.show_delay == 1
    assert message.show_to == "both_logged_in_and_logged_out"
    assert message.should_deploy_on_mobile is True
    assert (message.show_to_new_visitors, message.show_to_returning_visitors) == (True, True)
    assert (message.show_to_sustainers, message.show_to_non_sustainers) == (True, True)
    assert (message.show_to_donor, message.show_to_non_donor) == (False, False)
    assert message.enabled is False


def test_message_end_must_be_after_start():
    assert "end_at" in errors_of(make_message(end_at=NOW))
    assert "end_at" in errors_of(make_message(end_at=NOW - timedelta(seconds=1)))


@pytest.mark.parametrize(("delay", "ok"), [(0, True), (10, True), (11, False)])
def test_message_show_delay_range(delay, ok):
    message = make_message(show_delay=delay)
    if ok:
        message.full_clean()
    else:
        assert "show_delay" in errors_of(message)


def test_message_enums_are_enforced():
    assert "kind" in errors_of(make_message(kind="sidebar"))
    assert "show_to" in errors_of(make_message(show_to="both logged-in and logged-out"))


def test_message_background_color_is_hex_and_banner_only():
    assert "background_color" in errors_of(make_message(background_color="red"))
    make_message(background_color="#abc").full_clean()
    assert "background_color" in errors_of(make_message(kind="modal", background_color="#abc"))


def test_message_internal_name_required():
    assert "internal_name" in errors_of(make_message(internal_name=""))


def test_message_locale_validation():
    message = make_message()
    message.save()
    row = MessageLocale(message=message, locale="fr", text="", button_url="javascript:alert(1)")
    errors = errors_of(row)
    assert {"locale", "text", "button_url"} <= set(errors)


def test_message_locale_country_mode_and_countries_must_agree():
    message = make_message()
    message.save()
    include_without = MessageLocale(message=message, locale="en", text="t", country_mode="include")
    assert "countries" in errors_of(include_without)
    all_with = MessageLocale(message=message, locale="en", text="t", countries=[{"code": "GB", "name": "UK"}])
    assert "countries" in errors_of(all_with)
    bad_code = MessageLocale(
        message=message, locale="en", text="t", country_mode="exclude", countries=[{"code": "ZZ", "name": "?"}]
    )
    assert "countries" in errors_of(bad_code)
    MessageLocale(
        message=message,
        locale="en",
        text="t",
        country_mode="exclude",
        countries=[{"code": "GB", "name": "United Kingdom"}],
    ).full_clean()


def test_banner_locale_has_no_header_but_modal_does():
    banner = make_message()
    banner.save()
    assert "header" in errors_of(MessageLocale(message=banner, locale="en", text="t", header="Hi"))
    modal = make_message(kind="modal")
    modal.save()
    MessageLocale(message=modal, locale="en", text="t", header="Hi").full_clean()


def test_locale_unique_per_message():
    message = make_message()
    message.save()
    MessageLocale.objects.create(message=message, locale="en", text="t")
    assert "__all__" in errors_of(MessageLocale(message=message, locale="en", text="t"))


def test_version_increments_on_every_save():
    message = make_message()
    message.save()
    assert message.version == 1
    message.save()
    message.save()
    message.refresh_from_db()
    assert message.version == 3


def test_document_id_prefers_strapi_id():
    message = make_message()
    assert message.document_id == str(message.id)
    message.strapi_document_id = "abc123"
    assert message.document_id == "abc123"


def test_sidebar_ad_validation():
    ad = SidebarAd(internal_campaign_id="c", start_at=NOW, end_at=NOW + timedelta(hours=1))
    ad.full_clean()
    assert ad.page_type == "all_pages"
    ad.page_type = "everywhere"
    ad.button_position = "left"
    ad.newsletter_lists = ["ok", ""]
    ad.button_icon_url = "javascript:x"
    assert {"page_type", "button_position", "newsletter_lists", "button_icon_url"} <= set(errors_of(ad))
    ad = SidebarAd(internal_campaign_id="c", start_at=NOW, end_at=NOW)
    assert "end_at" in errors_of(ad)
    ad = SidebarAd(internal_campaign_id="c", start_at=NOW, end_at=NOW + timedelta(hours=1))
    ad.save()
    row = SidebarAdLocale(sidebar_ad=ad, locale="en", body_text="b", show_to="everyone", background_color="#12")
    assert {"show_to", "background_color"} <= set(errors_of(row))


def test_job_posting_validation():
    job = JobPosting(title="t", link="https://example.org/j")
    job.full_clean()
    assert job.department == "Engineering"
    job.department = "HR_and_Operations"
    assert "department" in errors_of(job)
    job = JobPosting(title="t", link="", start_at=NOW, end_at=NOW - timedelta(days=1))
    assert {"link", "end_at"} <= set(errors_of(job))


def test_product_and_call_to_action_validation():
    assert "rank" in errors_of(Product())
    product = Product(rank=1)
    product.save()
    cta = ProductCallToAction(product=product, icon_url="javascript:x")
    assert "icon_url" in errors_of(cta)
    cta = ProductCallToAction.objects.create(product=product)
    assert {"url", "text"} <= set(errors_of(ProductCallToActionLocale(call_to_action=cta, locale="en")))


def test_content_change_is_append_only():
    product = Product.objects.create(rank=1)
    change = ContentChange.record(actor="a@sefaria.org", action="create", instance=product, after={"rank": 1})
    assert change.model == "product"
    assert change.object_id == str(product.pk)
    change.actor = "someone-else"
    with pytest.raises(ValueError, match="append-only"):
        change.save()
    with pytest.raises(ValueError, match="append-only"):
        change.delete()
    assert ContentChange.objects.get().actor == "a@sefaria.org"
