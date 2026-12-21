# Performance triage: sefaria.org is slow

How to work out why production is slow, and what to do about it. It's written for whoever is on call and for the
triage agent. Most of it comes from how Lev triaged slowness (2026-10-21) and from the related/Varnish investigation
in November 2026.

Every query below was run against production Datadog when this was written. Field names drift, so if a query
returns nothing, open one matching log or span and check its fields before deciding nothing happened.

## 1. Is it actually slow?

**Thresholds:** API p95 above **1 s** means users feel it. Around **0.2 s** is healthy. Short spikes happen every
day; what matters is a p95 that stays high for several minutes. If a Datadog alert brought you here, §7 says what
it measures.

**Where to look:**

- [GCP "Application health" dashboard](https://console.cloud.google.com/monitoring/dashboards/builder/13696499968715596401?project=production-deployment).
  Main chart: _API Response Time p95 (nginx)_.
  - The y axis is **log scale**, so a small visual jump is a big change.
- Datadog [Application Health Overview](https://us5.datadoghq.com/dashboard/9pv-g5r-6ay). Its p95 comes from
  Django traces (`p95:trace.django.request{service:web}`), not nginx, so it leaves out time spent in nginx and
  Varnish. **Set the `env` variable to `prod`**; it defaults to staging.

**Reading the charts:**

- **Stress often shows as a _drop_ in request count**, not a rise: the servers respond to fewer requests.
- **Web pods are capped at 2 CPU.** A pod at 2 is pinned.
- **Mongo is stressed at about 5 CPU.**
- **Mongo long-running query charts are plotted when a query _finishes_,** so they lag behind the stress.

## 2. Where is the time going?

The request path is **Cloudflare → Envoy → nginx → Varnish → gunicorn (Django, service `web`) → Mongo, Redis,
Postgres**. Find the first layer that's slow.

### Slow endpoints (APM)

In APM Trace Explorer, or with `aggregate_spans`:

```
service:web operation_name:django.request env:production
```

- **Which endpoints cost the most:** group by `resource_name`, sort by **sum of duration**, not count. Sum shows
  what is actually eating the workers.
- **Who is calling one endpoint:** group by `@http.useragent`, then by `@http.client_ip` and
  `@http.referrer_hostname`.
- **The slowest individual requests:** add a duration filter (`@duration:>3s`), sort by duration, and read
  `@http.url`.

### What one slow request did

Open the trace, or group its spans:

```
trace_id:<id>
```

Group by `operation_name` and `@db.mongodb.collection`, and compute count and sum of duration. Hundreds of
`pymongo.cmd` spans in one request means queries inside a loop (see N+1 under §5).

### Mongo slow queries (logs)

```
container_name:mongo "Slow query" @attr.durationMillis:>1000
```

[Open in Log Explorer](https://us5.datadoghq.com/logs?query=container_name%3Amongo%20%22Slow%20query%22%20%40attr.durationMillis%3A%3E1000&cols=host%2C%40attr.durationMillis%2C%40attr.ns%2C%40attr.planSummary%2C%40attr.keysExamined%2C%40attr.docsExamined%2C%40attr.nreturned&viz=stream&stream_sort=desc)
with the columns below. The link carries the query and columns itself, so it doesn't depend on a saved view.

Add these columns: `@attr.durationMillis`, `@attr.ns` (the collection), `@attr.planSummary`,
`@attr.keysExamined`, `@attr.docsExamined`, `@attr.nreturned`, `@attr.numYields`. Open an entry to see the full
command and filter. To read them:

| What you see                                                | What it means                                                                                   |
| ----------------------------------------------------------- | ----------------------------------------------------------------------------------------------- |
| `planSummary: COLLSCAN`                                     | No index is used: a missing index.                                                              |
| `docsExamined` much larger than `nreturned`                 | The index doesn't match the filter well.                                                        |
| `docsExamined` ≈ `nreturned`, both huge (tens of thousands) | The query is fine; the request asks for too much (e.g. links for a huge range). Fix the caller. |
| A filter with an `$in` of hundreds of values                | Usually a ref expanded to all its segments (e.g. a whole chapter of Psalms).                    |
| High `numYields`                                            | The query is long and keeps yielding to other operations; often a sign of load, not the cause.  |

Group by `@attr.ns` to see which collection is hurting. On 2026-11-16, most queries over 1 s were on
`sefaria.links`.

### Everything slower at once, traffic flat: a script or reindex

**Look at:** slow queries of any duration, grouped by collection, against the same hours a day earlier:

```
container_name:mongo "Slow query"
```

Group by `@attr.ns`. **Normal:** `sefaria.user_history` logs 10–30 slow queries per 30 minutes, and Mongo uses
about 2.3 cores. **Abnormal:** one collection at tens of times its usual count while request counts and the user-agent
mix (§4) haven't changed, and every endpoint slower by about the same factor.

**Then:** ask in the engineering channel who is running a script, migration or reindex, and look for a long-lived
shell in a tasks pod (`kubectl get pods -n default | grep tasks`, then `ps aux` inside). Stop or throttle the job;
latency recovers within minutes.

- On 2026-12-14 09:00–11:00 UTC an unthrottled one-off migration run from a tasks pod took `user_history` slow
  queries to about 1,000 per 30 minutes and Mongo from 2.3 to 3.9 cores. Every endpoint got about 5× slower
  (requests that missed Varnish averaged 424 ms, up from 87 ms). Rerun with a 5 s pause after every 1,000 writes,
  the same script didn't show on any chart. Batch and pause any script that writes to a collection the site reads.
- A manual Elasticsearch reindex does the same to search: on 2026-12-13 one took Elasticsearch p95 to 5 s.
- A process started by hand in a tasks pod dies when the deployment rolls or the autoscaler removes the node. A
  job that must finish needs to be resumable, or to run as a Kubernetes Job.

### Large responses (nginx)

```
service:production-nginx "upstream response is buffered" "/api/"
```

nginx writes a response to disk when it's too big for its buffers. Big API responses (whole books, long ranges)
show up here with the full request URL. Leave out `"/api/"` to also see big static files.

### Varnish

Production Varnish runs a single pod, and every restart empties the cache. Cloudflare doesn't cache `/api/`, so
until the cache refills, all API traffic goes to Django. Background, measurements and the sizing plan are on the
wiki page `areas/engineering/repos/sefaria-project/varnish-oom-sizing-and-gzip`.

**Health check.** Five charts in Metrics Explorer, over the last 2 days. Values are from 2026-12-15, with the
store at `malloc: "11776m"` under an 18Gi (19.33 GB) limit.

| Look at                                                                                                                            | Healthy                                                                                                                                                       | Unhealthy, and what to do                                                                                                                                                                                                                                                 |
| ---------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Restarts: `max:kubernetes.containers.restarts{kube_namespace:default,kube_container_name:varnish} by {pod_name}`                   | Flat at 0. A new `pod_name` starting at 0 is a rollout.                                                                                                       | A step up on the same pod: the container was killed and the cache is empty. Confirm `OOMKilled` with `kubectl describe` (below). Expect more load on Django and Mongo until the store refills; don't restart it again.                                                    |
| Memory: `max:kubernetes.memory.working_set{kube_namespace:default,kube_container_name:varnish}` against `kubernetes.memory.limits` | Flat at about 16 GB, 81–85% of the limit, once the store is full.                                                                                             | The memory monitor (24010935) warns from about 92% and alerts at 95%; the container was killed at 98% (19.0 GB) on 2026-12-09. Lower `varnish.tuning.malloc` (sizing rule below) before it is killed: a planned rollout also empties the cache, but at a time you choose. |
| Store: `max:varnish.sma.g_bytes{type:s0}`                                                                                          | Flat at 12.35 GB (full). Full is normal: Varnish evicts the least recently used objects, and `varnish.main.n_lru_nuked.count` is in the thousands per minute. | A climb from near zero: the cache was emptied and is refilling, which takes about 13 hours. `varnish.main.n_lru_limited.count` or `varnish.sma.c_fail.count` above 0: Varnish couldn't make room for an object.                                                           |
| Hit share: `sefaria.nginx.requests.by_client` by `apiclassification.varnishcache`, as `hit / (hit + miss)`                         | 26–34%.                                                                                                                                                       | 17–21% in the first hour after the cache empties, back above 25% within 3–4 hours. Low with a full store and no restart: look at what is missing (`varnishncsa`, below) and for a new client (§4).                                                                        |
| Threads: `max:varnish.main.threads{*}`                                                                                             | 300–900; up to 1,500 for an hour after the cache empties.                                                                                                     | Several thousand, or `varnish.main.threads_limited.count` above 0: requests are queueing on a slow backend (ceiling: `thread_pool_max` 5000 × 2 pools). Find the slow endpoint (§2, APM); Varnish isn't the cause.                                                        |

**Sizing rule.** The container's memory is the store plus Varnish's own memory outside it, which has measured
between 26% and 39% of the store (higher at traffic peaks). Keep `malloc` × 1.4 under 90% of the memory limit:
for 18Gi that is `11776m`. The older rule, `malloc` ≈ 75% of the request (`13056m`), ran at 87–97% of the limit
and was killed on 2026-12-09. The setting is `varnish.tuning.malloc` in `envs/prod/helmrelease.yaml`.

**In Datadog.** Varnish metrics come from the `metrics-exporter` sidecar under the `varnish.` prefix (added in
#4018). The list is `varnish.monitoring.datadog.metrics` in `helm-chart/sefaria/values.yaml`. The names below come
from that list; counters arrive in Datadog with a `.count` suffix (`varnish.main.cache_hit.count`), gauges
(`varnish.sma.g_bytes`, `varnish.sma.g_space`, `varnish.main.threads`, `varnish.main.n_object`) without. If a name
doesn't match, search `varnish.` in Metrics Explorer and fix it here.

| Question                           | Metric                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| ---------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Did it just restart (cache wiped)? | `kubernetes.containers.restarts` for the varnish container steps up (kill in place), or a new `pod_name` appears (rollout). `varnish.main.uptime`, `varnish.mgt.child_died` and `varnish.mgt.child_panic` didn't move for the 2026-12-09 kill; the `mgt` counters only show a Varnish child restarting inside a container that stays up. `varnish.sma.g_bytes` read wrong for about an hour after that kill, so use container memory to see the refill. |
| Is it about to be OOM-killed?      | `kubernetes.memory.working_set` for the varnish container against its limit. It sat at 94–99% of the limit before each kill in November 2026.                                                                                                                                                                                                                                                                                                           |
| Hit rate                           | `varnish.main.cache_hit` / (`cache_hit` + `cache_miss`); also `cache_hitmiss`, `cache_hitpass`, `s_pass`                                                                                                                                                                                                                                                                                                                                                |
| Is storage full?                   | `varnish.sma.g_bytes` and `varnish.sma.g_space` (tag `type:s0` for main storage, `type:transient` for Transient); rising `varnish.main.n_lru_nuked` means objects are evicted to make room                                                                                                                                                                                                                                                              |
| Can't make room?                   | `varnish.main.n_lru_limited`, `varnish.sma.c_fail`                                                                                                                                                                                                                                                                                                                                                                                                      |
| Backend trouble?                   | `varnish.backend.fail`; `varnish.main.req_dropped`, `varnish.main.threads_limited`                                                                                                                                                                                                                                                                                                                                                                      |

The settings that affect memory are in the Helm values: `varnish.gzipJson` (store JSON gzipped) and
`varnish.tuning.transient` (cap Transient storage). Both are off by default; `gzipJson` is on in preprod and
prod (`envs/*/helmrelease.yaml`, sc-49221). Every prod values change restarts Varnish and empties the cache.

**From inside the pod.** Use this when you need something the metrics don't have, such as which URLs miss the
cache (namespace `default`):

```bash
kubectl get pods -n default | grep varnish
kubectl describe pod <varnish-pod> -n default | grep -A8 -E "Last State|Limits|Requests|Restart Count"
kubectl exec -it <varnish-pod> -n default -- bash
```

Inside the pod, `varnishstat -1 -f <field>` shows any of the counters above. To see what's missing the cache,
log misses for a while. Use `nohup` and `timeout`, because an `exec` session can drop and leave the logger
running:

```bash
nohup timeout 1800 varnishncsa -q 'VCL_call eq "MISS"' -F '%b|%U%q|%{User-agent}i' > /tmp/miss.log 2>/dev/null &
pgrep -a varnishncsa      # still running?
wc -l /tmp/miss.log
```

Then sum bytes by URL prefix and by user agent with `awk`. To follow a single URL:

```bash
varnishlog -g request -q 'ReqURL ~ "^/api/related/Genesis"'   # runs until Ctrl-C
```

### Traffic history

`kubectl logs` on the nginx pods only covers seconds at production volume. For hours or days of traffic, use the
BigQuery sink `production-deployment.NginxRequestLogs.stdout_YYYYMMDD` (fields under `httpRequest.*`: `remoteIp`,
`userAgent`, `requestUrl`, `status`, `referer`).

## 3. Profiling a slow path locally

Slow code paths usually come from the code, not the data, so profile them locally. This often gives 10–20×
wins.

1. Run a clean local server with `DEBUG = True`. The profiler only runs in debug mode.
2. Make the first request cold: restart the server and clear the Django cache (the local Redis, if your
   settings use it).
3. Request the endpoint with `?prof=1` (or `&prof=1`) **twice**. The first request is the cold run and the
   second the warm one. `ProfileMiddleware` (`sefaria/system/middleware.py`) returns `cProfile` output instead of
   the page.
4. Read where the time goes. A big gap between cold and warm means the cost is in building caches. Many calls to
   `pymongo` or `Ref` construction usually point to a loop.

## 4. Bot and crawler spikes

1. Ask Datadog Bits AI "what changed between T1 and T2" for the spike window. Bits is good at finding a new user
   agent or IP range. **It tends to report secondary effects as root causes** (e.g. Mongo connections), so check
   whatever it says against the APM queries above.
2. Find the spiking user agent: group `django.request` spans by `@http.useragent`, then by `@http.client_ip` and
   `@http.referrer_hostname`. A spoofed browser user agent shows up as one ordinary Chrome or Firefox string with
   very many IPs, few requests per IP, and almost no static assets.
3. **Check the referer before blocking.** A crawler hitting our API with our own page as referer is our frontend
   rendering for it. Blocking that breaks the page. Only requests with an outside or missing referer are
   candidates.
4. Block or challenge it in Cloudflare (WAF custom rule, **managed challenge**). Trade-off: a challenge also stops
   legitimate API clients (scripts, partner integrations, the mobile apps if the rule is too broad), so scope it
   by path and user agent, and watch for complaints.

## 5. Known failure modes

Check each one; most incidents are one of these.

| Failure mode                                                                          | How to confirm                                                                                                                                                                                               | How to rule out                                                                                    |
| ------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------- |
| **Missing Mongo index** (often a new feature's query)                                 | Slow-query log: `COLLSCAN`, or `docsExamined` far above `nreturned`, on one `ns`                                                                                                                             | Slow queries use `IXSCAN` with examined ≈ returned                                                 |
| **Poorly designed query**                                                             | Slow-query log: huge `$in` lists, huge `nreturned`, regex filters, sorts without an index                                                                                                                    | Slow queries are small and selective                                                               |
| **Mongo queries inside a (nested) loop (N+1)**                                        | One trace has hundreds of `pymongo.cmd` spans for the same collection; profiling locally shows many `pymongo` calls                                                                                          | Few Mongo spans per request                                                                        |
| **Heavy requests** (whole books, long ranges, junk refs that resolve to a whole book) | Top endpoints by sum of duration; nginx "upstream response is buffered" warnings with `/api/` URLs                                                                                                           | Slow requests are ordinary sizes                                                                   |
| **Varnish OOM-killed or restarted** (§2 Varnish health check)                         | `kubernetes.containers.restarts` for the varnish container steps up, or a new varnish pod; working set drops to a few GB and climbs; hit share under 25%. `kubectl describe` shows `OOMKilled` in Last State | Restarts flat, working set flat at 81–85% of the limit, hit share 26–34%                           |
| **Background script, migration or reindex** (§2)                                      | One collection's slow-query count at tens of times normal with traffic flat; every endpoint slower by the same factor; someone is running a job                                                              | Slow-query counts by collection match the day before                                               |
| **Mongo connection exhaustion** (usually a _symptom_, e.g. of a slow `/api/related`)  | `container_name:mongo "Connection accepted"` and chart `@attr.connectionCount` (a quiet sample on 2026-11-16: 422)                                                                                           | Connection count flat. If it's high, look for the slow endpoint holding connections, not at Mongo. |
| **Django ↔ Node round trips** (server-side rendering)                                 | Slow outgoing HTTP spans from `web` to the Node SSR service in the traces of page requests (not yet checked against a real trace)                                                                            | Page traces spend their time in Django or Mongo                                                    |
| **`user_history` collection**                                                         | Slow-query log grouped by `@attr.ns` shows `sefaria.user_history`; `pymongo.cmd` spans with `user_history` in the resource                                                                                   | Not in the slow-query list                                                                         |
| **Bot spike**                                                                         | §4: one user agent or IP range jumps in request count                                                                                                                                                        | Traffic mix unchanged                                                                              |
| **Web pods CPU-throttled** (a heavy client or a pod restart, §7)                      | Throttled / all CFS periods for `production-web` near 100%; every endpoint slows alike (the 2026-11-18 incident)                                                                                             | Throttling under ~50%, slowness limited to a few endpoints                                         |

## 6. After the incident

- Write down what happened, how you found it, and what fixed it (Shortcut story or incident page).
- If you found a new failure mode, or a step here was wrong, update this runbook.

## 7. Alerts

Three Datadog monitors are defined here. Monitors aren't kept in code, so the definitions below are the source:
create or update them in Datadog from here, and change this section when you change them.

**Routing.** The monitors don't name a person or a channel. They carry the tag `team:platform-perf`, and a Datadog
[monitor notification rule](https://docs.datadoghq.com/monitors/notify/notification_rules/) for that tag decides
who is notified. To change the recipient, edit the rule, not the monitors. The Datadog Slack app isn't installed, so
the rule sends email; to get alerts in Slack, use a Slack email-forwarding address (a personal one lands as a
Slackbot DM, or a channel's address). Each message also notifies `@webhook-polylane`, like the other monitors, so
the triage agent gets every alert.

### Django p95 latency

The p95 here is Django's (`trace.django.request`), not nginx's. It only counts requests that missed Varnish, so it
runs higher than the 1 s threshold in §1: Django p95 is above 1 s at most daily peaks. Back-test over 30 days to
2026-11-19 (5-minute p95, condition held for the whole window):

| p95 above | 5 min | 15 min | 30 min |
| --------- | ----- | ------ | ------ |
| 1 s       | 496   | 145    | 63     |
| 2 s       | 62    | 15     | 5      |
| 3 s       | 22    | 2      | 0      |

Warning at 2 s, critical at 3 s, over 15 minutes: roughly every three days, and twice a month.

```json
{
  "name": "[prod web] Django p95 latency high",
  "type": "query alert",
  "query": "percentile(last_15m):p95:trace.django.request{env:production,service:web} > 3",
  "message": "Django p95 latency on prod web has been above {{threshold}}s for 15 minutes (now {{value}}s).\n\nTriage: https://github.com/Sefaria/Sefaria-Project/blob/master/docs/runbooks/performance-triage.md\nDashboard: https://us5.datadoghq.com/dashboard/9pv-g5r-6ay\n\n@webhook-polylane",
  "tags": ["team:platform-perf", "service:web", "env:production", "alert:latency"],
  "priority": 2,
  "options": {
    "thresholds": { "critical": 3, "warning": 2, "critical_recovery": 2.5, "warning_recovery": 1.5 },
    "notify_no_data": false,
    "require_full_window": false,
    "renotify_interval": 60,
    "include_tags": true
  }
}
```

### Web CPU throttling

The web pods run 3 gunicorn workers under a 2-core limit, so they hit the limit at daily peaks. Near 100%
throttling slows every request (§5). This alert gives warning before latency does. Back-test over the same 30 days:

| Throttled above | 15 min | 30 min |
| --------------- | ------ | ------ |
| 70%             | 39     | 10     |
| 80%             | 19     | 3      |
| 90%             | 5      | 2      |

At 90% for 15 minutes it fired on 3 days, one of them the 2026-11-18 incident.

```json
{
  "name": "[prod web] CPU throttling high",
  "type": "query alert",
  "query": "min(last_15m):sum:kubernetes.cpu.cfs.throttled.periods{kube_deployment:production-web,kube_container_name:web}.as_rate() / sum:kubernetes.cpu.cfs.periods{kube_deployment:production-web,kube_container_name:web}.as_rate() > 0.9",
  "message": "Prod web pods have been CPU-throttled in more than 90% of CFS periods for 15 minutes. Requests slow down across all endpoints. Look for a heavy client (Cloudflare analytics by user agent / ASN) or a pod restart.\n\nTriage: https://github.com/Sefaria/Sefaria-Project/blob/master/docs/runbooks/performance-triage.md\n\n@webhook-polylane",
  "tags": ["team:platform-perf", "service:web", "env:production", "alert:capacity"],
  "priority": 3,
  "options": {
    "thresholds": { "critical": 0.9, "critical_recovery": 0.7 },
    "notify_no_data": false,
    "require_full_window": true,
    "renotify_interval": 60,
    "include_tags": true
  }
}
```

### Varnish container restarted

Fires when the prod Varnish container restarts in place, which is what an OOM kill does. The cache is empty from
that moment (§2, Varnish health check). It complements `[prod varnish] Memory near limit` (monitor 24010935),
which warns before a kill; this one says the kill happened.

- **A rollout doesn't fire it.** A rollout creates a new pod whose count starts at 0; the query is grouped by
  `pod_name`, so only a count that rises on one pod triggers. The planned rollout on 2026-12-14 17:00 UTC left the
  count at 0 on both pods.
- **It clears by itself after 10 minutes**, when the restart leaves the window. The cache is still refilling
  then; "recovered" only means no further restart.
- **It doesn't see** a Varnish child process restarting inside a container that stays up
  (`varnish.mgt.child_died.count`); the counter was 0 for the 30 days to 2026-12-15.

Back-test from 2026-11-24 to 2026-12-15: one restart of the serving pod, on 2026-12-09 15:30 UTC, at 98% of the
memory limit; API p95 was 2.3–5.3 s in the window that followed. (A pod that lived about 3 hours on 2026-11-30
also reported one restart.) Before the store was resized on 2026-11-23 the container restarted
about 3 times a day.

```json
{
  "name": "[prod varnish] Container restarted",
  "type": "query alert",
  "query": "change(max(last_10m),last_10m):max:kubernetes.containers.restarts{kube_namespace:default,kube_container_name:varnish} by {pod_name} > 0",
  "message": "The prod Varnish container in {{pod_name.name}} restarted (restart count +{{value}} in 10 minutes). The cache is empty and takes about 13 hours to refill; until then more API requests reach Django and Mongo. This alert clears by itself after 10 minutes; the cache is still refilling then.\n\nCheck: kubectl describe pod {{pod_name.name}} -n default | grep -A8 \"Last State\" (OOMKilled: lower varnish.tuning.malloc, see the Varnish sizing rule in the runbook). Do not restart it again.\nTriage: https://github.com/Sefaria/Sefaria-Project/blob/master/docs/runbooks/performance-triage.md\n\n{{^is_alert_to_warning}}@webhook-polylane{{/is_alert_to_warning}}",
  "tags": ["team:platform-perf", "service:varnish", "env:production", "alert:availability"],
  "priority": 2,
  "options": {
    "thresholds": { "critical": 0 },
    "notify_no_data": false,
    "require_full_window": false,
    "renotify_interval": 0,
    "include_tags": true
  }
}
```

The handle line is the one the newer `team:platform-perf` monitors use (the memory, web-restart and nginx
monitors): it skips the webhook when an alert only steps down to a warning.

All three definitions pass Datadog's monitor validation. Tune the thresholds after two weeks of real alerts.
