#!/usr/bin/env bash
set -Eeuo pipefail

: "${DOMAIN_V2:?DOMAIN_V2 is required}"

if [[ "${DOMAIN_V2}" == "false" ]]; then
  if [[ "${REQUIRE_DOMAIN_V2:-false}" == "true" ]]; then
    echo "DOMAIN_V2=true is required by this rollout gate." >&2
    exit 1
  fi
  echo "Domain foundation preflight staged: canonical API remains hidden."
  exit 0
fi
if [[ "${DOMAIN_V2}" != "true" ]]; then
  echo "DOMAIN_V2 must be true or false." >&2
  exit 1
fi

: "${SUPABASE_URL:?SUPABASE_URL is required}"
: "${SUPABASE_SERVICE_KEY:?SUPABASE_SERVICE_KEY is required}"

python -m ubt_os.cli.domain_foundation
python -m ubt_os.cli.phase2_operations
echo "Phase 2 canonical domain and operational preflight passed."
