#!/usr/bin/env bash
# Restore the four semantic-search tables (chunking_schemes, embedding_models, chunk_metadata,
# vectors) from an explicitly given prod pgvector dump into the dev pgvector instance
# (pod pgvector-0, namespace default).
#
# DEV CLUSTER ONLY: that pgvector instance is shared by staging and every cauldron, so any
# context other than the development one is refused (exit 2), also in --dry-run.
#
# Usage:
#   restore-pgvector-tables-dev.sh [--dry-run | --apply] [--context <ctx>] (--backup <gs://obj> | --source-pod <pod>) [--date <YYYYMMDD>]
#     --dry-run  (default) print every command, run nothing against a cluster or bucket
#     --apply    actually run; requires --backup or --source-pod (not both)
#     --backup   gs:// object of a fresh custom-format archive made with
#                pg_dump -Fc -t chunking_schemes -t embedding_models -t chunk_metadata -t vectors
#                (never auto-picked; the archive must list all four as TABLE DATA, else refused)
#     --source-pod  temporary Postgres pod in the dev cluster holding a copy of a prod snapshot
#                (scripts/k8s/pgvector-prod-copy-dev.yaml); the four tables are checked there, then
#                streamed pg_dump | pg_restore from inside that pod (detached, polled) into dev pgvector
#     --date     suffix for the renamed legacy tables (default: today)
#
# Steps: check the archive, snapshot, refuse if chunk_metadata or a new-layout vectors already
# holds rows, rename the OLD-layout vectors (it has chunk_id and no chunk_metadata_id) and the old
# chunking_schemes and embedding_models (when chunk_metadata does not exist yet) to
# *_legacy_<date> with their indexes, constraints and sequences (foreign keys follow the renamed
# tables), pg_restore the four tables, apply schema.sql, fail on INVALID indexes, reset
# sequences, grant SELECT to the app role.
#
# Credentials come only from the pod's own env (PGVECTOR_USER, PGVECTOR_PASSWORD); nothing secret
# is printed. Nothing is ever dropped automatically.
#
# rollback: drop table chunking_schemes, embedding_models, chunk_metadata, vectors (the four restored tables); then rename
#           vectors_legacy_<date>, chunking_schemes_legacy_<date> and embedding_models_legacy_<date> back
#           (alter table <name>_legacy_<date> rename to <name>), and rename their *_legacy_<date> indexes,
#           constraints and sequences back too
set -euo pipefail

DEV_CONTEXT="gke_development-205018_us-east1-b_cluster-1"
CONTEXT="$DEV_CONTEXT"
NAMESPACE="default"
POD="pgvector-0"
BACKUP=""
SOURCE_POD=""
DATE="$(date +%Y%m%d)"
APPLY=0
MWM="2GB"
TABLES="chunking_schemes embedding_models chunk_metadata vectors"
SCHEMA_SQL="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/semantic_search/sql/schema.sql"

while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) APPLY=0 ;;
    --apply) APPLY=1 ;;
    --context) CONTEXT="${2:?--context needs a value}"; shift ;;
    --backup) BACKUP="${2:?--backup needs a value}"; shift ;;
    --source-pod) SOURCE_POD="${2:?--source-pod needs a value}"; shift ;;
    --date) DATE="${2:?--date needs a value}"; shift ;;
    *) echo "unknown argument: $1" >&2; exit 64 ;;
  esac
  shift
done

if [ "$CONTEXT" != "$DEV_CONTEXT" ]; then
  echo "refusing context '$CONTEXT': this script only runs against $DEV_CONTEXT" >&2
  exit 2
fi

if [ -n "$BACKUP" ] && [ -n "$SOURCE_POD" ]; then
  echo "--backup and --source-pod are mutually exclusive" >&2; exit 64
fi
if [ "$APPLY" -eq 1 ]; then
  { [ -n "$BACKUP" ] || [ -n "$SOURCE_POD" ]; } || { echo "--apply requires --backup gs://... or --source-pod <pod> (no automatic pick)" >&2; exit 64; }
  if [ -n "$BACKUP" ]; then
    case "$BACKUP" in gs://*) ;; *) echo "--backup must be a gs:// object, got '$BACKUP'" >&2; exit 64 ;; esac
  fi
fi
[ -n "$BACKUP" ] || [ -n "$SOURCE_POD" ] || BACKUP="<gs://...>"

KXI=(kubectl --context "$CONTEXT" -n "$NAMESPACE" exec -i "$POD" --)
# Run inside the pod so the password never leaves it.
# shellcheck disable=SC2016  # the single quotes are deliberate: expansion happens in the pod
PSQL='PGPASSWORD="$PGVECTOR_PASSWORD" psql -h localhost -U "$PGVECTOR_USER" -d "${PGVECTOR_DB:-pgvector}" -v ON_ERROR_STOP=1 -v app_role="$PGVECTOR_USER"'
PSQL_MWM="PGOPTIONS=\"-c maintenance_work_mem=$MWM\" $PSQL"
# shellcheck disable=SC2016  # same: expanded in the pod
PGRESTORE='PGPASSWORD="$PGVECTOR_PASSWORD" pg_restore'
RESTORE="PGOPTIONS=\"-c maintenance_work_mem=$MWM\" $PGRESTORE -h localhost -U \"\$PGVECTOR_USER\" -d \"\${PGVECTOR_DB:-pgvector}\" --no-owner --no-privileges --exit-on-error -t chunking_schemes -t embedding_models -t chunk_metadata -t vectors"

show() { printf '+ %s\n' "$*"; }

if [ "$APPLY" -eq 1 ]; then echo "mode: APPLY ($CONTEXT)"; else echo "mode: DRY-RUN (nothing is run)"; fi
if [ -n "$SOURCE_POD" ]; then echo "source pod: $SOURCE_POD"; else echo "backup: $BACKUP"; fi
echo "legacy suffix: _legacy_$DATE"

# SQL goes over stdin so the pod's shell never re-expands it ($$, quotes).
run_sql() { # run_sql <sql> [psql-prefix]
  local cmd="${2:-$PSQL}"
  show "printf '%s\\n' \"$1\" | ${KXI[*]} sh -c '$cmd -f -'"
  if [ "$APPLY" -eq 1 ]; then printf '%s\n' "$1" | "${KXI[@]}" sh -c "$cmd -f -"; fi
}

if [ -n "$SOURCE_POD" ]; then
  KXS=(kubectl --context "$CONTEXT" -n "$NAMESPACE" exec "$SOURCE_POD" --)
  SRC_PSQL=(psql -U pgvector -h /var/run/postgresql -d pgvector -tAc)
  echo "== stage 0: the four tables must exist in $SOURCE_POD (to_regclass), with their row counts"
  for t in $TABLES; do
    show "${KXS[*]} ${SRC_PSQL[*]} \"select to_regclass('public.$t')\""
    show "${KXS[*]} ${SRC_PSQL[*]} \"select '$t', count(*) from $t\""
    if [ "$APPLY" -eq 1 ]; then
      reg="$("${KXS[@]}" "${SRC_PSQL[@]}" "select to_regclass('public.$t')")"
      if [ -z "$reg" ]; then
        echo "source pod $SOURCE_POD has no table '$t'; refusing to restore" >&2
        exit 3
      fi
      "${KXS[@]}" "${SRC_PSQL[@]}" "select '$t', count(*) from $t"
    fi
  done
else
echo "== stage 0: the archive must list all four tables as TABLE DATA (pg_restore -l)"
show "gcloud storage cat $BACKUP | ${KXI[*]} sh -c '$PGRESTORE -l'   # must show TABLE DATA for: $TABLES"
if [ "$APPLY" -eq 1 ]; then
  toc="$(gcloud storage cat "$BACKUP" | "${KXI[@]}" sh -c "$PGRESTORE -l" || true)"
  for t in $TABLES; do
    if ! printf '%s\n' "$toc" | grep -Eq " TABLE DATA [^ ]+ $t( |\$)"; then
      echo "backup $BACKUP has no TABLE DATA entry for '$t'; refusing to restore" >&2
      exit 3
    fi
  done
  echo "archive ok: all four tables present"
fi
fi

echo "== stage 1: snapshot (tables and row counts before any change)"
run_sql "select relname, n_live_tup from pg_stat_user_tables order by relname"

echo "== stage 2: stop if chunk_metadata or a new-layout vectors already holds rows (run the rollback first; nothing is dropped here)"
read -r -d '' PRECHECK <<'EOF' || true
DO $$
DECLARE t text; n bigint;
BEGIN
  FOREACH t IN ARRAY ARRAY['chunk_metadata'] LOOP
    IF to_regclass('public.' || t) IS NOT NULL THEN
      EXECUTE format('select count(*) from public.%I', t) INTO n;
      IF n > 0 THEN
        RAISE EXCEPTION 'table % already has % rows: run the rollback (see the header of restore-pgvector-tables-dev.sh) first; nothing was changed', t, n;
      END IF;
    END IF;
  END LOOP;
  IF to_regclass('public.vectors') IS NOT NULL
     AND EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='public' AND table_name='vectors' AND column_name='chunk_metadata_id') THEN
    EXECUTE 'select count(*) from public.vectors' INTO n;
    IF n > 0 THEN
      RAISE EXCEPTION 'new-layout vectors already has % rows: run the rollback (see the header of restore-pgvector-tables-dev.sh) first; nothing was changed', n;
    END IF;
  END IF;
END $$
EOF
run_sql "$PRECHECK"

echo "== stage 3: rename the OLD-layout vectors (has chunk_id, no chunk_metadata_id) to vectors_legacy_$DATE and, while chunk_metadata does not exist, chunking_schemes and embedding_models to *_legacy_$DATE, each with its indexes, constraints and sequence"
read -r -d '' RENAME <<'EOF' || true
DO $$
DECLARE
  r record;
  tbl text;
  leg text;
  seqname text;
  stmt text;
  do_rename boolean;
BEGIN
  FOREACH tbl IN ARRAY ARRAY['vectors','chunking_schemes','embedding_models'] LOOP
    leg := tbl || '_legacy_@DATE@';
    IF tbl = 'vectors' THEN
      do_rename := to_regclass('public.vectors') IS NOT NULL
        AND EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='public' AND table_name='vectors' AND column_name='chunk_id')
        AND NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='public' AND table_name='vectors' AND column_name='chunk_metadata_id');
    ELSE
      do_rename := to_regclass('public.' || tbl) IS NOT NULL AND to_regclass('public.chunk_metadata') IS NULL;
    END IF;
    IF do_rename THEN
      stmt := format('ALTER TABLE public.%I RENAME TO %I', tbl, leg);
      RAISE NOTICE '%', stmt;
      EXECUTE stmt;
      FOR r IN SELECT conname FROM pg_constraint
               WHERE conrelid = ('public.' || leg)::regclass AND contype IN ('p','u','f','c','x') LOOP
        stmt := format('ALTER TABLE public.%I RENAME CONSTRAINT %I TO %I', leg, r.conname, r.conname || '_legacy_@DATE@');
        RAISE NOTICE '%', stmt;
        EXECUTE stmt;
      END LOOP;
      FOR r IN SELECT indexname FROM pg_indexes
               WHERE schemaname = 'public' AND tablename = leg AND indexname NOT LIKE '%\_legacy\_@DATE@' LOOP
        stmt := format('ALTER INDEX public.%I RENAME TO %I', r.indexname, r.indexname || '_legacy_@DATE@');
        RAISE NOTICE '%', stmt;
        EXECUTE stmt;
      END LOOP;
      SELECT c.relname INTO seqname FROM pg_class c
        WHERE c.oid = pg_get_serial_sequence('public.' || leg, 'id')::regclass;
      IF seqname IS NOT NULL THEN
        stmt := format('ALTER SEQUENCE public.%I RENAME TO %I', seqname, seqname || '_legacy_@DATE@');
        RAISE NOTICE '%', stmt;
        EXECUTE stmt;
      END IF;
    ELSE
      RAISE NOTICE '%: missing, not the old layout, or chunk_metadata already exists: nothing renamed', tbl;
    END IF;
  END LOOP;
END $$
EOF
RENAME="${RENAME//@DATE@/$DATE}"
run_sql "$RENAME"
echo "   statements generated at apply time (one per object found):"
echo "   ALTER TABLE vectors RENAME TO vectors_legacy_$DATE   (only the old chunk_id layout)"
echo "   ALTER TABLE chunking_schemes RENAME TO chunking_schemes_legacy_$DATE   (only while chunk_metadata does not exist)"
echo "   ALTER TABLE embedding_models RENAME TO embedding_models_legacy_$DATE   (only while chunk_metadata does not exist)"
echo "   for each renamed table <t>_legacy_$DATE:"
echo "   ALTER TABLE <t>_legacy_$DATE RENAME CONSTRAINT <con> TO <con>_legacy_$DATE   (each of pg_constraint)"
echo "   ALTER INDEX <idx> RENAME TO <idx>_legacy_$DATE   (each of pg_indexes not already renamed)"
echo "   ALTER SEQUENCE <seq from pg_get_serial_sequence> RENAME TO <seq>_legacy_$DATE"

if [ -n "$SOURCE_POD" ]; then
  echo "== stage 4: pg_dump | pg_restore --no-owner --no-privileges of the four tables, run inside $SOURCE_POD (detached)"
  # Expanded inside the pod: the password stays in the pod's env and is never printed here.
  # shellcheck disable=SC2016
  SRC_RESTORE='nohup sh -c "PGOPTIONS=\"-c maintenance_work_mem='"$MWM"'\" pg_dump -Fc -U pgvector -h /var/run/postgresql -d pgvector -t chunking_schemes -t embedding_models -t chunk_metadata -t vectors | PGPASSWORD=\"$PGVECTOR_PASSWORD\" pg_restore --no-owner --no-privileges --exit-on-error -h pgvector.default.svc.cluster.local -U \"$PGVECTOR_USER\" -d pgvector; echo EXIT=\$?" > /tmp/restore.log 2>&1 &'
  show "${KXS[*]} sh -c '$SRC_RESTORE'"
  show "poll every 30s: ${KXS[*]} sh -c 'grep ^EXIT= /tmp/restore.log' until an EXIT= line appears"
  if [ "$APPLY" -eq 1 ]; then
    "${KXS[@]}" sh -c "$SRC_RESTORE"
    exitline=""
    while [ -z "$exitline" ]; do
      sleep 30
      printf '.'
      exitline="$("${KXS[@]}" sh -c 'grep "^EXIT=" /tmp/restore.log 2>/dev/null | tail -1' || true)"
    done
    echo
    echo "$exitline"
    if [ "$exitline" != "EXIT=0" ]; then
      "${KXS[@]}" sh -c 'tail -n 5 /tmp/restore.log' || true
      echo "restore inside $SOURCE_POD failed; stopping before schema.sql" >&2
      exit 4
    fi
  fi
else
echo "== stage 4: pg_restore --no-owner --no-privileges of the four tables from the backup"
show "gcloud storage cat $BACKUP | ${KXI[*]} sh -c '$RESTORE'"
if [ "$APPLY" -eq 1 ]; then
  gcloud storage cat "$BACKUP" | "${KXI[@]}" sh -c "$RESTORE"
fi
fi

echo "== stage 5: apply semantic_search/sql/schema.sql (autocommit, ON_ERROR_STOP, maintenance_work_mem=$MWM) to create anything missing"
show "${KXI[*]} sh -c '$PSQL_MWM -f -' < $SCHEMA_SQL"
if [ "$APPLY" -eq 1 ]; then "${KXI[@]}" sh -c "$PSQL_MWM -f -" < "$SCHEMA_SQL"; fi

echo "== stage 6: fail if any INVALID index exists"
run_sql "DO \$\$ BEGIN IF EXISTS (SELECT 1 FROM pg_index WHERE NOT indisvalid) THEN RAISE EXCEPTION 'INVALID indexes: %', (SELECT string_agg(indexrelid::regclass::text, ', ') FROM pg_index WHERE NOT indisvalid); END IF; END \$\$"

echo "== stage 7: reset identity sequences with setval (empty tables start at 1)"
for t in $TABLES; do
  run_sql "select setval(pg_get_serial_sequence('$t','id'), coalesce(max(id),0)+1, false) from $t"
done

echo "== stage 8: GRANT SELECT to the app role"
for t in $TABLES; do
  run_sql "GRANT SELECT ON $t TO :\"app_role\""
done

echo "== stage 9: row counts of the four tables"
for t in $TABLES; do
  run_sql "select '$t' as tbl, count(*) from $t"
done
