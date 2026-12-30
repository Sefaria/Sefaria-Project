"""
Monthly usage read from the gateway's rate-limit Redis: the window, the counter keys envoyproxy/ratelimit writes for
the chart's rules, and what Developer Settings gets back.
"""

from datetime import UTC, datetime
from types import SimpleNamespace

import redis
from django.test import SimpleTestCase, override_settings

from powered_by import api_usage

from .developer_api_test import DeveloperApiTestCase

DOMAIN = "default/prod-auth-ratelimit"
USAGE_SETTINGS = {
    "RATE_LIMIT_REDIS_URL": "redis://rl:6379",
    "RATE_LIMIT_DOMAIN": DOMAIN,
    "RATE_LIMIT_GENERAL_RULE": "4",
    "RATE_LIMIT_METER_RULES": "semantic=1",
    "RATE_LIMIT_CALENDAR_MONTH": False,
    "RATE_LIMIT_CACHE_KEY_PREFIX": "",
}
NOW = datetime(2026, 12, 30, 12, 0, tzinfo=UTC)
# floor(NOW / 30 days) * 30 days, the 30-day block NOW falls in.
BLOCK_START = 1796256000


class FakeRedis:
    def __init__(self, values=None, error=None):
        self.values = values or {}
        self.error = error
        self.asked = []

    def mget(self, keys):
        if self.error:
            raise self.error
        self.asked += keys
        return [self.values.get(k) for k in keys]


def project(id, tier="developer"):
    return SimpleNamespace(id=id, tier_id=tier)


class WindowTest(SimpleTestCase):
    def test_a_month_is_a_30_day_block_from_the_epoch_by_default(self):
        start, reset = api_usage.window(NOW, calendar_month=False)
        self.assertEqual(int(start.timestamp()), BLOCK_START)
        self.assertEqual(int(start.timestamp()) % (30 * 86400), 0)
        self.assertEqual((reset - start).days, 30)
        self.assertTrue(start <= NOW < reset)
        self.assertEqual(reset, datetime(2027, 1, 2, tzinfo=UTC))

    def test_a_calendar_month_resets_on_the_first_in_utc(self):
        self.assertEqual(
            api_usage.window(NOW, calendar_month=True),
            (datetime(2026, 12, 1, tzinfo=UTC), datetime(2027, 1, 1, tzinfo=UTC)),
        )
        self.assertEqual(
            api_usage.window(datetime(2027, 2, 28, 23, 59, tzinfo=UTC), calendar_month=True),
            (datetime(2027, 2, 1, tzinfo=UTC), datetime(2027, 3, 1, tzinfo=UTC)),
        )


class CounterKeyTest(SimpleTestCase):
    def test_the_general_key_is_the_one_envoyproxy_ratelimit_writes_for_rule_5(self):
        start = datetime.fromtimestamp(BLOCK_START, UTC)
        key = api_usage.counter_key(DOMAIN, 4, api_usage.general_entries(4, "42"), start)
        self.assertEqual(
            key,
            "default/prod-auth-ratelimit_default/prod-auth-ratelimit/rule/4_default/prod-auth-ratelimit/rule/4_"
            "rule-4-match-0_rule-4-match-0_rule-4-match-1_42_rule-4-path_rule-4-path_1796256000",
        )

    def test_the_semantic_key_has_the_meter_match_before_the_project(self):
        start = datetime.fromtimestamp(BLOCK_START, UTC)
        key = api_usage.counter_key(DOMAIN, 1, api_usage.meter_entries(1, "42"), start, prefix="p:")
        self.assertEqual(
            key,
            "p:default/prod-auth-ratelimit_default/prod-auth-ratelimit/rule/1_default/prod-auth-ratelimit/rule/1_"
            "rule-1-match-0_rule-1-match-0_rule-1-match-1_rule-1-match-1_rule-1-match-2_42_1796256000",
        )


@override_settings(**USAGE_SETTINGS)
class UsageByProjectTest(SimpleTestCase):
    limits = {"developer": {"general": 1000000, "semantic": 100000, "unrendered": 5}}

    def test_each_limit_gets_its_counter_and_the_reset_date(self):
        general = api_usage.counter_key(
            DOMAIN, 4, api_usage.general_entries(4, "7"), datetime.fromtimestamp(BLOCK_START, UTC)
        )
        fake = FakeRedis({general: "1234"})
        usage = api_usage.usage_by_project([project(7)], self.limits, now=NOW, client=fake)
        self.assertEqual(
            usage,
            {
                "7": {
                    "general": {"used": 1234, "limit": 1000000, "resetsAt": "2027-01-02T00:00:00Z"},
                    "semantic": {"used": 0, "limit": 100000, "resetsAt": "2027-01-02T00:00:00Z"},
                }
            },
        )
        self.assertEqual(len(fake.asked), 2, "one read for both limits; a meter without a rule is not read")

    def test_a_tier_without_limit_rows_shows_nothing(self):
        self.assertEqual(
            api_usage.usage_by_project([project(7, "other")], self.limits, now=NOW, client=FakeRedis()), {}
        )

    def test_a_redis_error_shows_nothing_and_does_not_raise(self):
        fake = FakeRedis(error=redis.ConnectionError("down"))
        self.assertEqual(api_usage.usage_by_project([project(7)], self.limits, now=NOW, client=fake), {})

    @override_settings(RATE_LIMIT_REDIS_URL="")
    def test_off_without_a_redis_url(self):
        fake = FakeRedis()
        self.assertEqual(api_usage.usage_by_project([project(7)], self.limits, now=NOW, client=fake), {})
        self.assertEqual(fake.asked, [])

    @override_settings(RATE_LIMIT_CALENDAR_MONTH=True)
    def test_calendar_months_read_this_months_counter(self):
        start = int(datetime(2026, 12, 1, tzinfo=UTC).timestamp())
        general = api_usage.counter_key(
            DOMAIN, 4, api_usage.general_entries(4, "7"), datetime.fromtimestamp(start, UTC)
        )
        usage = api_usage.usage_by_project([project(7)], self.limits, now=NOW, client=FakeRedis({general: "9"}))
        self.assertEqual(usage["7"]["general"], {"used": 9, "limit": 1000000, "resetsAt": "2027-01-01T00:00:00Z"})


@override_settings(**USAGE_SETTINGS)
class DeveloperStateUsageTest(DeveloperApiTestCase):
    def test_the_state_carries_each_projects_usage(self):
        self.set_up_developer()
        created = self.create_project()
        fake = FakeRedis()
        original = api_usage._client
        api_usage._client = lambda: fake
        try:
            status, state = self.call("get", "state")
        finally:
            api_usage._client = original
        self.assertEqual(status, 200, state)
        got = next(p for p in state["projects"] if p["id"] == created["id"])
        self.assertIn("general", got["usage"])
        self.assertEqual(got["usage"]["general"]["used"], 0)
        self.assertEqual(got["usage"]["general"]["limit"], 1000000)
        self.assertTrue(any(created["id"] in k for k in fake.asked))

    @override_settings(RATE_LIMIT_REDIS_URL="")
    def test_no_usage_when_reading_is_off(self):
        self.set_up_developer()
        created = self.create_project()
        status, state = self.call("get", "state")
        got = next(p for p in state["projects"] if p["id"] == created["id"])
        self.assertNotIn("usage", got)
