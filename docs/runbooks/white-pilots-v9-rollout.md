# Rollout белых пилотов Phase 9

## Предварительные условия

- Phase 8 migration и canary зелёные;
- `WHITE_PILOTS_V9=false`;
- off-host backup и checksum manifest проверены;
- отдельный TLS tracking domain с risk class `white_general`;
- production credentials находятся только в server secret store;
- у каждого пилота есть активные project, market и campaign;
- publication подтверждена реальным platform post ID.

## Migration 24

```bash
export DATABASE_URL='postgresql://...'
export PHASE9_BACKUP_MANIFEST='/secure/path/backup.sha256'
export WHITE_PILOTS_V9=false
bash scripts/apply-phase9-white-pilot-migration.sh
```

Повторное применение migration должно быть успешным. До включения флага все
Phase 9 routes отвечают 404.

## Пилот «Туризм»

1. Campaign primary conversion — `INBOUND_MESSAGE_RECEIVED`.
2. Создайте primary conversion definition с тем же event key.
3. Создайте active tracking link, связанный с market, campaign и
   publication job.
4. Настройте profile типа `tourism`, затем переведите его в `canary`.
5. Включите `WHITE_PILOTS_V9=true` только в canary deployment.
6. Отправьте form/Telegram/webhook capture с replay-safe HMAC.
7. Для tracked landing передайте click именно configured tracking link.
8. Generic DM без link/keyword должен остаться `attribution_unknown`.
9. При включённом quality feedback проверьте `qualified` и `non_target`
   как append-only superseding events.

## Пилот «Авто из Кореи»

1. Campaign primary conversion — `APPLICATION_RECEIVED`.
2. Настройте form, bot и webhook adapters в server allowlist.
3. Создайте profile типа `korea_auto` и включите deal status только при
   готовности CRM feedback.
4. Проверьте root application со статусом `received`.
5. Проверьте optional lineage: `contacted`, `qualified`, `quote_sent`,
   `offer_accepted`, `deposit_received`, `completed` или `lost`.
6. Нельзя принять event другого project/campaign/definition или click
   другого tracking link.

## Daily/weekly reports

Для каждого pilot project:

1. Сгенерируйте `daily` и `weekly` report после включения профиля.
2. Проверьте `direct_leads.total`, `attributed`,
   `attribution_unknown` и `coverage`.
3. Проверьте `cost_per_lead_by_currency`; разные валюты не складываются.
4. Telegram summary должен явно показать direct leads, unknown и CPL.
5. Нулевая выборка не должна выглядеть как доказанная 100% coverage.

## Backup/restore rehearsal

Restore target должен быть отдельной заранее созданной пустой БД. Скрипт не
создаёт и не удаляет database:

```bash
export SOURCE_DATABASE_URL='postgresql://source'
export RESTORE_DATABASE_URL='postgresql://isolated-empty-restore'
export PHASE9_BACKUP_DIR='/secure/off-host/phase9'
export CONFIRM_PHASE9_RESTORE_REHEARSAL=restore-into-empty-target
bash scripts/rehearse-phase9-backup-restore.sh
```

Передайте созданный `.evidence.json` через authenticated
`POST /api/v1/workspaces/{workspace_id}/backup-restore-rehearsals`.
Не передавайте database URL или credentials.

## Canary gate

Для каждого проекта вызовите authenticated evaluation endpoint. Run
получает `passed` только если все checks равны true:

- `project_market_campaign`;
- `content_publication_lead`;
- `attribution_coverage_reported`;
- `daily_report`;
- `weekly_report`;
- `costs_and_cost_per_lead`;
- `backup_restore_rehearsal`.

После двух runs проверьте program gate:

```text
tourism_canary_passed=true
korea_auto_canary_passed=true
two_end_to_end_canaries=true
```

Это database canary evidence. Реальные platform/form/bot accounts и
production traffic включаются владельцем отдельно и наблюдаются до
расширения.

## Наблюдение

- HMAC/replay failures и adapter deny;
- lead dedupe conflicts;
- attributed против `attribution_unknown`;
- publication confirmation failures;
- report generation/delivery retries;
- cost events и валюты;
- backup RPO/RTO;
- RLS и cross-project rejects.

## Runtime rollback

```bash
export WHITE_PILOTS_V9=false
```

Перезапустите API и reporting worker. Phase 2–8 остаются активными; profile,
lead, report и canary evidence сохраняются.

## Empty-only schema compensation

Только если все три Phase 9 таблицы пусты:

```bash
export DATABASE_URL='postgresql://...'
export WHITE_PILOTS_V9=false
export CONFIRM_PHASE9_ROLLBACK=drop-empty-white-pilot-schema
bash scripts/rollback-phase9-white-pilot-migration.sh
```

При наличии profile, rehearsal или canary history rollback обязан
остановиться. Используйте runtime rollback и forward fix.
