#!/usr/bin/env bash
set -Eeuo pipefail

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

if [[ "${UBT_NGINX_TEST_ENGINE:-docker}" == "rootless" ]]; then
  command -v curl >/dev/null 2>&1 || {
    echo "curl is required for the rootless nginx config test." >&2
    exit 1
  }
  command -v dpkg-deb >/dev/null 2>&1 || {
    echo "dpkg-deb is required for the rootless nginx config test." >&2
    exit 1
  }
  command -v envsubst >/dev/null 2>&1 || {
    echo "envsubst is required for the rootless nginx config test." >&2
    exit 1
  }
  command -v sha256sum >/dev/null 2>&1 || {
    echo "sha256sum is required for the rootless nginx config test." >&2
    exit 1
  }

  mkdir -p "${test_root}/packages" "${test_root}/nginx" "${test_root}/nginx/temp"
  nginx_deb="${test_root}/packages/nginx_1.27.5-1~noble_amd64.deb"
  curl --fail --location --silent --show-error \
    --output "${nginx_deb}" \
    https://nginx.org/packages/mainline/ubuntu/pool/nginx/n/nginx/nginx_1.27.5-1~noble_amd64.deb
  printf '%s  %s\n' \
    '25274664b7875caa7d54460846951a32d3d0e2a74f8b820138aab8ddf94df85e' \
    "${nginx_deb}" \
    | sha256sum --check --status
  dpkg-deb -x "${nginx_deb}" "${test_root}/nginx-root"

  UBT_DOMAIN="${test_domain}" TLS_HSTS_MAX_AGE=0 \
    envsubst '${UBT_DOMAIN} ${TLS_HSTS_MAX_AGE}' \
    <"${repo_root}/deploy/nginx-tls.conf.template" \
    | sed \
        -e "s#/etc/letsencrypt#${test_root}/certs#g" \
        -e "s#/var/www/certbot#${test_root}/challenge#g" \
        -e "s#/usr/share/nginx/html#${test_root}/html#g" \
        -e 's#http://api:8081#http://127.0.0.1:8081#g' \
        -e 's#http://agents:8080#http://127.0.0.1:8080#g' \
        -e 's#listen 80;#listen 18080;#g' \
        -e 's#listen \[::\]:80;#listen [::]:18080;#g' \
        -e 's#listen 443 ssl;#listen 18443 ssl;#g' \
        -e 's#listen \[::\]:443 ssl;#listen [::]:18443 ssl;#g' \
    >"${test_root}/nginx/default.conf"

cat >"${test_root}/nginx/nginx.conf" <<EOF
user $(id -un);
worker_processes 1;
pid ${test_root}/nginx/nginx.pid;
error_log stderr;
events {}
http {
  access_log off;
  client_body_temp_path ${test_root}/nginx/temp/client;
  proxy_temp_path ${test_root}/nginx/temp/proxy;
  fastcgi_temp_path ${test_root}/nginx/temp/fastcgi;
  uwsgi_temp_path ${test_root}/nginx/temp/uwsgi;
  scgi_temp_path ${test_root}/nginx/temp/scgi;
  include ${test_root}/nginx/default.conf;
}
EOF
  "${test_root}/nginx-root/usr/sbin/nginx" \
    -p "${test_root}/nginx" \
    -c "${test_root}/nginx/nginx.conf" \
    -e stderr \
    -t
else
  command -v docker >/dev/null 2>&1 || {
    echo "Docker is required for the containerized nginx config test." >&2
    exit 1
  }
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
fi
