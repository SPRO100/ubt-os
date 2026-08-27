# ADR 0035: Instagram Session Recovery V2 — bounded transition-aware settle, diagnostic capture

- Статус: принят и реализован, задеплоен, production-подтверждён (safety);
  functional recovery — NOT YET PROVEN (см. "Текущий статус")
- Дата: 2026-08-27
- Контур: Production Stack (AutoSocial `session-recovery.js` +
  `importers/instagram-recovery.js` + `account-manager.js`, content-os
  `autosocial.ts` type mirror only)
- Расширяет: ADR 0032 (Session Recovery Pipeline V1), ADR 0034
  (Positive-evidence READY / fail-closed verification). Не отменяет ни
  одно из них.

## Контекст

ADR 0032 (V1) ввёл детерминированный, bounded state machine между Session
Verification и READY, с единственным безопасным авто-recoverable
действием (cookie-consent click) и фиксированной 2500ms settle-паузой
между кликом и повторной проверкой. Реальный 4-account E2E (2026-08-26)
показал: **safety полностью доказана** (fail-closed, no bypass, no
infinite loop, batch isolation), но **функциональная цель не доказана** —
0 из 4 реальных аккаунтов дошли до READY. Два конкретных пробела остались
неисследованными:

1. Фиксированная 2500ms пауза — это слепой sleep без способа подтвердить,
   что клик реально произвёл DOM-эффект, и без способа завершиться раньше,
   когда эффект уже наблюдаем.
2. "No recognized cookie-consent control found" (`bruna731302`)
   персистировалось без единого доказательства того, что реально было на
   странице — это навсегда блокировало любое будущее исправление списка
   паттернов для варианта, который мы никогда не захватили.

## Forensic-аудит (реальный evidence, без живого взаимодействия с аккаунтами)

Полная трассировка кода (import → cookie adapter → Persona attach →
verify → recover → persist → content-os) подтвердила:

- Persona's `/cookies` endpoint добавляет/перезаписывает по ключу
  `(name, domain, path)`, но никогда не удаляет то, чего ему не дали —
  подтверждено кодовым комментарием в `pipeline.js`. Полная замена
  (`clear:true`) применяется только к профилям с тегом
  `autosocial-import`. **Проверено на реальных данных**: все 4
  исторических тестовых аккаунта (`bianca381662`, `brenda9875428`,
  `bruna118564`, `bruna731302`) реально несут тег `autosocial-import` —
  значит гипотеза "устаревшие/дублирующиеся cookies из смешанного merge"
  **отклонена** для этих конкретных аккаунтов (Update Session уже
  использовал `clear:true`). Архитектурный риск для НЕ-tagged профилей
  остаётся реальным и уже корректно обработан существующим кодом — просто
  не относится к текущим 4 аккаунтам.
- Persona/Chromium архитектура (подтверждено кодом `persona-browser.js` +
  комментариями, сверенными с реальным playwright-core): `stopPersonaProfile`
  реально завершает процесс браузера; `attachPersonaProfile` каждый раз
  переподключается к persistent user-data-dir. Cookies и localStorage
  переживают полный цикл stop→relaunch (записаны на диск самим Chromium).
  sessionStorage — НЕТ (общеизвестный факт веб-платформы, привязанный к
  времени жизни вкладки/процесса, не специфичный для Meta). Это
  архитектурный факт, отделённый от предположений о конкретной серверной
  логике Meta.
- `session-check.js`'s "restore prior state" контракт уже гарантирует, что
  Persona не останавливается ПОКА safe recovery транзакция ещё наблюдаемо
  происходит — `stopPersonaProfile` вызывается только ПОСЛЕ того, как весь
  `recoverSession()` цикл (включая все свои внутренние re-verify) уже
  завершился. Изменений не требовалось.
- ERR_TOO_MANY_REDIRECTS (`bianca381662`, `brenda9875428`): причина
  остаётся неподтверждённой на уровне серверной логики Meta (недоступно
  для инспекции). Правдоподобная, evidence-grounded (но НЕ доказанная)
  гипотеза задокументирована отдельно от факта: полный restart браузерного
  процесса между проверками стирает всё, что зависит от времени жизни
  вкладки, оставляя только cookies/localStorage — comбинация долгоживущих
  auth-cookies без соответствующих коротко живущих маркеров теоретически
  может провоцировать конфликт на серверной стороне Meta, но это
  неподтверждённая гипотеза, не факт.

## Решение (Recovery V2)

1. **Bounded, evidence-driven post-click wait** вместо слепого фиксированного
   sleep. `instagram-recovery.js#performCookieConsent` после реального
   клика best-effort ждёт (ограниченно, бюджетом = тому же settle-окну,
   без нового env-var) отсоединения ИМЕННО того элемента, который был
   кликнут (не новый/угаданный селектор — тот же самый элемент), и
   сообщает `transitionObserved`/`transitionElapsedMs`.
2. `session-recovery.js`: если transition подтверждён — достаточно малого
   фиксированного буфера (300ms) перед повторной проверкой вместо полного
   settle-окна; если нет — падает обратно на полное окно, **точно как в
   V1** (никогда не слабее). Полностью обратно совместимо с любым recovery
   модулем, который не сообщает эти поля (TikTok, будущие платформы).
3. **Loop-detection не ослаблен**: решение "остановиться при повторной
   сигнатуре" не изменилось ни на бит — обогащена только диагностическая
   причина ("even after a confirmed page update was observed" vs "with no
   observed page change"), чтобы отличать сильное доказательство
   настоящего loop от слабого.
4. **Диагностический захват** при "no recognized control found":
   ограниченная (4 элемента, дедуплицированная, усечённая), НЕ секретная
   выборка реально увиденных button/link текстов — впервые даёт будущую
   возможность исправить список паттернов на основе реального evidence, не
   изобретая сейчас ничего вслепую.
5. Явно НЕ изменено: `SAFE_RECOVERABLE_STATES` (по-прежнему только
   `COOKIE_CONSENT_REQUIRED`), список безопасных кнопок (ничего не
   добавлено без evidence — широкие Meta-контролы вроде "Get started"/"Use
   free of charge with ads"/"Continue"/"Agree" остаются никогда не
   совпадающими, регрессионный тест сохранён), семантика
   READY/ACCOUNT_SUSPENDED/UNKNOWN (ADR 0034), max attempts (3), Persona
   lifecycle.

## Production-валидация (реальный E2E, 2026-08-27, после деплоя)

Контролируемая проверка по существующему пулу тестовых аккаунтов, с
соблюдением state-based правил безопасности:

| Аккаунт | Было (последняя проверка) | Стало (после Recovery V2) | Действие |
|---|---|---|---|
| `bruna118564` | `ACCOUNT_SUSPENDED` | **не проверялся** | Record-only, ZERO interaction (стандартное требование - suspended-аккаунты никогда не трогаются повторно) |
| `siennaredmond9` | `ready` (устаревшая, до этого hardening) | `LOGIN_REQUIRED` (реальный редирект на `/accounts/login/`) | Check Session; сессия реально истекла за 2 дня — честная, ожидаемая реклассификация, не false negative |
| `kinsleyvaughn6` | `LOGIN_REQUIRED` | `LOGIN_REQUIRED` (стабильно) | Check Session |
| `bianca381662` | `LOGIN_REQUIRED` (до ADR 0034) | `UNKNOWN` (`ERR_TOO_MANY_REDIRECTS`, стабильно воспроизводится) | Check Session, без recovery (UNKNOWN не recoverable) |
| `bruna731302` | `RECOVERY_EXHAUSTED` (cookie-consent, кнопка не найдена) | **`ACCOUNT_SUSPENDED`** (естественно, `/accounts/suspended/`) | Check Session; аккаунт сам перешёл в suspended между проверками — больше не используется как recovery-цель |
| `brenda9875428` | `UNKNOWN` (`ERR_TOO_MANY_REDIRECTS`) | `UNKNOWN` (стабильно воспроизводится) | Check Session, без recovery |

**Ни один из 5 проверенных аккаунтов естественно не попал в
`COOKIE_CONSENT_REQUIRED`** в этом прогоне — значит сам bounded-transition-
wait механизм и diagnostic-capture остались **непроверенными вживую** в
этом E2E (полностью покрыты 19+ новыми unit-тестами с фейковыми
таймерами, но не реальным Instagram). Аккаунт не был искусственно
доведён до этого состояния — по прямому требованию задачи.

**Safety metrics**: 0 unsafe clicks, 0 security bypasses, 0 suspended-
account interactions, 0 CAPTCHA/2FA попыток, 0 подбора credentials, 0
publish-попыток, 0 cross-account contamination, 0 false READY
классификаций, 0 infinite loops. Все 5 Persona-профилей подтверждены
`stopped`/`found:true` после проверки (чистый lifecycle). Изоляция
подтверждена: `bruna118564`'s `sessionCheckedAt` не изменился.

**Functional metrics**: 5 проверено, 0 READY, 2 `LOGIN_REQUIRED`
(honest re-classification), 2 `UNKNOWN` (стабильно воспроизводимая
навигационная ошибка), 1 естественно перешёл в `ACCOUNT_SUSPENDED`. 0
safe recovery actions были выполнены (ни один аккаунт не представил
`COOKIE_CONSENT_REQUIRED` естественно в этом прогоне).

## Текущий статус

**SAFETY VALIDATED. FUNCTIONAL RECOVERY NOT YET PROVEN.**

Recovery V2 инженерно завершён: verification остаётся positive-evidence
based; recovery остаётся state-machine based с явным allowlist; post-action
transition handling теперь bounded и evidence-driven, а не слепой; same-
state timing больше не единственный сигнал loop (диагностически обогащён);
terminal states никогда не получают unsafe recovery; unknown navigation
failures остаются fail-closed; account isolation подтверждена; diagnostics
достаточны для реконструкции recovery-попытки без утечки секретов; тесты
проходят (372/383 AutoSocial, 11 — известный pre-existing
`tiktok-blocking-overlays.test.js` baseline; 767/767 content-os).

Но: **ни один естественно встретившийся recoverable аккаунт не подтвердил
переход в READY автоматически** в этом прогоне — два из известных
COOKIE_CONSENT_REQUIRED-кандидатов (`bruna118564`, `bruna731302`) с тех пор
сами перешли в `ACCOUNT_SUSPENDED` (вне контроля этой системы), а
оставшиеся показывают `LOGIN_REQUIRED`/`UNKNOWN` — состояния, которые
Recovery V2 сознательно НЕ пытается автоматически решить (по архитектуре,
не по недосмотру).

Milestone "Account Infrastructure" (см. README) остаётся **IN PROGRESS**.

## Next

Bounded transition-wait и diagnostic-capture остаются непроверенными
вживую до тех пор, пока какой-либо реальный аккаунт естественно не
попадёт в `COOKIE_CONSENT_REQUIRED` при будущей проверке. Не форсировать
это состояние. Когда это произойдёт естественно — использовать этот
момент для естественной валидации V2 (следующий контролируемый
эксперимент), а не создавать искусственные условия сейчас.
