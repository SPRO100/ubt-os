#!/usr/bin/env bash
set -Eeuo pipefail

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "${script_dir}/.." && pwd)"
runtime_root="${repo_root}/dashboard-runtime"
current_dir="${runtime_root}/current"
rollback_dir="${runtime_root}/rollback"

command -v rsync >/dev/null 2>&1 || {
  echo "Missing required command: rsync" >&2
  exit 1
}

cd -- "${repo_root}/dashboard"
npm ci
npm test -- --run
npm run check:bff-bundle

mkdir -p -- "${current_dir}" "${rollback_dir}"
if find "${current_dir}" -mindepth 1 -print -quit | grep -q .; then
  rsync --archive --delete "${current_dir}/" "${rollback_dir}/"
else
  rsync --archive --delete \
    "${repo_root}/dashboard-static/" \
    "${rollback_dir}/"
fi
rsync --archive --delete \
  "${repo_root}/dashboard/dist-bff/" \
  "${current_dir}/"

echo "BFF dashboard published to ${current_dir}."
echo "Previous/legacy artifact retained in ${rollback_dir}."
