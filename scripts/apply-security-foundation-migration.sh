#!/usr/bin/env bash
set -Eeuo pipefail

: "${DATABASE_URL:?DATABASE_URL is required}"
: "${SECURITY_FOUNDATION_BACKUP_MANIFEST:?SECURITY_FOUNDATION_BACKUP_MANIFEST is required}"

for command_name in psql sha256sum; do
  command -v "${command_name}" >/dev/null 2>&1 || {
    echo "Missing required command: ${command_name}" >&2
    exit 1
  }
done

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "${script_dir}/.." && pwd)"
manifest_dir="$(cd -- "$(dirname -- "${SECURITY_FOUNDATION_BACKUP_MANIFEST}")" && pwd)"
manifest_name="$(basename -- "${SECURITY_FOUNDATION_BACKUP_MANIFEST}")"

(
  cd -- "${manifest_dir}"
  sha256sum --check "${manifest_name}"
)

psql \
  "${DATABASE_URL}" \
  --set=ON_ERROR_STOP=1 \
  --file="${repo_root}/deploy/15_security_audit_telegram_identity.sql"

echo "Security audit/Telegram identity schema applied after verified encrypted backup."
