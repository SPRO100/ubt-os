/**
 * Profit Center — revenue, cost, profit and attribution quality.
 *
 * Currencies are reported separately and never summed without a confirmed
 * rate. A single reassuring total across USDT, USD and RUB would be an
 * invented number, and this is the screen where an invented number does the
 * most damage.
 *
 * Attribution coverage is shown beside the money rather than below it. A
 * profit figure computed from half the conversions is a different claim from
 * the same figure computed from all of them.
 *
 * `economics`/`attribution`/`rounding` below read the legacy
 * `control-surfaces/profit-center` route -- untouched by anything in this
 * file. `projectProfitCenter` is the real, separate Project Profit Center
 * canonical read model (PR #169, `/workspaces/{id}/projects/{id}/
 * profit-center`): revenue, payouts, costs, content costs and profit as
 * their own per-currency blocks, conversion quality, ROI/ROAS gated on the
 * server's own confirmation, and full provenance/freshness/completeness/
 * availability. Nothing here computes a cross-currency total, a trend, or a
 * conversion rate the response did not already provide.
 *
 * `inputRole`/`onCreate*`/`create*Outcome` below are the Project Economics
 * Input Core (PR #174, `docs/design/project-economics-input-v4-binding-
 * plan.md`) -- four owner-only, append-only manual-entry forms (conversion/
 * payout/regular cost/content cost). There is no read/list/history route for
 * any of them, so this file never shows one: only the most recent
 * submission's own server-confirmed record and its input-period-scoped
 * Profit Center reading are ever displayed, and both disappear the moment a
 * new submission of that same form replaces them -- never persisted, never
 * called "history". Correction/reversal is the same form as the original
 * operation with its own `event_kind`/`supersedes_id` (or `source_event_id`)
 * + reason fields revealed, never a fifth screen.
 */
import { useEffect, useState } from 'react'
import { DataState, formatMoney } from '../contracts'
import { Envelope } from '../states'
import { Card, Empty, Field, MoneyRow, Stat } from '../ui'

const CONVERSION_STATUSES = ['pending', 'qualified', 'approved', 'paid', 'rejected', 'cancelled', 'reversed']
const PAYOUT_EVENT_KINDS = ['payment', 'reversal', 'adjustment']
const PAYOUT_DIRECTIONS = ['credit', 'debit']
const PAYOUT_STATUSES = ['pending', 'confirmed', 'reversed']
const COST_STATUSES = ['estimated', 'committed', 'incurred', 'credited', 'voided']
const COST_EVENT_KINDS = ['source', 'adjustment']
const CONTENT_COST_EVENT_KINDS = ['incurred', 'adjustment']
const CONTENT_COST_ENTITY_TYPES = ['blueprint', 'master', 'revision', 'platform_variant', 'account_edition', 'experiment']
const CONTENT_COST_COMPONENTS = [
  'research', 'copy_generation', 'image_generation', 'video_generation', 'tts', 'rendering', 'adaptation', 'human_review', 'other',
]

const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
/** The real backend currency pattern (`money_contracts.py::_CURRENCY_PATTERN`) -- wider than `formatMoney()`'s own three known currencies, see the design plan §4.1. */
const CURRENCY_PATTERN = /^[A-Z0-9]{3,12}$/
const DECIMAL_PATTERN = /^\d+(\.\d+)?$/

function SelectField({ label, value, onChange, options, disabled }) {
  return (
    <Field label={label}>
      <select className="v4-switcher" value={value} onChange={event => onChange(event.target.value)} disabled={disabled}>
        {options.map(option => (
          <option key={option} value={option}>
            {option}
          </option>
        ))}
      </select>
    </Field>
  )
}

const BLOCK_STATUS_LABELS = Object.freeze({
  ready: 'Данные полные',
  empty: 'Пусто',
  partial: 'Данные неполные',
  unavailable: 'Источник недоступен',
})

const FRESHNESS_LABELS = Object.freeze({
  fresh: 'Свежее',
  stale: 'Устарело',
  unknown: 'Неизвестно',
})

const COMPLETENESS_LABELS = Object.freeze({
  complete: 'Полные',
  partial: 'Частичные',
  unavailable: 'Недоступны',
})

/**
 * Converts a `datetime-local` input's naive wall-clock value into a real
 * UTC instant. Unlike `ContentCalendar.jsx`'s deliberately-naive
 * `desiredLocalAt` (a calendar wall-clock the server itself treats as
 * local), the real Profit Center route requires a genuinely timezone-aware
 * timestamp (422 `profit_period_timezone_required` for a naive one) -- this
 * conversion is required to satisfy that contract, not an invented
 * shortcut.
 */
function toIsoInstant(datetimeLocalValue) {
  if (!datetimeLocalValue) return null
  const parsed = new Date(datetimeLocalValue)
  return Number.isNaN(parsed.getTime()) ? null : parsed.toISOString()
}

function toDatetimeLocalValue(isoValue) {
  if (!isoValue) return ''
  const parsed = new Date(isoValue)
  if (Number.isNaN(parsed.getTime())) return ''
  const pad = n => String(n).padStart(2, '0')
  return (
    `${parsed.getFullYear()}-${pad(parsed.getMonth() + 1)}-${pad(parsed.getDate())}` +
    `T${pad(parsed.getHours())}:${pad(parsed.getMinutes())}`
  )
}

/**
 * The operator's own read-only period selector -- there is no mutation
 * here, only a different set of query parameters for the same GET the
 * section already auto-fetches on load with a default 30-day window.
 */
function PeriodForm({ onSetPeriod, periodStart, periodEnd, busy }) {
  const [start, setStart] = useState(() => toDatetimeLocalValue(periodStart))
  const [end, setEnd] = useState(() => toDatetimeLocalValue(periodEnd))
  const [attemptedSubmit, setAttemptedSubmit] = useState(false)

  useEffect(() => {
    if (periodStart) setStart(toDatetimeLocalValue(periodStart))
  }, [periodStart])
  useEffect(() => {
    if (periodEnd) setEnd(toDatetimeLocalValue(periodEnd))
  }, [periodEnd])

  if (!onSetPeriod) return null

  const startIso = toIsoInstant(start)
  const endIso = toIsoInstant(end)
  const invalid = !startIso || !endIso || startIso >= endIso

  return (
    <form
      className="v4-thread__composer"
      onSubmit={event => {
        event.preventDefault()
        setAttemptedSubmit(true)
        if (invalid) return
        onSetPeriod(startIso, endIso)
      }}
    >
      <Field label="Начало периода">
        <input
          className="v4-thread__input"
          type="datetime-local"
          value={start}
          onChange={event => setStart(event.target.value)}
          disabled={busy}
        />
      </Field>
      <Field label="Конец периода">
        <input
          className="v4-thread__input"
          type="datetime-local"
          value={end}
          onChange={event => setEnd(event.target.value)}
          disabled={busy}
        />
      </Field>
      <button type="submit" className="v4-thread__send" disabled={busy || invalid}>
        Показать за период
      </button>
      {attemptedSubmit && invalid ? (
        <p className="v4-row__meta" role="alert">
          Конец периода должен быть позже начала.
        </p>
      ) : null}
    </form>
  )
}

/** One money block (revenue/payouts/costs/contentCosts/profit) -- its own status and uncertainty, amounts always per-currency, never summed. */
function MoneyBlockRow({ label, block }) {
  if (!block) return null
  return (
    <li className="v4-row" data-block-status={block.status}>
      <span className="v4-row__title">{label}</span>
      <span className="v4-row__spacer" />
      <span className="v4-row__meta">{BLOCK_STATUS_LABELS[block.status] || block.status}</span>
      <span className="v4-row__meta">
        {(block.amounts || []).length ? block.amounts.map(entry => formatMoney(entry)).join(' · ') : '—'}
      </span>
      {(block.uncertainty || []).length ? (
        <span className="v4-row__meta">{block.uncertainty.join(', ')}</span>
      ) : null}
    </li>
  )
}

/** ROI/ROAS -- only ever a number when the server itself marked the ratio `available`; otherwise the real uncertainty, never a fabricated value. */
function RatioRow({ label, ratio }) {
  if (!ratio) return null
  if (ratio.status !== 'available') {
    return (
      <li className="v4-row" data-ratio-status={ratio.status}>
        <span className="v4-row__title">{label}</span>
        <span className="v4-row__spacer" />
        <span className="v4-row__meta">
          Недоступно{(ratio.uncertainty || []).length ? `: ${ratio.uncertainty.join(', ')}` : ''}
        </span>
      </li>
    )
  }
  return (
    <li className="v4-row" data-ratio-status="available">
      <span className="v4-row__title">{label}</span>
      <span className="v4-row__spacer" />
      <span className="v4-row__meta">
        {typeof ratio.value === 'number' ? ratio.value.toFixed(3) : '—'}
        {ratio.numerator && ratio.denominator ? ` (${formatMoney(ratio.numerator)} / ${formatMoney(ratio.denominator)})` : ''}
      </span>
    </li>
  )
}

function ConversionsSummary({ conversions }) {
  if (!conversions) return null
  return (
    <ul className="v4-stats">
      <Stat label="Всего конверсий" value={conversions.total ?? 0} />
      <Stat label="Атрибутировано" value={conversions.attributed ?? 0} />
      <Stat label="Без атрибуции" value={conversions.attribution_unknown ?? 0} />
      <Stat label="Не завершены" value={conversions.pending ?? 0} />
      <Stat label="Отменено" value={conversions.reversed ?? 0} />
      <Stat
        label="Покрытие атрибуции"
        value={typeof conversions.coverage === 'number' ? `${Math.round(conversions.coverage * 100)}%` : '—'}
      />
    </ul>
  )
}

/** Real provenance per source table -- freshness/completeness/count/reason, exactly as the server reported it. */
function ProvenanceTable({ provenance }) {
  const sources = provenance || []
  if (!sources.length) return <Empty>Provenance не сообщена.</Empty>
  return (
    <div className="v4-table-wrap">
      <table className="v4-table">
        <thead>
          <tr>
            <th scope="col">Источник</th>
            <th scope="col">Свежесть</th>
            <th scope="col">Полнота</th>
            <th scope="col">Записей</th>
            <th scope="col">Причина</th>
          </tr>
        </thead>
        <tbody>
          {sources.map((source, index) => (
            <tr key={`${source.source_table}-${index}`}>
              <td>{source.source_table}</td>
              <td>{FRESHNESS_LABELS[source.freshness] || source.freshness}</td>
              <td>{COMPLETENESS_LABELS[source.completeness] || source.completeness}</td>
              <td>{source.source_count ?? 0}</td>
              <td style={{ whiteSpace: 'normal' }}>{source.reason || '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function AvailabilityList({ availability }) {
  const entries = Object.entries(availability || {})
  if (!entries.length) return null
  return (
    <ul className="v4-list">
      {entries.map(([table, status]) => (
        <li key={table} className="v4-row">
          <span className="v4-row__title">{table}</span>
          <span className="v4-row__spacer" />
          <span className="v4-row__meta">{status === 'available' ? 'Доступен' : 'Недоступен'}</span>
        </li>
      ))}
    </ul>
  )
}

/**
 * Shared 4-outcome (+ sending) result for all four manual-input forms. A
 * `succeeded` outcome shows exactly the server's own returned `record` and
 * the input's own period-scoped `profitCenter` reading -- reusing
 * `MoneyBlockRow`/`RatioRow` from above, so the same "never summed, ROI/ROAS
 * only when the server itself marked it available" discipline applies here
 * too, not a second copy of it. This is also the *only* place a just-
 * submitted record is ever shown -- it is replaced, not appended to, by the
 * next submission of the same form, and never persisted (design plan §8).
 */
function EconomicsOutcomeBanner({ outcome }) {
  if (!outcome) return null
  if (outcome.state === 'sending') {
    return (
      <p className="v4-row__meta" role="status" aria-live="polite">
        Отправка…
      </p>
    )
  }
  if (outcome.state === 'succeeded') {
    const profitData = outcome.profitCenter
    return (
      <div data-outcome="succeeded">
        <p className="v4-row__meta" role="status" aria-live="polite">
          Событие сохранено: {(outcome.record && outcome.record.id) || '—'}.
        </p>
        {profitData ? (
          <div style={{ marginTop: '0.4rem' }}>
            <p className="v4-row__meta">Профит-центр за период этой записи:</p>
            <Envelope value={profitData}>
              {data => {
                if (!data) return null
                return (
                  <>
                    <ul className="v4-list">
                      <MoneyBlockRow label="Выручка" block={data.revenue} />
                      <MoneyBlockRow label="Выплаты" block={data.payouts} />
                      <MoneyBlockRow label="Затраты" block={data.costs} />
                      <MoneyBlockRow label="Затраты на контент" block={data.contentCosts} />
                      <MoneyBlockRow label="Прибыль" block={data.profit} />
                    </ul>
                    <ul className="v4-list">
                      <RatioRow label="ROI" ratio={data.roi} />
                      <RatioRow label="ROAS" ratio={data.roas} />
                    </ul>
                  </>
                )
              }}
            </Envelope>
          </div>
        ) : null}
      </div>
    )
  }
  if (outcome.state === 'conflict') {
    return (
      <p className="v4-row__meta" role="alert" data-outcome="conflict">
        Конфликт идемпотентности: <code>{outcome.reason}</code>
      </p>
    )
  }
  if (outcome.state === 'denied') {
    return (
      <p className="v4-row__meta" role="alert" data-outcome="denied">
        Backend отклонил операцию: <code>{outcome.reason}</code>
      </p>
    )
  }
  return (
    <p className="v4-row__meta" role="alert" data-outcome="failed">
      Не удалось сохранить: <code>{outcome.reason}</code>
    </p>
  )
}

/**
 * Manual conversion entry (`createManualConversion`, PR #174). Correction/
 * reversal is this same form: checking "Это исправление" reveals
 * `supersedes_id` + `correction_reason`, targeting a real, already-existing
 * record the operator supplies the id of -- there is no lookup, the same
 * free-typed-id convention as every other id field in this dashboard with
 * no list route to pick from.
 */
function ManualConversionForm({ onCreate, outcome }) {
  const [periodStart, setPeriodStart] = useState('')
  const [periodEnd, setPeriodEnd] = useState('')
  const [definitionId, setDefinitionId] = useState('')
  const [eventKey, setEventKey] = useState('')
  const [externalEventId, setExternalEventId] = useState('')
  const [sourceKey, setSourceKey] = useState('')
  const [status, setStatus] = useState('approved')
  const [hasValue, setHasValue] = useState(false)
  const [valueAmount, setValueAmount] = useState('')
  const [currency, setCurrency] = useState('')
  const [amountScale, setAmountScale] = useState('6')
  const [occurredAt, setOccurredAt] = useState('')
  const [isCorrection, setIsCorrection] = useState(false)
  const [supersedesId, setSupersedesId] = useState('')
  const [correctionReason, setCorrectionReason] = useState('')
  const [sourceReference, setSourceReference] = useState('')
  const [attemptedSubmit, setAttemptedSubmit] = useState(false)

  if (!onCreate) return null
  const busy = Boolean(outcome && outcome.state === 'sending')

  const startIso = toIsoInstant(periodStart)
  const endIso = toIsoInstant(periodEnd)
  const occurredIso = toIsoInstant(occurredAt)
  const scaleNum = Number(amountScale)

  const problems = []
  if (!startIso || !endIso || startIso >= endIso) problems.push('Период (конец должен быть позже начала)')
  if (!UUID_PATTERN.test(definitionId.trim())) problems.push('ID определения конверсии')
  if (!/^[A-Z][A-Z0-9_]{1,99}$/.test(eventKey.trim())) problems.push('Ключ события (заглавные буквы/цифры/_)')
  if (!externalEventId.trim()) problems.push('Внешний ID события')
  if (!/^[a-z][a-z0-9_.-]{1,79}$/.test(sourceKey.trim())) problems.push('Источник (строчные буквы/цифры/точка/дефис/_)')
  if (!occurredIso) problems.push('Дата и время события')
  if (hasValue && !DECIMAL_PATTERN.test(valueAmount.trim())) problems.push('Сумма конверсии')
  if (hasValue && !CURRENCY_PATTERN.test(currency.trim())) problems.push('Валюта')
  if (!Number.isInteger(scaleNum) || scaleNum < 0 || scaleNum > 6) problems.push('Точность (scale, 0–6)')
  if (isCorrection && !UUID_PATTERN.test(supersedesId.trim())) problems.push('ID исправляемой записи')
  if (isCorrection && !correctionReason.trim()) problems.push('Причина исправления')

  return (
    <form
      aria-busy={busy ? 'true' : 'false'}
      onSubmit={event => {
        event.preventDefault()
        setAttemptedSubmit(true)
        if (busy || problems.length) return
        onCreate({
          periodStart: startIso,
          periodEnd: endIso,
          definitionId: definitionId.trim(),
          eventKey: eventKey.trim(),
          externalEventId: externalEventId.trim(),
          sourceKey: sourceKey.trim(),
          status,
          valueAmount: hasValue ? valueAmount.trim() : null,
          currency: hasValue ? currency.trim().toUpperCase() : null,
          amountScale: scaleNum,
          occurredAt: occurredIso,
          supersedesId: isCorrection ? supersedesId.trim() : null,
          correctionReason: isCorrection ? correctionReason.trim() : null,
          sourceReference: sourceReference.trim() || null,
          eventData: {},
        })
      }}
    >
      <div className="v4-thread__composer">
        <Field label="Начало периода (конверсия)"><input className="v4-thread__input" type="datetime-local" value={periodStart} onChange={e => setPeriodStart(e.target.value)} disabled={busy} /></Field>
        <Field label="Конец периода (конверсия)"><input className="v4-thread__input" type="datetime-local" value={periodEnd} onChange={e => setPeriodEnd(e.target.value)} disabled={busy} /></Field>
      </div>
      <div className="v4-thread__composer">
        <Field label="ID определения конверсии"><input className="v4-thread__input" type="text" value={definitionId} onChange={e => setDefinitionId(e.target.value)} placeholder="00000000-0000-0000-0000-000000000000" disabled={busy} /></Field>
        <Field label="Ключ события (конверсия)"><input className="v4-thread__input" type="text" value={eventKey} onChange={e => setEventKey(e.target.value)} placeholder="PURCHASE" disabled={busy} /></Field>
      </div>
      <div className="v4-thread__composer">
        <Field label="Внешний ID события"><input className="v4-thread__input" type="text" value={externalEventId} onChange={e => setExternalEventId(e.target.value)} disabled={busy} /></Field>
        <Field label="Источник (source_key)"><input className="v4-thread__input" type="text" value={sourceKey} onChange={e => setSourceKey(e.target.value)} placeholder="owner" disabled={busy} /></Field>
      </div>
      <div className="v4-thread__composer">
        <SelectField label="Статус конверсии" value={status} onChange={setStatus} options={CONVERSION_STATUSES} disabled={busy} />
        <Field label="Дата и время события (конверсия)"><input className="v4-thread__input" type="datetime-local" value={occurredAt} onChange={e => setOccurredAt(e.target.value)} disabled={busy} /></Field>
      </div>
      <div className="v4-thread__composer">
        <label className="v4-row__meta">
          <input type="checkbox" checked={hasValue} onChange={e => setHasValue(e.target.checked)} disabled={busy} /> Указать сумму конверсии
        </label>
      </div>
      {hasValue ? (
        <div className="v4-thread__composer">
          <Field label="Сумма конверсии"><input className="v4-thread__input" type="text" inputMode="decimal" value={valueAmount} onChange={e => setValueAmount(e.target.value)} placeholder="10.50" disabled={busy} /></Field>
          <Field label="Валюта (конверсия)"><input className="v4-thread__input" type="text" value={currency} onChange={e => setCurrency(e.target.value)} placeholder="USD" disabled={busy} /></Field>
        </div>
      ) : null}
      <div className="v4-thread__composer">
        <Field label="Точность (scale, 0–6, конверсия)"><input className="v4-thread__input" type="number" min="0" max="6" step="1" value={amountScale} onChange={e => setAmountScale(e.target.value)} disabled={busy} /></Field>
        <Field label="Внутренняя ссылка (конверсия, необязательно)"><input className="v4-thread__input" type="text" value={sourceReference} onChange={e => setSourceReference(e.target.value)} disabled={busy} /></Field>
      </div>
      <div className="v4-thread__composer">
        <label className="v4-row__meta">
          <input type="checkbox" checked={isCorrection} onChange={e => setIsCorrection(e.target.checked)} disabled={busy} /> Это исправление/сторно существующей записи (конверсия)
        </label>
      </div>
      {isCorrection ? (
        <div className="v4-thread__composer">
          <Field label="ID исправляемой записи (конверсия)"><input className="v4-thread__input" type="text" value={supersedesId} onChange={e => setSupersedesId(e.target.value)} placeholder="00000000-0000-0000-0000-000000000000" disabled={busy} /></Field>
          <Field label="Причина исправления (конверсия)"><input className="v4-thread__input" type="text" value={correctionReason} onChange={e => setCorrectionReason(e.target.value)} disabled={busy} /></Field>
        </div>
      ) : null}
      <div className="v4-thread__composer">
        <button type="submit" className="v4-thread__send" disabled={busy || problems.length > 0} aria-busy={busy ? 'true' : 'false'}>
          Записать конверсию
        </button>
      </div>
      {attemptedSubmit && problems.length > 0 ? (
        <p className="v4-row__meta" role="alert">Заполните или исправьте: {problems.join(', ')}.</p>
      ) : null}
      <EconomicsOutcomeBanner outcome={outcome} />
    </form>
  )
}

/**
 * Manual payout entry (`createManualPayout`, PR #174). Unlike the other
 * three operations, `amount_scale` has no server-side default -- the field
 * starts empty here and is required, never silently defaulted to 6. A
 * reversal requires a real predecessor id (`supersedes_id`); the operator
 * supplies it directly, the same free-typed-id convention as everywhere
 * else in this dashboard.
 */
function ManualPayoutForm({ onCreate, outcome }) {
  const [periodStart, setPeriodStart] = useState('')
  const [periodEnd, setPeriodEnd] = useState('')
  const [conversionEventId, setConversionEventId] = useState('')
  const [amount, setAmount] = useState('')
  const [currency, setCurrency] = useState('')
  const [amountScale, setAmountScale] = useState('')
  const [eventKind, setEventKind] = useState('payment')
  const [direction, setDirection] = useState('credit')
  const [status, setStatus] = useState('confirmed')
  const [occurredAt, setOccurredAt] = useState('')
  const [supersedesId, setSupersedesId] = useState('')
  const [correctionReason, setCorrectionReason] = useState('')
  const [sourceReference, setSourceReference] = useState('')
  const [attemptedSubmit, setAttemptedSubmit] = useState(false)

  if (!onCreate) return null
  const busy = Boolean(outcome && outcome.state === 'sending')
  const isCorrection = eventKind !== 'payment'

  const startIso = toIsoInstant(periodStart)
  const endIso = toIsoInstant(periodEnd)
  const occurredIso = toIsoInstant(occurredAt)
  const scaleNum = Number(amountScale)

  const problems = []
  if (!startIso || !endIso || startIso >= endIso) problems.push('Период (конец должен быть позже начала)')
  if (!UUID_PATTERN.test(conversionEventId.trim())) problems.push('ID конверсии')
  if (!DECIMAL_PATTERN.test(amount.trim())) problems.push('Сумма выплаты')
  if (!CURRENCY_PATTERN.test(currency.trim())) problems.push('Валюта')
  if (amountScale.trim() === '' || !Number.isInteger(scaleNum) || scaleNum < 0 || scaleNum > 6) problems.push('Точность (scale, 0–6, обязательна)')
  if (!occurredIso) problems.push('Дата и время выплаты')
  if (eventKind === 'reversal' && !UUID_PATTERN.test(supersedesId.trim())) problems.push('ID исправляемой/сторнируемой записи')
  if (isCorrection && !correctionReason.trim()) problems.push('Причина исправления/сторно')

  return (
    <form
      aria-busy={busy ? 'true' : 'false'}
      onSubmit={event => {
        event.preventDefault()
        setAttemptedSubmit(true)
        if (busy || problems.length) return
        onCreate({
          periodStart: startIso,
          periodEnd: endIso,
          conversionEventId: conversionEventId.trim(),
          amount: amount.trim(),
          currency: currency.trim().toUpperCase(),
          amountScale: scaleNum,
          eventKind,
          direction,
          status,
          occurredAt: occurredIso,
          supersedesId: isCorrection && supersedesId.trim() ? supersedesId.trim() : null,
          correctionReason: isCorrection ? correctionReason.trim() : null,
          sourceReference: sourceReference.trim() || null,
        })
      }}
    >
      <div className="v4-thread__composer">
        <Field label="Начало периода (выплата)"><input className="v4-thread__input" type="datetime-local" value={periodStart} onChange={e => setPeriodStart(e.target.value)} disabled={busy} /></Field>
        <Field label="Конец периода (выплата)"><input className="v4-thread__input" type="datetime-local" value={periodEnd} onChange={e => setPeriodEnd(e.target.value)} disabled={busy} /></Field>
      </div>
      <div className="v4-thread__composer">
        <Field label="ID конверсии (выплата)"><input className="v4-thread__input" type="text" value={conversionEventId} onChange={e => setConversionEventId(e.target.value)} placeholder="00000000-0000-0000-0000-000000000000" disabled={busy} /></Field>
        <Field label="Дата и время выплаты"><input className="v4-thread__input" type="datetime-local" value={occurredAt} onChange={e => setOccurredAt(e.target.value)} disabled={busy} /></Field>
      </div>
      <div className="v4-thread__composer">
        <Field label="Сумма выплаты"><input className="v4-thread__input" type="text" inputMode="decimal" value={amount} onChange={e => setAmount(e.target.value)} placeholder="10.00" disabled={busy} /></Field>
        <Field label="Валюта (выплата)"><input className="v4-thread__input" type="text" value={currency} onChange={e => setCurrency(e.target.value)} placeholder="USD" disabled={busy} /></Field>
        <Field label="Точность (scale, 0–6, выплата, обязательна)"><input className="v4-thread__input" type="number" min="0" max="6" step="1" value={amountScale} onChange={e => setAmountScale(e.target.value)} disabled={busy} /></Field>
      </div>
      <div className="v4-thread__composer">
        <SelectField label="Тип события (выплата)" value={eventKind} onChange={setEventKind} options={PAYOUT_EVENT_KINDS} disabled={busy} />
        <SelectField label="Направление" value={direction} onChange={setDirection} options={PAYOUT_DIRECTIONS} disabled={busy} />
        <SelectField label="Статус выплаты" value={status} onChange={setStatus} options={PAYOUT_STATUSES} disabled={busy} />
      </div>
      <div className="v4-thread__composer">
        <Field label="Внутренняя ссылка (выплата, необязательно)"><input className="v4-thread__input" type="text" value={sourceReference} onChange={e => setSourceReference(e.target.value)} disabled={busy} /></Field>
      </div>
      {isCorrection ? (
        <div className="v4-thread__composer">
          <Field label={eventKind === 'reversal' ? 'ID сторнируемой записи' : 'ID исправляемой записи (выплата, необязательно)'}>
            <input className="v4-thread__input" type="text" value={supersedesId} onChange={e => setSupersedesId(e.target.value)} placeholder="00000000-0000-0000-0000-000000000000" disabled={busy} />
          </Field>
          <Field label="Причина (выплата)"><input className="v4-thread__input" type="text" value={correctionReason} onChange={e => setCorrectionReason(e.target.value)} disabled={busy} /></Field>
        </div>
      ) : null}
      <div className="v4-thread__composer">
        <button type="submit" className="v4-thread__send" disabled={busy || problems.length > 0} aria-busy={busy ? 'true' : 'false'}>
          Записать выплату
        </button>
      </div>
      {attemptedSubmit && problems.length > 0 ? (
        <p className="v4-row__meta" role="alert">Заполните или исправьте: {problems.join(', ')}.</p>
      ) : null}
      <EconomicsOutcomeBanner outcome={outcome} />
    </form>
  )
}

/**
 * Manual regular cost entry (`createManualCost`, PR #174). No FX field is
 * offered here: the router hard-codes `exchange_rate_snapshot`/
 * `base_amount`/`base_currency` server-side regardless of what this form
 * would send (design plan §7), so there is nothing honest to collect.
 */
function ManualCostForm({ onCreate, outcome }) {
  const [periodStart, setPeriodStart] = useState('')
  const [periodEnd, setPeriodEnd] = useState('')
  const [operation, setOperation] = useState('')
  const [units, setUnits] = useState('')
  const [unit, setUnit] = useState('')
  const [amount, setAmount] = useState('')
  const [currency, setCurrency] = useState('')
  const [amountScale, setAmountScale] = useState('6')
  const [status, setStatus] = useState('incurred')
  const [eventKind, setEventKind] = useState('source')
  const [sourceEventId, setSourceEventId] = useState('')
  const [occurredAt, setOccurredAt] = useState('')
  const [correctionReason, setCorrectionReason] = useState('')
  const [sourceReference, setSourceReference] = useState('')
  const [attemptedSubmit, setAttemptedSubmit] = useState(false)

  if (!onCreate) return null
  const busy = Boolean(outcome && outcome.state === 'sending')
  const isAdjustment = eventKind === 'adjustment'

  const startIso = toIsoInstant(periodStart)
  const endIso = toIsoInstant(periodEnd)
  const occurredIso = toIsoInstant(occurredAt)
  const scaleNum = Number(amountScale)

  const problems = []
  if (!startIso || !endIso || startIso >= endIso) problems.push('Период (конец должен быть позже начала)')
  if (!/^[a-z][a-z0-9_.-]{1,79}$/.test(operation.trim())) problems.push('Операция (строчные буквы/цифры/точка/дефис/_)')
  if (!DECIMAL_PATTERN.test(units.trim()) || Number(units.trim()) <= 0) problems.push('Количество единиц (units, > 0)')
  if (!/^[a-z][a-z0-9_.-]{1,39}$/.test(unit.trim())) problems.push('Единица измерения')
  if (!DECIMAL_PATTERN.test(amount.trim())) problems.push('Сумма')
  if (!CURRENCY_PATTERN.test(currency.trim())) problems.push('Валюта')
  if (!Number.isInteger(scaleNum) || scaleNum < 0 || scaleNum > 6) problems.push('Точность (scale, 0–6)')
  if (!occurredIso) problems.push('Дата и время затраты')
  if (isAdjustment && !UUID_PATTERN.test(sourceEventId.trim())) problems.push('ID исходной записи')
  if (isAdjustment && !correctionReason.trim()) problems.push('Причина корректировки')

  return (
    <form
      aria-busy={busy ? 'true' : 'false'}
      onSubmit={event => {
        event.preventDefault()
        setAttemptedSubmit(true)
        if (busy || problems.length) return
        onCreate({
          periodStart: startIso,
          periodEnd: endIso,
          operation: operation.trim(),
          units: units.trim(),
          unit: unit.trim(),
          amount: amount.trim(),
          currency: currency.trim().toUpperCase(),
          amountScale: scaleNum,
          status,
          eventKind,
          sourceEventId: isAdjustment ? sourceEventId.trim() : null,
          occurredAt: occurredIso,
          sourceReference: sourceReference.trim() || null,
          correctionReason: isAdjustment ? correctionReason.trim() : null,
          metadata: {},
        })
      }}
    >
      <div className="v4-thread__composer">
        <Field label="Начало периода (затрата)"><input className="v4-thread__input" type="datetime-local" value={periodStart} onChange={e => setPeriodStart(e.target.value)} disabled={busy} /></Field>
        <Field label="Конец периода (затрата)"><input className="v4-thread__input" type="datetime-local" value={periodEnd} onChange={e => setPeriodEnd(e.target.value)} disabled={busy} /></Field>
      </div>
      <div className="v4-thread__composer">
        <Field label="Операция"><input className="v4-thread__input" type="text" value={operation} onChange={e => setOperation(e.target.value)} placeholder="ads" disabled={busy} /></Field>
        <Field label="Единица измерения (затрата)"><input className="v4-thread__input" type="text" value={unit} onChange={e => setUnit(e.target.value)} placeholder="click" disabled={busy} /></Field>
        <Field label="Количество единиц"><input className="v4-thread__input" type="text" inputMode="decimal" value={units} onChange={e => setUnits(e.target.value)} placeholder="1" disabled={busy} /></Field>
      </div>
      <div className="v4-thread__composer">
        <Field label="Сумма затраты"><input className="v4-thread__input" type="text" inputMode="decimal" value={amount} onChange={e => setAmount(e.target.value)} placeholder="2.50" disabled={busy} /></Field>
        <Field label="Валюта (затрата)"><input className="v4-thread__input" type="text" value={currency} onChange={e => setCurrency(e.target.value)} placeholder="RUB" disabled={busy} /></Field>
        <Field label="Точность (scale, 0–6, затрата)"><input className="v4-thread__input" type="number" min="0" max="6" step="1" value={amountScale} onChange={e => setAmountScale(e.target.value)} disabled={busy} /></Field>
      </div>
      <div className="v4-thread__composer">
        <SelectField label="Статус затраты" value={status} onChange={setStatus} options={COST_STATUSES} disabled={busy} />
        <Field label="Дата и время затраты (регулярная)"><input className="v4-thread__input" type="datetime-local" value={occurredAt} onChange={e => setOccurredAt(e.target.value)} disabled={busy} /></Field>
        <Field label="Внутренняя ссылка (затрата, необязательно)"><input className="v4-thread__input" type="text" value={sourceReference} onChange={e => setSourceReference(e.target.value)} disabled={busy} /></Field>
      </div>
      <div className="v4-thread__composer">
        <SelectField label="Тип события (затрата)" value={eventKind} onChange={setEventKind} options={COST_EVENT_KINDS} disabled={busy} />
      </div>
      {isAdjustment ? (
        <div className="v4-thread__composer">
          <Field label="ID исходной записи (затрата)"><input className="v4-thread__input" type="text" value={sourceEventId} onChange={e => setSourceEventId(e.target.value)} placeholder="00000000-0000-0000-0000-000000000000" disabled={busy} /></Field>
          <Field label="Причина корректировки (затрата)"><input className="v4-thread__input" type="text" value={correctionReason} onChange={e => setCorrectionReason(e.target.value)} disabled={busy} /></Field>
        </div>
      ) : null}
      <div className="v4-thread__composer">
        <button type="submit" className="v4-thread__send" disabled={busy || problems.length > 0} aria-busy={busy ? 'true' : 'false'}>
          Записать затрату
        </button>
      </div>
      {attemptedSubmit && problems.length > 0 ? (
        <p className="v4-row__meta" role="alert">Заполните или исправьте: {problems.join(', ')}.</p>
      ) : null}
      <EconomicsOutcomeBanner outcome={outcome} />
    </form>
  )
}

/**
 * Manual content cost entry (`createManualContentCost`, PR #174). Unlike the
 * other three operations, the amount here is `amountMinor` -- a plain
 * integer, never a decimal string -- with `amountScale` bounded `0..18`
 * rather than `0..6` (design plan §2.4): the operator enters the integer and
 * the scale directly, this form never guesses a power of ten to convert a
 * decimal amount for them.
 */
function ManualContentCostForm({ onCreate, outcome }) {
  const [periodStart, setPeriodStart] = useState('')
  const [periodEnd, setPeriodEnd] = useState('')
  const [entityType, setEntityType] = useState('master')
  const [entityId, setEntityId] = useState('')
  const [eventKind, setEventKind] = useState('incurred')
  const [component, setComponent] = useState('tts')
  const [provider, setProvider] = useState('')
  const [model, setModel] = useState('')
  const [quantity, setQuantity] = useState('1')
  const [unit, setUnit] = useState('operation')
  const [amountMinor, setAmountMinor] = useState('')
  const [currency, setCurrency] = useState('')
  const [amountScale, setAmountScale] = useState('0')
  const [occurredAt, setOccurredAt] = useState('')
  const [sourceEventId, setSourceEventId] = useState('')
  const [correctionReason, setCorrectionReason] = useState('')
  const [sourceReference, setSourceReference] = useState('')
  const [attemptedSubmit, setAttemptedSubmit] = useState(false)

  if (!onCreate) return null
  const busy = Boolean(outcome && outcome.state === 'sending')
  const isAdjustment = eventKind === 'adjustment'

  const startIso = toIsoInstant(periodStart)
  const endIso = toIsoInstant(periodEnd)
  const occurredIso = toIsoInstant(occurredAt)
  const scaleNum = Number(amountScale)
  const quantityNum = Number(quantity)
  const amountMinorNum = Number(amountMinor)

  const problems = []
  if (!startIso || !endIso || startIso >= endIso) problems.push('Период (конец должен быть позже начала)')
  if (!UUID_PATTERN.test(entityId.trim())) problems.push('ID сущности контента')
  if (!/^[a-z][a-z0-9_.-]{1,39}$/.test(unit.trim())) problems.push('Единица измерения')
  if (!Number.isFinite(quantityNum) || quantityNum <= 0) problems.push('Количество (quantity, > 0)')
  if (amountMinor.trim() === '' || !Number.isInteger(amountMinorNum) || amountMinorNum < 0) problems.push('Сумма в минимальных единицах (целое число, ≥ 0)')
  if (!CURRENCY_PATTERN.test(currency.trim())) problems.push('Валюта')
  if (!Number.isInteger(scaleNum) || scaleNum < 0 || scaleNum > 18) problems.push('Точность (scale, 0–18)')
  if (!occurredIso) problems.push('Дата и время затраты')
  if (isAdjustment && !UUID_PATTERN.test(sourceEventId.trim())) problems.push('ID исходной записи')
  if (isAdjustment && !correctionReason.trim()) problems.push('Причина корректировки')

  return (
    <form
      aria-busy={busy ? 'true' : 'false'}
      onSubmit={event => {
        event.preventDefault()
        setAttemptedSubmit(true)
        if (busy || problems.length) return
        onCreate({
          periodStart: startIso,
          periodEnd: endIso,
          entityType,
          entityId: entityId.trim(),
          eventKind,
          component,
          provider: provider.trim() || null,
          model: model.trim() || null,
          quantity: quantityNum,
          unit: unit.trim(),
          amountMinor: amountMinorNum,
          currency: currency.trim().toUpperCase(),
          amountScale: scaleNum,
          occurredAt: occurredIso,
          sourceEventId: isAdjustment ? sourceEventId.trim() : null,
          sourceReference: sourceReference.trim() || null,
          correctionReason: isAdjustment ? correctionReason.trim() : null,
          metadata: {},
        })
      }}
    >
      <div className="v4-thread__composer">
        <Field label="Начало периода (контент)"><input className="v4-thread__input" type="datetime-local" value={periodStart} onChange={e => setPeriodStart(e.target.value)} disabled={busy} /></Field>
        <Field label="Конец периода (контент)"><input className="v4-thread__input" type="datetime-local" value={periodEnd} onChange={e => setPeriodEnd(e.target.value)} disabled={busy} /></Field>
      </div>
      <div className="v4-thread__composer">
        <SelectField label="Тип сущности" value={entityType} onChange={setEntityType} options={CONTENT_COST_ENTITY_TYPES} disabled={busy} />
        <Field label="ID сущности"><input className="v4-thread__input" type="text" value={entityId} onChange={e => setEntityId(e.target.value)} placeholder="00000000-0000-0000-0000-000000000000" disabled={busy} /></Field>
        <SelectField label="Компонент" value={component} onChange={setComponent} options={CONTENT_COST_COMPONENTS} disabled={busy} />
      </div>
      <div className="v4-thread__composer">
        <Field label="Провайдер (контент, необязательно)"><input className="v4-thread__input" type="text" value={provider} onChange={e => setProvider(e.target.value)} disabled={busy} /></Field>
        <Field label="Модель (контент, необязательно)"><input className="v4-thread__input" type="text" value={model} onChange={e => setModel(e.target.value)} disabled={busy} /></Field>
      </div>
      <div className="v4-thread__composer">
        <Field label="Количество (quantity)"><input className="v4-thread__input" type="text" inputMode="decimal" value={quantity} onChange={e => setQuantity(e.target.value)} disabled={busy} /></Field>
        <Field label="Единица измерения (контент)"><input className="v4-thread__input" type="text" value={unit} onChange={e => setUnit(e.target.value)} disabled={busy} /></Field>
      </div>
      <div className="v4-thread__composer">
        <Field label="Сумма в минимальных единицах (целое число)"><input className="v4-thread__input" type="number" step="1" min="0" value={amountMinor} onChange={e => setAmountMinor(e.target.value)} placeholder="350" disabled={busy} /></Field>
        <Field label="Валюта (контент)"><input className="v4-thread__input" type="text" value={currency} onChange={e => setCurrency(e.target.value)} placeholder="USDT" disabled={busy} /></Field>
        <Field label="Точность (scale, 0–18, контент)"><input className="v4-thread__input" type="number" min="0" max="18" step="1" value={amountScale} onChange={e => setAmountScale(e.target.value)} disabled={busy} /></Field>
      </div>
      <div className="v4-thread__composer">
        <Field label="Дата и время затраты (контент)"><input className="v4-thread__input" type="datetime-local" value={occurredAt} onChange={e => setOccurredAt(e.target.value)} disabled={busy} /></Field>
        <Field label="Внутренняя ссылка (контент, необязательно)"><input className="v4-thread__input" type="text" value={sourceReference} onChange={e => setSourceReference(e.target.value)} disabled={busy} /></Field>
      </div>
      <div className="v4-thread__composer">
        <SelectField label="Тип события (контент)" value={eventKind} onChange={setEventKind} options={CONTENT_COST_EVENT_KINDS} disabled={busy} />
      </div>
      {isAdjustment ? (
        <div className="v4-thread__composer">
          <Field label="ID исходной записи (контент)"><input className="v4-thread__input" type="text" value={sourceEventId} onChange={e => setSourceEventId(e.target.value)} placeholder="00000000-0000-0000-0000-000000000000" disabled={busy} /></Field>
          <Field label="Причина корректировки (контент)"><input className="v4-thread__input" type="text" value={correctionReason} onChange={e => setCorrectionReason(e.target.value)} disabled={busy} /></Field>
        </div>
      ) : null}
      <div className="v4-thread__composer">
        <button type="submit" className="v4-thread__send" disabled={busy || problems.length > 0} aria-busy={busy ? 'true' : 'false'}>
          Записать затрату на контент
        </button>
      </div>
      {attemptedSubmit && problems.length > 0 ? (
        <p className="v4-row__meta" role="alert">Заполните или исправьте: {problems.join(', ')}.</p>
      ) : null}
      <EconomicsOutcomeBanner outcome={outcome} />
    </form>
  )
}

/**
 * Owner-only manual economics input (PR #174) -- four independent forms.
 * Only ever rendered when at least one create handler is present (i.e. a
 * project scope resolved); within that, only the already-fetched real
 * workspace role gates whether the forms themselves show, matching the
 * exact discipline already used for Account Edition binding and Project
 * Brain's lesson promotion this session. Non-owner sees neither a form nor
 * a read-only list of past entries -- there is no read/list route for any
 * of these four operations (design plan §8/§9), so "read-only" here can
 * only ever mean "sees the same Profit Center numbers everyone already
 * sees", never a fabricated history table.
 */
function EconomicsManualInputCard({
  inputRole,
  onCreateConversion,
  onCreatePayout,
  onCreateCost,
  onCreateContentCost,
  createConversionOutcome,
  createPayoutOutcome,
  createCostOutcome,
  createContentCostOutcome,
}) {
  if (!onCreateConversion && !onCreatePayout && !onCreateCost && !onCreateContentCost) return null
  const canEnter = inputRole === 'owner'

  return (
    <Card
      title="Ручной ввод экономики"
      wide
      hint="conversion / payout / regular cost / content cost -- только владелец воркспейса; после сохранения показывается реальный ответ сервера, без оптимистичного успеха"
    >
      {canEnter ? (
        <div className="v4-grid">
          <Card title="Конверсия">
            <ManualConversionForm onCreate={onCreateConversion} outcome={createConversionOutcome} />
          </Card>
          <Card title="Выплата">
            <ManualPayoutForm onCreate={onCreatePayout} outcome={createPayoutOutcome} />
          </Card>
          <Card title="Обычная затрата">
            <ManualCostForm onCreate={onCreateCost} outcome={createCostOutcome} />
          </Card>
          <Card title="Затрата на контент">
            <ManualContentCostForm onCreate={onCreateContentCost} outcome={createContentCostOutcome} />
          </Card>
        </div>
      ) : (
        <p className="v4-row__meta" role="status">
          {inputRole
            ? `Недоступно для вашей роли (${inputRole}): ввод финансовых событий вручную разрешён только владельцу воркспейса. Профит-центр выше по-прежнему показывает реальные данные проекта.`
            : 'Недоступно: роль в текущем воркспейсе ещё не подтверждена backend — формы скрыты, пока роль не известна.'}
        </p>
      )}
    </Card>
  )
}

export default function ProfitCenter({
  economics = null,
  attribution = null,
  rounding = null,
  projectProfitCenter = null,
  onSetPeriod = null,
  inputRole = null,
  onCreateConversion = null,
  onCreatePayout = null,
  onCreateCost = null,
  onCreateContentCost = null,
  createConversionOutcome = null,
  createPayoutOutcome = null,
  createCostOutcome = null,
  createContentCostOutcome = null,
}) {
  const currentPeriod =
    projectProfitCenter && projectProfitCenter.data
      ? { periodStart: projectProfitCenter.data.periodStart, periodEnd: projectProfitCenter.data.periodEnd }
      : { periodStart: null, periodEnd: null }
  const periodBusy = Boolean(projectProfitCenter && projectProfitCenter.state === DataState.LOADING)

  return (
    <div className="v4-grid">
      <Card title="Экономика" wide hint="По валютам раздельно; кросс-валютный итог не выводится">
        <Envelope value={economics}>
          {data => {
            if (!data) return null
            return (
              <ul className="v4-list">
                <MoneyRow label="Выручка" entries={data.revenue || []} />
                <MoneyRow label="Затраты" entries={data.cost || []} />
                <MoneyRow label="Прибыль" entries={data.profit || []} />
              </ul>
            )
          }}
        </Envelope>
      </Card>

      <Card title="Качество атрибуции" hint="Сколько результатов удалось связать с источником">
        <Envelope value={attribution}>
          {data => {
            if (!data) return null
            return (
              <ul className="v4-stats">
                <Stat
                  label="Покрытие"
                  value={typeof data.coverage === 'number' ? `${Math.round(data.coverage * 100)}%` : '—'}
                />
                <Stat label="Конверсии" value={data.conversions ?? 0} trend={data.conversions_trend || []} />
                <Stat label="Без атрибуции" value={data.unattributed ?? 0} />
                {/* No source reports this yet, and 0 would claim "nothing
                    pending" rather than "unknown" — the same distinction
                    coverage already makes above. */}
                <Stat label="Не завершены" value={typeof data.pending === 'number' ? data.pending : '—'} />
              </ul>
            )
          }}
        </Envelope>
      </Card>

      <Card title="Округления" hint="Остатки не исчезают">
        <Envelope value={rounding}>
          {data => {
            const items = (data && data.items) || []
            if (!items.length) return <Empty>Все расчёты были точными.</Empty>
            return (
              <ul className="v4-list">
                {items.map(item => (
                  <li key={item.source_event_id} className="v4-row">
                    <span className="v4-row__title">{item.source_event_id}</span>
                    <span className="v4-row__spacer" />
                    <span className="v4-row__meta">{item.note}</span>
                  </li>
                ))}
              </ul>
            )
          }}
        </Envelope>
      </Card>

      <Card
        title="Центр прибыли проекта (canonical)"
        wide
        hint="Revenue/payout/cost/content-cost — раздельно по валютам; ROI/ROAS только когда сервер подтвердил допустимость"
      >
        <PeriodForm
          onSetPeriod={onSetPeriod}
          periodStart={currentPeriod.periodStart}
          periodEnd={currentPeriod.periodEnd}
          busy={periodBusy}
        />
        <Envelope value={projectProfitCenter}>
          {data => {
            if (!data) return null
            return (
              <>
                <ul className="v4-list">
                  <MoneyBlockRow label="Выручка" block={data.revenue} />
                  <MoneyBlockRow label="Выплаты" block={data.payouts} />
                  <MoneyBlockRow label="Затраты" block={data.costs} />
                  <MoneyBlockRow label="Затраты на контент" block={data.contentCosts} />
                  <MoneyBlockRow label="Прибыль" block={data.profit} />
                </ul>
                <ul className="v4-list">
                  <RatioRow label="ROI" ratio={data.roi} />
                  <RatioRow label="ROAS" ratio={data.roas} />
                </ul>
                <ConversionsSummary conversions={data.conversions} />
                <ProvenanceTable provenance={data.provenance} />
                <AvailabilityList availability={data.availability} />
              </>
            )
          }}
        </Envelope>
      </Card>

      <EconomicsManualInputCard
        inputRole={inputRole}
        onCreateConversion={onCreateConversion}
        onCreatePayout={onCreatePayout}
        onCreateCost={onCreateCost}
        onCreateContentCost={onCreateContentCost}
        createConversionOutcome={createConversionOutcome}
        createPayoutOutcome={createPayoutOutcome}
        createCostOutcome={createCostOutcome}
        createContentCostOutcome={createContentCostOutcome}
      />
    </div>
  )
}
