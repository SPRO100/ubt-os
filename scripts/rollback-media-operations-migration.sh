#!/usr/bin/env bash
set -Eeuo pipefail

: "${DATABASE_URL:?DATABASE_URL is required}"
: "${CONFIRM_MEDIA_OPERATIONS_ROLLBACK:?CONFIRM_MEDIA_OPERATIONS_ROLLBACK is required}"
if [[ "${CONFIRM_MEDIA_OPERATIONS_ROLLBACK}" != "drop-empty-media-operations-registry" ]]; then
  echo "Refusing rollback without explicit empty-registry confirmation" >&2
  exit 1
fi
command -v psql >/dev/null 2>&1 || {
  echo "Missing required command: psql" >&2
  exit 1
}
script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "${script_dir}/.." && pwd)"
psql "${DATABASE_URL}" --set=ON_ERROR_STOP=1 --file="${repo_root}/deploy/33_media_operations_registry.rollback.sql"
