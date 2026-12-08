"""
Create the sample experiment `sample_reading_time` (READER_EXPERIMENTS_ARCHITECTURE.md, phase 0) as a draft, so only staff can enter
it until someone sets it live in Django admin. Never overwrites a row that already exists; reverse does nothing.
"""

from django.db import migrations

SLUG = "sample_reading_time"


def create_sample(apps, schema_editor):
    Experiment = apps.get_model("experiments", "Experiment")
    Experiment.objects.get_or_create(
        slug=SLUG,
        defaults={
            "status": "draft",  # never live from a migration
            "kind": "builtin",
            "requires_signin": False,
            "stores_data": False,
            "owner_name": "Sefaria Labs",
            "owner_email": "labs@example.org",  # placeholder; set the real team address in admin
            "title_en": "Reading time",
            "title_he": "זמן קריאה",
            "pitch_en": "See how long the section you are reading takes to read.",
            "pitch_he": "כמה זמן לוקח לקרוא את הפרק שלפניכם.",
            "description_en": (
                "Adds a side panel that shows an estimated reading time for the section open in the reader. "
                "It only reads the text on your screen and stores nothing."
            ),
            "description_he": (
                "מוסיף לוח צדדי שמציג הערכה של זמן הקריאה של הפרק הפתוח בקורא. "
                "הניסוי קורא רק את הטקסט שעל המסך ואינו שומר דבר."
            ),
            "data_notice_en": "",
            "data_notice_he": "",
        },
    )


class Migration(migrations.Migration):
    dependencies = [
        ("experiments", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(create_sample, migrations.RunPython.noop),
    ]
