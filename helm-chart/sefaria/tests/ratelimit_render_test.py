#!/usr/bin/env python3
"""
Renders the auth rate-limit BackendTrafficPolicy and checks its four rules: order, one shared counter per caller,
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


def rules(p):
    return p["spec"]["rateLimit"]["global"]["rules"]


def tier_regex(rule):
    for h in rule["clientSelectors"][0].get("headers", []):
        if h["name"] == "x-sefaria-tier":
            return h["value"]
    return None


def check_order(rs):
    assert len(rs) == 4, f"expected 4 rules, got {len(rs)}"
    r1, r2, r3, r4 = rs
    assert r1["limit"]["unit"] == "Minute" and r1["limit"]["fromMetadata"]["key"] == "limit_minute", "rule 1"
    assert r2["limit"]["unit"] == "Month" and r2["limit"]["fromMetadata"]["key"] == "limit_month_semantic", "rule 2"
    for r, n in ((r3, 3), (r4, 4)):
        assert "sourceCIDR" in r["clientSelectors"][0], f"rule {n} is per client IP"
        assert r["limit"]["unit"] == "Minute", f"rule {n} unit"
    assert tier_regex(r3) == "^(anonymous|embed)$", "rule 3 is the anonymous tier"
    assert tier_regex(r4) == "^[a-z][a-z0-9_-]*$", "rule 4 is the malformed tier"


def main():
    p = policy()
    rs = rules(p)
    check_order(rs)
    assert all(r.get("shared") is True for r in rs), "every rule must be shared"
    for o in p["spec"].get("responseOverride", []):
        codes = [c.get("value") for c in o.get("match", {}).get("statusCodes", [])]
        assert 429 not in codes, "no responseOverride for 429 (it drops Envoy's Retry-After and x-ratelimit headers)"
    assert lua_429_entries(), "EnvoyExtensionPolicy has the 429 Lua rewrite when rate limiting is on"
    assert not lua_429_entries("authService.rateLimit.enabled=false"), "no 429 Lua rewrite when rate limiting is off"
    assert all("shadowMode" not in r for r in rs), "no shadowMode by default"
    assert all("xRateLimitHeaders" not in r for r in rs), "no xRateLimitHeaders by default"

    shadow = rules(policy("authService.rateLimit.shadowMode=true"))
    check_order(shadow)
    assert all(r.get("shadowMode") is True for r in shadow), "shadowMode true on every rule"

    hdr = rules(policy("authService.rateLimit.headers=true"))
    with_hdr = [r for r in hdr if "xRateLimitHeaders" in r]
    assert with_hdr, "xRateLimitHeaders present when headers=true"

    print("OK: ratelimit render test")


if __name__ == "__main__":
    try:
        main()
    except AssertionError as e:
        print(f"FAIL: {e}")
        sys.exit(1)
