"""An index for the links read path of step 4 (domain `links`), chosen from measurements (schema-reference.md section
9, "Indexes chosen in step 4 (links)", has the before / after numbers):

* `anchor (structure_id, ordinal_range)` GiST (btree_gist): the range and section anchors of a structure that overlap
  a ref's ordinals. Ordinals are numbered per structure (every structure's start at the same base), so the existing
  GiST on `ordinal_range` alone matches the overlapping anchors of every structure (5,252 rows for `Berakhot 2a`, of
  which 20 are in its structure) and the planner falls back to a sequential scan of `anchor`.
"""

from django.contrib.postgres.indexes import GistIndex
from django.contrib.postgres.operations import BtreeGistExtension
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("text_model", "0012_markup_statistics_placement_indexes"),
    ]

    operations = [
        BtreeGistExtension(),
        migrations.AddIndex(
            model_name="anchor",
            index=GistIndex(fields=["structure", "ordinal_range"], name="anchor_structure_ordinal_gist"),
        ),
    ]
