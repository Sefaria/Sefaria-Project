"""Drop `anchor (ordinal_range)` GiST (`anchor_ordinal_range_gist`, 13 MB), unused since migration 0013.

Ordinals are numbered per structure, so every query on ordinal ranges names the structure too and is served by
`anchor (structure_id, ordinal_range)` (migration 0013): the links read path (`REF_LINKS_SQL`, `ENDS_STARTING_IN_SQL`),
the topics read path, the links checker. The loaders look anchors up by id, node or chunks, never by ordinal range.
Measured with `EXPLAIN ANALYZE` with and without it, 2026-11-27 (reports/read_performance_round1.md, item 7): the
same plans, on the composite index, before and after.
"""

from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("text_model", "0016_link_end_detail_offsets_not_converted"),
    ]

    operations = [
        migrations.RemoveIndex(model_name="anchor", name="anchor_ordinal_range_gist"),
    ]
