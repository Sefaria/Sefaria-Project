import pytest

from site_content.models import (
    JobPosting,
    Message,
    MessageLocale,
    Product,
    ProductCallToAction,
    SidebarAd,
    TeamMember,
)
from site_content.serializers import (
    COLLECTIONS,
    ItemValidationError,
    apply_item,
    iso_z,
    serialize_item,
    validate_item,
)

from .helpers import (
    banner_item,
    job_posting_item,
    modal_item,
    product_item,
    sidebar_ad_item,
    team_member_item,
)

pytestmark = pytest.mark.django_db

EDITOR = "editor@sefaria.org"


def errors_for(model, data, instance=None):
    with pytest.raises(ItemValidationError) as exc:
        validate_item(model, data, instance=instance)
    return exc.value.errors


def strip_read_only(item):
    item = dict(item)
    for key in ("id", "version", "created_at", "updated_at", "updated_by", "strapi_document_id"):
        item.pop(key)
    return item


@pytest.mark.parametrize(
    ("model", "builder"),
    [
        (Message, banner_item),
        (Message, modal_item),
        (SidebarAd, sidebar_ad_item),
        (TeamMember, team_member_item),
        (JobPosting, job_posting_item),
        (Product, product_item),
    ],
)
def test_round_trip_is_stable(model, builder):
    instance = apply_item(model, builder(), updated_by=EDITOR)
    first = serialize_item(model.objects.get(pk=instance.pk))
    assert first["updated_by"] == EDITOR
    assert first["version"] == 1
    assert first["id"] == str(instance.pk)
    again = apply_item(model, first, instance=model.objects.get(pk=instance.pk), updated_by=EDITOR)
    second = serialize_item(model.objects.get(pk=again.pk))
    assert second["version"] == 2
    assert strip_read_only(second) == strip_read_only(first)


def test_banner_item_shape():
    item = serialize_item(apply_item(Message, banner_item()))
    assert item["kind"] == "banner"
    assert item["start_at"] == "2030-01-01T00:00:00.000Z"
    assert item["show_to"] == "both_logged_in_and_logged_out"
    assert item["show_to_donor"] is False
    assert list(item["locales"]) == ["en", "he"]
    assert item["locales"]["en"] == {
        "header": "",
        "text": "**Give** today\n\nThanks",
        "button_text": "Donate",
        "button_url": "https://example.org/give",
        "mobile_button_url": "",
        "country_mode": "all",
        "countries": [],
    }


def test_rich_text_newlines_are_kept_byte_for_byte():
    text = "line one  \nline two\r\n\n\n**bold**&nbsp;"
    item = banner_item(locales={"en": {"text": text}})
    stored = apply_item(Message, item)
    assert MessageLocale.objects.get(message=stored).text == text


def test_countries_are_normalized():
    item = serialize_item(apply_item(Message, modal_item()))
    assert item["locales"]["en"]["countries"] == [
        {"code": "GB", "name": "United Kingdom"},
        {"code": "US", "name": "United States"},
    ]


def test_new_modal_locale_gets_default_header_and_banner_does_not():
    item = modal_item(locales={"en": {"text": "x"}, "he": {"text": "y", "header": ""}})
    data = serialize_item(apply_item(Message, item))
    assert data["locales"]["en"]["header"] == "Support Sefaria"
    assert data["locales"]["he"]["header"] == ""
    banner = serialize_item(apply_item(Message, banner_item()))
    assert banner["locales"]["en"]["header"] == ""


def test_errors_are_keyed_by_path():
    item = banner_item(
        internal_name="",
        show_delay=11,
        end_at="2029-01-01T00:00:00Z",
        background_color="blue",
        locales={
            "he": {
                "text": "",
                "button_url": "javascript:alert(1)",
                "countries": [{"code": "XX"}],
                "country_mode": "include",
            }
        },
    )
    errors = errors_for(Message, item)
    assert set(errors) >= {
        "internal_name",
        "show_delay",
        "end_at",
        "background_color",
        "locales.he.text",
        "locales.he.button_url",
        "locales.he.countries",
    }
    assert all(isinstance(messages, list) and messages for messages in errors.values())


def test_type_errors():
    errors = errors_for(
        Message,
        banner_item(
            enabled="yes",
            show_delay="2",
            start_at="tomorrow",
            end_at="2030-01-15T00:00:00",
            internal_name=5,
            should_deploy_on_mobile=None,
        ),
    )
    assert errors["enabled"] == ["Must be true or false."]
    assert errors["show_delay"] == ["Must be an integer."]
    assert errors["start_at"] == ["Enter an ISO-8601 date and time."]
    assert errors["end_at"] == ["Include a timezone offset or Z."]
    assert errors["internal_name"] == ["Must be a string."]
    assert errors["should_deploy_on_mobile"] == ["Must be true or false."]
    assert errors_for(Message, banner_item(show_delay=True))["show_delay"] == ["Must be an integer."]
    assert errors_for(Product, product_item(rank=float("nan")))["rank"] == ["Must be a number."]


def test_required_fields_and_locales():
    errors = errors_for(Message, {"locales": {}})
    assert {"kind", "internal_name", "start_at", "end_at", "locales"} <= set(errors)
    assert errors_for(Message, banner_item(locales=None))["locales"] == ["At least one locale is required."]
    assert errors_for(Product, product_item(rank=None))["rank"] == ["Must be a number."]
    errors = errors_for(Product, {"locales": {"en": {"title": "t"}}})
    assert errors["rank"] == ["This field is required."]
    assert {"locales.en.description", "locales.en.image_url"} <= set(errors)


def test_unknown_fields_and_locales_are_rejected():
    item = banner_item(colour="#fff")
    item["locales"]["fr"] = {"text": "x"}
    item["locales"]["en"]["subtitle"] = "x"
    errors = errors_for(Message, item)
    assert errors["colour"] == ["Unknown field."]
    assert errors["locales.fr"] == ["Unknown locale."]
    assert errors["locales.en.subtitle"] == ["Unknown field."]
    assert errors_for(Message, ["not", "an", "object"]) == {"non_field_errors": ["Expected a JSON object."]}


def test_read_only_fields_are_ignored():
    item = banner_item(
        id="00000000-0000-0000-0000-000000000000",
        version=99,
        strapi_document_id="x",
        updated_by="spoof@example.org",
        created_at="2000-01-01T00:00:00Z",
    )
    stored = apply_item(Message, item, updated_by=EDITOR)
    assert str(stored.id) != "00000000-0000-0000-0000-000000000000"
    assert stored.version == 1
    assert stored.strapi_document_id is None
    assert stored.updated_by == EDITOR


def test_put_removes_absent_locale_and_resets_absent_optional_fields():
    stored = apply_item(Message, banner_item())
    item = serialize_item(stored)
    del item["locales"]["he"]
    del item["background_color"]
    apply_item(Message, item, instance=Message.objects.get(pk=stored.pk))
    reloaded = Message.objects.get(pk=stored.pk)
    assert list(reloaded.locales.values_list("locale", flat=True)) == ["en"]
    assert reloaded.background_color == ""


def test_put_keeps_locale_row_identity():
    stored = apply_item(Message, banner_item())
    en_pk = stored.locales.get(locale="en").pk
    item = serialize_item(stored)
    item["locales"]["en"]["text"] = "changed"
    apply_item(Message, item, instance=Message.objects.get(pk=stored.pk))
    row = MessageLocale.objects.get(message=stored, locale="en")
    assert (row.pk, row.text) == (en_pk, "changed")


def test_failed_validation_writes_nothing():
    stored = apply_item(Message, banner_item())
    item = serialize_item(stored)
    item["internal_name"] = "renamed"
    item["locales"]["he"]["text"] = ""
    with pytest.raises(ItemValidationError):
        apply_item(Message, item, instance=Message.objects.get(pk=stored.pk))
    reloaded = Message.objects.get(pk=stored.pk)
    assert (reloaded.internal_name, reloaded.version) == ("test-banner", 1)
    assert reloaded.locales.get(locale="he").text == "תרמו היום"


def test_kind_change_rechecks_locales():
    stored = apply_item(Message, modal_item())
    item = serialize_item(stored)
    item["kind"] = "banner"
    errors = errors_for(Message, item, instance=Message.objects.get(pk=stored.pk))
    assert errors == {"locales.en.header": ["Banners have no header."]}


def test_product_call_to_actions_are_replaced_wholesale():
    stored = apply_item(Product, product_item())
    item = serialize_item(stored)
    assert [cta["sort_order"] for cta in item["call_to_actions"]] == [0, 1]
    assert item["call_to_actions"][1]["locales"]["he"] == {"url": "/b", "text": "למדו"}
    kept_id = item["call_to_actions"][1]["id"]
    item["call_to_actions"] = [
        {**item["call_to_actions"][1], "sort_order": 5},
        {"sort_order": 6, "icon_url": "", "locales": {"he": {"url": "/c", "text": "חדש"}}},
    ]
    apply_item(Product, item, instance=Product.objects.get(pk=stored.pk))
    ctas = list(ProductCallToAction.objects.filter(product=stored))
    assert [str(c.id) for c in ctas][0] == kept_id
    assert [c.sort_order for c in ctas] == [5, 6]
    assert ProductCallToAction.objects.count() == 2


def test_call_to_action_errors_are_keyed_by_index():
    item = product_item()
    item["call_to_actions"][1]["locales"]["en"]["url"] = "javascript:x"
    item["call_to_actions"][0]["icon_url"] = "ftp://x"
    item["call_to_actions"].append({"id": "6f0b5c1e-0000-0000-0000-000000000000", "locales": {"en": {}}})
    errors = errors_for(Product, item)
    assert "call_to_actions.1.locales.en.url" in errors
    assert "call_to_actions.0.icon_url" in errors
    assert errors["call_to_actions.2.id"] == ["Unknown call to action for this product."]


def test_call_to_action_from_another_product_is_rejected():
    other = apply_item(Product, product_item())
    foreign_id = str(other.call_to_actions.first().id)
    mine = apply_item(Product, product_item(call_to_actions=[]))
    item = serialize_item(mine)
    item["call_to_actions"] = [
        {"id": foreign_id, "sort_order": 0, "icon_url": "", "locales": {"en": {"url": "/x", "text": "x"}}}
    ]
    errors = errors_for(Product, item, instance=Product.objects.get(pk=mine.pk))
    assert errors == {"call_to_actions.0.id": ["Unknown call to action for this product."]}


def test_job_posting_nullable_dates_and_department():
    stored = apply_item(JobPosting, job_posting_item())
    item = serialize_item(stored)
    assert item["end_at"] is None
    assert item["department"] == "HR and Operations"
    assert "locales" not in item
    assert errors_for(JobPosting, job_posting_item(department="HR_and_Operations"))["department"]
    assert errors_for(JobPosting, job_posting_item(locales={"en": {}}))["locales"] == ["Unknown field."]


def test_sidebar_ad_lists_and_enums():
    item = serialize_item(apply_item(SidebarAd, sidebar_ad_item()))
    assert item["newsletter_lists"] == ["Weekly", "Academic"]
    assert item["locales"]["en"]["show_to"] == "loggedIn"
    errors = errors_for(
        SidebarAd,
        sidebar_ad_item(
            page_type="nope", newsletter_lists="Weekly", locales={"en": {"body_text": "b", "show_to": "all_users"}}
        ),
    )
    assert {"page_type", "newsletter_lists", "locales.en.show_to"} <= set(errors)


def test_iso_z_and_collections():
    from datetime import datetime, timedelta, timezone

    aware = datetime(2030, 1, 1, 2, 0, 0, 123456, tzinfo=timezone(timedelta(hours=2)))
    assert iso_z(aware) == "2030-01-01T00:00:00.123Z"
    assert iso_z(None) is None
    assert set(COLLECTIONS) == {"messages", "sidebar-ads", "team-members", "job-postings", "products"}


def test_a_new_message_cannot_take_another_ones_name():
    apply_item(Message, modal_item(internal_name="Year-end modal 7"), updated_by=EDITOR)
    errors = errors_for(Message, modal_item(internal_name=" year-end MODAL 7"))
    assert errors["internal_name"] == ["Another message of this kind already has this name."]
    # A banner has its own dismissal keys, so it may share a modal's name.
    validate_item(Message, banner_item(internal_name="Year-end modal 7"))


def test_a_rename_cannot_take_another_ones_name_but_an_unchanged_name_saves():
    first = apply_item(Message, modal_item(internal_name="Winter 1"), updated_by=EDITOR)
    second = apply_item(Message, modal_item(internal_name="Winter 2"), updated_by=EDITOR)
    errors = errors_for(Message, modal_item(internal_name="Winter 1"), instance=second)
    assert "internal_name" in errors
    # A pair that already shares a name (as imported from Strapi) can still be edited.
    Message.objects.filter(pk=second.pk).update(internal_name="Winter 1")
    second.refresh_from_db()
    validate_item(Message, modal_item(internal_name="Winter 1", show_delay=3), instance=second)
    assert first.internal_name == "Winter 1"
