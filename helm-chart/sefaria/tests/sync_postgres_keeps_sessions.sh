#!/usr/bin/env bash
# Runs the script of the weekly production-to-staging PostgreSQL sync cronjob against a throwaway local cluster
# and checks what happens to django_session. Needs helm, ruby and the PostgreSQL server binaries on PATH
# (or PG_BINDIR). Usage: helm-chart/sefaria/tests/sync_postgres_keeps_sessions.sh
set -euo pipefail
CHART="$(cd "$(dirname "$0")/.." && pwd)"
[[ -z "${PG_BINDIR:-}" ]] || export PATH="$PG_BINDIR:$PATH"
WORK="$(mktemp -d /tmp/pgsync.XXXXXX)"
trap 'pg_ctl -D "$WORK/data" -m immediate stop >/dev/null 2>&1 || true; rm -rf "$WORK"' EXIT

initdb -D "$WORK/data" -U postgres --auth=trust >/dev/null
pg_ctl -D "$WORK/data" -o "-k $WORK -c listen_addresses=''" -l "$WORK/postgres.log" -w start >/dev/null

export PGHOST="$WORK" PGUSER=postgres
sql() { psql -X -v ON_ERROR_STOP=1 -d "$1" -tAc "$2"; }

# Stand-in for production: the tables the job touches, plus one production session.
sql postgres "CREATE DATABASE prod;" >/dev/null
sql prod "
  CREATE TABLE django_session (session_key varchar(40) PRIMARY KEY, session_data text NOT NULL, expire_date timestamptz NOT NULL);
  CREATE TABLE powered_by_apikey (id int, key text, project_id int, label text, allowed_origins text, revoked_at timestamptz);
  CREATE TABLE api_project (id int, tier_id int, deleted_at timestamptz);
  CREATE TABLE api_tier (id int, per_minute_per_project int);
  CREATE TABLE api_tier_meter_limit (tier_id int, meter text, monthly_per_project int);
  INSERT INTO django_session VALUES ('production-session', 'x', now() + interval '1 day');" >/dev/null
pg_dump -Fc -f "$WORK/pg.dump" prod
sql postgres "CREATE ROLE auth_service_reader_staging;" >/dev/null

helm template sync "$CHART" --show-only templates/cronjob/sync-postgres-production-data.yaml \
  --set cronJobs.syncPostgresProductionData.enabled=true --set deployEnv=sefariastaging \
  --set postgres.db=sefariastaging --set postgres.host="$WORK" --set backup.postgres.version=18 \
  | ruby -ryaml -e 'puts YAML.load(STDIN.read)["spec"]["jobTemplate"]["spec"]["template"]["spec"]["containers"][0]["args"][1]' \
  | sed "s#/storage#$WORK#g" > "$WORK/sync.sh"

run_sync() {
  DATABASES_HOST="$WORK" DATABASES_USER=postgres DATABASES_PASSWORD=unused bash "$WORK/sync.sh" > "$WORK/sync.log" 2>&1 \
    || { cat "$WORK/sync.log"; echo "FAIL: the sync script exited non-zero"; exit 1; }
}
expect_sessions() {
  local got
  got="$(sql sefariastaging "SELECT coalesce(string_agg(session_key, ',' ORDER BY session_key), '') FROM django_session;")"
  [[ "$got" == "$1" ]] || { echo "FAIL: $2: expected sessions '$1', got '$got'"; exit 1; }
  echo "ok: $2"
}

run_sync
expect_sessions "" "first sync (no database yet) copies no production session"

sql sefariastaging "INSERT INTO django_session VALUES ('staging-session', 'y', now() + interval '1 day');" >/dev/null
run_sync
expect_sessions "staging-session" "a later sync keeps this environment's sessions"
