# ADR 0032: Deterministic, bounded Session Recovery Pipeline

- Статус: принят и реализован (Instagram cookie-consent path); production
  deploy — PENDING
- Дата: 2026-08-26
- Контур: Production Stack (`AutoSocial`)

## Контекст

Реальный production-результат (2026-08-26, batch update-session на 4
реальных Instagram-аккаунтах): cookies успешно импортированы для всех 4,
но все 4 получили `NEEDS_LOGIN` (session "Invalid"), потому что верификатор
умел различать только "authenticated" vs "не authenticated" — а Instagram
на самом деле показывал разные, принципиально разные по своей природе
экраны: `/consent/?flow=user_cookie_choice_v2` (обычный cookie banner),
`/consent/?flow=ad_free_subscription_blocking_flow` (реальный выбор
подписки уровня аккаунта) и `/accounts/scraping_warning/`
(anti-automation challenge, см. ADR 0030). Классификации одной этой
разницы недостаточно — для операционной автономности при N аккаунтах на N
проектах нужно уметь автоматически проходить безопасные, рутинные
состояния, никогда не трогая security- или policy-чувствительные.

## Решение

1. **Recovery — это state machine, не разбросанные условия.** Закрытый
   набор состояний (см. `AutoSocial`'s `importers/instagram-verify.js`
   `STATES`): `READY`, `COOKIE_CONSENT_REQUIRED`, `PRIVACY_CHOICE_REQUIRED`,
   `SCRAPING_WARNING`, `SECURITY_CHALLENGE`, `TWO_FACTOR_REQUIRED`,
   `CAPTCHA_REQUIRED`, `LOGIN_REQUIRED`, `REDIRECT_LOOP`, `RECOVERY_
   RETRYABLE`, `RECOVERY_EXHAUSTED`, `FAILED`. `SESSION_EXPIRED` определён
   в контракте, но сегодня не отличим от `LOGIN_REQUIRED` по доступному
   Instagram-сигналу — это осознанное, документированное ограничение, а не
   пропуск.
2. **Единственная безопасная авто-recoverable ситуация — cookie-consent.**
   `SAFE_RECOVERABLE_STATES` (`importers/instagram-recovery.js`) содержит
   ровно один элемент — `COOKIE_CONSENT_REQUIRED`. Ни один security- или
   policy-чувствительный статус не имеет соответствующего recovery-действия
   — оркестратор физически не может их тронуть.
3. **Bounded recovery, никогда не infinite loop.** Verify → classify →
   если recoverable — одно детерминированное действие → re-verify → повтор
   только в пределах жёсткого retry budget (по умолчанию 3 verify-вызова).
   Независимая вторая защита: (state, url)-сигнатура, увиденная дважды за
   один прогон, немедленно останавливает выполнение как `REDIRECT_LOOP`,
   даже если бюджет ещё не исчерпан.
4. **Никогда не форсировать `page.goto()` поверх незавершённого flow.**
   Re-verify после recovery-действия инспектирует текущее состояние
   страницы (`skipNavigation: true`), не перезагружает домашнюю страницу.
5. **Privacy/subscription choice — явный policy hook, по умолчанию
   inert.** `getPrivacyChoicePolicy()` читает переменную окружения и
   сообщает, настроена ли политика, но НИЧЕГО не предпринимает на основе
   её значения в этой версии — до отдельного, явно авторизованного решения
   `PRIVACY_CHOICE_REQUIRED` всегда останавливает выполнение.
6. **Полная обратная совместимость.** Платформы без `state`-контракта
   (TikTok) обрабатываются через legacy-совместимый маппинг
   (`session-recovery.js#mapToPipelineStatus/mapToSessionStatus`),
   идентичный старому `active`/`challenge`-based решению — поведение TikTok
   не изменилось.
7. **Один оркестратор, не два.** И bulk-импорт (`pipeline.js`), и ручной
   "Check session" (`session-check.js`) используют один и тот же
   `session-recovery.js#recoverSession`, никогда не дублируют логику.

## Безопасность (расширяет ADR 0030)

- Ни один код-путь не взаимодействует с CAPTCHA, 2FA, account checkpoint
  или Instagram anti-automation challenge — эти состояния классифицируются,
  но не имеют recovery-действия.
- Ни один код-путь не выбирает paid vs free-with-ads или любой другой
  account-wide privacy/subscription выбор автоматически.
- Каждая recovery-попытка персистится (account, platform, persona, state,
  url, action, attempt count, result, reason, timestamp, next action) —
  никогда raw cookie/password/2FA-значение (см. `account-manager.js`'s
  строгий allowlist-санитайзер, тот же паттерн, что уже используется для
  `sessionReason`).

## Фактический статус (проверено 2026-08-26)

- Реализовано, протестировано (28 новых AutoSocial-тестов + 6 новых
  content-os-тестов, полный набор проходит), закоммичено и запушено:
  AutoSocial `81d2eed`, content-os `79e8cbe`.
- **Deploy — PENDING.** `autosocial-dashboard.service` работает под старым
  кодом до рестарта; см. `README.md`, "Current Milestone" для точной
  operator-команды.
- **Controlled 4-account E2E — не выполнен** (заблокирован тем же самым
  deploy-пунктом). Результат будет зафиксирован отдельно после рестарта.
