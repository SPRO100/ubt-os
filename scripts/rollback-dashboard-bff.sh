#!/usr/bin/env bash
set -Eeuo pipefail

if [[ "${CONFIRM_DASHBOARD_ROLLBACK:-}" != "restore-legacy-dashboard" ]]; then
  echo "Set CONFIRM_DASHBOARD_ROLLBACK=restore-legacy-dashboard to continue." >&2
  exit 1
fi

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "${script_dir}/.." && pwd)"
current_dir="${repo_root}/dashboard-runtime/current"
rollback_dir="${repo_root}/dashboard-runtime/rollback"

if [[ ! -f "${rollback_dir}/index.html" ]]; then
  echo "Rollback dashboard artifact is missing." >&2
  exit 1
fi

rsync --archive --delete "${rollback_dir}/" "${current_dir}/"
(
  cd -- "${repo_root}"
  docker compose up -d --force-recreate nginx
)

echo "Rollback dashboard restored behind the existing TLS edge."
