#!/usr/bin/env bash
set -Eeuo pipefail

: "${DATABASE_URL:?DATABASE_URL is required}"

if [[ "${DOMAIN_V2:-}" != "false" ]]; then
  echo "Set DOMAIN_V2=false before schema rollback." >&2
  exit 1
fi
if [[ "${CONFIRM_PHASE2_OPERATIONS_ROLLBACK:-}" != "drop-empty-phase2-operations" ]]; then
  echo "Set CONFIRM_PHASE2_OPERATIONS_ROLLBACK=drop-empty-phase2-operations to continue." >&2
  exit 1
fi

command -v psql >/dev/null 2>&1 || {
  echo "Missing required command: psql" >&2
  exit 1
}

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "${script_dir}/.." && pwd)"

psql \
  "${DATABASE_URL}" \
  --set=ON_ERROR_STOP=1 \
  --file="${repo_root}/deploy/17_server_tasks_durable_jobs.rollback.sql"

echo "Empty Phase 2 task/job schema rollback applied."
