#!/usr/bin/env bash
set -Eeuo pipefail

: "${DATABASE_URL:?DATABASE_URL is required}"

if [[ "${CONTENT_V3:-}" != "false" ]]; then
  echo "Перед компенсацией установите CONTENT_V3=false." >&2
  exit 1
fi
if [[ "${CONFIRM_PHASE5_ROLLBACK:-}" != "drop-empty-phase5-content-v3" ]]; then
  echo "Для продолжения задайте CONFIRM_PHASE5_ROLLBACK=drop-empty-phase5-content-v3." >&2
  exit 1
fi

command -v psql >/dev/null 2>&1 || {
  echo "Отсутствует обязательная команда: psql" >&2
  exit 1
}

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "${script_dir}/.." && pwd)"
psql "${DATABASE_URL}" --set=ON_ERROR_STOP=1 \
  --file="${repo_root}/deploy/20_content_v3.rollback.sql"

echo "Empty-only компенсация Content 3.0 Phase 5 применена."
