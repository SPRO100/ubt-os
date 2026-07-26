#!/usr/bin/env bash
set -Eeuo pipefail

: "${DATABASE_URL:?DATABASE_URL is required}"

if [[ "${ATTRIBUTION_V7:-}" != "false" ]]; then
  echo "Перед компенсацией установите ATTRIBUTION_V7=false." >&2
  exit 1
fi
if [[ "${CONFIRM_PHASE7_ROLLBACK:-}" != "drop-empty-phase7-attribution" ]]; then
  echo "Задайте CONFIRM_PHASE7_ROLLBACK=drop-empty-phase7-attribution." >&2
  exit 1
fi

command -v psql >/dev/null 2>&1 || {
  echo "Отсутствует обязательная команда: psql" >&2
  exit 1
}

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "${script_dir}/.." && pwd)"
psql "${DATABASE_URL}" --set=ON_ERROR_STOP=1 \
  --file="${repo_root}/deploy/22_attribution_economics.rollback.sql"

echo "Empty-only компенсация Attribution и Economics Phase 7 применена."
