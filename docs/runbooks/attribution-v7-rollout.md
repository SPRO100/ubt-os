# Rollout Attribution и Economics Phase 7

## Предварительные условия

- security gates Phase 1 и migrations 16–21 зелёные;
- `PUBLICATION_V6=true`, `ATTRIBUTION_V7=false`;
- проверен зашифрованный off-host backup с checksum manifest;
- подготовлен новый случайный `ATTRIBUTION_HASH_KEY` (минимум 32 символа);
- webhook v1 signature и replay store проверены;
- tracking hostname направлен на edge/API, TLS действителен;
- определён один canary source key в `ATTRIBUTION_SOURCE_KEYS`;
- `TRACKING_TRUST_PROXY_HEADERS=true` только если API доступен исключительно
  через доверенный proxy, который перезаписывает forwarding headers.

## Применение migration 22

```bash
export DATABASE_URL='postgresql://...'
export PHASE7_BACKUP_MANIFEST='/secure/path/backup.sha256'
export ATTRIBUTION_V7=false
bash scripts/apply-phase7-attribution-economics-migration.sh
```

Повторное применение migration должно завершиться успешно. До включения флага
`/r/{slug}`, postbacks, tracking-links, costs и reports возвращают 404.

## Canary

1. Создайте `tracking_domain` в нужной risk group со статусом `paused`.
2. Подтвердите DNS и TLS, затем выставьте `tls_verified=true`, `status=active`.
3. Создайте один tracking link. Risk class link должен совпадать с domain.
4. Откройте ссылку один раз и проверьте:
   - ответ `307`;
   - destination содержит `ubt_click_id`;
   - переданы только allowlisted subid;
   - raw IP, User-Agent и attribution key отсутствуют в БД;
   - click qualified, а bot/test/internal — нет.
5. Повторите запрос с тем же request ID: новая строка click не создаётся.
6. Превысьте canary rate limit и получите 429 без redirect.
7. Создайте version 1 conversion definition с primary event проекта.
8. Отправьте replay-safe signed postback `pending`; повтор того же nonce
   отклоняется, повтор с новым nonce и тем же idempotency key возвращает то же
   canonical event.
9. Добавьте `paid` с `supersedes_id`, затем `reversed`. Проверьте credit и
   компенсирующий debit без UPDATE старой истории.
10. Передайте source-reported click, отличный от собственного результата:
    должен появиться `source_conflict`, а оба значения сохраняются.
11. Отправьте direct lead без доказуемого click/keyword: результат должен быть
    `attribution_unknown`.
12. Запишите provider benchmark и creative-level cost с revision lineage.
13. Сформируйте report и snapshot. Сверьте revenue/cost/net, currencies,
    missing events и confidence с исходными документами.
14. Под ролью другого workspace и `anon` подтвердите отсутствие доступа.
15. Убедитесь, что весь цикл работает при недоступном/неустановленном Keitaro.

## Включение

```bash
export ATTRIBUTION_V7=true
export ATTRIBUTION_HASH_KEY='value-from-secret-store'
export ATTRIBUTION_SOURCE_KEYS='canonical.s2s'
docker compose up -d --force-recreate api
```

Сначала включайте один white pilot project и один tracking domain. Наблюдайте:

- redirect latency/error/rate-limit;
- qualified и disqualified clicks;
- postback signature/replay failures;
- duplicate conversion ratio;
- `attribution_unknown` и `source_conflict`;
- pending age, paid/reversed balance;
- costs без base currency или lineage;
- coverage/confidence и расхождение с provider/source statements.

Не повышайте source adapter или provider до `STABLE` без evidence: replay,
идемпотентность, lifecycle/reversal, latency, limits и invoice reconciliation.

## Runtime rollback

```bash
export ATTRIBUTION_V7=false
docker compose up -d --force-recreate api
```

Новые маршруты выключатся немедленно. Не удаляйте clicks, conversions,
payouts, leads, rate snapshots, costs и economics snapshots. При необходимости
переведите tracking domains и links в `paused`; legacy attribution/Keitaro
останутся независимыми.

## Empty-only schema compensation

Только до появления любой строки Phase 7:

```bash
export ATTRIBUTION_V7=false
export CONFIRM_PHASE7_ROLLBACK=drop-empty-phase7-attribution
bash scripts/rollback-phase7-attribution-economics-migration.sh
```

SQL guard проверяет все 14 таблиц, включая rate buckets. После первого
публичного запроса используйте только runtime rollback.
