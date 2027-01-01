# UBT-OS

**Русский** | [English](README.en.md)

[Архитектура](#core-architecture) · [Состояние проекта](#current-production-state) · [Roadmap](#roadmap) · [ADR](#architecture-decisions)

## Mission

UBT-OS — целевая система: единый operating system / control plane для
управления трафиковыми проектами. Оператор управляет **проектом**, а не
вручную отдельными аккаунтами и публикациями.

### Dashboard V4 — пример интерфейса

![UBT-OS Dashboard V4: оркестратор, рекомендации, решения и алерты на демонстрационных данных](docs/completion/evidence/dashboard-v4-today-redesign/desktop-1536x960.png)

*Превью репозиторного Core: скриншот интерфейса с тестовыми данными, не реальные показатели и не подтверждение production-развёртывания. [Подробности скриншота](docs/completion/evidence/dashboard-v4-today-redesign/README.md).*

### Производственный цикл

```mermaid
flowchart LR
  P["Проект<br/>Стратегия"]:::primary
  A["План производства<br/>Аккаунты"]:::process
  C["Контент<br/>Контроль качества"]:::process
  T["Публикация<br/>Трекинг"]:::process
  D["Аналитика<br/>Решения и оптимизация"]:::evidence
  P --> A --> C --> T --> D
  D -.->|Следующий цикл| P
  classDef primary fill:#4338CA,stroke:#312E81,color:#FFFFFF,stroke-width:2px;
  classDef process fill:#E0E7FF,stroke:#6366F1,color:#1E1B4B;
  classDef evidence fill:#CCFBF1,stroke:#0D9488,color:#134E4A;
  classDef caution fill:#FFF7ED,stroke:#EA580C,color:#7C2D12;
```

<details>
<summary>Текстовая схема цикла</summary>

```
PROJECT
  → STRATEGY
  → PRODUCTION PLAN
  → ACCOUNTS
  → CONTENT
  → QUALITY CONTROL
  → PUBLISHING
  → TRACKING
  → ANALYTICS
  → DECISIONS / OPTIMIZATION
  → следующий производственный цикл
```

</details>

Ниже — не декларация готовности. Каждый блок этой цепочки отдельно
оценён по факту (код, тесты, git state, production-архитектура) в разделе
"Current Production State".

**Foundry — отдельный проект и не входит в UBT-OS.** См. ADR 0031.

## System Overview — два контура (важно прочитать перед любой задачей)

В этом репозитории сосуществуют **два разных, не объединённых контура**.
Смешать их — самая частая ошибка, которую этот README должен предотвратить.

### 1. Production Stack (реально работает, реальные данные)

`CONTENT-OS` + `AutoSocial` + `Persona Studio` — три отдельных сервиса,
работающих под systemd на этом хосте, обслуживающие реальные Instagram/
TikTok аккаунты. Это система, с которой велась вся практическая работа
последних checkpoint-сессий (GitHub-синхронизация, Persona Studio fork,
Account Import V1). У неё простая, ограниченная модель: `projects`,
`accounts`, `publications` — без Offer, без tracking links, без Traffic
Router.

### 2. Core / repository-first track (`ubt_os/`, спроектирован, НЕ развёрнут)

Python-пакет `ubt_os/` (174 файла, ~49k строк) с обширной архитектурой:
workspaces, projects, markets, campaigns, sources, offers, fleet accounts,
publication adapters, first-party attribution, tracking links (`/r/{slug}`),
economics. Покрыт репозиторными тестами (1404 passed по последнему полному
прогону) и 25 ADR (`docs/adr/0001`–`0025`). Но собственная governance этого
контура прямо и неоднократно фиксирует:

> Production is `NO-GO`. E1 (repository) evidence does not close or
> replace E2/E3/E4 (runtime) evidence.

— см. `CLAUDE.md`, `docs/governance/repository-first-governing-spec.md`,
`docs/completion/final-repository-release-candidate-report-2026-08-12.md`.
На этом хосте нет ни одного systemd-сервиса, ни одного слушающего порта,
соответствующего `docker-compose.yml` этого контура (postgres/redis/
litellm/nginx/api/workers) — проверено 2026-08-26.

**Практическое следствие:** этот Core-контур уже во многом спроектировал
то, что Phase 3–6 текущей задачи просит зафиксировать как решение (Project/
Offer, tracking links, attribution, Keitaro-as-optional — см. ADR 0016,
0021, 0022). Новые ADR 0026–0030 в этом репозитории **переносят те же
принципы на Production Stack** как целевую модель, а не изобретают их
заново — но реализация в `content-os`/`AutoSocial` почти везде отсутствует
(см. таблицу ниже).

## Core Architecture

```mermaid
flowchart TB
  U["UBT-OS<br/>Архитектура / roadmap / ADR"]:::primary
  subgraph PROD["Production Stack — развёрнутые сервисы"]
    direction TB
    C["CONTENT-OS<br/>Управление проектом"]:::process
    A["AutoSocial<br/>Исполнение и публикация"]:::process
    P["Persona Studio<br/>Профили и сессии"]:::process
    S["Платформы публикации"]:::evidence
    C --> A --> P --> S
  end
  subgraph CORE["Отдельный контур Core / repository-first"]
    direction TB
    K["ubt_os/ — Python Core<br/>Репозиторная реализация"]:::process
    N["Production: NO-GO<br/>Runtime-доказательства не закрыты"]:::caution
    K --> N
  end
  U --> C
  U -.-> K
  classDef primary fill:#4338CA,stroke:#312E81,color:#FFFFFF,stroke-width:2px;
  classDef process fill:#E0E7FF,stroke:#6366F1,color:#1E1B4B;
  classDef evidence fill:#CCFBF1,stroke:#0D9488,color:#134E4A;
  classDef caution fill:#FFF7ED,stroke:#EA580C,color:#7C2D12;
```

<details>
<summary>Текстовая схема и пути компонентов</summary>

```
UBT-OS (этот репозиторий)
  — верхнеуровневая архитектура, roadmap, ADR, project state
      ↓
CONTENT-OS  (/opt/content-os → SPRO100/content-os)
  — control plane: проекты, контент, ассеты, Orchestrator, approvals,
    publishing router, Dashboard
      ↓
AutoSocial  (/opt/autosocial → SPRO100/AutoSocial)
  — execution plane: браузерная автоматизация публикации, аккаунты,
    session verification, supplier import
      ↓
Persona Studio  (/opt/persona-studio → SPRO100/persona-studio,
                 upstream TechQaiser/persona-studio)
  — browser identity/profile/session runtime, CDP
      ↓
Instagram / TikTok / YouTube / (в перспективе другие платформы)
```

</details>

Подробная component-level архитектура — см.
`docs/github-checkpoint-2026-08-26-content-autosocial-persona.md` (точечный
снимок на момент своей сессии; актуальные проверенные коммиты — в
`docs/project-state.yaml`, который и обновляется чаще).

## Project Model

Принятое архитектурное решение (ADR 0026):

- **Project** — основная бизнес-сущность верхнего уровня: собственная
  Strategy, Production Plan, N Instagram/TikTok/YouTube-аккаунтов,
  собственный Content pool, Publications, Tracking, Analytics, Decisions.
- **Project != Offer.** `PROJECT → ACTIVE OFFER` — оффер можно сменить, не
  перестраивая аккаунтную инфраструктуру.
- Статус в production-стеке: `projects`/`accounts` есть в `content-os`;
  отдельной сущности `Offer` — нет. **PARTIAL.**

## Component Responsibilities

Роли сверены с реальным кодом (не придуманы):

- **UBT-OS** — верхнеуровневая архитектура/roadmap/ADR/project state.
  Не содержит production runtime логики для аккаунтов/публикаций.
- **CONTENT-OS** (Next.js, SQLite/Drizzle, systemd `content-os.service`,
  порт 7652) — operator-facing control plane: проекты, контент, ассеты,
  publishing router (`publishing.preflight`/`publishing.publish`),
  approvals, Orchestrator, Learning Engine. Никогда не реализует
  browser-автоматизацию самостоятельно — вызывает AutoSocial по HTTP
  (`src/server/integrations/autosocial.ts`, loopback-only).
- **AutoSocial** (Node, systemd `autosocial-dashboard.service`, порт 3000,
  bind 127.0.0.1) — единственная реализация: аккаунтная модель
  (`accounts-state.json`), supplier-file import (`src/importers/`),
  session verification (per-platform verifiers, единственный verifier на
  платформу), реальная browser-публикация (`*-uploader.js`). Использует
  Persona Studio для identity/session, никогда не поднимает Chromium в
  обход неё для аккаунтов с `personaProfileId`.
- **Persona Studio** (Python, systemd `persona-api.service`, порт 8787,
  upstream `TechQaiser/persona-studio`, форкнут в `SPRO100/persona-studio`
  с одним production-патчем `419f876f`) — browser fingerprint/profile/
  identity runtime, CDP attach. Не знает о проектах/контенте/платформах
  верхнего уровня.

## Current Production State

Легенда статусов — см. "Status Legend" внизу.

| Блок | Статус | Доказательство |
|---|---|---|
| Content-OS Dashboard | DEPLOYED, но с production-hygiene drift | порт 7652 отвечает, но `content-os.service` (systemd) фактически `inactive` — трафик обслуживает отдельный root-owned `next start` процесс вне systemd. Обнаружено 2026-08-26, не связано с этим checkpoint; требует операторского приведения под systemd (см. "Current Milestone") |
| AutoSocial integration (preflight/publish router) | DEPLOYED | `publishing-router.service.ts`, `autosocial.ts`; `autosocial-dashboard.service` активен под systemd, но после 2026-08-26 нуждается в рестарте, чтобы забрать код из commit `4bfb0ed` |
| Persona account/profile integration | DEPLOYED | `/api/persona/*` routes, использовалось в реальных сессиях |
| Project model (`projects`, `accounts`) | DEPLOYED | `content-os` schema, реальные проекты в production |
| Offer / Active Offer / Fallback Offer | DEPLOYED, TESTED | `offers` table + `offers.service.ts` (`content-os`); exactly-one-Active-Offer enforced by construction (single nullable column, never a per-row flag); switch is one atomic UPDATE and now auditable (`PROJECT_ACTIVE_OFFER_CHANGED`/`PROJECT_FALLBACK_OFFER_CHANGED` activity events). content-os `5886686`→`06bbe08` (ADR 0026, 0027) |
| Permanent account tracking links / Traffic Router | DEPLOYED, TESTED, LIVE-VERIFIED | `account_tracking_links` table, immutable random (non-username-derived) key, public `GET /a/[key]` route resolves Account→current Project→Active/Fallback Offer→Destination, fail-closed neutral response on unknown key/no route, privacy-conservative `tracking_events` (no IP). Real bug found and fixed in production this milestone: tracking-key platform casing (lowercase, from AutoSocial) vs `automation_account_links.platform` casing (TitleCase) meant every real tracking link silently resolved `NO_ROUTE` until fixed (content-os `7e7cc70`). Live-verified via an actual HTTP 307 redirect through the deployed router (ADR 0027) |
| Offer & Link Routing — Platform Link Capabilities | PARTIAL, DEPLOYED | AutoSocial capability-based mechanism model (`PROFILE_WEBSITE`/`DESTINATION_LINK`/`VIDEO_LINK`/`COMMENT_ANCHOR`/`BUSINESS_PAGE`) shipped (AutoSocial `2a6e399`) — only `PROFILE_WEBSITE` has real detection (Instagram/TikTok Website field, fail-closed to `UNKNOWN` for the rest, per ADR 0033 §7's "unknown != available"). Tracking Campaign/Tracking URL as separate entities and TikTok Destination Link detection remain **PLANNED**, deliberately not started (ADR 0033 explicitly defers them) |
| Instagram session verification (fail-closed) | TESTED, DEPLOYED | `instagram-verify.js`, реальный инцидент 2026-08-26 задокументирован и покрыт regression-тестами |
| Instagram session verification — positive-evidence READY / fail-closed UNKNOWN / ACCOUNT_SUSPENDED | TESTED, DEPLOYED, PRODUCTION-VALIDATED | ADR 0034 — реальные инциденты 2026-08-27 (`bruna118564` false-positive READY на `/accounts/suspended/`, `brenda9875428` недоказанный `LOGIN_REQUIRED` на `ERR_TOO_MANY_REDIRECTS`); AutoSocial `439dbcd`, content-os `a95cb7b`; оба re-checked вживую после деплоя — `bruna118564` → `ACCOUNT_SUSPENDED`, `brenda9875428` → `UNKNOWN`, ни один больше не READY/LOGIN_REQUIRED |
| Instagram Session Recovery V2 (bounded transition-aware settle, diagnostic capture) | ENGINEERING-COMPLETE, DEPLOYED; SAFETY VALIDATED; FUNCTIONAL RECOVERY NOT YET PROVEN | ADR 0035 — AutoSocial `dedd81f`, content-os `b1f3a70`. Real E2E 2026-08-27 (5/6 accounts, `bruna118564` excluded as already suspended): 0 unsafe actions, 0 false READY, full isolation — но ни один аккаунт естественно не попал в `COOKIE_CONSENT_REQUIRED` в этом прогоне, так что сама recovery-функциональность осталась непроверенной вживую (полностью покрыта unit-тестами) |
| Instagram CHALLENGE_REQUIRED (`scraping_warning`) | IMPLEMENTED, TESTED; DEPLOY PENDING | Реализовано на всех путях — "Check session", "Update Session" (коммит `9a3af8f`) и новый импорт `pipeline.js#processRecord` (коммит `4bfb0ed`). Не подтверждено вживую — сервис ждёт рестарта |
| Session Recovery Pipeline — state machine, fail-closed safety, batch isolation | DEPLOYED, TESTED | ADR 0032; AutoSocial `81d2eed`, content-os `79e8cbe`. Confirmed via a real 4-account E2E (2026-08-26): correct classification, no security bypass, no infinite loop (REDIRECT_LOOP triggered correctly twice), Persona stayed healthy, accounts fully isolated |
| Session Recovery Pipeline — actual cookie-consent auto-recovery action | PARTIAL / NOT YET WORKING | Same E2E: 0/4 real accounts reached READY. 2 clicked the correct button but the state didn't advance after re-verify (redirect-loop, not yet root-caused); 1 found no recognized button at all. Not fixed in this checkpoint - needs separate investigation |
| `content-os` ↔ `AutoSocial` session-status contract | IMPLEMENTED, TESTED; DEPLOY PENDING | `SessionStatus`/`ImportRecordResult`/`ImportReport` типы включают `challenge_required`/`CHALLENGE_REQUIRED`; publish-readiness gate, Dashboard tone/label, import summary и session filter обновлены (content-os commit `14a7973`, 755/755 тестов, `tsc --noEmit` чист). Не подтверждено вживую — сервис ждёт рестарта |
| Supplier file import: format/platform detection | DEPLOYED, TESTED | `detector.js` + adapters (`instagram-colon`, `tiktok-pipe7`, `youtube-supplier`, `csv`, `credentials-auto`); 318 AutoSocial-тестов, 307 pass (11 pre-existing unrelated fails в `tiktok-blocking-overlays.test.js`) |
| Supplier file import: JSON cookie bundle detection | DEPLOYED, TESTED | `field-detect.js`, `tokenizer.js`, `credentials-auto.js` (2026-08-26) |
| Safe preview (masked credentials, no raw secrets) | DEPLOYED, TESTED | `normalize.js#toSafePreview`, `upload-store.js` (in-memory, TTL, never touches disk) |
| Batch import, duplicate handling, Update Session | DEPLOYED, TESTED | `pipeline.js` (`SKIPPED_DUPLICATE`, `canUpdateSession`) |
| Persona provisioning + rollback | DEPLOYED, TESTED | `pipeline.js#processRecord` (create → link → cookie import → rollback on failure) |
| Cookie import into Persona (incl. expiry fix) | DEPLOYED, TESTED | `cookie-adapter.js` |
| TikTok session verification | DEPLOYED | `tiktok-verify.js`, real E2E publish test confirmed in an earlier session |
| Publishing (TikTok, Instagram via browser automation) | PARTIAL | route resolution/approval/idempotency exist; only one confirmed real Instagram E2E publish to date, subsequently hardened after a session-detection false positive |
| Content pipeline (generation, QC) | DEPLOYED, TESTED, LIVE-VERIFIED | `content-supply.service.ts` (content-os `e4ef10c`) autonomously reuses the existing Factory pipeline (`createFactoryJob`/`prepareFactoryContent`/`requestFactoryGeneration`) to fill a Project's content buffer per its Strategy — no operator has to manually create content. QC (`content_qc_results`, 5 rules) is now unified via `tryAdvanceThroughQC` across BOTH the manual Factory path and the autonomous path — no path bypasses QC by virtue of its origin. Live-verified end to end against the real production database: real generation → real QC PASS → READY_TO_PUBLISH, zero manual content creation |
| Production Plan | DEPLOYED, TESTED, LIVE-VERIFIED | `production_plans` table (project+platform, `enabled`, pacing/retry tunables) + `advanceProductionPlans()` wired into the existing 15s autonomous runtime tick. Selects a live-QUALIFIED, paced AutoSocial account via the existing Qualification Engine, publishes via the canonical `publishing-router.service.ts#publish()`/`retryPublication()` (bounded ≤3 retries, UNCONFIRMED never auto-retried/reassigned), gated by QC. Structured operator-facing blocking reason codes (`NO_ACTIVE_OFFER`, `NO_QUALIFIED_ACCOUNT`, `QC_FAILED`, `QC_REVIEW_REQUIRED`, `PUBLISH_FAILED`, `PUBLISH_UNCONFIRMED`, `ROUTE_UNRESOLVED`, `INVALID_DESTINATION`, `ACCOUNT_UNAVAILABLE`). content-os `c57c9ee`→`06bbe08`. Live-verified: capabilities registered, tick runs error-free, Dashboard renders — zero real Production Plans enabled in production (deliberately, to avoid unintended real autonomous publishing) |
| Tracking / Attribution / Conversions / Postback (ADR 0028, 0029) | DEPLOYED, TESTED, LIVE-VERIFIED | `click_id` (unique-indexed) travels forward on the redirect (`?ubt_click_id=...`); `conversions` table with idempotent postback ingestion (`POST /api/tracking/postback`, timestamped HMAC, fail-closed without a configured secret); deterministic last-click attribution with an honest UNATTRIBUTED reason (no click id / unknown click id / not redirected / outside the 30-day window); Offer-at-click-time immutability now proven through a real conversion, not just the click row (real regression test: switch Active Offer after a conversion is recorded, conversion still reports the original Offer). Live-verified against the real deployed process: real HTTP redirect with a real click ID, a real signed postback recorded and attributed, a real duplicate rejected as non-counting, a real bad-signature postback rejected 401. content-os `21cfbae` |
| Economics (Revenue/Cost/Profit/ROI) | DEPLOYED, TESTED | Revenue in integer minor units (never float) with explicit ISO-4217 currency, never silently summed across currencies. Known cost reuses the pre-existing AI-generation cost ledger (`economics.service.ts`, unchanged) — Known/Unknown/Zero cost are three distinct honest states; ROI is `COST_UNKNOWN` (never a number) when cost coverage is incomplete, and `UNDEFINED_ZERO_COST` (never `Infinity`/`NaN`) when real known cost is zero. Platform/account/offer breakdowns report clicks/conversions/revenue only — cost has no such granularity and none was fabricated. **Known cost reflects AI generation spend only — account/proxy/infrastructure/ad-spend costs are not tracked anywhere in this system.** content-os `21cfbae` |
| Analytics beyond platform-native metrics | PARTIAL, DEPLOYED | `publication_metrics`/`publication_analyses` exist for platform-native metrics (unchanged); project-level Revenue/Cost/Profit/ROI + platform/account/offer breakdowns now exist (see Economics row above) — Dashboard extends the existing Project Tracking page with a window selector (today/24h/7d/30d/lifetime) |
| Decision Engine / autonomous optimization | PARTIAL, DEPLOYED, LIVE-VERIFIED | Three conservative, fully-audited policies (`ACCOUNT_PERFORMANCE_V1`, `PRODUCTION_PACING_V1`, `OFFER_PROPOSAL_V1`) in `decision-engine.service.ts`, reusing the existing 15s runtime tick (no new scheduler). Every evaluation — including insufficient-data/cooldown `NO_ACTION` — writes an append-only `decisions` audit row. Data-sufficiency gate (30 clicks default) + 24h per-target cooldown prevent acting on noise and prevent flapping. Real feedback into the next production cycle: account priority re-weighting feeds the existing account tie-break, and sustained real zero-conversion traffic auto-pauses a Production Plan. Offer switching is `PROPOSE_OFFER_SWITCH` only — **never automatic**, per ADR 0033 §11's explicit governance; Production Plan **resume is never automatic** either, operator-only by design. Safety still outranks performance by construction — this only re-orders already-QUALIFIED accounts, never bypasses Qualification. content-os `21cfbae` |
| Project Strategy | DEPLOYED, TESTED | `project_strategies` — structured business intent (objective, target platforms, content themes, allowed content types, buffer target), the missing PROJECT → STRATEGY → PRODUCTION PLAN link. `deriveProductionPlanSettings()` is a pure, deterministic translation — no LLM output can ever directly trigger publishing. content-os `e4ef10c` |
| Generation budget guardrail | DEPLOYED, TESTED | `project_budgets` reuses the existing AI-generation cost ledger unchanged. Absence of a row is reported as genuinely UNCONFIGURED, never silently unlimited or zero; unknown-basis/different-currency cost events are reported separately and never inflate or suppress a block decision. content-os `e4ef10c` |
| Account Fleet + Capacity | DEPLOYED, TESTED | `fleet.service.ts` — per-platform account grouping with live qualification status, and a conservative qualified-capacity model grounded in the same pacing rule `production-plan.service.ts` already enforces. Health always outranks performance by construction (verified: a prioritized-but-REJECTED account contributes zero qualified capacity). content-os `e4ef10c` |
| Learning → production preference | DEPLOYED, TESTED | `learned-preferences.service.ts` — the first real consumer of the pre-existing Hypothesis Learning Engine. A `SUPPORTED`, non-stale (60-day decay), project-scoped provider preference is a soft AUTO-policy tie-break in `model-router.ts` — never overrides availability/compatibility/cost, never affects `MANUAL` policy, never crosses project boundaries. Recipe/theme-level learning was deliberately not implemented (ADR 0029 attribution-granularity boundary). content-os `e4ef10c` |
| Project Loop State / Factory Control Plane | DEPLOYED, TESTED | `project-loop-state.service.ts` computes "is this Project running autonomously, and if not, why?" as a primary state plus a real blocker list, derived from Strategy/Budget/Fleet/Capacity/Content-Supply/Production-Plan/Offer-route/Decisions — no new source of truth. Surfaced on the existing Project Production page and Projects list; Orchestrator capabilities `factory.getState`/`setStrategy`/`setBudget`/`pauseFactory`/`resumeFactory` (explicitly no Offer-switch execution, no automatic resume). content-os `e4ef10c` |
| Core / repository-first track (`ubt_os/`) | REPOSITORY-COMPLETE, PRODUCTION NO-GO | собственная governance; не развёрнут на этом хосте (проверено: нет systemd-сервисов, нет слушающих портов docker-compose стека) |

## Open Investigation (not "Current Milestone" — see Roadmap for what's actually most recent)

Canonical drift correction (2026-08-28): this section used to be titled
"Current Milestone", which went stale — two further milestones ("Project →
Content → Publishing → Traffic Foundation", then "Traffic Intelligence →
Attribution → Conversions → Economics → Analytics → Decision Engine →
Autonomous Optimization", content-os `21cfbae`) were completed and deployed
after this investigation without the heading being corrected. The findings
below are still real and still unresolved — nothing above was blocked on
them — but this is an open, orthogonal investigation, not "the" current
milestone. See "Roadmap" above for the actual most-recently-completed work.

**Account Infrastructure: Supplier Import → Persona → Cookies → Session
Readiness → Session Recovery**

- Зачем: без надёжного импорта, честной session-readiness и автономного
  восстановления рутинных session-состояний ничего выше по цепочке
  (Content, Publishing, Tracking) не может безопасно работать на N
  аккаунтах без ручного вмешательства оператора на каждый.
- Затронутые компоненты: `AutoSocial` (`src/importers/*`, `pipeline.js`,
  `instagram-verify.js`, `instagram-recovery.js`, `session-recovery.js`,
  `session-check.js`), `content-os` (Automation UI, `autosocial.ts`
  integration client).
- Definition of Done:
  1. Supplier-файл с реальной структурой распознаётся автоматически. **Done**
     (2026-08-26, commit `651bed7`).
  2. Safe preview без raw secrets. **Done.**
  3. CHALLENGE_REQUIRED — first-class статус на обоих путях импорта. **Done,
     задеплоено** (см. `PRODUCTION` ниже — подтверждено рестартом сервиса).
  4. `content-os` знает о `challenge_required` end-to-end через
     publish-readiness gate, Dashboard, import summary. **Done, задеплоено.**
  5. Реальный supplier-файл оператора проходит SAFE PREVIEW. **Done**
     (подтверждено реальным 4-аккаунтным batch update-session тестом
     2026-08-26 — cookies успешно импортированы для всех 4).
  6. **Session Recovery Pipeline**: детерминированная, bounded state
     machine между Session Verification и READY, безопасно авто-
     разрешающая рутинные состояния (cookie consent), никогда не трогающая
     security/policy-чувствительные (см.
     `docs/adr/0032-session-recovery-pipeline.md`). **Код реализован,
     протестирован (28 новых AutoSocial-тестов + 6 content-os-тестов, полный
     набор проходит), закоммичен, запушен и задеплоен** (AutoSocial
     `81d2eed`, content-os `79e8cbe`; оба сервиса перезапущены оператором
     2026-08-26 18:57 CEST, деплой подтверждён совпадением `git rev-parse
     HEAD` с работающим процессом). **Safety-свойства подтверждены живым
     E2E** (см. пункт 7) — fail-closed, no bypass, no infinite loop, batch
     isolation все сработали корректно на реальных аккаунтах.
  7. Controlled 4-account real recovery E2E. **Выполнен 2026-08-26 18:58
     CEST**, на реальных аккаунтах `bianca381662`, `brenda9875428`,
     `bruna118564`, `bruna731302` (точный batch из update-session-инцидента
     2026-08-26). Результат: **0 из 4 достигли READY.**
     `bianca381662` — `LOGIN_REQUIRED` (Instagram сам вернул
     `ERR_TOO_MANY_REDIRECTS` ещё до того, как появилась страница для
     классификации). `brenda9875428` и `bruna118564` — recovery реально
     кликнул по корректно найденной кнопке ("Decline optional cookies"), но
     после re-verify состояние осталось тем же (`COOKIE_CONSENT_REQUIRED`
     на том же URL) → корректно остановлено как `REDIRECT_LOOP` (защита от
     infinite loop сработала штатно). `bruna731302` — на странице не
     нашлось ни одной распознаваемой cookie-consent кнопки →
     `RECOVERY_EXHAUSTED`. Persona оставалась здоровой на всех 4
     (`stopped`, `found: true`); ни одна публикация, ни один
     password/2FA/recovery-settings не были затронуты; ни один аккаунт не
     заблокировал восстановление другого. **Safety доказана. Функциональная
     цель (реально довести cookie-consent аккаунт до READY) — НЕ доказана**
     на этом прогоне; вероятная причина — таймінг между click и re-verify
     или Instagram использует более чем один шаг для "Decline", не
     подтверждено, требует отдельного расследования.
  8. **Positive-evidence READY / fail-closed hardening** (см.
     `docs/adr/0034-positive-evidence-ready-fail-closed-verification.md`).
     Два отдельных controlled recovery-эксперимента 2026-08-27 нашли ДВА
     новых default-open дефекта, оба на реальных аккаунтах: `bruna118564`
     навигировал на настоящую `/accounts/suspended/` (Instagram enforcement)
     и был ложно признан READY; `brenda9875428` получил
     `net::ERR_TOO_MANY_REDIRECTS` до появления любой страницы и был
     недоказанно классифицирован как `LOGIN_REQUIRED`. **Исправлено,
     протестировано, задеплоено** (AutoSocial `439dbcd`, content-os
     `a95cb7b`) **и подтверждено живой повторной проверкой обоих реальных
     аккаунтов**: `bruna118564` → `ACCOUNT_SUSPENDED` (terminal, non-ready,
     never auto-recoverable), `brenda9875428` → `UNKNOWN` (fail-closed,
     non-ready). Это закрывает вопрос "может ли система ложно сообщить
     READY/LOGIN_REQUIRED без доказательства" — но НЕ решает пункт 7 выше
     (recovery-действие для `COOKIE_CONSENT_REQUIRED` всё ещё не доводит
     реальный аккаунт до READY); это два независимых вопроса.
  9. **Instagram Session Recovery V2** (см.
     `docs/adr/0035-instagram-session-recovery-v2.md`). Прямая попытка
     закрыть пункт 7. Forensic-аудит на реальных данных: cookie
     merge-vs-replace duplication risk архитектурно реален, но **отклонён**
     для 4 известных тестовых аккаунтов (все реально несут тег
     `autosocial-import`, Update Session уже использовал `clear:true`);
     Persona stop/relaunch подтверждённо стирает sessionStorage, но
     сохраняет cookies/localStorage (архитектурный факт, не предположение о
     Meta); ERR_TOO_MANY_REDIRECTS остаётся неподтверждённым на уровне
     серверной логики Meta — задокументирована только evidence-grounded
     гипотеза, не факт. **Реализовано**: bounded, evidence-driven
     post-click wait (ждёт реального отсоединения кликнутого элемента,
     бюджет = существующему settle-окну, никогда не слабее V1 fallback);
     loop-detection diagnostic обогащён (решение не ослаблено); bounded
     diagnostic capture реально увиденных button-текстов при "control not
     found" (не изобретая новых селекторов). **Задеплоено** (AutoSocial
     `dedd81f`, content-os `b1f3a70`). **Real E2E (2026-08-27, 5 из 6
     аккаунтов — `bruna118564` исключён как уже suspended)**: 0 unsafe
     actions, 0 cross-contamination, 0 false READY — safety полностью
     подтверждена. Но **ни один аккаунт естественно не попал в
     `COOKIE_CONSENT_REQUIRED`** в этом прогоне (`bruna731302` сам перешёл
     в `ACCOUNT_SUSPENDED` между проверками; остальные — честный
     `LOGIN_REQUIRED`/стабильный `UNKNOWN`) — **функциональная эффективность
     recovery V2 остаётся НЕ доказанной вживую** (полностью покрыта
     unit-тестами, не реальным Instagram). Аккаунт не форсировался в это
     состояние искусственно.
- **DoD для Account Infrastructure milestone НЕ выполнен.** Пункты 1–5
  закрыты. Пункт 6 (код) закрыт и задеплоен. Пункт 7 (реальный результат)
  показывает, что recovery action ещё не работает на практике. Пункт 8
  (classification-hardening) закрыт и production-подтверждён. Пункт 9
  (Recovery V2) закрыт инженерно и safety-подтверждён, но функциональная
  цель пункта 7 всё ещё не доказана — milestone остаётся IN PROGRESS, не
  COMPLETE.
- Следующий шаг — не новая инженерная итерация без нового evidence:
  дождаться, когда какой-либо аккаунт естественно попадёт в
  `COOKIE_CONSENT_REQUIRED` при обычной работе/будущей проверке, и
  использовать этот момент для реальной валидации Recovery V2. После
  исправления recovery action и повторного успешного E2E: перейти к
  "Next" ниже — не к Traffic Router, не к Offer.

## Roadmap

Статусы: COMPLETE / IN PROGRESS / PLANNED / BLOCKED.

1. **FOUNDATION** — COMPLETE. Три production-сервиса развёрнуты и
   синхронизированы с GitHub (`content-os`, `AutoSocial`,
   `persona-studio` fork), canonical restart/verification процедуры
   задокументированы.
2. **PROJECT MODEL** — COMPLETE. `Project`/`Account`/`Offer` (Active +
   Fallback, exactly-one-Active invariant, auditable switch) все реализованы
   и задеплоены в `content-os` (ADR 0026). Существующие production-проекты
   пережили миграцию без потери данных (все новые колонки — nullable/с
   default, старые строки читаются как есть).
3. **ACCOUNT INFRASTRUCTURE** — IN PROGRESS (= Current Milestone выше).
4. **SESSION READINESS** — IN PROGRESS. Fail-closed verification и
   CHALLENGE_REQUIRED полностью проведены по всем путям и задеплоены.
   Session Recovery Pipeline (ADR 0032) задеплоена; её safety-контур
   (fail-closed, no bypass, no infinite loop, batch isolation) подтверждён
   реальным 4-account E2E 2026-08-26, но сама recovery-функциональность
   (реально довести cookie-consent-аккаунт до READY) на этом прогоне не
   сработала (0/4) — см. Current Milestone для точных находок и следующих
   шагов. Зависимость: Account Infrastructure.
5. **PUBLISHING** — IN PROGRESS. TikTok и Instagram browser-publish
   существуют и частично подтверждены реальными тестами; не production-
   hardened на масштаб (единичные аккаунты, не batch/scale).
   Зависимость: Session Readiness.
6. **CONTENT PIPELINE** — COMPLETE for the autonomous route (content-os
   `e4ef10c`, 2026-08-28). `content-supply.service.ts` closes the real gap a
   dedicated gap-analysis found: nothing previously caused a Production
   Plan to autonomously request new content when its buffer ran low. It now
   reuses the existing Factory pipeline (`createFactoryJob`/
   `prepareFactoryContent`/`requestFactoryGeneration`) end to end through
   real generation, live-verified against the real production database.
   Model routing/availability and bounded generation retry/timeout were
   already real (`model-router.ts`, `orchestrator.ts`'s
   `OrchestrationEngine`) and are reused unchanged.
7. **QUALITY CONTROL** — COMPLETE, unified (content-os `e4ef10c`). The SAME
   `content-qc.service.ts#tryAdvanceThroughQC` gate now covers BOTH the
   manual Factory path and the autonomous Content Supply path — no
   publish-eligible path can bypass QC by virtue of its origin. Rule set is
   still intentionally small (5 rules) — extending it further is ordinary
   future work, not a re-architecture.
8. **PRODUCTION PLAN** — COMPLETE (for the AutoSocial route). `production_plans`
   + `advanceProductionPlans()` autonomously drive real Instagram/TikTok
   publishing through the canonical `publishing-router.service.ts`, gated by
   QC and live account qualification, with bounded retry and honest
   UNCONFIRMED handling. Live-verified in production with zero enabled
   plans (deliberately — enabling one starts real autonomous publishing).
9. **OFFER & LINK ROUTING** — PARTIAL, DEPLOYED (ADR 0026, 0027, 0033).
   `Account → Permanent Tracking Key → Project → Active/Fallback Offer →
   Destination` is real, deployed, and live-verified (a real HTTP redirect
   through the deployed router). The ADR 0033 §1 *extended* chain's
   Tracking Campaign / Tracking URL as separate addressable entities, and
   TikTok Destination Link detection, remain **PLANNED** — ADR 0033 itself
   defers both, so this is not a gap against current scope. Platform Link
   Capabilities (§7) exist as a real model with only `PROFILE_WEBSITE`
   populated from evidence; every other mechanism is honestly `UNKNOWN`.
10. **TRACKING / ATTRIBUTION** — COMPLETE for the internal-provider baseline
    (ADR 0028, 0029). Click identity, Offer-at-click-time immutability, and
    authenticated idempotent postback ingestion are real, deployed, and
    live-verified. The external Tracking Provider adapter (Keitaro or
    equivalent, ADR 0028) itself remains **not started** — the internal
    provider is a complete real baseline, not a stub, and no real external
    tracker is in use yet. content-os `21cfbae`.
11. **CONVERSIONS / POSTBACK** — COMPLETE. Idempotent, authenticated,
    fail-closed, deterministic last-click attribution with honest
    unattributed reasons. content-os `21cfbae`.
12. **ANALYTICS** (project-level Revenue/Cost/Profit/ROI, not just
    platform-native metrics) — COMPLETE for the scope current evidence
    supports. Known cost is AI-generation spend only; this is stated
    explicitly everywhere ROI is surfaced, not hidden. content-os `21cfbae`.
13. **DECISION ENGINE / OPTIMIZATION** — PARTIAL, DEPLOYED, LIVE-VERIFIED.
    Three conservative policies, cooldown/data-sufficiency-gated, fully
    audited. Offer switching is proposal-only by deliberate governance
    match to ADR 0033 §11 — this is not a gap, it is the ADR's own decision
    faithfully implemented. content-os `21cfbae`.
14. **AUTONOMOUS PRODUCTION LOOP** — COMPLETE for the loop itself, PARTIAL
    for autonomy of every lever (content-os `e4ef10c`). The full closed
    loop is real and live-verified: Strategy → autonomous content
    generation → QC → publish → traffic/economics → Decision Engine →
    account-priority/plan-pause feedback into the next cycle. Offer-switch
    execution and Production Plan resume remain intentionally
    operator-gated, not automated, regardless of future evidence — a
    deliberate governance boundary (ADR 0033 §11), not a missing feature.
15. **FULL AUTONOMOUS PROJECT FACTORY** — PARTIAL, DEPLOYED, LIVE-VERIFIED
    (content-os `e4ef10c`, 2026-08-28). Adds the missing upstream link
    (Project Strategy → derived Production Plan settings), a generation
    budget guardrail reusing the existing cost ledger, Account Fleet +
    qualified-capacity modeling, the first real consumer of the existing
    Hypothesis Learning Engine (a decayed, project-scoped provider
    preference as a soft AUTO-routing tie-break), a computed Project Loop
    State answering "is this Project running autonomously, and if not,
    why?", and cross-service resilience/restart/scale test coverage
    (20-project synthetic load, no evidenced regression). See "Roadmap V2"
    below for what's next now that this closes the original linear roadmap.
16. **FULL BUSINESS ECONOMICS** — PARTIAL, DEPLOYED, LIVE-VERIFIED
    (content-os `1bb1fe0`, 2026-08-28). Evolves the existing cost ledger
    (previously AI-generation-spend-only) into a canonical Cost Ledger
    spanning every real cost category, with explicit shared-cost
    allocation, bounded restart-safe recurring costs, scoped HARD/SOFT
    budgets, an honest FX boundary, full-ledger Project P&L, Unit
    Economics, Account economics, and Portfolio economics with a
    deterministic (never LLM-classified) economic-state model. Complete
    for the architecture; real cost-data adoption across Projects remains
    an operator task. A focused financial-security review found and fixed
    two real unbounded-text-field gaps, and separately flagged (without
    fixing, as out of scope) a pre-existing, codebase-wide Orchestrator
    capability project-scope characteristic that now also applies to
    financial data — see "Roadmap V2" below.
17. **MULTIMODAL MEDIA PRODUCTION ENGINE** — PARTIAL, DEPLOYED, LIVE-VERIFIED
    (content-os `d8e4c14`, 2026-08-28). Closes the largest remaining
    functional gap in the autonomous Factory: content intent could already
    be generated, but no real video production engine existed. Adds a
    canonical Media Production domain (`media_production_jobs`/`_steps`/
    `media_scenes`) as a durable coordinator over the existing Content/
    Assets/Executions/Economics/Content-QC services — never a second
    Project/Factory/Asset system. A restart-safe `MediaJobStatus` state
    machine (PLANNED→SCRIPTING→STORYBOARDING→ACQUIRING_ASSETS/
    GENERATING_ASSETS→GENERATING_AUDIO→GENERATING_SUBTITLES→COMPOSING→
    RENDERING→MEDIA_QC→READY, with REVIEW_REQUIRED/FAILED/EXHAUSTED/
    CANCELLED) is wired into the existing 15s runtime tick. Deterministic
    scene/storyboard planning from the real generated script (never
    free-form LLM output driving FFmpeg directly). A new `AUDIO_GENERATION`
    execution type + `OpenAITtsProvider` (first real voice/TTS provider in
    this codebase) joins the pre-existing (but previously never exercised
    end-to-end) `IMAGE_GENERATION`/`VIDEO_GENERATION` provider registry
    (OpenAI image, fal.ai video with real verified per-second pricing,
    Runway/Veo/local-http registered-but-unconfigured). A real multi-scene
    FFmpeg composition engine concatenates scene visuals, muxes one
    continuous real narration track, and burns proportionally-timed
    captions derived from the real measured audio duration. Real Technical
    Media QC (ffprobe + ffmpeg volumedetect) gates the existing Content QC
    — never bypassed. Two recipes work end to end with real ffmpeg
    rendering (SIMPLE_SHORT, AI_VIDEO); STOCK_SHORT's architecture is
    complete pending a `PEXELS_API_KEY` this deployment does not have;
    UGC_ACTOR/LONG_TO_SHORT are honestly reserved
    (`UNSUPPORTED_CAPABILITY`), not fabricated. Budget guardrail + the
    canonical Cost Ledger gate every paid generation call. Content Supply/
    Strategy now autonomously drive real Media Production Jobs for a
    video-enabled Strategy instead of the old single-shot raw
    `VIDEO_GENERATION` path. Dashboard and Orchestrator (`media.*`
    capabilities) expose real job/scene/blocker/provider-health state. The
    pre-existing Orchestrator capability project-scope hardening gap
    (Roadmap V2 item 10) was fixed centrally in this milestone, before
    exposing the new mutating media capabilities. PARTIAL because a full
    real-money live E2E through the deployed production OpenAI account hit
    a genuine external billing exhaustion (verified via OpenAI's own API
    error, correctly detected/classified/retried/reported by the system) —
    an operator/billing fact, not a code defect; the full pipeline is
    otherwise proven end-to-end with real ffmpeg rendering via the
    automated test suite (32 new tests, 982/982 full suite passing). See
    "Roadmap V2" below.
18. **MEDIA FACTORY V1 COMPLETION** — PARTIAL, DEPLOYED, LIVE-VERIFIED
    (content-os `219f6cc`, 2026-08-28). Closes almost every gap item 17 left
    open. All FIVE MediaRecipe values now have a real pipeline: UGC_ACTOR
    (new — an AI-generated avatar portrait + real TTS narration feed a real
    fal.ai lip-sync request via a second real fal.ai provider instance,
    `FalLipsyncProvider`/`fal-ai/sync-lipsync/v3/image-to-video`, endpoint/
    pricing verified live) and LONG_TO_SHORT (new — a bounded, isolated
    Python Media Analysis Worker, `media-worker/`, real faster-whisper
    word-level transcription + real PySceneDetect scene detection, deployed
    as `content-os-media-worker.service` on `127.0.0.1:8765` only) both work
    end to end with real ffmpeg rendering. STOCK_SHORT is now fully complete
    (deterministic, evidence-based candidate ranking by orientation/
    resolution/duration-fit/duplicate-avoidance — still `PEXELS_API_KEY`-
    gated in this deployment, honestly `EXTERNAL_PROVIDER_CONFIGURATION_REQUIRED`).
    First-class background music (`MusicPolicy`: `NONE`/`LOCAL_APPROVED` real,
    `LICENSED_STOCK`/`GENERATED` honestly reserved) with real FFmpeg ducking/
    normalization/fades. Word-level captions now real (the same Media
    Analysis Worker transcribes the real rendered narration; the previous
    proportional-by-word-count method remains the automatic, honest fallback
    when the worker is unavailable). GENERAL smart reframing (real FFmpeg
    blurred-background layout, automatically selected for a landscape source
    instead of the old crop-only behavior — TRACK/face-tracking remains a
    real, documented gap, not fabricated). A new bounded Production Quality
    layer (real ffmpeg `blackdetect`/`freezedetect`, folded into the
    existing Technical QC gate, never a second QC system) catches a
    corrupted/degenerate render. The item-17 script-provider fragility that
    caused the previous milestone's live E2E failure is fixed: script
    generation now routes through the real capability-based model router
    with real same-job provider-failover on a genuine runtime failure —
    **live-verified in production**: a real OpenAI billing exhaustion was
    correctly failed over to a second real configured LLM provider,
    producing a real usable script, proving the fix works end to end (image
    generation itself still has only one real configured provider, so a
    SIMPLE_SHORT job blocked purely on OpenAI still honestly exhausts if
    OpenAI itself is down — a real, separate, and out-of-scope-for-this-fix
    limitation). Also fixed: two real bugs found by this milestone's own
    resource-safety/routing review (a capability-mismatch rejection wrongly
    counted as "everything unconfigured", and a missing `requests` transitive
    dependency that broke a fresh Python worker venv on its first real
    model load) plus one real Dashboard fix (a bare `/ai-chat` 404 now
    redirects to the real `/apps/ai-chat` route) and a Dashboard
    productization pass (consolidated Attention Required blockers with
    human-readable explanations, contextual empty states, bounded error
    boundaries around Portfolio Economics/Provider Health). A new permanent
    Dashboard route smoke test (`npm run test:smoke`, real headless browser
    against a live instance, reads its route list directly from the real
    sidebar config) passes 18/18 against the live deployment. PARTIAL
    because TRACK-mode subject-aware reframing, LICENSED_STOCK/GENERATED
    music, and a full real-money paid E2E for every recipe remain gated on
    external evidence/configuration this codebase cannot manufacture — see
    "Roadmap V2" below.

Эта последовательность подтверждена аудитом кода 2026-08-26 и совпадает по
сути с исходной гипотезой задачи; единственное существенное уточнение —
явное выделение шага "Project Model" перед "Account Infrastructure" как
отдельного, ещё не закрытого шага, а не предположения.

## Roadmap V2 — Next Frontier

Статусы: COMPLETE / PARTIAL / PLANNED / DEFERRED_BY_GOVERNANCE (a deliberate
human-approval boundary, not missing engineering) / BLOCKED_BY_EXTERNAL_EVIDENCE
(gated on real-world evidence — an account reaching a state, a platform
capability becoming available — that this codebase's own work cannot
manufacture). See `docs/project-state.yaml`'s `roadmap_v2` block for the
machine-readable form kept in sync with this section.

1. **Factory Autonomy** — PARTIAL. The autonomous loop itself is real
   (item 14 above). `EXECUTE_OFFER_SWITCH` and automatic Production Plan
   resume are **DEFERRED_BY_GOVERNANCE** (ADR 0033 §11) — implementing
   either would be overriding a deliberate safety boundary, not closing a
   gap. Recipe/theme-level production weighting is
   **BLOCKED_BY_EXTERNAL_EVIDENCE** — it would require creative-level
   attribution the current tracking mechanism cannot prove (see Attribution
   Granularity below).
2. **Fleet Scaling** — PARTIAL. Fleet visibility and the qualified-capacity
   model are COMPLETE (content-os `e4ef10c`). Real-account onboarding at
   scale is **BLOCKED_BY_EXTERNAL_EVIDENCE** — gated on the still-open
   Account Infrastructure / Session Recovery investigation (see "Open
   Investigation" above); more accounts are only useful once session-
   readiness recovery is actually proven, not just detected.
3. **Provider Expansion** — PARTIAL (content-os `219f6cc`, 2026-08-28). The
   Multimodal Media Production Engine milestone added the first real
   `AUDIO_GENERATION` provider (`OpenAITtsProvider`) and, in doing so,
   discovered the pre-existing `IMAGE_GENERATION`/`VIDEO_GENERATION`
   provider registry (OpenAI image, fal.ai video with real verified
   pricing, Runway/Veo/local-http) had never actually been exercised
   end-to-end before. Media Factory V1 Completion added a second real
   fal.ai `VIDEO_GENERATION` provider instance (`FalLipsyncProvider`,
   `fal-ai/sync-lipsync/v3/image-to-video`, real verified pricing) and a
   real local-compute Media Analysis Worker (faster-whisper transcription +
   PySceneDetect scene detection, isolated Python service) — the first
   non-LLM/non-generation local-compute provider boundary in this codebase.
   Additional providers beyond this (a stock-footage key, ElevenLabs/Kokoro
   TTS, a second image-generation provider for real failover, more video
   models) remain PLANNED — ordinary future work, no evidenced urgency yet.
4. **Attribution Granularity** — BLOCKED_BY_EXTERNAL_EVIDENCE. Creative/
   publication-level attribution requires a real platform link mechanism
   beyond `PROFILE_WEBSITE` (e.g. TikTok Destination Link). No real linked
   account currently has a non-`PROFILE_WEBSITE` mechanism `AVAILABLE` —
   a platform/account-inventory fact, not something more of our own code
   can fix. ADR 0029's Account-level baseline remains the honest ceiling
   until that changes.
5. **Economics Coverage** — PARTIAL, DEPLOYED, LIVE-VERIFIED (content-os
   `1bb1fe0`, 2026-08-28). COMPLETE for the architecture: a canonical Cost
   Ledger spans every category (AI generation, account, proxy,
   infrastructure, ad spend, external services, manual entries), with
   explicit allocation for shared costs (unallocated remainder never
   force-attributed), bounded restart-safe recurring costs, scoped
   HARD/SOFT budgets, an honest FX boundary (manual snapshots only — no
   live feed), full-ledger Project P&L, Unit Economics, Account economics,
   and Portfolio economics with a deterministic economic-state model
   (never LLM-classified). PARTIAL because real operator-entered cost data
   is still sparse across Projects — an adoption gap, not an architecture
   gap. See "Full Business Economics" below.
6. **External Tracking Providers** — PLANNED. ADR 0028's Tracking Provider
   Adapter (Keitaro or equivalent) behind the existing internal-provider
   boundary — the internal provider itself is complete and real, not a
   stub; the external adapter is simply not built since no real external
   tracker is in use yet.
7. **Operational Hardening** — PARTIAL. Restart/resume safety and
   multi-project fault isolation are now covered by real cross-service
   tests. A 20-project/60-account synthetic scale run completed in ~1.2s
   with no evidenced regression, but query-count instrumentation was
   explicitly out of scope (would require invasive production changes) —
   real production-scale evidence beyond this synthetic test is PLANNED.
8. **Multi-Project Scale** — PARTIAL. Synthetic scale test passed (see
   Operational Hardening); real production currently runs far fewer
   concurrent Projects than the synthetic load tested, so real-world
   validation at higher scale remains PLANNED until that evidence exists.
9. **Advanced Optimization** — PARTIAL. Three conservative, cooldown-gated
   Decision Engine policies exist. Additional policies are PLANNED only if
   real evidence shows a need — do not add policies speculatively.
   Autonomous execution of financial decisions (Offer switch) remains
   DEFERRED_BY_GOVERNANCE (see Factory Autonomy above).
10. **Orchestrator Capability Project-Scope Hardening** — COMPLETE
    (content-os `1ce0a11`, 2026-08-28). Found during the Full Business
    Economics milestone's financial-security review, deliberately deferred
    there, and closed centrally in the Multimodal Media Production Engine
    milestone before exposing its new mutating `media.*` capabilities (as
    that milestone's own spec required). `invokeCapability()` now
    cross-verifies a caller's session-bound `context.projectId` against any
    explicit `projectId` argument the call supplies — a session scoped to
    Project A can no longer have a tool call quietly operate on Project B
    by supplying a different `projectId` argument. Fixed ONCE in the shared
    registry, not per-domain; regression-tested against the existing
    capability suite (zero regressions across 982 tests) plus 4 new
    dedicated tests proving the mismatch is rejected, a match is allowed,
    an omitted `projectId` still defaults correctly, and an unscoped
    session's pre-existing "requires a project" rule is unaffected.
11. **Media Recipe Expansion** — PARTIAL (content-os `219f6cc`, 2026-08-28
    Media Factory V1 Completion — most of this item is now closed).
    `UGC_ACTOR` and `LONG_TO_SHORT` are now REAL, working recipes (see
    Roadmap item 18) — no longer architecturally reserved. `STOCK_SHORT`'s
    architecture is now fully complete (deterministic candidate ranking,
    background-music support) but still unconfigured (`PEXELS_API_KEY` not
    present in this deployment) — `EXTERNAL_PROVIDER_CONFIGURATION_REQUIRED`,
    honestly, not faked. Remaining real gaps: TRACK-mode subject/face-aware
    reframing (GENERAL blurred-background mode is real and is the always-
    available fallback; OpenShorts' MIT-licensed face-tracking algorithms
    remain a real ADAPT candidate, not yet ported — a bounded future
    addition, not a missing architecture), and `LICENSED_STOCK`/`GENERATED`
    background music (typed, honestly reserved, no evidenced provider
    configured). PLANNED, gated on real operator demand, not built
    speculatively.
12. **Real Paid Media-Provider Live E2E** — PARTIAL (content-os `219f6cc`,
    2026-08-28 — upgraded from BLOCKED_BY_EXTERNAL_EVIDENCE). The item-17
    OpenAI billing exhaustion recurred in a fresh live production attempt,
    but this time the milestone-18 script-provider-failover fix was also
    live: the SCRIPT stage's real runtime failure on OpenAI was correctly
    detected and failed over to a second real configured LLM provider on
    the SAME job's bounded retry, producing a real, usable, well-formed
    script — proving the fix genuinely works against real production
    infrastructure, not just in tests. The job still ultimately reached
    `EXHAUSTED`, because SIMPLE_SHORT's IMAGE_GENERATION stage has only one
    real configured provider (OpenAI) and no failover was built for that
    stage this pass — a real, separate, and explicitly out-of-scope-for-
    this-fix limitation, not a regression. Re-running a fully successful
    paid E2E is still gated on the operator adding real OpenAI credits (or
    configuring a second real image-generation provider) — external account
    state this codebase cannot manufacture. The full pipeline for all five
    recipes is otherwise completely proven with real ffmpeg rendering via
    the automated test suite.

## Next

Ровно следующий шаг после Current Milestone (не второй roadmap):

Production deploy подтверждён, safety-контур Session Recovery Pipeline
подтверждён реальным E2E 2026-08-26. Осталось закрыть саму recovery-
функциональность:

1. Расследовать, почему клик по "Decline optional cookies" на реальном
   Instagram cookie-consent экране не меняет состояние при re-verify
   (`brenda9875428`, `bruna118564` — оба дали `REDIRECT_LOOP`). Кандидаты:
   таймінг между click и re-verify (`skipNavigation:true` может читать URL
   до завершения client-side навигации), либо у Instagram больше одного
   шага для "Decline" в этом конкретном flow. Не гадать — сначала
   диагностика (например: скриншот/DOM сразу после клика) до следующей
   попытки изменения кода.
2. Расследовать, почему на `bruna731302` не нашлось ни одной
   распознаваемой cookie-consent кнопки (возможно другой A/B-вариант
   разметки Instagram).
3. `bianca381662` — отдельный случай: `ERR_TOO_MANY_REDIRECTS` до того, как
   появилась любая страница для классификации. Может быть session-специфичной
   проблемой (проверить прокси/сеть этого конкретного Persona-профиля),
   не обязательно багом recovery pipeline.
4. После исправления — повторить controlled 4-account E2E на тех же
   аккаунтах и подтвердить хотя бы часть из них READY, прежде чем считать
   Account Infrastructure milestone завершённым.
5. Только когда аккаунты реально READY — переходить к реальному Publish, с
   отдельным явным подтверждением оператора на каждое реальное действие.

## Do Not Start Yet

Спроектировано, но зависит от незавершённых milestones — не начинать без
отдельного явного поручения:

**Реализовано в рамках milestone "Project → Content → Publishing → Traffic
Foundation" (content-os `06bbe08`, AutoSocial `2a6e399`) — больше не в этом
списке:** Traffic Router (публичный `/a/[key]`, live-verified реальным HTTP-
редиректом), Offer/Active Offer/Fallback Offer как рабочая сущность,
Production Plan, machine-readable QC gate, Platform Link Capabilities как
модель (только `PROFILE_WEBSITE` имеет реальное определение).

**Реализовано в рамках milestone "Traffic Intelligence → Attribution →
Conversions → Economics → Analytics → Decision Engine → Autonomous
Optimization" (content-os `21cfbae`) — больше не в этом списке:** click-level
attribution, authenticated idempotent conversion/postback ingestion,
Revenue/Cost/Profit/ROI economics per project+window, platform/account/offer
breakdowns, a conservative audited Decision Engine with real feedback into
the next production cycle (account priority weighting, auto-pause on
sustained zero-conversion traffic).

- Автоматическое (`EXECUTE_OFFER_SWITCH`) переключение Active Offer →
  Fallback Offer на основании ROI — Decision Engine теперь реально
  вычисляет предложение (`PROPOSE_OFFER_SWITCH`) и пишет его в audit trail,
  но **никогда не исполняет его автоматически** — это осознанное соответствие
  ADR 0033 §11 (autonomous financial decisions остаются вне scope), а не
  недоделанная функция.
- Автоматический RESUME приостановленного Production Plan — `PAUSE` теперь
  реально автоматический (sustained zero-conversion traffic), `RESUME`
  остаётся исключительно operator-only, независимо от того, насколько
  позитивны новые данные.
- Internal Tracker / Tracking Provider (Keitaro или эквивалент) как
  provider позади адаптера — внутренний provider (click→conversion→revenue,
  полностью реальный, не заглушка) теперь готов; внешний provider-адаптер
  (ADR 0028) для реального стороннего трекера не начат — на хосте нет ни
  одного подключённого внешнего трекера.
- Tracking Campaign / Tracking URL как отдельные адресуемые сущности между
  Offer и Platform (ADR 0033 §1, более гранулярная версия схемы) — не
  начато, ADR 0033 сам явно откладывает это; прямая цепочка
  Account→Click→Conversion уже покрывает текущие потребности attribution.
- Creative/publication-level attribution — ADR 0029 baseline (Account-level)
  остаётся в силе; ни один реальный link-механизм пока не доказывает
  привязку клика к конкретной публикации.
- Multi-currency normalization/FX conversion — каждая валюта репортится и
  сравнивается независимо; сравнение ROI между валютами (например, для
  Offer proposal policy) пропускается как insufficient evidence, а не
  оценивается приблизительно.
- Реализация Platform Link Capabilities detection ЗА ПРЕДЕЛАМИ
  `PROFILE_WEBSITE` (включая TikTok Destination Link availability check) —
  не начато; `DESTINATION_LINK`/`VIDEO_LINK`/`COMMENT_ANCHOR`/
  `BUSINESS_PAGE` остаются честно `UNKNOWN`.
- Автоматическое редактирование Profile Website — не реализуется (ADR
  0033 §9).
- Полный cost ledger — known cost = только AI generation spend
  (`cost_events`, без изменений). Account/proxy/infrastructure/ad-spend
  costs нигде не отслеживаются — каждая Economics/ROI-поверхность заявляет
  об этом явно.
**Реализовано в рамках milestone "Full Autonomous Project Factory"
(content-os `e4ef10c`) — больше не в этом списке:** Project Strategy как
структурированный вход для Production Planning, автономная content-supply
цепочка (Strategy → generation → QC → READY_TO_PUBLISH без ручного создания
контента), unified QC gate across Factory/autonomous paths, generation
budget guardrail, Account Fleet + qualified-capacity model, первый реальный
consumer существующего Learning Engine (decayed provider preference),
computed Project Loop State, cross-service resilience/restart/scale test
coverage.

- Масштабирование аккаунтов (batch onboarding N аккаунтов) — capacity
  MODEL теперь готова (`fleet.service.ts`), но реальное онбординг N
  аккаунтов по-прежнему зависит от Account Infrastructure being fully
  closed (см. "Open investigation" ниже) — BLOCKED_BY_EXTERNAL_EVIDENCE,
  не наш код.
- Recipe/theme/content-level production weighting — требует
  creative-level attribution, которую текущий tracking-механизм не может
  доказать (ADR 0029) — BLOCKED_BY_EXTERNAL_EVIDENCE, не начато намеренно.
- `EXECUTE_OFFER_SWITCH` (автоматическое исполнение) и автоматический
  RESUME Production Plan остаются DEFERRED_BY_GOVERNANCE (ADR 0033 §11) —
  подтверждено повторно этим milestone, реализация не начинается без
  отдельного ADR, меняющего это решение.
- Слияние/перенос Core-контура (`ubt_os/`) в production — отдельное
  owner-решение, не подразумевается этим checkpoint.
- Любой обход Instagram/TikTok security или anti-automation механизмов —
  запрещено архитектурно, не только "пока не начато" (ADR 0030).

## Traffic & Offer Architecture

См. ADR 0026, ADR 0027, **ADR 0033** (расширенная capability-based
архитектура — canonical для этого раздела). Целевая схема:

```
Project A
├ Offer A
├ TikTok × N     — постоянная tracking-ссылка на аккаунт
├ Instagram × N  — постоянная tracking-ссылка на аккаунт
├ YouTube × N    — постоянная tracking-ссылка на аккаунт
└ Content / Creatives

Project B — независимый Offer, независимая Tracking Campaign,
            независимый account pool
```

Полная цепочка (ADR 0033 §1):

```
PROJECT → OFFER → TRACKING CAMPAIGN → TRACKING URL → PLATFORM → ACCOUNT
  → CREATIVE/PUBLICATION → CLICK → CONVERSION → REVENUE
```

Traffic Router меняет destination централизованно на уровне Project при
смене Active Offer — ссылки в профилях не меняются, где технически
возможно резолвить через tracker. Где платформа требует изменить именно
profile URL, система в перспективе обнаруживает это и планирует
обновление (ADR 0033 §5, §9) — не реализовано сейчас.

Не все аккаунты одинаково поддерживают размещение ссылки — см.
**Platform Link Capabilities** (`PROFILE_WEBSITE`, `DESTINATION_LINK`,
`VIDEO_LINK`, `COMMENT_ANCHOR`, `BUSINESS_PAGE`, `UNKNOWN/UNAVAILABLE`,
ADR 0033 §7) и **TikTok Destination Links** как capability-gated, не
гарантированную возможность (ADR 0033 §8). Capability detection —
fail-closed: недоказанная доступность не означает попытку использования.

## Tracking Architecture

См. ADR 0028, ADR 0029, **ADR 0033**. Baseline для bio-трафика:

```mermaid
flowchart LR
  P["Проект"]:::primary
  A["Платформа<br/>Аккаунт"]:::process
  L["Tracking Link"]:::process
  C["Клик"]:::process
  V["Конверсия"]:::process
  R["Выручка<br/>ROI при наличии данных"]:::evidence
  P --> A --> L --> C --> V --> R
  classDef primary fill:#4338CA,stroke:#312E81,color:#FFFFFF,stroke-width:2px;
  classDef process fill:#E0E7FF,stroke:#6366F1,color:#1E1B4B;
  classDef evidence fill:#CCFBF1,stroke:#0D9488,color:#134E4A;
  classDef caution fill:#FFF7ED,stroke:#EA580C,color:#7C2D12;
```

<details>
<summary>Текстовая схема attribution baseline</summary>

```
Project → Platform → Account → Tracking Link → Click → Conversion → Revenue → ROI
```

</details>

Отдельно, всегда где доступно от платформы:

```
Creative → Publication → Views → Likes → Comments → Shares → other metrics
```

Creative-level conversion attribution — только там, где технически
обоснованно, никогда не обещается по умолчанию (ADR 0029). TikTok
Destination Links — конкретный пример механизма, где creative-level
attribution технически возможна (ADR 0033 §10); финальный mapping в
Keitaro (sub-ID или эквивалент) требует отдельного исследования перед
фиксацией дизайна на этапе реализации.

Tracker (Keitaro или эквивалент) остаётся optional adapter позади
Tracking Provider Adapter, никогда не core domain model (ADR 0028, ADR
0033 §6):

```
UBT-OS → Tracking Provider Adapter → Keitaro (или другой провайдер)
```

Дальний horizon поверх этого слоя — Analytics/Optimization Loop
(WINNERS/LOSERS, ADR 0033 §11): **частично реализовано** (content-os
`21cfbae`, 2026-08-28) — `decision-engine.service.ts` реально выявляет
WINNERS/LOSERS по конверсии (`ACCOUNT_PERFORMANCE_V1`) и по устойчивому
нулевому conversion rate (`PRODUCTION_PACING_V1`), с data-sufficiency gate и
cooldown против flapping. Offer-переключение остаётся `PROPOSE`-only
(`OFFER_PROPOSAL_V1`) — автономное исполнение финансового решения
по-прежнему не реализуется, именно как зарезервировано этим ADR.

## Repository Map

| Компонент | Локально | GitHub | Upstream |
|---|---|---|---|
| UBT-OS | `/opt/ubt-os` | `SPRO100/ubt-os` | — |
| CONTENT-OS | `/opt/content-os` | `SPRO100/content-os` | — |
| AutoSocial | `/opt/autosocial` | `SPRO100/AutoSocial` | `Katzca/AutoSocial` (read-only, никогда не push) |
| Persona Studio | `/opt/persona-studio` | `SPRO100/persona-studio` | `TechQaiser/persona-studio` (read-only, push только с отдельным разрешением) |

Подробности синхронизации и проверенные коммиты — см.
`docs/github-checkpoint-2026-08-26-content-autosocial-persona.md`.

## Production / Deployment Notes

- `content-os.service` — CONTENT-OS Dashboard, порт 7652.
- `autosocial-dashboard.service` — AutoSocial, порт 3000, bind 127.0.0.1.
- `persona-api.service` — Persona Studio engine API, порт 8787, bind
  127.0.0.1.
- Канонический рестарт — только через `systemctl`; агент без `sudo` должен
  остановиться и сообщить точную команду оператору, не использовать
  unmanaged `npm start`/`python -m` запуск в обход systemd.
- Git push — через SSH identity, зарегистрированную под алиасом
  `github-spro100` (см. `~/.ssh/config`), никогда напрямую в upstream-
  репозитории.

## Architecture Decisions

Новые решения этого checkpoint (2026-08-26) — полный текст в `docs/adr/`:

- [ADR 0026](docs/adr/0026-project-model-production-stack.md) — Project ≠
  Offer, Project → Active Offer.
- [ADR 0027](docs/adr/0027-permanent-tracking-links-traffic-router.md) —
  постоянные tracking-ссылки аккаунтов, Traffic Router, Active/Fallback
  Offer slots.
- [ADR 0028](docs/adr/0028-tracking-provider-abstraction.md) — Internal
  Tracker baseline, Keitaro — optional provider.
- [ADR 0029](docs/adr/0029-attribution-granularity-baseline.md) — Account-
  level attribution baseline для bio-трафика; Creative-level только где
  технически обоснованно.
- [ADR 0030](docs/adr/0030-security-challenge-states-fail-closed.md) —
  security/challenge состояния (напр. Instagram `scraping_warning`)
  никогда не READY, fail closed, no auto-retry.
- [ADR 0031](docs/adr/0031-foundry-exclusion.md) — Foundry не входит в
  UBT-OS.
- [ADR 0032](docs/adr/0032-session-recovery-pipeline.md) — детерминированная
  bounded Session Recovery Pipeline: закрытый набор states, единственное
  безопасное авто-recoverable состояние (cookie consent), inert-by-default
  policy hook для privacy/subscription choice, двойная защита от infinite
  loop.
- [ADR 0033](docs/adr/0033-offer-link-routing-architecture.md) — Offer &
  Link Routing (2026-08-27): расширяет ADR 0026–0029 полной цепочкой
  Project→Offer→Tracking Campaign→Tracking URL→Platform→Account→
  Creative/Publication→Click→Conversion→Revenue; вводит capability-based
  Platform Link model и TikTok Destination Links как gated capability, не
  гарантированную функцию; фиксирует Analytics/Optimization Loop и
  Dashboard-иерархию как дальний horizon, без реализации.
- [ADR 0034](docs/adr/0034-positive-evidence-ready-fail-closed-verification.md)
  — Positive-evidence READY, fail-closed UNKNOWN/ACCOUNT_SUSPENDED
  (2026-08-27): два реальных инцидента (`bruna118564` false-positive READY
  на `/accounts/suspended/`, `brenda9875428` недоказанный `LOGIN_REQUIRED`
  на `ERR_TOO_MANY_REDIRECTS`) исправлены в корне — READY теперь требует
  позитивного доказательства (nav-shell OR подтверждённая identity), новые
  terminal-состояния `ACCOUNT_SUSPENDED`/`UNKNOWN`, defense-in-depth в
  publish-readiness gate. Deployed, production-подтверждено повторной
  живой проверкой обоих реальных аккаунтов.
- [ADR 0035](docs/adr/0035-instagram-session-recovery-v2.md) — Instagram
  Session Recovery V2 (2026-08-27): bounded, evidence-driven post-click
  transition wait (ждёт реального отсоединения кликнутого элемента вместо
  слепого фиксированного sleep, никогда не слабее V1 fallback); bounded
  diagnostic capture реально увиденных button-текстов при "control not
  found"; loop-detection diagnostic обогащён без ослабления решения.
  Forensic-аудит отклонил cookie merge-duplication как причину для 4
  известных аккаунтов (реальные данные: все tagged `autosocial-import`) и
  задокументировал Persona sessionStorage-не-переживает-restart как
  подтверждённый факт, не предположение о Meta. Deployed (AutoSocial
  `dedd81f`, content-os `b1f3a70`). Real E2E: SAFETY VALIDATED; FUNCTIONAL
  RECOVERY NOT YET PROVEN (ни один аккаунт естественно не попал в
  COOKIE_CONSENT_REQUIRED в этом прогоне).

Существующие 25 ADR Core-контура (`docs/adr/0001`–`0025`) остаются в силе
для контура `ubt_os/` и не отменяются этим checkpoint.

## Agent Operating Rules

Перед крупной задачей агент (Claude/Codex) должен:

1. Прочитать этот README.
2. Определить CURRENT MILESTONE и убедиться, относится ли задача к нему.
3. Не начинать NEXT или future milestone без явного указания оператора.
4. После существенного завершённого checkpoint — обновить статус в
   Roadmap/Current Milestone (не оставлять README устаревшим).
5. Не объявлять milestone COMPLETE без выполненного Definition of Done.
6. Не менять архитектурные решения молча — новое решение = новый ADR.
7. Если реальный код расходится с README — остановиться и явно сообщить о
   drift, а не тихо подогнать документацию под код или наоборот.
8. Не смешивать UBT-OS с Foundry или другими посторонними проектами
   (ADR 0031).
9. Не коммитить секреты (credentials, cookies, tokens, session data,
   supplier files) ни в один из четырёх репозиториев.
10. Различать Production Stack и Core track (см. "System Overview") —
    работа над одним не означает автоматический прогресс другого.

Этот README помогает агенту работать, но не заменяет отдельные ADR и
детальные docs — низкоуровневые детали живут в `docs/`, отсюда — только
ссылки.

## Status Legend

- **IMPLEMENTED** — код существует и делает то, что заявлено.
- **TESTED** — покрыто автоматическими тестами, которые реально проходят.
- **DEPLOYED** — работает как реальный production-сервис (systemd active,
  реальный трафик/данные).
- **PARTIAL** — часть функциональности реализована, часть — нет; конкретика
  указана рядом.
- **PLANNED** — архитектурно решено, код не написан или не подключён.
- **BLOCKED** — реализация начата, но не может быть завершена без внешнего
  условия (доступ, решение оператора, инфраструктура).
- **COMPLETE / IN PROGRESS** — используется для статусов milestone в
  Roadmap, это статус ЦЕЛИком блока, а не отдельного файла.
