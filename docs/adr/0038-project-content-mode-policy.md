# ADR 0038: Project Content Mode — политика поверх единого canonical-домена, не вторая архитектура

- Статус: принят и реализован
- Дата: 2026-08-30
- Контур: content-os
- Расширяет: ADR 0026 (Project Model). Ничего не отменяет — Strategy,
  Production Plan, Content Supply, Media Production Engine, canonical
  QC/Publishing/Tracking остаются единственными реализациями своих
  доменов.

## Контекст

Милестоун "Project Content Workspace + Multi-Source Production V1"
потребовал, чтобы Project поддерживал явно разные способы получения
контента — полностью автономная фабрика, ручное/AI-сопровождаемое
создание через Claude, репёрпоз загруженного материала, или смесь всего
сразу. Соблазн — сделать это четырьмя отдельными архитектурами
(отдельные таблицы Content, отдельные pipeline, отдельная QC-логика на
источник). Это прямо запрещено брифом милестоуна и было бы реальным
архитектурным регрессом: уже есть единый canonical Content/Asset/QC/
Publishing домен (`content_items`, `assets`, `content_qc_results`,
`publications`), и он уже умеет корректно считать inventory независимо
от источника (`content-supply.service.ts`'s `readyCount` считает ВСЕ
`READY_TO_PUBLISH` записи проекта, а `isOurs`/`contentSupply: true` в
`payload` отличает "создано автономным Content Supply" от всего
остального — это уже existing, не новое поведение).

## Решение

### 1. `projects.content_mode` — колонка, не домен

Добавлена колонка `content_mode` (`MANAGED | AUTONOMOUS | REPURPOSE |
HYBRID`, additive-миграция `drizzle/0036`, default `AUTONOMOUS`).
Существующие проекты бэкфиллятся в `AUTONOMOUS` — это буквально их
текущее реальное поведение, поэтому миграция не меняет ничего для уже
существующих проектов.

Эта колонка **не является вторым gate на автономную генерацию**. Она:

- управляет тем, какие опции Wizard показывает как приоритетные и с
  какими значениями по умолчанию (например `MANAGED`/`REPURPOSE` →
  Wizard предлагает `Strategy.enabled = false` по умолчанию, но
  оператор может включить в любой момент);
- управляет тем, что Dashboard показывает как основной способ создания
  контента на вкладке Content (`+ Создать контент`);
- не участвует ни в одной серверной проверке готовности/allow-generate.

Реальный gate на автономную генерацию остаётся ровно тем же, что и до
этого милестоуна: `Strategy.enabled` (запускает ли Content Supply
генерацию контента) и `ProductionPlan.enabled` (публикует ли что-то
автономно). `content-supply.service.ts#advanceForProject` как раньше
возвращается немедленно, если `!strategy.enabled` — контент-мод здесь
никак не участвует, значит применение контент-мода к
"MANAGED-проект не должен автономно генерировать" полностью сводится к
тому, что Wizard/Settings выставляют `Strategy.enabled = false` по
умолчанию для этого режима, а не к новой серверной проверке.

### 2. Hybrid inventory — уже работает, не новая логика

`getContentSupplyStatus`/`advanceForProject`'s shortfall-математика
(`target - readyCount - inFlightCount`) уже считает `readyCount` по
ВСЕМ `READY_TO_PUBLISH` Content-записям проекта, независимо от
`source`/происхождения — внешний/ручной/Claude-контент, once реально
READY_TO_PUBLISH, уже засчитывается в буфер без единой строки нового
кода. HYBRID-режим — это не новая ветка кода, это естественное
следствие того, что shortfall всегда считался честно.

### 3. Единая точка приёма источников

Новый источник контента — не новая таблица. Все источники (Media
Factory, ручная загрузка, Claude/MCP, внешний creative-инструмент,
Repurpose/LONG_TO_SHORT) сходятся к одному и тому же:
`content.service.ts#ensureContentForAsset` (Asset → Content) или
`media-production.service.ts#requestMediaProduction` (Content → Media
Job), с полем `contentItems.source` (свободный текст, не enum — так
было решено ещё на Phase 2.1) как единственным маркером происхождения
для presentation-слоя. QC (`content-qc.service.ts#tryAdvanceThroughQC`)
и Publishing (`publishing-router.service.ts`) не знают и не должны
знать про `content_mode` или `source` — они видят только canonical
`ContentItemStatus`.

В рамках этого милестоуна найден и исправлен реальный баг:
`ensureContentForAsset` пропускала QC для контента, пришедшего через
Asset-attach — прыгала прямо в `READY_TO_PUBLISH`. Это было прямым
нарушением инварианта "все источники проходят один и тот же QC-гейт" и
исправлено (теперь идёт через `GENERATED` → `tryAdvanceThroughQC`, как
и всё остальное).

### 4. Repurpose — не второй рендер-движок

Repurpose использует существующий `LONG_TO_SHORT` recipe
Media Production Engine без изменений архитектуры. Новое: `media-
production.service.ts#requestMediaProduction` получил необязательный
`variantIndex`, чтобы N запросов с одним и тем же `sourceAssetId`
выбирали N реально разных ранжированных кандидатов
(`candidates[variantIndex % candidates.length]`) вместо N идентичных
клипов — это единственное новое серверное поведение, которое
понадобилось Repurpose поверх уже готового LONG_TO_SHORT.

### 5. Внешний creative-источник — общая граница, не Higgsfield-специфика

Новая MCP-capability `assets.ingestExternal` принимает base64-байты
(не произвольный URL — секция 29 брифа прямо запрещает произвольную
загрузку по ссылке) и переиспользует существующую валидацию
`manual-upload.service.ts` (реальная magic-byte проверка, лимиты
размера, санитизация имени). Higgsfield нигде не упомянут в
доменном коде — это единственная, универсальная граница приёма
"готового медиа откуда угодно", которую Claude может вызвать, уже
получив реальные байты через любой внешний инструмент.

## Последствия

- Один canonical Content/Asset/QC/Publishing/Tracking/Economics домен
  обслуживает все четыре режима — ноль дублирования, ноль новых
  таблиц состояния кроме одной additive-колонки.
- `content_mode` можно менять в любой момент без миграции данных — это
  чистая presentation/default-политика, смена режима не может
  "сломать" реальное состояние проекта, потому что реальное состояние
  (Strategy/Production Plan/Content items) она не трогает напрямую.
- Будущие источники (ещё один внешний инструмент, другой AI-провайдер)
  добавляются как ещё одно значение `contentItems.source` и, при
  необходимости, ещё один тонкий MCP/Action wrapper над той же парой
  `ensureContentForAsset`/`requestMediaProduction` — никогда не как
  отдельный домен.
