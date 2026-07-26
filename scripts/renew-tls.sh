#!/usr/bin/env bash
set -Eeuo pipefail

: "${UBT_DOMAIN:?UBT_DOMAIN is required}"

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "${script_dir}/.." && pwd)"
cert_root="${repo_root}/certbot/conf"
challenge_root="${repo_root}/certbot/www"

docker run --rm \
  --volume "${cert_root}:/etc/letsencrypt" \
  --volume "${challenge_root}:/var/www/certbot" \
  certbot/certbot:v2.11.0 renew \
  --webroot \
  --webroot-path /var/www/certbot \
  --quiet

(
  cd -- "${repo_root}"
  docker compose exec nginx nginx -t
  docker compose exec nginx nginx -s reload
)

echo "TLS renewal check completed and nginx reloaded."
