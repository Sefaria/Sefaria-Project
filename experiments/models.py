"""
The Reader Experiments catalogue (READER_EXPERIMENTS_ARCHITECTURE.md, "Catalogue: a Django model"). One row per experiment, edited
in Django admin. Validation lives in clean(), and save() runs full_clean(), so admin and the ORM both refuse a bad row.
"""

from __future__ import annotations

import re

from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models

SLUG_PATTERN = r"^[a-z][a-z0-9_]{1,31}$"
SLUG_RE = re.compile(SLUG_PATTERN)


def is_valid_slug(value) -> bool:
    return isinstance(value, str) and SLUG_RE.fullmatch(value) is not None


def start_path_error(value: str) -> str | None:
    """Why `value` is not a same-site path, or None when it is. Empty is allowed (no start path)."""
    if not value:
        return None
    if not value.startswith("/") or value.startswith("//"):
        return 'Must be a path on this site: start with "/" and not "//".'
    # A backslash is read as "/" by browsers ("/\evil.example" is protocol-relative), and nothing else here belongs in a path.
    if "\\" in value or any(ch.isspace() or ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value):
        return "Must not contain backslashes, spaces or control characters."
    return None


class Status(models.TextChoices):
    DRAFT = "draft", "Draft (staff only)"
    LIVE = "live", "Live (everyone)"
    PAUSED = "paused", "Paused"
    GRADUATED = "graduated", "Graduated"
    RETIRED = "retired", "Retired"


class Kind(models.TextChoices):
    BUILTIN = "builtin", "Built in (a module in reader-next)"
    SURFACE = "surface", "Surface (phase 3)"


class Experiment(models.Model):
    slug = models.CharField(
        max_length=32,
        unique=True,
        validators=[
            RegexValidator(SLUG_PATTERN, "Lowercase letters, digits and _, starting with a letter; 2 to 32 long.")
        ],
        help_text="The id everywhere: URL (?exp=), cookie (reader_exp), module folder, data. Never change it once live.",
    )
    title_en = models.CharField(max_length=120)
    title_he = models.CharField(max_length=120)
    pitch_en = models.CharField(max_length=240, help_text="One line on the card.")
    pitch_he = models.CharField(max_length=240)
    description_en = models.TextField(help_text="Shown on the confirmation sheet.")
    description_he = models.TextField()
    data_notice_en = models.TextField(blank=True, help_text="What it stores. Empty when it stores nothing.")
    data_notice_he = models.TextField(blank=True)
    image_url = models.URLField(blank=True, help_text="Optional screenshot or clip for the card.")
    owner_name = models.CharField(max_length=120, help_text="The team shown on the card.")
    owner_email = models.EmailField(help_text="Receives feedback. Never shown publicly.")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DRAFT)
    requires_signin = models.BooleanField(default=False, help_text="True for anything that saves.")
    stores_data = models.BooleanField(default=False, help_text="Opens the data API for this experiment.")
    start_path = models.CharField(
        max_length=500,
        blank=True,
        help_text='Optional reader address to open on entry, e.g. "/Genesis.1". A path on this site only.',
    )
    kind = models.CharField(max_length=16, choices=Kind.choices, default=Kind.BUILTIN)
    live_at = models.DateTimeField(null=True, blank=True, help_text="Drives the New chip and the Newest order.")
    review_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Drives the ending notice and the purge. Set to now when the row is saved retired or graduated without one.",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Reader experiment"
        verbose_name_plural = "Reader experiments"
        ordering = ("slug",)

    def __str__(self) -> str:
        return self.slug

    def clean(self):
        super().clean()
        errors = {}
        if self.slug and not is_valid_slug(self.slug):
            errors["slug"] = "Lowercase letters, digits and _, starting with a letter; 2 to 32 long."
        path_error = start_path_error(self.start_path or "")
        if path_error:
            errors["start_path"] = path_error
        if self.live_at and self.ends_at and self.ends_at <= self.live_at:
            errors["ends_at"] = "Must be after live_at."
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        # The daily purge and the ending notice read ends_at: a row retired or graduated without one gets now, so it is purged 30
        # days on instead of never.
        if self.status in (Status.RETIRED, Status.GRADUATED) and self.ends_at is None:
            from django.utils import timezone

            self.ends_at = timezone.now()
        self.full_clean()
        super().save(*args, **kwargs)
        from experiments import live

        live.clear()

    def delete(self, *args, **kwargs):
        result = super().delete(*args, **kwargs)
        from experiments import live

        live.clear()
        return result
