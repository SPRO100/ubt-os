# Техническое задание для Codex

## UBT‑OS 4.0 — Completion, Integration and Production Commissioning

**Версия документа:** 4.0

**Дата:** 27 июля 2026

**Заказчик и владелец продукта:** Сергей

**Репозиторий:** `SPRO100/ubt-os`

**Базовая ветка:** `main`

**Проверенный HEAD на момент подготовки ТЗ:** `7aed97b1cf9c051a137eb11bf05708fc182816a0`

**Предыдущее мастер‑ТЗ:** `UBT-OS-Codex-Spec-v3.0-2026-07-25.md`

**Статус:** обязательное закрывающее ТЗ на интеграцию, реальные canary и production commissioning

---

# 0. Статус документа и порядок применения

Это ТЗ не отменяет продуктовые решения мастер‑ТЗ UBT‑OS 3.0. Оно:

- устраняет обнаруженный разрыв между «код добавлен в репозиторий» и «функция реально работает»;
- задаёт обязательный порядок соединения уже созданных контуров;
- запрещает засчитывать fixtures, mocks и самостоятельно вставленные строки БД как реальный canary;
- вводит внешний acceptance для оркестратора, Project Brain, контента, публикаций, атрибуции, Telegram и пилотов;
- добавляет согласованные требования к Dashboard V4;
- определяет условия, при которых UBT‑OS можно честно считать готовой для приватного production‑использования.

При противоречии документов:

1. Продуктовые цели и границы продукта берутся из мастер‑ТЗ 3.0.
2. Порядок выполнения, evidence‑gates и критерии фактической готовности берутся из этого ТЗ 4.0.
3. Безопасность всегда трактуется по более строгому требованию.
4. Codex не имеет права самостоятельно ослаблять критерии, объединять фазы или менять их порядок.

## 0.1. Первая обязательная остановка

После получения этого файла Codex выполняет **только Phase C0**.

До отдельного подтверждения Сергея Codex не должен:

- изменять production‑код;
- создавать migration;
- включать feature flags;
- подключать внешние аккаунты;
- использовать реальные credentials;
- создавать следующие фазы;
- объединять PR;
- выполнять deploy.

Разрешение на следующую фазу считается полученным только после явного сообщения владельца:

> Подтверждаю Phase C0. Разрешаю начать Phase C1.

Аналогичное отдельное подтверждение требуется для каждой последующей фазы.

Фразы вроде «продолжай», «делай дальше» или отсутствие ответа не должны
трактоваться как разрешение, если номер следующей фазы не определён однозначно.

---

# 1. Конечный результат

После выполнения этого ТЗ Сергей должен получить не набор изолированных схем и
API, а одну работающую приватную операционную систему, в которой:

1. Сергей обсуждает идею с одним главным оркестратором.
2. Оркестратор понимает текущий workspace, проект, market, GEO, язык и campaign.
3. Новый проект создаётся через согласованный диалог, а не вручную через набор
   несвязанных API.
4. Для проекта фиксируется versioned policy с целями, бюджетом, рисками,
   запрещёнными действиями и уровнем автономности.
5. Project Brain исследует нишу, использует накопленные знания, хранит источники,
   сообщает об уверенности и обновляется каждую ночь.
6. Контент создаётся в канонической цепочке:
   `Blueprint → Master → Revision → Platform Variant → Account Edition`.
7. Claims, evidence, brand/persona, расходы и A/B‑гипотезы сохраняются вместе с
   происхождением результата.
8. Публикация выполняется через реальный зарегистрированный adapter, получает
   настоящий platform post ID и не объявляется успешной раньше подтверждения
   площадки.
9. Tracking links, прямые обращения, заявки, affiliate events и расходы
   связываются с проектом, кампанией, креативом и публикацией.
10. Один Telegram‑бот показывает контекст проекта, решения, alerts, расходы,
    ежедневные и еженедельные отчёты.
11. Критический риск автоматически ставит разрешённую часть работы на паузу и
    уведомляет владельца.
12. Два реальных белых пилота — «Туризм» и «Авто из Кореи» — проходят
    end‑to‑end через внешние системы.
13. Dashboard V4 соответствует утверждённому Orchestrator First‑макету, а
    «Центр прибыли» существует отдельным аналитическим экраном.
14. Система имеет backup/restore, внешний security evidence, наблюдаемость,
    проверенный rollout и rollback.

## 1.1. Что означает «готово»

«Готово» означает одновременно:

- код существует;
- контракты типизированы;
- migration существует, если нужна;
- automated tests зелёные;
- функция связана с предыдущим и следующим этапом бизнес‑цепочки;
- она проверена в staging;
- при наличии внешней интеграции получен реальный ответ внешнего сервиса;
- собран требуемый evidence;
- acceptance‑сценарий пройден;
- rollback проверен;
- владелец принял фазу.

Наличие таблицы, API route, интерфейса, mock‑adapter или зелёного unit‑теста само
по себе не означает завершения функции.

---

# 2. Подтверждённое исходное состояние

На HEAD `7aed97b1cf9c051a137eb11bf05708fc182816a0` уже присутствует значительный
репозиторный фундамент Phase 0–10:

- default‑deny API и BFF;
- Supabase Auth, RLS и server‑side credentials;
- encrypted integration token foundation;
- replay protection и audit;
- workspaces, projects, markets, campaigns, policy versions;
- durable jobs, retry и DLQ;
- orchestrator threads, actions и approvals;
- Project Brain schema, scheduler и retrieval;
- Content 3.0 lineage;
- Account Fleet, calendar и Publication Service contracts;
- UBT Attribution Core и Cost Engine;
- Telegram/reporting contracts;
- Dashboard V3;
- white pilot profiles и database canary evidence;
- staff, usage metering, quotas и будущие tariff previews.

Последний проверенный CI для Phase 10 был зелёным.

## 2.1. Обнаруженные незакрытые разрывы

Codex обязан подтвердить каждый пункт в Phase C0, а не принимать список на веру.

### GAP‑01 — Новые контуры выключены

Новые feature flags в шаблоне конфигурации по умолчанию имеют значение `false`.
Сам факт merge не означает, что новая архитектура применена на сервере.

### GAP‑02 — Оркестратор не соединён с реальной цепочкой исполнения

Новый worker зарегистрировал только bounded record‑only handler
`runbook.checklist`. Нет доказанной цепочки:

```text
чат
→ контекст проекта
→ Project Brain
→ action proposal
→ policy/autonomy check
→ approval
→ реальный специализированный handler
→ результат
→ audit
→ сообщение пользователю
```

### GAP‑03 — Strategy Lab в Dashboard V3 не является полноценным чатом

Текущий canonical Dashboard показывает policy и рекомендации, но не даёт
полноценного рабочего диалога с новым оркестратором и не показывает весь
action lifecycle в одном интерфейсе.

### GAP‑04 — Project Brain не выполняет реальное внешнее исследование

Nightly scheduler, лимиты и knowledge schema существуют, но runtime‑worker
зарегистрировал только обработчики внутренних snapshot‑источников. Внешние
research adapters, автоматический поиск новой информации, извлечение,
нормализация и обновление знаний не доказаны.

### GAP‑05 — Content 3.0 является канонической моделью, но не рабочим конвейером

Blueprint, revisions, variants и editions можно создавать через API/RPC, но
старые content/media‑агенты не доказанно пишут результат в каноническую цепочку.
Нет единого production‑пути от команды оркестратора до готового проверенного
артефакта.

### GAP‑06 — Publication Service не имеет реального зарегистрированного adapter

Контракт и worker созданы, но production registry стартует пустым. Legacy
Publer/native publishers не интегрированы автоматически. Нет подтверждённого
canary с реальным platform post ID.

### GAP‑07 — Source adapters и provider integrations не доказаны

Attribution и provider contracts существуют, но реальные affiliate/form/bot/
webhook adapters, tracking DNS/TLS и внешний event flow не прошли production
canary.

### GAP‑08 — Белые пилоты являются database evidence, а не фактическими пилотами

Automated tests создают fixture‑цепочку. Реальные accounts, внешняя публикация,
реальный tracking domain, фактический form/bot event, трафик и наблюдение на
инфраструктуре владельца не выполнены.

### GAP‑09 — Production security gate остаётся pending

Не завершены внешние проверки TLS, портов, анонимного доступа, rate limits,
production bundle, off‑host restore, webhook replay и durable audit/Telegram
identity.

### GAP‑10 — CI не полностью закрывает мастер‑ТЗ

Нужно отдельно подтвердить или добавить:

- сборку production Docker images;
- secret scan всей истории/изменений;
- API contract gate;
- clean install и upgrade migrations;
- end‑to‑end integration job;
- failure‑injection gate;
- visual regression для Dashboard V4.

### GAP‑11 — Dashboard V4 ещё не реализован

Текущий frontend остаётся React/Vite на JavaScript и не содержит согласованный
V4‑стек, Orchestrator First‑композицию и отдельный Profit Center.

---

# 3. Зафиксированные продуктовые решения

Codex не имеет права изменять эти решения без отдельного согласования с
владельцем.

## 3.1. Универсальность

- UBT‑OS не привязана к Whop, Keitaro, одной партнёрской сети, одной платформе,
  одному GEO или одной модели монетизации.
- Source и offer подключаются на уровне campaign.
- Один project может иметь несколько campaigns и несколько источников.
- Один project может работать на нескольких площадках.
- Отдельные GEO и языки оформляются как Market/подпроект и не смешивают
  статистику.
- Реальные integrations добавляются adapter‑за‑adapter, а не жёстко вшиваются в
  ядро.
- Keitaro, RedTrack и другие трекеры могут быть дополнительными adapters, но
  UBT Attribution Core работает без них.

## 3.2. Иерархия и изоляция

Каноническая иерархия:

```text
Workspace
└── Project
    ├── Project Policy
    ├── Project Brain
    ├── Brand / Persona
    └── Market
        └── Campaign
            ├── Source
            ├── Offer
            ├── Content
            ├── Accounts
            ├── Publications
            ├── Attribution
            └── Economics
```

- Project — отдельный бренд, человек, бизнес или направление.
- Данные, расходы, secrets, identity и статистика проектов не смешиваются.
- Похожие проекты могут использовать только разрешённые общие паттерны и
  обезличенные знания.
- Закрытый project сохраняет историю и знания.
- Перед закрытием невыгодного проекта оркестратор предлагает изменение подхода.

## 3.3. Главный оркестратор

- Сергей работает преимущественно с одним главным оркестратором.
- Специализированные agents скрыты за оркестратором и вызываются через
  контролируемые handlers.
- Оркестратор действует самостоятельно только в рамках активной policy.
- Всё, чего policy не разрешает явно, требует согласования.
- Критический риск может автоматически приостановить работу и отправить alert.
- Оркестратор объясняет решение человеческим языком.
- Нельзя показывать пользователю ложный успех или скрывать отсутствие данных.

## 3.4. Project Brain

- Обновление знаний запускается по умолчанию в `03:00 Europe/Moscow`.
- Общее ночное окно — не более 60 минут.
- Не требуется искусственно расходовать 60 минут, если задач нет.
- Time и monetary cap настраиваются.
- Источники, дата, provenance, confidence, freshness и conflicts сохраняются.
- Неудачные гипотезы сохраняются.
- Критические policy‑знания не меняют policy автоматически.
- Новый project использует разрешённые существующие знания и углубляет нишу.
- При нехватке доказательств оркестратор сообщает об этом прямо.

## 3.5. Контент и аккаунты

- Один Master может создавать Platform Variants и Account Editions.
- В одном project допускаются брендовые accounts и разные согласованные
  persona/подачи.
- Количество accounts не ограничивается жёстко в бизнес‑логике.
- Реальные ограничения задаются budget, quota, infrastructure, account health и
  правилами площадки.
- Уникализация должна быть содержательной: другой hook, структура, монтаж,
  подача, voice, длительность или CTA.
- Техническая маскировка одинакового контента, обход moderation и farming не
  входят в продукт.
- Автоматическая покупка/регистрация аккаунтов не входит в это ТЗ.

## 3.6. Атрибуция

- Базовая модель — Last Qualified Click.
- Туризм: `INBOUND_MESSAGE_RECEIVED`.
- Авто из Кореи: `APPLICATION_RECEIVED`.
- Unknown attribution показывается честно.
- Event statuses и reversals append‑only.
- Контактные данные и идентификаторы минимизируются и защищаются.

## 3.7. Экономика

- Базовые валюты: USDT, USD, RUB.
- Разные валюты нельзя складывать без явного exchange rate snapshot.
- Учитываются LLM, video/media generation, TTS, images, publication services,
  внешние subscriptions и campaign spend.
- Ручное время владельца не входит в unit‑экономику.
- Основной server может отображаться как global OPEX и не распределяется по
  projects по умолчанию.
- Provider Router выбирает не минимальную цену, а минимально достаточный
  вариант по качеству, успешности, latency, format и стоимости.
- Дорогие операции за пределами policy требуют подтверждения.

## 3.8. Интерфейсы

- Один Telegram‑бот для всех блоков.
- Context workspace/project всегда видим и не смешивается.
- Dashboard — основной визуальный интерфейс.
- Mobile application и voice control остаются будущими этапами.

## 3.9. Private‑first и будущий SaaS

- Текущий production — приватный инструмент Сергея.
- Архитектура остаётся multitenancy‑ready.
- Публичная регистрация, online payment, invoices и полноценный production
  billing не входят в это ТЗ.
- Tariffs остаются preview до отдельного SaaS‑ТЗ.
- Нельзя открывать public launch только потому, что SaaS assessment route
  возвращает положительные технические checks.

## 3.10. High‑risk и platform compliance

- Для high‑risk направлений применяется отдельный risk profile и domain group.
- High‑risk действия доступны только owner.
- Требуются manual approval и отдельные caps.
- Запрещены cloaking, circumvention, farming, deceptive claims и обход
  ограничений площадок.
- Система не должна помогать скрывать нарушение правил или выдавать
  непроверенные claims за факты.

---

# 4. Уровни доказательства

Каждый acceptance criterion маркируется обязательным уровнем evidence.

## E1 — Repository

- код;
- typed contract;
- migration;
- unit tests;
- документация;
- CI.

E1 доказывает только корректность репозитория.

## E2 — Integrated staging

- реальные сервисы проекта в staging;
- PostgreSQL, Redis, storage и workers;
- restart/retry;
- реальные migrations;
- end‑to‑end между внутренними компонентами;
- sanitized trace.

Mock внешнего сервиса допустим только там, где criterion не требует E3.

## E3 — External canary

- реальный внешний provider/account/domain/bot;
- реальный HTTP/provider response;
- реальный remote request ID и platform post ID, если применимо;
- реальная доставка Telegram;
- реальный подписанный webhook;
- внешний test user или независимый test account;
- timestamp и sanitized evidence.

## E4 — Owner production acceptance

- действие выполнено на инфраструктуре владельца;
- Сергей или назначенный им оператор проверил результат;
- observation window пройдено;
- rollback/restore evidence приложено;
- владелец письменно принял фазу.

## 4.1. Запрет подмены evidence

Запрещено:

- создавать строку `platform_posts` напрямую и называть это публикацией;
- вставлять lead/conversion вручную и называть это внешним capture;
- использовать fixture canary как production canary;
- использовать mock Telegram sender как доставленное сообщение;
- считать migration script реальным backup/restore rehearsal;
- считать сгенерированный скриншот работающим Dashboard;
- повышать maturity adapter до `STABLE` без E3;
- отмечать Phase как завершённую при отсутствии требуемого E3/E4.

Controlled test lead от независимого внешнего аккаунта допустим как технический
E3, если он проходит реальный platform/form/bot path. Он должен быть помечен как
`test`, не участвовать в бизнес‑метриках и не выдаваться за органического
клиента.

---

# 5. Обязательный протокол работы Codex

## 5.1. До каждой фазы

Codex обязан:

1. Прочитать `AGENTS.md`, `CLAUDE.md`, README, master‑ТЗ 3.0 и это ТЗ.
2. Подтвердить repository, branch и HEAD.
3. Проверить dirty worktree.
4. Не изменять и не удалять пользовательские изменения.
5. Проверить актуальный CI.
6. Запустить baseline tests, относящиеся к фазе.
7. Проверить применённые migrations и feature flags без вывода secrets.
8. Составить короткий delta plan.
9. Показать владельцу:
   - что будет изменено;
   - какие файлы/схемы затронуты;
   - какие нужны внешние доступы;
   - риски;
   - acceptance;
   - rollout;
   - rollback.
10. Получить явное разрешение на код этой фазы.

## 5.2. Git workflow

- Не работать напрямую в `main`.
- Создать отдельный worktree и branch:
  `codex/cXX-short-description`.
- Одна completion phase — один основной PR.
- Если phase слишком велика, разрешены stacked PR только после согласования.
- Не смешивать unrelated refactor, дизайн и backend.
- Не удалять legacy до доказанной parity.
- Не выполнять merge самостоятельно без явного разрешения.
- Не выполнять deploy самостоятельно без явного разрешения.
- Не включать production flags самостоятельно без явного разрешения.

## 5.3. Работа с credentials

- Никогда не просить прислать secret в репозиторий, issue, PR или обычный лог.
- Использовать host secret store / environment / approved integration store.
- Сначала предоставить владельцу точное имя secret и инструкцию размещения.
- Проверять наличие без вывода значения.
- Credential rotation и revoke path обязательны.
- Если внешний доступ отсутствует, остановиться на соответствующем gate.
- Нельзя заменять внешний acceptance mock‑тестом из‑за отсутствия credentials.

## 5.4. Обязательная остановка после фазы

После завершения PR Codex обязан:

1. Не начинать следующую фазу.
2. Не расширять scope.
3. Предоставить отчёт по шаблону раздела 19.
4. Явно перечислить незавершённое.
5. Дождаться решения владельца.

## 5.5. Запрещённые формулировки

Codex не должен писать:

- «полностью готово», если есть pending E3/E4;
- «production ready», если внешний security gate не зелёный;
- «пилот пройден», если использованы fixtures;
- «публикация успешна», если нет platform post ID;
- «обучение работает», если нет реально обработанных внешних источников;
- «интеграция готова», если registry пуст;
- «Dashboard готов», если показан только mockup или static screenshot.

Правильные статусы:

- `repository implemented`;
- `staging integrated`;
- `external canary passed`;
- `owner accepted`;
- `blocked: <точная причина>`.

---

# 6. Архитектурные ограничения завершения

## 6.1. Канонический путь

Новые функции должны использовать единый server‑owned путь:

```text
UI / Telegram
→ API v1
→ authenticated workspace/project context
→ orchestrator policy decision
→ durable job
→ closed handler registry
→ canonical domain service
→ external adapter when required
→ append-only evidence/audit/cost
→ report/UI response
```

Browser не должен:

- хранить business state как источник истины;
- содержать service credentials;
- выполнять прямой PostgREST CRUD;
- выбирать произвольный internal URL;
- обходить orchestrator/policy для side effects.

## 6.2. Legacy

- Legacy остаётся rollback‑контуром до Phase C11.
- Legacy и canonical не должны создавать двойные публикации или двойные costs.
- Любой временный dual‑write требует idempotency и reconciliation.
- Legacy handler нельзя «молча» вызвать из нового control plane.
- Для каждого перенесённого сценария нужен parity test.

## 6.3. Adapters

Каждая внешняя интеграция реализует явный contract:

- capabilities;
- maturity;
- authentication;
- validation;
- idempotency;
- rate limits;
- retries;
- async status;
- normalized errors;
- health;
- metrics;
- credential refresh/revoke;
- audit;
- test adapter;
- canary evidence.

Незарегистрированный adapter всегда fail‑closed.

## 6.4. Data

- PostgreSQL/Supabase — канонический источник business state.
- Redis используется для ephemeral coordination, replay/idempotency и cache, но
  не как единственная долговременная история.
- Все timestamps хранятся в UTC.
- User timezone применяется только при отображении и scheduling.
- Mutations имеют idempotency key.
- Внешние события имеют dedupe key.
- Tenant resources имеют составные workspace boundaries.
- Append‑only history не переписывается.
- PII минимизируется, шифруется или pseudonymized по назначению.

## 6.5. Backend stack

Сохраняется текущий backend:

- Python 3.12;
- FastAPI/Pydantic;
- PostgreSQL/Supabase;
- Redis;
- Docker Compose;
- React/Vite dashboard;
- n8n только как optional integration adapter.

Смена backend stack запрещена без отдельного ADR и согласования.

---

# 7. Phase C0 — Independent Reconciliation and Freeze

## Цель

Получить независимую карту фактического состояния repository и production до
любого нового кода.

## Разрешённые действия

- read‑only inspection;
- запуск тестов;
- чтение CI;
- sanitized health/status;
- создание только audit‑документов и плана.

## Задачи

1. Подтвердить HEAD и сравнить его с
   `7aed97b1cf9c051a137eb11bf05708fc182816a0`.
2. Если HEAD изменился:
   - перечислить commits;
   - определить влияние на gaps;
   - остановиться при конфликте.
3. Составить route inventory:
   - public;
   - authenticated;
   - service/HMAC;
   - legacy;
   - deprecated.
4. Составить feature flag inventory:
   - default;
   - staging;
   - production;
   - dependencies;
   - rollback.
5. Составить migration inventory:
   - committed;
   - applied staging;
   - applied production;
   - pending;
   - rollback guard.
6. Составить handler inventory:
   - registered runtime handlers;
   - test‑only handlers;
   - missing handlers;
   - side effects.
7. Составить adapter inventory:
   - publication;
   - source/affiliate;
   - form/bot/webhook;
   - LLM/media/TTS;
   - storage;
   - Telegram.
8. Нарисовать фактический data flow для:
   - orchestrator chat;
   - project creation;
   - nightly learning;
   - content generation;
   - publication;
   - lead capture;
   - attribution;
   - cost;
   - report;
   - alert.
9. Для каждого потока отметить:
   - работает в legacy;
   - работает в canonical;
   - не связан;
   - отсутствует;
   - test‑only.
10. Проверить Dashboard V3:
    - browser state;
    - API calls;
    - Strategy Lab;
    - actions/approvals;
    - reports;
    - expansion UI.
11. Проверить CI относительно раздела 17 этого ТЗ.
12. Проверить production security manifest и все external checks.
13. Составить risk‑ranked backlog с идентификаторами:
    `C-GAP-001`, `C-GAP-002`, ...
14. Для каждой следующей phase дать точный scope без кода.

## Deliverables

- `docs/completion/C0-current-state-reconciliation.md`
- `docs/completion/C0-route-and-flag-inventory.md`
- `docs/completion/C0-handler-adapter-matrix.md`
- `docs/completion/C0-data-flow-map.md`
- `docs/completion/C0-execution-plan.md`

## Acceptance E1

- Каждый GAP‑01…GAP‑11 подтверждён или опровергнут ссылкой на код/evidence.
- Нет формулировок, основанных только на README или старом PR body.
- Production state не угадывается по `.env.template`.
- Ничего в runtime не изменено.
- Baseline CI и локальные проверки задокументированы.
- Владелец получил список необходимых решений и доступов по фазам.

## Stop condition

Codex завершает Phase C0 отчётом и ждёт:

> Подтверждаю Phase C0. Разрешаю начать Phase C1.

---

# 8. Phase C1 — Orchestrator Integration Spine

## Цель

Превратить новый Orchestrator Control Plane из record‑only каркаса в единый
управляющий путь без преждевременных внешних side effects.

## Scope

### 8.1. Conversation runtime

Реализовать канонический цикл:

```text
incoming message
→ identity and context resolution
→ Strategy Lab or Project Thread
→ relevant Project Brain retrieval
→ orchestrator response
→ optional action proposal
→ policy/autonomy/risk/cost evaluation
→ approval or automatic bounded execution
→ durable job
→ handler result
→ audit and message
```

Требования:

- Ответ сохраняется как conversation message.
- Ответ содержит active context.
- Project Thread не читает другой project.
- Strategy Lab может сравнивать идеи, но не выполнять project side effect.
- При недостатке данных оркестратор задаёт вопрос или сообщает uncertainty.
- LLM output не является разрешением на side effect.

### 8.2. Closed handler registry

Добавить production‑handlers только для внутренних безопасных операций:

- `project.propose`;
- `project.create` после approval;
- `policy.propose`;
- `policy.activate` после approval;
- `project_brain.bootstrap`;
- `task.create`;
- `report.preview`;
- `project.pause`;
- `project.resume` только после разрешения роли.

Content, publication, spending и external research handlers добавляются только
в соответствующих следующих фазах.

### 8.3. Project creation through orchestrator

Оркестратор должен:

1. Собрать обязательные вводные.
2. Показать summary:
   - цель;
   - KPI;
   - market/GEO/language;
   - monetization;
   - source/offer;
   - budget;
   - conversion;
   - risk class;
   - autonomy;
   - prohibited actions;
   - report schedule.
3. Получить approval.
4. Атомарно создать workspace‑scoped project, initial market, campaign и policy.
5. Запустить Project Brain bootstrap.
6. Вернуть понятный результат.

### 8.4. Action lifecycle UI/API

Для действия видны:

- что предлагается;
- почему;
- project/policy version;
- expected effect;
- estimated cost;
- risk;
- evidence;
- требуется ли approval;
- current state;
- execution result;
- error/rollback.

## Не входит

- реальная внешняя публикация;
- расходный media generation;
- внешний web research;
- публичный SaaS.

## Tests

- unit policy/autonomy matrix;
- cross‑project context tests;
- prompt‑injection boundary;
- duplicate message/action replay;
- restart между approval и execution;
- emergency pause;
- unknown handler fail‑closed;
- unavailable LLM graceful failure;
- secret‑shaped output rejection;
- browser/Telegram parity contract.

## Acceptance E2

1. Через реальный staging UI/API создаётся новый test project из диалога.
2. Project, market, campaign и policy создаются атомарно.
3. Повтор запроса не создаёт дубликаты.
4. Несогласованное действие блокируется.
5. L1 bounded action выполняется без лишнего approval только при явном policy.
6. L2/L3 действие требует approval.
7. Emergency pause останавливает claim новых jobs.
8. После restart job завершается или честно попадает в retry/DLQ.
9. Conversation и audit объясняют результат.
10. Нет external side effects.

## Gate

Phase не закрывается, если handler registry по‑прежнему содержит только
`runbook.checklist` или если чат лишь сохраняет сообщения без оркестрационного
ответа.

---

# 9. Phase C2 — Real Project Brain and Nightly Learning

## Цель

Реализовать фактическое исследование ниш, обновление знаний и source‑backed RAG.

## 9.1. Research adapter layer

Добавить replaceable adapters для:

- web/search discovery;
- official pages/API;
- user‑provided documents;
- internal metrics;
- experiment results;
- approved connectors.

До реализации Codex показывает владельцу варианты providers с:

- качеством;
- стоимостью;
- rate limits;
- legal/ToS constraints;
- data retention;
- доступностью для self‑hosted;
- fallback.

Владелец утверждает первый внешний research provider.

## 9.2. Ingestion

Pipeline:

```text
discovery
→ fetch
→ content extraction
→ malware/type/size validation
→ normalization
→ chunking
→ dedupe
→ source record
→ knowledge candidates
→ confidence/conflict evaluation
→ index
→ digest
```

Обязательные поля:

- source type;
- canonical reference;
- title;
- captured timestamp;
- content hash;
- language/GEO;
- project/global scope;
- provenance;
- confidence;
- freshness/review date;
- policy critical flag;
- cost event.

## 9.3. Retrieval

- Сохранить PostgreSQL FTS как fallback.
- Добавить hybrid retrieval, если embeddings дают измеримое улучшение.
- Embedding provider должен быть replaceable.
- Для pgvector или другого vector store нужен ADR.
- Retrieval не возвращает stale/rejected/superseded knowledge по умолчанию.
- Ответ оркестратора связывается с использованными knowledge IDs.
- По запросу пользователя показываются источники.

## 9.4. Niche passport

При новом project Project Brain формирует:

- определение ниши;
- audience;
- customer problems;
- offers/monetization patterns;
- source landscape;
- platform rules;
- content patterns;
- conversion definitions;
- cost factors;
- known risks;
- compliance;
- test hypotheses;
- knowledge gaps;
- confidence summary.

## 9.5. Nightly learning

- Default schedule: `03:00 Europe/Moscow`.
- Hard maximum: 3600 seconds.
- Monetary cap обязателен.
- При отсутствии задач run завершается раньше.
- Один workspace не создаёт повторный nightly run за локальную дату.
- Worker restart не создаёт второй run.
- Significant changes попадают в digest.
- Критические изменения создают alert/action proposal.
- Policy не меняется автоматически.

## 9.6. Межпроектное обучение

- Общие паттерны отделены от private project knowledge.
- Нельзя переносить PII, secrets, offer identifiers и private economics.
- Любой reusable pattern содержит source project class, evidence strength и
  ограничения применимости.
- Cross‑tenant sharing остаётся выключенным.

## Tests

- malicious/oversized content;
- duplicate source;
- changed source;
- stale/superseded;
- conflicting evidence;
- provider timeout/rate limit;
- cost cap;
- time cap;
- restart;
- unavailable embeddings;
- cross‑project and cross‑tenant isolation;
- policy‑critical approval.

## Acceptance E3

1. В staging создаётся новая тестовая ниша, отсутствующая в fixture data.
2. Nightly/on‑demand run обрабатывает реальные внешние источники.
3. Использован минимум один первичный/официальный источник, если он существует.
4. При возможности информация подтверждается дополнительными источниками.
5. Каждый вывод имеет provenance и confidence.
6. Повторный run не дублирует неизменившиеся знания.
7. Изменившийся источник создаёт новую immutable версию.
8. Источник с противоречием создаёт conflict, а не молча заменяет факт.
9. Оркестратор отвечает по новой нише с реальными ссылками/источниками.
10. Nightly run соблюдает time и monetary caps.
11. Digest доставляется в staging Telegram или Dashboard.

## Gate

Внутренние snapshot handlers и тестовые research results не закрывают Phase C2.

---

# 10. Phase C3 — Canonical Content Production

## Цель

Соединить существующих content/media agents с Content 3.0, policy, evidence,
costs и durable jobs.

## 10.1. Production handler chain

Добавить контролируемые handlers:

- `content.blueprint.create`;
- `content.master.generate`;
- `content.revision.generate`;
- `content.validate`;
- `content.platform_variant.create`;
- `content.account_edition.create`;
- `media.generate`;
- `tts.generate`;
- `caption.generate`;
- `content.experiment.create`.

Каждый handler:

- получает project/policy version;
- идемпотентен;
- имеет timeout/retry;
- пишет cost event;
- сохраняет provider/model/prompt version;
- не сохраняет secrets;
- возвращает bounded result;
- создаёт audit.

## 10.2. Legacy agent integration

Переиспользовать существующие полезные компоненты:

- content creator;
- humanizer;
- compliance gate;
- media/video pipeline;
- captions;
- TTS;
- `video_uniqualizer`/уникализатор, если он соответствует policy.

Codex обязан:

- обернуть их typed adapters/handlers;
- убрать прямой обход canonical lineage;
- не создавать параллельный третий pipeline;
- доказать parity для сохраняемого поведения;
- зафиксировать legacy fields mapping.

## 10.3. Claims/evidence

- Каждый factual claim имеет evidence state.
- Unsupported claim блокируется или переписывается.
- Policy‑запрещённый claim блокируется.
- Generated visual не выдаётся за фактическое доказательство.
- Для regulated/high‑risk content действует более строгий gate.
- Compliance result является server‑side blocker.

## 10.4. Master и editions

Один Master должен порождать:

- platform‑specific aspect ratio/duration/caption/CTA;
- account‑specific hook/persona/voice/structure;
- traceable reason каждого изменения;
- shared cost allocation;
- отдельный outcome.

Уникализация:

- не используется для обхода moderation;
- меняет содержательный creative variable;
- записывает `changed_variables`;
- не уничтожает attribution lineage.

## 10.5. Experiments

- Одна declared variable на чистый A/B test, если policy не разрешает иначе.
- Hypothesis фиксируется до запуска.
- Variants immutable.
- Exposure и result связаны с публикациями/конверсиями.
- Failed experiment сохраняется.

## Tests

- one master → many variants/editions;
- immutable revisions;
- unsupported claim;
- compliance fail‑closed;
- provider timeout;
- partial media failure;
- duplicate job;
- cost allocation;
- account/project mismatch;
- deterministic lineage;
- storage cleanup без удаления history.

## Acceptance E2/E3

1. Команда из project thread создаёт real Blueprint.
2. После policy check создаётся реальный Master через настроенный provider.
3. Создаются минимум две Platform Variants.
4. Для одной платформы создаются минимум три содержательно разные Account
   Editions.
5. Все артефакты доступны через server‑owned storage.
6. Claim без evidence блокируется.
7. Каждый provider call имеет cost event.
8. Полный lineage просматривается через API/Dashboard.
9. Restart worker не создаёт duplicate assets.
10. Результат готов для Publication Service без ручной вставки строк БД.

---

# 11. Phase C4 — First Real Publication Adapter

## Цель

Подключить одну реальную площадку к canonical Publication Service и доказать
публикацию с настоящим platform post ID.

## 11.1. Выбор первого adapter

До кода Codex предоставляет владельцу таблицу:

- существующий legacy Publer;
- доступные native clients;
- прямой platform API;
- стоимость;
- ограничения;
- scheduling;
- polling;
- post ID;
- metrics;
- refresh;
- cancel;
- rate limits;
- сложность поддержки.

Codex рекомендует один вариант, но окончательный выбор делает Сергей.

## 11.2. Обязательный contract

Первый production adapter реализует:

- `validate_connection`;
- `fetch_capabilities`;
- `publish`;
- `schedule`, если поддерживается;
- `fetch_status`;
- `fetch_post_id`;
- `cancel`, если поддерживается;
- `fetch_metrics`;
- `refresh_credentials`, если применимо;
- `normalize_error`;
- idempotent remote key;
- health probe.

## 11.3. Runtime registration

- Registry не должен оставаться пустым после явной canary configuration.
- Adapter регистрируется server‑side по allowlist.
- Browser не выбирает arbitrary module/class.
- Неподдерживаемая platform fail‑closed.
- Один adapter не может читать другой workspace credential.

## 11.4. Canary

Начать с:

- одного workspace;
- одного project;
- одной platform;
- одного canary account;
- одного approved creative;
- минимального daily cap.

## Tests

- connection validation;
- invalid/expired token;
- remote idempotency;
- async accepted response;
- polling;
- real post ID;
- retryable rate limit;
- permanent rejection;
- duplicate request;
- timeout;
- worker restart;
- account pause;
- Telegram alert;
- metrics normalization.

## Acceptance E3/E4

1. Approved Account Edition передаётся в Publication Service.
2. Provider принимает запрос.
3. Сохраняется настоящий `remote_request_id`, если provider его возвращает.
4. До подтверждения статус не равен `published`.
5. После подтверждения сохраняется настоящий `platform_post_id`.
6. Ссылка на публикацию открывается владельцем на площадке.
7. Повтор idempotency key не создаёт второй пост.
8. Метрика или status poll проходит через тот же adapter.
9. Ошибка видна и нормализована.
10. Repeated failure вызывает pause и alert.
11. Credential не появляется во frontend/logs.
12. Сергей принимает canary.

## Gate

Mock adapter, direct DB insert или legacy publication без canonical lineage не
закрывают Phase C4.

---

# 12. Phase C5 — Real Attribution, Direct Leads and Economics

## Цель

Создать реальный путь от публикации/ссылки до lead/conversion, attribution и
расходов.

## 12.1. Tracking domain

Владелец выбирает domain/subdomain.

Codex подготавливает:

- DNS records;
- TLS;
- origin/proxy configuration;
- domain group;
- risk class;
- health check;
- rollback.

Codex не меняет DNS без явного разрешения.

## 12.2. Redirect

- Redirect не зависит от LLM.
- Target allowlisted.
- Click write не блокирует redirect сверх разумного timeout.
- Bot/internal traffic маркируется.
- UTM и creative identifiers нормализуются.
- PII не помещается в URL.
- Dedupe и abuse/rate limits работают.

## 12.3. Capture adapters

Реализовать/подключить по необходимости:

- tracked landing form;
- Telegram bot capture;
- signed webhook;
- authenticated manual capture;
- generic affiliate postback;
- CSV import как controlled fallback.

Source adapter является универсальным и не называется Whop‑специфичным в core.

## 12.4. Attribution

- Last Qualified Click;
- configurable attribution window;
- explicit unknown;
- direct lead;
- pending/qualified/paid/reversed;
- immutable superseding event;
- campaign/source/offer/content/publication lineage.

## 12.5. Economics

Связать с реальными событиями:

- LLM;
- image/video/TTS;
- publication provider;
- external subscription allocation;
- campaign spend;
- payout/revenue;
- exchange rate snapshot.

Отчёт не складывает USD, USDT и RUB без conversion snapshot.

## Tests

- link/click/conversion;
- duplicate click/postback;
- changed signature;
- expired nonce;
- unknown click;
- direct lead;
- reversal;
- currency isolation;
- cost allocation;
- bot filtering;
- provider/source unavailable;
- privacy/HMAC;
- cross‑project reject.

## Acceptance E3

1. Реальный HTTPS tracking link делает redirect.
2. Внешний test browser создаёт click event.
3. Реальный form/bot/webhook path создаёт controlled test lead.
4. Lead связывается с click, если связь доказана.
5. Несвязанный lead остаётся `attribution_unknown`.
6. Replay не создаёт второй conversion.
7. Pending → paid → reversed проходит append‑only.
8. Cost события видны по creative/publication/project.
9. CPL рассчитывается отдельно по валютам.
10. Keitaro отключён, core продолжает работать.

---

# 13. Phase C6 — One Telegram Control Plane and Real Reports

## Цель

Сделать один Telegram‑бот полноценным, context‑safe интерфейсом оркестратора.

## 13.1. Контекст

Всегда показывать:

- workspace;
- project;
- market/campaign при необходимости;
- текущий режим;
- pending approvals.

Переключение контекста:

- атомарно;
- подтверждается пользователю;
- не переносит незавершённую destructive action в другой project.

## 13.2. Блоки одного бота

- Лаборатория идей;
- Проекты;
- Оркестратор;
- Решения;
- Alerts;
- Контент;
- Календарь;
- Публикации;
- Атрибуция;
- Расходы;
- Daily/Weekly reports;
- System health.

Не создавать отдельного бота на каждый проект.

## 13.3. Действия

Минимально:

- выбрать project;
- задать вопрос оркестратору;
- approve/reject;
- pause;
- запросить report;
- посмотреть причины alert;
- посмотреть расходы;
- получить ссылку на Dashboard.

Destructive/risky actions используют two‑step confirmation и expiring token.

## 13.4. Reports

Daily:

- что выполнено;
- что опубликовано;
- leads/conversions;
- unknown attribution;
- costs;
- CPL;
- failures;
- alerts;
- решения на завтра;
- confidence/data gaps.

Weekly:

- динамика;
- лучшие/худшие creatives;
- platform/account health;
- experiments;
- economics;
- knowledge changes;
- recommendations;
- stop/change/scale proposal.

## Tests

- unbound user;
- revoked identity;
- duplicate update;
- wrong project;
- stale confirmation;
- Telegram outage;
- retry/delivery dedupe;
- report with no data;
- mixed currencies;
- long message pagination;
- malicious command text.

## Acceptance E3/E4

1. Сообщение от реального связанного Telegram user принимается один раз.
2. Контекст переключается и отображается.
3. Вопрос получает ответ нового Orchestrator, а не отдельного legacy chat.
4. Approval запускает ровно одно действие.
5. Alert содержит причину и рекомендуемое действие.
6. Daily и Weekly report реально доставляются.
7. Telegram outage создаёт retry, а не ложный delivered.
8. Данные одного project не появляются в другом.
9. Сергей принимает удобство основного сценария.

---

# 14. Phase C7 — Pre‑Production Security and Operations Gate

## Цель

До реальных пилотов доказать безопасность, восстановление и управляемость
развёрнутой системы.

## 14.1. External security

Закрыть все external checks текущего Phase 1 manifest:

- TLS/certificate;
- public ports;
- anonymous API/database;
- rate/body limits;
- exact production frontend bundle;
- encrypted off‑host backup restore;
- signed webhook replay;
- durable audit/Telegram identity.

Каждый check содержит:

- domain/environment;
- UTC timestamp;
- commit SHA;
- operator;
- independent reviewer;
- sanitized evidence;
- pass/fail;
- remediation.

## 14.2. Backup/restore

- encrypted off‑host backup;
- checksum;
- restore в отдельную пустую БД;
- row counts;
- representative API reads;
- RLS verification;
- measured duration;
- RPO/RTO;
- recovery runbook.

Нельзя удалять или создавать production database скриптом rehearsal.

## 14.3. CI completion

Добавить или доказать:

- Python lint/type/test;
- PostgreSQL integration;
- RLS/cross‑tenant;
- migration clean install;
- migration upgrade from verified production baseline;
- rollback guards;
- API contracts;
- dashboard lint/test/build;
- Docker image build;
- nginx validation;
- dependency audit;
- repository secret scan;
- container/image vulnerability scan;
- no forbidden frontend markers;
- E2E smoke;
- failure injection;
- Dashboard V4 visual tests после Phase C10.

Security tools и actions pin‑ятся по версии/commit согласно policy repository.

## 14.4. Observability

Обязательные signals:

- request rate/errors/latency;
- durable queue depth/age;
- retry/DLQ;
- worker heartbeat;
- publication processing age;
- adapter health;
- Telegram delivery;
- tracking redirect latency/errors;
- conversion dedupe/replay;
- cost ingestion;
- nightly learning status/cost/time;
- data confidence;
- backup freshness.

Alerts имеют owner, severity, threshold и runbook.

## 14.5. Failure injection

Проверить:

- Redis unavailable;
- PostgreSQL transient error;
- worker restart;
- LLM timeout;
- research provider rate limit;
- storage error;
- platform async failure;
- Telegram outage;
- duplicate webhook;
- expired credential;
- partial batch failure.

## 14.6. Performance baseline

На фактическом server измерить:

- tracking redirect p50/p95/p99;
- API p95;
- queue claim latency;
- publication throughput;
- report generation;
- Dashboard initial load;
- DB connections;
- CPU/RAM/storage.

Не придумывать target после измерения. Зафиксировать baseline и согласовать
SLO с владельцем.

## Acceptance E4

- Все external security checks зелёные.
- Backup/restore реально выполнен.
- Нет unresolved high/critical issue.
- CI содержит обязательные gates.
- Failure injection не приводит к ложному успеху или потере append‑only history.
- Observability доступна владельцу.
- Rollback rehearsed в staging.
- Владелец разрешает первый белый pilot.

---

# 15. Phase C8 — Real White Pilot: Tourism

## Цель

Провести первый реальный end‑to‑end canary проекта туризма.

## 15.1. Pilot policy

До запуска Сергей утверждает:

- project;
- market/GEO/language;
- platform/account;
- source;
- offer/landing;
- budget;
- content volume;
- publication calendar;
- autonomy;
- risk class `white_general`;
- primary conversion `INBOUND_MESSAGE_RECEIVED`;
- test marking;
- observation window;
- stop rules.

Default observation window — 7 календарных дней, если владелец явно не утвердил
другой срок.

## 15.2. End‑to‑end path

```text
Project Thread
→ policy
→ Project Brain
→ Blueprint
→ Master
→ Platform Variant
→ Account Edition
→ approval if required
→ calendar
→ real publication
→ real platform post ID
→ tracking/direct message
→ inbound message event
→ attribution or explicit unknown
→ costs/CPL
→ Daily/Weekly report
→ Telegram
```

## 15.3. Controlled technical lead

До ожидания органического результата внешний test user:

- использует реальную публикацию/ссылку;
- отправляет реальное тестовое обращение;
- проходит реальный capture path;
- помечается `test`;
- исключается из business KPI;
- доказывает технический E3.

## 15.4. Business observation

В течение observation window система:

- публикует по утверждённому calendar;
- собирает реальные metrics;
- фиксирует costs;
- честно показывает отсутствие leads;
- не меняет policy без разрешения;
- предлагает изменения через action proposal;
- автоматически ставит критический путь на pause.

## Acceptance E4

1. Есть реальный platform post ID и открываемая публикация.
2. Controlled test inquiry прошёл весь внешний путь.
3. Органические результаты отделены от test.
4. Attribution coverage показана честно.
5. Daily report доставлен каждый запланированный день.
6. Weekly report создан после достаточного окна или по запросу владельца.
7. Costs и CPL не содержат смешанных валют.
8. Ошибки/retries/alerts видны.
9. Backup остаётся актуальным.
10. Сергей принимает pilot evidence.

Phase может быть технически принята даже без органического lead, если внешний
controlled lead и вся цепочка доказаны. Отсутствие органического результата
фиксируется как business outcome, а не маскируется.

---

# 16. Phase C9 — Real White Pilot: Korea Auto

## Цель

Провести второй независимый end‑to‑end canary проекта «Авто из Кореи».

## 16.1. Pilot policy

Сергей отдельно утверждает:

- project;
- market/GEO/language;
- platform/account;
- form/bot/webhook;
- budget;
- content/calendar;
- source/offer;
- autonomy;
- primary conversion `APPLICATION_RECEIVED`;
- optional deal statuses;
- observation window;
- stop rules.

Нельзя копировать private economics, identity или статистику tourism project.
Допускается наследование только разрешённых общих patterns.

## 16.2. End‑to‑end path

```text
Project Thread
→ policy
→ niche research
→ content
→ real publication
→ real form/bot/webhook application
→ APPLICATION_RECEIVED
→ attribution or explicit unknown
→ optional deal status
→ costs/CPL
→ reports/Telegram
```

## 16.3. Controlled application

Независимый test user отправляет реальную test application через production‑like
form/bot/webhook. Event помечается `test` и исключается из business KPI.

## Acceptance E4

1. Реальная публикация имеет platform post ID.
2. Test application проходит реальный capture adapter.
3. Replay не создаёт вторую заявку.
4. Project/campaign/click mismatch блокируется.
5. Optional statuses append‑only и не переписывают исходную заявку.
6. Tourism и Korea Auto изолированы.
7. Costs, CPL, coverage и unknown отражены честно.
8. Daily/Weekly reports и alerts доставлены.
9. Observation window завершено или явно изменено владельцем.
10. Сергей принимает pilot evidence.

## Program gate

Только после E4 обоих пилотов можно установить:

```text
tourism_real_canary_passed=true
korea_auto_real_canary_passed=true
two_real_end_to_end_canaries=true
```

Значения выводятся из immutable external evidence и owner acceptance, а не из
fixture rows.

---

# 17. Phase C10 — Dashboard V4: Orchestrator First

## Цель

Создать новый основной интерфейс на реальных canonical данных, сохранив V3 как
rollback.

## 17.1. Обязательные визуальные источники

До кода владелец передаёт в repository или доступный Codex workspace:

1. Утверждённый макет `Orchestrator First`.
2. Референс тёмного dashboard‑стиля.
3. При наличии — макет `Profit Center`.

Codex обязан:

- назвать точные полученные файлы;
- показать их dimensions;
- зафиксировать их в `docs/design/references/`;
- не начинать визуальную реализацию, если основной макет отсутствует;
- не заменять референс своим новым layout.

## 17.2. Согласованная композиция главной страницы

Сохранить наполнение и композицию утверждённого третьего варианта:

- полная левая sidebar;
- верхняя project context bar:
  - project;
  - period;
  - owner;
  - goal;
- центральный блок главного оркестратора;
- диалог/поле команды;
- «Утренний бриф»:
  - рекомендация;
  - почему;
  - ожидаемый эффект;
  - стоимость теста;
  - риск;
  - evidence sources;
  - action buttons;
- правая колонка:
  - «Требуют решения»;
  - «Риск‑алерты»;
- нижний ряд:
  - KPI;
  - последние evidence;
  - decision audit.

Нельзя менять layout на вертикальную сетку карточек из style reference.
Из style reference берутся только:

- фон;
- оформление cards;
- border;
- glow;
- цвета;
- chart treatment;
- typography mood.

## 17.3. Отдельные экраны

### Главная

`Orchestrator First`.

### Центр прибыли

Отдельный analytics screen:

- revenue;
- payouts;
- spend;
- net result;
- CPL/CPA/ROI/ROAS, где применимо;
- currencies;
- projects/campaigns/sources;
- trends;
- attribution coverage;
- confidence;
- filters;
- export.

### Личный кабинет

Не смешивать с Profit Center:

- profile;
- access;
- team;
- future tariff preview;
- quotas;
- integrations;
- security/session.

## 17.4. Frontend stack

Сохранить React + Vite, перейти на:

- TypeScript strict;
- Tailwind CSS 4;
- собственные CSS variables/design tokens;
- Radix UI Primitives для accessibility/behaviour;
- Apache ECharts для charts;
- Lucide React для icons;
- Motion for React для restrained animations;
- TanStack Query для server state;
- TanStack Table для Profit Center tables;
- React Router;
- Playwright visual comparisons.

Разрешено использовать SVG для небольших confidence/status rings.

Не использовать как готовый визуальный слой:

- MUI;
- Ant Design;
- Bootstrap;
- dashboard templates;
- default shadcn theme.

Если берётся headless/source component, он полностью приводится к design system.

## 17.5. Design tokens

Базовое направление:

```text
Background:       #02050D
Surface:          rgba(6, 14, 35, 0.78)
Surface Strong:   rgba(8, 17, 42, 0.94)
Border:           rgba(83, 112, 255, 0.22)
Primary:          #5B6CFF
Violet:           #8B5CF6
Cyan:             #36C5FF
Success:          #32D583
Warning:          #FFB547
Critical:         #FF5C68
Radius:           16px
```

Финальные tokens уточняются по reference и contrast tests.

Ambient glow реализуется page‑level radial gradients/pseudo elements. Three.js
или WebGL не нужны.

## 17.6. Architecture

Создать изолированный `dashboard/src/v4/`:

```text
DashboardShell
OrchestratorHome
ProfitCenter
PersonalCabinet
GlassCard
Sidebar
ProjectContextBar
OrchestratorConversation
MorningBrief
DecisionCard
RiskAlertCard
KpiCard
EvidenceList
DecisionAuditTimeline
```

Добавить:

- `VITE_DASHBOARD_V4=false` по умолчанию до canary;
- V3 rollback;
- typed API client;
- no direct Supabase;
- no business localStorage;
- deterministic demo/reference route только для visual tests.

## 17.7. Responsive

Обязательные baselines:

- 1600×1000 — основной approved target;
- 1440×900;
- 1280×800;
- tablet;
- 390 px mobile.

Mobile проектируется отдельно:

- sidebar становится drawer;
- right rail становится приоритетной лентой;
- actions остаются доступны;
- tables имеют mobile presentation;
- desktop не сжимается механически.

## 17.8. Motion

- 150–250 ms для UI transitions;
- charts могут анимироваться при загрузке;
- no infinite decorative motion, кроме спокойного status pulse;
- `prefers-reduced-motion`;
- animation не скрывает state/error.

## 17.9. Visual acceptance

1. Создать deterministic seeded state.
2. Снять Playwright screenshots на всех baselines.
3. Выполнить overlay comparison с утверждённым макетом.
4. Исправить:
   - composition;
   - spacing;
   - typography;
   - card geometry;
   - colors;
   - gradients;
   - responsive overflow.
5. Dynamic regions маскировать только по документированной причине.
6. Baseline обновляет только владелец или после его явного approval.

## 17.10. UX acceptance

- Главная отвечает: что происходит, что решил оркестратор, что нужно от Сергея.
- Каждое action имеет причину, cost, risk и evidence.
- Нет декоративных fake metrics.
- Empty/loading/error/partial/stale states разработаны.
- Keyboard navigation.
- WCAG‑совместимый contrast.
- Focus visible.
- Tables и charts имеют accessible summaries.

## Acceptance E2/E4

- V4 работает на canonical API и реальных данных пилотов.
- Layout соответствует утверждённому Orchestrator First.
- Style соответствует reference без изменения композиции.
- Profit Center отдельный.
- Personal Cabinet отдельный.
- Visual tests зелёные.
- V3 rollback работает.
- Frontend bundle не содержит secrets/direct control markers.
- Сергей визуально принимает desktop и mobile.

---

# 18. Phase C11 — Controlled Cutover and Handover

## Цель

Перевести приватную production‑эксплуатацию на доказанный canonical path без
потери rollback.

## 18.1. Parity и reconciliation

Для каждого legacy сценария:

- legacy route;
- canonical replacement;
- data mapping;
- parity test;
- cutover flag;
- rollback;
- reconciliation query;
- owner.

Нельзя отключать legacy, если replacement не имеет E2/E3 по назначению.

## 18.2. Flag rollout

Порядок утверждается по фактическим dependencies:

```text
security/BFF/RLS
→ domain/tasks
→ orchestrator
→ Project Brain
→ Content
→ Publication
→ Attribution
→ Telegram/Reporting
→ pilots
→ Dashboard V4
→ Expansion controls
```

Для каждого:

- dark;
- staging;
- shadow;
- one workspace;
- bounded canary;
- observation;
- wider private rollout.

## 18.3. Observation

После cutover:

- минимум 72 часа технического наблюдения;
- business observation продолжается по policy проектов;
- не должно быть unexplained queue growth;
- no critical security event;
- no cross‑project leakage;
- no duplicate publication/conversion/cost;
- reports не показывают ложный успех.

## 18.4. Handover

Передать владельцу:

- architecture map;
- deployment guide;
- environment/secret names без значений;
- operator runbook;
- backup/restore;
- incident response;
- adapter matrix;
- feature flag matrix;
- dashboard guide;
- Telegram guide;
- adding new project;
- adding new adapter;
- adding new market/language;
- cost controls;
- known limitations;
- future SaaS backlog.

## Final acceptance E4

- Два real pilots приняты.
- Canonical path используется в private production.
- External security gate green.
- Backup/restore verified.
- Dashboard V4 принят.
- Alerts/reports доставляются.
- Rollback проверен.
- Legacy либо сохранён disabled/read‑only, либо имеет согласованный removal plan.
- Нет high/critical unresolved issue.
- Сергей подписывает финальный acceptance.

---

# 19. Обязательный отчёт после каждой фазы

Codex отвечает строго по шаблону:

```markdown
# Phase CХ Completion Report

## 1. Статус
- repository implemented:
- staging integrated:
- external canary:
- owner acceptance:

## 2. Scope
- выполнено:
- не выполнено:
- сознательно вне scope:

## 3. Изменения
- commits:
- files:
- migrations:
- API/contracts:
- handlers/adapters:
- feature flags:

## 4. Проверки
- команда:
- результат:
- skipped:
- причина skipped:

## 5. Evidence
- E1:
- E2:
- E3:
- E4:

## 6. Security and privacy
- auth/RLS:
- secrets:
- PII:
- audit:

## 7. Costs and performance
- измерено:
- не измерено:

## 8. Rollout
- текущий environment:
- включённые flags:
- observation:

## 9. Rollback
- runtime:
- schema:
- data reconciliation:

## 10. Known limitations
- ...

## 11. Решения владельца
- требуется:
- рекомендация Codex:
- безопасный default:

## 12. Следующий шаг
Следующая phase не начата. Ожидается явное подтверждение владельца.
```

Нельзя скрывать skipped tests или помещать их только в приложении.

---

# 20. Evidence manifest

Для каждой Phase создать:

```text
docs/completion/evidence/CXX/
├── manifest.json
├── README.md
└── sanitized artifacts
```

Минимальная схема `manifest.json`:

```json
{
  "phase": "CXX",
  "commit_sha": "full sha",
  "environment": "test|staging|production",
  "generated_at_utc": "ISO-8601",
  "operator": "identifier",
  "criteria": [
    {
      "id": "CXX-AC-01",
      "required_level": "E1|E2|E3|E4",
      "status": "pass|fail|blocked",
      "evidence_type": "automated|external|owner",
      "artifact": "relative path or sanitized reference",
      "notes": "bounded text"
    }
  ],
  "blocked_items": [],
  "owner_accepted": false
}
```

Требования:

- secret/PII не помещаются в evidence;
- внешние IDs pseudonymized, кроме публичного post URL по решению владельца;
- `owner_accepted` не выставляется Codex самостоятельно;
- fixtures имеют `evidence_type=automated`;
- E3 не может ссылаться только на automated test;
- manifest append‑only после owner acceptance; исправления создают новую версию.

---

# 21. Общая тестовая стратегия

## Unit

- policy/autonomy;
- state machines;
- dedupe/idempotency;
- money/currency;
- attribution;
- knowledge confidence;
- content lineage;
- adapter mappings;
- error normalization;
- UI state reducers.

## Integration

- PostgreSQL 16;
- RLS;
- Redis;
- storage;
- migrations;
- durable workers;
- API/BFF;
- Telegram;
- source postbacks;
- reports.

## Contract

- publication adapter;
- research adapter;
- attribution/source adapter;
- provider adapter;
- API schemas;
- webhook signatures;
- frontend typed client.

## E2E

Минимальный canonical scenario:

```text
orchestrator conversation
→ project/policy
→ brain bootstrap/research
→ content
→ publication
→ click/lead/conversion
→ attribution
→ cost
→ report
→ alert/pause
```

## Security

- auth bypass;
- CORS/origin;
- cross‑workspace;
- cross‑project;
- RLS;
- replay;
- injection;
- SSRF/path confusion;
- prompt injection;
- secrets in bundle/logs;
- rate/body;
- public routes;
- encrypted credentials;
- dependency/container scan.

## Failure injection

- provider timeout;
- worker crash/restart;
- Redis unavailable;
- DB transient failure;
- duplicate webhook;
- expired token;
- async platform failure;
- Telegram outage;
- partial batch;
- storage unavailable;
- LLM malformed output.

## Visual

- deterministic screenshots;
- desktop/tablet/mobile;
- dark style;
- fonts;
- overflow;
- reduced motion;
- empty/loading/error/stale;
- approved baseline.

---

# 22. Общий Definition of Done

Функция завершена только если:

1. Есть code.
2. Есть typed contract.
3. Есть migration при необходимости.
4. Есть authorization/RLS test.
5. Есть idempotency/dedupe.
6. Есть failure/retry path.
7. Есть observability.
8. Есть cost event, если функция расходная.
9. Есть audit.
10. Нет secrets.
11. Есть документация.
12. CI green.
13. Есть rollback.
14. Есть required evidence level.
15. UI/Telegram не показывают ложный успех.
16. Функция соединена с канонической бизнес‑цепочкой.
17. Phase принята владельцем.

## 22.1. Production No‑Go

Production остаётся No‑Go при любом из условий:

- public control endpoint;
- browser secret;
- business source of truth в localStorage;
- неизвестный workspace/project boundary;
- пустой production adapter registry;
- fake published status;
- conversion без dedupe;
- Project Brain без реальных источников;
- pilots только на fixtures;
- pending external security high/critical;
- backup/restore не проверен;
- cross‑project leakage;
- mixed currency totals;
- destructive migration без verified backup/rollback;
- Dashboard показывает fake metrics;
- владелец не принял предыдущую Phase.

---

# 23. Что сознательно не входит

- публичная регистрация;
- online payment;
- invoices;
- production billing;
- marketplace;
- public multi‑tenant launch;
- native mobile app;
- voice control;
- массовая регистрация/покупка аккаунтов;
- cloaking;
- moderation circumvention;
- farming;
- полный Keitaro clone;
- сложная multi‑touch attribution;
- полноценная CRM;
- автоматическое fine‑tuning;
- одновременная stable‑поддержка всех платформ;
- удаление всего legacy без отдельного accepted plan.

Codex не должен добавлять эти функции «заодно».

---

# 24. Решения, которые Codex обязан запросить у владельца в нужный момент

Не задавать все вопросы сразу. Запрашивать их только перед соответствующей
Phase и давать рекомендацию.

## Перед C2

- внешний research/search provider;
- monthly/nightly budget;
- разрешённые source classes;
- retention.

## Перед C3

- разрешённые LLM/media/TTS providers;
- quality/cost priorities;
- storage limits.

## Перед C4

- первая platform;
- первый adapter/provider;
- canary account;
- публикационный cap.

## Перед C5

- tracking domain/subdomain;
- first source/offer;
- form/bot/webhook path;
- attribution window.

## Перед C6

- Telegram bot secret размещён на server;
- owner Telegram binding;
- report schedule.

## Перед C8

- tourism pilot policy;
- account/platform;
- budget/calendar;
- observation window.

## Перед C9

- Korea Auto pilot policy;
- form/bot/webhook;
- budget/calendar;
- observation window.

## Перед C10

- утверждённые image references;
- final desktop width;
- mobile priority;
- Figma нужен или нет;
- visual baseline approval.

Если решение отсутствует, Codex:

1. предлагает 2–3 варианта;
2. отмечает recommended;
3. объясняет стоимость/риск;
4. останавливается;
5. не выбирает необратимый вариант самостоятельно.

---

# 25. Команда для первого запуска Codex

Передать Codex этот файл и написать:

> Изучи `UBT-OS-Codex-Completion-Spec-v4.0-2026-07-27.md`, мастер‑ТЗ
> `UBT-OS-Codex-Spec-v3.0-2026-07-25.md` и текущий repository
> `SPRO100/ubt-os`. Выполни только Phase C0 — Independent Reconciliation and
> Freeze. Не изменяй production‑код, migrations, runtime, feature flags и
> deployment. Подтверди repository instructions, branch, HEAD, dirty state и
> CI. Проверь каждый GAP‑01…GAP‑11 по фактическому коду и environment evidence.
> Создай только документы Phase C0, подготовь risk‑ranked execution plan и
> остановись. Не начинай Phase C1 до моего явного сообщения:
> «Подтверждаю Phase C0. Разрешаю начать Phase C1».

---

# 26. Ожидаемый финальный статус

После последней принятой Phase Codex может написать только:

```text
Repository implemented: PASS
Integrated staging: PASS
External canaries: PASS
Production security gate: PASS
Tourism real pilot: PASS
Korea Auto real pilot: PASS
Dashboard V4 owner acceptance: PASS
Private production cutover: PASS
Public SaaS launch: OUT OF SCOPE / NOT ENABLED
```

Любой другой незавершённый пункт должен быть указан как `BLOCKED` или `PENDING`,
а не скрыт под формулировкой «Phase 0–10 complete».
