# Rollout Telegram V2, Reporting и Dashboard V3

## Предварительные условия

- migrations 15–22 применены, Phase 7 canary зелёный;
- `TELEGRAM_V2=false`, `DASHBOARD_V3=false`,
  `VITE_DASHBOARD_V3=false`;
- off-host backup и checksum manifest проверены;
- один Telegram bot создан, token находится в secret store;
- создан отдельный случайный `TELEGRAM_WEBHOOK_SECRET` длиной 16–256;
- Telegram user связан с активным workspace member;
- production Dashboard работает через BFF/HttpOnly session.

## Применение migration 23

```bash
export DATABASE_URL='postgresql://...'
export PHASE8_BACKUP_MANIFEST='/secure/path/backup.sha256'
export TELEGRAM_V2=false
export DASHBOARD_V3=false
bash scripts/apply-phase8-telegram-dashboard-migration.sh
```

Повторное применение migration должно завершиться успешно. До включения
флагов новые webhook, Today, Project 360, alerts и reports routes отвечают
404.

## Telegram canary

1. Укажите `TELEGRAM_BOT_TOKEN` и `TELEGRAM_WEBHOOK_SECRET` только на сервере.
2. Зарегистрируйте webhook на
   `https://<domain>/api/v1/telegram/webhook` с тем же secret token.
3. Включите `TELEGRAM_V2=true` только для canary deployment.
4. Неверный/пустой `X-Telegram-Bot-Api-Secret-Token` должен давать 401.
5. Непривязанный Telegram user получает только инструкцию, без данных.
6. Выполните `/projects`, затем `/project <uuid>`. Ответ обязан показывать
   workspace и project.
7. Отправьте обычный текст и проверьте одну пару:
   `telegram_interactions + conversation_messages` с одинаковыми
   workspace/thread и сохранённой `context_version`.
8. Переключитесь в другой проект и убедитесь, что первая interaction не
   изменила project/thread.
9. Повторите тот же `update_id`: новые message/action/job не создаются.
10. Передайте `api_key=canary-secret`: секрет отсутствует в message/ответе,
    остаётся только content hash.
11. Для action в `needs_approval` выполните `/approve`. Бот показывает точную
    цель, риск и стоимость, но не запускает job.
12. Смените проект и вызовите `/confirm`: результат `context_changed`.
13. Создайте challenge заново в правильном проекте и подтвердите. Должен
    появиться один approval и один canonical job.

## Reporting canary

1. Выполните `/report daily` и `/report weekly`.
2. Убедитесь, что `queued` не отображается как готовый результат.
3. Reporting worker получает lease, сохраняет payload и завершает generic job.
4. Сверьте publications/failures, accounts, spend, clicks, conversions,
   revenue и alerts с исходными таблицами.
5. Проверьте обязательные quality fields:
   coverage, missing events, attribution unknown, pending vs confirmed,
   sample sufficiency и confidence.
6. Не складывайте разные валюты в один P&L без exchange-rate snapshot.
7. Telegram delivery становится `sent` только после реального provider
   `message_id`.
8. Имитируйте ошибку доставки: retry использует backoff; пятый failure
   создаёт alert с cause и recommended action.

## Dashboard canary

1. Соберите BFF bundle с `VITE_DASHBOARD_V3=true`.
2. Включите server `DASHBOARD_V3=true` для одного workspace.
3. Проверьте 12 разделов: Today, Strategy Lab, Projects, Campaigns, Content,
   Calendar, Accounts, Attribution, Money & Costs, Knowledge, Reports,
   Infrastructure/Admin.
4. Для loading/error/empty должны быть отдельные состояния.
5. Network inspector: чтения идут в `/api/v1/workspaces/...`, mutations
   отправляют cookie, trusted Origin и Idempotency-Key.
6. В bundle нет service key, bot token, webhook secret, Agents/n8n token.
7. В Dashboard V3 нет business state в `localStorage`/`sessionStorage`.
8. Под outsider workspace API и RLS не возвращают данные.
9. Проверьте отрицательный conversion delta: UI показывает снижение, а не
   фиксированную зелёную стрелку.
10. Acknowledge/resolve alert увеличивает version и конфликтует со stale
    expected_version.

## Наблюдение

- invalid Telegram secret и unbound identity;
- duplicate update и context mismatch;
- report queue age/retry/dead-letter;
- Telegram delivery attempts;
- open critical alerts и integration health;
- coverage, unknown attribution, pending age, sample confidence;
- Dashboard 401 refresh, 403 role/origin и server errors.

## Runtime rollback

```bash
export TELEGRAM_V2=false
export DASHBOARD_V3=false
export VITE_DASHBOARD_V3=false
docker compose up -d --force-recreate api reporting-worker
bash scripts/deploy-dashboard.sh
```

Новые маршруты и bot processing выключаются. Сохраните contexts,
interactions, confirmations, reports, deliveries, health и alerts для аудита.
Legacy Dashboard и legacy Telegram alerts не удаляются.

## Empty-only schema compensation

Только до появления Phase 8 history:

```bash
export TELEGRAM_V2=false
export DASHBOARD_V3=false
export CONFIRM_PHASE8_ROLLBACK=drop-empty-phase8-telegram-dashboard
bash scripts/rollback-phase8-telegram-dashboard-migration.sh
```

После первого контекста, interaction, confirmation, report, delivery,
integration-health snapshot или Phase 8 alert используйте только Runtime
rollback.
