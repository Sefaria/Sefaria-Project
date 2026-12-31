"""LATER PHASE (complete-model.md section 6.3, blue tables): migrated after the main cutover.

Their DDL is in migration 0005_later_phase only, so `migrate text_model 0004` builds the main model without them.
USER_HISTORY and USER_LAST_PLACE belong to the separate user-history phase (Decided items 31 and 47); their shape here
follows the doc's non-binding sketch."""

from django.contrib.postgres.fields import ArrayField
from django.db import models
from django.db.models import Func, Q, Value

from ._helpers import exactly_one, new_public_id, one_of

LATER_PHASE_COMMENT = "LATER PHASE (section 6.3): migrated after the main cutover"


class CalendarEntry(models.Model):
    calendar_entry_id = models.AutoField(primary_key=True)
    calendar = models.TextField(db_comment="dafyomi, daily_rambam, parshiot...")
    reading_date = models.DateField()
    position = models.IntegerField(null=True, db_comment="order of refs on one date")
    role = models.TextField(null=True, db_comment="main, aliyah or haftara")
    chunk = models.ForeignKey(
        "Chunk", models.PROTECT, null=True, related_name="+", db_comment="exactly one target or unresolved_ref"
    )
    anchor = models.ForeignKey(
        "Anchor", models.PROTECT, null=True, related_name="+", db_comment="exactly one target or unresolved_ref"
    )
    unresolved_ref = models.TextField(null=True)
    display_en = models.TextField(null=True)
    display_he = models.TextField(null=True)
    calendar_fields = models.JSONField(null=True, db_comment="parasha name and other per-calendar fields")

    class Meta:
        db_table = "calendar_entry"
        db_table_comment = LATER_PHASE_COMMENT
        constraints = [
            models.CheckConstraint(
                condition=exactly_one("chunk", "anchor", "unresolved_ref"), name="calendar_entry_exactly_one_target"
            ),
            models.CheckConstraint(
                condition=one_of("role", ("main", "aliyah", "haftara")), name="calendar_entry_role_check"
            ),
        ]


class UserHistory(models.Model):
    """Hash-partitioned by user_id. The DDL is hand-written in migration 0005 (Django cannot declare partitions)."""

    pk = models.CompositePrimaryKey("user_history_id", "user_id")
    user_history_id = models.BigIntegerField(
        db_default=Func(
            Value("user_history_user_history_id_seq"), function="nextval", output_field=models.BigIntegerField()
        ),
        db_comment="with user_id, the partition key",
    )
    user_id = models.IntegerField()
    start_chunk = models.ForeignKey(
        "Chunk", models.PROTECT, null=True, related_name="+", db_comment="range pointer, no ANCHOR row"
    )
    end_chunk = models.ForeignKey(
        "Chunk",
        models.PROTECT,
        null=True,
        related_name="+",
        db_comment="equals start for one segment, as for every new plain read",
    )
    work = models.ForeignKey("Work", models.PROTECT, null=True, related_name="+")
    edition_en = models.ForeignKey("Edition", models.PROTECT, null=True, related_name="+")
    edition_he = models.ForeignKey("Edition", models.PROTECT, null=True, related_name="+")
    sheet_id = models.IntegerField(null=True, db_comment="sheet rows, no chunk")
    read_at = models.DateTimeField(null=True)
    received_at = models.DateTimeField(null=True)
    is_saved = models.BooleanField(null=True)
    is_unsaved = models.BooleanField(null=True)
    is_side_panel = models.BooleanField(null=True)
    language = models.TextField(null=True)
    num_times_read = models.IntegerField(null=True)

    class Meta:
        db_table = "user_history"
        db_table_comment = LATER_PHASE_COMMENT
        constraints = [
            models.CheckConstraint(
                condition=Q(sheet_id__isnull=False, start_chunk__isnull=True, end_chunk__isnull=True)
                | Q(sheet_id__isnull=True, start_chunk__isnull=False, end_chunk__isnull=False),
                name="user_history_sheet_or_chunk_range",
            )
        ]


class UserLastPlace(models.Model):
    pk = models.CompositePrimaryKey("user_id", "work_id")
    user_id = models.IntegerField()
    work = models.ForeignKey("Work", models.CASCADE, related_name="+")
    chunk = models.ForeignKey(
        "Chunk", models.PROTECT, related_name="+", db_comment="the last segment read; always one chunk"
    )
    edition_en = models.ForeignKey("Edition", models.PROTECT, null=True, related_name="+")
    edition_he = models.ForeignKey("Edition", models.PROTECT, null=True, related_name="+")
    read_at = models.DateTimeField(db_comment="the newest read wins")
    received_at = models.DateTimeField(null=True)
    user_history_id = models.BigIntegerField(
        null=True,
        db_comment="with user_id, the USER_HISTORY row of this read (composite foreign key, migration 0005)",
    )
    language = models.TextField(null=True, db_comment="nullable")

    class Meta:
        db_table = "user_last_place"
        db_table_comment = LATER_PHASE_COMMENT
        indexes = [models.Index(fields=["user_id", "-read_at"], name="ulp_user_read_at_idx")]


class GlobalNotification(models.Model):
    global_notification_id = models.AutoField(primary_key=True)
    public_id = models.TextField(db_default=new_public_id(), db_comment="served as _id; notifications.global_id")
    type = models.TextField(db_comment="index, version or general")
    work = models.ForeignKey("Work", models.PROTECT, null=True, related_name="+")
    edition = models.ForeignKey("Edition", models.PROTECT, null=True, related_name="+")
    content = models.JSONField(null=True)
    posted_at = models.DateTimeField(null=True)

    class Meta:
        db_table = "global_notification"
        db_table_comment = LATER_PHASE_COMMENT
        constraints = [
            models.UniqueConstraint(fields=["public_id"], name="global_notification_public_id_key"),
            models.CheckConstraint(
                condition=one_of("type", ("index", "version", "general")), name="global_notification_type_check"
            ),
        ]


class WordForm(models.Model):
    word_form_id = models.AutoField(primary_key=True)
    form = models.TextField()
    consonantal_form = models.TextField(null=True, db_comment="consonantal form")
    generated_by = models.TextField(null=True)
    attested_chunk_ids = ArrayField(
        models.IntegerField(), null=True, db_comment="attested in, checked by trigger against CHUNK"
    )

    class Meta:
        db_table = "word_form"
        db_table_comment = LATER_PHASE_COMMENT
        # the dictionary lookup (`/api/tm/words`) finds a word by its form as written and by its consonants
        indexes = [
            models.Index(fields=["form"], name="word_form_form"),
            models.Index(fields=["consonantal_form"], name="word_form_consonantal_form"),
        ]


class WordFormLookup(models.Model):
    pk = models.CompositePrimaryKey("word_form_id", "lexicon_entry_id")
    word_form = models.ForeignKey(WordForm, models.CASCADE, db_index=False, related_name="lookups")
    lexicon_entry = models.ForeignKey("LexiconEntry", models.CASCADE, related_name="word_form_lookups")
    is_primary = models.BooleanField(
        default=False,
        db_default=False,
        db_comment="the lookup is marked primary (MongoDB `lookups.primary`): its entries are listed first",
    )

    class Meta:
        db_table = "word_form_lookup"
        db_table_comment = LATER_PHASE_COMMENT + "; no key in the diagram, primary key (word_form_id, lexicon_entry_id)"
