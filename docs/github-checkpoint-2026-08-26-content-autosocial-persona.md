# UBT-OS — GitHub checkpoint: Content-OS / AutoSocial / Persona Studio

Дата: 2026-08-26
Источник: production-сервер, sync audit (git fetch/rev-parse, без
force-push, без rewrite history).

## Итог

`SPRO100/content-os`, `SPRO100/AutoSocial` и `SPRO100/ubt-os`
синхронизированы: `local main == origin/main` на всех трёх, подтверждено
свежим `git fetch` + `git rev-parse` после push.

Ранее (до починки прав на `/opt/ubt-os`) `git fetch` в ubt-os был
заблокирован permission-ошибкой, из-за чего локально закэшированный
`origin/main` выглядел иначе, чем есть на самом деле, а это, в свою
очередь, выглядело как потенциальное расхождение (divergence). После
починки прав свежий `fetch` показал: реальный `origin/main`
(`7aed97b1cf9c051a137eb11bf05708fc182816a0`) — прямой предок локального
`main`. То есть push был простым fast-forward на 2 локальных коммита
(`acb90d6`, `3515328b`), никакого конфликта историй не было и слияние не
потребовалось.

## Архитектура компонентов

```
UBT-OS (этот репозиторий)
  — верхнеуровневая архитектура, roadmap, документация системы
      ↓
CONTENT-OS  (/opt/content-os, SPRO100/content-os)
  — control plane: проекты, контент, ассеты, Orchestrator, approvals,
    publishing router, Dashboard
      ↓
AutoSocial  (/opt/autosocial, SPRO100/AutoSocial)
  — execution plane: браузерная автоматизация публикации, аккаунты,
    session verification, systemd-сервис autosocial-dashboard.service
      ↓
Persona Studio  (/opt/persona-studio, внешний upstream TechQaiser/persona-studio)
  — browser identity/session engine: fingerprint-профили, CDP attach,
    cookie/session storage; systemd-сервис persona-api.service
      ↓
Instagram / TikTok / (в перспективе Threads, X, YouTube, LinkedIn, Pinterest)
```

### Зоны ответственности

- **CONTENT-OS** — единственный canonical control plane для проекта,
  контента, ассетов и решения "что и куда публиковать". Talks to AutoSocial
  исключительно через `src/server/integrations/autosocial.ts` (HTTP,
  `127.0.0.1:3000`, loopback-only).
- **AutoSocial** — единственная реализация реальной публикации через
  браузер. Владеет моделью аккаунтов (`accounts-state.json`), session
  verification (`session-check.js` + platform-specific verifiers), и
  publish-исполнением (`*-uploader.js`). CONTENT-OS никогда не
  реализует publish-логику повторно.
- **Persona Studio** — единственный источник browser identity/fingerprint
  и живой CDP-сессии. AutoSocial никогда не запускает Chromium напрямую в
  обход Persona для аккаунтов с `personaProfileId`.

## Verified component versions

### CONTENT-OS

- repository: `SPRO100/content-os`
- commit: `51f795825a6ab893027beb341a6282fc8e1f724e`
- sync: `local main == origin/main`

### AutoSocial

- repository: `SPRO100/AutoSocial`
- commit: `aada4588a6b8a78ec5658fe7421f2ed88450b857`
- sync: `local main == origin/main`
- upstream (не синхронизируется, не изменяется): `Katzca/AutoSocial`

### Persona Studio

- upstream: `TechQaiser/persona-studio`
- локально задеплоенный commit: `419f876f5f6d7b9750a6830de3305295169fdc06`
  ("fix: expose TCP CDP port for Persona attach")
- локальные модификации: да, один commit поверх upstream (`c0795a5`), не
  запушен.
- **Reproducibility risk**: production-надёжность AutoSocial зависит от
  этого локального патча (открывает TCP CDP-порт при passthrough
  `--remote-debugging-port`). Свежий чистый чекаут upstream без этого
  патча воспроизведёт исходный баг. Push отложен — требует отдельного
  явного разрешения оператора.

## Текущий статус UBT-OS

### Working / implemented (подтверждено на этом сервере)

- Content-OS Dashboard
- AutoSocial integration из Content-OS (publishing router, preflight)
- Persona account/profile integration
- Publishing preflight (TikTok, Instagram)
- Instagram fail-closed session verification (login/signup/checkpoint/consent)
- AutoSocial под systemd (`autosocial-dashboard.service`, User=claude)
- TikTok publishing (route resolution, approval gate, idempotency, retry)
- Канонический media probe (ffprobe)
- Orchestrator reliability (tool-call truthfulness, model failover, freshness)

### Deferred

- Keitaro feedback loop
- profit attribution
- autonomous ROI optimization
- autonomous scaling

## Roadmap

**Phase A — Reliable Publishing Foundation**
Instagram E2E, TikTok E2E, session verification, publish verification,
duplicate protection.

**Phase B — Account Operations**
Supplier account import, Persona provisioning, cookie import, re-login
workflow, account health, batch account management.

**Phase C — Content Factory**
Prompt/scenario, video generators, content preparation, captions,
uniqueness/variants.

**Phase D — Distribution**
Account selection, scheduling, queues, limits, publishing policies.

**Phase E — UBT-OS Orchestration**
Autonomous task planning, content/account coordination, monitoring,
recovery, operator escalation.

**Later**
Keitaro, conversion feedback, revenue/profit attribution, autonomous
optimization, scaling.

## Repository relationship (решение)

Отдельные репозитории сохраняются, monorepo-миграция сейчас не
выполняется:

- `ubt-os` — master architecture/index.
- `content-os` — management/control plane.
- `AutoSocial` — social execution plane.
- `persona-studio` — external browser identity/session dependency.

## Открытые вопросы

- Persona Studio: один production-critical непушенный commit
  (`419f876f`) — push требует отдельного явного разрешения оператора,
  не выполняется автоматически в рамках этого checkpoint.
- В `/opt/ubt-os` есть отдельное, не относящееся к этому checkpoint
  изменение (`deploy/32_project_action_decision.sql`, SQL-синтаксис) и
  один untracked файл (`.claude/settings.local.json`) — оба оставлены
  нетронутыми и не входят в этот commit.
