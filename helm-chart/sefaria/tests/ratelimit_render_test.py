#!/usr/bin/env python3
"""
Renders the auth rate-limit BackendTrafficPolicy and checks its five rules: order, one shared counter per caller,
no 429 responseOverride (Envoy keeps its computed Retry-After; the body is a Lua rewrite), shadowMode only when asked, rate-limit headers only when asked.

Needs helm and PyYAML. Run from the repository root: python3 helm-chart/sefaria/tests/ratelimit_render_test.py
"""

import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
CHART = ROOT / "helm-chart" / "sefaria"
BASE = [
    "authService.enabled=true",
    "authService.image.tag=x",
    "authService.rateLimit.enabled=true",
]


def policy(*extra):
    cmd = ["helm", "template", "t", str(CHART)]
    for v in BASE + list(extra):
        cmd += ["--set", v]
    out = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout
    docs = [d for d in yaml.safe_load_all(out) if d]
    found = [
        d for d in docs if d.get("kind") == "BackendTrafficPolicy" and d["metadata"]["name"].endswith("-auth-ratelimit")
    ]
    assert len(found) == 1, f"expected one auth-ratelimit policy, got {len(found)}"
    return found[0]


def lua_429_entries(*extra):
    cmd = ["helm", "template", "t", str(CHART)]
    for v in BASE + list(extra):
        cmd += ["--set", v]
    out = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout
    docs = [d for d in yaml.safe_load_all(out) if d]
    eps = [d for d in docs if d.get("kind") == "EnvoyExtensionPolicy"]
    assert len(eps) == 1, f"expected one EnvoyExtensionPolicy, got {len(eps)}"
    help_url = yaml.safe_load((CHART / "values.yaml").read_text())["authService"]["helpURL"]
    return [
        e
        for e in eps[0]["spec"]["lua"]
        if "envoy_on_response" in e["inline"] and '"rate_limited"' in e["inline"] and help_url in e["inline"]
    ]


def render(*extra):
    cmd = ["helm", "template", "t", str(CHART)]
    for v in BASE + list(extra):
        cmd += ["--set", v]
    out = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout
    return [d for d in yaml.safe_load_all(out) if d]


def selects_429(match):
    """True if a responseOverride statusCodes entry can select 429 (a value or a range)."""
    if "value" in match and int(match["value"]) == 429:
        return True
    rng = match.get("range")
    return bool(rng) and int(rng["start"]) <= 429 <= int(rng["end"])


def rules(p):
    return p["spec"]["rateLimit"]["global"]["rules"]


def tier_regex(rule):
    for h in rule["clientSelectors"][0].get("headers", []):
        if h["name"] == "x-sefaria-tier":
            return h["value"]
    return None


KEYED_TIER = {"name": "x-sefaria-tier", "type": "RegularExpression", "value": "^(anonymous|embed)$", "invert": True}
PROJECT = {"name": "x-sefaria-project", "type": "Distinct"}
API_PATH = {"type": "PathPrefix", "value": "/api/"}
PER_IP = {"type": "Distinct", "value": "0.0.0.0/0"}

# Counter keys include the rule index, so the selectors of each position are pinned exactly.
SELECTORS = [
    {"headers": [KEYED_TIER, PROJECT]},
    {"headers": [KEYED_TIER, {"name": "x-sefaria-meter", "type": "Exact", "value": "semantic"}, PROJECT]},
    {
        "headers": [{"name": "x-sefaria-tier", "type": "RegularExpression", "value": "^(anonymous|embed)$"}],
        "path": API_PATH,
        "sourceCIDR": PER_IP,
    },
    {
        "headers": [
            {"name": "x-sefaria-tier", "type": "RegularExpression", "value": "^[a-z][a-z0-9_-]*$", "invert": True}
        ],
        "path": API_PATH,
        "sourceCIDR": PER_IP,
    },
    {"headers": [KEYED_TIER, PROJECT], "path": API_PATH},
]


def check_order(rs, shadow=False):
    assert len(rs) == 5, f"expected 5 rules, got {len(rs)}"
    for i, (r, want) in enumerate(zip(rs, SELECTORS), start=1):
        assert r["clientSelectors"] == [want], f"rule {i} selectors: {r['clientSelectors']}"
    r1, r2, r3, r4, r5 = rs
    assert r5["limit"]["unit"] == "Month", "rule 5"
    if shadow:
        assert "fromMetadata" not in r5["limit"], "no fromMetadata on rule 5 in shadow"
    else:
        assert r5["limit"]["fromMetadata"] == {
            "namespace": "envoy.filters.http.ext_authz",
            "key": "limit_month_general",
        }, "rule 5 limit_month_general"
    assert r1["limit"]["unit"] == "Minute", "rule 1"
    assert r2["limit"]["unit"] == "Month", "rule 2"
    if shadow:
        assert "fromMetadata" not in r1["limit"] and "fromMetadata" not in r2["limit"], "no fromMetadata in shadow"
    else:
        assert r1["limit"]["fromMetadata"]["key"] == "limit_minute", "rule 1 limit_minute"
        assert r2["limit"]["fromMetadata"]["key"] == "limit_month_semantic", "rule 2 limit_month_semantic"
    for r, n in ((r3, 3), (r4, 4)):
        assert "sourceCIDR" in r["clientSelectors"][0], f"rule {n} is per client IP"
        assert r["limit"]["unit"] == "Minute", f"rule {n} unit"
    assert tier_regex(r3) == "^(anonymous|embed)$", "rule 3 is the anonymous tier"
    assert tier_regex(r4) == "^[a-z][a-z0-9_-]*$", "rule 4 is the malformed tier"


def main():
    p = policy()
    rs = rules(p)
    check_order(rs)
    values = yaml.safe_load((CHART / "values.yaml").read_text())["authService"]
    assert "general" not in values["meters"], "general is not a meter: it would insert a rule at position 2"
    try:
        policy("authService.meters.general[0]=/api/texts")
    except subprocess.CalledProcessError as e:
        assert "authService.meters.general is reserved" in e.stderr, e.stderr
    else:
        raise AssertionError("a meter named general must not render")
    assert rs[4]["limit"]["requests"] == values["rateLimit"]["defaults"]["generalMonthlyPerProject"], (
        "rule 5 fallback limit"
    )
    assert all(r.get("shared") is True for r in rs), "every rule must be shared"
    for o in p["spec"].get("responseOverride", []):
        for c in o.get("match", {}).get("statusCodes", []):
            assert not selects_429(c), (
                "no responseOverride may match 429 (it drops Envoy's Retry-After and x-ratelimit headers)"
            )
    lua = lua_429_entries()
    assert lua, "EnvoyExtensionPolicy has the 429 Lua rewrite when rate limiting is on"
    for e in lua:
        text = e["inline"]
        assert '== "429"' in text, "Lua rewrite checks the 429 status"
        assert '"retry-after"' in text, "Lua rewrite checks retry-after"
        assert "b:length() == 0" in text, "Lua rewrite checks for an empty body (the gateway's own reply)"
        assert "Retry-After header" in text and "developers@sefaria.org" in text, (
            "429 body tells the caller when to retry and whom to ask about limits"
        )
    assert not lua_429_entries("authService.rateLimit.enabled=false"), "no 429 Lua rewrite when rate limiting is off"
    assert all("shadowMode" not in r for r in rs), "no shadowMode by default"
    assert all("xRateLimitHeaders" not in r for r in rs), "no xRateLimitHeaders by default"

    shadow = rules(policy("authService.rateLimit.shadowMode=true"))
    check_order(shadow, shadow=True)
    assert all(r.get("shadowMode") is True for r in shadow), "shadowMode true on every rule"
    rl_values = yaml.safe_load((CHART / "values.yaml").read_text())["authService"]["rateLimit"]
    assert shadow[0]["limit"]["requests"] == rl_values["shadowKeyedPerMinute"], "keyed per-minute shadow limit"
    assert shadow[1]["limit"]["requests"] == rl_values["shadowKeyedMonthly"], "keyed monthly shadow limit"
    assert shadow[4]["limit"]["requests"] == rl_values["shadowKeyedGeneralMonthly"], "keyed general shadow limit"

    hdr = rules(policy("authService.rateLimit.headers=true"))
    # The template puts the headers on the per-minute rules only; the monthly meter rule (limit unit Month) has none.
    per_minute = [r for r in hdr if r["limit"]["unit"] == "Minute"]
    assert len(per_minute) == 3 and all(r.get("xRateLimitHeaders") == "DraftVersion03" for r in per_minute), (
        "xRateLimitHeaders == DraftVersion03 on every per-minute rule when headers=true"
    )
    assert all("xRateLimitHeaders" not in r for r in hdr if r["limit"]["unit"] == "Month"), (
        "no headers on the monthly rule"
    )

    sh = rules(policy("authService.rateLimit.shadowMode=true", "authService.rateLimit.headers=true"))
    assert all(r.get("shared") is True for r in sh), "every rule must stay shared with shadowMode and headers on"

    splash = policy("keda.enabled=true", "keda.splash.enabled=true")
    overrides = splash["spec"].get("responseOverride", [])
    splash_codes = [c for o in overrides for c in o.get("match", {}).get("statusCodes", [])]
    assert any(int(c.get("value", 0)) in (502, 503) for c in splash_codes), "the 502/503 splash entry is still present"
    assert not any(selects_429(c) for c in splash_codes), "no responseOverride may select 429 with the splash on"

    off = render("authService.rateLimit.enabled=false")
    assert not [
        d for d in off if d.get("kind") == "BackendTrafficPolicy" and d["metadata"]["name"].endswith("-auth-ratelimit")
    ], "no auth-ratelimit BackendTrafficPolicy when rate limiting is off"
    for d in off:
        if d.get("kind") == "EnvoyExtensionPolicy":
            assert not any("envoy_on_response" in e["inline"] for e in d["spec"]["lua"]), (
                "no envoy_on_response when off"
            )

    check_usage_settings()
    print("OK: ratelimit render test")


def local_settings(*extra):
    found = [
        d
        for d in render(*extra)
        if d.get("kind") == "ConfigMap" and d["metadata"]["name"].startswith("local-settings-") and "DEBUG" in d["data"]
    ]
    assert len(found) == 1, f"expected one local-settings ConfigMap, got {len(found)}"
    return found[0]["data"]


def check_usage_settings():
    """Django reads the counters of the policy above, so its domain and rule indexes must be the rendered ones."""
    assert not any(k.startswith("RATE_LIMIT_") for k in local_settings()), "no usage settings without a Redis URL"
    data = local_settings("authService.rateLimit.usageRedisUrl=redis://rl:6379")
    p = policy()
    rs = rules(p)
    assert data["RATE_LIMIT_DOMAIN"] == f"{p['metadata'].get('namespace', 'default')}/{p['metadata']['name']}", (
        "RATE_LIMIT_DOMAIN is the policy's namespace/name"
    )
    general = int(data["RATE_LIMIT_GENERAL_RULE"])
    assert rs[general]["clientSelectors"] == [SELECTORS[4]], "RATE_LIMIT_GENERAL_RULE is the general monthly rule"
    meters = dict(e.split("=") for e in data["RATE_LIMIT_METER_RULES"].split(","))
    assert meters == {"semantic": "1"}, data["RATE_LIMIT_METER_RULES"]
    assert rs[1]["clientSelectors"] == [SELECTORS[1]], "the semantic rule is index 1"
    assert data["RATE_LIMIT_CALENDAR_MONTH"] == "false", "30-day blocks unless calendarMonth is on"
    on = local_settings(
        "authService.rateLimit.usageRedisUrl=redis://rl:6379", "authService.rateLimit.calendarMonth=true"
    )
    assert on["RATE_LIMIT_CALENDAR_MONTH"] == "true", "calendarMonth passes through"
    off = local_settings("authService.rateLimit.usageRedisUrl=redis://rl:6379", "authService.rateLimit.enabled=false")
    assert not any(k.startswith("RATE_LIMIT_") for k in off), "no usage settings when rate limiting is off"


if __name__ == "__main__":
    try:
        main()
    except AssertionError as e:
        print(f"FAIL: {e}")
        sys.exit(1)
