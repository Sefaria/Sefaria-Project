#!/usr/bin/env bash
# Bring up the site for one BDD test machine (.github/workflows/bdd-specs.yaml), doing at once
# everything that doesn't depend on something else:
#
#   test data -----------\
#   Python packages ------+--> site backend --\
#   Redis/nginx images --/                     +--> site frontend --> ready
#   npm packages + browser -------------------/
#   bundles (from the build job) ------------/
#
# Each part logs to its own file, printed when it ends, and its time is in the summary at the end.
set -euo pipefail
LOGS=${LOGS:-$RUNNER_TEMP/setup-logs}
mkdir -p "$LOGS"
T0=$(date +%s)
declare -A PID

part() { # name, command...
  local name=$1; shift
  (
    local from; from=$(( $(date +%s) - T0 ))
    if "$@" > "$LOGS/$name.log" 2>&1; then ok=ok; else ok=FAILED; fi
    echo "$name: ${from}s to $(( $(date +%s) - T0 ))s $ok" | tee -a "$LOGS/times"
    [ "$ok" = ok ]
  ) &
  PID[$name]=$!
}
need() { # names...
  for name in "$@"; do
    [ -n "${PID[$name]:-}" ] || continue
    if ! wait "${PID[$name]}"; then
      echo "::error::Setup part '$name' failed"; tail -80 "$LOGS/$name.log"; exit 1
    fi
    unset "PID[$name]"
  done
}

python_packages() {
  pip install -q uv
  # CFLAGS: datrie has no wheel for Python 3.12, and GCC 14 rejects its C source without this.
  # Constraints: requirements.txt leaves these two open, and uv would pair a thinc and a NumPy that
  # don't work together. These are the versions pip picks.
  printf 'numpy<2\nthinc==8.2.5\n' > "$RUNNER_TEMP/constraints.txt"
  CFLAGS=-Wno-error=incompatible-pointer-types uv pip install --system -r requirements.txt -c "$RUNNER_TEMP/constraints.txt"
}
node_packages() {
  npm ci --no-audit --no-fund --prefer-offline
  npx playwright install --only-shell chromium
}
images() { docker pull -q redis:7-alpine; docker pull -q nginx:1.27-alpine; }
bundles() {
  # The build job runs beside this one, so its artifact may not be there yet.
  local id=''
  bundles_id() { gh api "repos/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID/artifacts?name=bdd-bundles" --jq '.artifacts[0].id // empty'; }
  for _ in $(seq 1 150); do
    id=$(bundles_id)
    [ -n "$id" ] && break
    sleep 2
  done
  [ -n "$id" ] || { echo "The build job never uploaded its bundles"; return 1; }
  # GitHub can list an artifact a moment before it can be downloaded (404), so try for a while. unzip -t
  # also catches a download that was cut short.
  local try
  for try in 1 2 3 4 5 6 7 8 9 10; do
    gh api "repos/$GITHUB_REPOSITORY/actions/artifacts/$id/zip" > "$RUNNER_TEMP/bundles.zip" \
      && unzip -tq "$RUNNER_TEMP/bundles.zip" && break
    [ "$try" -lt 10 ] || { echo "The bundles could not be downloaded whole"; return 1; }
    sleep 2
    id=$(bundles_id) # a full re-run replaces the artifact
  done
  unzip -q -o "$RUNNER_TEMP/bundles.zip" -d "$RUNNER_TEMP/bundles"
  tar -xzf "$RUNNER_TEMP/bundles/bundles.tar.gz"
}

part data bash build/ci/load-test-mongo.sh
part python python_packages
part node node_packages
part images images
part bundles bundles
need python data images
part backend bash build/ci/start-e2e-app.sh backend
need backend node bundles
part frontend bash build/ci/start-e2e-app.sh frontend
need frontend

echo "::group::Setup logs"; tail -n 60 "$LOGS"/*.log; echo "::endgroup::"
echo "Setup finished in $(( $(date +%s) - T0 ))s:"; cat "$LOGS/times"
