# ADR 0025: Контролируемое расширение и SaaS hardening

## Контекст

После Phase 9 у UBT OS есть канонический контур проекта, оркестрация,
контент, подтверждённые публикации, first-party attribution, экономика,
Dashboard/Telegram и два evidence-backed белых пилота. Следующая фаза должна
расширить продукт, не выдавая наличие клиента в legacy-коде за готовую
production-интеграцию и не включая публичный SaaS раньше security gate.

## Решение

### Платформы и maturity

`platform_capability_catalog` является честным реестром возможностей:
`EXPERIMENTAL`, `CANARY`, `STABLE`, `DEGRADED` или `DISABLED`. Наличие
legacy-клиента не означает `STABLE`.

- TikTok, YouTube, Instagram, Facebook и Pinterest начинаются с `CANARY`;
- Threads, X (внутренний key `twitter`) и LinkedIn доступны только в `shadow`;
- Telegram, VK, Дзен и Rutube остаются experimental/planned;
- полный режим `enabled` разрешён только для `STABLE` с live-write;
- каждый workspace получает собственный профиль, risk allowlist и дневной
  лимит публикаций.

Расширение начинается с shadow-readiness и одного canary workspace. Статус
меняется только после реальных credential, post ID, метрик, наблюдаемости и
успешного rollback rehearsal.

### Domain groups и профили риска

`domain_groups` закрепляет ровно один risk class за `group_key`. Белые,
experimental, high-risk и custom-tenant домены не смешиваются. Существующие
tracking domains импортируются как derived metadata; конфликтующая история
блокирует migration preflight.

High-risk не означает обход правил платформ. Такой профиль:

- создаёт только owner с подтверждением `HIGH_RISK_PROFILE_APPROVED`;
- требует ручного approval;
- ограничен `L0_ADVISORY` или `L1_APPROVED_RUNBOOK`;
- ограничен пятью публикациями в день;
- обязан запрещать `account_farming`, `ban_circumvention` и `cloaking`;
- может стать canary/active только на отдельной active domain group и
  разрешённых canary-платформах.

### Staff UI

Owner/admin управляют участниками по неизменяемому Supabase Auth UUID.
Owner нельзя изменить или удалить этим API, пользователь не может менять
собственный доступ, а admin не может назначать или изменять другого admin.
Email-invite, публичная регистрация и автоматическое создание Auth user не
добавляются.

### Usage metering и будущие тарифы

`usage_meter_events` — append-only журнал подписанных server-side событий.
`source_key` находится в подписанном body и обязан совпадать с adapter header.
Сырой source reference заменяется HMAC до записи и аудита. Idempotency
защищает от двойного учёта, а существующие `usage_quotas` задают лимиты по
workspace.

Тарифы Private, Team и Scale — только `future_preview`. В схеме отсутствуют
цены, checkout и subscription state; ограничение базы требует
`billing_enabled=false`.

Дополнительные модели монетизации добавляются в существующий каталог:
Hybrid, Usage Based, License, Rental и Donation. Legacy-модели и workflow
остаются на месте.

### SaaS hardening

Assessment фиксирует append-only snapshot технических проверок: owner,
quota, RLS, разделение domain risk, maturity, high-risk boundaries,
backup/restore evidence и два белых canary.

Даже при статусе `hardened` `public_launch_allowed=false`. Обязательными
blockers остаются:

- публичная регистрация вне текущего релиза;
- production billing вне текущего релиза;
- внешний security probe на production perimeter.

## Последствия

Phase 10 расширяет control plane аддитивно и не переписывает проект.
Legacy-таблицы, клиенты и данные Phase 2–9 сохраняются. Runtime rollback
выполняется флагом `EXPANSION_V10=false`; schema compensation разрешена
только до появления Phase 10 history.
