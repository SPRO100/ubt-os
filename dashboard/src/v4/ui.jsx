/**
 * Shared presentation primitives for Dashboard V4.
 *
 * Nine sections share these so the surface stays one thing rather than nine
 * that merely look alike. Nothing here fetches, decides, or stores; each
 * primitive renders what it is given and says plainly when it was given
 * nothing.
 */
import { ActionLifecycle, formatMoney } from './contracts'

export function Card({ title, hint = null, wide = false, headerRight = null, children }) {
  return (
    <section className={`v4-card${wide ? ' v4-card--wide' : ''}`}>
      <header className="v4-card__header">
        <h2 className="v4-card__title">{title}</h2>
        {hint ? <span className="v4-card__hint">{hint}</span> : null}
        {headerRight}
      </header>
      {children}
    </section>
  )
}

export function Empty({ children = 'Данных нет.' }) {
  return <p className="v4-empty">{children}</p>
}

/**
 * A tiny inline chart. It is drawn from the values themselves rather than a
 * charting library: a sparkline is a polyline, and pulling in a dependency
 * for one would be a poor trade.
 */
export function Sparkline({ values = [], label = '' }) {
  const points = (values || []).filter(value => typeof value === 'number')
  if (points.length < 2) return null
  const min = Math.min(...points)
  const max = Math.max(...points)
  const span = max - min || 1
  const step = 100 / (points.length - 1)
  const path = points
    .map((value, index) => `${(index * step).toFixed(2)},${(28 - ((value - min) / span) * 24).toFixed(2)}`)
    .join(' ')
  return (
    <svg className="v4-sparkline" viewBox="0 0 100 28" preserveAspectRatio="none" role="img" aria-label={label || 'Динамика'}>
      <polyline points={path} fill="none" stroke="currentColor" strokeWidth="1.5" vectorEffect="non-scaling-stroke" />
    </svg>
  )
}

/**
 * A metric with its movement. `delta` is rendered only when a comparison was
 * actually supplied — an absent comparison is left blank rather than shown as
 * zero, because "unchanged" and "nothing to compare with" are different.
 */
export function Stat({ label, value, delta = null, deltaLabel = '', trend = [] }) {
  const direction = delta === null || delta === undefined ? null : delta > 0 ? 'up' : delta < 0 ? 'down' : 'flat'
  return (
    <li className="v4-stat">
      <span className="v4-stat__label">{label}</span>
      <span className="v4-stat__value">{value ?? '—'}</span>
      {direction ? (
        <span className={`v4-stat__delta v4-stat__delta--${direction}`} data-direction={direction}>
          {delta > 0 ? '+' : ''}
          {delta}
          {deltaLabel ? ` ${deltaLabel}` : ''}
        </span>
      ) : null}
      <Sparkline values={trend} label={`${label}: динамика`} />
    </li>
  )
}

export function MoneyRow({ label, entries = [] }) {
  if (!entries.length) {
    return (
      <li className="v4-row">
        <span className="v4-row__title">{label}</span>
        <span className="v4-row__spacer" />
        <span className="v4-row__meta">—</span>
      </li>
    )
  }
  return (
    <li className="v4-row">
      <span className="v4-row__title">{label}</span>
      <span className="v4-row__spacer" />
      {/* per currency, never summed across */}
      <span className="v4-row__meta">{entries.map(entry => formatMoney(entry)).join(' · ')}</span>
    </li>
  )
}

/**
 * The three decisions the canonical core supports. "Revise" is offered as its
 * own action rather than folded into reject: the author's next step differs,
 * and the core keeps them as separate states.
 */
export function Decisions({ item, onApprove = null, onRevise = null, onReject = null }) {
  const pending = item.state === ActionLifecycle.PROPOSED
  return (
    <div className="v4-decisions">
      <button
        type="button"
        className="v4-decision v4-decision--approve"
        onClick={() => onApprove && onApprove(item)}
        disabled={!onApprove || !pending}
      >
        Одобрить
      </button>
      <button
        type="button"
        className="v4-decision v4-decision--revise"
        onClick={() => onRevise && onRevise(item)}
        disabled={!onRevise || !pending}
      >
        Изменить
      </button>
      <button
        type="button"
        className="v4-decision v4-decision--reject"
        onClick={() => onReject && onReject(item)}
        disabled={!onReject || !pending}
      >
        Отклонить
      </button>
    </div>
  )
}

export const LIFECYCLE_LABELS = Object.freeze({
  [ActionLifecycle.PROPOSED]: 'Ожидает решения',
  [ActionLifecycle.APPROVED]: 'Одобрено',
  [ActionLifecycle.REJECTED]: 'Отклонено',
  [ActionLifecycle.REVISION_REQUESTED]: 'На доработке',
  [ActionLifecycle.RETRYABLE]: 'Повтор возможен',
  [ActionLifecycle.DLQ]: 'В очереди разбора',
  [ActionLifecycle.DUPLICATE]: 'Дубликат',
  [ActionLifecycle.UNAVAILABLE]: 'Недоступно',
  [ActionLifecycle.READY]: 'Готово',
})

export const RISK_LABELS = Object.freeze({
  high: 'Высокий риск',
  standard: 'Обычный риск',
  medium: 'Средний риск',
  low: 'Низкий риск',
})
