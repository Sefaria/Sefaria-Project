"""Domain 5: external resources (complete-model.md section 6.1). REF_TOPIC_LINK, also a subtype, is in topics.py."""

from django.contrib.postgres.fields import ArrayField
from django.db import models
from django.db.models import Q
from django.db.models.functions import MD5

from text_model.fields import NumericField

from ._helpers import exactly_one, new_public_id, one_of

EXTERNAL_RESOURCE_KINDS = ("webpage", "manuscript_page", "media", "ref_topic_link", "note", "guide")


class ExternalResource(models.Model):
    external_resource_id = models.AutoField(primary_key=True)
    kind = models.TextField(db_comment="webpage, manuscript_page, media, ref_topic_link, note, guide")

    class Meta:
        db_table = "external_resource"
        constraints = [
            models.CheckConstraint(
                condition=one_of("kind", EXTERNAL_RESOURCE_KINDS), name="external_resource_kind_check"
            )
        ]


class ResourceTarget(models.Model):
    resource_target_id = models.AutoField(primary_key=True)
    external_resource = models.ForeignKey(ExternalResource, models.CASCADE, related_name="targets")
    resource_kind = models.TextField(
        db_comment="copy of external_resource.kind, for the indexes; equal to it (deferred triggers)"
    )
    position = models.IntegerField(null=True)
    chunk = models.ForeignKey(
        "Chunk",
        models.PROTECT,
        null=True,
        db_index=False,  # the partial index with the kind, below
        related_name="resource_targets",
        db_comment="exactly one of chunk, anchor, sheet or unresolved_ref",
    )
    anchor = models.ForeignKey(
        "Anchor",
        models.PROTECT,
        null=True,
        db_index=False,  # the partial index with the kind, below
        related_name="resource_targets",
        db_comment="exactly one of chunk, anchor, sheet or unresolved_ref",
    )
    sheet_id = models.IntegerField(null=True, db_comment="Sheet N and Sheet N:M targets; sheets stay in Mongo, no FK")
    sheet_node_number = models.IntegerField(null=True, db_comment="with sheet_id; null for a whole sheet")
    unresolved_ref = models.TextField(null=True, db_comment="unparseable ref kept as written")
    edition = models.ForeignKey(
        "Edition", models.PROTECT, null=True, related_name="+", db_comment="when the target is edition-specific"
    )
    start_offset = models.IntegerField(null=True, db_comment="topic mentions: offset into STRING.plain_text")
    end_offset = models.IntegerField(
        null=True, db_comment="offset into STRING.plain_text; API converts back to HTML offsets"
    )
    offsets_stale = models.BooleanField(
        default=False,
        db_default=False,
        db_comment="true: the text the offsets point into was edited and the marked words could not be found exactly "
        "once in the new text, so the offsets are as they were before the edit (Decided 60)",
    )
    html_start_offset = models.IntegerField(
        null=True,
        db_comment="derived (Decided 65): charLevelData.startChar as served, the offset in the rendered HTML string "
        "of the chunk in the edition; null: not derived, converted on read. Checked by check_served_offsets",
    )
    html_end_offset = models.IntegerField(null=True, db_comment="derived (Decided 65): charLevelData.endChar as served")
    html_matched_text = models.TextField(
        null=True,
        db_comment="derived (Decided 65): charLevelData.text as served (the HTML between the served offsets) when it "
        "is not matched_text itself",
    )
    matched_text = models.TextField(null=True)
    start_seconds = NumericField(
        null=True,
        db_comment="media: fractional seconds into the audio file; API start_time; strings in Mongo, cast at migration",
    )
    end_seconds = NumericField(null=True, db_comment="media: fractional seconds; API end_time; cast at migration")
    role = models.TextField(null=True, db_comment="e.g. cited commentary in a guide")

    class Meta:
        db_table = "resource_target"
        # the targets of one kind at a chunk, at an anchor, or kept as written and matched by ref prefix (migration 0025,
        # schema-reference.md 9); text_pattern_ops: in a database whose collation is not C, only this operator class
        # serves a prefix LIKE
        indexes = [
            models.Index(
                fields=["chunk", "resource_kind"],
                name="resource_target_chunk_kind",
                condition=Q(chunk__isnull=False),
            ),
            models.Index(
                fields=["anchor", "resource_kind"],
                name="resource_target_anchor_kind",
                condition=Q(anchor__isnull=False),
            ),
            models.Index(
                fields=["resource_kind", "unresolved_ref"],
                name="resource_target_kind_unres",
                opclasses=["text_ops", "text_pattern_ops"],
                condition=Q(unresolved_ref__isnull=False),
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=exactly_one("chunk", "anchor", "sheet_id", "unresolved_ref"),
                name="resource_target_exactly_one_target",
            ),
            models.CheckConstraint(
                condition=Q(sheet_node_number__isnull=True) | Q(sheet_id__isnull=False),
                name="resource_target_sheet_node_needs_sheet",
            ),
        ]


class Website(models.Model):
    website_id = models.AutoField(primary_key=True)
    name = models.TextField(null=True)
    domains = ArrayField(models.TextField(), null=True)
    is_allowlisted = models.BooleanField(null=True)
    is_linker_installed = models.BooleanField(null=True)
    policy = models.JSONField(null=True, db_comment="bad_urls, normalization_rules, branding, selectors")
    updated_at = models.DateTimeField(null=True, db_comment="Mongo lastUpdated")

    class Meta:
        db_table = "website"


class Webpage(models.Model):
    external_resource = models.OneToOneField(ExternalResource, models.CASCADE, primary_key=True, related_name="webpage")
    website = models.ForeignKey(Website, models.PROTECT, null=True, related_name="webpages")
    url = models.TextField(db_comment="unique, enforced on md5(url): URLs reach 23,400 bytes, over the btree limit")
    title = models.TextField(null=True)
    description = models.TextField(null=True)
    updated_at = models.DateTimeField(null=True)
    linker_hits = models.IntegerField(null=True)
    authors = ArrayField(models.TextField(), null=True)
    type = models.TextField(null=True, db_comment="article or null")
    article_source = models.JSONField(null=True)

    class Meta:
        db_table = "webpage"
        db_table_comment = "EXTERNAL_RESOURCE subtype; external_resource.kind must be 'webpage' (deferred trigger)"
        constraints = [
            models.UniqueConstraint(MD5("url"), name="webpage_url_key"),
            models.CheckConstraint(condition=one_of("type", ("article",)), name="webpage_type_check"),
        ]


class Manuscript(models.Model):
    manuscript_id = models.AutoField(primary_key=True)
    slug = models.TextField()
    title = models.TextField(null=True)
    title_he = models.TextField(null=True)
    source_name = models.TextField(null=True)
    description = models.TextField(null=True)
    description_he = models.TextField(null=True)
    license = models.TextField(null=True)

    class Meta:
        db_table = "manuscript"
        constraints = [models.UniqueConstraint(fields=["slug"], name="manuscript_slug_key")]


class ManuscriptPage(models.Model):
    external_resource = models.OneToOneField(
        ExternalResource, models.CASCADE, primary_key=True, related_name="manuscript_page"
    )
    manuscript = models.ForeignKey(Manuscript, models.CASCADE, db_index=False, related_name="pages")
    page_key = models.TextField(db_comment="unique with manuscript_id")
    image_url = models.TextField(null=True)
    thumbnail_url = models.TextField(null=True)

    class Meta:
        db_table = "manuscript_page"
        db_table_comment = (
            "EXTERNAL_RESOURCE subtype; external_resource.kind must be 'manuscript_page' (deferred trigger)"
        )
        constraints = [
            models.UniqueConstraint(fields=["manuscript", "page_key"], name="manuscript_page_manuscript_page_key_key")
        ]


class Media(models.Model):
    external_resource = models.OneToOneField(ExternalResource, models.CASCADE, primary_key=True, related_name="media")
    media_url = models.TextField(null=True)
    media_type = models.TextField(
        null=True, db_comment="free-text genre, only Torah Reading today; not sent to clients"
    )
    source_name = models.TextField(null=True, db_comment="API source")
    source_name_he = models.TextField(null=True, db_comment="API source_he")
    source_site_url = models.TextField(null=True, db_comment="API source_site")
    license = models.TextField(null=True)
    description = models.TextField(null=True)
    description_he = models.TextField(null=True)

    class Meta:
        db_table = "media"
        db_table_comment = "EXTERNAL_RESOURCE subtype; external_resource.kind must be 'media' (deferred trigger)"


class Note(models.Model):
    external_resource = models.OneToOneField(ExternalResource, models.CASCADE, primary_key=True, related_name="note")
    public_id = models.TextField(db_default=new_public_id(), db_comment="served as _id")
    owner_user_id = models.IntegerField(null=True, db_comment="Django auth user id; no foreign key")
    is_public = models.BooleanField(default=False, db_default=False)
    type = models.TextField(null=True)
    title = models.TextField(null=True)
    body = models.TextField(null=True)
    highlighted_text = models.TextField(
        null=True,
        db_comment="nullable; Mongo anchorText, the quoted fragment the note is attached to; API anchorText",
    )

    class Meta:
        db_table = "note"
        db_table_comment = "EXTERNAL_RESOURCE subtype; external_resource.kind must be 'note' (deferred trigger)"
        constraints = [models.UniqueConstraint(fields=["public_id"], name="note_public_id_key")]


class Guide(models.Model):
    external_resource = models.OneToOneField(ExternalResource, models.CASCADE, primary_key=True, related_name="guide")
    questions = models.JSONField(null=True)

    class Meta:
        db_table = "guide"
        db_table_comment = "EXTERNAL_RESOURCE subtype; external_resource.kind must be 'guide' (deferred trigger)"
