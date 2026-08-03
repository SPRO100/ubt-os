# Техническое задание для Codex

## UBT‑OS 3.0 — Autonomous Profit Operating System

**Версия документа:** 3.0  
**Дата:** 25 июля 2026  
**Заказчик и владелец продукта:** Сергей  
**Репозиторий:** `SPRO100/ubt-os`  
**Базовая ветка:** `main`  
**Проверенный HEAD:** `3cd918a4ab6acdb9d7776a0f37328d77e001dfe4`  
**Статус:** утверждённое мастер‑ТЗ на поэтапную эволюцию существующего проекта  
**Важно:** этот документ не разрешает одномоментно переписать весь проект. Реализация выполняется по фазам и контрольным точкам.

---

# 1. Назначение продукта

UBT‑OS должна стать автономной операционной системой, которая помогает создавать, запускать, сопровождать и оптимизировать прибыльные цифровые проекты в любых нишах.

Система не должна быть привязана:

- к Whop;
- к Keitaro;
- к одной партнёрской сети;
- к одной модели монетизации;
- к одной социальной платформе;
- к одному GEO;
- к одной вертикали;
- к одному способу генерации контента.

Первоначально UBT‑OS используется Сергеем как приватный инструмент. После проверки на собственных проектах архитектура должна позволить:

- добавить сотрудников;
- открыть регистрацию;
- ввести тарифы и лимиты;
- сдавать систему в аренду по подписке;
- изолировать данные и секреты разных пользователей.

## 1.1. Основная ценность

Пользователь работает преимущественно с одним главным оркестратором:

1. Приносит идею или направление.
2. Обсуждает её с оркестратором.
3. Утверждает правила, бюджет, риски и границы автономности.
4. Оркестратор исследует нишу и управляет специализированными агентами.
5. Система производит и публикует контент, собирает результаты и расходы.
6. Оркестратор принимает разрешённые решения самостоятельно.
7. Пользователь получает alerts, ежедневные и еженедельные отчёты.

## 1.2. Главный продуктовый принцип

Количество агентов, публикаций и просмотров не является конечным результатом.

Конечный результат UBT‑OS:

> Создавать измеримые проекты, которые генерируют целевые обращения, конверсии или выплаты с контролируемыми затратами и понятной экономикой.

---

# 2. Обязательные согласованные решения

Следующие решения считаются зафиксированными и не должны меняться Codex без отдельного согласования с владельцем.

## 2.1. Универсальность

- Система поддерживает разные источники и направления.
- Источник подключается на уровне кампании, а не является глобальной зависимостью продукта.
- Внутри проекта могут существовать разные кампании и источники.
- Один проект может публиковаться на нескольких площадках.
- Язык и GEO оформляются отдельным Market/подпроектом.
- Архитектура поддерживает все форматы и площадки через адаптеры, но интеграции вводятся поэтапно.

## 2.2. Проекты

- Project — отдельный бренд, человек, бизнес или самостоятельное направление.
- Похожие проекты могут наследовать общие знания и успешные паттерны.
- Приватные данные, экономика, секреты и идентичность проектов не смешиваются.
- Закрытые проекты сохраняют базу знаний и результаты.
- Перед закрытием невыгодного проекта оркестратор должен предложить изменение подхода.

## 2.3. Автономность

- Пользователь работает с главным оркестратором, а не с каждым агентом отдельно.
- Оркестратор выполняет согласованный план самостоятельно.
- Всё, что не покрыто политикой проекта, требует согласования.
- Оркестратор имеет право автоматически поставить процесс на паузу при критическом риске и отправить alert.
- Отдельное утверждение каждого креатива по умолчанию не требуется.
- Утверждаются политика проекта, monetization link/offer и границы действий.
- Для каждого проекта задаётся собственный уровень автономности.

## 2.4. База знаний

- Оркестратор постоянно собирает и обновляет знания.
- Ночной learning run запускается по умолчанию в `03:00 Europe/Moscow`.
- Продолжительность одного общего ночного окна: не более 60 минут.
- Фактическая длительность и денежный лимит конфигурируются.
- Новые проекты используют существующую базу и углубляют её.
- Неудачные гипотезы также сохраняются.
- Источники и provenance хранятся внутри системы, даже если не показываются пользователю по умолчанию.
- Оркестратор обязан сообщать о неуверенности человеческим языком.

## 2.5. Контент и аккаунты

- В одном проекте разрешён микс брендовых аккаунтов и разных персон/подач.
- Один мастер‑креатив может порождать версии для платформ и редакции для аккаунтов.
- Уникализация должна быть содержательной, а не технической маскировкой копии.
- Количество аккаунтов заранее не ограничивается бизнес‑логикой.
- Реальные ограничения задаются тарифом, бюджетом, инфраструктурой, правилами площадок и account health.
- Автоматическое создание/покупка аккаунтов и обход модерации не входят в данное ТЗ.

## 2.6. Атрибуция

- Keitaro не является обязательной зависимостью.
- Создаётся собственное ядро `UBT Attribution Core`.
- Keitaro, RedTrack и другие трекеры могут подключаться как опциональные адаптеры.
- Базовая модель атрибуции: Last Qualified Click.
- Поддерживаются разные conversion events для каждого проекта.
- Туризм: основная конверсия — входящее обращение.
- Авто из Кореи: основная конверсия — полученная заявка.
- Последующие статусы сделки являются необязательной обратной связью.

## 2.7. Экономика

- Основные валюты: USDT, USD, RUB.
- Учитываются LLM, media generation, TTS, изображения, публикационные сервисы и подписки.
- Ручное время владельца в unit‑экономику не включается.
- Стоимость основного сервера не распределяется по проектам, но может отображаться как глобальный OPEX.
- Дорогие операции за пределами политики требуют подтверждения.
- Бюджеты индивидуальны для проектов.
- Цель cost router — не минимальная цена, а лучшее соотношение качества, вероятности результата и стоимости.

## 2.8. Интерфейс

- Один Telegram‑бот.
- Внутри него: Лаборатория идей, проекты, alerts, отчёты, решения и расходы.
- Контексты проектов не смешиваются.
- Dashboard остаётся основным визуальным интерфейсом.
- Мобильное приложение и голосовое управление — будущие этапы.

## 2.9. Будущая аренда

- Первая версия private-first.
- Модель данных и безопасность сразу multitenancy-ready.
- Self-service регистрация, биллинг и тарифные экраны не входят в первоначальный релиз.
- Обезличенные результаты будущих пользователей могут улучшать общую базу знаний только по зафиксированной политике.

---

# 3. Границы текущего релиза

## 3.1. Входит в мастер‑план

- устранение блокирующих проблем безопасности;
- серверный источник истины;
- workspace/project/market/campaign модель;
- чат оркестратора;
- versioned project policy;
- уровни автономности;
- Project Brain;
- ночное обучение;
- универсальные источники и модели монетизации;
- master content → platform variant → account edition;
- claims/evidence;
- единый publishing contract;
- account registry и health;
- календарь;
- UBT Attribution Core;
- прямой lead capture;
- conversion adapters;
- cost engine;
- один Telegram‑бот;
- ежедневные и еженедельные отчёты;
- обновлённый dashboard;
- multitenancy foundation;
- тесты, наблюдаемость, backup/restore;
- пилоты «Туризм» и «Авто из Кореи».

## 3.2. Не входит в первый production‑релиз

- публичная регистрация;
- онлайн‑оплата подписки;
- полноценный billing;
- marketplace;
- нативное мобильное приложение;
- голосовые команды;
- массовая регистрация аккаунтов;
- покупка аккаунтов;
- обход блокировок или модерации;
- cloaking;
- полный клон Keitaro со smart routing и антифродом;
- полноценная CRM;
- сложная multi-touch атрибуция;
- автоматическое fine-tuning моделей;
- поддержка всех платформ со статусом stable в один релиз;
- полностью автономный запуск несогласованных проектов;
- перенос необезличенных данных между арендаторами.

---

# 4. Исходное состояние, которое Codex обязан учитывать

UBT‑OS является существующим Python/Docker‑проектом, а не greenfield.

Текущие полезные компоненты должны быть сохранены или мигрированы:

- Python‑агенты;
- content creator;
- humanizer;
- compliance gate;
- media/video pipeline;
- captions;
- TTS;
- Supabase;
- Redis;
- n8n‑интеграции;
- React/Vite dashboard;
- post analytics;
- Publer adapter;
- native platform clients;
- risk/budget механики;
- тесты и CI.

## 4.1. Известные блокирующие проблемы

Codex обязан подтвердить их в текущем коде перед изменениями:

1. `ubt_os/main.py` содержит монолитный HTTP/orchestration слой.
2. Управляющие/public endpoints требуют пересмотра default-deny авторизации.
3. `/orchestrator/chat` не должен оставаться публичным control endpoint.
4. nginx‑конфигурация не описывает законченный TLS‑контур.
5. Dashboard хранит чувствительные настройки и ключи в браузере.
6. Dashboard выполняет прямой Supabase CRUD; RLS не доказан миграциями.
7. `Tasks.jsx` использует `localStorage`.
8. Основная UI‑цепочка approval заканчивается `dry_run`.
9. Compliance‑результат не является гарантированным серверным блокером во всех путях.
10. Publer и native publisher реализуют пересекающиеся способы публикации.
11. Реальный platform post ID и асинхронные статусы не гарантированы для всех платформ.
12. Attribution/revenue/post metrics используют несогласованные модели.
13. Текущие UTM недостаточны для creative-level attribution.
14. Platform tokens хранятся без полноценной защиты и lifecycle.
15. n8n вручную соединён с инфраструктурой и не должен быть обязательным источником истины.
16. SQL‑патчи не образуют единой контролируемой migration history.
17. Устаревшие vertical configs содержат claims и персоны, несовместимые с универсальной policy-моделью.
18. Метрики и health недостаточны для production.

## 4.2. Правило миграции

Запрещено:

- удалять старые таблицы до backfill и проверки;
- переключать production на новую схему без feature flag;
- ломать существующие endpoints без compatibility period;
- смешивать переписывание архитектуры с массовым добавлением функций;
- коммитить секреты;
- выполнять необратимые миграции без backup и rollback.

---

# 5. Целевая доменная модель

## 5.1. Иерархия

```text
Workspace
├── Strategy Lab
├── Members
├── Global preferences
└── Project
    ├── Project Brain
    ├── Project Policy
    ├── Brand / Persona profiles
    ├── Market
    │   ├── GEO
    │   ├── Language
    │   ├── Timezone
    │   └── Local policy
    └── Campaign
        ├── Source
        ├── Offer
        ├── Monetization model
        ├── Primary conversion
        ├── Platforms
        ├── Accounts
        ├── Content
        ├── Publications
        ├── Events
        └── Economics
```

## 5.2. Определения

### Workspace

Владелец данных и будущая граница арендатора.

### Project

Отдельный бренд, человек, бизнес или самостоятельный ресурс.

### Market

Подпроект для конкретной комбинации:

- языка;
- GEO;
- timezone;
- локальных правил;
- локальной аудитории.

### Campaign

Одна измеримая бизнес‑инициатива с:

- источником;
- оффером;
- monetization model;
- целью;
- conversion schema;
- бюджетом;
- периодом действия.

### Source

Партнёрка, advertiser, marketplace, собственный бизнес, content rewards или другой источник результата.

### Offer

Конкретный продукт, услуга, условие или предложение.

## 5.3. Поддерживаемые модели монетизации

Минимальный словарь:

- `CPL`;
- `CPA`;
- `CPS`;
- `REV_SHARE`;
- `CPC`;
- `CPM`;
- `FIXED_REWARD`;
- `DIRECT_LEAD`;
- `MARGIN`;
- `SUBSCRIPTION`;
- `CUSTOM`.

Новые модели должны добавляться без миграции основного workflow.

---

# 6. Целевая архитектура

```text
React Dashboard ───────┐
Telegram Bot ──────────┼── API Gateway / Auth
External Webhooks ─────┘           │
                                   ▼
                         Orchestrator Service
                                   │
                 ┌─────────────────┼─────────────────┐
                 ▼                 ▼                 ▼
          Project Service    Policy/Action     Project Brain
                 │            Execution             │
                 ├─────────────────┼─────────────────┤
                 ▼                 ▼                 ▼
          Content Service   Publication       Attribution
                 │            Service             Core
                 └─────────────────┼─────────────────┘
                                   ▼
                          Cost & Report Service
                                   │
              ┌────────────────────┼────────────────────┐
              ▼                    ▼                    ▼
       Supabase Postgres        Redis             Object Storage
              │
              ▼
        Durable Job Worker / Scheduler
              │
      ┌───────┼────────┬─────────┬──────────┐
      ▼       ▼        ▼         ▼          ▼
   Sources  Platforms  LLMs    Media     Notifications
```

## 6.1. Архитектурные правила

- Бизнес‑логика не должна находиться в React.
- Browser не должен владеть service-role credentials.
- Postgres является источником истины для бизнес‑состояния.
- Redis используется для кеша, locks, очередей и ephemeral state.
- n8n допускается как optional integration layer, но не как единственный источник критического состояния.
- External providers подключаются через typed adapters.
- Все длительные операции выполняются durable jobs.
- Все изменения состояния имеют audit event.
- Все публичные API версионируются как `/api/v1`.

## 6.2. API framework

Рекомендуется поэтапно ввести FastAPI и Pydantic contracts:

- новый API создаётся в `ubt_os/api/`;
- текущий `main.py` временно остаётся compatibility entrypoint;
- обработчики извлекаются в services;
- endpoints переключаются по одному;
- старый HTTP server удаляется только после contract parity и canary.

Если Codex предлагает другой framework, он обязан доказать:

- typed schemas;
- OpenAPI;
- middleware;
- auth;
- rate limits;
- тестируемость;
- async support;
- migration path без big-bang rewrite.

---

# 7. Оркестратор

## 7.1. Роль

Оркестратор:

- принимает сообщения;
- определяет текущий workspace/project/market/campaign;
- исследует задачу;
- извлекает знания;
- создаёт action plan;
- проверяет project policy;
- запрашивает разрешение при необходимости;
- делегирует агентам;
- отслеживает исполнение;
- сообщает результат.

## 7.2. Типы чатов

### Strategy Lab

- исследовательский режим;
- разговор не создаёт разрешения;
- нет автоматической публикации;
- идеи можно преобразовать в draft project.

### Project Thread

- привязан к одному project;
- использует только допустимый контекст;
- решения могут становиться policy amendments;
- исполнение разрешается только в рамках active policy.

## 7.3. Project Constitution / Policy

Versioned policy должна включать:

- цель;
- primary KPI;
- conversion events;
- источники;
- разрешённые platforms;
- аккаунты;
- форматы;
- brand/persona rules;
- claims rules;
- risk class;
- autonomy level;
- budget envelope;
- expensive action threshold;
- publication rules;
- pause/stop rules;
- reporting schedule;
- research budget;
- allowed external tools;
- prohibited actions.

Любое изменение policy:

- создаёт новую версию;
- сохраняет автора и причину;
- не изменяет историю предыдущих executions;
- применяется только к новым действиям, если явно не указано обратное.

## 7.4. Уровни автономности

- `L0_ADVISORY` — только рекомендации.
- `L1_APPROVED_RUNBOOK` — исполнение утверждённого плана.
- `L2_BOUNDED_AUTONOMY` — самостоятельные решения в лимитах.
- `L3_EMERGENCY_CONTROL` — автоматическая пауза при критическом риске.

В одном проекте одновременно может быть `L2` для контента и `L1` для расходов.

## 7.5. Action lifecycle

```text
proposed
→ policy_check
→ needs_approval / approved
→ queued
→ running
→ succeeded / partially_succeeded / failed / paused
→ evaluated
```

Каждый action обязан иметь:

- workspace/project;
- intent;
- payload snapshot;
- policy version;
- estimated cost;
- risk score;
- idempotency key;
- executor;
- result;
- audit trail.

---

# 8. Project Brain и самообучение

## 8.1. Принцип

Первая версия использует RAG и структурированную память. Fine-tuning не является обязательным.

## 8.2. Scopes

- `GLOBAL`;
- `NICHE`;
- `WORKSPACE`;
- `PROJECT`;
- `MARKET`;
- `CAMPAIGN`;
- `PLATFORM`;
- `SOURCE`;
- `ACCOUNT`.

## 8.3. Knowledge types

- `FACT`;
- `RULE`;
- `HYPOTHESIS`;
- `OBSERVATION`;
- `DECISION`;
- `FAILURE`;
- `PATTERN`;
- `PLAYBOOK`;
- `TERM`;
- `CLAIM_EVIDENCE`.

## 8.4. Обязательные поля знания

- scope;
- title;
- normalized content;
- source reference;
- source type;
- captured_at;
- valid_from;
- expires_at/review_at;
- confidence;
- status;
- language;
- GEO;
- tags;
- related entities;
- created_by;
- approved_by при необходимости;
- supersedes;
- contradiction group.

## 8.5. Nightly learning

Default schedule:

- `03:00`;
- timezone `Europe/Moscow`;
- configurable per workspace;
- общий лимит времени до 60 минут;
- обязательный monetary budget cap.

Приоритет очереди:

1. Изменения условий активных источников и офферов.
2. Platform/API/policy changes.
3. Риски активных проектов.
4. Новые источники и возможности.
5. Обновление знаний ниш.
6. Исследования будущих направлений.

Nightly run:

1. Строит research queue.
2. Исключает дубликаты.
3. Проверяет freshness.
4. Получает данные разрешённым способом.
5. Сохраняет raw source metadata.
6. Извлекает knowledge candidates.
7. Находит конфликты.
8. Рассчитывает confidence.
9. Создаёт knowledge updates.
10. Не меняет критическую project policy автоматически.
11. Формирует digest только при значимых изменениях.

## 8.6. Обучение на результатах

После эксперимента система сохраняет:

- гипотезу;
- контроль и варианты;
- изменённую переменную;
- sample size;
- social metrics;
- conversion metrics;
- cost;
- подтверждённый результат;
- ограничения;
- confidence;
- решение.

Запрещено превращать единичный успешный результат в глобальное правило.

## 8.7. Межпроектное обучение

- Приватные данные не копируются.
- Общие механики наследуются как patterns.
- При будущей аренде cross-tenant learning использует только агрегированные и обезличенные данные.
- Raw prompts, ссылки, финансовые значения, аудитории и секреты одного клиента недоступны другому.

---

# 9. Универсальный Source Adapter

Каждый источник должен реализовывать единый capability contract.

## 9.1. Возможности

- import/sync campaigns;
- import/sync offers;
- terms snapshot;
- assets;
- allowed GEO/platforms;
- monetization model;
- link/subid rules;
- conversion ingestion;
- payout ingestion;
- status mapping;
- currency mapping;
- reversal handling;
- connection health.

## 9.2. Capability matrix

Для каждого source connection хранить:

- API;
- webhook;
- S2S postback;
- CSV;
- manual;
- auth type;
- refresh support;
- rate limits;
- last successful sync;
- last error;
- schema version.

## 9.3. Source types

- affiliate network;
- direct advertiser;
- own business;
- marketplace;
- content rewards;
- social monetization;
- manual source;
- custom.

## 9.4. Fallback

Порядок предпочтения:

1. S2S/Webhook.
2. API.
3. Scheduled import.
4. CSV.
5. Manual event.

---

# 10. Контентная система

## 10.1. Иерархия

```text
Content Blueprint
→ Master Creative
→ Creative Revision
→ Platform Variant
→ Account Edition
→ Publication Job
```

## 10.2. Content Blueprint

Содержит:

- business objective;
- audience;
- angle;
- hook hypothesis;
- offer;
- claim set;
- evidence set;
- CTA;
- target platforms;
- language/GEO;
- format;
- experiment definition;
- expected cost.

## 10.3. Creative Revision

- immutable revision number;
- script;
- copy;
- media references;
- voice/persona;
- claim references;
- compliance result;
- generation lineage;
- cost;
- hash.

Изменение текста, медиа, ссылки или claims создаёт новую revision.

## 10.4. Platform Variant

Адаптирует:

- duration;
- aspect ratio;
- safe zones;
- caption;
- thumbnail;
- CTA;
- disclosure;
- platform constraints.

## 10.5. Account Edition

Может менять:

- hook;
- opening frames;
- scene order;
- B-roll;
- voiceover;
- persona;
- caption;
- CTA;
- thumbnail;
- pacing;
- audio;
- target segment.

Account edition должна иметь parent linkage и similarity score.

## 10.6. Reuse policy

Для campaign/account задаётся:

- `EXACT_REUSE_ALLOWED`;
- `PLATFORM_ADAPTATION_REQUIRED`;
- `ACCOUNT_EDITION_REQUIRED`;
- `FULL_UNIQUE_REQUIRED`.

Система не должна использовать технические изменения для обхода moderation detection.

## 10.7. Claims и evidence

Claim — проверяемое утверждение:

- цена;
- срок;
- расстояние;
- характеристика;
- результат;
- доход;
- отзыв;
- количество клиентов;
- гарантия;
- медицинское/финансовое обещание.

Для claim хранить:

- type;
- text;
- evidence;
- source;
- validity;
- allowed scopes;
- risk;
- required disclosure;
- replacement wording.

Compliance выполняет:

1. Deterministic rules.
2. Project/source/platform/GEO rules.
3. Claim/evidence validation.
4. LLM review.
5. Risk classification.

## 10.8. Brand и persona

- Проект может иметь несколько brand/persona profiles.
- Persona не должна автоматически заявлять вымышленный личный опыт.
- Разрешённые fictional/virtual personas маркируются в policy.
- Tone of voice версионируется.

---

# 11. Эксперименты

Experiment должен определять:

- hypothesis;
- control;
- variants;
- одну основную изменяемую переменную;
- KPI;
- minimum sample;
- decision window;
- stop conditions;
- budget;
- result.

Отчётность может быть ежедневной, но decision engine не делает вывод без:

- достаточного объёма;
- достижения финансового порога;
- критической аномалии;
- явного риска.

---

# 12. Account Fleet

## 12.1. Account entity

- workspace/project;
- platform;
- external account ID;
- brand/persona;
- market;
- risk class;
- status;
- health;
- connection;
- token status;
- publish limits;
- reuse policy;
- timezone;
- master account;
- last publication;
- last error.

## 12.2. Account modes

- единый бренд;
- разные тематические страницы;
- разные personas;
- master/derived scheduling;
- mixed.

## 12.3. Health

Минимальные статусы:

- active;
- warming/limited;
- degraded;
- token_expiring;
- auth_failed;
- restricted;
- paused;
- quarantined;
- archived.

## 12.4. Safety

- Per-platform rate limits.
- Per-account daily caps.
- No synchronized uncontrolled bulk publishing.
- Adaptive scheduling.
- Auto-pause on repeated failures.
- Alert in Telegram.
- No automatic ban circumvention.

---

# 13. Единый Publication Service

Текущие Publer и native clients объединяются за одним interface.

## 13.1. PublicationAdapter

Методы/capabilities:

- validate_connection;
- fetch_capabilities;
- create_draft;
- schedule;
- publish;
- fetch_status;
- fetch_post_id;
- delete/cancel when supported;
- fetch_metrics;
- refresh_credentials;
- normalize_error.

## 13.2. Job state machine

```text
draft
→ approved_by_policy
→ scheduled
→ queued
→ publishing
→ processing
→ published
→ metrics_active

failure:
retry_wait
→ queued
→ failed
→ dead_letter

control:
paused / cancelled
```

## 13.3. Обязательные свойства

- idempotency;
- real platform post ID;
- asynchronous polling;
- retry with backoff;
- max attempts;
- dead letter queue;
- token refresh;
- rate-limit handling;
- platform response snapshot;
- manual retry;
- audit.

Нельзя отмечать job как `published`, если получен только async publish request ID.

## 13.4. Статусы интеграций

Каждая платформа имеет maturity:

- `EXPERIMENTAL`;
- `CANARY`;
- `STABLE`;
- `DEGRADED`;
- `DISABLED`.

Наличие клиента в коде не означает status `STABLE`.

---

# 14. Календарь

Calendar поддерживает:

- master schedule;
- market timezone;
- account schedules;
- platform slots;
- frequency caps;
- content dependency;
- automatic rescheduling;
- pause;
- preview.

Оркестратор:

- выбирает время на основе GEO и account analytics;
- сначала использует baseline;
- обновляет рекомендации после накопления данных;
- не публикует все account editions синхронно без необходимости.

---

# 15. UBT Attribution Core

## 15.1. Назначение

Собственный минимальный tracking и economics слой без обязательной зависимости от внешнего трекера.

## 15.2. Tracking link

Каждая ссылка хранит:

- workspace;
- project;
- market;
- campaign;
- source;
- offer;
- creative revision;
- platform variant;
- account edition;
- publication;
- destination URL;
- domain group;
- slug;
- status;
- attribution window;
- created_at;
- expires_at.

## 15.3. Redirect

Публичный redirect endpoint:

- создаёт `click_id`;
- валидирует link status;
- фиксирует минимальное событие;
- добавляет разрешённые subid;
- выполняет быстрый redirect;
- не раскрывает внутренние IDs;
- имеет rate limits и abuse controls.

## 15.4. Domain groups

Управление единое, но физические домены разделяются минимум по risk class:

- white/general;
- experimental;
- high-risk;
- custom tenant domain в будущем.

Нельзя проводить белые проекты и high-risk кампании через один обязательный домен.

## 15.5. Click event

- click_id;
- tracking_link_id;
- occurred_at;
- qualified flag;
- source metadata;
- platform context;
- privacy-safe technical metadata;
- dedupe markers.

## 15.6. Conversion event

- external event ID;
- click_id/subid;
- campaign;
- event type;
- status;
- value;
- currency;
- occurred_at;
- received_at;
- source;
- idempotency key;
- raw payload reference.

## 15.7. Statuses

- pending;
- qualified;
- approved;
- paid;
- rejected;
- cancelled;
- reversed.

## 15.8. Attribution v1

`Last Qualified Click`:

- campaign-specific attribution window;
- exclude test/bot/internal clicks;
- deterministic result;
- preserve source-reported attribution;
- store attribution explanation.

Multi-touch не входит в v1.

## 15.9. Ingestion

- signed S2S postback;
- webhook;
- API polling;
- CSV import;
- manual entry.

Все ingestion paths используют:

- validation;
- dedupe;
- replay protection;
- normalized mapping;
- audit.

## 15.10. Keitaro

Keitaro может подключаться через adapter:

- import clicks/conversions;
- compare attribution;
- fallback/advanced routing.

Отсутствие Keitaro не блокирует UBT‑OS.

---

# 16. Direct Lead Capture

Affiliate conversion и прямое обращение являются разными adapters.

## 16.1. Туризм

Primary conversion:

- `INBOUND_MESSAGE_RECEIVED`.

Дополнительные optional statuses:

- qualified;
- non_target;
- offer_sent;
- booked;
- lost;
- commission_received.

## 16.2. Авто из Кореи

Primary conversion:

- `APPLICATION_RECEIVED`.

Дополнительные optional statuses:

- contacted;
- qualified;
- quote_sent;
- offer_accepted;
- deposit_received;
- completed;
- lost.

## 16.3. Capture adapters

Минимально предусмотреть:

- Telegram deep link/bot;
- form endpoint;
- webhook;
- tracked landing;
- manual source assignment.

Generic Instagram DM без уникальной ссылки/кода может не давать надёжную creative-level attribution. Система должна:

- использовать tracking link/keyword, когда возможно;
- явно показывать `attribution_unknown`, если связь не доказана;
- не приписывать обращение креативу без основания.

---

# 17. Cost Engine

## 17.1. Cost event

- workspace/project/campaign;
- action/job;
- creative/revision;
- provider;
- operation;
- units;
- amount;
- currency;
- exchange rate snapshot;
- status;
- occurred_at.

## 17.2. Учитывать

- LLM input/output;
- image generation;
- video generation;
- stock/media;
- TTS;
- transcription/captions;
- scheduler;
- tracking service;
- subscriptions;
- campaign-specific external tools.

## 17.3. Не распределять по проектам по умолчанию

- server OPEX;
- ручное время владельца.

Они могут отображаться глобально.

## 17.4. Master cost allocation

Стоимость master creative:

- хранится отдельно;
- может распределяться между account editions;
- метод распределения фиксируется;
- исходное значение не перезаписывается.

## 17.5. Provider Router

Для provider хранить:

- price;
- quality score;
- latency;
- success rate;
- supported formats;
- limits;
- last benchmark;
- health.

Policy:

1. Estimate cost.
2. Проверить budget.
3. Выбрать минимально достаточный tier.
4. Запросить approval для дорогой операции.
5. Записать фактическую стоимость.
6. Сравнить cost/performance.

---

# 18. Telegram

## 18.1. Один бот

Разделы:

- Лаборатория идей;
- Проекты;
- Текущий контекст;
- Кампании;
- Отчёты;
- Alerts;
- Расходы;
- Knowledge updates;
- Настройки.

## 18.2. Context safety

- Пользователь явно видит active project.
- Каждое сообщение сохраняет context IDs.
- Оркестратор не использует приватный контекст другого проекта.
- Переключение происходит кнопкой/командой.
- Перед дорогим или рискованным действием показывается target.

## 18.3. Alerts

Минимально:

- auto-pause;
- token/auth failure;
- repeated publish failure;
- budget threshold;
- conversion anomaly;
- source/offer change;
- policy conflict;
- nightly learning critical finding;
- backup failure.

## 18.4. Reports

- daily operational;
- weekly strategic;
- on-demand;
- concise by default;
- explanation on request.

## 18.5. Security

- Telegram user привязан к workspace member.
- Webhook secret проверяется.
- Sensitive tokens не отправляются в сообщения.
- Critical commands имеют confirmation mechanism при выходе за policy.

---

# 19. Dashboard

## 19.1. Основная навигация

1. Today.
2. Strategy Lab.
3. Projects.
4. Campaigns.
5. Content.
6. Calendar.
7. Accounts.
8. Attribution.
9. Money & Costs.
10. Knowledge.
11. Reports.
12. Infrastructure/Admin.

## 19.2. Today

- waiting decisions;
- paused actions;
- today publications;
- failed jobs;
- account health;
- budget alerts;
- conversions;
- recommendations;
- important knowledge updates.

## 19.3. Project 360

- project policy;
- markets;
- campaigns;
- sources;
- accounts;
- content;
- publications;
- conversions;
- costs;
- reports;
- Project Brain;
- active alerts.

## 19.4. Требования

- Никакого business state только в `localStorage`.
- Browser settings могут хранить только UI preferences.
- Все mutations идут через authenticated server API.
- Server responses typed.
- Loading/error/empty states.
- Cursor pagination.
- Responsive layout.
- Графики показывают фактическое направление, включая снижение.

---

# 20. Отчётность

## 20.1. Daily

- публикации;
- failures;
- account health;
- spend;
- clicks;
- leads/conversions;
- anomalies;
- actions taken;
- decisions required.

## 20.2. Weekly

- project/campaign P&L;
- cost per conversion;
- source comparison;
- platform comparison;
- creative comparison;
- experiment results;
- knowledge learned;
- proposed changes;
- stop/scale/continue recommendation.

## 20.3. Data confidence

Каждый report показывает:

- coverage;
- missing events;
- attribution unknown;
- pending vs confirmed;
- sample sufficiency;
- confidence.

---

# 21. Каноническая модель данных

Ниже — обязательные сущности. Codex может уточнить поля, но не менять границы без ADR.

## 21.1. Identity и tenancy

- `workspaces`;
- `workspace_members`;
- `roles`;
- `workspace_settings`;
- `usage_quotas`;
- `feature_flags`.

## 21.2. Projects

- `projects`;
- `markets`;
- `campaigns`;
- `sources`;
- `source_connections`;
- `offers`;
- `monetization_models`;
- `project_policies`;
- `policy_versions`.

## 21.3. Orchestrator

- `conversation_threads`;
- `conversation_messages`;
- `decisions`;
- `action_proposals`;
- `action_executions`;
- `approvals`;
- `audit_events`.

## 21.4. Knowledge

- `knowledge_sources`;
- `knowledge_items`;
- `knowledge_relations`;
- `knowledge_conflicts`;
- `knowledge_snapshots`;
- `learning_runs`;
- `research_queue`.

## 21.5. Content

- `brand_profiles`;
- `persona_profiles`;
- `content_blueprints`;
- `master_creatives`;
- `creative_revisions`;
- `claims`;
- `claim_evidence`;
- `platform_variants`;
- `account_editions`;
- `experiments`.

## 21.6. Publishing

- `platform_connections`;
- `accounts`;
- `account_health_events`;
- `calendar_slots`;
- `publication_jobs`;
- `platform_posts`;
- `post_metric_snapshots`;

## 21.7. Attribution

- `tracking_domains`;
- `tracking_links`;
- `click_events`;
- `conversion_event_definitions`;
- `conversion_events`;
- `payout_events`;
- `attribution_results`;
- `lead_events`;

## 21.8. Economics

- `cost_events`;
- `provider_catalog`;
- `provider_benchmarks`;
- `exchange_rates`;
- `project_economics_snapshots`;

## 21.9. Operations

- `jobs`;
- `job_attempts`;
- `dead_letter_jobs`;
- `alerts`;
- `reports`;
- `integration_health`.

## 21.10. Общие правила данных

- Internal IDs: UUID.
- External IDs: TEXT.
- Все timestamps хранятся в UTC.
- Display timezone задаётся отдельно.
- Money: `NUMERIC`, не float.
- Currency: normalized code, включая USDT.
- Business tables имеют `workspace_id`.
- Project-scoped tables имеют `project_id`.
- Immutable events не обновляются задним числом; коррекции создают новые события.
- Soft delete там, где история важна.
- Unique/idempotency constraints обязательны.

---

# 22. API contracts

## 22.1. Общие требования

- `/api/v1`;
- authenticated by default;
- workspace context;
- Pydantic validation;
- structured error response;
- trace ID;
- `Idempotency-Key` для mutations/external events;
- cursor pagination;
- OpenAPI;
- capability-based permissions.

## 22.2. Основные groups

- `/workspaces`;
- `/projects`;
- `/markets`;
- `/campaigns`;
- `/sources`;
- `/offers`;
- `/orchestrator`;
- `/policies`;
- `/actions`;
- `/knowledge`;
- `/content`;
- `/experiments`;
- `/accounts`;
- `/calendar`;
- `/publications`;
- `/tracking-links`;
- `/conversions`;
- `/costs`;
- `/reports`;
- `/alerts`;
- `/integrations`;
- `/health`.

## 22.3. Public endpoints

Разрешены только явно:

- tracking redirect;
- signed postback/webhook;
- Telegram webhook;
- minimal liveness.

Все остальные endpoints default-deny.

---

# 23. Durable jobs и scheduler

## 23.1. Требования

- persisted job state;
- leasing;
- heartbeat;
- retries;
- exponential backoff;
- idempotent handlers;
- timeout;
- cancellation;
- priority;
- concurrency limits;
- dead letter;
- visibility in dashboard.

## 23.2. Delivery semantics

Допускается at-least-once execution при обязательной idempotency.

## 23.3. Scheduled jobs

- nightly learning;
- daily report;
- weekly report;
- publication;
- metrics sync;
- source sync;
- token refresh;
- retry;
- link health;
- backup verification.

## 23.4. n8n

- Может запускать integration workflows.
- Не владеет canonical business state.
- Все callbacks идут через authenticated API.
- Развёртывание становится воспроизводимым или n8n переводится в optional compose profile.

---

# 24. Безопасность

Phase 1 является блокером всех production‑пилотов.

## 24.1. Обязательно

- TLS;
- HSTS после проверки;
- закрытый control plane;
- CORS allowlist;
- authenticated API;
- Supabase JWT verification;
- RLS;
- service-role только на сервере;
- secrets только server-side;
- encrypted integration tokens;
- token rotation;
- rate limits;
- request body limits;
- signed webhooks;
- replay protection;
- Telegram identity binding;
- audit log;
- security headers;
- dependency scanning;
- backup encryption.

## 24.2. Запрещено

- API keys в `localStorage`;
- service role в dashboard;
- production mode без auth secret;
- подробные публичные env/health errors;
- публичный orchestrator;
- plaintext export токенов;
- cross-workspace access;
- destructive migration без подтверждения.

## 24.3. RLS

Codex обязан создать migration tests:

- owner видит workspace;
- member видит разрешённое;
- outsider не видит ничего;
- service worker имеет scoped path;
- anon не получает business tables.

---

# 25. Наблюдаемость и эксплуатация

## 25.1. Structured logs

- trace ID;
- workspace/project;
- action/job;
- adapter;
- duration;
- status;
- cost;
- sanitized error.

Секреты и персональные данные не логируются.

## 25.2. Metrics

- API latency/error rate;
- job queue age;
- job success/retry/DLQ;
- publication success;
- token health;
- learning duration/cost;
- conversion ingestion;
- attribution coverage;
- provider cost;
- backup status.

## 25.3. Health

- liveness minimal public;
- readiness protected or sanitized;
- dependency health internal;
- no raw exceptions externally.

## 25.4. Backup

- automated database backup;
- media metadata backup;
- secrets recovery procedure;
- monthly restore test;
- documented RPO/RTO after first rehearsal.

---

# 26. Миграции

## 26.1. Migration framework

Перевести схему в versioned transactional migrations:

- предпочтительно Supabase migrations;
- существующие SQL‑патчи оформить как baseline;
- использовать migration history;
- migration test на чистой базе;
- migration test с текущей схемы;
- rollback/compensation plan.

## 26.2. Strategy

1. Snapshot текущей production‑схемы.
2. Создать новые таблицы рядом со старыми.
3. Backfill.
4. Validate counts/types/relations.
5. Включить dual-read только при необходимости.
6. Переключить read path feature flag.
7. Переключить write path.
8. Наблюдать.
9. Архивировать legacy.
10. Удаление — отдельное подтверждение.

## 26.3. Legacy mapping

- `Tasks.jsx/localStorage` → server actions/jobs.
- `main.py` handlers → API routers/services.
- `video_pipeline.py` → content workflow.
- `content_creator.py` → campaign-aware content service.
- `compliance_gate.py` → policy/claims engine.
- `publer_publisher.py` + `social_publisher.py` → PublicationAdapter.
- `post_analytics_agent.py` → platform metrics adapters.
- `attribution.py` + revenue SQL → UBT Attribution Core.
- vertical YAML → reusable templates/project policies.
- n8n workflows → authenticated optional integrations.

---

# 27. Этапы реализации

Каждая фаза выполняется отдельной веткой/PR или логически изолированной серией PR.

## Phase 0 — Baseline

### Задачи

- прочитать все repository instructions;
- подтвердить HEAD;
- создать architecture decision records;
- зафиксировать текущие tests;
- составить dependency/runtime map;
- составить schema inventory;
- включить feature flags;
- описать rollback.

### Gate

- никаких production изменений;
- baseline CI воспроизводим;
- список legacy dependencies подтверждён.

## Phase 1 — Security P0

### Задачи

- закрыть control endpoints;
- TLS;
- auth middleware;
- CORS;
- удалить browser secrets;
- защитить tokens;
- RLS migrations/tests;
- sanitized health;
- rate/body limits;
- Telegram/webhook groundwork;
- backup before migrations.

### Gate

- external security checklist green;
- anon не читает business data;
- orchestrator недоступен без auth;
- никакие production tokens не находятся в frontend bundle.

## Phase 2 — Domain Foundation

### Задачи

- workspaces;
- projects;
- markets;
- campaigns;
- source/offer;
- policy versioning;
- members/roles foundation;
- server-side tasks;
- API v1;
- durable jobs.

### Gate

- создать workspace/project/market/campaign через API;
- изоляция;
- Tasks не зависят от localStorage;
- job переживает restart.

## Phase 3 — Orchestrator Control Plane

### Задачи

- Strategy Lab;
- Project Threads;
- action lifecycle;
- policy checks;
- autonomy levels;
- approvals;
- emergency pause;
- audit.

### Gate

- несогласованное действие блокируется;
- согласованный runbook выполняется;
- emergency rule ставит queue на паузу;
- каждое действие объяснимо.

## Phase 4 — Project Brain

### Задачи

- knowledge model;
- provenance;
- confidence/freshness;
- conflicts;
- RAG;
- new project bootstrap;
- nightly scheduler;
- cost/time cap;
- digest;
- learning from experiments.

### Gate

- создать passport ниши;
- показать источники по запросу;
- определить устаревшее знание;
- nightly run не превышает лимит;
- критическая policy не меняется без разрешения.

## Phase 5 — Content 3.0

### Задачи

- content blueprint;
- master/revision;
- platform variant;
- account edition;
- brand/persona;
- claims/evidence;
- experiments;
- cost lineage.

### Gate

- один master создаёт несколько traceable editions;
- revision immutable;
- unsupported claim блокируется/переписывается;
- A/B variant изменяет заявленную переменную.

## Phase 6 — Publication и Account Fleet

### Задачи

- единый adapter;
- account health;
- token lifecycle;
- calendar;
- job state;
- real post ID;
- retry/DLQ;
- capability matrix;
- maturity statuses.

### Gate

- canary на одной платформе;
- job не считается published до подтверждения;
- duplicate request не создаёт второй пост;
- failure/retry виден;
- repeated failure вызывает pause/alert.

## Phase 7 — Attribution и Economics

### Задачи

- tracking domains;
- links;
- clicks;
- direct leads;
- conversions;
- statuses/reversals;
- Last Qualified Click;
- source adapters;
- cost events;
- provider router;
- currencies;
- reports data layer.

### Gate

- link → click → conversion → attribution;
- idempotent replay;
- pending/paid/reversed;
- creative-level cost;
- Keitaro отсутствует и core продолжает работать.

## Phase 8 — Telegram и Dashboard

### Задачи

- один bot;
- context switching;
- project blocks;
- alerts;
- daily/weekly reports;
- Today;
- Project 360;
- Money/Knowledge/Calendar.

### Gate

- сообщение не попадает в другой project;
- alert содержит понятную причину;
- пользователь переключает контекст;
- dashboard не хранит business state локально.

## Phase 9 — Белые пилоты

### Туризм

- project/market/campaign;
- conversion `INBOUND_MESSAGE_RECEIVED`;
- trackable lead capture;
- content → publication → lead;
- optional quality feedback.

### Авто из Кореи

- conversion `APPLICATION_RECEIVED`;
- form/bot/webhook;
- content → publication → application;
- optional deal status.

### Gate

- два end-to-end canary;
- attribution coverage отражена честно;
- ежедневный/еженедельный отчёт;
- расходы и cost per lead;
- backup/restore rehearsal.

## Phase 10 — Расширение

Только после Phase 9:

- дополнительные platforms;
- high-risk profiles;
- отдельные domain groups;
- дополнительные monetization models;
- staff UI;
- usage metering;
- будущие тарифы;
- SaaS hardening.

---

# 28. Тестовая стратегия

## 28.1. Unit

- policy evaluation;
- attribution;
- money/currency;
- dedupe;
- knowledge confidence;
- content lineage;
- adapter mappings;
- state machines.

## 28.2. Integration

- Postgres;
- RLS;
- Redis;
- job worker;
- migrations;
- storage;
- Telegram webhook;
- source postback.

## 28.3. Contract

- platform adapters;
- source adapters;
- provider adapters;
- API schemas;
- webhook signatures.

## 28.4. E2E

- create project through orchestrator;
- approve policy;
- bootstrap knowledge;
- create content;
- schedule;
- publish canary;
- receive lead/conversion;
- attribute;
- report;
- pause.

## 28.5. Security

- auth bypass;
- cross-workspace access;
- RLS;
- replay;
- injection;
- secrets in frontend/logs;
- rate limits;
- public route inventory.

## 28.6. Failure injection

- provider timeout;
- worker restart;
- Redis unavailable;
- DB transient error;
- duplicate webhook;
- expired token;
- platform async failure;
- partial batch failure.

## 28.7. CI gates

- ruff;
- mypy;
- pytest;
- bandit;
- dependency audit;
- frontend lint;
- frontend tests;
- frontend build;
- migration clean install;
- migration upgrade;
- docker build;
- API contract;
- no secrets scan.

---

# 29. Нефункциональные требования

- Default-deny security.
- No hard-coded project count.
- Cursor pagination for large collections.
- Configurable quotas.
- Idempotent external writes.
- At-least-once jobs with dedupe.
- UTC storage.
- Explainable decisions.
- Reproducible deployment.
- Backup/restore.
- Feature flags.
- Graceful degradation.
- Provider/vendor replaceability.
- No hidden attribution guessing.
- No cross-project context leakage.
- No cross-tenant leakage.

Performance targets должны быть измерены на фактическом сервере и оформлены отдельным benchmark report. Не оптимизировать преждевременно, но tracking redirect и publication queue не должны зависеть от LLM.

---

# 30. Rollout и rollback

## 30.1. Rollout

- local/test;
- staging;
- shadow read;
- canary workspace;
- один canary account;
- один white pilot;
- второй white pilot;
- расширение.

## 30.2. Feature flags

Минимально:

- new_api;
- server_tasks;
- new_orchestrator;
- project_brain;
- publication_adapter_v2;
- attribution_core;
- telegram_v2;
- dashboard_v3.

## 30.3. Rollback

Для каждой фазы:

- code rollback;
- flag rollback;
- schema compensation;
- job drain/pause;
- token safety;
- data reconciliation.

Нельзя откатывать append-only events удалением.

---

# 31. Критерии готовности production

Production Go только если:

- TLS;
- auth/RLS;
- secrets protected;
- server-side state;
- project isolation;
- policy/autonomy works;
- audit works;
- durable jobs;
- publication real ID;
- retry/DLQ;
- attribution core;
- honest unknown attribution;
- cost tracking;
- Telegram alerts;
- backup restore tested;
- white pilot canary complete.

No-Go при:

- публичном control endpoint;
- business state в localStorage;
- неизвестном workspace boundary;
- токенах во frontend;
- fake published status;
- conversion without dedupe;
- unsupported destructive migration;
- cross-project knowledge leakage.

---

# 32. Definition of Done

Функция считается завершённой только когда:

1. Есть код и typed contract.
2. Есть migration при необходимости.
3. Есть unit/integration tests.
4. Есть authorization test.
5. Есть error/retry path.
6. Есть observability.
7. Есть documentation.
8. Нет секретов.
9. CI green.
10. Выполнен acceptance scenario.
11. Есть rollback.
12. Dashboard/Telegram не показывают ложный успех.

---

# 33. Инструкция Codex по выполнению

## 33.1. До кода

Codex обязан:

1. Прочитать `AGENTS.md`, `CLAUDE.md`, README и repository instructions.
2. Подтвердить текущую ветку и HEAD.
3. Проверить dirty worktree.
4. Не трогать пользовательские изменения.
5. Запустить baseline tests.
6. Сверить известные проблемы с текущим кодом.
7. Подготовить delta analysis.
8. Разбить Phase 0–1 на конкретные задачи.
9. Показать план владельцу.

## 33.2. Git workflow

- Не работать напрямую в `main`.
- Создать отдельную ветку.
- Один логический change set на commit.
- Один phase или безопасная часть phase на PR.
- Не смешивать refactor и новые features без необходимости.
- Все migrations и security changes описывать в PR.

## 33.3. Запрет big-bang

Codex не должен:

- реализовывать все фазы одним PR;
- удалять legacy до parity;
- менять стек без ADR;
- добавлять новые agents до закрытия core gaps;
- объявлять platform stable без canary;
- создавать фиктивные данные как production success.

## 33.4. Отчёт после каждой фазы

- что сделано;
- какие файлы;
- migrations;
- tests;
- security impact;
- performance;
- known limitations;
- rollout;
- rollback;
- что требует решения владельца.

## 33.5. Первый разрешённый объём реализации

После передачи этого ТЗ Codex сначала выполняет только:

- Phase 0;
- подробный implementation plan Phase 1;
- при явном подтверждении владельца — Phase 1.

Следующие фазы запускаются после отдельной контрольной точки.

---

# 34. Финальный ожидаемый результат

После выполнения мастер‑плана Сергей получает систему, в которой:

- идеи обсуждаются в одной Лаборатории;
- новый проект создаётся через оркестратора;
- оркестратор изучает нишу и формирует Project Brain;
- владелец согласовывает policy;
- агенты работают автономно в её пределах;
- контент имеет master, revisions и account editions;
- публикации проходят единый durable workflow;
- аккаунты и токены контролируются;
- собственные tracking links связывают трафик с креативами;
- прямые обращения, заявки и affiliate events нормализуются;
- расходы считаются;
- ежедневные и еженедельные отчёты приходят в Telegram;
- критические риски автоматически ставятся на паузу;
- знания улучшаются каждую ночь;
- система готова сначала к собственному использованию, а затем к аренде без полного переписывания ядра.

---

# 35. Команда для запуска работы Codex

Использовать после передачи файла Codex:

> Изучи техническое задание `UBT-OS-Codex-Spec-v3.0-2026-07-25.md` и текущий репозиторий `SPRO100/ubt-os`. Ничего не меняй до завершения Phase 0. Сначала подтверди repository instructions, текущий HEAD, dirty state и baseline CI, затем подготовь delta analysis и детальный план Phase 1 с рисками, миграциями, тестами, rollout и rollback. Не выполняй следующие фазы без отдельного подтверждения владельца. Не переписывай проект с нуля и не удаляй legacy до доказанной parity.

