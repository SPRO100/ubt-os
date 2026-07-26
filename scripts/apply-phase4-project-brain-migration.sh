#!/usr/bin/env bash
set -Eeuo pipefail

: "${DATABASE_URL:?DATABASE_URL is required}"
: "${PHASE4_BACKUP_MANIFEST:?PHASE4_BACKUP_MANIFEST is required}"

for command_name in psql sha256sum; do
  command -v "${command_name}" >/dev/null 2>&1 || {
    echo "Missing required command: ${command_name}" >&2
    exit 1
  }
done

if [[ "${PROJECT_BRAIN_V4:-false}" != "false" ]]; then
  echo "Set PROJECT_BRAIN_V4=false before applying migration 19." >&2
  exit 1
fi

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "${script_dir}/.." && pwd)"
manifest_dir="$(cd -- "$(dirname -- "${PHASE4_BACKUP_MANIFEST}")" && pwd)"
manifest_name="$(basename -- "${PHASE4_BACKUP_MANIFEST}")"

(cd -- "${manifest_dir}" && sha256sum --check "${manifest_name}")
psql "${DATABASE_URL}" --set=ON_ERROR_STOP=1 \
  --file="${repo_root}/deploy/19_project_brain.sql"

echo "Phase 4 Project Brain schema applied after verified backup."
