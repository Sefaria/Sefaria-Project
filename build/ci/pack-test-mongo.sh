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

# Collections the specs start empty: their accounts are created for each run, and write their own records.
# Dropped and recreated with the same indexes, so queries behave as they do with data.
docker exec "$CONTAINER" mongo --quiet sefaria --eval '
  ["user_last_place", "user_history", "following", "profiles", "notes", "user_story", "notifications"].forEach(function (name) {
    if (db.getCollectionNames().indexOf(name) < 0) return;
    var indexes = db[name].getIndexes().filter(function (i) { return i.name !== "_id_"; });
    db[name].drop();
    db.createCollection(name);
    indexes.forEach(function (i) {
      var keys = i.key, options = Object.assign({}, i);
      delete options.key; delete options.v; delete options.ns;
      db[name].createIndex(keys, options);
    });
    if (db[name].countDocuments({}) !== 0) { print(name + " is not empty"); quit(1); }
    print("emptied " + name + ", kept " + indexes.length + " indexes");
  });'

# A clean shutdown checkpoints everything, so the copy needs no journal recovery.
docker stop -t 120 "$CONTAINER" >/dev/null
sudo du -sh "$WORK/data"
sudo tar -C "$WORK/data" --exclude=./diagnostic.data --exclude=./mongod.lock -cf - . | zstd -T0 -10 -q -o "$OUT" -f
ls -lh "$OUT"
