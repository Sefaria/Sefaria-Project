"""Admin write API for the Sefaria hub, under /api/admin/site-content/.

Every endpoint requires the hub token (`auth.hub_token_required`). Writes lock the row, check
the client's `version`, and record the audit row, the change log line and the cache bump in the
same transaction as the content change.
"""

import json
import os
import tempfile
import uuid
from io import BytesIO

import structlog
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models as dj_models
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from PIL import Image, ImageOps, ImageSequence, UnidentifiedImageError

from .auth import hub_token_required
from .cache import bump_content_version_on_commit
from .choices import ChangeAction, Locale, MessageKind
from .countries import COUNTRIES
from .models import (
    ContentChange,
    JobPosting,
    Message,
    MessageLocale,
    Product,
    ProductCallToAction,
    ProductCallToActionLocale,
    SidebarAd,
    SidebarAdLocale,
    TeamMember,
)
from .serializers import (
    COLLECTIONS,
    CTA_FIELDS,
    CTA_LOCALE_FIELDS,
    NON_FIELD_KEY,
    SPECS,
    ItemValidationError,
    apply_item,
    serialize_item,
)

logger = structlog.get_logger(__name__)

JSON_MAX_BYTES = 1024 * 1024
IMAGE_MAX_BYTES = 5 * 1024 * 1024
MULTIPART_OVERHEAD_BYTES = 64 * 1024
IMAGE_MAX_PIXELS = 40_000_000
IMAGE_MAX_TOTAL_PIXELS = 100_000_000
IMAGE_PREFIX = "site-content/"
IMAGE_FORMATS = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp", "GIF": "gif"}

LIST_ORDER = {
    Message: ("-start_at", "-created_at", "id"),
    SidebarAd: ("-start_at", "-created_at", "id"),
    TeamMember: ("sort_order", "created_at", "id"),
    JobPosting: ("department", "title", "id"),
    Product: ("rank", "created_at", "id"),
}


class BodyTooLarge(Exception):
    pass


def _error(status, error, **extra):
    return JsonResponse({"error": error, **extra}, status=status)


def _errors(errors, status=400):
    return JsonResponse({"errors": errors}, status=status)


def _not_found():
    return _error(404, "not_found")


def _method_not_allowed(allowed):
    response = _error(405, "method_not_allowed")
    response["Allow"] = ", ".join(allowed)
    return response


def _content_length(request):
    try:
        return int(request.META.get("CONTENT_LENGTH") or 0)
    except ValueError:
        return 0


def _json_body(request):
    """Parse the JSON body. Raises BodyTooLarge or ItemValidationError."""
    if _content_length(request) > JSON_MAX_BYTES:
        raise BodyTooLarge
    body = request.body
    if len(body) > JSON_MAX_BYTES:
        raise BodyTooLarge
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise ItemValidationError({NON_FIELD_KEY: ["Body must be a JSON object."]}) from None


def _version_from(value, errors):
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        errors.setdefault("version", []).append("A positive integer version is required.")
        return None
    return value


def _queryset(model):
    queryset = model.objects.all()
    if SPECS[model].locale_model is not None:
        queryset = queryset.prefetch_related("locales")
    if model is Product:
        queryset = queryset.prefetch_related("call_to_actions__locales")
    return queryset


def _record(request, action, instance, before, after):
    """Audit row, change log line and cache bump, all bound to the open transaction."""
    ContentChange.record(
        actor=request.hub_user,
        action=action,
        instance=instance,
        before=before,
        after=after,
        request_id=request.hub_request_id,
    )
    bump_content_version_on_commit()
    log_fields = {
        "actor": request.hub_user,
        "action": action,
        "model": instance._meta.model_name,
        "object_id": str(instance.pk),
        "version": after["version"] if after else before["version"],
        "request_id": request.hub_request_id,
    }
    transaction.on_commit(lambda: logger.info("site_content_change", **log_fields))


def _locked(model, item_id):
    return model.objects.select_for_update().filter(pk=item_id).first()


def _conflict(model, instance):
    return JsonResponse(
        {"error": "conflict", "current": serialize_item(_queryset(model).get(pk=instance.pk))}, status=409
    )


def _guarded(handler):
    """Map body and validation errors raised inside a handler to responses."""

    def run(*args, **kwargs):
        try:
            return handler(*args, **kwargs)
        except BodyTooLarge:
            return _error(413, "too_large", max_bytes=JSON_MAX_BYTES)
        except ItemValidationError as exc:
            return _errors(exc.errors)

    return run


# ---------------------------------------------------------------------------
# collections
# ---------------------------------------------------------------------------


@hub_token_required
def collection_view(request, collection):
    model = COLLECTIONS.get(collection)
    if model is None:
        return _not_found()
    if request.method == "GET":
        return _list(request, model)
    if request.method == "POST":
        return _create(request, model)
    return _method_not_allowed(["GET", "POST"])


@hub_token_required
def item_view(request, collection, item_id):
    model = COLLECTIONS.get(collection)
    if model is None:
        return _not_found()
    if request.method == "GET":
        instance = _queryset(model).filter(pk=item_id).first()
        return JsonResponse(serialize_item(instance)) if instance else _not_found()
    if request.method == "PUT":
        return _update(request, model, item_id)
    if request.method == "PATCH":
        return _toggle(request, model, item_id)
    if request.method == "DELETE":
        return _delete(request, model, item_id)
    return _method_not_allowed(["GET", "PUT", "PATCH", "DELETE"])


def _list(request, model):
    queryset = _queryset(model).order_by(*LIST_ORDER[model])
    kind = request.GET.get("kind")
    if kind is not None:
        if model is not Message:
            return _errors({"kind": ["Only messages can be filtered by kind."]})
        if kind not in MessageKind.values:
            return _errors({"kind": [f"Must be one of: {', '.join(MessageKind.values)}."]})
        queryset = queryset.filter(kind=kind)
    return JsonResponse({"items": [serialize_item(instance) for instance in queryset]})


@_guarded
def _create(request, model):
    data = _json_body(request)
    with transaction.atomic():
        instance = apply_item(model, data, updated_by=request.hub_user)
        after = serialize_item(_queryset(model).get(pk=instance.pk))
        _record(request, ChangeAction.CREATE, instance, None, after)
    return JsonResponse(after, status=201)


@_guarded
def _update(request, model, item_id):
    data = _json_body(request)
    if not isinstance(data, dict):
        raise ItemValidationError({NON_FIELD_KEY: ["Body must be a JSON object."]})
    errors = {}
    version = _version_from(data.get("version"), errors)
    if errors:
        raise ItemValidationError(errors)
    with transaction.atomic():
        instance = _locked(model, item_id)
        if instance is None:
            return _not_found()
        if instance.version != version:
            return _conflict(model, instance)
        before = serialize_item(instance)
        apply_item(model, data, instance=instance, updated_by=request.hub_user)
        after = serialize_item(_queryset(model).get(pk=instance.pk))
        _record(request, ChangeAction.UPDATE, instance, before, after)
    return JsonResponse(after)


@_guarded
def _toggle(request, model, item_id):
    data = _json_body(request)
    if not isinstance(data, dict):
        raise ItemValidationError({NON_FIELD_KEY: ["Body must be a JSON object."]})
    errors = {}
    for key in data:
        if key not in ("enabled", "version"):
            errors.setdefault(key, []).append("Unknown field.")
    enabled = data.get("enabled")
    if not isinstance(enabled, bool):
        errors.setdefault("enabled", []).append("Must be true or false.")
    version = _version_from(data.get("version"), errors)
    if errors:
        raise ItemValidationError(errors)
    with transaction.atomic():
        instance = _locked(model, item_id)
        if instance is None:
            return _not_found()
        if instance.version != version:
            return _conflict(model, instance)
        before = serialize_item(instance)
        instance.enabled = enabled
        instance.updated_by = request.hub_user
        instance.save()
        after = serialize_item(_queryset(model).get(pk=instance.pk))
        _record(request, ChangeAction.TOGGLE, instance, before, after)
    return JsonResponse(after)


@_guarded
def _delete(request, model, item_id):
    errors = {}
    raw = request.GET.get("version", "")
    version = _version_from(int(raw) if raw.isdigit() else None, errors)
    if errors:
        raise ItemValidationError(errors)
    with transaction.atomic():
        instance = _locked(model, item_id)
        if instance is None:
            return _not_found()
        if instance.version != version:
            return _conflict(model, instance)
        before = serialize_item(instance)
        pk = instance.pk
        instance.delete()
        instance.pk = pk
        _record(request, ChangeAction.DELETE, instance, before, None)
    return HttpResponse(status=204)


# ---------------------------------------------------------------------------
# images
# ---------------------------------------------------------------------------


def upload_to_storage(path, filename, bucket):
    """Upload a local file and return its public URL. Tests replace this function."""
    from sefaria.google_storage_manager import GoogleStorageManager

    return GoogleStorageManager.upload_file(path, filename, bucket)


class ImageRejected(Exception):
    pass


def reencode_image(data):
    """Validate image bytes and return (bytes, extension) re-encoded without metadata."""
    try:
        with Image.open(BytesIO(data)) as probe:
            image_format = probe.format
            width, height = probe.size
            probe.verify()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError, ValueError) as exc:
        raise ImageRejected("Not a readable PNG, JPEG, WebP or GIF image.") from exc
    if image_format not in IMAGE_FORMATS:
        raise ImageRejected("Only PNG, JPEG, WebP and GIF images are allowed.")
    if width * height > IMAGE_MAX_PIXELS:
        raise ImageRejected("The image has too many pixels.")
    try:
        with Image.open(BytesIO(data)) as image:
            animated = getattr(image, "is_animated", False)
            if animated and width * height * image.n_frames > IMAGE_MAX_TOTAL_PIXELS:
                raise ImageRejected("The animation has too many frames for its size.")
            out = BytesIO()
            if animated:
                frames, durations = [], []
                for frame in ImageSequence.Iterator(image):
                    durations.append(frame.info.get("duration", 100))
                    clean = frame.copy()
                    clean.info = {}
                    frames.append(clean)
                options = {"save_all": True, "append_images": frames[1:], "duration": durations}
                if "loop" in image.info:
                    options["loop"] = image.info["loop"]
                frames[0].save(out, format=image_format, **options)
            else:
                image.load()
                clean = ImageOps.exif_transpose(image)
                if image_format == "JPEG" and clean.mode not in ("RGB", "L"):
                    clean = clean.convert("RGB")
                options = {"quality": 90} if image_format in ("JPEG", "WEBP") else {}
                clean.save(out, format=image_format, **options)
    except (Image.DecompressionBombError, OSError, SyntaxError, ValueError) as exc:
        raise ImageRejected("Not a readable PNG, JPEG, WebP or GIF image.") from exc
    return out.getvalue(), IMAGE_FORMATS[image_format]


@hub_token_required
def images_view(request):
    if request.method != "POST":
        return _method_not_allowed(["POST"])
    bucket = getattr(settings, "SITE_CONTENT_IMAGE_BUCKET", None)
    if not bucket:
        logger.warning("site_content_error", reason="image bucket not configured", request_id=request.hub_request_id)
        return _error(503, "not_configured")
    if _content_length(request) > IMAGE_MAX_BYTES + MULTIPART_OVERHEAD_BYTES:
        return _error(413, "too_large", max_bytes=IMAGE_MAX_BYTES)
    upload = request.FILES.get("file")
    if upload is None:
        return _errors({"file": ["Attach an image in the 'file' field."]})
    if upload.size > IMAGE_MAX_BYTES:
        return _error(413, "too_large", max_bytes=IMAGE_MAX_BYTES)
    try:
        data, extension = reencode_image(upload.read())
    except ImageRejected as exc:
        return _errors({"file": [str(exc)]})
    filename = f"{IMAGE_PREFIX}{uuid.uuid4().hex}.{extension}"
    with tempfile.TemporaryDirectory() as directory:
        path = os.path.join(directory, filename.rsplit("/", 1)[-1])
        with open(path, "wb") as handle:
            handle.write(data)
        try:
            url = upload_to_storage(path, filename, bucket)
        except Exception:
            logger.exception("site_content_error", reason="image upload failed", request_id=request.hub_request_id)
            return _error(502, "upload_failed")
    logger.info(
        "site_content_image_uploaded",
        actor=request.hub_user,
        filename=filename,
        bytes=len(data),
        request_id=request.hub_request_id,
    )
    return JsonResponse({"url": url}, status=201)


# ---------------------------------------------------------------------------
# meta
# ---------------------------------------------------------------------------


def _choices(model, name):
    return [{"value": value, "label": str(label)} for value, label in model._meta.get_field(name).choices]


def _field_type(model_field):
    if isinstance(model_field, dj_models.BooleanField):
        return "boolean"
    if isinstance(model_field, dj_models.IntegerField):
        return "integer"
    if isinstance(model_field, dj_models.FloatField):
        return "number"
    if isinstance(model_field, dj_models.DateTimeField):
        return "datetime"
    if isinstance(model_field, dj_models.JSONField):
        return "list"
    if isinstance(model_field, dj_models.TextField):
        return "text"
    return "string"


def _limits(model_field):
    limits = {}
    for validator in model_field.validators:
        if isinstance(validator, MinValueValidator):
            limits["min"] = validator.limit_value
        elif isinstance(validator, MaxValueValidator):
            limits["max"] = validator.limit_value
    return limits


def _describe(model, names):
    described = []
    for name in names:
        model_field = model._meta.get_field(name)
        entry = {"name": name, "type": _field_type(model_field)}
        entry["required"] = not (model_field.blank or model_field.null or model_field.has_default())
        if model_field.has_default():
            entry["default"] = model_field.get_default()
        if model_field.choices:
            entry["choices"] = _choices(model, name)
        if getattr(model_field, "max_length", None):
            entry["max_length"] = model_field.max_length
        entry.update(_limits(model_field))
        described.append(entry)
    return described


def build_meta():
    show_delay = Message._meta.get_field("show_delay")
    collections = {}
    for collection, model in COLLECTIONS.items():
        spec = SPECS[model]
        entry = {"fields": _describe(model, ("enabled", *spec.fields))}
        if spec.locale_model is not None:
            entry["locale_fields"] = _describe(spec.locale_model, spec.locale_fields)
        if model is Product:
            entry["call_to_action_fields"] = _describe(ProductCallToAction, CTA_FIELDS)
            entry["call_to_action_locale_fields"] = _describe(ProductCallToActionLocale, CTA_LOCALE_FIELDS)
        collections[collection] = entry
    return {
        "kinds": _choices(Message, "kind"),
        "show_to": _choices(Message, "show_to"),
        "sidebar_show_to": _choices(SidebarAdLocale, "show_to"),
        "page_types": _choices(SidebarAd, "page_type"),
        "departments": _choices(JobPosting, "department"),
        "button_positions": _choices(SidebarAd, "button_position"),
        "country_modes": _choices(MessageLocale, "country_mode"),
        "countries": [{"code": code, "name": name} for code, name in COUNTRIES.items()],
        "locales": [{"value": value, "label": str(label)} for value, label in Locale.choices],
        "show_delay": {"default": show_delay.get_default(), **_limits(show_delay)},
        "collections": collections,
    }


@hub_token_required
def meta_view(request):
    if request.method != "GET":
        return _method_not_allowed(["GET"])
    return JsonResponse(build_meta())
