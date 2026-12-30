"""
How much of its monthly limits each API project has used, read from the gateway's rate-limit Redis.

The gateway (Envoy Gateway's global rate limit, the BackendTrafficPolicy in helm-chart/sefaria/templates/gateway/
backendtrafficpolicy-auth.yaml) counts every keyed request in that Redis through the envoyproxy/ratelimit service.
Those counters are the only real-time record of usage, so Developer Settings reads them directly. This module only
reads: it never writes or deletes a counter.

A counter's key is built the way envoyproxy/ratelimit builds it (src/limiter/cache_key.go): the cache key prefix, the
domain, then each descriptor entry as key_value_, then the start of the window. Envoy Gateway makes the descriptors
of a shared rule (internal/xds/translator/ratelimit.go): the domain is "<policy namespace>/<policy name>", the first
entry is the rule's name "<domain>/rule/<index>" as key and value, then one entry per header match ("rule-<i>-match-<m>",
the header's value for a Distinct match), then "rule-<i>-path" for a path match. Rule indexes count from 0 in the
order the template renders them, which is why the chart passes them to Django rather than this module guessing.

A month is either a fixed 30-day block counted from the Unix epoch (the ratelimit default) or the calendar month in UTC
(USE_CALENDAR_MONTH_RATE_LIMIT on the ratelimit service). RATE_LIMIT_CALENDAR_MONTH must match the service, or the
keys read here are the wrong window's and every project shows nothing used.

Off unless RATE_LIMIT_REDIS_URL and RATE_LIMIT_DOMAIN are set. Any Redis error is logged and the page shows no usage;
it never fails the request.
"""

import logging
from datetime import UTC, datetime

import redis
from django.conf import settings

logger = logging.getLogger(__name__)

MONTH_SECONDS = 30 * 24 * 60 * 60
GENERAL = "general"
# Redis answers within a few milliseconds in the cluster; past this the page goes on without usage.
TIMEOUT_SECONDS = 0.3

_clients = {}


def window(now, calendar_month):
    """The start and end (the reset) of the monthly window holding now, both aware UTC datetimes."""
    now = now.astimezone(UTC)
    if calendar_month:
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        end = start.replace(year=start.year + 1, month=1) if start.month == 12 else start.replace(month=start.month + 1)
        return start, end
    epoch_start = (int(now.timestamp()) // MONTH_SECONDS) * MONTH_SECONDS
    return datetime.fromtimestamp(epoch_start, UTC), datetime.fromtimestamp(epoch_start + MONTH_SECONDS, UTC)


def general_entries(rule, project_id):
    """Descriptor entries of the general monthly rule: keyed tier, Distinct project, then the /api/ path prefix."""
    return [
        (f"rule-{rule}-match-0", f"rule-{rule}-match-0"),
        (f"rule-{rule}-match-1", project_id),
        (f"rule-{rule}-path", f"rule-{rule}-path"),
    ]


def meter_entries(rule, project_id):
    """Descriptor entries of a meter's monthly rule: keyed tier, the meter (Exact), then Distinct project."""
    return [
        (f"rule-{rule}-match-0", f"rule-{rule}-match-0"),
        (f"rule-{rule}-match-1", f"rule-{rule}-match-1"),
        (f"rule-{rule}-match-2", project_id),
    ]


def counter_key(domain, rule, entries, window_start, prefix=""):
    rule_name = f"{domain}/rule/{rule}"
    parts = [prefix + domain, rule_name, rule_name]
    for key, value in entries:
        parts += [key, value]
    parts.append(str(int(window_start.timestamp())))
    return "_".join(parts)


def rules():
    """{meter: rule index} for the monthly rules the chart renders, the general one included; empty when off."""
    found = {}
    general = getattr(settings, "RATE_LIMIT_GENERAL_RULE", "")
    if str(general).strip():
        found[GENERAL] = int(general)
    for entry in (getattr(settings, "RATE_LIMIT_METER_RULES", "") or "").split(","):
        name, _, index = entry.strip().partition("=")
        if name and index.strip():
            found[name.strip()] = int(index)
    return found


def enabled():
    return bool(getattr(settings, "RATE_LIMIT_REDIS_URL", "") and getattr(settings, "RATE_LIMIT_DOMAIN", ""))


def _client():
    url = settings.RATE_LIMIT_REDIS_URL
    if url not in _clients:
        _clients[url] = redis.Redis.from_url(
            url,
            socket_timeout=TIMEOUT_SECONDS,
            socket_connect_timeout=TIMEOUT_SECONDS,
            decode_responses=True,
        )
    return _clients[url]


def usage_by_project(projects, limits_by_tier, now=None, client=None):
    """
    {project id: {meter: {"used", "limit", "resetsAt"}}} for each project and each monthly limit its tier has and the
    chart renders a rule for. limits_by_tier is {tier id: {meter: monthly limit}}. A project with no counter yet has
    used 0. Empty when reading is off or Redis fails.
    """
    if not enabled() or not projects:
        return {}
    by_meter = rules()
    calendar_month = bool(getattr(settings, "RATE_LIMIT_CALENDAR_MONTH", False))
    start, reset = window(now or datetime.now(UTC), calendar_month)
    domain = settings.RATE_LIMIT_DOMAIN
    prefix = getattr(settings, "RATE_LIMIT_CACHE_KEY_PREFIX", "") or ""
    wanted = []
    for project in projects:
        project_id = str(project.id)
        for meter, limit in limits_by_tier.get(project.tier_id, {}).items():
            if meter not in by_meter:
                continue
            rule = by_meter[meter]
            entries = general_entries(rule, project_id) if meter == GENERAL else meter_entries(rule, project_id)
            wanted.append((project_id, meter, limit, counter_key(domain, rule, entries, start, prefix)))
    if not wanted:
        return {}
    try:
        values = (client or _client()).mget([w[3] for w in wanted])
    except redis.RedisError:
        logger.warning("api usage: could not read the rate-limit Redis", exc_info=True)
        return {}
    resets_at = reset.isoformat().replace("+00:00", "Z")
    usage = {}
    for (project_id, meter, limit, _key), value in zip(wanted, values):
        try:
            used = int(value) if value is not None else 0
        except (TypeError, ValueError):
            used = 0
        usage.setdefault(project_id, {})[meter] = {"used": used, "limit": limit, "resetsAt": resets_at}
    return usage
