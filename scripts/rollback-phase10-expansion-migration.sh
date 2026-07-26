#!/usr/bin/env bash
set -Eeuo pipefail

: "${DATABASE_URL:?DATABASE_URL is required}"

if [[ "${EXPANSION_V10:-}" != "false" ]]; then
  echo "Перед компенсацией выключите EXPANSION_V10." >&2
  exit 1
fi
if [[ "${CONFIRM_PHASE10_ROLLBACK:-}" != "drop-empty-expansion-schema" ]]; then
  echo "Задайте CONFIRM_PHASE10_ROLLBACK=drop-empty-expansion-schema." >&2
  exit 1
fi

command -v psql >/dev/null 2>&1 || {
  echo "Отсутствует обязательная команда: psql" >&2
  exit 1
}

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "${script_dir}/.." && pwd)"
psql "${DATABASE_URL}" --set=ON_ERROR_STOP=1 \
  --file="${repo_root}/deploy/25_expansion_saas_hardening.rollback.sql"

echo "Empty-only компенсация Phase 10 применена."
