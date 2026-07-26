#!/usr/bin/env bash
set -Eeuo pipefail

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "${script_dir}/.." && pwd)"

cd -- "${repo_root}"
git fetch origin main
git switch main
git pull --ff-only origin main

bash "${script_dir}/tls-preflight.sh"
bash "${script_dir}/webhook-signature-preflight.sh"
bash "${script_dir}/security-foundation-preflight.sh"
bash "${script_dir}/domain-foundation-preflight.sh"
bash "${script_dir}/integration-token-preflight.sh"
bash "${script_dir}/publish-dashboard-bff.sh"
docker compose up -d --force-recreate api nginx

curl --fail --silent --show-error \
  "https://${UBT_DOMAIN}/api/v1/health/live" >/dev/null

echo "BFF dashboard deployed behind the verified TLS edge."
