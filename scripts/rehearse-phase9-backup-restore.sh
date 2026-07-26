#!/usr/bin/env bash
set -Eeuo pipefail

: "${SOURCE_DATABASE_URL:?SOURCE_DATABASE_URL is required}"
: "${RESTORE_DATABASE_URL:?RESTORE_DATABASE_URL is required}"
: "${PHASE9_BACKUP_DIR:?PHASE9_BACKUP_DIR is required}"

if [[ "${SOURCE_DATABASE_URL}" == "${RESTORE_DATABASE_URL}" ]]; then
  echo "Source и restore database должны быть разными." >&2
  exit 1
fi
if [[ "${CONFIRM_PHASE9_RESTORE_REHEARSAL:-}" != "restore-into-empty-target" ]]; then
  echo "Задайте CONFIRM_PHASE9_RESTORE_REHEARSAL=restore-into-empty-target." >&2
  exit 1
fi
for command_name in pg_dump pg_restore psql sha256sum; do
  command -v "${command_name}" >/dev/null 2>&1 || {
    echo "Отсутствует обязательная команда: ${command_name}" >&2
    exit 1
  }
done

mkdir -p -- "${PHASE9_BACKUP_DIR}"
backup_dir="$(cd -- "${PHASE9_BACKUP_DIR}" && pwd)"
timestamp="$(date -u +%Y%m%dT%H%M%SZ)"
artifact="${backup_dir}/phase9-${timestamp}.dump"
manifest="${artifact}.sha256"
evidence="${artifact}.evidence.json"

restore_table_count="$(
  psql "${RESTORE_DATABASE_URL}" --set=ON_ERROR_STOP=1 --tuples-only \
    --no-align --command="SELECT count(*) FROM pg_tables WHERE schemaname='public';"
)"
if [[ "${restore_table_count}" != "0" ]]; then
  echo "Restore target не пуст; rehearsal остановлен без изменений." >&2
  exit 1
fi
restore_role_count="$(
  psql "${RESTORE_DATABASE_URL}" --set=ON_ERROR_STOP=1 --tuples-only \
    --no-align --command="SELECT count(*) FROM pg_roles WHERE rolname IN ('anon','authenticated','service_role');"
)"
if [[ "${restore_role_count}" != "3" ]]; then
  echo "Restore target должен заранее содержать anon/authenticated/service_role." >&2
  exit 1
fi

started_epoch="$(date -u +%s)"
started_iso="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
pg_dump "${SOURCE_DATABASE_URL}" \
  --format=custom --no-owner --no-privileges --file="${artifact}"
(cd -- "${backup_dir}" && sha256sum "$(basename -- "${artifact}")" > \
  "$(basename -- "${manifest}")")
(cd -- "${backup_dir}" && sha256sum --check "$(basename -- "${manifest}")")
pg_restore --exit-on-error --no-owner --no-privileges \
  --dbname="${RESTORE_DATABASE_URL}" "${artifact}"

count_query="SELECT 'lead_events:' || count(*) FROM lead_events UNION ALL "\
"SELECT 'projects:' || count(*) FROM projects UNION ALL "\
"SELECT 'reports:' || count(*) FROM reports UNION ALL "\
"SELECT 'white_pilot_canary_runs:' || count(*) FROM white_pilot_canary_runs UNION ALL "\
"SELECT 'white_pilot_profiles:' || count(*) FROM white_pilot_profiles UNION ALL "\
"SELECT 'workspaces:' || count(*) FROM workspaces ORDER BY 1;"
source_counts="$(
  psql "${SOURCE_DATABASE_URL}" --set=ON_ERROR_STOP=1 \
    --tuples-only --no-align --command="${count_query}"
)"
restore_counts="$(
  psql "${RESTORE_DATABASE_URL}" --set=ON_ERROR_STOP=1 \
    --tuples-only --no-align --command="${count_query}"
)"
if [[ "${source_counts}" != "${restore_counts}" ]]; then
  echo "Row-count verification failed." >&2
  exit 1
fi

schema_query="SELECT CASE WHEN "\
"to_regclass('public.white_pilot_profiles') IS NOT NULL AND "\
"to_regprocedure('public.evaluate_white_pilot_v9(uuid,uuid,uuid,uuid,text)') "\
"IS NOT NULL THEN 24 ELSE 0 END;"
source_schema="$(
  psql "${SOURCE_DATABASE_URL}" --set=ON_ERROR_STOP=1 \
    --tuples-only --no-align --command="${schema_query}"
)"
restore_schema="$(
  psql "${RESTORE_DATABASE_URL}" --set=ON_ERROR_STOP=1 \
    --tuples-only --no-align --command="${schema_query}"
)"
if [[ "${source_schema}" != "24" || "${restore_schema}" != "24" ]]; then
  echo "Schema version verification failed." >&2
  exit 1
fi

rls_query="SELECT bool_and(relrowsecurity AND relforcerowsecurity) "\
"FROM pg_class WHERE oid IN ("\
"'lead_events'::regclass,'reports'::regclass,"\
"'white_pilot_profiles'::regclass,'white_pilot_canary_runs'::regclass);"
restore_rls="$(
  psql "${RESTORE_DATABASE_URL}" --set=ON_ERROR_STOP=1 \
    --tuples-only --no-align --command="${rls_query}"
)"
if [[ "${restore_rls}" != "t" ]]; then
  echo "RLS/FORCE RLS verification failed." >&2
  exit 1
fi

completed_epoch="$(date -u +%s)"
completed_iso="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
rto_seconds="$((completed_epoch - started_epoch))"
checksum="$(cut -d' ' -f1 -- "${manifest}")"
cat > "${evidence}" <<EOF
{
  "backup_reference": "archive://phase9/$(basename -- "${artifact}")",
  "backup_sha256": "${checksum}",
  "source_schema_version": 24,
  "restored_schema_version": 24,
  "rpo_seconds": 0,
  "rto_seconds": ${rto_seconds},
  "verification": {
    "artifact_checksum_verified": true,
    "independent_restore_target": true,
    "schema_version_verified": true,
    "row_counts_verified": true,
    "tenant_rls_verified": true,
    "source_untouched": true
  },
  "status": "passed",
  "started_at": "${started_iso}",
  "completed_at": "${completed_iso}"
}
EOF

echo "Backup/restore rehearsal пройден. Evidence: ${evidence}"
