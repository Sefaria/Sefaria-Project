"""
Create the second sample experiment `sample_saved_place` (READER_EXPERIMENTS_ARCHITECTURE.md, phase 2): "Mark my place", which keeps
one value per reader through the data routes. A draft, so only staff can enter it until someone sets it live in Django admin. It
stores data, so it needs an account. Never overwrites a row that already exists; reverse does nothing.
"""

from django.db import migrations

SLUG = "sample_saved_place"


def create_sample(apps, schema_editor):
    Experiment = apps.get_model("experiments", "Experiment")
    Experiment.objects.get_or_create(
        slug=SLUG,
        defaults={
            "status": "draft",  # never live from a migration
            "kind": "builtin",
            "requires_signin": True,
            "stores_data": True,
            "start_path": "/Genesis.1",
            "owner_name": "Sefaria Labs",
            "owner_email": "labs@example.org",  # placeholder (a reserved, non-deliverable domain); set the real address in admin
            "title_en": "Mark my place",
            "title_he": "סימון המקום שלי",
            "pitch_en": "Mark where you stopped reading and come back to it on any device.",
            "pitch_he": "סמנו היכן הפסקתם לקרוא וחזרו לשם מכל מכשיר.",
            "description_en": "Adds a side panel with one button: Mark my place here. Go there brings you back, on this browser or another one.",
            "description_he": "מוסיף לוח צדדי עם כפתור אחד: סמנו את המקום שלי כאן. 'מעבר למקום' מחזיר אתכם לשם, בדפדפן הזה או באחר.",
            "data_notice_en": "Saves one value on your account: the section you marked and when. Deleted when the experiment ends or your account is deleted.",
            "data_notice_he": "שומר ערך אחד בחשבון שלכם: הפרק שסימנתם ומתי. נמחק כשהניסוי מסתיים או כשהחשבון נמחק.",
        },
    )


class Migration(migrations.Migration):
    dependencies = [
        ("experiments", "0002_sample_reading_time"),
    ]

    operations = [
        migrations.RunPython(create_sample, migrations.RunPython.noop),
    ]
