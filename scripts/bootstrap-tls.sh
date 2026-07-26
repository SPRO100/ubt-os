#!/usr/bin/env bash
set -Eeuo pipefail

: "${UBT_DOMAIN:?UBT_DOMAIN is required}"
: "${TLS_ADMIN_EMAIL:?TLS_ADMIN_EMAIL is required}"

if [[ ! "${UBT_DOMAIN}" =~ ^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$ ]]; then
  echo "UBT_DOMAIN must be a DNS hostname without a scheme or path." >&2
  exit 1
fi

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "${script_dir}/.." && pwd)"
cert_root="${repo_root}/certbot/conf"
challenge_root="${repo_root}/certbot/www"
bootstrap_container="ubt-acme-bootstrap"
certbot_image="certbot/certbot:v2.11.0"
restore_previous_edge=true

mkdir -p -- "${cert_root}" "${challenge_root}/.well-known/acme-challenge"

cleanup() {
  docker rm -f "${bootstrap_container}" >/dev/null 2>&1 || true
  if [[ "${restore_previous_edge}" == "true" ]]; then
    (
      cd -- "${repo_root}"
      docker compose start nginx >/dev/null 2>&1 || true
    )
  fi
}
trap cleanup EXIT

(
  cd -- "${repo_root}"
  docker compose stop nginx >/dev/null 2>&1 || true
)
docker rm -f "${bootstrap_container}" >/dev/null 2>&1 || true
docker run --detach --rm \
  --name "${bootstrap_container}" \
  --publish 80:80 \
  --volume "${challenge_root}:/usr/share/nginx/html:ro" \
  nginx:1.27-alpine >/dev/null

docker run --rm \
  --volume "${cert_root}:/etc/letsencrypt" \
  --volume "${challenge_root}:/var/www/certbot" \
  "${certbot_image}" certonly \
  --webroot \
  --webroot-path /var/www/certbot \
  --domain "${UBT_DOMAIN}" \
  --email "${TLS_ADMIN_EMAIL}" \
  --agree-tos \
  --no-eff-email \
  --non-interactive

docker rm -f "${bootstrap_container}" >/dev/null 2>&1 || true
restore_previous_edge=false
trap - EXIT
(
  cd -- "${repo_root}"
  docker compose up -d --force-recreate nginx
)

echo "TLS certificate issued and the production edge started."
