from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("text_model", "0005_later_phase")]

    operations = [
        migrations.AddField(
            model_name="jaggedarraynode",
            name="index_offsets_by_depth",
            field=models.JSONField(
                db_comment="Mongo's index_offsets_by_depth verbatim (Decided 37): how far the displayed numbers of a "
                "level start above 1; null when the node has none",
                null=True,
            ),
        ),
    ]
