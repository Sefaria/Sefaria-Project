#!/usr/bin/env bash
# Start export_books or import_books as a job in the cluster and show its log. The job doesn't depend on this
# script: Ctrl-C (or a closed laptop) only stops showing the log. See docs/agent_docs/scripts.md.
#
set -euo pipefail

usage() {
  cat <<'EOF'
Publish new books from a cauldron to prod. Run with no arguments to see this.

1. Export the books from the cauldron (changes nothing):
  run-book-copy.sh dev <cauldron> export_books --category "A/B/C"         every book under a category
  run-book-copy.sh dev <cauldron> export_books --titles "Book A" "Book B"   main English titles, exactly
      --out gs://<bucket>/<name>    choose the file name (--latest won't find it; pass the name to the import)

2. Import them into prod. Without --execute it is a dry run, which ends with the command to insert them:
  run-book-copy.sh prod production import_books --latest <cauldron>       that cauldron's newest export
  run-book-copy.sh prod production import_books gs://<bucket>/<file>      a certain export
      --execute                     really insert, then restart the pods one at a time (~90 minutes)

After an import:
  run-book-copy.sh prod production import_books --list                    past runs
  run-book-copy.sh prod production import_books --resume <run>            finish a run that stopped part way
  run-book-copy.sh prod production import_books --undo <run>              what undoing would delete
  run-book-copy.sh prod production import_books --undo <run> --execute    delete it, then restart the pods

To rehearse, import into another cauldron: dev <other cauldron> import_books ...
EOF
}

if [ $# -lt 3 ] || { [ "$3" != export_books ] && [ "$3" != import_books ]; }; then
  usage
  exit 1
fi

case "$1" in
  dev) CONTEXT="gke_development-205018_us-east1-b_cluster-1" ;;
  prod) CONTEXT="gke_production-deployment_us-east1-b_cluster-1" ;;
  *) echo "the first argument is dev or prod"; exit 1 ;;
esac
DEPLOY_ENV="$2"
LAUNCHER="scripts/k8s/run-book-copy.sh $1 $2"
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
  jq --arg launcher "$LAUNCHER" '.spec.template.spec.containers[0] |= (
      .args = $ARGS.positional | .env += [{name: "BOOK_COPY_LAUNCHER", value: $launcher}])' --args -- "$@" |
  "${K[@]}" create -f -

echo "Log:  ${K[*]} logs -f job/$JOB"
echo "Stop: ${K[*]} delete job $JOB"
until [ -n "$("${K[@]}" get pods -l "job-name=$JOB" -o jsonpath='{.items[*].status.containerStatuses[*].state.running.startedAt}{.items[*].status.containerStatuses[*].state.terminated.finishedAt}')" ]; do
  sleep 3
done
"${K[@]}" logs -f "job/$JOB"
