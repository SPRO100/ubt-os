#!/usr/bin/env bash
set -Eeuo pipefail

: "${DATABASE_URL:?DATABASE_URL is required}"

if [[ "${PROJECT_BRAIN_V4:-}" != "false" ]]; then
  echo "Set PROJECT_BRAIN_V4=false before schema compensation." >&2
  exit 1
fi
if [[ "${CONFIRM_PHASE4_ROLLBACK:-}" != "drop-empty-phase4-project-brain" ]]; then
  echo "Set CONFIRM_PHASE4_ROLLBACK=drop-empty-phase4-project-brain to continue." >&2
  exit 1
fi

command -v psql >/dev/null 2>&1 || {
  echo "Missing required command: psql" >&2
  exit 1
}

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "${script_dir}/.." && pwd)"
psql "${DATABASE_URL}" --set=ON_ERROR_STOP=1 \
  --file="${repo_root}/deploy/19_project_brain.rollback.sql"

echo "Empty Phase 4 Project Brain compensation applied."
