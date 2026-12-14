"""A partial index for the topics / resources read path of step 4 (schema-reference.md section 9, "Indexes chosen in
step 4 (topics, resources, lexicon)", has the before / after numbers):

* `resource_target (unresolved_ref) WHERE unresolved_ref IS NOT NULL` (3,424 rows): a ref finds the targets kept as
  written (no text at load) by their written prefix. Without it every ref-topic link, guide, manuscript-page or media
  lookup by ref read all 1.08M targets (or all external resources of the kind).
"""

from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):
    dependencies = [
        ("text_model", "0017_drop_anchor_ordinal_range_gist"),
    ]

    operations = [
        migrations.AddIndex(
            model_name="resourcetarget",
            index=models.Index(
                fields=["unresolved_ref"], name="resource_target_unresolved", condition=Q(unresolved_ref__isnull=False)
            ),
        ),
    ]
