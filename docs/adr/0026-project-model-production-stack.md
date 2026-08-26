# ADR 0026: Каноническая модель Project для production-стека

- Статус: принят
- Дата: 2026-08-26
- Контур: Production Stack (CONTENT-OS / AutoSocial / Persona Studio)

## Контекст

CONTENT-OS уже использует `projects` как top-level сущность (таблица
`projects` в `src/server/db/schema.ts`, SQLite/Drizzle), и `accounts`
привязаны к проекту. Однако в текущей схеме нет отдельной сущности Offer,
Market, Campaign или Source — оффер нигде не выделен как самостоятельный
объект, поэтому смена оффера физически означает переписывание destination
в самих аккаунтах/публикациях.

Отдельно, в Core-контуре (`ubt_os/`, repository-first track, см.
`docs/adr/0016-phase2-domain-foundation.md`) уже принята и покрыта тестами
существенно более широкая модель: `workspaces`, `projects`, `markets`,
`campaigns`, `sources`, `source_connections`, `offers`. Тот контур
репозиторно завершён, но production readiness там прямо зафиксирован как
**NO-GO** (см. `docs/governance/repository-first-governing-spec.md` и
`docs/completion/final-repository-release-candidate-report-2026-08-12.md`)
и не имеет production runtime на этом хосте.

Это ADR фиксирует целевую модель для system-level roadmap независимо от
того, какой конкретный кодовый контур в итоге её реализует.

## Решение

1. **Project** — основная бизнес-сущность верхнего уровня. Каждый Project
   представляет отдельное направление/связку и владеет: собственной
   Strategy, собственным Production Plan, N аккаунтами Instagram/TikTok/
   YouTube/других платформ, собственным Content pool, Publications,
   Tracking, Analytics, Decisions/Optimization.
2. **Project != Offer.** Оффер — это отдельная сущность, на которую Project
   ссылается, а не то, чем Project жёстко является.
3. **PROJECT → ACTIVE OFFER.** У проекта есть ровно один активный оффер в
   любой момент времени. Смена оффера не требует перестройки аккаунтной
   инфраструктуры проекта (см. ADR 0027).
4. Это совместимо с уже принятой моделью Core-контура (ADR 0016) и
   рассматривается как её нижняя граница/production-эквивалент, а не как
   конкурирующее решение.

## Текущий статус реализации

- Core-контур (`ubt_os/`): модель `projects`/`offers`/`markets`/`campaigns`/
  `sources` существует в коде и репозиторных тестах. **PLANNED/NOT DEPLOYED**
  (production NO-GO, инфраструктура не поднята на этом хосте).
- Production-стек (`content-os`): `projects` существует и активно
  используется; отдельной сущности `Offer` нет. **PARTIAL** — Project
  существует, Offer отсутствует.

Реализация Offer-таблицы в `content-os` не входит в эту задачу
(документационный checkpoint) и не должна начинаться без отдельного
поручения — см. `README.md`, раздел "Do Not Start Yet".
