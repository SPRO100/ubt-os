# UBT OS Spec v3.0 — итоговая сверка репозитория

Дата сверки: 2026-07-27
Источник требований: `UBT-OS-Codex-Spec-v3.0-2026-07-25.md`

## Итог

Репозиторная часть Phase 0–10 реализована инкрементально. Legacy-контур не
удалён и остаётся доступным для rollback. Новые схемы добавлены migrations
13–25, серверные возможности закрыты rollout flags, а destructive schema
compensation разрешена только до появления бизнес-истории соответствующей
фазы.

Это не означает, что production rollout выполнен автоматически. Реальный
server deploy, включение флагов, подключение platform credentials, canary
traffic и внешний security probe требуют отдельного эксплуатационного окна и
доступа владельца.

## Матрица фаз

| Фаза | Репозиторный результат | Основные gates |
|---|---|---|
| Phase 0 | Инструкции, git/worktree и baseline были проверены до изменений; выбран strangler-подход | Никакого rewrite/delete legacy |
| Phase 1 | Default-deny API, BFF cookies, RLS, encrypted integration tokens, replay protection, audit, TLS templates | Security evidence gate; внешний production probe обязателен |
| Phase 2 | Workspaces/projects/markets/campaigns/policies, roles, quotas, durable tasks/jobs | Tenant RLS, lease/retry/DLQ, idempotency |
| Phase 3 | Policy-aware orchestrator, approvals, action execution, emergency pause | Closed handlers, budget/risk approval, append-only audit |
| Phase 4 | Project Brain, knowledge/evidence/conflicts/snapshots, bounded learning | Provenance, confidence, nightly/on-demand gates |
| Phase 5 | Content 3.0 lineage от blueprint до account edition | Immutable revisions, claims/evidence, compliance |
| Phase 6 | Platform connections, fleet, calendar, publication attempts/posts/metrics | Real post ID, retries, health and rollout modes |
| Phase 7 | First-party tracking, conversions/leads, payout/cost/economics | Honest unknown attribution, currency isolation, privacy HMAC |
| Phase 8 | Telegram project context, alerts, reports и canonical Dashboard V3 | Context safety, confirmations, server-owned state |
| Phase 9 | Tourism и Korea Auto white pilots, direct capture, report economics, backup evidence | Два evidence-backed E2E canary перед расширением |
| Phase 10 | Platform maturity catalog, risk/domain groups, extra monetization, staff UI, metering, tariff previews, SaaS assessment | Flag-off default, bounded high-risk, no billing/public launch |

## Phase 10 delta

Закрыты все пункты раздела Phase 10:

- дополнительные platforms представлены capability catalog; Threads, X и
  LinkedIn не объявлены stable и стартуют в shadow;
- high-risk profile требует owner, явного подтверждения, manual approval,
  L0/L1 ceiling, cap и запрета обходных практик;
- один domain group не может смешивать risk classes, а активный risk profile
  требует отдельный активный tracking domain;
- Hybrid, Usage Based, License, Rental и Donation добавлены в существующий
  monetization catalog без удаления прежних моделей;
- owner/admin staff UI управляет заранее созданными Supabase Auth UUID;
- signed, allowlisted usage events записываются append-only, raw source
  reference заменяется HMAC, а quotas считаются по server capture time;
- Private, Team и Scale существуют только как future preview с
  `billing_enabled=false`;
- SaaS assessment проверяет технические controls, но база всегда требует
  `public_launch_allowed=false`.

## Проверки

Обязательный acceptance pipeline включает:

- Python unit/integration tests с PostgreSQL 16;
- RLS и cross-tenant probes;
- повторное применение migration;
- rollback guard tests;
- `ruff`, `mypy` и Bandit;
- `pip-audit` и production `npm audit`;
- Dashboard lint, Vitest, default build и BFF bundle scan;
- protected API/privacy/idempotency tests;
- production nginx template и repository security evidence gate.

PostgreSQL integration запускается в GitHub Actions через
`RLS_TEST_DATABASE_URL`. Локальная среда без PostgreSQL пропускает только эти
tests; merge разрешён исключительно после зелёного CI с PostgreSQL.

## Rollout и rollback

Каждая новая фаза включается только после additive migration при выключенном
флаге. Для Phase 10:

1. проверить свежий off-host backup manifest;
2. применить migration 25 при `EXPANSION_V10=false`;
3. пройти dark/schema и RLS probes;
4. включить один internal owner/admin workspace;
5. пройти shadow, затем ограниченный canary;
6. расширять только после observation window.

Runtime rollback — выключить `EXPANSION_V10` и
`VITE_EXPANSION_V10`, сохранив историю. Empty-only schema compensation
описана в `docs/runbooks/expansion-v10-rollout.md` и обязана остановиться при
наличии Phase 10 history.

## Что остаётся вне репозиторного завершения

- production backup и restore rehearsal на инфраструктуре владельца;
- реальные platform credentials, post IDs, метрики и traffic canaries;
- DNS/TLS для выбранных tracking domains;
- внешний authenticated/unauthenticated security probe и penetration test;
- публичная регистрация, self-service lifecycle, online payment,
  subscriptions, invoices и production billing;
- юридические, support и incident-response процедуры публичного SaaS.

Эти пункты нельзя честно отметить выполненными только изменениями кода.
