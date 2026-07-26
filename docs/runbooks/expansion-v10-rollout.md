# Rollout controlled expansion Phase 10

## Предварительные условия

- migrations 16–24 применены, Phase 9 gate проверен;
- `EXPANSION_V10=false` во всех API, worker и Dashboard deployment;
- свежий off-host backup и checksum manifest подготовлены;
- восстановление backup уже отрепетировано в изолированной пустой базе;
- production credentials находятся только в server secret store;
- owner назначен, trusted origins и user allowlist проверены;
- есть наблюдаемость API/RPC errors, audit, usage, публикаций и RLS rejects.

## Migration 25

```bash
export DATABASE_URL='postgresql://...'
export PHASE10_BACKUP_MANIFEST='/secure/path/backup.sha256'
export EXPANSION_V10=false
bash scripts/apply-phase10-expansion-migration.sh
```

Повторное применение migration должно завершиться успешно. До включения
флага Phase 10 routes отвечают 404, а Dashboard не показывает новый контур.

После миграции проверьте:

1. семь новых таблиц имеют RLS и FORCE RLS;
2. `billing_enabled=false` у всех preview-тарифов;
3. ни одна experimental platform не получила live-write;
4. существующие tracking domain groups не смешивают risk classes;
5. authenticated user видит manager data только как active owner/admin;
6. anon не получает ни catalog, ни workspace data;
7. service usage event идемпотентен и не содержит raw source reference.

## Staged rollout

### Stage 0 — schema dark

Оставьте API и Dashboard flags выключенными. Снимите DB metrics, повторите
RLS probes и убедитесь, что Phase 2–9 работают без изменений.

### Stage 1 — owner/admin control plane

Включите `EXPANSION_V10=true` и `VITE_EXPANSION_V10=true` только в одном
внутреннем workspace. Проверьте:

- staff UI по заранее созданным Supabase Auth UUID;
- owner immutability, self-mutation deny и admin boundaries;
- platform catalog и его фактический maturity;
- future tariffs как непокупаемый preview;
- SaaS assessment остаётся закрытым для public launch.

### Stage 2 — shadow platforms

Создайте workspace profile в `shadow` для Threads, X (`twitter`) или LinkedIn.
Проверьте credential validation, payload generation и observability без
production write. Не переводите платформу в `CANARY` или `STABLE` только
из-за наличия legacy-клиента.

### Stage 3 — domain/risk canary

Создайте отдельные active domain groups. Белый и high-risk traffic никогда
не используют один `group_key` или hostname.

High-risk profile создаёт только owner. Требуются:

- `HIGH_RISK_PROFILE_APPROVED`;
- manual approval;
- autonomy ceiling L0/L1;
- cap не более пяти публикаций в день;
- запрет account farming, ban circumvention и cloaking.

High-risk режим не разрешает обход moderation, маскировку или массовое
создание аккаунтов.

### Stage 4 — usage metering

Настройте `usage_quotas`, затем отправляйте события только replay-safe HMAC
adapter. Подписанный `source_key` в body должен совпасть с
`X-Usage-Source`. Сверьте usage с первичными server logs и повторите тот же
Idempotency-Key: количество не должно удвоиться.

### Stage 5 — wider internal rollout

Расширяйте по одному workspace после стабильного observation window.
Сначала `shadow`, затем `canary`; `enabled` допустим только для каталожного
`STABLE` и после подтверждённых live post ID/metrics/rollback.

## SaaS gate

Запустите assessment из Infrastructure/Admin. `hardened` означает только,
что внутренние технические проверки прошли. Публичный SaaS остаётся
заблокированным до отдельного проекта, включающего:

- external security probe с authenticated/unauthenticated сценариями;
- penetration test production perimeter;
- self-service registration и lifecycle пользователей;
- checkout, payment provider, subscriptions, invoices и reconciliation;
- юридические документы и incident/support process.

## Наблюдение

- частота API 4xx/5xx и RPC conflicts;
- RLS/tenant-boundary rejects;
- staff mutations и security audit;
- usage idempotency conflicts, quota warning/exhausted;
- maturity и live-write расхождения;
- domain group risk conflicts;
- high-risk approval/cap rejects;
- publication success, real post ID и platform rate limits.

## Runtime rollback

```bash
export EXPANSION_V10=false
export VITE_EXPANSION_V10=false
```

Перезапустите API/worker и опубликуйте Dashboard artifact с выключенным
флагом. Phase 2–9 продолжают работать; staff, meter и assessment history
сохраняются для расследования и forward fix.

## Empty-only schema compensation

Допустима только до появления usage/assessment/platform/risk history,
ручных domain groups и использования новых monetization models:

```bash
export DATABASE_URL='postgresql://...'
export EXPANSION_V10=false
export CONFIRM_PHASE10_ROLLBACK=drop-empty-expansion-schema
bash scripts/rollback-phase10-expansion-migration.sh
```

При наличии history SQL обязан остановиться. Не удаляйте её вручную:
используйте runtime rollback, сверку данных и forward migration.

## Restore

При повреждении данных используйте проверенный Phase 9 backup/restore
процесс в новый пустой target, затем примените migration 25 при выключенном
флаге. Никогда не восстанавливайте поверх production и не удаляйте базу
скриптом rollout.
