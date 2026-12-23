"""Indexes for the lookup of targets kept as written (`resource_target.unresolved_ref`) by the prefix of their ref, which
the old `/api/related` runs once per resource kind (schema-reference.md section 9):

* `external_resource (kind, external_resource_id)`: the resources of one kind, joined to their targets by id. `kind`
  had no index, so a small kind (media, guide) was found by reading all external resources.
* `resource_target (unresolved_ref text_pattern_ops) WHERE unresolved_ref IS NOT NULL`: a prefix LIKE becomes a range of
  this index in any collation. The plain index of 0018 serves it only in a database with the C collation.

The index of 0018 (`resource_target_unresolved`) is dropped: the new one has the same rows and also serves equality and
`IS NOT NULL`. Only `<` / `>` and ORDER BY in the database's collation would need the old one, and no statement uses
them on this column. The new index is created first, so the lookup is never without one.
"""

from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):
    dependencies = [
        ("text_model", "0023_word_form_lookup_primary_and_form_indexes"),
    ]

    operations = [
        migrations.AddIndex(
            model_name="externalresource",
            index=models.Index(fields=["kind", "external_resource_id"], name="external_resource_kind"),
        ),
        migrations.AddIndex(
            model_name="resourcetarget",
            index=models.Index(
                fields=["unresolved_ref"],
                name="resource_target_unres_pattern",
                opclasses=["text_pattern_ops"],
                condition=Q(unresolved_ref__isnull=False),
            ),
        ),
        migrations.RemoveIndex(model_name="resourcetarget", name="resource_target_unresolved"),
    ]
