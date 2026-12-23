#!/usr/bin/env bash
# Pack a restored test MongoDB (build/ci/restore-test-mongo.sh) as an archive of its data directory.
# Starting mongod on ready-made data files takes seconds; mongorestore spends minutes rebuilding them.
# Used by .github/workflows/bdd-test-data.yaml; build/ci/load-test-mongo.sh is the other half.
set -euo pipefail
WORK=${WORK:-/mnt/test-mongo}
CONTAINER=${CONTAINER:-test-mongo}
OUT=${OUT:-$WORK/mongo-data.tar.zst}

echo "::group::Largest collections (stored MB, data then indexes)"
docker exec "$CONTAINER" mongo --quiet sefaria --eval '
  db.getCollectionNames().map(function (n) { var s = db[n].stats(1e6); return [n, s.count, s.storageSize, s.totalIndexSize]; })
    .sort(function (a, b) { return b[2] + b[3] - a[2] - a[3]; }).slice(0, 25).forEach(function (r) { print(r.join("\t")); })'
echo "::endgroup::"

# A clean shutdown checkpoints everything, so the copy needs no journal recovery.
docker stop -t 120 "$CONTAINER" >/dev/null
sudo du -sh "$WORK/data"
sudo tar -C "$WORK/data" --exclude=./diagnostic.data --exclude=./mongod.lock -cf - . | zstd -T0 -3 -q -o "$OUT" -f
ls -lh "$OUT"
