# Phase C1 — Orchestrator Integration Spine

Дата фиксации evidence: 2026-07-29

Implementation SHA: `bcc15c6f9fa05deeb3d4334049490644dcf4bf78`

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
  [30302828089](https://github.com/SPRO100/ubt-os/actions/runs/30302828089),
  479 backend/PostgreSQL tests, 40 Dashboard tests, green security job;
- E2: `BLOCKED`, staging не предоставлен;
- E3: `NOT APPLICABLE`;
- E4: `PENDING`.

Ни deploy, ни credentials, ни платные ресурсы, ни feature flags не
использовались. План E2, стоимость, env names, десять сценариев и удаление
данных находятся в `docs/completion/C1-staging-plan.md`. PR #62 остаётся Draft;
Phase C2 не начата.
