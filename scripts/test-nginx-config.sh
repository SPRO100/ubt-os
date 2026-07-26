#!/usr/bin/env bash
set -Eeuo pipefail

command -v docker >/dev/null 2>&1 || {
  echo "Docker is required for the nginx config test." >&2
  exit 1
}
command -v openssl >/dev/null 2>&1 || {
  echo "OpenSSL is required for the nginx config test." >&2
  exit 1
}

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "${script_dir}/.." && pwd)"
test_domain="tls-test.example.com"
test_root="$(mktemp -d)"

cleanup() {
  rm -rf -- "${test_root}"
}
trap cleanup EXIT

mkdir -p \
  "${test_root}/certs/live/${test_domain}" \
  "${test_root}/challenge" \
  "${test_root}/html"
printf '<!doctype html><title>UBT OS</title>\n' \
  >"${test_root}/html/index.html"

openssl req \
  -x509 \
  -newkey rsa:2048 \
  -sha256 \
  -nodes \
  -days 2 \
  -subj "/CN=${test_domain}" \
  -keyout "${test_root}/certs/live/${test_domain}/privkey.pem" \
  -out "${test_root}/certs/live/${test_domain}/fullchain.pem" \
  >/dev/null 2>&1

docker run --rm \
  --add-host api:127.0.0.1 \
  --add-host agents:127.0.0.1 \
  --env "UBT_DOMAIN=${test_domain}" \
  --env "TLS_HSTS_MAX_AGE=0" \
  --env 'NGINX_ENVSUBST_FILTER=^(UBT_DOMAIN|TLS_HSTS_MAX_AGE)$' \
  --volume "${repo_root}/deploy/nginx-tls.conf.template:/etc/nginx/templates/default.conf.template:ro" \
  --volume "${test_root}/certs:/etc/letsencrypt:ro" \
  --volume "${test_root}/challenge:/var/www/certbot:ro" \
  --volume "${test_root}/html:/usr/share/nginx/html:ro" \
  nginx:1.27-alpine nginx -t
