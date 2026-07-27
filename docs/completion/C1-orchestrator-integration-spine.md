# Phase C1 — Orchestrator Integration Spine

Дата: 2026-07-27  
Implementation HEAD: `5d620df1bca3ebf7cb8c46a01dd83412ecfd9893`  
Ветка: `codex/c01-orchestrator-spine`

## Результат

Repository-реализация C1 завершена. Record-only control plane преобразован в
единый внутренний путь:

```text
Strategy Lab / Project Thread
→ typed conversation turn
→ context + bounded Project Brain retrieval
→ persisted response and uncertainty
→ typed action proposal
→ policy/risk/cost decision
→ approval or explicitly approved L1 runbook
→ durable job
→ closed internal handler
→ execution result + audit
```

Внешнее исследование, генерация контента, публикация, расходы и публичный SaaS
не подключались.

## Канонические границы

- Свободный текст не создаёт и не разрешает side effect.
- Strategy Lab не выполняет project-scoped действие.
- Project Thread принимает действие только для собственного `project_id`.
- Secret-shaped input отклоняется до persistence; secret-shaped responder
  output заменяется безопасным сообщением об uncertainty.
- Только `L1_APPROVED_RUNBOOK` с явным `approved_runbooks` ставится в очередь
  без нового approval.
- `L2_BOUNDED_AUTONOMY` и `L3_EMERGENCY_CONTROL` требуют approval.
- `L0_ADVISORY`, prohibited action и превышение budget блокируются.
- Emergency pause не позволяет worker получить новое действие.
- Registry закрыт и не допускает произвольный handler name.

## Internal handler registry

| Handler | Поведение C1 |
|---|---|
| `project.propose` | сохраняет объяснимое предложение без side effect |
| `project.create` | после approval атомарно создаёт внутренний контур проекта |
| `policy.propose` | формирует внутреннее предложение policy |
| `policy.activate` | после approval создаёт новую неизменяемую policy version |
| `project_brain.bootstrap` | строит внутренний niche passport |
| `task.create` | создаёт workspace-scoped internal task |
| `report.preview` | возвращает preview без внешней доставки |
| `project.pause` | переводит проект в `paused` |
| `project.resume` | переводит проект в `active` после policy/role path |
| `runbook.checklist` | сохраняет совместимый ограниченный internal runbook |

Content, publication, spending и external research handler отсутствуют
намеренно.

## Атомарное создание проекта

После отдельного approval функция `create_project_from_action_c1` в одной
транзакции создаёт:

- project и initial policy/version;
- market;
- source и offer;
- campaign;
- Project Brain snapshot;
- audit event с `external_side_effects=false`.

Resource IDs детерминированы от action ID. Повтор action replay возвращает тот
же результат и не создаёт дубликаты.

## Retry и restart

`action_executions` хранит отдельный `attempt_no`. После transient failure
действие возвращается в `queued`, а новый durable claim создаёт следующий
execution attempt. После истечения lease C1:

1. закрывает зависший execution честной ошибкой;
2. синхронизирует action с retry/DLQ status job;
3. допускает новый claim только для `queued` action;
4. сохраняет историю каждого attempt.

## UI/API

Dashboard V3 Strategy Lab получил:

- Strategy Lab и Project Thread context;
- сохранённый диалог;
- типизированный паспорт нового проекта;
- summary перед approval;
- approve/reject;
- policy reason, state, result и error;
- polling результата без browser business persistence.

API добавляет list/detail threads и canonical conversation turns. Все mutation
проходят cookie-authenticated BFF, trusted-origin и idempotency boundary.

## Rollout

1. Оставить `ORCHESTRATOR_V3=false`.
2. Создать проверенный backup.
3. Применить migration 26.
4. Развернуть API, dashboard и worker с флагом выключенным.
5. Выполнить E2 staging smoke на отдельном test workspace.
6. Включить `ORCHESTRATOR_V3=true` только в staging.
7. Проверить десять acceptance criteria C1 и наблюдать audit/jobs.

Production rollout, deploy и включение flag в этой фазе не выполнялись.

## Rollback

- Runtime: `ORCHESTRATOR_V3=false`, затем перезапуск API/worker.
- Schema: compensation
  `deploy/26_orchestrator_integration_spine.rollback.sql`.
- Compensation откажется удалять C1 schema, если найдёт C1 messages, actions
  или retry attempts. Сначала требуется reconciliation и сохранение audit.
- Legacy остаётся доступным rollback-контуром и не удалён.

## Evidence status

- E1: `PASS`; local checks и GitHub CI run `30296553077` зелёные,
  включая PostgreSQL 16 migration/RLS scenario.
- E2: `BLOCKED` — staging environment/access в текущей сессии отсутствует.
- E3: не требуется и сознательно исключён, потому что C1 не вызывает external
  side effect.
- E4: ожидается решение владельца после E2.
