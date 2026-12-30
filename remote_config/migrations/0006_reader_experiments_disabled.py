"""
Create the remote config entry for the Reader Experiments kill switch (experiments/access.py may_enter), off, so admins find it in
the admin. Code treats a missing or unknown value as off too. Unlike the other entries, it is read straight from the database by
experiments/live.py (a 30-second cache per process), so a change reaches every web pod within 30 seconds without a restart.
"""

from django.db import migrations

KEY = "feature.reader.experiments.disabled"


def create_entry(apps, schema_editor):
    RemoteConfigEntry = apps.get_model("remote_config", "RemoteConfigEntry")
    # Never overwrite a value an admin already set.
    RemoteConfigEntry.objects.get_or_create(
        key=KEY,
        defaults={
            "raw_value": "0",
            "value_type": "bool",
            "description": (
                "Kill switch for every Reader Experiment: 1 refuses entry to all of them and the new reader ejects whoever is "
                "inside one. Reaches every web pod within 30 seconds; no restart needed."
            ),
            "is_active": True,
        },
    )


class Migration(migrations.Migration):
    dependencies = [
        ("remote_config", "0005_client_web_vitals"),
    ]

    operations = [
        # Reverse does nothing, so an admin's value is never deleted.
        migrations.RunPython(create_entry, migrations.RunPython.noop),
    ]
