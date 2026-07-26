#!/usr/bin/env bash
set -Eeuo pipefail

: "${ENCRYPTED_TOKENS_V2:?ENCRYPTED_TOKENS_V2 is required}"

if [[ "${ENCRYPTED_TOKENS_V2}" == "false" ]]; then
  if [[ "${REQUIRE_ENCRYPTED_TOKENS_V2:-false}" == "true" ]]; then
    echo "ENCRYPTED_TOKENS_V2=true is required by this rollout gate." >&2
    exit 1
  fi
  echo "Encrypted-token preflight skipped: legacy read path is staged."
  exit 0
fi
if [[ "${ENCRYPTED_TOKENS_V2}" != "true" ]]; then
  echo "ENCRYPTED_TOKENS_V2 must be true or false." >&2
  exit 1
fi

: "${INTEGRATION_TOKEN_KEYRING_JSON:?INTEGRATION_TOKEN_KEYRING_JSON is required}"
: "${INTEGRATION_TOKEN_ACTIVE_KEY_ID:?INTEGRATION_TOKEN_ACTIVE_KEY_ID is required}"
: "${SUPABASE_URL:?SUPABASE_URL is required}"
: "${SUPABASE_SERVICE_KEY:?SUPABASE_SERVICE_KEY is required}"

python -m ubt_os.cli.integration_tokens verify
echo "Encrypted-token preflight passed."
