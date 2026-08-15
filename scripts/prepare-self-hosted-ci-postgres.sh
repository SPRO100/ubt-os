#!/usr/bin/env bash
set -Eeuo pipefail

: "${CI_POSTGRES_SOCKET:?CI_POSTGRES_SOCKET is required}"
: "${CI_POSTGRES_PORT:?CI_POSTGRES_PORT is required}"
: "${GITHUB_RUN_ID:?GITHUB_RUN_ID is required}"
: "${GITHUB_RUN_ATTEMPT:?GITHUB_RUN_ATTEMPT is required}"
: "${GITHUB_JOB:?GITHUB_JOB is required}"
: "${GITHUB_ENV:?GITHUB_ENV is required}"

database="ubt_test_${GITHUB_RUN_ID}_${GITHUB_RUN_ATTEMPT}_${GITHUB_JOB}"
[[ "${database}" =~ ^[a-z0-9_]+$ ]]

export PGHOST="${CI_POSTGRES_SOCKET}"
export PGPORT="${CI_POSTGRES_PORT}"
dropdb --if-exists --force "${database}"
createdb "${database}"

database_url="postgresql:///${database}?host=${CI_POSTGRES_SOCKET}&port=${CI_POSTGRES_PORT}"
echo "::add-mask::${database_url}"

{
  printf 'CI_TEST_DATABASE=%s\n' "${database}"
  printf 'RLS_TEST_DATABASE_URL=%s\n' "${database_url}"
} >>"${GITHUB_ENV}"

echo "Disposable PostgreSQL database prepared."
