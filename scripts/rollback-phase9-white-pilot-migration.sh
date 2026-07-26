#!/usr/bin/env bash
set -Eeuo pipefail

: "${DATABASE_URL:?DATABASE_URL is required}"

if [[ "${WHITE_PILOTS_V9:-}" != "false" ]]; then
  echo "Перед компенсацией выключите WHITE_PILOTS_V9." >&2
  exit 1
fi
if [[ "${CONFIRM_PHASE9_ROLLBACK:-}" != "drop-empty-white-pilot-schema" ]]; then
  echo "Задайте CONFIRM_PHASE9_ROLLBACK=drop-empty-white-pilot-schema." >&2
  exit 1
fi

command -v psql >/dev/null 2>&1 || {
  echo "Отсутствует обязательная команда: psql" >&2
  exit 1
}

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "${script_dir}/.." && pwd)"
psql "${DATABASE_URL}" --set=ON_ERROR_STOP=1 \
  --file="${repo_root}/deploy/24_white_pilot_canaries.rollback.sql"

echo "Empty-only компенсация Phase 9 применена."
