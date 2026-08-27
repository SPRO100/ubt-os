# ADR 0034: Positive-evidence READY, fail-closed unknown/navigation-error verification

- Статус: принят и реализован, задеплоен, подтверждён живой production
  проверкой
- Дата: 2026-08-27
- Контур: Production Stack (AutoSocial `instagram-verify.js` +
  `session-recovery.js` + `account-manager.js`, content-os
  `autosocial.ts`/`status-format.ts`/`publish-readiness.service.ts`)

## Контекст

Два реальных production-инцидента в один день (2026-08-27), оба —
проявления одной архитектурной проблемы в `instagram-verify.js`
("default-open": "не нашли известную проблему → READY/LOGIN_REQUIRED" без
позитивного доказательства):

1. **`bruna118564`** — контролируемый recovery-эксперимент навигировал на
   реальную, полностью отрендеренную страницу
   `https://www.instagram.com/accounts/suspended/?next=...` (Instagram
   enforcement/suspension). Ни один известный gate её не распознал →
   классификатор упал в default `active:true, state:READY`. Это
   safety-critical false positive: аккаунт, реально заблокированный
   Instagram, мог быть признан publish-ready.
2. **`brenda9875428`** — тот же прогон получил `net::ERR_TOO_MANY_REDIRECTS`
   на первом `page.goto()`, ещё до того как появилась любая страница для
   классификации (`finalUrl=about:blank`). Legacy exception-fallback
   безусловно присвоил `LOGIN_REQUIRED`, хотя login page фактически не
   была ни увидена, ни доказана.

Оба случая задокументированы предыдущими controlled experiment отчётами
этой же сессии (см. content-os/AutoSocial git history, 2026-08-27).

## Решение

1. **READY требует позитивного доказательства**, а не просто отсутствия
   известной проблемы. `verifyInstagramSession` теперь ORит два
   независимых сигнала — уже существующий `<nav>` authenticated-shell
   маркер И/ИЛИ подтверждённое совпадение identity (собственный username
   найден среди internal-ссылок страницы). Ни один сигнал не является
   обязательным поодиночке (защита от хрупкого single-selector false
   negative), но отсутствие ОБОИХ больше не означает READY.
2. Новое terminal-состояние **`ACCOUNT_SUSPENDED`**: URL-gate на реально
   наблюдённый `/accounts/suspended/` (без придуманного text-паттерна —
   его у нас нет из реальных данных). Не recoverable, никогда не
   auto-retry, наружу маппится в существующий coarse `challenge_required`
   (уже fail-closed везде, где используется).
3. Новое состояние **`UNKNOWN`**: честный fail-closed результат, когда
   (a) ни один gate не совпал и ни одного позитивного доказательства нет,
   (b) страница ушла с instagram.com без объяснения, или (c) сам
   `page.goto()`/навигация выбросили исключение (включая
   `ERR_TOO_MANY_REDIRECTS`). Ни один из этих трёх случаев больше не
   выдаёт `LOGIN_REQUIRED` без реального доказательства login-страницы.
   Маппится в существующий coarse `unknown`.
4. **Defense in depth** на границе с content-os:
   `publish-readiness.service.ts#checkAutoSocialReadiness` получил
   позитивный fail-closed backstop (`if (sessionStatus !== "ready")
   blocked(...)`) после уже существующих явных веток — так что БУДУЩЕЕ,
   ещё не описанное здесь значение `SessionStatus` тоже никогда молча не
   пройдёт как READY.
5. Ни одно новое состояние не добавлено в
   `instagram-recovery.js#SAFE_RECOVERABLE_STATES` — оба terminal,
   `attemptRecovery` для них никогда не вызывается.

## Production-валидация (реальные аккаунты, не синтетика)

Оба реальных аккаунта, вызвавшие инциденты, перепроверены ПОСЛЕ деплоя
через тот же production Check Session путь:

- `bruna118564`: та же самая реальная страница
  (`/accounts/suspended/?next=...`) теперь классифицируется
  `sessionState=ACCOUNT_SUSPENDED`, `sessionStatus=challenge_required` —
  **больше не READY**. `sessionRecoveryAttempts` подтверждает
  `actionPerformed:false`, `nextAction` явно требует ручного review через
  сам Instagram, никогда не автоматизировано.
- `brenda9875428`: тот же `net::ERR_TOO_MANY_REDIRECTS`
  теперь классифицируется `sessionState=UNKNOWN`,
  `sessionStatus=unknown` — **больше не выдаётся как `LOGIN_REQUIRED`**.
- Оба сервиса (`autosocial-dashboard.service`, `content-os.service`)
  оставались healthy, без рестартов/креша, единственный владелец своих
  портов, чистые логи до и после обеих проверок.
- Изоляция подтверждена: остальные Instagram-аккаунты (`kinsleyvaughn6`,
  `siennaredmond9`, `bianca381662`, `bruna731302`) не были затронуты —
  их `sessionCheckedAt` не изменились.
- Dashboard (реальный порт 7652, не dev/temp build) корректно отрендерил
  оба новых состояния отдельными, явно неготовыми (non-READY) badge —
  "Challenge required / Account suspended (Instagram enforcement)" и
  "Unknown / Verification inconclusive" — без изменения layout таблицы.

## Явно НЕ решено этим ADR

Это ADR закрывает КЛАССИФИКАЦИЮ (никогда false READY, никогда
недоказанный LOGIN_REQUIRED). Он **не** решает отдельную, ранее
задокументированную проблему **эффективности recovery-действия**: реальный
клик по "Decline optional cookies" на cookie-consent экране всё ещё не
доводит `COOKIE_CONSENT_REQUIRED`-аккаунты до READY (см. "Current
Milestone" в README, пункт 7, и "Next" — расследование таймінга
click→re-verify остаётся открытым, отдельным шагом). Эти два вопроса
независимы: один про то, ЧТО система утверждает про состояние сессии;
другой — про то, может ли она реально исправить рутинное состояние.

## Текущий статус

**IMPLEMENTED, TESTED (367 AutoSocial + 767 content-os тестов, оба зелёные
кроме 11 pre-existing unrelated `tiktok-blocking-overlays.test.js`),
DEPLOYED (AutoSocial `439dbcd`, content-os `a95cb7b`, оба перезапущены
оператором 2026-08-27), PRODUCTION-VALIDATED** на обоих реальных
инцидентных аккаунтах. Milestone "Account Infrastructure" (см. README)
остаётся IN PROGRESS — эта работа не претендует на его закрытие.
