# Rollout Content 3.0 Phase 5

## Предварительные условия

- security gates Phase 1 и canary Phase 2–4 зелёные;
- миграции 16–19 применены;
- `DOMAIN_V2=true`, `ORCHESTRATOR_V3=true`,
  `PROJECT_BRAIN_V4=true`, `CONTENT_V3=false`;
- существует проверенный шифрованный off-host backup с checksum manifest;
- пилотный workspace/project не содержит production-публикаций.

## Применение

```bash
export DATABASE_URL='postgresql://...'
export PHASE5_BACKUP_MANIFEST='/secure/path/backup.sha256'
export CONTENT_V3=false
bash scripts/apply-phase5-content-v3-migration.sh
```

Разверните API с `CONTENT_V3=false`.

## Canary

На одноразовом workspace/project:

1. Создайте version 1 brand и virtual persona; убедитесь, что новая версия
   требует `supersedes_id`, а прошлую строку нельзя изменить.
2. Создайте supported claim с evidence, unsupported claim с безопасной
   заменой и unsupported claim без замены.
3. Создайте blueprint, master и три revisions. Ожидаемые статусы:
   `passed`, `rewrite_required`, `blocked`.
4. Попробуйте изменить revision через `UPDATE` и подтвердите отказ.
5. Попробуйте создать platform variant из непрошедшей revision и подтвердите
   отказ.
6. Для прошедшей revision создайте variants двух платформ с обязательными
   disclosures.
7. Создайте минимум две account editions. Проверьте parent links,
   `changed_elements`, similarity score и reuse policy.
8. Убедитесь, что `technical_only=true`, пустая account-specific адаптация и
   нарушенный порог `FULL_UNIQUE_REQUIRED` отклоняются.
9. Создайте A/B experiment и подтвердите, что вариант с двумя изменёнными
   полями отклоняется.
10. Убедитесь, что conclusion до минимальной выборки/бюджета отклоняется, а
    явное человеческое решение и critical anomaly записываются как отдельные
    основания.
11. Запишите исходную стоимость и allocations. Подтвердите, что сумма
    allocations не превышает источник.
12. Получите lineage master и проверьте blueprint, revisions, platform
    variants, account editions и cost events.
13. Подтвердите, что другой workspace и `anon` не читают ни одну таблицу
    Phase 5.

## Включение

```bash
export CONTENT_V3=true
docker compose up -d --force-recreate api
```

Сначала включите пилотный workspace. Наблюдайте:

- долю `passed`, `rewrite_required` и `blocked`;
- причины claim/disclosure отказов;
- число revisions на master;
- similarity score и соблюдение reuse policy;
- незавершённые эксперименты и их пороги;
- стоимость master/revision/variant/edition и ошибки allocation;
- tenant/RLS отказы и security audit events.

## Runtime rollback

```bash
export CONTENT_V3=false
docker compose up -d --force-recreate api
```

Новые маршруты станут недоступны. Не удаляйте blueprints, revisions, claims,
evidence, experiments, cost events и audit events.

## Empty-only schema compensation

Только до появления любой строки Phase 5:

```bash
export CONTENT_V3=false
export CONFIRM_PHASE5_ROLLBACK=drop-empty-phase5-content-v3
bash scripts/rollback-phase5-content-v3-migration.sh
```

SQL guard откажется удалять схему, если уже существует история Phase 5.
