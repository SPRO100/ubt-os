#!/usr/bin/env bash
set -Eeuo pipefail

: "${DATABASE_URL:?DATABASE_URL is required}"

if [[ "${ORCHESTRATOR_V3:-}" != "false" ]]; then
  echo "Set ORCHESTRATOR_V3=false before schema compensation." >&2
  exit 1
fi
if [[ "${CONFIRM_PHASE3_ROLLBACK:-}" != "drop-empty-phase3-control-plane" ]]; then
  echo "Set CONFIRM_PHASE3_ROLLBACK=drop-empty-phase3-control-plane to continue." >&2
  exit 1
fi

command -v psql >/dev/null 2>&1 || {
  echo "Missing required command: psql" >&2
  exit 1
}

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "${script_dir}/.." && pwd)"
psql "${DATABASE_URL}" --set=ON_ERROR_STOP=1 \
  --file="${repo_root}/deploy/18_orchestrator_control_plane.rollback.sql"

echo "Empty Phase 3 orchestrator control-plane compensation applied."
