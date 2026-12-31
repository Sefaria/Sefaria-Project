"""Derived tables (complete-model.md section 7): never the source of truth.

Created as plain tables for now. Whether each stays a table, becomes a materialized view or lives in memory is a step 4
decision made from measured queries."""

from django.contrib.postgres.fields import ArrayField
from django.db import models

from text_model.fields import NumericField

DERIVED_COMMENT = "Derived (section 7); plain table for now, step 4 decides table vs materialized view"


class TextAvailability(models.Model):
    pk = models.CompositePrimaryKey("node_id", "language")
    node = models.ForeignKey("Node", models.CASCADE, db_index=False, related_name="+")
    language = models.TextField()
    available_counts = ArrayField(models.IntegerField(), null=True, db_comment="per depth")
    edition_count = models.IntegerField(null=True)

    class Meta:
        db_table = "text_availability"
        db_table_comment = DERIVED_COMMENT


class ChunkStat(models.Model):
    chunk = models.OneToOneField("Chunk", models.CASCADE, primary_key=True, related_name="stat")
    page_sheet_rank = NumericField(null=True)

    class Meta:
        db_table = "chunk_stat"
        db_table_comment = DERIVED_COMMENT


class TopicStat(models.Model):
    topic = models.OneToOneField("Topic", models.CASCADE, primary_key=True, related_name="stat")
    num_text_links = models.IntegerField(null=True, db_comment="links to library text; API numSources")
    num_sheet_links = models.IntegerField(null=True, db_comment="links to sheets; API numSourceSheets")

    class Meta:
        db_table = "topic_stat"
        db_table_comment = DERIVED_COMMENT
