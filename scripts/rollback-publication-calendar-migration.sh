#!/usr/bin/env bash
set -euo pipefail
: "${DATABASE_URL:?DATABASE_URL is required}"
psql "${DATABASE_URL}" --set=ON_ERROR_STOP=1 -f deploy/34_publication_calendar_core.rollback.sql
