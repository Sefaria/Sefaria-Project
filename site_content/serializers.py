"""Conversion between content models and the admin item JSON used by the hub.

An item is a flat dict of the model's fields in snake_case plus `id`, `version`, `created_at`,
`updated_at`, `updated_by` and `strapi_document_id` (all read-only), and, for localized types,
`locales: {"en": {...}, "he": {...}}` where a missing key means no row in that locale.
Products also carry `call_to_actions: [{id?, sort_order, icon_url, locales}]`.

`validate_item` checks an incoming item without writing anything and raises
`ItemValidationError` with errors keyed by path (`internal_name`, `locales.he.text`,
`call_to_actions.0.locales.en.url`). `save_item` writes a validated item in one transaction.
"""

import math
from dataclasses import dataclass, field
from datetime import UTC

from django.core.exceptions import NON_FIELD_ERRORS, ValidationError
from django.db import models as dj_models
from django.db import transaction
from django.utils.dateparse import parse_datetime

from .choices import LOCALES, MessageKind
from .countries import COUNTRIES
from .models import (
    DEFAULT_MODAL_HEADER,
    JobPosting,
    Message,
    MessageLocale,
    Product,
    ProductCallToAction,
    ProductCallToActionLocale,
    ProductLocale,
    SidebarAd,
    SidebarAdLocale,
    TeamMember,
    TeamMemberLocale,
)

READ_ONLY_FIELDS = ("id", "version", "created_at", "updated_at", "updated_by", "strapi_document_id")
NON_FIELD_KEY = "non_field_errors"
_MISSING = object()


class ItemValidationError(Exception):
    def __init__(self, errors):
        super().__init__(errors)
        self.errors = errors


@dataclass(frozen=True)
class ItemSpec:
    model: type
    fields: tuple
    locale_model: type = None
    locale_parent_field: str = None
    locale_fields: tuple = ()


SPECS = {
    Message: ItemSpec(
        model=Message,
        fields=(
            "kind",
            "internal_name",
            "start_at",
            "end_at",
            "show_delay",
            "background_color",
            "should_deploy_on_mobile",
            "show_to",
            "show_to_new_visitors",
            "show_to_returning_visitors",
            "show_to_sustainers",
            "show_to_non_sustainers",
            "show_to_donor",
            "show_to_non_donor",
        ),
        locale_model=MessageLocale,
        locale_parent_field="message",
        locale_fields=(
            "header",
            "text",
            "button_text",
            "button_url",
            "mobile_button_url",
            "country_mode",
            "countries",
        ),
    ),
    SidebarAd: ItemSpec(
        model=SidebarAd,
        fields=(
            "internal_campaign_id",
            "start_at",
            "end_at",
            "button_icon_url",
            "button_position",
            "keywords",
            "page_type",
            "debug",
            "is_newsletter_form",
            "newsletter_lists",
        ),
        locale_model=SidebarAdLocale,
        locale_parent_field="sidebar_ad",
        locale_fields=("title", "body_text", "button_text", "button_url", "show_to", "background_color"),
    ),
    TeamMember: ItemSpec(
        model=TeamMember,
        fields=("image_url", "is_board_member", "sort_order"),
        locale_model=TeamMemberLocale,
        locale_parent_field="team_member",
        locale_fields=("name", "title"),
    ),
    JobPosting: ItemSpec(
        model=JobPosting,
        fields=("title", "link", "department", "start_at", "end_at"),
    ),
    Product: ItemSpec(
        model=Product,
        fields=("rank",),
        locale_model=ProductLocale,
        locale_parent_field="product",
        locale_fields=("title", "url", "type", "description", "image_url"),
    ),
}

CTA_FIELDS = ("sort_order", "icon_url")
CTA_LOCALE_FIELDS = ("url", "text")

COLLECTIONS = {
    "messages": Message,
    "sidebar-ads": SidebarAd,
    "team-members": TeamMember,
    "job-postings": JobPosting,
    "products": Product,
}


def iso_z(value):
    """Format an aware datetime as ISO-8601 UTC with milliseconds and a Z suffix, like Strapi."""
    if value is None:
        return None
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def normalize_countries(value):
    """Uppercase codes and fill names from the ISO list. Accepts {"code": ...} objects or bare codes."""
    if not isinstance(value, list):
        return value
    normalized = []
    for entry in value:
        code = entry if isinstance(entry, str) else entry.get("code") if isinstance(entry, dict) else None
        if not isinstance(code, str):
            normalized.append(entry)
            continue
        code = code.strip().upper()
        name = COUNTRIES.get(code)
        if name is None:
            name = entry.get("name", "") if isinstance(entry, dict) else ""
        normalized.append({"code": code, "name": name})
    return normalized


# ---------------------------------------------------------------------------
# model -> JSON
# ---------------------------------------------------------------------------


def _out(instance, name):
    value = getattr(instance, name)
    if isinstance(instance._meta.get_field(name), dj_models.DateTimeField):
        return iso_z(value)
    if isinstance(value, list):
        return [dict(v) if isinstance(v, dict) else v for v in value]
    return value


def _sorted_locales(rows):
    return sorted(rows, key=lambda row: LOCALES.index(row.locale) if row.locale in LOCALES else len(LOCALES))


def _locales_out(rows, names):
    return {row.locale: {name: _out(row, name) for name in names} for row in _sorted_locales(rows)}


def serialize_item(instance):
    spec = SPECS[type(instance)]
    item = {
        "id": str(instance.id),
        "strapi_document_id": instance.strapi_document_id,
        "enabled": instance.enabled,
    }
    for name in spec.fields:
        item[name] = _out(instance, name)
    item["version"] = instance.version
    item["created_at"] = iso_z(instance.created_at)
    item["updated_at"] = iso_z(instance.updated_at)
    item["updated_by"] = instance.updated_by
    if spec.locale_model is not None:
        item["locales"] = _locales_out(instance.locales.all(), spec.locale_fields)
    if isinstance(instance, Product):
        item["call_to_actions"] = [
            {
                "id": str(cta.id),
                "sort_order": cta.sort_order,
                "icon_url": cta.icon_url,
                "locales": _locales_out(cta.locales.all(), CTA_LOCALE_FIELDS),
            }
            for cta in instance.call_to_actions.all()
        ]
    return item


# ---------------------------------------------------------------------------
# JSON -> model
# ---------------------------------------------------------------------------


@dataclass
class ValidatedLocales:
    rows: dict = field(default_factory=dict)
    removed: list = field(default_factory=list)


@dataclass
class ValidatedCallToAction:
    instance: ProductCallToAction
    locales: ValidatedLocales


@dataclass
class ValidatedItem:
    instance: object
    locales: ValidatedLocales = None
    call_to_actions: list = None
    removed_call_to_actions: list = None


def _add_error(errors, key, message):
    errors.setdefault(key, []).append(message)


def _join(prefix, name):
    return f"{prefix}{name}" if prefix else name


def _coerce(model_field, value):
    """Return the Python value for one JSON value, or raise ValidationError with a message."""
    if isinstance(model_field, dj_models.BooleanField):
        if not isinstance(value, bool):
            raise ValidationError("Must be true or false.")
        return value
    if isinstance(model_field, dj_models.IntegerField):
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValidationError("Must be an integer.")
        return value
    if isinstance(model_field, dj_models.FloatField):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValidationError("Must be a number.")
        return float(value)
    if isinstance(model_field, dj_models.DateTimeField):
        if value is None:
            if model_field.null:
                return None
            raise ValidationError("This field is required.")
        parsed = parse_datetime(value) if isinstance(value, str) else None
        if parsed is None:
            raise ValidationError("Enter an ISO-8601 date and time.")
        if parsed.tzinfo is None:
            raise ValidationError("Include a timezone offset or Z.")
        return parsed
    if isinstance(model_field, dj_models.JSONField):
        if value is None:
            return []
        return value
    if isinstance(model_field, (dj_models.CharField, dj_models.TextField)):
        if value is None:
            if model_field.blank:
                return ""
            raise ValidationError("This field is required.")
        if not isinstance(value, str):
            raise ValidationError("Must be a string.")
        return value
    raise ValidationError("Unsupported field.")


def _missing_value(model_field):
    if model_field.has_default():
        return model_field.get_default()
    if model_field.null:
        return None
    if model_field.blank and isinstance(model_field, (dj_models.CharField, dj_models.TextField)):
        return ""
    raise ValidationError("This field is required.")


def _assign_fields(instance, data, names, errors, prefix, defaults=None):
    """Set each named field from `data`; return the names that failed so full_clean skips them."""
    failed = []
    for name in names:
        model_field = instance._meta.get_field(name)
        value = data.get(name, _MISSING)
        try:
            if value is _MISSING:
                if defaults and name in defaults:
                    value = defaults[name]
                else:
                    value = _missing_value(model_field)
            else:
                value = _coerce(model_field, value)
            if name == "countries":
                value = normalize_countries(value)
        except ValidationError as exc:
            for message in exc.messages:
                _add_error(errors, _join(prefix, name), message)
            failed.append(name)
            continue
        setattr(instance, name, value)
    return failed


def _run_full_clean(instance, exclude, errors, prefix):
    try:
        instance.full_clean(exclude=exclude)
    except ValidationError as exc:
        for name, messages in exc.message_dict.items():
            if name == NON_FIELD_ERRORS:
                key = prefix.rstrip(".") if prefix else NON_FIELD_KEY
            else:
                key = _join(prefix, name)
            for message in messages:
                _add_error(errors, key, message)


def _check_keys(data, allowed, errors, prefix):
    for key in data:
        if key not in allowed:
            _add_error(errors, _join(prefix, key), "Unknown field.")


def _validate_locales(parent, parent_field, locale_model, names, data, existing, errors, prefix, new_defaults=None):
    result = ValidatedLocales()
    locales_key = _join(prefix, "locales")
    if data is _MISSING or data is None:
        _add_error(errors, locales_key, "At least one locale is required.")
        return result
    if not isinstance(data, dict):
        _add_error(errors, locales_key, "Must be an object keyed by locale.")
        return result
    if not data:
        _add_error(errors, locales_key, "At least one locale is required.")
    for code, locale_data in data.items():
        locale_prefix = f"{locales_key}.{code}."
        if code not in LOCALES:
            _add_error(errors, f"{locales_key}.{code}", "Unknown locale.")
            continue
        if not isinstance(locale_data, dict):
            _add_error(errors, f"{locales_key}.{code}", "Must be an object.")
            continue
        _check_keys(locale_data, set(names), errors, locale_prefix)
        row = existing.get(code)
        is_new = row is None
        if is_new:
            row = locale_model(locale=code)
        setattr(row, parent_field, parent)
        failed = _assign_fields(row, locale_data, names, errors, locale_prefix, new_defaults if is_new else None)
        _run_full_clean(row, [parent_field, "locale", *failed], errors, locale_prefix)
        result.rows[code] = row
    result.removed = [row for code, row in existing.items() if code not in result.rows]
    return result


def _existing_locales(instance):
    if instance is None or instance._state.adding:
        return {}
    return {row.locale: row for row in instance.locales.all()}


def _validate_call_to_actions(product, data, errors):
    existing = {} if product._state.adding else {str(cta.id): cta for cta in product.call_to_actions.all()}
    validated = []
    if data is _MISSING or data is None:
        data = []
    if not isinstance(data, list):
        _add_error(errors, "call_to_actions", "Must be a list.")
        return [], []
    seen = set()
    for index, cta_data in enumerate(data):
        prefix = f"call_to_actions.{index}."
        if not isinstance(cta_data, dict):
            _add_error(errors, f"call_to_actions.{index}", "Must be an object.")
            continue
        _check_keys(cta_data, {"id", *CTA_FIELDS, "locales"}, errors, prefix)
        cta_id = cta_data.get("id")
        if cta_id is not None:
            cta = existing.get(str(cta_id))
            if cta is None or str(cta_id) in seen:
                _add_error(errors, f"{prefix}id", "Unknown call to action for this product.")
                continue
            seen.add(str(cta_id))
        else:
            cta = ProductCallToAction()
        cta.product = product
        failed = _assign_fields(cta, cta_data, CTA_FIELDS, errors, prefix)
        _run_full_clean(cta, ["product", "strapi_document_id", *failed], errors, prefix)
        locales = _validate_locales(
            cta,
            "call_to_action",
            ProductCallToActionLocale,
            CTA_LOCALE_FIELDS,
            cta_data.get("locales", _MISSING),
            _existing_locales(cta),
            errors,
            prefix,
        )
        validated.append(ValidatedCallToAction(cta, locales))
    removed = [cta for key, cta in existing.items() if key not in seen]
    return validated, removed


def _name_key(name):
    return (name or "").strip().casefold()


def _check_unique_name(message, original_name, errors):
    """Refuse a new or changed internal name another message of the same kind already has.

    The name is the visitor's dismissal key (`modal_<name>`, `banner_<name>`), so two messages
    sharing one would share dismissals. An unchanged name is left alone, so a pair that arrived
    from Strapi together can still be edited.
    """
    key = _name_key(message.internal_name)
    if original_name is not None and _name_key(original_name) == key:
        return
    others = Message.objects.filter(kind=message.kind).exclude(pk=message.pk).values_list("internal_name", flat=True)
    if any(_name_key(name) == key for name in others):
        _add_error(errors, "internal_name", "Another message of this kind already has this name.")


def validate_item(model, data, instance=None):
    """Validate an admin item for `model` and return a `ValidatedItem` without writing anything.

    With `instance`, its fields are overwritten in memory (PUT semantics: a missing optional key
    takes the field's default). Read-only keys are accepted and ignored.
    """
    spec = SPECS[model]
    errors = {}
    if not isinstance(data, dict):
        raise ItemValidationError({NON_FIELD_KEY: ["Expected a JSON object."]})
    allowed = {"enabled", *spec.fields, *READ_ONLY_FIELDS}
    if spec.locale_model is not None:
        allowed.add("locales")
    if model is Product:
        allowed.add("call_to_actions")
    _check_keys(data, allowed, errors, "")

    parent = instance if instance is not None else model()
    original_name = instance.internal_name if model is Message and instance is not None else None
    failed = _assign_fields(parent, data, ("enabled", *spec.fields), errors, "")
    _run_full_clean(parent, ["strapi_document_id", "updated_by", *failed], errors, "")
    if model is Message and "internal_name" not in failed and "internal_name" not in errors:
        _check_unique_name(parent, original_name, errors)

    validated = ValidatedItem(instance=parent)
    if spec.locale_model is not None:
        new_defaults = None
        if model is Message and parent.kind == MessageKind.MODAL:
            new_defaults = {"header": DEFAULT_MODAL_HEADER}
        validated.locales = _validate_locales(
            parent,
            spec.locale_parent_field,
            spec.locale_model,
            spec.locale_fields,
            data.get("locales", _MISSING),
            _existing_locales(instance),
            errors,
            "",
            new_defaults,
        )
    if model is Product:
        validated.call_to_actions, validated.removed_call_to_actions = _validate_call_to_actions(
            parent, data.get("call_to_actions", _MISSING), errors
        )
    if errors:
        raise ItemValidationError(errors)
    return validated


def _save_locales(parent, parent_field, locales):
    for row in locales.removed:
        row.delete()
    for row in locales.rows.values():
        setattr(row, parent_field, parent)
        row.save()


def save_item(validated, updated_by=""):
    """Write a validated item, its locale rows and call to actions in one transaction."""
    parent = validated.instance
    spec = SPECS[type(parent)]
    with transaction.atomic():
        parent.updated_by = updated_by or ""
        parent.save()
        if validated.locales is not None:
            _save_locales(parent, spec.locale_parent_field, validated.locales)
        if validated.call_to_actions is not None:
            for cta in validated.removed_call_to_actions:
                cta.delete()
            for cta in validated.call_to_actions:
                cta.instance.product = parent
                cta.instance.save()
                _save_locales(cta.instance, "call_to_action", cta.locales)
    return parent


def apply_item(model, data, instance=None, updated_by=""):
    """Validate and save in one call. Raises ItemValidationError on bad input."""
    return save_item(validate_item(model, data, instance=instance), updated_by=updated_by)
