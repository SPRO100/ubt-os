# Rollout Publication Service и Account Fleet Phase 6

## Предварительные условия

- security gates Phase 1 и canary Phase 2–5 зелёные;
- migrations 16–20 применены;
- `DOMAIN_V2=true`, `ORCHESTRATOR_V3=true`, `PROJECT_BRAIN_V4=true`,
  `CONTENT_V3=true`, `PUBLICATION_V6=false`;
- проверен зашифрованный off-host backup с checksum manifest;
- настроены `TELEGRAM_ALERT_BOT_TOKEN` и `TELEGRAM_ALERT_CHAT_ID`;
- выбран один provider adapter со статусом `CANARY`, поддерживающий
  idempotency и получение реального post ID.

## Применение

```bash
export DATABASE_URL='postgresql://...'
export PHASE6_BACKUP_MANIFEST='/secure/path/backup.sha256'
export PUBLICATION_V6=false
bash scripts/apply-phase6-publication-fleet-migration.sh
```

Разверните API и `publication-worker` с `PUBLICATION_V6=false`. Реестр
адаптеров должен оставаться пустым до явной настройки canary.

## Canary одной платформы

1. Создайте connection со статусом `CANARY`, `connected`, валидным secret
   reference и capability `idempotent_publish=true`.
2. Создайте один активный fleet account с небольшим daily cap и часовым
   интервалом.
3. Зарезервируйте calendar slot. Повторите запрос с тем же idempotency key:
   второй slot появиться не должен.
4. Создайте publication draft только из `passed` revision и соответствующей
   account edition. Повтор того же запроса не должен создать второй job.
5. Одобрите job и убедитесь, что durable job имеет per-account concurrency key.
6. Для асинхронного provider response сохраните `remote_request_id`. Проверьте,
   что состояние `processing`, `confirmed_platform_post_id IS NULL`, а
   `platform_posts` пуст.
7. Выполните poll. Только ответ с реальным platform post ID должен перевести
   job в `published` и создать одну строку `platform_posts`.
8. Повторите provider-вызов с тем же `remote_idempotency_key`: второй пост
   появиться не должен.
9. Смоделируйте retryable rate limit/timeout. Проверьте `retry_wait`, backoff,
   append-only attempt и видимую ошибку в API.
10. Доведите число последовательных ошибок до threshold. Проверьте `paused`,
    health event, durable alert и сообщение Telegram.
11. Проверьте ручной retry после явного восстановления health аккаунта; старый
    dead-letter job должен сохраниться как история.
12. Под ролью другого workspace и `anon` подтвердите отсутствие доступа ко всем
    таблицам Phase 6.

## Включение

```bash
export PUBLICATION_V6=true
docker compose up -d --force-recreate api publication-worker
```

Сначала включите один workspace, одну платформу и один account. Наблюдайте:

- queued/publishing/processing age;
- долю подтверждений с реальным post ID;
- retry_wait/dead_letter и причины;
- daily cap, интервалы и calendar stagger;
- token expiry/refresh и maturity connection;
- auto-pause, alerts и доставку Telegram;
- дубликаты remote idempotency key и platform post ID.

Не повышайте интеграцию до `STABLE`, пока canary evidence не подтверждает
идемпотентность, polling, rate limits, refresh, cancel и metrics.

## Runtime rollback

```bash
export PUBLICATION_V6=false
docker compose up -d --force-recreate api publication-worker
```

Новые маршруты исчезнут, worker перестанет брать jobs. Не удаляйте историю
попыток, request IDs, post IDs, snapshots, health events и alerts. При
необходимости оставьте fleet accounts в `paused`.

## Empty-only schema compensation

Только до появления любой строки Phase 6:

```bash
export PUBLICATION_V6=false
export CONFIRM_PHASE6_ROLLBACK=drop-empty-phase6-publication-fleet
bash scripts/rollback-phase6-publication-fleet-migration.sh
```

SQL guard откажется выполнять компенсацию после появления истории. Legacy
`accounts`, `publications`, `direct_publish_accounts`, Publer и native clients
не удаляются.
