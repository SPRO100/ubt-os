# ADR 0036: Account lifecycle and supplier-quality measurement

- Статус: принят, additive observability deployed
- Дата: 2026-08-27
- Контур: AutoSocial account import/session state + CONTENT-OS Automation view

## Решение

Импортированный аккаунт остаётся отдельным от его Persona и от
аутентифицированной сессии. Последний результат verifier является
единственным основанием для `READY`; `LOGIN_REQUIRED`, `UNKNOWN`,
`CHALLENGE_REQUIRED` и `ACCOUNT_SUSPENDED` fail-closed. Persona `running`
никогда не означает authenticated.

Начиная с новых импортов, AutoSocial сохраняет только безопасные
операционные метаданные: время импорта, формат и id batch, источник сессии,
время/результат первой проверки, последний READY, failure class/count и
детерминированный fingerprint структуры cookie-набора (имена, домены,
флаги и expiry buckets; значения не используются). Raw credentials остаются
в памяти до обработки или в существующем зашифрованном vault, если он явно
настроен, и не попадают в память проекта, логи или API.

`GET /api/accounts/health` и Automation view дают read-only health projection:
`READY`, `DEGRADED` (stale READY), `LOGIN_REQUIRED`, `UNKNOWN`,
`QUARANTINED`. Срок freshness READY по умолчанию — 24 часа; publish preflight
по-прежнему требует свежей server-side проверки и не использует эту
проекцию как замену verifier.

## Ограничения и следующие измерения

Исторические аккаунты до этого ADR не имеют supplier/batch и first-pass
метаданных; их качество намеренно показывается как `unmeasured`, а не
приписывается поставщику. Для сравнения поставщиков следующий batch должен
сохранять stable supplier id, batch id, first-pass outcome, cookie integrity
metadata и survival checkpoints 24h/72h/7d. Не делать вывод о смене
поставщика по текущей выборке без такого контрольного сравнения.

ADR 0035 (Instagram Session Recovery V2) остаётся отдельным milestone:
safety validated, functional recovery not yet proven.
