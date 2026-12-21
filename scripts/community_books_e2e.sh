#!/usr/bin/env bash
# Bring up (or tear down) the isolated local stack the community-books Playwright spec runs against:
# a throwaway Mongo restored from the public dump, then the app behind nginx, as the Playwright e2e
# job does (build/ci/restore-test-mongo.sh, build/ci/start-e2e-app.sh). Nothing here touches a shared
# database. Safe to run again: a Mongo that already holds the dump is kept, and a stack that
# already answers is left alone.
#
#   scripts/community_books_e2e.sh up      start whatever is not running
#   scripts/community_books_e2e.sh down    stop the app, nginx, Redis and Mongo (kept for reuse), restore local_settings.py
#
# Needs the one-time root prep (hosts www.sefaria.test and voices.sefaria.test -> 127.0.0.1, certutil)
# and $HOME/sefaria-e2e/e2e.env (mode 600, untracked); the first run writes it with local test values.
# build/ci/start-e2e-app.sh overwrites sefaria/local_settings.py; the original is kept in
# $E2E_HOME/local_settings.original.py and put back once the app is up (it preloads its settings) and by `down`.
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"
E2E_HOME=${E2E_HOME:-$HOME/sefaria-e2e}
ENV_FILE="$E2E_HOME/e2e.env"
MONGO_WORK="$E2E_HOME/test-mongo"
APP_WORK="$E2E_HOME/app"
SETTINGS=sefaria/local_settings.py
SETTINGS_BACKUP="$E2E_HOME/local_settings.original.py"

write_env_file() {
  # Throwaway local accounts: the database is rebuilt from the dump, so these are not secrets.
  local pass
  pass=$(head -c 18 /dev/urandom | base64 | tr -d '/+=')
  umask 077
  cat > "$ENV_FILE" <<ENV
export PLAYWRIGHT_USER_EMAIL="e2e-user@sefaria.test"
export PLAYWRIGHT_USER_PASSWORD="$pass"
export PLAYWRIGHT_SUPERUSER_EMAIL="e2e-admin@sefaria.test"
export PLAYWRIGHT_SUPERUSER_PASSWORD="$pass"
export SANDBOX_URL="https://www.sefaria.test"
export NODE_EXTRA_CA_CERTS="$APP_WORK/tls.crt"
ENV
  chmod 600 "$ENV_FILE"
}

# The spec's cleanup runs scripts/community_books_e2e_cleanup.py from a fresh shell, and
# build/ci/local_settings_e2e.py (the settings while the stack is up) reads E2E_WORK and E2E_SECRET_KEY.
# playwright.config.ts merges this file into the spec's environment, so keep both in it. Files written
# by an earlier version of this script lack them; add what is missing.
ensure_env_vars() {
  grep -q '^export E2E_WORK=' "$ENV_FILE" || echo "export E2E_WORK=\"$APP_WORK\"" >> "$ENV_FILE"
  grep -q '^export E2E_SECRET_KEY=' "$ENV_FILE" \
    || echo "export E2E_SECRET_KEY=\"$(head -c 32 /dev/urandom | base64 | tr -d '\n')\"" >> "$ENV_FILE"
  chmod 600 "$ENV_FILE"
}

mongo_has_dump() {
  [ "$(docker exec test-mongo mongo --quiet sefaria --eval 'db.index.countDocuments({})' 2>/dev/null || echo 0)" -gt 0 ]
}

# The dump archive stores directories as 0700; the mongorestore container's root cannot read them
# here, so a tar shim opens the extracted tree to readers before the restore step.
restore_mongo() {
  local shim
  shim=$(mktemp -d)
  cat > "$shim/tar" <<'SHIM'
#!/usr/bin/env bash
/usr/bin/tar "$@" || exit $?
while [ $# -gt 1 ]; do
  if [ "$1" = "-C" ]; then chmod -R u+rwX,go+rX "$2"; fi
  shift
done
SHIM
  chmod +x "$shim/tar"
  WORK="$MONGO_WORK" PATH="$shim:$PATH" bash build/ci/restore-test-mongo.sh
  rm -rf "$shim"
  restore_settings
}

ensure_mongo() {
  if ! docker ps -a --format '{{.Names}}' | grep -qx test-mongo; then
    # (the data directory belongs to the container's mongodb user, so the host cannot look inside it)
    if docker run --rm --entrypoint test -v "$MONGO_WORK/data:/data/db" mongo:4.4 -f /data/db/WiredTiger; then
      # The container is gone but its restored data is not: reuse it instead of restoring again.
      docker run -d --name test-mongo -p 127.0.0.1:27017:27017 -v "$MONGO_WORK/data:/data/db" mongo:4.4 >/dev/null
    else
      restore_mongo
    fi
  fi
  # Cap mongod: left alone it grows to several GB, and the app's library cache then swaps or is killed.
  docker stop test-mongo >/dev/null
  docker update --memory 3g --memory-swap 3g test-mongo >/dev/null
  docker start test-mongo >/dev/null
  for _ in $(seq 1 60); do
    docker exec test-mongo mongo --quiet --eval 'db.runCommand({ping: 1}).ok' 2>/dev/null | grep -q 1 && break
    sleep 1
  done
  # An uncapped WiredTiger cache takes half the host's RAM, which starves gunicorn's library cache.
  docker exec test-mongo mongo --quiet --eval \
    'db.adminCommand({setParameter: 1, wiredTigerEngineRuntimeConfig: "cache_size=1G"})' >/dev/null
  mongo_has_dump || { echo "test-mongo exists but holds no dump: run '$0 down', remove it and retry" >&2; exit 1; }
}

stack_is_up() {
  [ "$(curl -sk -o /dev/null -w '%{http_code}' --max-time 30 https://voices.sefaria.test/)" = 200 ] \
    && [ "$(curl -sk -o /dev/null -w '%{http_code}' --max-time 30 https://www.sefaria.test/texts)" = 200 ]
}

bundles_are_current() {
  local bundle=static/bundles/server/server-bundle.js
  [ -f "$bundle" ] && [ -z "$(find static/js node -newer "$bundle" -type f \( -name '*.js' -o -name '*.jsx' -o -name '*.ts' -o -name '*.tsx' \) -print -quit)" ]
}

# start-e2e-app.sh makes nginx also listen on 127.0.0.1:80 for an http -> https redirect. On a host
# where something already holds port 80 that bind fails and nginx exits, so a docker shim drops
# that redirect server (the specs use https) from the generated nginx.conf when it is free to.
nginx_without_port_80() {
  local shim
  shim=$(mktemp -d)
  cat > "$shim/docker" <<SHIM
#!/usr/bin/env bash
if [ "\${1:-}" = run ] && [[ " \$* " == *" --name e2e-nginx "* ]]; then
  perl -0pi -e 's/\n  server \{\n    listen 127\.0\.0\.1:80;.*?\n  \}//s' "$APP_WORK/nginx.conf"
fi
exec "$(command -v docker)" "\$@"
SHIM
  chmod +x "$shim/docker"
  echo "$shim"
}

up() {
  mkdir -p "$MONGO_WORK" "$APP_WORK"
  [ -f "$ENV_FILE" ] || write_env_file
  ensure_env_vars
  # shellcheck disable=SC1090
  . "$ENV_FILE"
  ensure_mongo
  if stack_is_up; then
    echo "stack already up: https://www.sefaria.test, https://voices.sefaria.test"
    restore_settings
    return
  fi
  if [ -f "$SETTINGS" ] && ! grep -q 'E2E_WORK' "$SETTINGS"; then
    cp "$SETTINGS" "$SETTINGS_BACKUP"
  fi
  bundles_are_current && export SKIP_WEBPACK=1
  local shim
  shim=$(nginx_without_port_80)
  WORK="$APP_WORK" PYTHON="$ROOT/venv/bin/python" GUNICORN_WORKERS="${GUNICORN_WORKERS:-1}" \
    PATH="$shim:$ROOT/venv/bin:$PATH" bash build/ci/start-e2e-app.sh
  rm -rf "$shim"
  restore_settings
}

# gunicorn preloads the app, so it keeps the e2e settings it loaded; putting the original back lets
# pytest and manage.py run in this checkout without E2E_WORK/E2E_SECRET_KEY in the environment.
restore_settings() {
  if [ -f "$SETTINGS_BACKUP" ]; then cp "$SETTINGS_BACKUP" "$SETTINGS"; fi
}

down() {
  if [ -f "$APP_WORK/gunicorn.pid" ]; then kill "$(cat "$APP_WORK/gunicorn.pid")" 2>/dev/null || true; fi
  if [ -f "$APP_WORK/node.pid" ]; then kill "$(cat "$APP_WORK/node.pid")" 2>/dev/null || true; fi
  docker rm -f e2e-nginx e2e-redis >/dev/null 2>&1 || true
  docker stop test-mongo >/dev/null 2>&1 || true
  restore_settings
  echo "stack down (the restored Mongo data stays in $MONGO_WORK/data)"
}

case "${1:-}" in
  up) up ;;
  down) down ;;
  *) echo "usage: $0 up|down" >&2; exit 2 ;;
esac
