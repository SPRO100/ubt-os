#!/usr/bin/env bash
set -Eeuo pipefail

: "${DATABASE_URL:?DATABASE_URL is required}"

if [[ "${CONFIRM_RLS_ROLLBACK:-}" != "restore-legacy-browser-access" ]]; then
  echo "Set CONFIRM_RLS_ROLLBACK=restore-legacy-browser-access to continue." >&2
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
  --file="${repo_root}/deploy/13_enable_rls.rollback.sql"

echo "RLS rollback applied: legacy browser grants are active."
