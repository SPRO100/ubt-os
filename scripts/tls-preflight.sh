#!/usr/bin/env bash
set -Eeuo pipefail

: "${UBT_DOMAIN:?UBT_DOMAIN is required}"
: "${SECURITY_STRICT_AUTH:?SECURITY_STRICT_AUTH is required}"
: "${NEW_API_ENABLED:?NEW_API_ENABLED is required}"
: "${DASHBOARD_BFF_ENABLED:?DASHBOARD_BFF_ENABLED is required}"
: "${RLS_ENFORCED:?RLS_ENFORCED is required}"
: "${SESSION_COOKIE_SECURE:?SESSION_COOKIE_SECURE is required}"
: "${TLS_HSTS_ENABLED:?TLS_HSTS_ENABLED is required}"
: "${TLS_HSTS_MAX_AGE:?TLS_HSTS_MAX_AGE is required}"

if [[ ! "${UBT_DOMAIN}" =~ ^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$ ]]; then
  echo "UBT_DOMAIN must be a DNS hostname without a scheme or path." >&2
  exit 1
fi

for flag_name in \
  SECURITY_STRICT_AUTH \
  NEW_API_ENABLED \
  DASHBOARD_BFF_ENABLED \
  RLS_ENFORCED \
  SESSION_COOKIE_SECURE
do
  if [[ "${!flag_name}" != "true" ]]; then
    echo "${flag_name}=true is required for production." >&2
    exit 1
  fi
done

if [[ ! "${TLS_HSTS_MAX_AGE}" =~ ^[0-9]+$ ]]; then
  echo "TLS_HSTS_MAX_AGE must be a non-negative integer." >&2
  exit 1
fi
if [[ "${TLS_HSTS_ENABLED}" == "true" ]]; then
  if (( TLS_HSTS_MAX_AGE < 31536000 )); then
    echo "Enabled HSTS requires TLS_HSTS_MAX_AGE >= 31536000." >&2
    exit 1
  fi
elif [[ "${TLS_HSTS_ENABLED}" == "false" ]]; then
  if (( TLS_HSTS_MAX_AGE != 0 )); then
    echo "Staged HSTS must use TLS_HSTS_MAX_AGE=0 while disabled." >&2
    exit 1
  fi
else
  echo "TLS_HSTS_ENABLED must be true or false." >&2
  exit 1
fi

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "${script_dir}/.." && pwd)"
certificate="${repo_root}/certbot/conf/live/${UBT_DOMAIN}/fullchain.pem"
private_key="${repo_root}/certbot/conf/live/${UBT_DOMAIN}/privkey.pem"

for path in "${certificate}" "${private_key}"; do
  if [[ ! -s "${path}" ]]; then
    echo "TLS file is missing or empty: ${path}" >&2
    exit 1
  fi
done

openssl x509 -in "${certificate}" -noout -checkend 604800 >/dev/null || {
  echo "TLS certificate expires in less than seven days." >&2
  exit 1
}
openssl x509 -in "${certificate}" -noout -checkhost "${UBT_DOMAIN}" \
  >/dev/null || {
    echo "TLS certificate does not match UBT_DOMAIN." >&2
    exit 1
  }

(
  cd -- "${repo_root}"
  docker compose config --quiet
)

echo "TLS/control-plane preflight passed for ${UBT_DOMAIN}."
