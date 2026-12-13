"""Experiment: `chunk_edition_html`, the MongoDB segment string per chunk-edition (text_model/models/experiment.py,
docs/text-data-model/reports/plain_string_read_experiment.md). Separable: migrating back to 0010 drops it, and
nothing else depends on it.

The foreign key to chunk_edition (composite, ON DELETE CASCADE) is added in SQL: Django has no foreign key to a
composite primary key. Cascading keeps every loader that deletes chunk-editions (a rerun of a work) working unchanged.
"""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("text_model", "0010_placement_read_indexes"),
    ]

    operations = [
        migrations.CreateModel(
            name="ChunkEditionHtml",
            fields=[
                (
                    "pk",
                    models.CompositePrimaryKey(
                        "chunk_id", "edition_id", blank=True, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("chunk_id", models.IntegerField()),
                ("edition_id", models.IntegerField()),
                ("html", models.TextField(db_comment="the MongoDB segment string, byte for byte")),
            ],
            options={
                "db_table": "chunk_edition_html",
                "db_table_comment": "experiment: MongoDB segment strings per chunk-edition (plain_string_read_experiment.md)",
            },
        ),
        migrations.RunSQL(
            "ALTER TABLE chunk_edition_html ADD CONSTRAINT chunk_edition_html_chunk_edition_fk "
            "FOREIGN KEY (chunk_id, edition_id) REFERENCES chunk_edition (chunk_id, edition_id) ON DELETE CASCADE",
            "ALTER TABLE chunk_edition_html DROP CONSTRAINT chunk_edition_html_chunk_edition_fk",
        ),
    ]
