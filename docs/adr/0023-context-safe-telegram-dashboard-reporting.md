# ADR 0023: Context-safe Telegram, канонические отчёты и Dashboard V3

- Статус: принят
- Дата: 2026-07-26
- Фаза: 8 — Telegram и Dashboard

## Контекст

Legacy Dashboard и точечные Telegram-уведомления продолжают обслуживать
существующий контур. Они не должны становиться новым источником бизнес-состояния
или подтверждать результат только потому, что внешний API принял запрос.

Для единого операторского интерфейса нужны:

- один Telegram-бот с явно видимым workspace/project;
- защита от записи сообщения или approval в другой проект;
- понятные алерты с причиной и рекомендуемым действием;
- daily/weekly/on-demand отчёты с качеством данных;
- Today и Project 360, собранные только сервером;
- безопасный rollout без удаления legacy.

## Решение

Миграция 23 аддитивно вводит `telegram_contexts`,
`telegram_interactions`, `telegram_confirmations`, `reports`,
`report_deliveries` и `integration_health`. Таблица `alerts` получает
необязательные поля dedupe, cause, recommended action и optimistic version.

### Контекст Telegram

Каждое входящее сообщение получает уникальный `update_id`, content hash и
атомарный snapshot:

`telegram_user → auth_user → workspace → project → thread → context_version`.

Обычный текст и snapshot контекста записываются одной SQL-функцией под row
lock. Переключение через `/project` или `/ideas` увеличивает версию. Старое
сообщение сохраняет исходные project/thread IDs и не может «переехать» после
переключения.

Привязка Telegram остаётся server-only. Отозванный binding или membership
fail closed. Секретоподобный текст редактируется до сохранения; исходный текст
представлен только SHA-256 hash для dedupe/audit.

### Критические действия

`/approve <action-id>` не исполняет действие. Бот:

1. проверяет, что action относится к текущему проекту и ждёт approval;
2. показывает workspace/project/action, риск и стоимость;
3. сохраняет только hash короткоживущего confirmation token;
4. `/confirm` проверяет неизменившуюся `context_version`;
5. вызывает существующий `decide_action_v3` в той же транзакции.

После смены контекста challenge недействителен. Replay одного Telegram update
не создаёт второй job.

### Reporting

Report request создаёт `reporting.generate` durable job. Генератор сохраняет:

- публикации и failures;
- account health;
- spend и revenue по валютам без ложного сложения;
- clicks, текущие conversions, pending/confirmed/reversed;
- active anomalies, actions и decisions required;
- platform/source/creative comparisons и experiments;
- coverage, missing events, attribution unknown, sample sufficiency,
  confidence и stop/scale/continue recommendation.

Статус `queued` не считается готовым отчётом. Telegram delivery подтверждается
только реальным `message_id`; ошибки повторяются с backoff и после лимита
создают понятный alert.

### Dashboard

Dashboard V3 получает Today, Project 360, alerts и reports через
cookie-authenticated BFF. Все mutation используют trusted origin,
idempotency key, workspace role и server API. В новом клиенте нет
`localStorage`/`sessionStorage` для бизнес-состояния; hash URL хранит только
UI-навигацию.

Отрицательная динамика не маскируется: направление рассчитывается по
фактическим current/previous значениям.

## Feature flags

- `TELEGRAM_V2=false` — webhook и единый бот скрыты;
- `DASHBOARD_V3=false` — новый server-sourced интерфейс скрыт;
- `VITE_DASHBOARD_V3=false` — production bundle запускает legacy UI.

Флаги независимы для canary, но оба требуют уже проверенный Phase 7 контур.

## Rollout

1. Выключить оба server flags и client flag.
2. Проверить backup manifest, применить migration 23 дважды.
3. Развернуть API и reporting worker с выключенными флагами.
4. Настроить один bot token и отдельный Telegram webhook secret.
5. Пройти context, cross-project, duplicate update и changed-context approval.
6. Включить Telegram для одного owner.
7. Сформировать daily и weekly, сверить quality/economics и delivery ID.
8. Собрать BFF bundle с Dashboard V3 для одного workspace.
9. Расширять только после gate.

## Rollback

Runtime rollback выключает `TELEGRAM_V2`, `DASHBOARD_V3` и
`VITE_DASHBOARD_V3`, затем пересоздаёт API/worker/dashboard. Legacy UI и
старые Telegram senders остаются доступными.

Schema compensation разрешена только пока все новые таблицы пусты и ни один
alert не получил Phase 8 history. После первого контекста, interaction,
report, delivery или health snapshot SQL guard откажется удалять схему.

## Последствия

- контекст сообщения и approval доказуем и воспроизводим;
- Dashboard не становится скрытой базой данных;
- отчёты честно показывают недостаточность sample и missing attribution;
- интеграции и алерты объясняют причину, а не только статус;
- legacy остаётся безопасным runtime fallback.
