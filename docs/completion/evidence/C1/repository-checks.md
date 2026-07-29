# C1 sanitized repository checks

Дата фиксации: 2026-07-29

Environment: local test + GitHub CI

Implementation SHA: `8af6a8a3dec589b66f843bdecb2fada400e84dfc`

GitHub CI:
[30443958583](https://github.com/SPRO100/ubt-os/actions/runs/30443958583)

| Gate | Result |
|---|---|
| Ruff | PASS |
| Mypy | PASS, 131 source files |
| GitHub pytest/PostgreSQL 16 | PASS, 488 passed / 0 skipped |
| Local full pytest on implementation SHA | PASS, 473 passed / 15 skipped |
| Phase 1 repository security gate | PASS |
| Production security external gate | PENDING_EXTERNAL_VALIDATION |
| Production dependency audit | PASS, 0 vulnerabilities |
| ESLint | PASS |
| Vitest | PASS, 42 tests in 12 files |
| Dashboard production build | PASS |
| BFF safe-bundle verification | PASS |
| SQL parse (`pglast`) | PASS, migration and compensation |
| PostgreSQL currency migration/rollback | PASS, VARCHAR(12), USDT row, guard refusal and empty rollback |
| Git diff whitespace check | PASS |
| GitHub CI dashboard job | PASS |
| GitHub CI security job | PASS, Bandit and Python dependency audit |

## Skipped disclosure

Локальный полный прогон пропустил 15 tests, требующих
`RLS_TEST_DATABASE_URL` или внешнюю среду. GitHub CI поднял PostgreSQL 16 и
выполнил финальный suite без skipped.

Это E1 automation, не E2. Staging UI/API, staging database, test workspace и
staging Telegram bot не использовались.

## Sanitization

Artifact не содержит environment values, credentials, cookies, raw logs, PII
или external account identifiers.
