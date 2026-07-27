# Phase C0 — Current State Reconciliation

Дата среза: 2026-07-27 (Europe/Moscow)

Репозиторий: `SPRO100/ubt-os`

Ветка аудита: `codex/c00-reconciliation`

Baseline/HEAD: `7aed97b1cf9c051a137eb11bf05708fc182816a0`

## 1. Freeze и происхождение требований

- Архив `UBT-OS-Codex-Package-v4.0.zip` был проверен на небезопасные пути и распакован вне репозитория во временную папку. Его SHA-256: `76E1F8A434168DB244AD4C8F767F3CD216CE0A21685CA84269C442B5C16D9BE3`.
- Completion Spec v4.0 прочитан полностью; SHA-256: `71E182EC081E1C1E7C0ACFFB59E8899C795AB044645D00822B729E05FB3FC5B9`.
- Product Spec v3.0 прочитан полностью. Копия из архива и переданный отдельно файл идентичны; SHA-256: `B2FBDC43573B81B6AE3F154529D6BB73E2AF8BD518CB9E7CEDEB3D004F686D38`.
- Полностью прочитаны `CLAUDE.md`, `README.md`, `.github/workflows/ci.yml`, `.github/workflows/deploy-dashboard.yml`, `.github/dependabot.yml` и все 12 файлов `.claude/skills/*.md`.
- `AGENTS.md` отсутствует в текущем дереве Git, `origin/main`, архиве и рабочем пространстве. Поэтому подтвердить инструкции из него невозможно; это не заменено предположением.
- Изображения из архива не открывались и не использовались для реализации: они относятся к будущей Phase C10.

## 2. Репозиторий и baseline

| Проверка | Факт |
|---|---|
| Локальный репозиторий | `C:\Users\user\Documents\UBT OS 2.0\ubt-os` |
| Remote | `https://github.com/SPRO100/ubt-os.git` |
| Исходная локальная ветка | `codex/phase10-expansion` |
| Исходный локальный HEAD | `b60b1807f5e68b992278a24ee275c1f643a32610` |
| Состояние исходного worktree | clean |
| `origin/main` | `7aed97b1cf9c051a137eb11bf05708fc182816a0` |
| Baseline из v4 | `7aed97b1cf9c051a137eb11bf05708fc182816a0` |
| Отличие audit HEAD от baseline | отсутствует |
| Отличие дерева исходного HEAD от baseline | отсутствует: оба commit имеют tree `cdacf630bd318038d817532c89db3d59ddf4eabf` |
| Commit между исходным HEAD и baseline | merge commit `7aed97b Phase 10: controlled expansion and SaaS hardening (#60)` |
| Audit worktree | отдельный, branch `codex/c00-reconciliation`, создан от `origin/main` |

Baseline не расходится с ТЗ, поэтому конфликт, требующий остановки, отсутствует. Production-код, runtime, migrations, конфигурация и flags в Phase C0 не изменялись.

## 3. CI и локальные проверки

Последний CI именно для baseline — GitHub Actions run
[`30224253650`](https://github.com/SPRO100/ubt-os/actions/runs/30224253650), head
`7aed97b1cf9c051a137eb11bf05708fc182816a0`, conclusion `success`.

| Проверка | Среда | Результат |
|---|---|---|
| GitHub job `test` | Ubuntu, Python 3.12, PostgreSQL 16 | `success` |
| GitHub job `security` | Ubuntu | `success` |
| GitHub job `dashboard` | Ubuntu, Node 20 | `success` |
| `ruff check ubt_os/` | local, Python 3.11 | PASS |
| `mypy ubt_os/ --ignore-missing-imports --no-incremental` | local, Python 3.11 | PASS, 127 source files |
| `pytest tests/ -q --tb=short` | local, Python 3.11 | PASS, 444 passed, 13 skipped |
| Phase 1 security gate CLI | local | repository `pass`; production `pending_external_validation` |
| Dashboard ESLint | local | PASS |
| Dashboard Vitest | local | PASS, 9 files / 36 tests |
| Dashboard production build | local | PASS |
| Dashboard BFF build and bundle guard | local | PASS |

Skipped backend tests не скрываются: 13 тестов пропущены условиями окружения. Локальная машина не имеет Docker/PostgreSQL 16 и не предоставляет `RLS_TEST_DATABASE_URL`; интеграционные PostgreSQL/RLS сценарии подтверждены только зелёным CI job, но не повторены локально. Первый общий запуск Vitest с thread pool завис после выполнения; повтор с fork pool завершил все 36 тестов успешно. Полные Actions logs не были скачаны из-за TLS handshake timeout, но GitHub API подтвердил SHA, status и conclusion каждого job.

CI реализует lint/type/unit, PostgreSQL-backed тесты, repository security manifest, Bandit, dependency audits, dashboard tests/build и BFF bundle guard (`.github/workflows/ci.yml:12-100`). Он не содержит всех master-gates v4: clean-install/upgrade migration runs, canonical E2E, failure-injection suite, explicit API/schema contract gate, Docker image build/scan, repository-history secret scan и Dashboard V4 visual regression.

## 4. Environment и production evidence

Проверка выполнялась без подключения credentials и внешних аккаунтов, как требует C0.

| Объект | Статус | Основание |
|---|---|---|
| Локальные service credentials | отсутствуют | presence-check для Supabase/DB/Redis/deploy/Telegram переменных отрицательный; значения не выводились |
| Docker/PostgreSQL staging | BLOCKED | Docker не установлен, staging endpoint/credentials не предоставлены |
| Applied staging migrations | BLOCKED | нет read-only DB access и migration ledger |
| Applied production migrations | BLOCKED | нет read-only DB access и migration ledger |
| Production feature flags | BLOCKED | нет sanitized runtime status/host access |
| Production routes/health | BLOCKED | production base URL и approved probe scope не предоставлены |
| External providers/accounts/domains/bot | BLOCKED | C0 запрещает подключать внешние аккаунты; evidence в репозитории отсутствует |
| Production security | PENDING | manifest имеет `production_status=pending_external_validation`; EXT-01…EXT-08 pending (`docs/security/phase1-security-gate.json:5,149-156`) |

`.env.template`, `deploy/production.env.example` и dashboard env examples описывают defaults/examples, но не используются как доказательство фактического production state.

## 5. Независимая сверка GAP-01…GAP-11

Статусы ниже основаны на текущем коде/CI/evidence, а не на README или старых PR.

| GAP | Вердикт | Evidence и вывод |
|---|---|---|
| GAP-01 — новые контуры выключены | **CONFIRMED E1 / production BLOCKED** | Runtime defaults для всех product flags false (`ubt_os/core/feature_flags.py:63,76-85`); deployment example также оставляет Domain→Expansion false (`deploy/production.env.example:16-33`). Dashboard V3/Expansion compile flags false (`dashboard/.env.bff:2-3`). Фактические production values недоступны. |
| GAP-02 — orchestrator не соединён с реальной execution chain | **CONFIRMED E1** | Runtime registry содержит только `runbook.checklist` (`ubt_os/workers/orchestrator_main.py:20,46`). Control API хранит threads/messages/actions/decisions, но не регистрирует content/publication/research handlers. Compatibility chat проксирует legacy (`ubt_os/api/routers/orchestrator.py:15`). |
| GAP-03 — Strategy Lab не полноценный chat | **CONFIRMED E1** | `StrategyView` показывает policy и recommendations (`dashboard/src/v3/CanonicalApp.jsx:261-284`); input/messages/thread/action proposal lifecycle отсутствуют. Alerts и reports имеют отдельные действия, но это не Strategy chat. |
| GAP-04 — Project Brain без реального external research | **CONFIRMED E1** | В runtime зарегистрированы только `offer`, `source`, `project_state`, все на `inspect_internal_snapshot` (`ubt_os/workers/project_brain_main.py:42-44`). Неизвестный researcher fail-closed (`ubt_os/workers/project_brain.py:253-257`). |
| GAP-05 — Content 3.0 не рабочий pipeline | **CONFIRMED E1** | Есть canonical schema/API CRUD и lineage, но нет content worker/handler registry, связывающего generation/media/TTS/storage/publication. Legacy pipeline остаётся отдельным и не пишет canonical lineage. |
| GAP-06 — Publication Service без runtime adapter | **CONFIRMED E1** | Worker создаёт пустой `PublicationAdapterRegistry()` (`ubt_os/workers/publication_main.py:45`). Регистрация adapter найдена только в tests; canonical job fail-closed. Legacy Publer/native publishers не подключены к registry. |
| GAP-07 — source/provider integrations не доказаны | **CONFIRMED E1; E3 BLOCKED** | Attribution registry/runtime wiring отсутствует; подписанные generic postback routes нормализуют payload напрямую. Реальные legacy provider clients существуют, но не включены в canonical closed registries. Внешних response/request IDs, domain/bot/form canary evidence нет. |
| GAP-08 — white pilots только database evidence | **CONFIRMED E1; E3/E4 BLOCKED** | Phase 9 API и SQL вычисляют canary rows, а tests используют fixtures/manual records. Реальный внешний tourism/Korea Auto path и owner observation не приложены; ручные строки не повышены до E3/E4. |
| GAP-09 — production security pending | **CONFIRMED** | Repository gate проходит, production gate остаётся `pending_external_validation`; EXT-01…EXT-08 имеют `pending` (`docs/security/phase1-security-gate.json:149-156`). |
| GAP-10 — CI не закрывает master-spec | **CONFIRMED E1** | Workflow имеет три зелёных job, но отсутствуют перечисленные выше migration/E2E/contract/failure/container/visual gates (`.github/workflows/ci.yml:37-100`). |
| GAP-11 — Dashboard V4 отсутствует | **CONFIRMED E1** | Нет V4 source tree/design system. `dashboard/package.json` содержит React/Vite, но не TypeScript, Tailwind, Radix, ECharts, Lucide, Motion, TanStack Query/Router или Playwright. `main.jsx` выбирает V3 только по выключенному compile flag. |

Итог: каждый исходный GAP подтверждён. Repository evidence достаточно для Phase C0 E1, но не для заявлений о staging integration, external canary или owner production acceptance.

## 6. Dashboard V3 reconciliation

| Область | Фактическое состояние |
|---|---|
| Browser state | Canonical V3 component не использует local/session storage, что закреплено тестом (`dashboard/src/v3/CanonicalApp.test.jsx:24-25`). Legacy/BFF-off client всё ещё читает `n8n_api_key` и `agents_api_token` из localStorage (`dashboard/src/api/index.js:39-45`); legacy остаётся rollback contour. |
| API calls | V3 использует server-owned `/api/v1` client и BFF session. Прямой legacy path сохраняется при выключенном BFF. |
| Strategy Lab | Read-only policy/recommendations, не chat. |
| Actions/approvals | Canonical orchestrator API имеет propose/approve/reject; V3 Strategy Lab этот lifecycle не экспонирует. Alert acknowledge/resolve присутствует. |
| Reports | Список, quality metadata, pagination и scheduling присутствуют (`dashboard/src/v3/CanonicalApp.jsx:466-503,936-958`). Реальная Telegram delivery не доказана. |
| Expansion UI | Реализован conditional admin UI (`dashboard/src/v3/CanonicalApp.jsx:601-705`), но compile/runtime flags по умолчанию выключены; production state BLOCKED. |

## 7. Migration reconciliation

- В Git committed migrations `01`–`25`; для `13`–`25` есть парные rollback SQL и apply/rollback scripts.
- Все SQL `13`–`25` и их rollbacks обёрнуты в `BEGIN/COMMIT`.
- Rollbacks поздних domain migrations имеют guards и обычно допускают schema rollback только при отсутствии накопленных rows/history; при данных безопасный runtime rollback — выключить feature flag и выполнить forward fix.
- Единый `schema_migrations`/migration-history ledger в репозитории не найден. Поэтому commit наличия SQL не доказывает применение.
- `Makefile db-init` объявляет 19 файлов, но не является clean-install chain всех migrations 13–25 (`Makefile:31-72`). Это отдельный CI/operations gap.
- Applied staging, applied production и pending наборы: **BLOCKED**, пока не получен sanitized read-only ledger или schema fingerprint из каждой среды.

Подробная таблица находится в `C0-route-and-flag-inventory.md`.

## 8. Risk-ranked backlog

| ID | Risk | Наблюдение | Следующая phase |
|---|---|---|---|
| C-GAP-001 | Critical | Production flags, applied migrations, routes и topology не имеют sanitized evidence | C1 prerequisite / C7 |
| C-GAP-002 | Critical | Canonical orchestrator не соединяет conversation→policy→durable handlers | C1 |
| C-GAP-003 | High | Strategy Lab не имеет chat/actions/approvals UX | C1, C10 |
| C-GAP-004 | High | Project Brain не имеет approved external research adapter/E3 | C2 |
| C-GAP-005 | Critical | Content canonical entities не связаны с generation/media/TTS/storage/cost | C3 |
| C-GAP-006 | Critical | Publication runtime registry пуст; нет real post ID/E3 | C4 |
| C-GAP-007 | Critical | Source/form/bot/provider adapters и real tracking domain не доказаны | C5 |
| C-GAP-008 | High | Provider costs не проходят единый canonical append-only path | C3–C5 |
| C-GAP-009 | High | Telegram/report/alert delivery не имеет E3 и owner identity proof | C6 |
| C-GAP-010 | Critical | Production security EXT-01…EXT-08 pending | C7 |
| C-GAP-011 | Critical | Tourism/Korea pilots ограничены DB fixtures/manual evidence | C8, C9 |
| C-GAP-012 | High | CI не выполняет полный master-gate | C1–C7 incrementally |
| C-GAP-013 | High | Dashboard V4/design system/visual acceptance отсутствуют | C10 |
| C-GAP-014 | High | Нет unified migration ledger/clean-install/upgrade evidence | C1 / C7 |
| C-GAP-015 | Medium | `AGENTS.md` отсутствует, несмотря на обязательное чтение в v4 | Owner/repository governance |
| C-GAP-016 | High | Cutover/parity/observation/legacy reconciliation ещё не выполнены | C11 |

## 9. C0 conclusion

- `repository implemented` для документов Phase C0: PASS после их review/CI.
- `staging integrated`: BLOCKED — staging access/evidence отсутствуют.
- `external canary`: BLOCKED — внешние credentials/accounts/domains и E3 artifacts отсутствуют.
- `owner acceptance`: PENDING — требуется review draft PR и точная фраза acceptance из v4.
- Production остаётся **No-Go** по v4: empty canonical adapter registry, pending external security, unproven pilots/backup-restore и отсутствие owner acceptance.

Phase C1 не начата.
