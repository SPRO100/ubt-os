# ADR 0028: Tracking Provider abstraction — Internal Tracker baseline, Keitaro optional

- Статус: принят (архитектура), реализация — PLANNED
- Дата: 2026-08-26

## Контекст

Сегодня в production-стеке нет никакого tracking layer вообще: ни
internal, ни Keitaro-интеграции нет ни в `content-os`, ни в `AutoSocial`.
Keitaro упоминается только в исторических/маркетинговых текстах README.

Core-контур уже принял для себя эквивалентный принцип: "прямые лиды и
расчёт себестоимости должны продолжать работать, даже если внешний
трекер временно недоступен или вообще не установлен" (ADR 0022). Это ADR
переносит тот же принцип на уровень canonical system architecture,
независимо от того, какой контур в итоге его реализует.

## Решение

1. UBT-OS не должен иметь обязательную (hard) зависимость от Keitaro.
2. Вводится абстракция **Tracking Provider** с возможными реализациями:
   - Internal Traffic Router / Tracker (baseline, минимальный: redirect,
     click tracking, tracking ID, conversion/postback receiver,
     project/account attribution);
   - Keitaro (optional integration);
   - другие внешние трекеры в будущем.
3. Keitaro — optional provider, не фундамент системы. Отсутствие Keitaro
   не должно блокировать базовую tracking-функциональность.

## Текущий статус

Ни один provider (internal или Keitaro) не реализован в production-стеке
сейчас. **PLANNED.** Реализация Internal Tracker не начинается в рамках
этого ADR — см. `README.md`, "Do Not Start Yet".
