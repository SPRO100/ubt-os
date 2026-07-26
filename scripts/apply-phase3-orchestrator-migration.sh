#!/usr/bin/env bash
set -Eeuo pipefail

: "${DATABASE_URL:?DATABASE_URL is required}"
: "${PHASE3_BACKUP_MANIFEST:?PHASE3_BACKUP_MANIFEST is required}"

for command_name in psql sha256sum; do
  command -v "${command_name}" >/dev/null 2>&1 || {
    echo "Missing required command: ${command_name}" >&2
    exit 1
  }
done

if [[ "${ORCHESTRATOR_V3:-false}" != "false" ]]; then
  echo "Set ORCHESTRATOR_V3=false before applying migration 18." >&2
  exit 1
fi

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "${script_dir}/.." && pwd)"
manifest_dir="$(cd -- "$(dirname -- "${PHASE3_BACKUP_MANIFEST}")" && pwd)"
manifest_name="$(basename -- "${PHASE3_BACKUP_MANIFEST}")"

(cd -- "${manifest_dir}" && sha256sum --check "${manifest_name}")
psql "${DATABASE_URL}" --set=ON_ERROR_STOP=1 \
  --file="${repo_root}/deploy/18_orchestrator_control_plane.sql"

echo "Phase 3 orchestrator control-plane schema applied after verified backup."
