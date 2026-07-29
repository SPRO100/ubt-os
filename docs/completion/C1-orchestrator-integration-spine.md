# Phase C1 — Orchestrator Integration Spine

Дата фиксации evidence: 2026-07-29

Implementation SHA: `8af6a8a3dec589b66f843bdecb2fada400e84dfc`

Ветка: `codex/c01-orchestrator-spine`

## Канонический путь

```text
Browser or Telegram message
→ identity and active context
→ Strategy Lab or Project Thread
→ bounded Project Brain context
→ substantive response with uncertainty
→ optional typed proposal from the closed registry
→ policy/autonomy/risk/cost evaluation
→ role-bound approval
→ durable job
→ internal handler
→ execution result, error/rollback and audit
```

Свободный текст и LLM output не разрешают side effect. Typed contract, policy
check и approval сохраняются обязательными. Dialogue-created actions всегда
требуют явного approval, даже если их тип мог бы быть L1.

## Strategy Lab и project intake

Strategy Lab сравнивает typed ideas по expected effect, evidence, cost, risk и
time-to-signal, формирует рекомендацию и явно перечисляет недостающие данные.
Он не выполняет project-scoped side effect.

Перед `project.create` владелец видит и может изменить цель, KPI, market, GEO,
language/timezone, monetization model, source, offer, budget/currency, primary
conversion, risk class, autonomy, prohibited actions и report schedule.
Approval-bound bootstrap атомарно создаёт project, policy, market, source,
offer, campaign и Project Brain snapshot без внешнего side effect.

## Currency boundary

Один typed `CurrencyCode` (`^[A-Z0-9]{3,12}$`) используется C1-контрактами
project/campaign budget, policy budget envelope, action estimated cost и
Strategy Idea cost. Базовые UI-валюты: USDT, USD и RUB. Migration 26 расширяет
только `campaigns.budget_currency` и `action_proposals.currency` до
`VARCHAR(12)`; guarded rollback отказывается сужать их при наличии кода длиннее
трёх символов.

Стоимость хранится и показывается как integer `minor units`; Dashboard не
применяет неподтверждённую decimal precision, включая USDT. Если Strategy Lab
получает разные валюты без exchange-rate snapshot, стоимость исключается из
score, а response/context получают
`mixed_currency_requires_exchange_rate`. C1 не загружает и не придумывает курс.

## Authorization

- owner: все финальные решения;
- admin: только bounded low-risk решения;
- editor: предложения и emergency pause, но не approval/resume;
- viewer: read-only;
- high-risk/L3, `project.create`, `policy.activate` и `project.resume`: только
  owner;
- emergency pause безопасно доступен writer-роли; снять pause может только owner.

API выполняет предварительную проверку, PostgreSQL/RLS — авторитетную повторную
проверку.

## Action lifecycle

Browser card и canonical API показывают intent, rationale, project, policy
version, expected effect, estimated cost/currency, risk, evidence, approval
requirement, current state, execution result, error и rollback plan.

## Browser/Telegram parity

Обе поверхности используют `OrchestratorConversationService`, один canonical
thread/action/approval lifecycle и детерминированные idempotency boundaries.
Telegram `/propose` создаёт typed proposal через закрытый registry и не сообщает
успех, пока durable state этого не подтверждает. Responder unavailable, replay и
role denial возвращают честный результат.

## Durable execution

Jobs имеют lease, retry attempts, restart repair и DLQ/error state. Emergency
pause блокирует новые claims. Каждый execution attempt сохраняется отдельно;
unknown handler и secret-shaped result fail-closed.

## Registry

В C1 зарегистрированы только внутренние handlers:

- `project.propose`;
- `project.create`;
- `policy.propose`;
- `policy.activate`;
- `project_brain.bootstrap`;
- `task.create`;
- `report.preview`;
- `project.pause`;
- `project.resume`;
- `runbook.checklist`.

Content, publication, spending, external research и C2 handlers отсутствуют.

## Evidence и rollout boundary

- E1: `PASS`, GitHub CI
  [30443958583](https://github.com/SPRO100/ubt-os/actions/runs/30443958583),
  488 backend/PostgreSQL tests, 42 Dashboard tests, green security job;
- E2: `DEFERRED BY OWNER`, staging evidence остаётся обязательным и
  непройденным;
- E3: `PENDING` для будущих внешних интеграций;
- E4: `PENDING`;
- production readiness: `NO-GO`.

Ни deploy, ни credentials, ни платные ресурсы, ни feature flags не
использовались. План E2, стоимость, env names, десять сценариев и удаление
данных находятся в `docs/completion/C1-staging-plan.md`. Отсрочка E2 не
блокирует repository-only Core track, описанный в
`docs/governance/repository-first-roadmap.md`. PR #62 остаётся Draft; следующий
Core slice не начат.
