"""
Migration 0017 gives every API tier its general monthly limit. The autouse tier fixture in conftest.py seeds
the same rows before every test, so a plain assertion on the rows cannot tell whether 0017 does anything.
These tests remove the general rows first (the state of a database that has not run 0017), then apply 0017
through the migration executor and check what it creates and what it leaves alone.
"""

from unittest import skipUnless

from django.db import connection

from powered_by.tests.migration_api_project_backfill_test import MigrationTestCase

BEFORE = ("powered_by", "0016_salesforce_sync")
AFTER = ("powered_by", "0017_seed_general_monthly_limits")
EXPECTED = {"developer": 1000000, "partner": 10000000, "mcp": 10000000, "internal": 300000000}


@skipUnless(connection.vendor == "postgresql", "the migration test base needs PostgreSQL")
class SeedGeneralMonthlyLimitsMigrationTest(MigrationTestCase):
    def migrate_to_a_database_without_general_limits(self):
        apps = self.migrate(BEFORE)
        ApiTierMeterLimit = apps.get_model("powered_by", "ApiTierMeterLimit")
        ApiTierMeterLimit.objects.filter(meter="general").delete()
        self.assertFalse(ApiTierMeterLimit.objects.filter(meter="general").exists())
        return apps

    def general_limits(self, apps):
        rows = apps.get_model("powered_by", "ApiTierMeterLimit").objects.filter(meter="general")
        return {row.tier_id: row.monthly_per_project for row in rows}

    def test_0017_creates_a_general_limit_for_every_tier(self):
        self.migrate_to_a_database_without_general_limits()

        apps = self.migrate(AFTER)

        self.assertEqual(self.general_limits(apps), EXPECTED)

    def test_0017_does_not_overwrite_a_customized_limit(self):
        apps = self.migrate_to_a_database_without_general_limits()
        ApiTierMeterLimit = apps.get_model("powered_by", "ApiTierMeterLimit")
        ApiTierMeterLimit.objects.create(tier_id="developer", meter="general", monthly_per_project=11)

        apps = self.migrate(AFTER)

        self.assertEqual(self.general_limits(apps), {**EXPECTED, "developer": 11})

    def test_0017_skips_a_missing_tier(self):
        apps = self.migrate_to_a_database_without_general_limits()
        apps.get_model("powered_by", "ApiTier").objects.filter(id="mcp").delete()

        apps = self.migrate(AFTER)

        self.assertFalse(apps.get_model("powered_by", "ApiTier").objects.filter(id="mcp").exists())
        self.assertEqual(self.general_limits(apps), {slug: n for slug, n in EXPECTED.items() if slug != "mcp"})
