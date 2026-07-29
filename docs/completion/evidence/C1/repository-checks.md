# C1 sanitized repository checks

Дата фиксации: 2026-07-29

Environment: local test + GitHub CI

Implementation SHA: `bcc15c6f9fa05deeb3d4334049490644dcf4bf78`

GitHub CI:
[30302828089](https://github.com/SPRO100/ubt-os/actions/runs/30302828089)

| Gate | Result |
|---|---|
| Ruff | PASS |
| Mypy | PASS, 130 source files |
| GitHub pytest/PostgreSQL 16 | PASS, 479 passed / 0 skipped |
| Local full pytest before test-only queue isolation | PASS, 464 passed / 14 skipped |
| Phase 1 repository security gate | PASS |
| Production security external gate | PENDING_EXTERNAL_VALIDATION |
| Production dependency audit | PASS, 0 vulnerabilities |
| ESLint | PASS |
| Vitest | PASS, 40 tests in 11 files |
| Dashboard production build | PASS |
| BFF safe-bundle verification | PASS |
| SQL parse (`pglast`) | PASS, migration and compensation |
| Git diff whitespace check | PASS |
| GitHub CI dashboard job | PASS |
| GitHub CI security job | PASS, Bandit and Python dependency audit |

## Skipped disclosure

Локальный полный прогон пропустил 14 tests, требующих
`RLS_TEST_DATABASE_URL` или внешнюю среду. GitHub CI поднял PostgreSQL 16 и
выполнил финальный suite без skipped. Повторная локальная установка полного
окружения на финальном test-only SHA остановилась из-за нехватки места на диске;
финальный SHA полностью проверен GitHub CI.

Это E1 automation, не E2. Staging UI/API, staging database, test workspace и
staging Telegram bot не использовались.

## Sanitization

Artifact не содержит environment values, credentials, cookies, raw logs, PII
или external account identifiers.
