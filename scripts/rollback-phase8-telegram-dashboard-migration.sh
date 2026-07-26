#!/usr/bin/env bash
set -Eeuo pipefail

: "${DATABASE_URL:?DATABASE_URL is required}"

if [[ "${TELEGRAM_V2:-}" != "false" ]] \
  || [[ "${DASHBOARD_V3:-}" != "false" ]]; then
  echo "Перед компенсацией выключите TELEGRAM_V2 и DASHBOARD_V3." >&2
  exit 1
fi
if [[ "${CONFIRM_PHASE8_ROLLBACK:-}" != "drop-empty-phase8-telegram-dashboard" ]]; then
  echo "Задайте CONFIRM_PHASE8_ROLLBACK=drop-empty-phase8-telegram-dashboard." >&2
  exit 1
fi

command -v psql >/dev/null 2>&1 || {
  echo "Отсутствует обязательная команда: psql" >&2
  exit 1
}

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "${script_dir}/.." && pwd)"
psql "${DATABASE_URL}" --set=ON_ERROR_STOP=1 \
  --file="${repo_root}/deploy/23_telegram_dashboard_reporting.rollback.sql"

echo "Empty-only компенсация Phase 8 применена."
