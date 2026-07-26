#!/usr/bin/env bash
set -Eeuo pipefail

: "${DATABASE_URL:?DATABASE_URL is required}"

if [[ "${PUBLICATION_V6:-}" != "false" ]]; then
  echo "Перед компенсацией установите PUBLICATION_V6=false." >&2
  exit 1
fi
if [[ "${CONFIRM_PHASE6_ROLLBACK:-}" != "drop-empty-phase6-publication-fleet" ]]; then
  echo "Задайте CONFIRM_PHASE6_ROLLBACK=drop-empty-phase6-publication-fleet." >&2
  exit 1
fi

command -v psql >/dev/null 2>&1 || {
  echo "Отсутствует обязательная команда: psql" >&2
  exit 1
}

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "${script_dir}/.." && pwd)"
psql "${DATABASE_URL}" --set=ON_ERROR_STOP=1 \
  --file="${repo_root}/deploy/21_publication_fleet.rollback.sql"

echo "Empty-only компенсация Publication Service Phase 6 применена."
