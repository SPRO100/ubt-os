#!/usr/bin/env bash
set -Eeuo pipefail

: "${DATABASE_URL:?DATABASE_URL is required}"

if [[ "${SECURITY_AUDIT_V2:-}" != "false" ]]; then
  echo "Set SECURITY_AUDIT_V2=false before schema rollback." >&2
  exit 1
fi
if [[ "${CONFIRM_SECURITY_FOUNDATION_ROLLBACK:-}" != "drop-empty-security-foundation" ]]; then
  echo "Set CONFIRM_SECURITY_FOUNDATION_ROLLBACK=drop-empty-security-foundation to continue." >&2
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
  --file="${repo_root}/deploy/15_security_audit_telegram_identity.rollback.sql"

echo "Empty security foundation schema rollback applied."
