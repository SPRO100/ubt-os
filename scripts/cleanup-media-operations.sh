#!/usr/bin/env bash
set -Eeuo pipefail

: "${DATABASE_URL:?DATABASE_URL is required}"
: "${MEDIA_OPERATIONS_RETENTION_BEFORE:?MEDIA_OPERATIONS_RETENTION_BEFORE is required}"
: "${CONFIRM_MEDIA_OPERATIONS_CLEANUP:?CONFIRM_MEDIA_OPERATIONS_CLEANUP is required}"
if [[ "${CONFIRM_MEDIA_OPERATIONS_CLEANUP}" != "archive-terminal-media-operations" ]]; then
  echo "Refusing cleanup without explicit archive-only confirmation" >&2
  exit 1
fi
command -v psql >/dev/null 2>&1 || {
  echo "Missing required command: psql" >&2
  exit 1
}
psql "${DATABASE_URL}" --set=ON_ERROR_STOP=1 --command \
  "SELECT cleanup_media_operations_v1('${MEDIA_OPERATIONS_RETENTION_BEFORE}'::timestamptz, 100);"
