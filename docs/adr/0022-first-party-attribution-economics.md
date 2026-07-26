# ADR 0022: First-party Attribution Core и проверяемая экономика

- Статус: принят
- Дата: 2026-07-26
- Фаза: 7 — Attribution и Economics

## Контекст

Legacy-модуль `ubt_os/utils/attribution.py` и `revenue_events` обслуживают
существующие сценарии и зависят от Keitaro. Замена этих компонентов на месте
создала бы опасный big-bang rollout. При этом собственные tracking links,
прямые лиды и расчёт себестоимости должны продолжать работать, даже если
внешний трекер временно недоступен или вообще не установлен.

Нужно различать:

- факт клика и его privacy-safe технические признаки;
- неизменяемое событие конверсии и текущий бизнес-статус;
- результат собственной атрибуции и attribution, сообщённый источником;
- начисление, оплату и reversal;
- первичный cost event и его распределение по проекту/креативу;
- оценку провайдера и фактическую стоимость операции.

## Решение

Миграция 22 аддитивно вводит отдельный bounded context:

- доменные группы риска, tracking links и rate buckets;
- append-only клики, конверсии, результаты атрибуции, payouts и direct leads;
- versioned definitions событий;
- provider catalog, benchmarks, exchange-rate snapshots и cost events;
- периодические economics snapshots и отчётную RPC.

Legacy-таблицы, Keitaro-клиент и текущие publisher-модули не изменяются.

### Tracking

Публичный маршрут `/r/{slug}`:

1. находит активную пару `hostname + slug`;
2. преобразует адрес клиента, User-Agent, attribution key и dedupe key в
   namespace-separated HMAC-SHA256;
3. не сохраняет исходные IP, User-Agent, contact reference и keyword;
4. исключает test/bot/internal clicks из qualified attribution;
5. применяет per-link/per-fingerprint rate limit;
6. добавляет публичный `ubt_click_id` и только явно разрешённые subid;
7. отвечает `307`, `no-store`, `no-referrer`, `noindex`.

Доверие к `X-Forwarded-For` выключено по умолчанию и включается только за
проверенным reverse proxy.

### Conversion и direct leads

Canonical statuses: `pending`, `qualified`, `approved`, `paid`, `rejected`,
`cancelled`, `reversed`. Изменение статуса создаёт новое immutable событие с
`supersedes_id`; reversal возможен только после подтверждённого paid payout и
создаёт отдельный debit.

Модель v1 — deterministic Last Qualified Click. Она:

- использует explicit qualified click или последний qualified click по HMAC;
- соблюдает attribution window;
- исключает test/bot/internal;
- сохраняет source-reported attribution отдельно;
- отмечает `source_conflict`, не переписывая собственный результат;
- честно возвращает `attribution_unknown`, если доказательств нет.

Signed postback использует timestamp + nonce + method/path/body HMAC и
атомарную replay reservation. Дополнительно источник должен входить в
`ATTRIBUTION_SOURCE_KEYS`. Bearer token не заменяет signed postback.

Direct leads поддерживают Telegram, form, webhook, tracked landing и manual.
Сырые контакты и keywords хэшируются на API-границе.

### Economics и provider routing

`cost_events` хранит operation, units, provider, amount/currency, exchange-rate
snapshot и lineage до campaign/action/job/master/revision. Первичный cost
никогда не смешивается с allocation; сумма allocations не может превышать
source event. Server OPEX и ручное время владельца не распределяются
автоматически.

Provider router выбирает минимальный достаточный тариф только среди healthy
`STABLE` (или явно разрешённых `CANARY`) кандидатов, удовлетворяющих format,
quality, success rate, latency, limit, currency и budget. Дорогая операция
возвращает `approval_required`, а не запускается молча.

Отчёт показывает clicks, текущие conversion statuses, coverage, revenue,
cost, net, creative-level cost, пропущенные валюты и confidence. Денежные
значения хранятся как `NUMERIC`; конвертация использует сохранённый snapshot,
а не текущий курс.

## Безопасность

- `ATTRIBUTION_V7=false` скрывает весь новый API и публичный redirect.
- При включённом флаге обязателен отдельный `ATTRIBUTION_HASH_KEY` длиной не
  менее 32 символов.
- HMAC key и webhook secret не возвращаются API и не входят в git.
- Browser mutation требует dashboard session, trusted origin, workspace role
  и idempotency key.
- SECURITY DEFINER RPC закрыты от `PUBLIC`; доступ выдаётся только
  `service_role`.
- RLS изолирует чтение по workspace, а event tables защищены append-only
  trigger.
- Неизвестный source adapter и незарегистрированный provider fail closed.

## Rollout

1. Оставить `ATTRIBUTION_V7=false`.
2. Проверить зашифрованный off-host backup и применить migration 22.
3. Развернуть API с новым hash key, но с выключенным флагом.
4. Настроить один TLS tracking domain и один разрешённый source adapter.
5. Пройти canary link → click → pending → paid → reversed и direct lead.
6. Сверить отчёт с source payout и provider invoices.
7. Включить один белый pilot workspace; расширять только после gate.

## Rollback

Runtime rollback — вернуть `ATTRIBUTION_V7=false` и пересоздать API. Новые
redirect/postback/dashboard routes исчезнут, а история останется в PostgreSQL.
Legacy attribution и Keitaro продолжат работать независимо.

Schema compensation разрешена только пока все 14 таблиц Phase 7 пусты. После
первого rate bucket, click, conversion, lead, provider, cost или snapshot SQL
guard откажется удалять схему.

## Последствия

- проект получает собственный минимальный attribution/economics слой без
  обязательного внешнего трекера;
- attribution остаётся объяснимой и воспроизводимой;
- reversals и расходы не переписывают историю;
- raw personal/technical identifiers не попадают в canonical tables;
- multi-touch и автоматическое распределение общего OPEX сознательно
  отложены до появления проверенных данных.
