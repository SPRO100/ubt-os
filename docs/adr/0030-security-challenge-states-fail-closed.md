# ADR 0030: Security/challenge-состояния никогда не READY

- Статус: принят и частично реализован
- Дата: 2026-08-26

## Контекст

Реальный инцидент (2026-08-26): импортированная Instagram-сессия может
попасть на `/accounts/scraping_warning/` — anti-automation challenge
Instagram, а не обычный logged-out state. UBT-OS не проектирует и не
реализует обход Instagram security/anti-automation механизмов ни при каких
обстоятельствах.

## Решение

1. Любое anti-automation/challenge/checkpoint состояние платформы — это
   отдельный, first-class статус аккаунта, никогда не `READY` и никогда не
   молча приравненное к обычному `NEEDS_LOGIN`.
2. Такой аккаунт: не publication-eligible; требует operator attention; не
   должен автоматически и бесконечно retry'иться.
3. Решение этого состояния — это ручное действие оператора (законный
   Instagram-flow), никогда автоматизированный обход.

## Фактический статус реализации (проверено по коду 2026-08-26)

- `AutoSocial` (`src/importers/instagram-verify.js`, коммит `9a3af8f`)
  уже распознаёт gate `scraping_warning` по URL и тексту страницы и
  возвращает `{ active: false, challenge: true, code:
  "instagram_scraping_warning" }`, вместо форсированной повторной
  навигации на уже показанный challenge.
- `CHALLENGE_REQUIRED` как статус сессии добавлен в
  `account-manager.js` (`SESSION_STATUS_VALUES`) и в
  `session-check.js` (ручная "Check session"), и в
  `pipeline.js#updateExistingAccountSession` (путь "Update Session").
- **Обнаруженный пробел (не исправлялся в рамках этой задачи):**
  `pipeline.js#processRecord` — основной путь для СВЕЖЕГО импорта
  аккаунта — не проверяет `result.challenge` (строка ~423 на момент
  аудита) и на challenge-gate вернёт `NEEDS_LOGIN`, а не
  `CHALLENGE_REQUIRED`. Только путь "Update Session" уже приведён к
  этому ADR полностью.
- `content-os`'s `SessionStatus` TypeScript-тип
  (`src/server/integrations/autosocial.ts`) ещё не включает
  `"challenge_required"` — контракт между `content-os` и `AutoSocial`
  для этого статуса рассинхронизирован.

Статус: **PARTIAL**. См. `README.md`, раздел "Current Milestone" и
"Drift/Risks" в итоговом отчёте checkpoint-сессии 2026-08-26 для точных
файлов/строк. Исправление НЕ входит в объём этой задачи (documentation-
only checkpoint).
