"""Owner rulings of 2026-11-27, second round (complete-model.md, Decided 52):

* An alternative-structure entry stores what the editor wrote: `reference_node.target_node_id` (now required) and the
  displayed `start_address` / `end_address` at the depth the ref was written; the chunk range becomes the derived,
  resolved part (null when the range has no text). Existing rows are carried over with the addresses of their chunk
  range (segment level), so the table stays consistent until the refnodes loader rewrites it with the written depth.
* `work.has_error_margin`: Mongo `hasErrorMargin`, stored (it is editorial, not derivable). Filled by the works loader.
* `term_translation.name_en` / `name_he` are dropped: they duplicated the primary TITLE rows of the translation.
"""

import django.contrib.postgres.fields
import django.db.models.deletion
from django.db import migrations, models

CARRY_OVER_SQL = """
UPDATE reference_node r
SET target_node_id = ps.node_id, start_address = ps.address_numbers, end_address = pe.address_numbers
FROM placement ps, placement pe
WHERE r.target_node_id IS NULL AND ps.chunk_id = r.start_chunk_id AND ps.structure_id = r.target_structure_id
  AND pe.chunk_id = r.end_chunk_id AND pe.structure_id = r.target_structure_id;
DELETE FROM reference_node WHERE target_node_id IS NULL;
SET CONSTRAINTS ALL IMMEDIATE;  -- run the deferred checks now: ALTER TABLE refuses a table with pending trigger events
"""


class Migration(migrations.Migration):
    dependencies = [
        ("text_model", "0007_ruling_columns_2026_11_27"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="referencenode",
            name="reference_node_range_or_whole_node",
        ),
        migrations.RemoveField(
            model_name="termtranslation",
            name="name_en",
        ),
        migrations.RemoveField(
            model_name="termtranslation",
            name="name_he",
        ),
        migrations.AddField(
            model_name="referencenode",
            name="end_address",
            field=django.contrib.postgres.fields.ArrayField(
                base_field=models.IntegerField(),
                db_comment="the written ref's end, the same length as start_address",
                null=True,
            ),
        ),
        migrations.AddField(
            model_name="referencenode",
            name="start_address",
            field=django.contrib.postgres.fields.ArrayField(
                base_field=models.IntegerField(),
                db_comment="the written ref's start: displayed address numbers at the depth it was written (null: the "
                "whole target node); with end_address, the data of the entry",
                null=True,
            ),
        ),
        migrations.AddField(
            model_name="work",
            name="has_error_margin",
            field=models.BooleanField(
                db_comment="Mongo hasErrorMargin verbatim (null when absent): the composition date is approximate, "
                "shown with 'c.'; editorial, not derivable from the date range (20 works disagree with that rule)",
                null=True,
            ),
        ),
        migrations.AlterField(
            model_name="referencenode",
            name="end_chunk",
            field=models.ForeignKey(
                db_comment="resolved range, derived; null when the range has no text",
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="text_model.chunk",
            ),
        ),
        migrations.AlterField(
            model_name="referencenode",
            name="start_chunk",
            field=models.ForeignKey(
                db_comment="resolved range, derived from the target and addresses (and the start-only and "
                "named-section rulings); null when the range has no text",
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="text_model.chunk",
            ),
        ),
        migrations.RunSQL(CARRY_OVER_SQL, reverse_sql=migrations.RunSQL.noop),
        migrations.AlterField(
            model_name="referencenode",
            name="target_node",
            field=models.ForeignKey(
                db_comment="the node the written ref names; with null addresses, the whole node (98 schema, 77 "
                "jagged-array)",
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="text_model.node",
            ),
        ),
        migrations.AddConstraint(
            model_name="referencenode",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(("end_chunk__isnull", True), ("start_chunk__isnull", True)),
                    models.Q(("end_chunk__isnull", False), ("start_chunk__isnull", False)),
                    _connector="OR",
                ),
                name="reference_node_chunk_range_both_or_neither",
            ),
        ),
        migrations.AddConstraint(
            model_name="referencenode",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(("end_address__isnull", True), ("start_address__isnull", True)),
                    models.Q(
                        ("end_address__isnull", False),
                        ("end_address__len", models.F("start_address__len")),
                        ("start_address__isnull", False),
                        ("start_address__len__gte", 1),
                    ),
                    _connector="OR",
                ),
                name="reference_node_address_pair",
            ),
        ),
    ]
