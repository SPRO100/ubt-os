#!/usr/bin/env bash
set -Eeuo pipefail

: "${WEBHOOK_SIGNATURE_V2:?WEBHOOK_SIGNATURE_V2 is required}"
: "${WEBHOOK_MAX_CLOCK_SKEW_SECONDS:?WEBHOOK_MAX_CLOCK_SKEW_SECONDS is required}"
: "${WEBHOOK_REPLAY_TTL_SECONDS:?WEBHOOK_REPLAY_TTL_SECONDS is required}"

if [[ ! "${WEBHOOK_MAX_CLOCK_SKEW_SECONDS}" =~ ^[1-9][0-9]*$ ]]; then
  echo "WEBHOOK_MAX_CLOCK_SKEW_SECONDS must be a positive integer." >&2
  exit 1
fi
if [[ ! "${WEBHOOK_REPLAY_TTL_SECONDS}" =~ ^[1-9][0-9]*$ ]]; then
  echo "WEBHOOK_REPLAY_TTL_SECONDS must be a positive integer." >&2
  exit 1
fi

minimum_replay_ttl=$((WEBHOOK_MAX_CLOCK_SKEW_SECONDS * 2 + 60))
if (( WEBHOOK_REPLAY_TTL_SECONDS < minimum_replay_ttl )); then
  echo "WEBHOOK_REPLAY_TTL_SECONDS must be at least ${minimum_replay_ttl}." >&2
  exit 1
fi

if [[ -z "${WEBHOOK_SECRET:-}" && -z "${AGENTS_API_TOKEN:-}" ]]; then
  echo "WEBHOOK_SECRET or AGENTS_API_TOKEN is required for protected routes." >&2
  exit 1
fi

if [[ "${WEBHOOK_SIGNATURE_V2}" == "false" ]]; then
  if [[ "${REQUIRE_WEBHOOK_SIGNATURE_V2:-false}" == "true" ]]; then
    echo "WEBHOOK_SIGNATURE_V2=true is required by this rollout gate." >&2
    exit 1
  fi
  echo "Webhook-signature preflight staged: legacy HMAC remains available."
  exit 0
fi
if [[ "${WEBHOOK_SIGNATURE_V2}" != "true" ]]; then
  echo "WEBHOOK_SIGNATURE_V2 must be true or false." >&2
  exit 1
fi

: "${WEBHOOK_SECRET:?WEBHOOK_SECRET is required}"
if [[ -z "${REDIS_URL:-}" && -z "${REDIS_PASSWORD:-}" ]]; then
  echo "REDIS_URL or REDIS_PASSWORD is required for webhook replay protection." >&2
  exit 1
fi

echo "Signed-webhook replay-protection preflight passed."
