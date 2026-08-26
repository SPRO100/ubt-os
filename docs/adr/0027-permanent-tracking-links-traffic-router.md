# ADR 0027: Постоянные tracking-ссылки аккаунтов и Traffic Router

- Статус: принят (архитектура), реализация — PLANNED
- Дата: 2026-08-26
- Контур: Production Stack + будущий shared layer

## Контекст

Сегодня у аккаунта нет постоянной, не зависящей от оффера tracking-ссылки:
ни в `content-os`, ни в `AutoSocial` нет таблицы tracking links, redirect-
роута или click-таблицы. При смене оффера пришлось бы вручную менять ссылку
в каждом профиле (Instagram bio, TikTok bio и т.д.) — операционно опасно и
не масштабируется на N аккаунтов на проект.

Core-контур уже спроектировал совместимый механизм — публичный tracking
route `/r/{slug}` с privacy-safe click-обработкой (см.
`docs/adr/0022-first-party-attribution-economics.md`). Ни этот route, ни
эквивалент, не развёрнуты в production-стеке.

## Решение

1. У каждого аккаунта проекта — постоянная tracking-ссылка, которая
   никогда не меняется при смене оффера.
2. Логическая цепочка:

   ```
   ACCOUNT → PERMANENT TRACKING LINK → PROJECT → ACTIVE OFFER → DESTINATION
   ```

3. Traffic Router — отдельный компонент, который резолвит tracking-ссылку в
   реальный destination централизованно, на уровне Project, а не на уровне
   отдельной ссылки/аккаунта.
4. Смена `Active Offer A → Active Offer B` — это ОДНА операция на уровне
   Project. Ссылки, уже размещённые в bio N аккаунтов, не трогаются.
5. Архитектурно предусмотреть `ACTIVE OFFER` и `FALLBACK OFFER` как два
   именованных слота на Project. Fallback Offer НЕ обязателен к реализации
   сейчас — только зарезервировано место в модели.

## Explicitly out of scope right now

- Реализация самого Traffic Router (redirect-сервис, БД click-таблиц) —
  PLANNED, не начинается в рамках этого ADR.
- Автоматическое переключение Active → Fallback — PLANNED, отдельный
  milestone, зависит от Tracking (ADR 0028) и Analytics.

См. `README.md`, разделы "Traffic & Offer Architecture" и
"Do Not Start Yet".
