#!/usr/bin/env bash
set -Eeuo pipefail

: "${SECURITY_AUDIT_V2:?SECURITY_AUDIT_V2 is required}"

if [[ "${SECURITY_AUDIT_V2}" == "false" ]]; then
  if [[ "${REQUIRE_SECURITY_AUDIT_V2:-false}" == "true" ]]; then
    echo "SECURITY_AUDIT_V2=true is required by this rollout gate." >&2
    exit 1
  fi
  echo "Security-audit preflight staged: structured logging remains active."
  exit 0
fi
if [[ "${SECURITY_AUDIT_V2}" != "true" ]]; then
  echo "SECURITY_AUDIT_V2 must be true or false." >&2
  exit 1
fi

: "${SUPABASE_URL:?SUPABASE_URL is required}"
: "${SUPABASE_SERVICE_KEY:?SUPABASE_SERVICE_KEY is required}"

python -m ubt_os.cli.security_foundation
echo "Durable security-audit and Telegram-identity preflight passed."
