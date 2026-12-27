#!/usr/bin/env bash
# Start export_books or import_books as a job in the cluster and show its log. The job doesn't depend on this
# script: Ctrl-C (or a closed laptop) only stops showing the log. See docs/agent_docs/scripts.md.
#
#   scripts/k8s/run-book-copy.sh dev <cauldron> export_books --titles "Book A" "Book B"
#   scripts/k8s/run-book-copy.sh prod production import_books gs://<bucket>/<file> [--execute]
set -euo pipefail

if [ $# -lt 3 ] || { [ "$3" != export_books ] && [ "$3" != import_books ]; }; then
  sed -n '2,7p' "$0"
  exit 1
fi

case "$1" in
  dev) CONTEXT="gke_development-205018_us-east1-b_cluster-1" ;;
  prod) CONTEXT="gke_production-deployment_us-east1-b_cluster-1" ;;
  *) echo "the first argument is dev or prod"; exit 1 ;;
esac
DEPLOY_ENV="$2"
shift 2
K=(kubectl --context "$CONTEXT" -n default)

for arg in "$@"; do
  if [ "$arg" = --execute ] || [ "$arg" = --resume ]; then
    read -r -p "This changes $DEPLOY_ENV and restarts its pods. Type '$DEPLOY_ENV' to go on: " answer
    [ "$answer" = "$DEPLOY_ENV" ] || { echo "aborted"; exit 1; }
    break
  fi
done

JOB="$DEPLOY_ENV-book-copy-$(date +%Y%m%d-%H%M%S)"
"${K[@]}" create job "$JOB" --from="cronjob/$DEPLOY_ENV-book-copy" --dry-run=client -o json |
  jq '.spec.template.spec.containers[0].args = $ARGS.positional' --args -- "$@" |
  "${K[@]}" create -f -

echo "Log:  ${K[*]} logs -f job/$JOB"
echo "Stop: ${K[*]} delete job $JOB"
until [ -n "$("${K[@]}" get pods -l "job-name=$JOB" -o jsonpath='{.items[*].status.containerStatuses[*].state.running.startedAt}{.items[*].status.containerStatuses[*].state.terminated.finishedAt}')" ]; do
  sleep 3
done
"${K[@]}" logs -f "job/$JOB"
