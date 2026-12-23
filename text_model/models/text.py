"""Domain 3: chunks, placements, editions, strings, inline markup, history (complete-model.md section 4)."""

from django.contrib.postgres.fields import ArrayField
from django.db import models
from django.db.models import F, Q

from text_model.fields import NumericField

from ._helpers import at_most_one, new_public_id, one_of

STRING_MARKER_KINDS = ("commentator", "page_break", "citation")
POINT_STYLES = ("line_break", "image")


class Chunk(models.Model):
    chunk_id = models.AutoField(primary_key=True)
    work = models.ForeignKey("Work", models.PROTECT, related_name="chunks")

    class Meta:
        db_table = "chunk"


class Placement(models.Model):
    placement_id = models.AutoField(primary_key=True)
    chunk = models.ForeignKey(Chunk, models.CASCADE, related_name="placements")
    # no single-column indexes on structure and node: the two composite indexes below lead with them and serve every
    # lookup and foreign-key check by either alone (migration 0012, measured)
    structure = models.ForeignKey("Structure", models.CASCADE, related_name="placements", db_index=False)
    node = models.ForeignKey("Node", models.CASCADE, related_name="placements", db_index=False)
    address_numbers = ArrayField(models.IntegerField(), db_comment="the displayed address (Decided 37)")
    ordinal = models.BigIntegerField(db_comment="global sort value")

    class Meta:
        db_table = "placement"
        # Chosen from measurements (schema-reference.md, "Indexes chosen in step 4"): the address range of a node
        # (a section of text, which editions have text in a ref) and reading order within a structure (first
        # section of each work, first segment of a version, a whole version in order).
        indexes = [
            models.Index(fields=["node", "address_numbers"], name="placement_node_address"),
            models.Index(fields=["structure", "ordinal"], name="placement_structure_ordinal"),
        ]


class Edition(models.Model):
    edition_id = models.AutoField(primary_key=True)
    edition_key = models.TextField(
        db_comment="the edition-identity key: actualLanguage|versionTitle[|work=...|family=...]"
    )
    title = models.TextField(db_comment="versionTitle; not unique with language (owner decisions)")
    language = models.TextField(db_comment="actualLanguage")
    language_family_name = models.TextField(
        null=True, db_comment="Mongo languageFamilyName where not derivable; null = derived"
    )
    title_he = models.TextField(null=True)
    short_title = models.TextField(null=True)
    short_title_he = models.TextField(null=True)
    direction = models.TextField(null=True, db_comment="rtl or ltr")
    license = models.TextField(null=True)
    origin_url = models.TextField(null=True, db_comment="versionSource")
    origin_url_he = models.TextField(null=True, db_comment="63 versions")
    purchase_url = models.TextField(null=True)
    purchase_image_url = models.TextField(null=True)
    description = models.TextField(null=True)
    description_he = models.TextField(null=True)
    is_digitized_by_sefaria = models.BooleanField(null=True)
    dibbur_hamatchil_close = models.TextField(
        null=True, db_comment="text closing the bold dibbur hamatchil; null uses the default"
    )
    dibbur_hamatchil_separator = models.TextField(null=True, db_comment="text after the bold; null uses the default")

    class Meta:
        db_table = "edition"
        constraints = [
            models.UniqueConstraint(fields=["edition_key"], name="edition_edition_key_key"),
            models.CheckConstraint(condition=one_of("direction", ("rtl", "ltr")), name="edition_direction_check"),
        ]


class EditionWork(models.Model):
    pk = models.CompositePrimaryKey("edition_id", "work_id")
    edition = models.ForeignKey(Edition, models.CASCADE, db_index=False, related_name="edition_works")
    work = models.ForeignKey("Work", models.CASCADE, related_name="edition_works")
    public_id = models.TextField(
        db_default=new_public_id(), db_comment="the Mongo version id; shown by version_status_api"
    )
    is_primary_edition = models.BooleanField(default=False, db_default=False, db_comment="at least one per work")
    priority = NumericField(null=True, db_comment="site setting")
    is_locked = models.BooleanField(default=False, db_default=False, db_comment="site setting, status = locked")
    is_original_language = models.BooleanField(
        null=True,
        db_comment="the work's language of composition, not a translation; API isSource; differs per work",
    )
    creation_method = models.TextField(null=True, db_comment="8 versions")
    has_manual_citation_links = models.BooleanField(null=True)
    origin_url = models.TextField(null=True, db_comment="override, null means the edition value")
    purchase_url = models.TextField(null=True, db_comment="override")
    purchase_image_url = models.TextField(null=True, db_comment="override")
    description = models.TextField(null=True, db_comment="override")
    description_he = models.TextField(null=True, db_comment="override")
    title_he = models.TextField(null=True, db_comment="override")
    license = models.TextField(null=True, db_comment="override")
    is_digitized_by_sefaria = models.BooleanField(null=True, db_comment="override")
    short_title = models.TextField(null=True, db_comment="override")
    origin_url_he = models.TextField(null=True, db_comment="override")
    short_title_he = models.TextField(null=True, db_comment="override")
    dibbur_hamatchil_close = models.TextField(
        null=True, db_comment="override of the edition's dibbur hamatchil pair for this work; null inherits"
    )
    dibbur_hamatchil_separator = models.TextField(
        null=True, db_comment="override, set together with dibbur_hamatchil_close; null inherits"
    )

    class Meta:
        db_table = "edition_work"
        constraints = [
            models.UniqueConstraint(fields=["public_id"], name="edition_work_public_id_key"),
            models.CheckConstraint(
                condition=models.Q(dibbur_hamatchil_close__isnull=True, dibbur_hamatchil_separator__isnull=True)
                | models.Q(dibbur_hamatchil_close__isnull=False, dibbur_hamatchil_separator__isnull=False),
                name="edition_work_dh_pair_both_or_neither",
            ),
        ]


class ChunkEdition(models.Model):
    pk = models.CompositePrimaryKey("chunk_id", "edition_id")
    chunk = models.ForeignKey(Chunk, models.CASCADE, db_index=False, related_name="chunk_editions")
    edition = models.ForeignKey(Edition, models.CASCADE, related_name="chunk_editions")
    string_ids = ArrayField(models.IntegerField(), db_comment="STRING ids in order; not checked against STRING")
    string_separator = models.TextField(null=True)

    class Meta:
        db_table = "chunk_edition"


class String(models.Model):
    string_id = models.AutoField(primary_key=True)
    plain_text = models.TextField(db_comment="plain text without markup; the body when dibbur_hamatchil is set")
    dibbur_hamatchil = models.TextField(null=True, db_comment="dibbur hamatchil as plain text; null when not split")
    raw_html = models.TextField(null=True, db_comment="fallback when markup does not round-trip")

    class Meta:
        db_table = "string"


class StringStyle(models.Model):
    string_style_id = models.BigAutoField(primary_key=True)
    string = models.ForeignKey(String, models.CASCADE, related_name="styles")
    char_start = models.IntegerField()
    char_end = models.IntegerField(db_comment="equals char_start for line_break and image")
    position = models.IntegerField(db_comment="document order")
    depth = models.IntegerField(db_comment="nesting level")
    style = models.TextField(db_comment="semantic: bold, italic, direction, css_class, raw_run...")
    html_attrs = models.JSONField(
        null=True, db_comment="image src and alt; dir value; the verbatim class of a css_class row"
    )
    tag_raw = models.TextField(null=True, db_comment="source tag when not the canonical one, e.g. strong, em, B")
    html_attrs_raw = models.TextField(
        null=True, db_comment="source attribute text when not canonical; the source run for raw_run"
    )
    is_unclosed = models.BooleanField(default=False, db_default=False, db_comment="tag never closed in the source")

    class Meta:
        db_table = "string_style"
        constraints = [
            models.CheckConstraint(
                condition=~Q(style__in=list(POINT_STYLES)) | Q(char_end=F("char_start")),
                name="string_style_point_styles_check",
            )
        ]


class StringFootnote(models.Model):
    string_footnote_id = models.BigAutoField(primary_key=True)
    string = models.ForeignKey(String, models.CASCADE, related_name="footnotes")
    char_start = models.IntegerField()
    position = models.IntegerField()
    depth = models.IntegerField()
    marker_label = models.TextField(null=True, db_comment="stored as written, often not a digit; null for a body only")
    body_string = models.OneToOneField(
        String,
        models.PROTECT,
        null=True,
        related_name="footnote_of",
        db_comment="the note text, a STRING of its own; null for a marker only",
    )
    html_attrs_raw = models.TextField(
        null=True, db_comment="source attributes when not canonical, e.g. class endFootnote"
    )

    class Meta:
        db_table = "string_footnote"
        constraints = [
            models.CheckConstraint(
                condition=~Q(marker_label__isnull=True, body_string__isnull=True),
                name="string_footnote_marker_or_body",
            )
        ]


class StringMarker(models.Model):
    string_marker_id = models.BigAutoField(primary_key=True)
    string = models.ForeignKey(String, models.CASCADE, related_name="markers")
    char_start = models.IntegerField()
    char_end = models.IntegerField(db_comment="equals char_start for a point")
    position = models.IntegerField()
    depth = models.IntegerField()
    kind = models.TextField(db_comment="commentator, page_break, citation")
    target_chunk = models.ForeignKey(
        Chunk, models.PROTECT, null=True, related_name="+", db_comment="citation target, at most one"
    )
    target_anchor = models.ForeignKey(
        "Anchor", models.PROTECT, null=True, related_name="+", db_comment="citation target, at most one"
    )
    marker_data = models.JSONField(null=True, db_comment="commentator and order and label")
    html_attrs_raw = models.TextField(null=True)

    class Meta:
        db_table = "string_marker"
        constraints = [
            models.CheckConstraint(condition=one_of("kind", STRING_MARKER_KINDS), name="string_marker_kind_check"),
            models.CheckConstraint(
                condition=at_most_one("target_chunk", "target_anchor"), name="string_marker_at_most_one_target"
            ),
            models.CheckConstraint(
                condition=Q(kind="citation") | Q(target_chunk__isnull=True, target_anchor__isnull=True),
                name="string_marker_target_only_for_citation",
            ),
        ]


class ChunkEditionHistory(models.Model):
    chunk_edition_history_id = models.BigAutoField(primary_key=True)
    chunk = models.ForeignKey(Chunk, models.PROTECT, related_name="+")
    edition = models.ForeignKey(Edition, models.PROTECT, related_name="+")
    string_ids = ArrayField(models.IntegerField(), null=True, db_comment="null on legacy rows")
    valid_from = models.DateTimeField()
    valid_to = models.DateTimeField(null=True, db_comment="null while current")
    user_id = models.IntegerField(null=True, db_comment="Django auth user id; no foreign key (users live elsewhere)")
    operation = models.TextField(db_comment="add, edit or revert; today's rev_type")
    change_method = models.TextField(null=True)
    message = models.TextField(null=True)
    legacy_revert_patch = models.TextField(null=True, db_comment="legacy rows only")

    class Meta:
        db_table = "chunk_edition_history"
        constraints = [
            models.CheckConstraint(
                condition=one_of("operation", ("add", "edit", "revert")), name="chunk_edition_history_operation_check"
            ),
            models.UniqueConstraint(
                fields=["chunk", "edition"],
                condition=Q(valid_to__isnull=True),
                name="chunk_edition_history_one_current",
            ),
        ]


class ChangeLog(models.Model):
    change_log_id = models.BigAutoField(primary_key=True)
    entity_type = models.TextField(db_comment="index, link, note, category, term, topic, lexicon entry...")
    entity_key = models.TextField(db_comment="public_id where the entity has one, else row id; title on legacy rows")
    user_id = models.IntegerField(null=True, db_comment="Django auth user id; no foreign key")
    changed_at = models.DateTimeField()
    operation = models.TextField(db_comment="add, edit or delete")
    change_method = models.TextField(null=True)
    old_values = models.JSONField(null=True)
    new_values = models.JSONField(null=True)

    class Meta:
        db_table = "change_log"
        constraints = [
            models.CheckConstraint(
                condition=one_of("operation", ("add", "edit", "delete")), name="change_log_operation_check"
            )
        ]
