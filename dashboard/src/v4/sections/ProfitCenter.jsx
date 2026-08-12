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
 */
import { useEffect, useState } from 'react'
import { DataState, formatMoney } from '../contracts'
import { Envelope } from '../states'
import { Card, Empty, Field, MoneyRow, Stat } from '../ui'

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

export default function ProfitCenter({
  economics = null,
  attribution = null,
  rounding = null,
  projectProfitCenter = null,
  onSetPeriod = null,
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
    </div>
  )
}
