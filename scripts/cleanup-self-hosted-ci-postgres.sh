#!/usr/bin/env bash
set -Eeuo pipefail

if [[ -z "${CI_TEST_DATABASE:-}" ]]; then
  exit 0
fi

[[ "${CI_TEST_DATABASE}" =~ ^ubt_test_[a-z0-9_]+$ ]]
export PGHOST="${CI_POSTGRES_SOCKET:?CI_POSTGRES_SOCKET is required}"
export PGPORT="${CI_POSTGRES_PORT:?CI_POSTGRES_PORT is required}"
dropdb --if-exists --force "${CI_TEST_DATABASE}"
echo "Disposable PostgreSQL database removed."
