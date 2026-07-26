#!/usr/bin/env bash
set -Eeuo pipefail

: "${DATABASE_URL:?DATABASE_URL is required}"
: "${PHASE10_BACKUP_MANIFEST:?PHASE10_BACKUP_MANIFEST is required}"

for command_name in psql sha256sum; do
  command -v "${command_name}" >/dev/null 2>&1 || {
    echo "Отсутствует обязательная команда: ${command_name}" >&2
    exit 1
  }
done

if [[ "${EXPANSION_V10:-false}" != "false" ]]; then
  echo "Перед migration 25 установите EXPANSION_V10=false." >&2
  exit 1
fi

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "${script_dir}/.." && pwd)"
manifest_dir="$(cd -- "$(dirname -- "${PHASE10_BACKUP_MANIFEST}")" && pwd)"
manifest_name="$(basename -- "${PHASE10_BACKUP_MANIFEST}")"

(cd -- "${manifest_dir}" && sha256sum --check "${manifest_name}")
psql "${DATABASE_URL}" --set=ON_ERROR_STOP=1 \
  --file="${repo_root}/deploy/25_expansion_saas_hardening.sql"

echo "Схема controlled expansion Phase 10 применена после проверки backup."
