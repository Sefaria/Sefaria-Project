"""Indexes for the text read paths of step 4, chosen from measurements (schema-reference.md, "Indexes chosen in step
4", has the before / after numbers):

* `placement (node_id, address_numbers)`: the placements of a node in an address range, i.e. a section of text in
  given editions and "which editions have text at this ref".
* `placement (structure_id, ordinal)`: placements of a structure in reading order, i.e. the first section of every
  work (the table of contents), the first segment of a version, a whole version in order.
"""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("text_model", "0009_text_availability_node"),
    ]

    operations = [
        migrations.AddIndex(
            model_name="placement",
            index=models.Index(fields=["node", "address_numbers"], name="placement_node_address"),
        ),
        migrations.AddIndex(
            model_name="placement",
            index=models.Index(fields=["structure", "ordinal"], name="placement_structure_ordinal"),
        ),
    ]
