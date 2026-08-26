# ADR 0029: Базовый уровень attribution — Account, не Creative

- Статус: принят
- Дата: 2026-08-26

## Контекст

Для bio-трафика (Instagram/TikTok/YouTube bio-ссылка) платформы, как
правило, технически не дают надёжной привязки конкретного клика/конверсии
к конкретному creative/публикации — только к аккаунту в целом (через его
единственную bio-ссылку). Обещать creative-level attribution там, где
платформа её не предоставляет, создаёт недостоверную аналитику.

## Решение

Раздельные, не смешиваемые модели:

1. **Tracking/attribution baseline (для bio-трафика):**

   ```
   Project → Platform → Account → Tracking Link → Click → Conversion → Revenue → ROI
   ```

2. **Creative/publication performance (отдельно, всегда доступно там, где
   платформа отдаёт метрики):**

   ```
   Creative → Publication → Views → Likes → Comments → Shares → other platform metrics
   ```

3. Creative-level *conversion* attribution используется только там, где она
   технически возможна или обоснованно рассчитываема (например: отдельная
   deep-link на публикацию, платформа отдаёт post-level click data, и т.п.)
   — никогда не обещается по умолчанию.

## Текущий статус

`content-os` уже хранит publication-level метрики (`publication_metrics`,
`publication_analyses`) — это уровень 2 (Creative/publication performance),
частично реализован. Уровень 1 (Project→Platform→Account→Click→Conversion)
не реализован нигде в production-стеке. **PARTIAL** (уровень 2), **PLANNED**
(уровень 1).
