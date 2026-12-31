"""Planner statistics and placement indexes, from measurements (schema-reference.md section 9, "Statistics of the
markup tables" and "Indexes chosen in step 4"):

* `n_distinct` of `string_id` in the three markup tables. ANALYZE's sample put the distinct strings of `string_style`
  at 183,340 against 1,508,993 (`string_marker` 48,207 against 129,629; `string_footnote` 22.7% against 46.6% of its
  rows), so for a few thousand string ids the planner expected tens of rows per id and chose a parallel sequential
  scan of the whole table (2.3 s for 4,866 strings) over the `string_id` index. Set as a fraction of the rows (a
  negative `n_distinct`), so it holds as the tables grow; takes effect at the next ANALYZE, run here.
* `placement (node_id)` and `placement (structure_id)` are dropped: `placement (node_id, address_numbers)` and
  `placement (structure_id, ordinal)` (0010) lead with the same columns and serve every lookup and foreign-key check
  by node or structure alone as fast (loader selects and deletes, the ref resolver, first and last chunks, foreign-key
  checks of node and structure deletes; measured on a copy of the table), and the two indexes took 123 MB.
"""

from django.db import migrations, models

STATISTICS = (
    ("string_style", "string_id", -0.28),
    ("string_marker", "string_id", -0.24),
    ("string_footnote", "string_id", -0.47),
)

SET_SQL = (
    "\n".join(f"ALTER TABLE {t} ALTER COLUMN {c} SET (n_distinct = {v});" for t, c, v in STATISTICS)
    + "\n"
    + ("\n".join(f"ANALYZE {t};" for t, _, _ in STATISTICS))
)
RESET_SQL = "\n".join(f"ALTER TABLE {t} ALTER COLUMN {c} RESET (n_distinct);" for t, c, _ in STATISTICS)


class Migration(migrations.Migration):
    dependencies = [
        ("text_model", "0011_chunk_edition_html_experiment"),
    ]

    operations = [
        migrations.RunSQL(SET_SQL, RESET_SQL),
        # Django would drop and re-add the foreign keys around the index drop (a full validation of 3.6M rows under
        # an exclusive lock); only the indexes go, the constraints stay as they are
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.AlterField(
                    model_name="placement",
                    name=name,
                    field=models.ForeignKey(
                        db_index=False,
                        on_delete=models.deletion.CASCADE,
                        related_name="placements",
                        to=f"text_model.{name}",
                    ),
                )
                for name in ("node", "structure")
            ],
            database_operations=[
                migrations.RunSQL(
                    "DROP INDEX IF EXISTS placement_node_id_8ee36d66; DROP INDEX IF EXISTS placement_structure_id_62093ac4;",
                    "CREATE INDEX placement_node_id_8ee36d66 ON placement (node_id); "
                    "CREATE INDEX placement_structure_id_62093ac4 ON placement (structure_id);",
                )
            ],
        ),
    ]
