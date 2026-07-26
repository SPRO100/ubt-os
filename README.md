<div align="center">

<img src="https://img.shields.io/badge/UBT-OS-8A2BE2?style=for-the-badge&labelColor=1a1a2e" alt="UBT OS" height="40"/>

# 🧠 UBT OS

### Автономная мульти-агентная AI-система для органического трафика на партнёрские офферы

*От генерации контента — до прогрева аккаунтов, compliance и публикации с трекингом. Никакого лишнего шума: только генерация видео и безопасная доставка. Под управлением Claude.*

<br/>

[![CI](https://github.com/spro100/ubt-os/actions/workflows/ci.yml/badge.svg)](https://github.com/spro100/ubt-os/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Claude](https://img.shields.io/badge/AI-Claude_Sonnet_5_+_Haiku_4.5-8A2BE2?logo=anthropic&logoColor=white)](https://www.anthropic.com/)
[![React](https://img.shields.io/badge/Dashboard-React_18_+_Vite-61DAFB?logo=react&logoColor=black)](https://react.dev/)
[![Lint](https://img.shields.io/badge/lint-ruff-261230?logo=ruff&logoColor=white)](https://github.com/astral-sh/ruff)
[![Types](https://img.shields.io/badge/types-mypy-2A6DB2)](https://mypy-lang.org/)
[![Security](https://img.shields.io/badge/security-bandit-yellow)](https://bandit.readthedocs.io/)

<br/>

**13 AI-агентов** · **8 платформ** · **5 GEO** · **Live Dashboard** · **Self-hosted**

`TikTok` · `Facebook` · `Instagram` · `YouTube` · `Pinterest` · `Threads` · `X` · `LinkedIn`

</div>

---

<div align="center">

| 🎬 Контент | 🛡 Безопасность | 📊 Аналитика | ⚙️ Надёжность |
|:---:|:---:|:---:|:---:|
| UGC-видео, Shorts, карусели | 3-уровневый compliance + двойная auth | Нативные метрики постов, risk-скоринг | Circuit breaker · DLQ · budget guard |

</div>

---

## 📋 Содержание

- [Что это](#-что-это)
- [Почему это работает](#-почему-это-работает)
- [Архитектура](#-архитектура)
- [Карта агентов](#-карта-агентов)
- [Полный пайплайн](#-полный-пайплайн)
- [Что нового](#-что-нового)
- [Быстрый старт](#-быстрый-старт)
- [Конфигурация](#-конфигурация-окружения)
- [Безопасность](#-безопасность)
- [Dashboard](#-dashboard)
- [Стек](#-стек)
- [Качество и CI](#-качество-и-ci)
- [GEO и вертикали](#-geo-и-вертикали)
- [Структура репозитория](#-структура-репозитория)

---

## 🎯 Что это

UBT OS — оркестрированная система из **13 AI-агентов**, закрывающая весь цикл
партнёрского маркетинга на органике: генерация контента → очистка от
AI-маркеров → проверка на compliance → производство видео → прогрев
аккаунтов → публикация с UTM-трекингом. Роль намеренно сужена до
**генерации + безопасной доставки** — никакого research/поискового слоя
(конкуренты, тренды) не запускается на каждом цикле.

Ядро — **Claude Sonnet 5** (оркестратор) и **Claude Haiku 4.5** (рутина).
Агенты связаны n8n-воркфлоу и общим HTTP-слоем; состояние живёт в Supabase +
Redis; база знаний — в Obsidian Vault с git-синхронизацией.

> 💡 **Принцип:** пользователь — всегда финальный принимающий решение.
> Ничего не публикуется без явного подтверждения.

---

## ⚡ Почему это работает

- **🤖 Лаконичный цикл, без шума** — 13 агентов покрывают путь от идеи до конверсии, без ручного труда и без лишних поисковых/аналитических прогонов.
- **🛡 Безопасность контента** — трёхуровневый Compliance Gate (regex L1 → Claude L2/L3) ловит запрещённые клеймы до публикации.
- **🔐 Защищённый API** — timestamped HMAC с одноразовым Redis nonce для server-to-server вызовов, Bearer rollback внутри control plane и настраиваемый CORS.
- **♻️ Отказоустойчивость** — circuit breaker, distributed lock, dead-letter queue, budget guard против перерасхода токенов.
- **📈 Риски** — risk-скоринг аккаунтов в реальном времени, авто-пауза при критичных сигналах.
- **🧠 Синтез знаний раз в день** — A18 в конце дня (21:00) анализирует наши собственные результаты и пишет новое знание в `kb_entries`.
- **🎛 Управление без кода** — React-дашборд: запуск любого агента, чат с оркестратором, импорт аккаунтов.

---

## 🏗 Архитектура

```
                         ┌──────────────────────────┐
                         │   ORCHESTRATOR (Sonnet)  │
                         │  чат в контексте проекта │
                         └────────────┬─────────────┘
                                      │
        ┌──────────┬──────────┬──────┼──────┬──────────┬───────────┐
        ▼          ▼          ▼      ▼      ▼          ▼           ▼
     ┌──────┐ ┌────────┐ ┌────────┐ ┌────┐ ┌────────┐ ┌──────────┐ ┌────────┐
     │ Ядро │ │Контент │ │Compliance│Публик.│ │Медиа   │ │Прогрев+ │ │Знания  │
     │A13,14│ │A19,21,23│ │  A25   │ │A26+Dir│ │A30,34,35│ │Риск A28 │ │  A18   │
     └──────┘ └────────┘ └────────┘ └──────┘ └────────┘ └──────────┘ └────────┘
        │                                                                  │
        └────── Circuit Breaker · Budget Guard · Pipeline Lock · Dead Letter Queue ┘
                                      │
                ┌─────────────────────┼─────────────────────┐
                ▼                     ▼                     ▼
           ┌─────────┐          ┌──────────┐          ┌──────────┐
           │ Supabase│          │  Redis   │          │ Obsidian │
           │ 25+ табл│          │ (Upstash)│          │  Vault   │
           └─────────┘          └──────────┘          └──────────┘
```

---

## 🗺 Карта агентов

Роль намеренно сужена в июле 2026: убран весь research/поисковый слой
(конкуренты, тренды, крипы) — агенты теперь делают только генерацию видео и
безопасную доставку. Итого **13 агентов**.

### Ядро

| ID | Файл | Роль |
|----|------|------|
| A13 | `telegram_jitter.py` | Случайные задержки, human-behavior |
| A14 | `account_checker.py` | Здоровье аккаунта, ER, прокси, бан |
| A18 | `knowledge_synthesizer.py` | Синтез знаний (ежедневно 21:00 + воскресенье) → `kb_entries` |
| A28 | `warmup_manager.py` | 14-дневный прогрев, лимиты, инфра-валидация (состояние в Supabase) |

### Контент

| ID | Файл | Роль |
|----|------|------|
| A19 | `text_humanizer.py` | Stop-Slop: очистка AI-маркеров |
| A21 | `content_creator.py` | Before/After, хуки, UGC по Brand Voice |
| A23 | `youtube_creator.py` | Shorts/Long-form, retention-инжиниринг |

### Compliance, публикация и медиа

| ID | Файл | Роль |
|----|------|------|
| A25 | `compliance_gate.py` | Проверка контента: Regex L1 → Claude L2/L3 |
| A26 | `publer_publisher.py` | Publer API — TikTok/FB/IG/Pinterest + UTM |
| A30 | `higgsfield_agent.py` | UGC 9:16/16:9 · Shorts · Карусели |
| A34 | `caption_agent.py` | Авто-субтитры (ASS/SRT, TikTok-style) + ffmpeg burn |
| A35 | `tts_agent.py` | Озвучка faceless-видео (self-hosted TTS → ElevenLabs) |
| — | `pipelines/social_publisher.py` | Прямая публикация на 8 платформ через нативные API |
| A36 | `post_analytics_agent.py` | Нативная аналитика постов (impressions/reach/likes/comments/shares) |

### Убрано в рамках пересборки (июль 2026)

A12 `warming_state_machine` (мёртвый код, слился в A28), A15 `strategy_engine`,
A16 `revenue_analyst` (мёртвый), A17 `failure_recovery` (мёртвый, DLQ живёт в
`blotato_dlq.py`), A20 `trend_scraper`, A22 `ads_auditor`, A24
`obsidian_brain`, A27 `spy_analyzer`, A29 `prelanding_generator`, A31
`competitor_analyst`, A32 `trend_radar`, A33 `competitor_scraper`,
`transcription_agent`.

---

## 🔄 Полный пайплайн

```
A21 content_creator (хуки, before/after, UGC)
                  ↓
A19 text_humanizer (Stop-Slop очистка)
                  ↓
A25 compliance_gate (regex L1 → LLM L2/L3)
                  ↓
A30 higgsfield_agent (UGC / Shorts / Карусель) ── A34 caption + A35 TTS при нужде
                  ↓
media_storage: перенос из temp CDN провайдера в своё Storage (projects/{project}/{account})
                  ↓
[опционально] video_uniqualizer: 1 готовое видео → по копии на каждый другой
              аккаунт того же проекта (джиттер скорости/зума/яркости, без дублей)
                  ↓
A26 publer_publisher  ──или──  social_publisher (прямые API, 8 платформ)
                  ↓
Keitaro postback (UTM → конверсии)
```

`output` в запросе к пайплайну (`text`/`native`/`script` vs
`video`/`carousel`/`full`) решает, доходит ли цепочка до Higgsfield — белая
текстовая кампания не тянет за собой видеогенерацию.

**Параллельно:** A28 warmup_manager (прогрев новых аккаунтов) · A18
knowledge_synthesizer (ежедневно 21:00 + воскресенье — синтез собственных
результатов, не конкурентов, → `kb_entries`).

---

## 🆕 Что нового

### 🗂 Жизненный цикл видео: оригиналы отдельно, копии не плодятся (июль 2026)

Продолжение уникализатора — чтобы галерея не превращалась в кашу из
одинаковых роликов:

- **Общая галерея показывает только оригиналы** (`parent_video_id IS NULL`);
  копии видны исключительно в карточке проекта, свёрнутые под своим
  оригиналом («12 копий ▾»). Плюс фильтры по проекту/аккаунту/платформе/статусу.
- **Копии живут 24 часа** (`videos.expires_at`, `deploy/12_patch_video_lifecycle.sql`):
  почасовой n8n-крон (`video-cleanup.json` → `POST /video/cleanup-expired`)
  удаляет файл из Storage и помечает строку `status='expired'` —
  запись остаётся как аудит-след («у аккаунта была копия оригинала X»).
- **Без дублей**: повторный клик «На все аккаунты» пропускает аккаунты, у
  которых уже есть живая копия этого оригинала.
- **Каскадное удаление видео**: не устроил оригинал — `POST /video/delete`
  удаляет его вместе со всей веткой копий и их публикациями (`dry_run`
  сначала показывает, сколько всего удалится).

### 🎞 Своя папка для видео + уникализатор на аккаунты проекта (июль 2026)

Раньше готовое видео хранилось по временной CDN-ссылке провайдера
(Higgsfield/fal/Pexels) — ссылка истекала, а ролики разных проектов
не были никак разделены. Теперь:

- **`accounts.project_id`** (`deploy/11_patch_video_uniqualizer.sql`) — один
  аккаунт принадлежит ровно одному проекту (тому же, что и в разделе
  «Проекты»). Указывается при добавлении аккаунта.
- **`ubt_os/core/media_storage.py`** — единая точка загрузки в Supabase
  Storage; `HiggsFieldWorker` сразу после генерации перекладывает
  провайдерский temp URL в своё хранилище под
  `projects/{project_id}/{account_id}/…`, так что видео не теряются и не
  сваливаются в одну кучу.
- **Уникализатор** (`ubt_os/pipelines/video_uniqualizer.py`, `POST
  /video/uniqualize`) — из одного готового ролика делает по отдельной
  переэнкоженной копии на каждый ДРУГОЙ активный аккаунт того же проекта:
  джиттер скорости (±3%), лёгкий зум-кроп, яркость/контраст, случайное
  зеркалирование, сброс метаданных — достаточно, чтобы площадки не считали
  ролики дубликатами, без потери сути контента. Публикация остаётся
  отдельным ручным шагом.
- **Дашборд**: раздел «Проекты» → карточка проекта показывает привязанные
  аккаунты и их видео с кнопкой «🧬 На все аккаунты» у готового оригинала;
  раздел «Аккаунты» получил селектор проекта при добавлении.

### ✂️ Пересборка агентов: только генерация + безопасная доставка (июль 2026)

Полный пересмотр состава агентов — убран весь research/поисковый слой
(конкуренты, тренды, крипы), система сфокусирована на «просто генерируй
видео и доставляй безопасно». **27 → 13 агентов** (A13–A36):

- Удалены как мёртвый код: A12 `warming_state_machine`, A16 `revenue_analyst`,
  A17 `failure_recovery`.
- Удалены как избыточный поисковый слой: A20 `trend_scraper`, A22
  `ads_auditor`, A24 `obsidian_brain`, A27 `spy_analyzer`, A29
  `prelanding_generator`, A31 `competitor_analyst`, A32 `trend_radar`, A33
  `competitor_scraper`, `transcription_agent`, A15 `strategy_engine`.
- **A18 `knowledge_synthesizer` — не удалён, а починен.** Раньше писал в
  мёртвую легаси-таблицу; теперь ежедневно в 21:00 (+ воскресенье) пишет
  сводный отчёт о **собственных** результатах системы прямо в `kb_entries`
  (через `save_kb_entry()`) — оркестратор и дашборд видят новое знание сразу,
  без ручной синхронизации. `entry_key` с датой в хвосте — знания
  накапливаются, не перезаписываются.
- **A28 `warmup_manager` — переведён на Supabase.** Раньше состояние прогрева
  хранилось в локальном JSON-файле и терялось при пересборке контейнера;
  теперь всё живёт в таблице `accounts` (новые колонки —
  `deploy/10_patch_warmup_accounts.sql`), с защитой
  `shadow_banned`/`hard_banned`/`replaced`/`paused` от перезаписи чужого
  решения.
- Дашборд (`Agents.jsx`, `Launch.jsx`, `App.jsx`) и оркестраторский каталог
  приведены в соответствие — раздел «Тренды» убран целиком.

### 🧠 База знаний ×99 + UX-правила дашборда (июль 2026)

**Глубокое обучение системы** — оркестратор и агенты теперь опираются на
профессиональную базу знаний в таблице `kb_entries` (версионируемая,
`entry_key` = `process.platform.vertical.scheme`, ~**99 записей**), загружаемую
аддитивными сид-скриптами `deploy/seed_kb*.py`:

- **Блок A — партнёрки** (`seed_kb_affiliate.py`, 30): карта CPA-сетей по всем
  вертикалям (гемблинг, беттинг, нутра, финансы, товарка, крипто, дейтинг, mVAS,
  EdTech), гайды «как лить» по каждой паре платформа×вертикаль, compliance-матрица
  Meta/TikTok, воронки, бенчмарки ставок/CPA/минбюджетов.
- **Блок B — белые направления** (`seed_kb_white.py`, 16): воронки по нишам
  (строительство, туризм, авто-пригон, недвижимость, красота, фитнес, e-commerce,
  B2B), органический рост Telegram-каналов + монетизация, YouTube Shorts/Rutube.
- **Контентная часть** (`seed_kb_content.py`, 13): хуки (5 типов + окно 3 сек),
  форматы 2025, копирайтинг, стоп-слоп (маркеры AI-текста), тренды (звуки/хэштеги),
  производство через нейросети (Higgsfield/ElevenLabs/Whisper).

**Дашборд:**
- Раздел **«База знаний»** переписан на живые данные `kb_entries` с фильтрами по
  вертикали / схеме (white/grey/black) / категории; счётчик на дашборде читает
  `kb_entries`, а не легаси `knowledge_entries`.
- Раздел **«Клиенты» → «Проекты»**: CRUD (создать / переименовать / удалить)
  через меню «···»; база знаний проекта подтягивается из `kb_entries` по
  распознанной вертикали (название + категория → slug).
- **Правило UX**: все карточки-списки сворачиваются в группы через общий
  компонент `CollapsibleCard` (зафиксировано в `CLAUDE.md`).
- Все вызовы API идут через nginx. Единственный публичный backend-route —
  `GET /health/live`; `/orchestrator/chat`, диагностика и метрики требуют
  HMAC или Bearer-аутентификацию.

### 🔧 Аудит системы + починка CI и трёх скрытых багов (июль 2026)

Полный ресерч проекта (код, CI/CD, деплой, безопасность) — отчёт в
[`docs/audit-2026-07-01.md`](docs/audit-2026-07-01.md). Починено:

- **CI на main был красный**: бамп `supabase` 2.31 сломал типизацию
  `resp.data` (226 ошибок mypy в 14 файлах). Добавлен
  `ubt_os/utils/supabase_utils.py` (`rows`/`first_row`/`one_row`) —
  единая типобезопасная точка извлечения данных postgrest.
- **A14: проверка прокси молча не работала** — httpx ≥ 0.28 удалил аргумент
  `proxies`, TypeError глотался и каждый прокси считался мёртвым.
- **Higgsfield-воркер падал на каждой задаче** — `zpopmin` возвращает пары
  `(member, score)`, в `VideoJob.from_json` уходил весь кортеж.
- **Webhook-сервер** теперь отвечает `400` на битый JSON и `500` с логом при
  ошибке обработчика (раньше — обрыв соединения без ответа n8n).
- **docker-compose не пробрасывал `WEBHOOK_SECRET`/`AGENTS_API_TOKEN`** —
  контейнер agents работал в dev-режиме без аутентификации; добавлены также
  Publer/Firecrawl/Deepgram/OpenAI/`MEDIA_BUCKET`/`TTS_SERVER_URL`/CORS.
- **Dockerfile** теперь копирует `vertical_configs/` (файловый fallback
  VerticalLoader не попадал в образ).

### 📊 A36 `post_analytics_agent` — нативная аналитика по постам

Разбор конкурента ([Postiz](https://github.com/gitroomhq/postiz-app)) показал
реальный пробел: воронка конверсии и A22 `ads_auditor` работали только с
`revenue_events` (деньги) или ручным вводом — ни одной живой метрики
вовлечённости с самих площадок не было. Новый A36 синхронизирует
impressions/reach/views/likes/comments/shares/saves нативно через API
TikTok/YouTube/Instagram/Facebook/Pinterest/Threads/Twitter/LinkedIn для
каждого опубликованного поста, используя те же credentials, что и publisher.
Пишет снапшотами в `post_metrics` ([`deploy/07_patch_post_metrics.sql`](deploy/07_patch_post_metrics.sql)) —
видно рост метрик со временем, не только точку. Route `POST /analytics/sync`
или `agent: "post_analytics"` в `/agents/run`. Dashboard: раздел «Аналитика»
теперь показывает реальные таблицы по платформам и последним постам + кнопка
синхронизации. Агентов **27** (A12–A36).

### 🐛 Фикс: добавление аккаунтов Facebook/Pinterest

Дашборд позволял добавлять аккаунты facebook/pinterest, а схема `accounts` их
запрещала (CHECK), не имела колонок `proxy`/`publer_profile_id`/`account_type`
и требовала UUID вместо человекочитаемого `id` — из-за чего «Добавить аккаунт»
падал с ошибкой Supabase. Схема приведена к продукту: `id` **TEXT**, платформы
+facebook/+pinterest, недостающие колонки. Миграция существующих БД —
[`deploy/06_patch_accounts_align.sql`](deploy/06_patch_accounts_align.sql)
(в `make db-init`, идемпотентная). Проверено на реальном Postgres.

### Оркестратор знает всех агентов

Каталог оркестратора и диспетчер `/agents/run` расширены: теперь **все on-demand
агенты A19–A35** (включая новые A31–A35, transcription, social_publisher)
доступны оркестратору — он предлагает их в чате и роутит запросы вроде
«собери тренды» → A32/A33, «сделай субтитры» → A34, «озвучь скрипт» → A35.

### Релиз — июль 2026 (медиа)

**🎬 Медиа-агенты для органики**
- **A34 `caption_agent`** — строит стилизованные субтитры (ASS/SRT, TikTok-style, фразами по 2–4 слова) из word-таймингов Deepgram + ffmpeg-команда burn. Субтитры резко поднимают удержание. Route `POST /caption`.
- **A35 `tts_agent`** — озвучка faceless-видео: self-hosted TTS (`TTS_SERVER_URL`, Kokoro/Chatterbox) → fallback ElevenLabs, аудио в Supabase Storage. Route `POST /tts`.
- Dashboard: раздел **«Медиа»** — озвучка скрипта (плеер) и генерация субтитров (ffmpeg-команда + SRT-превью). Агентов **24 → 26** (A12–A35).

### Релиз — июль 2026

**🧩 Два новых агента (из ресерча open-source)**
- **A32 `trend_radar`** — ранжирует трендовые звуки/хэштеги под vertical/GEO через Claude и говорит, «на чём ехать прямо сейчас» (окно 3–5 дней до пика). Источник: `TREND_SOURCE_URL` или данные в запросе. Route `POST /trends/radar`.
- **A33 `competitor_scraper`** — тонкий клиент к self-hosted TikTok-скраперу (`TIKTOK_SCRAPER_URL`, совместим с Douyin_TikTok_Download_API): тянет топ-видео по хэштегу, нормализует в `competitor_signals` — которые читает A31. Замыкает разрыв: раньше крипы заносили вручную. Route `POST /competitor/scrape`.

**🖥 Dashboard**
- Новый раздел **«Тренды»**: Trend Radar (ранжирование + бриф) и живая лента крипов конкурентов с кнопкой сбора.

### Релиз — июнь 2026

**🔐 Безопасность**
- Двойная аутентификация агентского API: HMAC-SHA256 (n8n) + Bearer-токен (dashboard).
- Настраиваемый CORS-origin и bind-host вместо хардкода.

**🧩 Новые возможности**
- **A31 competitor_analyst** — анализ хуков конкурентов на собственном LLM-пайплайне.
- **transcription_agent** — транскрипция видео через Deepgram с fallback на OpenAI Whisper + извлечение хука.
- **social_publisher** — прямая публикация на **8 платформ** (TikTok, YouTube, Instagram, Facebook, Pinterest, Threads, X, LinkedIn) через нативные API + presigned S3.

**🛠 Качество и устойчивость**
- Исправлен критический баг fallback-режима (битый импорт circuit breaker).
- Исправлен runtime-баг суточного отчёта DLQ.
- Устойчивый парсинг JSON из ответов LLM (даже с текстом вокруг).
- Все `datetime.utcnow()` → timezone-aware.

**🖥 Dashboard (React 18 + Vite)**
- Конфигурация через `VITE_*` env — деплой на любой сервер; `VITE_AGENTS_SERVER=""` → same-origin (**работает за nginx без порта**).
- Баннер ошибок API вместо молчаливых нулей; revenue считается серверным aggregate с fallback.
- Hash-роутинг (deep-link секций, кнопка «назад», сохранение при refresh).
- Доступность: `aria-current` / `aria-label` / `aria-hidden`.
- Актуализированы данные: 22 агента (A12–A31), платформы TikTok/Facebook/Instagram/Pinterest.
- ESLint + **9 Vitest-тестов**; пофикшены реальные баги (missing keys, `target=_blank`, кавычки).

**🗄 База данных и прямая публикация**
- `make db-init` применяет все **12 схем** (включая таблицы новых агентов: `hook_templates`, `competitor_signals`, `transcriptions`, `direct_publish_*`).
- Креды платформ для прямой публикации — per-account в таблице
  `direct_publish_accounts`; Phase 1 поддерживает AES-256-GCM envelope
  encryption, проверяемый backfill и ротацию ключей через
  `python -m ubt_os.cli.integration_tokens`.

**✅ CI стал зелёным (5 джобов)**
- `ruff` — 0 ошибок (было 80), добавлен конфиг под стиль проекта.
- `mypy` — 0 ошибок (было 130).
- `pytest` — 58 тестов (compliance regex, JSON-парсинг, dual-auth и др.).
- `bandit` — 0 предупреждений.
- `dashboard` — eslint + vitest + build на каждый push/PR.

**📚 Документация**
- Добавлены `.env.template`, `dashboard/.env.example`, `CLAUDE.md`, `pyproject.toml`.
- Полностью переоформлён README, changelog поддерживается в актуальном состоянии.

---

## 🚀 Быстрый старт

```bash
# 1. Клонировать
git clone https://github.com/spro100/ubt-os.git
cd ubt-os

# 2. Окружение — скопировать шаблон и заполнить ключи
cp .env.template .env
#   минимум: ANTHROPIC_API_KEY, SUPABASE_URL, SUPABASE_SERVICE_KEY, REDIS_URL

# 3. Зависимости
pip install -r deploy/requirements.txt

# 4. Запустить агентский сервер (:8080)
python -m ubt_os.main

# 5. Опционально: versioned API gateway (:8081, флаг выключен по умолчанию)
python -m ubt_os.api

# 6. Dashboard (React 18 + Vite)
cd dashboard && npm install && npm run dev
```

Через Docker:

```bash
docker compose up -d
```

---

## ⚙️ Конфигурация окружения

Все переменные описаны в [`.env.template`](.env.template). Ключевые:

```bash
# Обязательны
ANTHROPIC_API_KEY=...          # Claude API
SUPABASE_URL=...               # Supabase project URL
SUPABASE_SERVICE_KEY=...       # service_role key (только сервер!)
REDIS_URL=...                  # Upstash Redis

# Безопасность
WEBHOOK_SECRET=...             # HMAC-подпись server-to-server запросов
WEBHOOK_SIGNATURE_V2=false     # true после signed-request canary
WEBHOOK_MAX_CLOCK_SKEW_SECONDS=300
WEBHOOK_REPLAY_TTL_SECONDS=660
AGENTS_API_TOKEN=...           # Bearer-токен для dashboard
CORS_ALLOW_ORIGINS=https://... # явный allowlist доменов dashboard
SECURITY_STRICT_AUTH=true      # default-deny при отсутствии ключей
MAX_REQUEST_BODY_BYTES=15728640

# Versioned API gateway (Phase 1)
NEW_API_ENABLED=false           # включать только после staging-проверок
API_PORT=8081
LEGACY_API_BASE_URL=http://agents:8080
LEGACY_API_TIMEOUT_SECONDS=180
IDEMPOTENCY_TTL_SECONDS=86400

# Dashboard BFF session boundary (выключен до TLS и staging-проверок)
DASHBOARD_BFF_ENABLED=false
SUPABASE_PUBLISHABLE_KEY=...
SUPABASE_AUTH_TIMEOUT_SECONDS=10
SESSION_COOKIE_SECURE=true
SESSION_REFRESH_MAX_AGE_SECONDS=2592000

# Возможности
PUBLER_API_KEY=...             # A26 публикация
HIGGSFIELD_API_KEY=...         # A30 видео
DEEPGRAM_API_KEY=...           # A34 word-тайминги для субтитров
```

> ⚠️ Файл `.env` в `.gitignore` — секреты **никогда** не коммитятся.

---

## 🔐 Безопасность

Агентский HTTP-сервер использует **двойную аутентификацию** — запрос проходит,
если выполнен **любой** из путей:

| Источник | Механизм | Заголовок | Ключ |
|----------|----------|-----------|------|
| n8n / сервер | Timestamped HMAC-SHA256 + Redis nonce | `X-Webhook-Signature`, `X-Webhook-Timestamp`, `X-Webhook-Nonce` | `WEBHOOK_SECRET` |
| Dashboard / браузер | Bearer-токен | `Authorization: Bearer …` | `AGENTS_API_TOKEN` |

По умолчанию сервер работает в режиме **default-deny**: если ключи не заданы,
все маршруты, кроме `GET /health/live`, возвращают `401`. Старое открытое
поведение доступно только как аварийный rollback через
`SECURITY_STRICT_AUTH=false`. **Чек-лист продакшена:**

Новый gateway обслуживает только `/api/v1/*` и не заменяет legacy одним
переключением. Его защищённые маршруты скрыты, пока
`NEW_API_ENABLED=false`. `POST /api/v1/orchestrator/chat` требует
`Idempotency-Key`: повтор с тем же телом возвращает сохранённый ответ, а
повтор с другим телом — `409`. OpenAPI доступен после аутентификации по
`GET /api/v1/openapi.json`. Порядок rollout/rollback описан в
[`ADR 0002`](docs/adr/0002-api-v1-strangler-gateway.md).

Следующий security-инкремент добавляет выключенную по умолчанию Supabase
session boundary: `/api/v1/auth/login`, `/api/v1/auth/refresh` и
`/api/v1/auth/session`. Access/refresh tokens хранятся только в
HttpOnly/Secure/SameSite=Strict cookies и проверяются сервером через Supabase
Auth. Это основа будущего BFF; текущий dashboard пока не переключён и старые
browser keys этим PR ещё не удаляются. Rollout и ограничения описаны в
[`ADR 0003`](docs/adr/0003-dashboard-bff-session-boundary.md).

Серверный compatibility-роут
`POST /api/v1/dashboard/actions/{action}` принимает только закрытый enum
действий и проксирует их на жёстко заданные legacy-path. Требуется проверенная
cookie-сессия, точный trusted `Origin` и `Idempotency-Key`; legacy credential
добавляется только на сервере. См.
[`ADR 0004`](docs/adr/0004-dashboard-bff-action-proxy.md).

Dashboard-клиент переключается независимо через
`VITE_DASHBOARD_BFF_ENABLED`. В BFF-режиме `AuthGate` проверяет
Supabase-сессию, показывает форму входа, выполняет refresh/logout и отправляет
agent-вызовы только через cookie-authenticated allowlist. Команда
`npm run check:bff-bundle` гарантирует, что BFF-сборка не содержит маркеров
legacy Agents credential. Rollout и rollback описаны в
[`ADR 0005`](docs/adr/0005-dashboard-bff-client-rollout.md).

В том же BFF-режиме раздел Pipeline получает только `id/name/active` через
серверный allowlist. `N8N_API_KEY` хранится в окружении API gateway, а форма
ключа и прямые ссылки на n8n control plane не попадают в BFF-сборку. Ротация,
поэтапное включение и rollback описаны в
[`ADR 0006`](docs/adr/0006-server-side-n8n-control.md).

Production BFF дополнительно требует `DASHBOARD_ALLOWED_USER_IDS` — allowlist
неизменяемых Supabase Auth user IDs. Проверка выполняется при login, refresh и
на каждом cookie-authenticated запросе; детали и rollback находятся в
[`ADR 0007`](docs/adr/0007-dashboard-bootstrap-user-allowlist.md).

Read-only business data в BFF-режиме также проходит через закрытые enum
contracts `/api/v1/dashboard/data/*`: browser не передаёт произвольные
PostgREST table/query, а gateway использует server-only
`SUPABASE_SERVICE_KEY`, лимиты ответа и field allowlist. Mutations и RLS
намеренно вынесены в следующие отдельные rollout-шаги. См.
[`ADR 0008`](docs/adr/0008-dashboard-data-read-bff.md).

Account/project mutations в BFF-режиме проходят только через семь типизированных
маршрутов `/api/v1/dashboard/data/*`. Каждый write требует verified allowlisted
cookie-session, trusted `Origin` и `Idempotency-Key`; gateway сам выбирает
таблицу/фильтр и использует `SUPABASE_SERVICE_KEY`. Команда
`npm run check:bff-bundle` также запрещает `/rest/v1`, Supabase URL/key markers
и `apikey`, поэтому production BFF не содержит прямого PostgREST-доступа.
Legacy build сохранён отдельно для rollback до RLS. См.
[`ADR 0009`](docs/adr/0009-dashboard-data-mutation-bff.md).

После BFF read/write parity migration `deploy/13_enable_rls.sql` включает
`ENABLE + FORCE RLS` для application-owned таблиц и отзывает прямые права
`PUBLIC/anon/authenticated` на таблицы, views, sequences и routines. До
появления workspace membership в Phase 2 разрешён только server-side
`service_role`; broad legacy grants возвращаются исключительно отдельным
аварийным rollback. Backup, rollout, проверки и restore drill описаны в
[`ADR 0010`](docs/adr/0010-phase1-rls-deny-by-default.md) и
[`RLS runbook`](docs/runbooks/rls-rollout.md).

Production ingress использует только
[`deploy/nginx-tls.conf.template`](deploy/nginx-tls.conf.template): HTTP
оставлен для ACME и `308` redirect, dashboard/API работают на TLS 1.2/1.3,
LiteLLM и остальные control-plane порты не публикуются. HSTS включается
отдельно после проверки сертификата и renewal. Автоматический deploy по push
отключён; production workflow требует ручного подтверждения и всегда
публикует BFF bundle. См. [`ADR 0011`](docs/adr/0011-tls-and-closed-control-plane.md)
и [`TLS runbook`](docs/runbooks/tls-control-plane-rollout.md).

- [ ] Заданы `WEBHOOK_SECRET` и `AGENTS_API_TOKEN`
- [ ] `SECURITY_STRICT_AUTH=true`
- [ ] `CORS_ALLOW_ORIGINS` содержит только доверенные origin (не `*`)
- [ ] `DASHBOARD_ALLOWED_USER_IDS` содержит только подтверждённых операторов
- [ ] BFF включается только после TLS; `SESSION_COOKIE_SECURE=true`
- [ ] Трафик через nginx + TLS ([`deploy/nginx.conf`](deploy/nginx.conf), `certbot`)
- [ ] Порты 3000/5678/8080/4000 закрыты в firewall, наружу только 80/443
- [ ] Применён `deploy/13_enable_rls.sql`; anon/authenticated не имеют прямых grants, BFF работает через server-only service role

---

## 🖥 Dashboard

React 18 + Vite SPA с live-данными из Supabase. Списки-справочники во всех
разделах сворачиваются в группы (общий компонент `CollapsibleCard`).

| Раздел | Что показывает |
|--------|----------------|
| **Дашборд** | приоритеты, статистика в реальном времени (знания из `kb_entries`) |
| **Проекты** | список проектов + CRUD (создать / переименовать / удалить через меню «···»), чат с оркестратором → создание заданий, база знаний проекта по вертикали |
| **Аккаунты** | TikTok/FB/IG, добавление + запуск A28 прогрева |
| **Контент** | производственный пайплайн, история публикаций |
| **Запуск агентов** | веб-интерфейс для всех агентов без кода |
| **Агенты** | инвентарь, статусы, схема пайплайна |
| **Медиа** | TTS-озвучка, авто-субтитры |
| **Аналитика** | выручка, нативные метрики постов (A36), партнёрские условия |
| **База знаний** | ~99 записей `kb_entries` с фильтрами по вертикали / схеме / категории |
| **Инфраструктура** | сервер, сервисы, Supabase |

> 🖥 Собранный SPA лежит в `dashboard-static/` (в git, раздаётся nginx на :80).
> После правок: `cd dashboard && npm run build && cp -r dist/* ../dashboard-static/`,
> затем commit `dashboard/src` + `dashboard-static/`. На сервере — просто `git pull`.

---

## 🧰 Стек

| Слой | Технология |
|------|-----------|
| AI | Claude Sonnet 5 (оркестратор) + Claude Haiku 4.5 (рутина) |
| Видео | Higgsfield AI API · Deepgram (word-тайминги для субтитров) |
| Публикация | Publer API + прямые нативные API (8 платформ) |
| Автоматизация | n8n self-hosted |
| База данных | Supabase (PostgreSQL, 25+ таблиц) + Redis (Upstash) |
| Трекинг | Keitaro UTM + Postback |
| Прокси | IPRoyal (mobile) + Airalo eSIM |
| Браузеры | Dolphin Anty (anti-detect, multi-account) |
| Память | Obsidian Vault + GitHub sync |
| Dashboard | React 18 + Vite |

---

## 🧪 Качество и CI

CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) на каждый push:

```bash
pip install -r deploy/requirements-dev.txt

ruff check ubt_os/                          # линтинг      ✅ 0 ошибок
mypy ubt_os/ --ignore-missing-imports       # типы         ✅ 0 ошибок
pytest tests/ -v                            # 304 теста    ✅ зелёные
bandit -r ubt_os/ -ll                       # безопасность ✅ 0 предупреждений
pip-audit -r deploy/requirements.txt         # Python CVE   ✅ 0 известных
cd dashboard && npm audit --omit=dev \
  --audit-level=high                         # prod npm CVE  ✅ gate
```

### Durable security audit and Telegram identity foundation

Migration `deploy/15_security_audit_telegram_identity.sql` adds the private,
append-only `security_audit_events` table and server-only
`telegram_identity_bindings`. The API flag `SECURITY_AUDIT_V2` is disabled by
default; after the guarded migration and schema preflight it makes privileged
dashboard BFF writes fail closed when their audit intent cannot be persisted.
Raw idempotency keys and resource identifiers are not stored.

This is Telegram identity groundwork only: it exposes no bot endpoint and
grants no workspace access. Rollout and non-destructive rollback are described
in [`ADR 0015`](docs/adr/0015-security-audit-telegram-identity.md) and the
[`security foundation runbook`](docs/runbooks/security-foundation-rollout.md).

Phase 1 repository evidence is validated by
`python -m ubt_os.cli.phase1_security_gate`. The code gate covers all 20
mandatory security controls. Production pilots remain blocked until the
environment-specific probes in the
[`external security checklist`](docs/security/phase1-external-security-checklist.md)
are independently recorded as passed.

### Canonical workspace/project domain (Phase 2)

`deploy/16_domain_foundation.sql` adds workspace tenancy, members/roles,
canonical projects, markets, campaigns, sources/offers, the extensible
monetization catalog, and immutable policy versions beside legacy
`vertical_configs`. The typed `/api/v1/workspaces/...` routes are hidden by
default with `DOMAIN_V2=false`; mutations are server-side, idempotent,
workspace-authorized, and audited.

Migration, isolation canary, rollout, and non-destructive rollback are
described in
[`ADR 0016`](docs/adr/0016-phase2-domain-foundation.md) and the
[`domain foundation runbook`](docs/runbooks/domain-foundation-rollout.md).

### Server Tasks and durable jobs (Phase 2)

`deploy/17_server_tasks_durable_jobs.sql` moves canonical Tasks out of browser
storage and adds Postgres-owned jobs, lease heartbeats, attempt history,
bounded exponential retry, concurrency keys, cancellation, and DLQ state.
Task approval atomically enqueues a job; workers can only complete it with the
active lease token. The dashboard reads tenant-scoped task/job pages through
the authenticated API and contains no `ubt_tasks` storage path.

Migration, restart/lease canary, rollout, and non-destructive rollback are
described in
[`ADR 0017`](docs/adr/0017-server-tasks-durable-jobs.md) and the
[`Phase 2 operations runbook`](docs/runbooks/phase2-operations-rollout.md).

### Policy-aware orchestrator control plane (Phase 3)

`deploy/18_orchestrator_control_plane.sql` adds Strategy Lab and project-bound
threads, immutable-policy action checks, autonomy levels, approvals, execution
records, append-only audit, and workspace emergency pause. Approved or bounded
actions become durable `orchestrator.action` jobs. The dedicated claim RPC
returns no work while paused, and the worker executes only registered handlers.

The rollout is disabled by default with `ORCHESTRATOR_V3=false`. Migration,
canary, runtime rollback, and empty-only compensation are described in
[`ADR 0018`](docs/adr/0018-orchestrator-control-plane.md) and the
[`Phase 3 runbook`](docs/runbooks/orchestrator-control-rollout.md).

Конфигурация ruff и mypy — в [`pyproject.toml`](pyproject.toml). Покрытие:
аутентификация (dual-auth), compliance-regex (L1), парсинг JSON из LLM,
circuit breaker, логирование, vault-path, warmup manager (A28, Supabase
state), knowledge synthesizer (A18, `kb_entries`), caption, TTS, post
analytics.

---

## 🌍 GEO и вертикали

| GEO | Часовой пояс | TikTok | Facebook |
|-----|-------------|--------|----------|
| US | ET (UTC-5) | 07:00, 12:00, 19:00 | 09:00, 13:00, 20:00 |
| BR | BRT (UTC-3) | 08:00, 13:00, 21:00 | 10:00, 14:00, 21:00 |
| MX | CST (UTC-6) | 07:00, 14:00, 20:00 | 09:00, 13:00, 19:00 |
| DE | CET (UTC+1) | 06:00, 12:00, 18:00 | 08:00, 12:00, 18:00 |
| PL | CET (UTC+1) | 07:00, 13:00, 20:00 | 09:00, 13:00, 19:00 |

**Вертикали:** `1win.yaml` (betting, GEO BR/MX/TR, CPA $25) · `dr_cash.yaml`
(nutra COD, GEO US/BR/MX/DE/PL).

---

## 📁 Структура репозитория

```
ubt-os/
├── ubt_os/
│   ├── agents/              # A13–A36, 13 агентов — генерация + доставка, без research
│   ├── core/                # circuit breaker, budget guard, pipeline lock, risk engine, kb_writer, media_storage
│   ├── pipelines/           # Higgsfield queue/worker, video_uniqualizer, DLQ, social_publisher
│   ├── utils/               # attribution, Obsidian git sync, LLM utils
│   └── main.py              # HTTP-сервер :8080, webhook от n8n, dual-auth
│
├── dashboard/               # React 18 + Vite SPA (src/components/CollapsibleCard.jsx)
├── dashboard-static/        # собранный SPA (в git, раздаётся nginx)
├── vertical_configs/        # 1win.yaml, dr_cash.yaml, sample_configs.yaml
├── .claude/skills/          # Claude Code скиллы (/publer, /prelanding, /higgsfield …)
├── obsidian-vault/          # База знаний (wiki-страницы)
├── deploy/                  # Dockerfile, SQL-схемы, nginx, LiteLLM config
│   ├── seed_kb*.py          # сиды kb_entries (base + affiliate + white + content)
│   ├── 10_patch_warmup_accounts.sql   # A28 инфра-колонки на accounts
│   ├── 11_patch_video_uniqualizer.sql # accounts.project_id, videos.account_id/parent_video_id
│   └── 12_patch_video_lifecycle.sql   # videos.expires_at, status 'expired' (24ч TTL копий)
├── n8n/workflows/           # воркфлоу (JSON), включая video-cleanup.json (почасовой крон)
├── docs/                    # аудиты и отчёты ресерча
├── tests/                   # pytest (137 тестов)
├── .env.template            # шаблон переменных окружения
├── pyproject.toml           # конфиг ruff + mypy
└── CLAUDE.md                # гайд для AI-ассистентов + UI-правила
```

---

<div align="center">

<br/>

**UBT OS** — *built with [Claude Code](https://claude.com/claude-code)*

*User is always the final decision-maker. Nothing executes without explicit approval.*

</div>
