#!/usr/bin/env bash
set -Eeuo pipefail

umask 077

: "${DATABASE_URL:?DATABASE_URL is required}"
: "${BACKUP_ENCRYPTION_PASSPHRASE:?BACKUP_ENCRYPTION_PASSPHRASE is required}"

for command_name in pg_dump pg_restore openssl sha256sum; do
  command -v "${command_name}" >/dev/null 2>&1 || {
    echo "Missing required command: ${command_name}" >&2
    exit 1
  }
done

backup_dir="${BACKUP_DIR:-./backups}"
timestamp="$(date -u +%Y%m%dT%H%M%SZ)"
data_name="ubt-os-${timestamp}.dump.enc"
schema_name="ubt-os-${timestamp}.schema.sql.enc"
manifest_name="ubt-os-${timestamp}.sha256"
data_path="${backup_dir}/${data_name}"
schema_path="${backup_dir}/${schema_name}"
manifest_path="${backup_dir}/${manifest_name}"

mkdir -p -- "${backup_dir}"

cleanup_partial() {
  rm -f -- "${data_path}" "${schema_path}" "${manifest_path}"
}
trap cleanup_partial ERR

encrypt_stream() {
  openssl enc \
    -aes-256-cbc \
    -salt \
    -pbkdf2 \
    -iter 200000 \
    -pass env:BACKUP_ENCRYPTION_PASSPHRASE
}

pg_dump \
  --dbname="${DATABASE_URL}" \
  --format=custom \
  --no-owner \
  --no-privileges \
  | encrypt_stream >"${data_path}"

pg_dump \
  --dbname="${DATABASE_URL}" \
  --schema-only \
  --format=plain \
  --no-owner \
  --no-privileges \
  | encrypt_stream >"${schema_path}"

openssl enc \
  -d \
  -aes-256-cbc \
  -pbkdf2 \
  -iter 200000 \
  -pass env:BACKUP_ENCRYPTION_PASSPHRASE \
  -in "${data_path}" \
  | pg_restore --list >/dev/null

(
  cd -- "${backup_dir}"
  sha256sum "${data_name}" "${schema_name}" >"${manifest_name}"
)

trap - ERR
echo "Encrypted backup verified: ${data_path}"
echo "Encrypted schema snapshot: ${schema_path}"
echo "Checksum manifest: ${manifest_path}"
