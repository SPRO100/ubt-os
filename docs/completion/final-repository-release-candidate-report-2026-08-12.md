# Final Repository Release Candidate Report

Дата: 2026-08-12  
Ветка: `codex/repository-first-core`  
Статус: repository-only checkpoint; production readiness: **NO-GO**

## Release candidate

- Кодовый release-candidate SHA до добавления этого отчёта: `a6ba2b66e596625ab87c1333ab53bdfb4964a740`.
- Этот SHA содержит интеграцию Calendar Canonical Binding и Dashboard V4 Project Economics Input.
- Добавление настоящего отчёта является только документационным checkpoint; итоговый Git HEAD после commit отчёта фиксируется в истории ветки.

## Интегрированные блоки

1. Economics Input Coverage Reconciliation, PR #179 — merge `0d143a403d14acd18078b4f5813f8d3dbd64fbba`.
2. Calendar Canonical Account Edition Binding Design, PR #177 — merge `35436a6`.
3. Calendar Canonical Account Edition Binding Core, PR #178 — remediation head `2f045a55e49c4821570d2830efeb00a1995e570f`, merge `5d451c5bf0364831efdbff84519692f23ef9068c`.
4. Project Economics Input V4 Dashboard binding, PR #180 — rebased head `16b5c58e6a9e18d4b267206ca995736340283a1`, merge `a6ba2b66e596625ab87c1333ab53bdfb4964a740`.

Проверенные canonical V4 области: Orchestrator/Today, Account Fleet, Calendar, Media Operations, Project Brain и Profit Center. Legacy paths не объявлялись canonical. Account Edition binding в Fleet/Calendar использует canonical `account_editions.id`; `account_reference` и legacy `account_edition_ref` не используются как подтверждённая identity. Финансовые операции остаются append-only, а mixed-currency итог без подтверждённого FX не формируется.

## Проверки

| Проверка | Результат |
|---|---|
| Dashboard V4 full suite | **PASS — 706/706** на rebased PR #180 diff; ESLint, production build и bundle guard PASS |
| Targeted Calendar/identity/economics/profit checks | **PASS**; Calendar targeted 39/39, economics coverage и связанные проверки PASS |
| Ruff (`ubt_os tests`) | **PASS** |
| `compileall -q ubt_os` | **PASS** |
| `git diff --check` | **PASS** |
| Full Python suite (Python 3.12 environment) | **1404 passed, 67 skipped, 7 failed**; 3 failures требуют PostgreSQL 16, 4 — существующие baseline guard/secret-scan проверки, не вызванные интегрированными блоками |
| Mypy | **BLOCKED**: в локальном временном окружении пакет `mypy` неполный (`mypy.__main__` отсутствует); системный executable не предоставлен |
| Bandit 1.8.3 | Выполнен: **0 HIGH / 0 MEDIUM**, 27 LOW существующих предупреждений |
| Secret scan | **FAIL/BLOCKED by existing false positive**: baseline тест принимает `token_expiring=[redacted]` в существующем Dashboard-тексте за credential; секреты в изменения A/B не добавлялись |
| PostgreSQL 16 migration/RLS/rollback runtime evidence | **BLOCKED**: нет доступного PostgreSQL 16 и `RLS_TEST_DATABASE_URL` |
| GitHub Actions CI | **BLOCKED by quota/billing**: run [31628744666](https://github.com/SPRO100/ubt-os/actions/runs/31628744666) завершился failure с пустыми `steps` у `test`, `security`, `dashboard`; это не green CI |

## Runtime blockers

До E2/E3/E4 и production readiness остаются обязательными: изолированный staging Linux host; отдельные Postgres/Supabase и Redis; DNS/HTTPS; secrets/credentials; workers/queues/cron; по одному реальному provider adapter; Telegram webhook и отчётность после HTTPS; реальные provider costs, canary и load tests. Ни один из этих ресурсов не создавался и не подключался.

## Ограничения и следующий этап

- `main` не изменялся и merge в него не выполнялся.
- Staging/deploy, credentials, providers, workers, Telegram, внешние API и feature flags не затрагивались.
- E2/E3/E4 не закрыты документацией, mocks или fixtures.
- Следующий этап: изолированный staging E2 на owner-approved release-candidate SHA; новых Core-фич до этого checkpoint не добавлять.
