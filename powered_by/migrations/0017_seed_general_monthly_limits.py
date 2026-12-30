"""
Gives each API tier its general monthly limit: the api_tier_meter_limit row with meter "general", which counts
every keyed API request of a project, next to the limits of the metered products. The numbers are inlined so this
migration stays frozen if the tiers change later. It uses get_or_create, so a row someone has customised is never
overwritten, and it skips a tier that does not exist.

Reverse is a no-op: the rows are additive, older code ignores them, and deleting them would lose customised numbers.
"""

from django.db import migrations

GENERAL_METER = "general"
GENERAL_MONTHLY_PER_PROJECT = {
    "developer": 1000000,
    "partner": 10000000,
    "mcp": 10000000,
    "internal": 300000000,
}


def seed_general_limits(apps, using):
    ApiTier = apps.get_model("powered_by", "ApiTier")
    ApiTierMeterLimit = apps.get_model("powered_by", "ApiTierMeterLimit")
    for slug, monthly in GENERAL_MONTHLY_PER_PROJECT.items():
        if ApiTier.objects.using(using).filter(id=slug).exists():
            ApiTierMeterLimit.objects.using(using).get_or_create(
                tier_id=slug,
                meter=GENERAL_METER,
                defaults={"monthly_per_project": monthly},
            )


def seed_general_monthly_limits(apps, schema_editor):
    seed_general_limits(apps, using=schema_editor.connection.alias)


class Migration(migrations.Migration):
    dependencies = [
        ("powered_by", "0016_salesforce_sync"),
    ]

    operations = [
        migrations.RunPython(seed_general_monthly_limits, migrations.RunPython.noop),
    ]
