#!/usr/bin/env bash
# Live check of the Envoy Gateway global rate limit on a dev cauldron.
# Run it by hand against a cauldron whose chart has rateLimit.enabled: true; it is not part of CI.
set -euo pipefail
case $- in *x*) echo "refusing: xtrace would print the key" >&2; exit 2;; esac

usage() {
  cat <<'USAGE'
Usage: ratelimit_live_check.sh --host H --context C --key-file F [--only NAME] [--no-headers] [--dry-run] [--help]

  --host H       cauldron host, e.g. www.limits.cauldron.sefaria.org (the apex redirects)
  --context C    kubectl context of the dev cluster
  --key-file F   mode-600 file holding one API key (test tier); never printed
  --only NAME    run one test: test_response_shape, test_shared_count, test_semantic_monthly,
                 test_redis_restart, test_shadow_mode or test_general_monthly (the last three run only this way)
  --no-headers   the cauldron has rateLimit.headers off: skip the x-ratelimit-* checks in test_response_shape
                 (the JSON body, code rate_limited and numeric Retry-After are still checked)
  --dry-run      print what each test would send; send nothing, touch no cluster
  --help         this text

The cauldron needs test-sized limits, not the chart defaults: authService.rateLimit.anonymousPerIP=20 and
anonymousShared=40, and the test key's tier at 30 a minute with a semantic monthly cap of 15.

Default run: test_response_shape, test_shared_count, test_semantic_monthly.
test_redis_restart runs only with --only test_redis_restart: it restarts the dev rate-limit Redis, which is shared
by every rate-limited cauldron, so rate limiting fails open for all of them for a short while.
test_shadow_mode runs only with --only test_shadow_mode, after the cauldron is switched to shadow mode.
Windows are fixed: every test waits for the next minute boundary (+1 s) before sending.
The semantic monthly counter does not reset in a minute: test_semantic_monthly runs once per test key
per month unless the rate-limit Redis is flushed.

The test_general_monthly test runs only with --only test_general_monthly. It needs its own test key: a fresh project on a
test tier with a small general row in api_tier_meter_limit (the other tests need no general row or a large one),
and 30 a minute or more. It reads these environment variables:
  GENERAL_LIMIT  required, 1 to 25: the general monthly number in force. Enforcing, the tier's general row; in
                 shadow mode, the cauldron's authService.rateLimit.shadowKeyedGeneralMonthly (set it that low, or
                 the run proves nothing).
  GENERAL_MODE   enforce (default): the call after GENERAL_LIMIT gets 429, and a keyed page load still gets 200.
                 shadow: GENERAL_LIMIT + 5 calls all get 200.
Its counter is monthly too: use a new project for each enforcing run unless the rate-limit Redis is flushed.
USAGE
}

HOST=""; CONTEXT=""; KEY_FILE=""; ONLY=""; DRY=0; HEADERS=1
FAILED=0
WORK=""
EG_NS="envoy-gateway-system"

while [ $# -gt 0 ]; do
  case "$1" in
    --host) HOST="${2:-}"; shift 2 ;;
    --context) CONTEXT="${2:-}"; shift 2 ;;
    --key-file) KEY_FILE="${2:-}"; shift 2 ;;
    --only) ONLY="${2:-}"; shift 2 ;;
    --no-headers) HEADERS=0; shift ;;
    --dry-run) DRY=1; shift ;;
    --help|-h) usage; exit 0 ;;
    *) echo "unknown argument: $1" >&2; usage >&2; exit 2 ;;
  esac
done

if [ -z "$HOST" ] || [ -z "$CONTEXT" ] || [ -z "$KEY_FILE" ]; then
  echo "--host, --context and --key-file are required" >&2
  usage >&2
  exit 2
fi

BASE="https://${HOST}"

cleanup() { [ -n "$WORK" ] && rm -rf "$WORK"; return 0; }
trap cleanup EXIT

setup_work() {
  WORK="$(mktemp -d)"
  chmod 700 "$WORK"
  if [ "$DRY" -eq 0 ]; then
    [ -f "$KEY_FILE" ] && [ ! -L "$KEY_FILE" ] || { echo "key file must be a regular file" >&2; exit 2; }
    [ -r "$KEY_FILE" ] || { echo "cannot read key file" >&2; exit 2; }
    local owner mode
    if stat -c %a "$KEY_FILE" >/dev/null 2>&1; then  # GNU stat (Linux)
      owner="$(stat -c %U "$KEY_FILE")"
      mode="$(stat -c %a "$KEY_FILE")"
    else                                             # BSD stat (macOS)
      owner="$(stat -f %Su "$KEY_FILE")"
      mode="$(stat -f %Lp "$KEY_FILE")"
    fi
    [ "$owner" = "$(id -un)" ] || { echo "key file must be owned by the current user" >&2; exit 2; }
    # mode 600 or stricter: no group or other bits, no execute for the owner.
    case "$mode" in
      600|400|200|0|000) ;;
      *) echo "key file mode is $mode; it must be 600 or stricter" >&2; exit 2 ;;
    esac
    umask 077
    # curl -H @file keeps the key off every command line and out of the output; the key is never expanded into a word.
    { printf 'x-api-key: '; tr -d '[:space:]' < "$KEY_FILE"; printf '\n'; } > "$WORK/keyhdr"
  fi
}

kc() { kubectl --context "$CONTEXT" "$@"; }

# Sleep until one second after the next minute boundary so fixed windows start empty.
wait_fresh_minute() {
  local s
  s="$(date +%S)"
  s=$((10#$s))
  echo "  waiting $((61 - s)) s for a fresh minute"
  sleep $((61 - s))
}

# status code of one request on a fresh connection (new curl process, no keep-alive).
# usage: code_of keyed|anon PATH
code_of() {
  local mode="$1" path="$2"
  local -a h=()
  [ "$mode" = keyed ] && h=(-H "@$WORK/keyhdr")
  local code
  code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 30 -H 'Connection: close' "${h[@]}" "${BASE}${path}")" || code=000
  [ -n "$code" ] || code=000
  echo "$code"
}

# keyed semantic search call; prints "<code> <body-has-rate_limited:0|1>".
knn_call() {
  local body code limited=0
  body="$WORK/knn.body"
  : > "$body"
  code="$(curl -s -o "$body" -w '%{http_code}' --max-time 60 -H 'Connection: close' -H "@$WORK/keyhdr" \
    -H 'Content-Type: application/json' -d '{"query":"Sabbath"}' "${BASE}/api/knn-search?rltest=$1")" || code=000
  [ -n "$code" ] || code=000
  grep -q '"code" *: *"rate_limited"' "$body" 2>/dev/null && limited=1
  echo "$code $limited"
}

envoy_pods() {
  local pods
  pods="$(kc -n "$EG_NS" get pods -l gateway.envoyproxy.io/owning-gatewayclass=envoy,app.kubernetes.io/component=proxy \
    -o jsonpath='{.items[*].metadata.name}' 2>/dev/null || true)"
  if [ -z "$pods" ]; then
    pods="$(kc -n "$EG_NS" get pods --no-headers -o custom-columns=NAME:.metadata.name 2>/dev/null \
      | grep -E '^(envoy-envoy-|envoy-default)' | grep -v ratelimit || true)"
  fi
  echo "$pods"
}

pass() { echo "PASS $1 $2"; }
fail() { echo "FAIL $1 $2"; FAILED=1; }

test_response_shape() {
  local name=test_response_shape marker="rltest=response_shape-$(date +%s)"
  if [ "$DRY" -eq 1 ]; then
    echo "DRY $name: up to 60 anonymous GET ${BASE}/api/texts/Genesis.1.1?${marker} until the first 429;"
    echo "DRY $name: check JSON content-type, \"code\":\"rate_limited\", numeric Retry-After; then (unless --no-headers) 1 keyed GET and check x-ratelimit-limit and x-ratelimit-remaining"
    return 0
  fi
  wait_fresh_minute
  local i code first=0 reason=""
  for i in $(seq 1 60); do
    : > "$WORK/hdr"; : > "$WORK/body"
    curl -s -D "$WORK/hdr" -o "$WORK/body" -H 'Connection: close' --max-time 30 "${BASE}/api/texts/Genesis.1.1?${marker}" >/dev/null || true
    code="$(awk 'NR==1{print $2}' "$WORK/hdr")"
    [ -n "$code" ] || code=000
    if [ "$code" = 429 ]; then first=$i; break; fi
  done
  if [ "$first" -eq 0 ]; then
    fail "$name" "anonymous requests=60 first_429=none last_status=${code:-000} (is rateLimit enabled and not in shadow mode?)"
    return 0
  fi
  grep -qi '^content-type:.*json' "$WORK/hdr" || reason="$reason content-type-not-json"
  grep -q '"code" *: *"rate_limited"' "$WORK/body" || reason="$reason body-missing-rate_limited"
  grep -qiE '^retry-after: *[0-9]+' "$WORK/hdr" || reason="$reason retry-after-not-numeric"
  local clen blen
  clen="$(awk 'tolower($1)=="content-length:"{gsub(/\r/,"",$2); print $2}' "$WORK/hdr")"
  blen="$(wc -c < "$WORK/body" | tr -d ' ')"
  [ -n "$clen" ] && [ "$clen" = "$blen" ] || reason="$reason content-length-mismatch"
  if [ "$HEADERS" -eq 1 ]; then
    wait_fresh_minute
    : > "$WORK/hdr2"
    curl -s -D "$WORK/hdr2" -o /dev/null -H 'Connection: close' -H "@$WORK/keyhdr" --max-time 30 "${BASE}/api/texts/Genesis.1.1?${marker}" || true
    local code2
    code2="$(awk 'NR==1{print $2}' "$WORK/hdr2")"
    [ -n "$code2" ] || code2=000
    [ "$code2" != 000 ] || reason="$reason keyed-request-status-000"
    grep -qi '^x-ratelimit-limit:' "$WORK/hdr2" || reason="$reason missing-x-ratelimit-limit"
    grep -qi '^x-ratelimit-remaining:' "$WORK/hdr2" || reason="$reason missing-x-ratelimit-remaining"
  fi
  if [ -z "$reason" ]; then
    pass "$name" "first_429_at_request=$first"
  else
    fail "$name" "first_429_at_request=$first problems:$reason"
  fi
}

test_shared_count() {
  local name=test_shared_count marker="rltest=shared_count-$(date +%s)"
  if [ "$DRY" -eq 1 ]; then
    echo "DRY $name: 40 keyed GET ${BASE}/api/texts/Genesis.1.1?${marker}, one curl process each; expect 30 x 200 and 10 x 429"
    echo "DRY $name: kubectl --context $CONTEXT -n $EG_NS logs <each envoy pod> -c envoy; the marker must appear in at least two pods"
    return 0
  fi
  wait_fresh_minute
  local i code ok=0 refused=0 other=0 minute_start minute_end
  minute_start="$(date +%Y%m%d%H%M)"
  for i in $(seq 1 40); do
    code="$(code_of keyed "/api/texts/Genesis.1.1?${marker}")"
    case "$code" in 200) ok=$((ok + 1)) ;; 429) refused=$((refused + 1)) ;; *) other=$((other + 1)) ;; esac
  done
  minute_end="$(date +%Y%m%d%H%M)"
  if [ "$minute_start" != "$minute_end" ]; then
    fail "$name" "crossed a minute boundary, rerun (200=$ok 429=$refused other=$other)"
    return 0
  fi
  local pod pods per="" seen=0 n
  pods="$(envoy_pods)"
  if [ -z "$pods" ]; then
    fail "$name" "200=$ok 429=$refused other=$other no-envoy-pods-found"
    return 0
  fi
  for pod in $pods; do
    n="$(kc -n "$EG_NS" logs "$pod" -c envoy --since=5m 2>/dev/null | grep -c "$marker" || true)"
    per="$per $pod=$n"
    [ "${n:-0}" -gt 0 ] && seen=$((seen + 1))
  done
  if [ "$ok" -eq 30 ] && [ "$refused" -eq 10 ] && [ "$other" -eq 0 ] && [ "$seen" -ge 2 ]; then
    pass "$name" "200=$ok 429=$refused marker_hits:$per"
  else
    fail "$name" "200=$ok 429=$refused other=$other (want 30/10/0) pods_with_marker=$seen (want >= 2) marker_hits:$per"
  fi
}

# The monthly counter does not reset in a minute: this test runs once per test key per month
# unless the rate-limit Redis is flushed. The first 429 should be the 16th call (15 per month).
test_semantic_monthly() {
  local name=test_semantic_monthly marker="rltest=semantic_monthly-$(date +%s)"
  if [ "$DRY" -eq 1 ]; then
    echo "DRY $name: keyed POST ${BASE}/api/knn-search?${marker} (JSON {\"query\":\"Sabbath\"}) until a 429 with rate_limited, up to 25 calls; expect the 16th refused"
    echo "DRY $name: then 1 keyed GET /api/texts/Genesis.1.1 must be 200"
    return 0
  fi
  wait_fresh_minute
  local i res code limited refused_at=0 last=""
  for i in $(seq 1 25); do
    res="$(knn_call "$marker")"
    code="${res% *}"; limited="${res#* }"; last="$code"
    if [ "$code" = 429 ] && [ "$limited" = 1 ]; then refused_at=$i; break; fi
  done
  local other_code
  other_code="$(code_of keyed "/api/texts/Genesis.1.1?${marker}")"
  if [ "$refused_at" -eq 16 ] && [ "$other_code" = 200 ]; then
    pass "$name" "refused_at_call=$refused_at texts_after=$other_code"
  else
    fail "$name" "refused_at_call=$refused_at (want 16) last_code=$last texts_after=$other_code (want 200); the monthly counter may already be used this month"
  fi
}

test_redis_restart() {
  local name=test_redis_restart marker="rltest=redis_restart-$(date +%s)"
  echo "WARNING: the dev rate-limit Redis is shared by every rate-limited cauldron and will fail open briefly (rate limiting is off for them for a short while)."
  if [ "$DRY" -eq 1 ]; then
    echo "DRY $name: background loop of keyed GET ${BASE}/api/texts/Genesis.1.1?${marker} recording codes"
    echo "DRY $name: kubectl --context $CONTEXT -n $EG_NS rollout restart deployment/envoy-ratelimit-redis, then rollout status"
    echo "DRY $name: require only 200/429 during the restart; then in a fresh minute send 40 requests and require a 429 within 120 s"
    return 0
  fi
  local codes="$WORK/redis.codes" stop="$WORK/redis.stop"
  : > "$codes"; rm -f "$stop"
  (
    while [ ! -e "$stop" ]; do
      code_of keyed "/api/texts/Genesis.1.1?${marker}" >> "$codes"; echo >> "$codes"
      sleep 0.5
    done
  ) &
  local loop_pid=$!
  sleep 3
  kc -n "$EG_NS" rollout restart deployment/envoy-ratelimit-redis >/dev/null
  local rollout_err
  if ! rollout_err="$(kc -n "$EG_NS" rollout status deployment/envoy-ratelimit-redis --timeout=180s 2>&1 >/dev/null)"; then
    touch "$stop"
    wait "$loop_pid" 2>/dev/null || true
    fail "$name" "kubectl rollout status failed or timed out: $(echo "$rollout_err" | tr '\n' ' ')"
    return 0
  fi
  sleep 3
  touch "$stop"
  wait "$loop_pid" 2>/dev/null || true
  local total bad n200 n429
  total="$(grep -c . "$codes" || true)"
  n200="$(grep -c '^200$' "$codes" || true)"
  n429="$(grep -c '^429$' "$codes" || true)"
  bad="$(grep -vE '^(200|429)$' "$codes" | grep . | sort | uniq -c | awk '{printf "%s x%s ", $2, $1}' || true)"
  # After the restart the counters start empty: 429s must return within 120 s of sending 40 requests.
  wait_fresh_minute
  local start now i code got429=0 elapsed=0
  start="$(date +%s)"
  for i in $(seq 1 40); do
    code="$(code_of keyed "/api/texts/Genesis.1.1?${marker}")"
    [ "$code" = 429 ] && got429=1
  done
  while [ "$got429" -eq 0 ]; do
    now="$(date +%s)"; elapsed=$((now - start))
    [ "$elapsed" -ge 120 ] && break
    sleep 5
    code="$(code_of keyed "/api/texts/Genesis.1.1?${marker}")"
    [ "$code" = 429 ] && got429=1
  done
  if [ -z "$bad" ] && [ "$total" -gt 0 ] && [ "$got429" -eq 1 ]; then
    pass "$name" "during_restart requests=$total 200=$n200 429=$n429 other=none limit_back=yes"
  else
    fail "$name" "during_restart requests=$total 200=$n200 429=$n429 other=${bad:-none} limit_back=$([ "$got429" -eq 1 ] && echo yes || echo no)"
  fi
}

# Run only with --only test_shadow_mode, after the cauldron is switched to shadow mode.
test_shadow_mode() {
  local name=test_shadow_mode marker="rltest=shadow_mode-$(date +%s)"
  if [ "$DRY" -eq 1 ]; then
    echo "DRY $name: 40 keyed GET ${BASE}/api/texts/Genesis.1.1?${marker} in a fresh minute; all must be 200"
    return 0
  fi
  wait_fresh_minute
  local i code ok=0 other=0
  for i in $(seq 1 40); do
    code="$(code_of keyed "/api/texts/Genesis.1.1?${marker}")"
    if [ "$code" = 200 ]; then ok=$((ok + 1)); else other=$((other + 1)); fi
  done
  if [ "$ok" -eq 40 ]; then
    pass "$name" "200=$ok other=$other"
  else
    fail "$name" "200=$ok other=$other (want 40 x 200; is the cauldron in shadow mode?)"
  fi
}

# Run only with --only test_general_monthly: it needs a test tier with a small general row (see --help).
# The calls stay under the per-minute limit, so a 429 can only be the month's; its Retry-After is longer than a minute.
test_general_monthly() {
  local name=test_general_monthly marker="rltest=general_monthly-$(date +%s)"
  local mode="${GENERAL_MODE:-enforce}" limit="${GENERAL_LIMIT:-}"
  if [ "$DRY" -eq 1 ]; then
    echo "DRY $name: mode=$mode limit=${limit:-<GENERAL_LIMIT>}; keyed GET ${BASE}/api/texts/Genesis.1.1?${marker} in a fresh minute, limit + 5 calls"
    echo "DRY $name: enforce: the call after the limit is 429 with rate_limited, then 1 keyed GET ${BASE}/texts is 200; shadow: all 200"
    return 0
  fi
  case "$mode" in enforce|shadow) ;; *) fail "$name" "GENERAL_MODE=$mode must be enforce or shadow"; return 0 ;; esac
  case "$limit" in
    [1-9]|1[0-9]|2[0-5]) ;;
    *) fail "$name" "GENERAL_LIMIT=${limit:-unset} must be 1 to 25"; return 0 ;;
  esac
  wait_fresh_minute
  local i code retry ok=0 other=0 refused_at=0 total=$((limit + 5))
  for i in $(seq 1 "$total"); do
    : > "$WORK/hdr"; : > "$WORK/body"
    curl -s -D "$WORK/hdr" -o "$WORK/body" -H 'Connection: close' -H "@$WORK/keyhdr" --max-time 30 \
      "${BASE}/api/texts/Genesis.1.1?${marker}" >/dev/null || true
    code="$(awk 'NR==1{print $2}' "$WORK/hdr")"
    [ -n "$code" ] || code=000
    if [ "$code" = 200 ]; then ok=$((ok + 1)); else other=$((other + 1)); fi
    if [ "$code" = 429 ] && [ "$mode" = enforce ]; then refused_at=$i; break; fi
  done
  if [ "$mode" = shadow ]; then
    if [ "$ok" -eq "$total" ]; then
      pass "$name" "mode=shadow limit=$limit 200=$ok other=$other; proves nothing unless the general counter in Redis is now above $limit, so read it"
    else
      fail "$name" "mode=shadow limit=$limit 200=$ok other=$other (want $total x 200; is the cauldron in shadow mode?)"
    fi
    return 0
  fi
  retry="$(awk 'tolower($1)=="retry-after:"{gsub(/\r/,"",$2); print $2}' "$WORK/hdr")"
  local limited=0 page_code
  grep -q '"code" *: *"rate_limited"' "$WORK/body" && limited=1
  page_code="$(code_of keyed "/texts?${marker}")"
  if [ "$refused_at" -eq $((limit + 1)) ] && [ "$limited" -eq 1 ] && [ "${retry:-0}" -gt 60 ] && [ "$page_code" = 200 ]; then
    pass "$name" "mode=enforce limit=$limit refused_at_call=$refused_at retry_after=$retry page_after=$page_code"
  else
    fail "$name" "mode=enforce refused_at_call=$refused_at (want $((limit + 1))) rate_limited=$limited retry_after=${retry:-none} (want > 60) page_after=$page_code (want 200) 200=$ok other=$other; the monthly counter may already be used this month, or (retry_after 60 or less) the per-minute limit refused the call"
  fi
}

main() {
  setup_work
  local t
  # Default order. The others are opt-in via --only: test_redis_restart restarts the dev rate-limit Redis shared by
  # every rate-limited cauldron, test_shadow_mode needs the cauldron in shadow mode, and test_general_monthly needs a
  # test tier with a small general row.
  local -a tests=(test_response_shape test_shared_count test_semantic_monthly)
  if [ -n "$ONLY" ]; then
    case "$ONLY" in
      test_response_shape|test_shared_count|test_semantic_monthly|test_redis_restart|test_shadow_mode|test_general_monthly) tests=("$ONLY") ;;
      *) echo "unknown test: $ONLY" >&2; exit 2 ;;
    esac
  fi
  for t in "${tests[@]}"; do
    echo "== $t"
    "$t"
  done
  if [ "$DRY" -eq 1 ]; then
    echo "dry run: nothing was sent"
    exit 0
  fi
  [ "$FAILED" -eq 0 ] || exit 1
  exit 0
}

main
