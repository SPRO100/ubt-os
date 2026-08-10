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

/**
 * Confidence as a ring rather than a bare number -- the reference's own
 * treatment for the orchestrator's recommendation. Confidence is not a
 * health/risk signal, so it is drawn in the neutral accent color, never
 * green/amber/red: those three are reserved for healthy-or-approved,
 * caution-or-edit, and reject-or-high-risk respectively, and a gauge that
 * borrowed one would misuse that vocabulary for a fourth, unrelated meaning.
 */
export function ConfidenceGauge({ value }) {
  const numeric = typeof value === 'number' ? value : parseFloat(value)
  if (!Number.isFinite(numeric)) return null
  const ratio = Math.max(0, Math.min(1, numeric))
  const radius = 15
  const circumference = 2 * Math.PI * radius
  const dash = circumference * ratio
  const percent = Math.round(ratio * 100)
  return (
    <svg className="v4-gauge" viewBox="0 0 36 36" role="img" aria-label={`Уверенность оркестратора: ${percent}%`}>
      <circle className="v4-gauge__track" cx="18" cy="18" r={radius} />
      <circle
        className="v4-gauge__value"
        cx="18"
        cy="18"
        r={radius}
        strokeDasharray={`${dash} ${circumference}`}
        transform="rotate(-90 18 18)"
      />
      <text x="18" y="21" textAnchor="middle" className="v4-gauge__text">
        {percent}%
      </text>
    </svg>
  )
}

/**
 * A recommendation with its reasoning, expected effect, cost and risk shown
 * side by side -- a decision and the grounds for it should not be separated
 * by navigation. Shared so the orchestrator brief (Today) and Strategy Lab
 * present the same recommendation shape identically rather than drifting
 * into two slightly different renderings of the same canonical data.
 */
export function Recommendation({ recommendation, onApprove, onRevise, onReject, permissions = null }) {
  if (!recommendation) return null
  return (
    <article className="v4-recommendation">
      <header className="v4-recommendation__header">
        <p className="v4-recommendation__headline">{recommendation.headline}</p>
        {recommendation.confidence !== undefined && recommendation.confidence !== null ? (
          <div className="v4-recommendation__confidence">
            <ConfidenceGauge value={recommendation.confidence} />
            <span className="v4-row__meta">Уверенность</span>
          </div>
        ) : null}
      </header>
      <div className="v4-recommendation__facets">
        <div className="v4-facet">
          <p className="v4-facet__label">Почему</p>
          <ul>
            {(recommendation.why || []).map(item => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>
        <div className="v4-facet">
          <p className="v4-facet__label">Ожидаемый эффект</p>
          <ul>
            {(recommendation.expected_effect || []).map(item => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>
        <div className="v4-facet">
          <p className="v4-facet__label">Стоимость</p>
          <ul>
            <li>{recommendation.estimated_cost || 'не оценена'}</li>
          </ul>
        </div>
        <div className="v4-facet">
          <p className="v4-facet__label">Риск</p>
          <ul>
            <li>{recommendation.risk || 'не оценён'}</li>
            {recommendation.risk_reason ? <li className="v4-row__meta">{recommendation.risk_reason}</li> : null}
          </ul>
        </div>
      </div>

      {(recommendation.evidence || []).length ? (
        <div>
          <p className="v4-facet__label">Доказательства</p>
          <ul className="v4-evidence-chips">
            {recommendation.evidence.map(item => (
              <li key={item.reference} className="v4-chip">
                {item.label}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {recommendation.action ? (
        <Decisions
          item={recommendation.action}
          permissions={permissions}
          onApprove={onApprove}
          onRevise={onRevise}
          onReject={onReject}
        />
      ) : null}
    </article>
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
        Одобрить
      </button>
      <button
        type="button"
        className="v4-decision v4-decision--revise"
        onClick={() => onRevise && onRevise(item)}
        disabled={!onRevise || !pending || !allowed}
        title={title}
      >
        Изменить
      </button>
      <button
        type="button"
        className="v4-decision v4-decision--reject"
        onClick={() => onReject && onReject(item)}
        disabled={!onReject || !pending || !allowed}
        title={title}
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
