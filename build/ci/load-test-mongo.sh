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
if [ -z "$ID" ]; then
  # Slower (about 7 minutes) but the same data, so a failed nightly job slows the specs instead of failing them.
  echo "::warning::No $ARTIFACT artifact from: $DATA_BRANCHES. Restoring the dump instead; run the 'BDD test data' workflow."
  wait "$PULL"
  exec bash "$(dirname "$0")/restore-test-mongo.sh"
fi
# In 24 pieces over separate connections: one connection gave anything from 8 to 80 MB/s.
# GitHub's download links last about a minute, so a retry asks for a new one.
link() {
  curl -fsS -o /dev/null -w '%{redirect_url}' -H "Authorization: Bearer $GH_TOKEN" \
    "https://api.github.com/repos/$GITHUB_REPOSITORY/actions/artifacts/$ID/zip"
}
export -f link
export ID
URL=$(link)
SIZE=$(curl -fsS -r 0-0 -D - -o /dev/null "$URL" | tr -d '\r' | sed -nE 's|^[Cc]ontent-[Rr]ange: bytes 0-0/([0-9]+)$|\1|p')
[ "${SIZE:-0}" -gt 0 ] || { echo "::error::Could not read the archive's size"; exit 1; }
PIECES=24
STEP=$(( SIZE / PIECES + 1 ))
export URL WORK STEP SIZE
truncate -s "$SIZE" "$WORK/data.zip"
# A piece stuck on a slow connection is dropped and fetched again on a new one.
seq 0 $(( PIECES - 1 )) | xargs -P "$PIECES" -I{} bash -c '
  set -euo pipefail
  from=$(( {} * STEP )); piece="$WORK/piece-{}"
  for try in 1 2 3 4 5 6; do
    curl -fsS --speed-limit 1000000 --speed-time 5 -r "$from-$(( from + STEP - 1 ))" -o "$piece" "$URL" \
      && [ "$(stat -c %s "$piece")" = "$(( SIZE - from < STEP ? SIZE - from : STEP ))" ] && break
    [ "$try" -lt 6 ] || exit 1
    sleep 1; URL=$(link)
  done
  dd if="$piece" of="$WORK/data.zip" bs=4M seek="$from" oflag=seek_bytes conv=notrunc status=none
  rm -f "$piece"'
say "downloaded artifact $ID, $(du -h "$WORK/data.zip" | cut -f1)"
unzip -p "$WORK/data.zip" | zstd -dc | sudo tar -C "$WORK/data" -xf -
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
