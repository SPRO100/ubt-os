#!/usr/bin/env bash
set -Eeuo pipefail

: "${DATABASE_URL:?DATABASE_URL is required}"

if [[ "${ENCRYPTED_TOKENS_V2:-}" != "false" ]]; then
  echo "Set ENCRYPTED_TOKENS_V2=false before schema rollback." >&2
  exit 1
fi
if [[ "${CONFIRM_INTEGRATION_TOKEN_ROLLBACK:-}" != "drop-encrypted-token-columns" ]]; then
  echo "Set CONFIRM_INTEGRATION_TOKEN_ROLLBACK=drop-encrypted-token-columns to continue." >&2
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
  --file="${repo_root}/deploy/14_encrypt_integration_credentials.rollback.sql"

echo "Integration-token schema rollback applied; legacy credential reads remain."
