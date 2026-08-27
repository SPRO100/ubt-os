# ADR 0033: Offer & Link Routing — расширенная архитектура (capability-based)

- Статус: принят (архитектура), реализация — PLANNED
- Дата: 2026-08-27
- Контур: Production Stack + будущий shared layer
- Расширяет: ADR 0026 (Project Model), ADR 0027 (Permanent Tracking Links /
  Traffic Router), ADR 0028 (Tracking Provider Abstraction), ADR 0029
  (Attribution Granularity Baseline). Ничего в этом ADR не отменяет
  0026–0029 — они остаются в силе; это ADR добавляет недостающие звенья
  (Tracking Campaign, Platform Link Capabilities, TikTok Destination
  Links, Optimization Loop, Dashboard direction) и связывает их в одну
  канонiческую цепочку.

## Контекст

ADR 0026–0029 уже зафиксировали: Project ≠ Offer, постоянную
account-tracking-ссылку, Tracking Provider как абстракцию (Keitaro —
optional adapter, не фундамент) и Account-level attribution baseline для
bio-трафика. Ни один из них не описывает:

1. Как именно Offer резолвится через tracker в конкретный destination
   (Tracking Campaign / Tracking URL как отдельные звенья цепочки).
2. Что не все социальные аккаунты одинаково поддерживают размещение
   ссылки — эта разница (TikTok Destination Links, Business Page и т.д.)
   нигде не смоделирована.
3. Как система должна вести себя, когда appears новая возможность
   (например TikTok Destination Link на уровне отдельного видео),
   позволяющая creative-level attribution там, где раньше был доступен
   только account-level baseline (ADR 0029).
4. Куда в итоге ведёт эта цепочка — к analytics/optimization loop и к
   Dashboard-иерархии верхнего уровня.

Ничего из перечисленного не реализовано ни в `content-os`, ни в
`AutoSocial` на момент написания. Этот ADR фиксирует целевую архитектуру,
чтобы направление не потерялось по мере дальнейшей разработки — сама
реализация в это ADR не входит.

## Решение

### 1. Канонiческая цепочка

```
PROJECT
  ↓
OFFER
  ↓
TRACKING CAMPAIGN
  ↓
TRACKING URL
  ↓
PLATFORM
  ↓
ACCOUNT
  ↓
CREATIVE / PUBLICATION
  ↓
CLICK
  ↓
CONVERSION
  ↓
REVENUE
```

Это уточнённая, более гранулярная версия схемы ADR 0027/0029: между Offer
и Platform добавлены Tracking Campaign и Tracking URL как отдельные,
адресуемые сущности (а не подразумеваемые части Traffic Router), чтобы
один Offer мог обслуживать несколько Tracking Campaigns (напр. по
платформе или по гео) без изменения самого Offer.

### 2. Product-модель: N проектов, N офферов, N аккаунтов на платформу

```
Project A
 ├── Offer A
 ├── TikTok
 │    ├── Account 001
 │    ├── Account 002
 │    └── Account N
 ├── Instagram
 │    ├── Account 001
 │    ├── Account 002
 │    └── Account N
 └── Content / Creatives

Project B
 ├── Offer B (другой landing, другая tracking campaign, другой account pool)
 ├── TikTok × N
 ├── Instagram × N
 └── Content / Creatives
```

- Каждый Project может иметь собственный Offer, независимый от других
  Project.
- Каждый Project может содержать N аккаунтов на каждой поддерживаемой
  платформе.
- Offer и ссылки НИКОГДА не хардкодятся напрямую в отдельный social
  account — аккаунт наследует offer/link-конфигурацию от своего Project
  (см. §5, Link Routing), с возможностью account-level или
  creative-level tracking-идентификаторов там, где это требуется (см.
  §7, Attribution).

### 3. PROJECT (уточнение ADR 0026)

Project остаётся canonical top-level container. В перспективе Project
владеет/ссылается на:

- offer(s);
- platform accounts;
- content/creatives;
- publication rules;
- tracking configuration;
- analytics;
- revenue/conversion data.

Система должна поддерживать множество независимых Project одновременно
(уже верно для `projects`/`accounts` в `content-os` — PARTIAL, Offer и
остальное — PLANNED).

### 4. OFFER — provider-neutral сущность

Offer — самостоятельная сущность (ADR 0026 п.2), в перспективе содержащая:

- offer ID;
- project ID;
- name;
- destination/landing URL;
- tracking campaign (ссылка на Tracking Campaign, см. §1);
- active/inactive state;
- applicable platforms;
- опциональные metadata, требуемые конкретным traffic source/tracker.

Архитектура намеренно НЕ привязывается заранее к одной affiliate-сети или
одной вертикали — Offer остаётся provider-neutral; специфичные для
трекера поля живут в metadata, а не в основной схеме.

### 5. LINK ROUTING

Внешняя ссылка не хранится как обычное текстовое поле, статично
прикреплённое к social account. Вместо этого:

```
Account / Publication
   ↓
Tracking URL
   ↓
Tracking Provider
   ↓
Offer Destination
```

Оффер проекта резолвится через tracking-слой в актуальный destination.
Смена Active Offer — операция на уровне Project (ADR 0027), а не ручное
редактирование N TikTok- + N Instagram-аккаунтов. Там, где сама платформа
требует изменить именно profile URL (а не redirect на стороне трекера),
система в перспективе должна обнаруживать эту необходимость и планировать
(scheduling) соответствующее обновление профиля — не выполнять его молча
и не обещать real-time применение (см. §7, Profile Website Management;
никакое автоматическое редактирование профиля не реализуется в рамках
этого ADR).

### 6. TRACKING / Tracking Provider Adapter (уточнение ADR 0028)

Keitaro (или эквивалентный трекер) НЕ становится core domain model.
UBT-OS владеет каноническими отношениями: Project, Offer, Platform,
Account, Creative, Publication. Тrekker — внешний routing/analytics
provider позади адаптера:

```
UBT-OS
   ↓
Tracking Provider Adapter
   ↓
Keitaro (или другой провайдер в будущем)
```

Tracking URL должен содержать достаточно идентичности для attribution
минимум до: project, offer, platform, account, creative/publication.

Целевая analytics-цепочка:

```
Project → Offer → Platform → Account → Creative → Click → Conversion → Revenue
```

Это должно в перспективе позволить отвечать на вопросы: какой project
зарабатывает; какой offer лучше конвертит; какая платформа даёт лучший
трафик; какой account даёт конверсии; какой конкретный creative/видео
даёт конверсии; какие аккаунты дают клики без конверсий; какие creative
стоит масштабировать; какие аккаунты/creative стоит остановить.

### 7. PLATFORM LINK CAPABILITIES — capability model

Не все social-аккаунты поддерживают одинаковые механизмы размещения
ссылки. Вводится capability-модель на уровне аккаунта:

```
PROFILE_WEBSITE
DESTINATION_LINK
VIDEO_LINK
COMMENT_ANCHOR
BUSINESS_PAGE
UNKNOWN / UNAVAILABLE
```

(точные имена — на усмотрение реализации). Система в перспективе должна
уметь определять доступные capabilities для каждого аккаунта и сохранять
их, например:

```
TikTok Account A: Profile Website AVAILABLE, Destination Link AVAILABLE,
                  Business Page AVAILABLE
TikTok Account B: Profile Website AVAILABLE, Destination Link UNAVAILABLE,
                  Business Page UNAVAILABLE
```

Publication/link router затем выбирает лучшее легитимное размещение,
доступное для конкретного аккаунта.

**Fail-closed (согласовано с ADR 0030):** если UBT-OS не может достоверно
определить, что механизм размещения ссылки доступен для аккаунта, система
НЕ должна предполагать доступность и слепо пытаться её использовать.
Неизвестность трактуется как `UNAVAILABLE`, не как `AVAILABLE`.

### 8. TIKTOK DESTINATION LINKS

Явно фиксируется как будущая интеграция, НЕ как гарантированная
возможность:

- Verified/eligible business-аккаунты TikTok могут поддерживать
  Destination Links — внешний destination/CTA, прикреплённый к
  органическим видео, отображаемый в районе video/comment experience.
- TikTok Business Suite может поддерживать несколько Destination Links и
  прикреплять их к новым или существующим eligible видео.
- Доступность НЕ универсальна — зависит от entitlement/business
  verification конкретного аккаунта и других требований TikTok.

Поэтому Destination Link моделируется как account capability
(`DESTINATION_LINK`, см. §7), а не как гарантированная функция. Перед
использованием система в перспективе должна определять, поддерживает ли
конкретный TikTok-аккаунт эту capability:

```
TikTok Account
   ↓
Capability Detection
   ↓
DESTINATION_LINK_AVAILABLE = true/false
```

Если доступно:

```
Publication → Destination Link → Tracking URL → Offer
```

Если недоступно — fallback на другой разрешённый маршрут, например:

```
Video CTA → Profile → Profile Website → Tracking URL → Offer
```

Точная fallback-политика в перспективе конфигурируется per-project.

### 9. PROFILE WEBSITE MANAGEMENT

Для аккаунтов, где Profile Website — основной механизм ссылки, система в
перспективе должна знать: desired URL; currently detected URL;
synchronization status; last successful update; last failed update;
поддерживается ли автоматическое редактирование и является ли оно
безопасным. **Автоматическое редактирование профиля не реализуется в
рамках этого ADR** — это архитектура на будущее.

### 10. CREATIVE-LEVEL ATTRIBUTION (уточнение ADR 0029)

ADR 0029 зафиксировал: baseline attribution для bio-трафика — на уровне
Account, не Creative, потому что платформа обычно не даёт надёжной
привязки клика к конкретной публикации через единственную bio-ссылку.
Это решение остаётся в силе как baseline.

TikTok Destination Links (§8) — конкретный пример механизма, где
creative-level attribution технически возможна (Destination Link
прикрепляется к конкретному видео, а не только к профилю в целом), то
есть подпадает под уже принятое в ADR 0029 исключение "где технически
возможно или обоснованно рассчитываемо" — не противоречит ADR 0029, а
подтверждает его условие на конкретном примере.

Цель — уникальная publication/creative identity даже когда несколько
публикаций в итоге ведут на один и тот же offer, например:

```
Project A → Offer A → TikTok → Account 17 → Video 083
  → 428 кликов → 19 конверсий → revenue X
```

Не создавать отдельную tracking campaign на каждое видео без
необходимости — если tracker sub-ID/параметров достаточно для нужной
attribution, использовать их. Точный mapping в Keitaro (или другой
трекер) — предмет отдельного исследования на этапе реализации, до
фиксации финального дизайна этого звена.

### 11. ANALYTICS / OPTIMIZATION LOOP

Более дальний horizon, построенный поверх Offer & Link Routing:

```
Traffic → Tracking → Conversion ingestion → Attribution
  → Performance scoring → Optimization decision
```

В перспективе orchestration-слой должен уметь выявлять:

- **WINNERS** — high-converting аккаунты/creative;
- **LOSERS** — трафик без приемлемой конверсии/revenue;

и использовать это как вход для будущих решений: создавать больше
вариантов выигрышных creative; снижать publication priority слабых
creative; тестировать другой creative/account; направлять новый трафик на
лучше конвертящий offer; оповещать оператора при резкой деградации
offer/account.

**Автономные финансовые/трафик-решения НЕ реализуются в рамках этого
ADR** — сохраняется только архитектура, необходимая для их будущей
поддержки (согласовано с "Do Not Start Yet" в README).

### 12. DASHBOARD DIRECTION

Целевая иерархия Dashboard (без реализации UI в рамках этого ADR):

```
Projects
  ↓
Project
  ├── Offers
  ├── Accounts
  ├── Content
  ├── Publications
  ├── Links / Routing
  └── Analytics
```

Offer & Link Routing в перспективе должен дать оператору единый экран:
Offer, Tracking Provider, Destination, Platforms, Accounts using the
offer, link-placement capability/status, Clicks, Conversions, Revenue.

### 13. SAFETY / PLATFORM POLICY

- Routing/link-автоматизация использует только platform-supported
  механизмы.
- Запрещено проектировать системы, чья цель — обход платформенных
  ограничений на ссылки, verification-требований, модерации или
  security-контролей (согласовано с ADR 0030).
- Capability detection — fail-closed (см. §7): недоказанная доступность
  не означает попытку использования.

## Зависимости и порядок относительно roadmap

Offer & Link Routing зависит от стабильных: Project Model (ADR 0026),
Account Infrastructure, publication identity (Publishing), platform
adapters. И становится предпосылкой для содержательных: conversion
attribution, revenue analytics, automated optimization.

См. `README.md`, разделы "Roadmap", "Traffic & Offer Architecture",
"Tracking Architecture" и "Do Not Start Yet".

## Explicitly out of scope right now

- Реализация Tracking Campaign / Tracking URL сущностей и любого кода
  Traffic Router — остаётся PLANNED (ADR 0027).
- Реализация capability detection для любой платформы (включая TikTok
  Destination Link detection) — PLANNED, не начинается этим ADR.
- Автоматическое редактирование Profile Website — не реализуется.
- Любая автономная optimization/decision-логика — не реализуется, только
  архитектура (§11).
- Финальный mapping creative-level attribution в конкретный трекер
  (Keitaro sub-ID схема или эквивалент) — требует отдельного исследования
  перед фиксацией на этапе реализации (§10).
- UI Dashboard-иерархии (§12) — не реализуется в рамках этого ADR.

## Текущий статус

Ни один компонент этого ADR не реализован в production-стеке. **PLANNED.**
Это чисто архитектурный/roadmap-checkpoint, призванный зафиксировать
направление, чтобы оно не потерялось при дальнейшей разработке Account
Infrastructure / Session Readiness / Publishing.
