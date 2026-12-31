"""Domain 4: anchors, passages, links, address aliases (complete-model.md section 5)."""

from django.contrib.postgres.fields import BigIntegerRangeField
from django.contrib.postgres.indexes import GistIndex
from django.db import models
from django.db.models import Q

from text_model.fields import NumericField

from ._helpers import exactly_one, one_of

ANCHOR_KINDS = ("range", "section", "node")


class Anchor(models.Model):
    anchor_id = models.AutoField(primary_key=True)
    structure = models.ForeignKey("Structure", models.PROTECT, related_name="anchors")
    start_chunk = models.ForeignKey(
        "Chunk", models.PROTECT, null=True, related_name="+", db_comment="either start/end/interval or node_id"
    )
    end_chunk = models.ForeignKey(
        "Chunk", models.PROTECT, null=True, related_name="+", db_comment="either start/end/interval or node_id"
    )
    ordinal_range = BigIntegerRangeField(null=True, db_comment="either start/end/interval or node_id")
    node = models.ForeignKey(
        "Node", models.PROTECT, null=True, related_name="anchors", db_comment="either start/end/interval or node_id"
    )
    kind = models.TextField(db_comment="range, section, node")

    class Meta:
        db_table = "anchor"
        indexes = [
            # links read path (migration 0013): overlapping anchors of one structure. The GiST on `ordinal_range` alone
            # was dropped by migration 0017: every query on ordinal ranges names the structure.
            GistIndex(fields=["structure", "ordinal_range"], name="anchor_structure_ordinal_gist"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    start_chunk__isnull=False, end_chunk__isnull=False, ordinal_range__isnull=False, node__isnull=True
                )
                | Q(start_chunk__isnull=True, end_chunk__isnull=True, ordinal_range__isnull=True, node__isnull=False),
                name="anchor_range_or_node",
            ),
            models.CheckConstraint(condition=one_of("kind", ANCHOR_KINDS), name="anchor_kind_check"),
            models.CheckConstraint(
                condition=Q(kind="node", node__isnull=False) | (~Q(kind="node") & Q(node__isnull=True)),
                name="anchor_kind_node_iff_node_id",
            ),
        ]


class Passage(models.Model):
    passage_id = models.AutoField(primary_key=True)
    anchor = models.OneToOneField(Anchor, models.PROTECT, related_name="passage")
    type = models.TextField(null=True, db_comment="Sugya, Mishnah, biblical-story")
    source_name = models.TextField(null=True)

    class Meta:
        db_table = "passage"


class LinkType(models.Model):
    link_type_id = models.AutoField(primary_key=True)
    slug = models.TextField(db_comment="20 values after the merges; 27 spellings today")

    class Meta:
        db_table = "link_type"
        constraints = [models.UniqueConstraint(fields=["slug"], name="link_type_slug_key")]


class Link(models.Model):
    link_id = models.AutoField(primary_key=True)
    link_type = models.ForeignKey(
        LinkType, models.PROTECT, null=True, related_name="links", db_comment="nullable: null is a plain citation link"
    )
    is_auto_generated = models.BooleanField(default=False, db_default=False)
    generated_by = models.TextField(null=True, db_comment="key for bulk delete and rebuild")
    found_in_edition = models.ForeignKey(
        "Edition",
        models.SET_NULL,
        null=True,
        related_name="+",
        db_comment="the edition whose text the citation was found in; today's source_text_oid; provenance, not a link end",
    )
    score = NumericField(null=True)
    is_inline_citation = models.BooleanField(default=False, db_default=False)
    inline_marker = models.JSONField(null=True)
    display_rule = models.TextField(null=True, db_comment="ranges across structures (paper s.11)")

    class Meta:
        db_table = "link"
        db_table_comment = (
            "Unique over the link's two ordered targets: deferred trigger link_end_unique_targets on LINK_END"
        )


class LinkEnd(models.Model):
    link_end_id = models.AutoField(primary_key=True)
    link = models.ForeignKey(Link, models.CASCADE, db_index=False, related_name="ends")
    position = models.IntegerField(db_comment="0 or 1, keeps today's order")
    role = models.TextField(null=True, db_comment="nullable; no source data")
    chunk = models.ForeignKey(
        "Chunk", models.PROTECT, null=True, related_name="link_ends", db_comment="exactly one of chunk_id / anchor_id"
    )
    anchor = models.ForeignKey(
        Anchor, models.PROTECT, null=True, related_name="link_ends", db_comment="exactly one of chunk_id / anchor_id"
    )

    class Meta:
        db_table = "link_end"
        constraints = [
            models.CheckConstraint(condition=exactly_one("chunk", "anchor"), name="link_end_exactly_one_target"),
            models.CheckConstraint(condition=Q(position__in=[0, 1]), name="link_end_position_check"),
            models.UniqueConstraint(fields=["link", "position"], name="link_end_link_position_key"),
        ]


class LinkEndDetail(models.Model):
    link_end = models.OneToOneField(LinkEnd, models.CASCADE, primary_key=True, related_name="detail")
    edition = models.ForeignKey("Edition", models.PROTECT, null=True, related_name="+")
    start_offset = models.IntegerField(null=True)
    end_offset = models.IntegerField(null=True)
    offset_unit = models.TextField(null=True, db_comment="char or word")
    edition_selector = models.TextField(null=True, db_comment="essay links: ALL, NONE, or a title")
    display_text_en = models.TextField(null=True)
    display_text_he = models.TextField(null=True)
    offsets_not_converted = models.BooleanField(
        default=False,
        db_default=False,
        db_comment="true: start/end_offset are MongoDB's HTML offsets, kept as stored because the loader could not "
        "convert them to plain-text offsets (problem log char_offsets_*, char_level_text_missing; Decided 57)",
    )
    offsets_stale = models.BooleanField(
        default=False,
        db_default=False,
        db_comment="true: the text the offsets point into was edited and the marked words could not be found exactly "
        "once in the new text, so the offsets are as they were before the edit (Decided 60)",
    )
    html_start_offset = models.IntegerField(
        null=True,
        db_comment="derived (Decided 65): startChar as served, the offset in the rendered HTML string of the chunk in "
        "the edition; null: not derived, converted on read. Checked by check_served_offsets",
    )
    html_end_offset = models.IntegerField(null=True, db_comment="derived (Decided 65): endChar as served")

    class Meta:
        db_table = "link_end_detail"
        constraints = [
            models.CheckConstraint(
                condition=one_of("offset_unit", ("char", "word")), name="link_end_detail_offset_unit_check"
            )
        ]


class AddressAlias(models.Model):
    pk = models.CompositePrimaryKey("work_id", "old_address")
    work = models.ForeignKey("Work", models.CASCADE, db_index=False, related_name="address_aliases")
    old_address = models.TextField()
    new_address = models.TextField()

    class Meta:
        db_table = "address_alias"
        db_table_comment = "No key in the diagram; primary key (work_id, old_address) chosen by the schema"
