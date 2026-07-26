#!/usr/bin/env bash
set -Eeuo pipefail

: "${DATABASE_URL:?DATABASE_URL is required}"
: "${RLS_BACKUP_MANIFEST:?RLS_BACKUP_MANIFEST is required}"

command -v psql >/dev/null 2>&1 || {
  echo "Missing required command: psql" >&2
  exit 1
}
command -v sha256sum >/dev/null 2>&1 || {
  echo "Missing required command: sha256sum" >&2
  exit 1
}

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "${script_dir}/.." && pwd)"
manifest_dir="$(cd -- "$(dirname -- "${RLS_BACKUP_MANIFEST}")" && pwd)"
manifest_name="$(basename -- "${RLS_BACKUP_MANIFEST}")"

(
  cd -- "${manifest_dir}"
  sha256sum --check "${manifest_name}"
)

psql \
  "${DATABASE_URL}" \
  --set=ON_ERROR_STOP=1 \
  --file="${repo_root}/deploy/13_enable_rls.sql"

echo "RLS migration applied after verified encrypted backup."
