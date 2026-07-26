#!/usr/bin/env bash
set -Eeuo pipefail

: "${DATABASE_URL:?DATABASE_URL is required}"
: "${INTEGRATION_TOKENS_BACKUP_MANIFEST:?INTEGRATION_TOKENS_BACKUP_MANIFEST is required}"

for command_name in psql sha256sum; do
  command -v "${command_name}" >/dev/null 2>&1 || {
    echo "Missing required command: ${command_name}" >&2
    exit 1
  }
done

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "${script_dir}/.." && pwd)"
manifest_dir="$(cd -- "$(dirname -- "${INTEGRATION_TOKENS_BACKUP_MANIFEST}")" && pwd)"
manifest_name="$(basename -- "${INTEGRATION_TOKENS_BACKUP_MANIFEST}")"

(
  cd -- "${manifest_dir}"
  sha256sum --check "${manifest_name}"
)

psql \
  "${DATABASE_URL}" \
  --set=ON_ERROR_STOP=1 \
  --file="${repo_root}/deploy/14_encrypt_integration_credentials.sql"

echo "Integration-token schema applied after verified encrypted backup."
