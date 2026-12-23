#!/usr/bin/env bash
# Start MongoDB on 127.0.0.1:27017 from the newest ready-made data archive (see pack-test-mongo.sh).
#
# Only archives built by this repository's own runs on a trusted branch count: anyone's pull request can
# upload an artifact with the same name.
# Needs GH_TOKEN (actions: read) and GITHUB_REPOSITORY.
set -euo pipefail
WORK=${WORK:-/mnt/test-mongo}
CONTAINER=${CONTAINER:-test-mongo}
MONGO_IMAGE=${MONGO_IMAGE:-mongo:4.4}
PORT=${PORT:-27017}
ARTIFACT=${ARTIFACT:-bdd-mongo-data}
DATA_BRANCHES=${DATA_BRANCHES:-master}

START=$(date +%s)
say() { echo "[mongo +$(( $(date +%s) - START ))s] $*"; }

sudo mkdir -p "$WORK/data"
sudo chown "$(id -u):$(id -g)" "$WORK"
docker pull -q "$MONGO_IMAGE" >/dev/null &
PULL=$!

ID=$(gh api "repos/$GITHUB_REPOSITORY/actions/artifacts?name=$ARTIFACT&per_page=50" | jq -r --arg branches " $DATA_BRANCHES " '
  [.artifacts[] | select(.expired | not)
    | select(.workflow_run.head_repository_id == .workflow_run.repository_id)
    | select(.workflow_run.head_branch as $b | $branches | contains(" " + $b + " "))]
  | sort_by(.created_at) | last | .id // empty')
[ -n "$ID" ] || { echo "::error::No $ARTIFACT artifact from: $DATA_BRANCHES. Run the 'BDD test data' workflow."; exit 1; }
gh api "repos/$GITHUB_REPOSITORY/actions/artifacts/$ID/zip" > "$WORK/data.zip"
say "downloaded artifact $ID, $(du -h "$WORK/data.zip" | cut -f1)"
unzip -p "$WORK/data.zip" | zstd -dc -T0 | sudo tar -C "$WORK/data" -xf -
rm -f "$WORK/data.zip"
say "unpacked"

wait "$PULL"
docker rm -f "$CONTAINER" >/dev/null 2>&1 || true
docker run -d --name "$CONTAINER" -p "127.0.0.1:$PORT:27017" -v "$WORK/data:/data/db" "$MONGO_IMAGE" >/dev/null
for _ in $(seq 1 120); do
  docker exec "$CONTAINER" mongo --quiet --eval 'db.runCommand({ping: 1}).ok' 2>/dev/null | grep -c 1 >/dev/null && break
  sleep 0.5
done
docker exec "$CONTAINER" mongo --quiet sefaria --eval 'if (db.index.countDocuments({}) < 1000) { print("too few indexes"); quit(1) }' \
  || { docker logs --tail 40 "$CONTAINER"; exit 1; }
say "ready"
