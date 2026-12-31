"""`chunk_edition_html` becomes the stored rendering of each chunk-edition (complete-model.md Decided 65): derived
data that text reads serve, kept by every text write and checked by `manage.py check_rendered_text`.

* The foreign key to chunk_edition gains ON UPDATE CASCADE: a version that moves to another edition moves its
  chunk-editions by updating `edition_id` (write_versions.move_work_edition), and the stored rendering follows.
* The comments say what the table holds now. The rows themselves are rewritten by `check_rendered_text --repair`
  (169,014 rows held MongoDB's dash form of a dibbur hamatchil that the reader renders bold).
"""

from django.db import migrations, models

FK = "chunk_edition_html_chunk_edition_fk"
ADD = (
    f"ALTER TABLE chunk_edition_html ADD CONSTRAINT {FK} FOREIGN KEY (chunk_id, edition_id) "
    "REFERENCES chunk_edition (chunk_id, edition_id) ON DELETE CASCADE"
)


class Migration(migrations.Migration):
    dependencies = [
        ("text_model", "0020_offsets_stale"),
    ]

    operations = [
        migrations.RunSQL(
            [f"ALTER TABLE chunk_edition_html DROP CONSTRAINT {FK}", ADD + " ON UPDATE CASCADE"],
            [f"ALTER TABLE chunk_edition_html DROP CONSTRAINT {FK}", ADD],
        ),
        migrations.AlterField(
            model_name="chunkeditionhtml",
            name="html",
            field=models.TextField(db_comment="the rendered HTML of the chunk-edition (derived: Decided 65)"),
        ),
        migrations.AlterModelTableComment(
            name="chunkeditionhtml",
            table_comment="derived: the rendered HTML string of each chunk-edition (Decided 65); check_rendered_text",
        ),
    ]
