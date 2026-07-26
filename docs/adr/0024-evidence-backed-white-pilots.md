# ADR 0024: Evidence-backed white pilots

## Контекст

Фазы 2–8 уже дают канонические проекты, content lineage, подтверждённые
публикации, first-party tracking, direct lead events, costs и отчёты. Для
пилотов «Туризм» и «Авто из Кореи» не нужна ещё одна воронка. Нужен
проверяемый способ связать существующие объекты и доказать end-to-end
результат без приписывания неизвестной атрибуции.

## Решение

### Профиль пилота

`white_pilot_profiles` связывает один активный project с его market,
campaign, primary conversion definition и tracking link. Tracking link
обязан:

- принадлежать тому же workspace/project;
- иметь risk class `white_general`;
- быть активным;
- ссылаться на publication job.

Тип профиля определяет primary event:

- `tourism` → `INBOUND_MESSAGE_RECEIVED`;
- `korea_auto` → `APPLICATION_RECEIVED`.

### Capture

`ingest_white_pilot_lead_v9` использует существующий append-only
`lead_events` и `ingest_lead_v7`. Form, Telegram bot, webhook и tracked
landing приходят только через replay-safe signed adapter. Manual assignment
доступен через cookie-authenticated Dashboard API.

Сырые contact reference и keyword преобразуются в HMAC до RPC. Click может
отсутствовать: тогда `attribution_unknown` сохраняется честно. Для
`tracked_landing` click обязателен, а click другого tracking link отклоняется.

Optional statuses создают новые события lineage:

- tourism: `qualified`, `non_target`, `offer_sent`, `booked`, `lost`,
  `commission_received`;
- korea auto: `contacted`, `qualified`, `quote_sent`, `offer_accepted`,
  `deposit_received`, `completed`, `lost`.

### Отчёты и экономика

Phase 8 report сначала генерируется неизменённым. При
`WHITE_PILOTS_V9=true` он затем идемпотентно дополняется:

- total/attributed/unknown direct leads;
- direct lead coverage;
- current status distribution;
- cost per lead отдельно по каждой валюте.

Такой порядок сохраняет runtime rollback: выключение Phase 9 возвращает
исходное поведение report worker без компенсации данных.

### Canary evidence

`evaluate_white_pilot_v9` фиксирует append-only snapshot и проходит только
при наличии:

- активной project/market/campaign цепочки;
- real platform post ID;
- attributed lead от click этого tracking link;
- честных total/attributed/unknown;
- generated daily и weekly reports с direct lead metrics;
- cost event и CPL по валютам;
- прошедшего backup/restore rehearsal.

Program gate зелёный только когда последние canary runs обоих типов прошли.

### Backup/restore

Rehearsal выполняется в отдельной заранее созданной пустой БД. Скрипт не
создаёт и не удаляет базы, не изменяет source, проверяет checksum, row counts
и FORCE RLS. В БД записывается только безопасная evidence-сводка, без URL и
credential.

## Rollout

1. Применить migration 24 при `WHITE_PILOTS_V9=false`.
2. Настроить tourism profile и включить canary для одного проекта.
3. Пройти capture/publication/report/backup gate.
4. Повторить для korea auto.
5. Расширение разрешено только после `two_end_to_end_canaries=true`.

## Rollback

Runtime rollback — `WHITE_PILOTS_V9=false`. Existing Phase 2–8 продолжает
работать. Schema compensation допустима только до появления любого profile,
rehearsal или canary evidence.
