#!/usr/bin/env bash
# Proves a chart change leaves what is already deployed alone: renders the chart at <base-ref> and at HEAD for each
# environment with that environment's values (as shipped: the auth service on in all three) and fails on any difference that is not in the
# inline allow-list below. Prints every allowed difference it saw, so a reviewer reads them.
#
# Differences that arise on every render (the randAlphaNum redeploy string) are normalised first; the base is rendered
# twice and must match itself after normalising, which proves nothing else varies.
#
# Usage (from anywhere inside the repository): bash helm-chart/sefaria/tests/render_diff_vs_base.sh <base-ref>
# Needs helm, git, python3 and PyYAML. Both renders use the HEAD chart's env values; the base chart ignores keys it lacks.
set -euo pipefail

BASE_REF="${1:?usage: render_diff_vs_base.sh <base-ref>}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
git -C "$ROOT" rev-parse --verify --quiet "$BASE_REF^{commit}" >/dev/null || { echo "unknown ref: $BASE_REF"; exit 2; }
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

mkdir -p "$TMP/base"
git -C "$ROOT" archive "$BASE_REF" helm-chart/sefaria | tar -x -C "$TMP/base"
echo "base: $BASE_REF ($(git -C "$ROOT" rev-parse --short "$BASE_REF")), head: $(git -C "$ROOT" rev-parse --short HEAD) plus the working tree"

for env in staging preprod prod; do
  python3 - "$ROOT/envs/$env/helmrelease.yaml" "$TMP/$env.values.yaml" "$env" <<'PY'
import sys, yaml
release = next(d for d in yaml.safe_load_all(open(sys.argv[1])) if d and d.get("kind") == "HelmRelease")
# Keep in step with SHIPPED_ENABLED in auth_service_render_test.py. Staging went first (Yotam, 2026-11-18); preprod and
# prod are on in their env files from 2026-11-24, taking effect as each promotion reaches its branch.
shipped = {"staging": True, "preprod": True, "prod": True}[sys.argv[3]]
assert release["spec"]["values"]["authService"]["enabled"] is shipped, f"{sys.argv[3]} must ship authService.enabled {shipped}"
values = release["spec"].get("values", {})
# On master the preprod and prod env files carry no auth image tag (a release writes it on that env's branch), and the
# chart refuses to render the auth service on without one; use the same placeholder as auth_service_render_test.py.
auth = values.get("authService") or {}
if auth.get("enabled") and not (auth.get("image") or {}).get("tag"):
    auth.setdefault("image", {})["tag"] = "render-test"
yaml.safe_dump(values, open(sys.argv[2], "w"))
PY
  helm template "$env" "$TMP/base/helm-chart/sefaria" -f "$TMP/$env.values.yaml" > "$TMP/$env.base.yaml"
  helm template "$env" "$TMP/base/helm-chart/sefaria" -f "$TMP/$env.values.yaml" > "$TMP/$env.base2.yaml"
  helm template "$env" "$ROOT/helm-chart/sefaria" -f "$TMP/$env.values.yaml" > "$TMP/$env.head.yaml"
done

python3 - "$TMP" <<'PY'
import difflib, re, sys, yaml

tmp = sys.argv[1]
ENVS = ("staging", "preprod", "prod")

# Allow-list: (name, environments, kind, metadata.name regex, regex a changed line must match).
# Blank lines count as part of a change in an allowed object.
BLANK = r"\s*"
RULES = [
    ("gunicorn logger", ENVS, "ConfigMap", r"^gunicorn-config-",
     rf"({BLANK}|\s*#.*|\s*try:|\s*except Exception:|\s*pass|\s*if os\.path\.exists\(.*\):|\s*logger_class = .*)"),
    ("DEVELOPER_SETTINGS_* entries", ENVS, "ConfigMap", r"^local-settings-",
     rf"({BLANK}|\s*DEVELOPER_SETTINGS_(ENABLED|STAFF_ONLY)\b.*)"),
    ("TEST_MAILBOX_ENABLED entry", ENVS, "ConfigMap", r"^local-settings-",
     rf"({BLANK}|\s*TEST_MAILBOX_ENABLED: \"False\")"),
    ("POWERED_BY_SUBMISSION_EMAIL entry", ENVS, "ConfigMap", r"^local-settings-",
     rf"({BLANK}|\s*POWERED_BY_SUBMISSION_EMAIL: \"[^\"]*\")"),
    ("SALESFORCE_DEVELOPER_SYNC_ENABLED entry", ENVS, "ConfigMap", r"^local-settings-",
     rf"({BLANK}|\s*SALESFORCE_DEVELOPER_SYNC_ENABLED\b.*)"),
    ("staging Salesforce sync CronJob", ("staging",), "CronJob", r"^sefariastaging-salesforce-developer-sync$", r".*"),
    ("vector_db connect_timeout", ENVS, "ConfigMap", r"^local-settings-file-",
     rf"({BLANK}|\s*# (Fail fast when pgvector is unreachable|for the OS TCP connect timeout).*|\s*'OPTIONS': \{{'connect_timeout': 3\}},)"),
    ("auth-service help URL", ENVS, "Deployment", r"-auth-service$",
     rf"({BLANK}|\s*value: \"https://developers\.sefaria\.org/[^\"]*\")"),
    ("nginx log_format and scrub maps", ENVS, "ConfigMap", r"^nginx-conf-",
     rf"({BLANK}|\s*#.*|\s*map \$\S+ \$(uri_scrub_\d|referer_scrub_\d|uri_key_\d|referer_key_\d|request_uri_scrubbed|referer_scrubbed) \{{"
     r"|\s*\"~\*.*\" .*;|\s*default \$(request_uri|http_referer|uri_scrub_\d|referer_scrub_\d|uri_key_\d|referer_key_\d);|\s*\}|\s*log_format structured .*)"),
    ("staging sync-postgres CronJob", ("staging",), "CronJob", r"sync-postgres", r".*"),
    # Not in the plan's list: one comment line in the ClientTrafficPolicy, a no-op for Kubernetes.
    ("ClientTrafficPolicy comment", ENVS, "ClientTrafficPolicy", r".*", rf"({BLANK}|\s*# Port 80 still serves the site here.*)"),
    # Only where nginx.disableScraping is on; not prod, so the header showing up there still fails.
    ("non-prod X-Robots-Tag noindex", ("staging", "preprod"), "ConfigMap", r"^nginx-conf-",
     rf"({BLANK}|\s*#.*|\s*add_header X-Robots-Tag \"noindex, nofollow\" always;)"),
    # Prod only: staging and preprod serve "Disallow: /", and any change to that still fails.
    # A bare "Disallow: /" is allowed because the AI-training group has one; this check sees lines, not
    # groups, so it can't tell that one from a "Disallow: /" under "User-agent: *". Review such a diff by eye.
    ("robots.txt crawler rules", ("prod",), "ConfigMap", r"^robots-txt-",
     rf"({BLANK}|\s*#.*|\s*Disallow: /\S*|\s*Allow: /\S+|\s*User-agent: [\w-]+|\s*Crawl-delay: 2"
     r"|\s*Sitemap: https://www\.sefaria\.org(\.il)?/static/sitemaps/(en|he)/sitemapindex\.xml)"),
    # Only what the shared home page needs. Loosening its cookie or country conditions could serve one reader's page to
    # another, so review a change to those by eye.
    ("Varnish shared home page", ENVS, "ConfigMap", r"-varnish-config-\d+$",
     rf"({BLANK}|\s*#.*|\s*\}}|\s*\}} else \{{|\s*return \((hash|deliver|abandon)\);"
     r"|\s*unset req\.http\.(X-Shared-Page|Cookie|Accept-Language);"
     r"|\s*if \(\(req\.method == \"GET\" \|\| req\.method == \"HEAD\"\) && req\.url == \"/texts\" &&"
     r"|\s*!req\.http\.X-Session-ID &&|\s*req\.http\.Cookie !~ \"[^\"]*\" &&"
     r"|\s*\(+req\.http\.Host !?~ \"[^\"]*\" && req\.http\.CF-IPCountry [!=]= \"IL\"\)( \|\||\)\) \{)"
     r"|\s*if \(req\.http\.CF-IPCountry != \"IL\"\) \{|\s*set req\.http\.CF-IPCountry = \"US\";"
     r"|\s*if \(req\.http\.User-Agent ~ \"Mobi\" && req\.http\.User-Agent !~ \"iPad\"\) \{"
     r"|\s*set req\.http\.X-Shared-Page = \"(mobile|desktop)\";|\s*set req\.http\.User-Agent = \"Mozilla/5\.0 [^\"]*\";"
     r"|\s*if \((req|bereq)\.http\.X-Shared-Page\) \{|\s*hash_data\(req\.http\.(Host|X-Shared-Page)\);"
     r"|\s*if \((beresp\.http\.Set-Cookie|beresp\.status == 200 && !beresp\.http\.X-Rendered-On-Client|bereq\.is_bgfetch)\) \{"
     r"|\s*set beresp\.(ttl = (1|10|60)s|grace = (0s|10m)|uncacheable = true);)"),
]


def normalise(text):
    # randAlphaNum 8 in the Rollout env: differs on every render.
    return re.sub(r"(name: randomstringtoforceredeployments\n\s+value: )\S+", r"\1RANDOM", text)


def objects(text):
    found = {}
    for doc in re.split(r"^---\n", normalise(text), flags=re.M):
        if not doc.strip():
            continue
        data = yaml.safe_load(doc) or {}
        found[(data.get("kind"), data.get("metadata", {}).get("name"))] = doc
    return found


failures = []
for env in ENVS:
    base, base2, head = (objects(open(f"{tmp}/{env}.{n}.yaml").read()) for n in ("base", "base2", "head"))
    if base != base2:
        failures.append(f"{env}: the base render differs from itself after normalising; extend normalise()")
        continue
    print(f"== {env}: {len(base)} objects at base, {len(head)} at head")
    seen = {}
    for key in sorted(set(base) | set(head), key=str):
        kind, name = key
        if base.get(key) == head.get(key):
            continue
        changed = []
        if key not in base or key not in head:
            changed.append(("+" if key in head else "-", f"<whole object {'added' if key in head else 'removed'}>"))
            lines = (head.get(key) or base.get(key)).split("\n")
            changed = [("+" if key in head else "-", l) for l in lines]
        else:
            for l in difflib.unified_diff(base[key].split("\n"), head[key].split("\n"), lineterm="", n=0):
                if l[0] in "+-" and not l.startswith(("+++", "---")):
                    changed.append((l[0], l[1:]))
        for sign, line in changed:
            rule = next((r for r in RULES if env in r[1] and r[2] == kind and re.search(r[3], name or "")
                         and re.fullmatch(r[4], line)), None)
            if rule:
                seen.setdefault((rule[0], kind, name), []).append((sign, line))
            else:
                failures.append(f"{env}: {kind}/{name}: unallowed change {sign}{line[:160]}")
    for (rule, kind, name), lines in seen.items():
        shown = [(s, l) for s, l in lines if l.strip()]
        print(f"  allowed [{rule}] {kind}/{name}: {len(shown)} changed lines")
        for sign, line in shown[:6]:
            print(f"    {sign}{line.strip()[:110]}")
        if len(shown) > 6:
            print(f"    ... {len(shown) - 6} more")

if failures:
    print("\nFAIL: renders differ from the base outside the allow-list:")
    for f in failures[:40]:
        print("  " + f)
    sys.exit(1)
print("\nrender_diff_vs_base: ok (only allow-listed differences)")
PY
