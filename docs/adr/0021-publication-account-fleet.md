# ADR 0021: Подтверждаемая публикация и отдельный Account Fleet

- Статус: принят
- Дата: 2026-07-26
- Фаза: 6 — Publication и Account Fleet

## Контекст

Legacy-таблица `accounts`, `publications`, Publer-клиент и native-клиенты
обслуживают действующие сценарии. Их ответы неоднородны: некоторые платформы
возвращают идентификатор асинхронной заявки, который нельзя считать
идентификатором опубликованного поста. Замена legacy-модели на месте создала бы
небезопасный rollout и смешала бы старые статусы с новой state machine.

## Решение

Миграция 21 аддитивно вводит:

- `platform_connections` с reference на секрет, capabilities и честным maturity;
- `fleet_accounts` рядом с legacy `accounts`;
- календарь с daily cap, минимальным интервалом и детерминированным stagger;
- `publication_jobs`, связанные с durable `jobs`;
- append-only попытки, подтверждённые platform posts и снимки метрик;
- health events и alerts для автоматической паузы.

Имя `fleet_accounts` выбрано сознательно: legacy `accounts` не переименовывается,
не удаляется и не получает несовместимые ограничения.

PublicationAdapter задаёт единую границу `validate_connection`,
`fetch_capabilities`, `create_draft`, `schedule`, `publish`, `fetch_status`,
`fetch_post_id`, `cancel`, `fetch_metrics`, `refresh_credentials` и
`normalize_error`. Реестр адаптеров закрыт по умолчанию: наличие старого клиента
в коде не означает готовность `STABLE`.

Публикация проходит состояния draft/scheduled/queued/publishing/processing и
становится `published` только после отдельного подтверждения с реальным
`platform_post_id`. `remote_request_id` хранится отдельно и никогда не выполняет
роль post ID. Provider response сохраняется только как ограниченный
несекретный snapshot.

## Безопасность

- `PUBLICATION_V6=false` скрывает API и останавливает worker.
- Новая интеграция стартует только как `EXPERIMENTAL` или `CANARY`.
- Approval требует capability `idempotent_publish`.
- Worker не импортирует и не регистрирует legacy-публикаторы автоматически.
- Per-account concurrency, daily cap, интервал и stagger не допускают
  неконтролируемую синхронную массовую публикацию.
- Повторные ошибки уменьшают health, переводят аккаунт в `paused`, создают
  durable alert и вызывают Telegram sender.
- Автоматический обход блокировок и создание замещающего аккаунта отсутствуют.
- RLS изолирует чтение по workspace; запись идёт через SECURITY DEFINER RPC.

## Rollout

1. Оставить `PUBLICATION_V6=false`.
2. Проверить зашифрованный off-host backup и применить migration 21.
3. Развернуть API и worker без зарегистрированных production-адаптеров.
4. Зарегистрировать один явно выбранный CANARY-адаптер с idempotent publish.
5. Пройти canary: async request → poll → real post ID, повтор запроса, retry,
   auto-pause и Telegram alert.
6. Расширять аккаунты и платформы по одной; `STABLE` требует отдельного
   подтверждения и evidence.

## Rollback

Runtime rollback — вернуть `PUBLICATION_V6=false` и пересоздать API/worker.
История, remote request IDs, platform post IDs, попытки и alerts остаются в
PostgreSQL.

Schema compensation разрешена только до появления любой строки Phase 6.
Rollback SQL откажется удалять таблицы с историей и никогда не затрагивает
legacy `accounts`, `publications`, `direct_publish_accounts` или существующие
publisher-модули.

## Последствия

- асинхронное принятие запроса больше не выдаётся за опубликованный пост;
- повтор запроса защищён API- и platform-level idempotency;
- retry, dead letter, ручное повторение и response snapshots наблюдаемы;
- legacy продолжает работать независимо до отдельного решения о миграции;
- каждый реальный provider adapter требует самостоятельной реализации и
  canary-подтверждения, а не декларативного статуса.
