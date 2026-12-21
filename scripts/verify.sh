#!/usr/bin/env bash
# Run the repo's existing test commands locally, in the same form CI runs them.
# Nothing here is new: each command is copied from .github/workflows/continuous.yaml
# or package.json (source lines are noted next to each command below).
#
# Usage: scripts/verify.sh [--dry-run] [--tier fast|full] [--help]
set -eu

usage() {
  cat <<'EOF'
Usage: scripts/verify.sh [--dry-run] [--tier fast|full] [--help]

  --tier fast   jest, plus pytest without Mongo (the "no Mongo" CI job). Default.
  --tier full   fast, plus the mocked-Mongo pytest job, the linker pytest job and
                the Mongo fixture check.
  --dry-run     print the commands that would run, one per line, and exit 0.
  --help        show this text.

Not run here: the corpus pytest job (needs a real MongoDB restored from the public
dump), CI parity (fetches the base branch), the Go auth-service tests and Playwright
e2e. See .github/workflows/continuous.yaml.
Needs a working Python environment (requirements.txt installed, local settings written
as build/ci/prepare-pytest-runner.sh does) and, for jest, npm install.
EOF
}

tier=fast
dry=0
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) dry=1 ;;
    --tier)
      [ $# -ge 2 ] || { echo "verify.sh: --tier needs fast or full" >&2; exit 2; }
      tier="$2"; shift ;;
    --help|-h) usage; exit 0 ;;
    *) echo "verify.sh: unknown argument: $1" >&2; usage >&2; exit 2 ;;
  esac
  shift
done
case "$tier" in fast|full) ;; *) echo "verify.sh: --tier must be fast or full" >&2; exit 2 ;; esac

cd "$(dirname "$0")/.."

cmds=()
# jest: package.json "jest-travis" script (package.json:15); CI runs jest-gha (continuous.yaml:206)
cmds+=("npm run jest-travis")
# pytest, no Mongo: continuous.yaml:350-354
cmds+=("python -m pytest -q --reuse-db -m 'not deep and not failing and not needs_mongo and not needs_linker and not needs_corpus' ./sefaria ./sso ./reader ./powered_by ./semantic_search scripts/test_impact scripts/pytest_minimal_dataset")
if [ "$tier" = full ]; then
  # fixture check: continuous.yaml:356
  cmds+=("python scripts/pytest_minimal_dataset/check_fixtures.py")
  # pytest, mocked Mongo: continuous.yaml:419-421
  cmds+=("python -m pytest -q --reuse-db -m 'not deep and not failing and needs_mongo and not needs_linker and not needs_corpus' ./sefaria ./sso ./reader ./powered_by")
  # pytest, linker: continuous.yaml:470-472
  cmds+=("python -m pytest -q --reuse-db -m 'not deep and not failing and needs_linker and not needs_corpus' ./sefaria ./sso ./reader ./powered_by")
  # tests must not rewrite fixtures: continuous.yaml:370
  cmds+=("git diff --exit-code -- sefaria/tests/fixtures/mongo")
fi

if [ "$dry" = 1 ]; then
  printf '%s\n' "${cmds[@]}"
  exit 0
fi

for c in "${cmds[@]}"; do
  echo "+ $c" >&2
  bash -c "$c"
done
