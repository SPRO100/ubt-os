#!/usr/bin/env bash
set -Eeuo pipefail

: "${DATABASE_URL:?DATABASE_URL is required}"
: "${DOMAIN_FOUNDATION_BACKUP_MANIFEST:?DOMAIN_FOUNDATION_BACKUP_MANIFEST is required}"

for command_name in psql sha256sum; do
  command -v "${command_name}" >/dev/null 2>&1 || {
    echo "Missing required command: ${command_name}" >&2
    exit 1
  }
done

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "${script_dir}/.." && pwd)"
manifest_dir="$(cd -- "$(dirname -- "${DOMAIN_FOUNDATION_BACKUP_MANIFEST}")" && pwd)"
manifest_name="$(basename -- "${DOMAIN_FOUNDATION_BACKUP_MANIFEST}")"

(
  cd -- "${manifest_dir}"
  sha256sum --check "${manifest_name}"
)

psql \
  "${DATABASE_URL}" \
  --set=ON_ERROR_STOP=1 \
  --file="${repo_root}/deploy/16_domain_foundation.sql"

echo "Phase 2 domain foundation applied after verified encrypted backup."
