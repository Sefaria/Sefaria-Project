"""
Interactive HTML pages ("assets") that users save to Sefaria. See docs/plans/library-assets.md.

The rows live in the main Postgres; the HTML files live in the store (storage.py). Refs are strings because
the texts are in Mongo; refs.py keeps them right when a book is renamed.
"""

import uuid

from django.conf import settings
from django.db import models


class Visibility(models.TextChoices):
    PRIVATE = "private", "Private"  # only the owner
    UNLISTED = "unlisted", "Unlisted"  # anyone with the link
    PUBLIC = "public", "Public"  # also on the owner's profile


class Asset(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="library_assets")
    title = models.CharField(max_length=200)
    description = models.CharField(max_length=1000, blank=True, default="")
    lang = models.CharField(max_length=20, blank=True, default="")
    source_url = models.URLField(max_length=2000, blank=True, default="")
    visibility = models.CharField(max_length=10, choices=Visibility.choices, default=Visibility.UNLISTED)
    hidden = models.BooleanField(default=False, help_text="Taken down by staff: nobody can open it.")
    current_version = models.ForeignKey(
        "AssetVersion", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    # The version shown in the reader's sidebar. Only a verified author's public asset has one.
    sidebar_version = models.ForeignKey(
        "AssetVersion", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    sidebar_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [models.Index(fields=["owner", "-updated_at"], name="library_asset_owner_idx")]

    def __str__(self):
        return self.title


class AssetVersion(models.Model):
    """One saved file. Never changed after saving, apart from refs rewritten by a book's rename."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    asset = models.ForeignKey(Asset, on_delete=models.CASCADE, related_name="versions")
    n = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64)
    storage_key = models.CharField(max_length=200)
    bytes = models.PositiveIntegerField()
    manifest = models.JSONField()
    # The manifest's refs alone, for lists: the manifest also names every segment, which can be long.
    declared_refs = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["asset", "n"], name="library_asset_version_n")]

    def __str__(self):
        return f"{self.asset_id} v{self.n}"


class AssetSave(models.Model):
    """That a user saved a version, for the daily limit. Kept when the asset is deleted, so deleting resets nothing."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField()

    class Meta:
        indexes = [models.Index(fields=["user", "created_at"], name="library_asset_save_idx")]

    def __str__(self):
        return f"{self.user_id} {self.created_at}"


class AssetRef(models.Model):
    """A segment covered by an asset's sidebar version."""

    asset = models.ForeignKey(Asset, on_delete=models.CASCADE, related_name="refs")
    segment_ref = models.CharField(max_length=400, db_index=True)
    section_ref = models.CharField(max_length=400, db_index=True)
    position = models.PositiveIntegerField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["asset", "position"], name="library_asset_ref_position")]

    def __str__(self):
        return self.segment_ref


class VerifiedAuthor(models.Model):
    """A user whose public assets may be shown in the reader's sidebar. Set by staff in the admin."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, primary_key=True, related_name="verified_asset_author"
    )
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, editable=False, related_name="+"
    )
    verified_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return str(self.user)
