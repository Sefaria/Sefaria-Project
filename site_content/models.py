import uuid

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from .choices import (
    ButtonPosition,
    ChangeAction,
    CountryMode,
    Department,
    Locale,
    MessageKind,
    MessageShowTo,
    PageType,
    SidebarAdShowTo,
)
from .validators import validate_content_url, validate_countries, validate_hex_color, validate_string_list

URL_MAX_LENGTH = 2048
DEFAULT_MODAL_HEADER = "Support Sefaria"


def url_field(**kwargs):
    kwargs.setdefault("blank", True)
    return models.CharField(max_length=URL_MAX_LENGTH, validators=[validate_content_url], **kwargs)


def _check_window(instance, errors):
    start, end = instance.start_at, instance.end_at
    if start and end and end <= start:
        errors.setdefault("end_at", []).append("End must be after start.")


class ContentModel(models.Model):
    """Fields shared by every top-level content type.

    `version` grows by one on every save and backs optimistic concurrency in the write API.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    strapi_document_id = models.CharField(max_length=64, unique=True, null=True, blank=True, editable=False)
    enabled = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.CharField(max_length=254, blank=True)
    version = models.PositiveIntegerField(default=1, editable=False)

    class Meta:
        abstract = True

    @property
    def document_id(self):
        return self.strapi_document_id or str(self.id)

    def save(self, *args, **kwargs):
        if not self._state.adding:
            self.version += 1
        super().save(*args, **kwargs)


class LocaleModel(models.Model):
    """A per-locale row of a content item. The row existing means the item exists in that locale."""

    locale = models.CharField(max_length=2, choices=Locale.choices)

    class Meta:
        abstract = True


class Message(ContentModel):
    kind = models.CharField(max_length=10, choices=MessageKind.choices)
    internal_name = models.CharField(max_length=255)
    start_at = models.DateTimeField()
    end_at = models.DateTimeField()
    show_delay = models.PositiveSmallIntegerField(default=1, validators=[MinValueValidator(0), MaxValueValidator(10)])
    background_color = models.CharField(max_length=7, blank=True, validators=[validate_hex_color])
    should_deploy_on_mobile = models.BooleanField(default=True)
    show_to = models.CharField(max_length=40, choices=MessageShowTo.choices, default=MessageShowTo.BOTH)
    show_to_new_visitors = models.BooleanField(default=True)
    show_to_returning_visitors = models.BooleanField(default=True)
    show_to_sustainers = models.BooleanField(default=True)
    show_to_non_sustainers = models.BooleanField(default=True)
    show_to_donor = models.BooleanField(default=False)
    show_to_non_donor = models.BooleanField(default=False)

    class Meta:
        indexes = [models.Index(fields=["kind", "enabled", "start_at", "end_at"])]

    def __str__(self):
        return f"{self.get_kind_display()}: {self.internal_name}"

    def clean(self):
        errors = {}
        _check_window(self, errors)
        if self.kind == MessageKind.MODAL and self.background_color:
            errors.setdefault("background_color", []).append("Only banners have a background color.")
        if errors:
            raise ValidationError(errors)


class MessageLocale(LocaleModel):
    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="locales")
    header = models.CharField(max_length=255, blank=True)
    text = models.TextField()
    button_text = models.CharField(max_length=255, blank=True)
    button_url = url_field()
    mobile_button_url = url_field()
    country_mode = models.CharField(max_length=10, choices=CountryMode.choices, default=CountryMode.ALL)
    countries = models.JSONField(default=list, blank=True, validators=[validate_countries])

    class Meta:
        unique_together = [("message", "locale")]
        ordering = ["locale"]

    def __str__(self):
        return f"{self.message_id} [{self.locale}]"

    def clean(self):
        errors = {}
        if self.country_mode == CountryMode.ALL and self.countries:
            errors["countries"] = ["Leave countries empty when targeting all countries."]
        if self.country_mode in (CountryMode.INCLUDE, CountryMode.EXCLUDE) and not self.countries:
            errors["countries"] = ["Pick at least one country, or target all countries."]
        message = MessageLocale._meta.get_field("message").get_cached_value(self, default=None)
        if message is None and self.message_id:
            message = self.message
        if message is not None and message.kind == MessageKind.BANNER and self.header:
            errors["header"] = ["Banners have no header."]
        if errors:
            raise ValidationError(errors)


class SidebarAd(ContentModel):
    internal_campaign_id = models.CharField(max_length=255)
    start_at = models.DateTimeField()
    end_at = models.DateTimeField()
    button_icon_url = url_field()
    button_position = models.CharField(max_length=5, choices=ButtonPosition.choices, blank=True)
    keywords = models.TextField(blank=True)
    page_type = models.CharField(max_length=30, choices=PageType.choices, default=PageType.ALL_PAGES)
    debug = models.BooleanField(default=False)
    is_newsletter_form = models.BooleanField(default=False)
    newsletter_lists = models.JSONField(default=list, blank=True, validators=[validate_string_list])

    class Meta:
        indexes = [models.Index(fields=["enabled", "start_at", "end_at"])]

    def __str__(self):
        return self.internal_campaign_id

    def clean(self):
        errors = {}
        _check_window(self, errors)
        if errors:
            raise ValidationError(errors)


class SidebarAdLocale(LocaleModel):
    sidebar_ad = models.ForeignKey(SidebarAd, on_delete=models.CASCADE, related_name="locales")
    title = models.CharField(max_length=255, blank=True)
    body_text = models.TextField()
    button_text = models.CharField(max_length=255, blank=True)
    button_url = url_field()
    show_to = models.CharField(max_length=10, choices=SidebarAdShowTo.choices, default=SidebarAdShowTo.ALL)
    background_color = models.CharField(max_length=7, blank=True, validators=[validate_hex_color])

    class Meta:
        unique_together = [("sidebar_ad", "locale")]
        ordering = ["locale"]

    def __str__(self):
        return f"{self.sidebar_ad_id} [{self.locale}]"


class TeamMember(ContentModel):
    image_url = url_field()
    is_board_member = models.BooleanField(default=False)
    sort_order = models.IntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "created_at"]

    def __str__(self):
        names = [loc.name for loc in self.locales.all()] if self.pk else []
        return names[0] if names else str(self.id)


class TeamMemberLocale(LocaleModel):
    team_member = models.ForeignKey(TeamMember, on_delete=models.CASCADE, related_name="locales")
    name = models.CharField(max_length=255)
    title = models.CharField(max_length=255, blank=True)

    class Meta:
        unique_together = [("team_member", "locale")]
        ordering = ["locale"]

    def __str__(self):
        return f"{self.name} [{self.locale}]"


class JobPosting(ContentModel):
    title = models.CharField(max_length=255)
    link = url_field(blank=False)
    department = models.CharField(max_length=40, choices=Department.choices, default=Department.ENGINEERING)
    start_at = models.DateTimeField(null=True, blank=True)
    end_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["department", "title"]

    def __str__(self):
        return self.title

    def clean(self):
        errors = {}
        _check_window(self, errors)
        if errors:
            raise ValidationError(errors)


class Product(ContentModel):
    rank = models.FloatField()

    class Meta:
        ordering = ["rank"]

    def __str__(self):
        titles = [loc.title for loc in self.locales.all()] if self.pk else []
        return titles[0] if titles else str(self.id)


class ProductLocale(LocaleModel):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="locales")
    title = models.CharField(max_length=255)
    url = url_field()
    type = models.CharField(max_length=100, blank=True)
    description = models.TextField()
    image_url = url_field(blank=False)

    class Meta:
        unique_together = [("product", "locale")]
        ordering = ["locale"]

    def __str__(self):
        return f"{self.title} [{self.locale}]"


class ProductCallToAction(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    strapi_document_id = models.CharField(max_length=64, unique=True, null=True, blank=True, editable=False)
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="call_to_actions")
    sort_order = models.IntegerField(default=0)
    icon_url = url_field()

    class Meta:
        ordering = ["sort_order", "id"]

    def __str__(self):
        return f"{self.product_id} #{self.sort_order}"


class ProductCallToActionLocale(LocaleModel):
    call_to_action = models.ForeignKey(ProductCallToAction, on_delete=models.CASCADE, related_name="locales")
    url = url_field(blank=False)
    text = models.CharField(max_length=255)

    class Meta:
        unique_together = [("call_to_action", "locale")]
        ordering = ["locale"]

    def __str__(self):
        return f"{self.text} [{self.locale}]"


class ContentChange(models.Model):
    """Append-only audit trail of content writes. Rows are never updated or deleted."""

    at = models.DateTimeField(default=timezone.now, db_index=True)
    actor = models.CharField(max_length=254, blank=True)
    action = models.CharField(max_length=10, choices=ChangeAction.choices)
    model = models.CharField(max_length=64)
    object_id = models.CharField(max_length=64, db_index=True)
    before = models.JSONField(null=True, blank=True)
    after = models.JSONField(null=True, blank=True)
    request_id = models.CharField(max_length=128, blank=True)

    class Meta:
        ordering = ["-at", "-id"]

    def __str__(self):
        return f"{self.at:%Y-%m-%d %H:%M} {self.actor} {self.action} {self.model} {self.object_id}"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError("ContentChange rows are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("ContentChange rows are append-only.")

    @classmethod
    def record(cls, *, actor, action, instance, before=None, after=None, request_id=""):
        return cls.objects.create(
            actor=actor or "",
            action=action,
            model=instance._meta.model_name,
            object_id=str(instance.pk),
            before=before,
            after=after,
            request_id=request_id or "",
        )
