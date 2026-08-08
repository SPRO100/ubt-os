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
let sparklineId = 0

export function Sparkline({ values = [], label = '' }) {
  const points = (values || []).filter(value => typeof value === 'number')
  if (points.length < 2) return null
  const min = Math.min(...points)
  const max = Math.max(...points)
  const span = max - min || 1
  const step = 100 / (points.length - 1)
  const coords = points.map((value, index) => [
    index * step,
    28 - ((value - min) / span) * 24,
  ])
  const path = coords.map(([x, y]) => `${x.toFixed(2)},${y.toFixed(2)}`).join(' ')
  const areaId = `v4-sparkline-fill-${(sparklineId += 1)}`
  const area = `0,28 ${path} 100,28`
  return (
    <svg className="v4-sparkline" viewBox="0 0 100 28" preserveAspectRatio="none" role="img" aria-label={label || 'Динамика'}>
      <defs>
        <linearGradient id={areaId} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="currentColor" stopOpacity="0.35" />
          <stop offset="100%" stopColor="currentColor" stopOpacity="0" />
        </linearGradient>
      </defs>
      <polygon points={area} fill={`url(#${areaId})`} stroke="none" />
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

/**
 * A confidence ring. `value` must already be a 0-1 fraction or a numeric
 * string of one -- anything else (missing, non-numeric, out of range after
 * clamping makes no sense to render) renders nothing rather than a gauge
 * pointed at a guess.
 */
export function ConfidenceGauge({ value, label = 'Уверенность' }) {
  const numeric = typeof value === 'number' ? value : typeof value === 'string' ? Number(value) : null
  if (numeric === null || Number.isNaN(numeric)) return null
  const ratio = Math.max(0, Math.min(1, numeric))
  const radius = 15
  const circumference = 2 * Math.PI * radius
  const percent = Math.round(ratio * 100)
  return (
    <div className="v4-gauge" role="img" aria-label={`${label}: ${percent}%`}>
      <svg viewBox="0 0 36 36" aria-hidden="true">
        <circle className="v4-gauge__track" cx="18" cy="18" r={radius} />
        <circle
          className="v4-gauge__value"
          cx="18"
          cy="18"
          r={radius}
          strokeDasharray={circumference.toFixed(2)}
          strokeDashoffset={(circumference * (1 - ratio)).toFixed(2)}
          transform="rotate(-90 18 18)"
        />
        <text x="18" y="21.5" textAnchor="middle" className="v4-gauge__text">
          {percent}%
        </text>
      </svg>
      <span className="v4-gauge__label">{label}</span>
    </div>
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
/**
 * Whether the caller may decide this action type.
 *
 * Absent permissions mean unknown, and unknown must not read as allowed —
 * but neither should it silently grey out every control on a screen whose
 * permission list simply has not loaded. So: no list at all leaves the
 * buttons as they were, and a list that exists is believed, including when
 * it omits the action type. The server is what actually enforces this; the
 * only thing at stake here is whether the operator is offered a decision
 * that would be refused.
 */
function mayDecide(permissions, actionType) {
  if (!permissions || !permissions.length) return { allowed: true, reason: null }
  const entry = permissions.find(item => item.capability === actionType)
  if (!entry) return { allowed: false, reason: 'capability_unknown' }
  return { allowed: entry.available === true, reason: entry.reason || 'capability_unavailable' }
}

function ApproveIcon() {
  return (
    <svg viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <path d="M3 8.5 6.2 11.5 13 4.5" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

function ReviseIcon() {
  return (
    <svg viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <path
        d="M10.6 2.9 13.1 5.4 5.1 13.4 2.3 13.7 2.6 10.9Z"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}

function RejectIcon() {
  return (
    <svg viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <path d="M3.5 3.5 12.5 12.5M12.5 3.5 3.5 12.5" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
    </svg>
  )
}

export function Decisions({ item, permissions = null, onApprove = null, onRevise = null, onReject = null }) {
  const pending = item.state === ActionLifecycle.PROPOSED
  const { allowed, reason } = mayDecide(permissions, item.action_type)
  // "Not yours to decide" is a different message from "already decided", and
  // an operator who cannot act deserves to know which one they are looking at.
  const title = allowed ? undefined : `Недоступно для вашей роли: ${reason}`
  return (
    <div className="v4-decisions" data-decidable={allowed ? 'true' : 'false'}>
      <button
        type="button"
        className="v4-decision v4-decision--approve"
        onClick={() => onApprove && onApprove(item)}
        disabled={!onApprove || !pending || !allowed}
        title={title}
      >
        <ApproveIcon />
        Одобрить
      </button>
      <button
        type="button"
        className="v4-decision v4-decision--revise"
        onClick={() => onRevise && onRevise(item)}
        disabled={!onRevise || !pending || !allowed}
        title={title}
      >
        <ReviseIcon />
        Изменить
      </button>
      <button
        type="button"
        className="v4-decision v4-decision--reject"
        onClick={() => onReject && onReject(item)}
        disabled={!onReject || !pending || !allowed}
        title={title}
      >
        <RejectIcon />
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
