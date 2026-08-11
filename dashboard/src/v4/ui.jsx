/**
 * Shared presentation primitives for Dashboard V4.
 *
 * Nine sections share these so the surface stays one thing rather than nine
 * that merely look alike. Nothing here fetches, decides, or stores; each
 * primitive renders what it is given and says plainly when it was given
 * nothing.
 */
import { ActionLifecycle, formatMoney } from './contracts'

// Small hand-rolled line icons -- no emoji, no icon-font/library dependency,
// same convention as the sidebar's own icons (Shell.jsx). Every icon here is
// a plain, non-text SVG sibling, never wrapped around a string a test
// matches by exact text, so it cannot change any element's accessible name
// or textContent.
const CARD_ICON_PATHS = Object.freeze({
  attention: (
    <>
      <path d="M4 5.5h16v13H4Z" />
      <path d="M4 12h4.3l1.3 2.3h4.3L15.2 12H20" />
    </>
  ),
  alerts: (
    <>
      <path d="M12 3.4 2.6 20.2h18.8Z" />
      <path d="M12 9.4v5" />
      <circle cx="12" cy="17.3" r="0.75" fill="currentColor" stroke="none" />
    </>
  ),
  kpi: <path d="M4.5 20V10M10.3 20V4M16 20v-7M4.5 20h15.5" />,
  evidence: (
    <>
      <path d="M6 3.5h9l3.5 3.5V20.5H6Z" />
      <path d="M15 3.5V7h3.5" />
      <path d="M8.4 12.2h7.2M8.4 15.4h7.2M8.4 9h3" />
    </>
  ),
  audit: (
    <>
      <circle cx="12" cy="12" r="8.6" />
      <path d="M12 7.4v5l3.4 2" />
    </>
  ),
})

export function CardIcon({ name }) {
  return (
    <svg
      className="v4-card__title-icon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {CARD_ICON_PATHS[name] || null}
    </svg>
  )
}

/**
 * One glyph for both the risk taxonomy (attention items: high/standard) and
 * alerts_core's own severities (critical/warning) -- they are two closed
 * sets that already share the same row styling, so they share this icon's
 * tone mapping too rather than growing a second, parallel icon set.
 */
function severityTone(value) {
  if (value === 'critical' || value === 'high') return 'danger'
  if (value === 'warning' || value === 'medium') return 'warn'
  return 'neutral'
}

export function SeverityIcon({ value }) {
  const tone = severityTone(value)
  return (
    <svg
      className={`v4-severity-icon v4-severity-icon--${tone}`}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <path d="M12 3.4 2.6 20.2h18.8Z" />
      <path d="M12 9.4v5" />
      <circle cx="12" cy="17.3" r="0.75" fill="currentColor" stroke="none" />
    </svg>
  )
}

export function Card({ title, hint = null, wide = false, icon = null, headerRight = null, children }) {
  return (
    // data-tone reuses the same icon name to give each card its own accent
    // (the top edge line, the title icon color) -- purely presentational, it
    // never changes what a card's own state/content says.
    <section className={`v4-card${wide ? ' v4-card--wide' : ''}`} data-tone={icon || undefined}>
      <header className="v4-card__header">
        <h2 className="v4-card__title">
          {icon ? <CardIcon name={icon} /> : null}
          {title}
        </h2>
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
function DeltaIcon({ direction }) {
  const d = direction === 'up' ? 'M5 15.5 10 9l4.5 4.5L19 6.5' : direction === 'down' ? 'M5 8.5 10 15l4.5-4.5L19 17.5' : 'M5 12h14'
  return (
    <svg className="v4-stat__delta-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      <path d={d} />
    </svg>
  )
}

export function Stat({ label, value, delta = null, deltaLabel = '', trend = [] }) {
  const direction = delta === null || delta === undefined ? null : delta > 0 ? 'up' : delta < 0 ? 'down' : 'flat'
  return (
    <li className="v4-stat">
      <span className="v4-stat__label">{label}</span>
      <span className="v4-stat__value">{value ?? '—'}</span>
      {direction ? (
        <span className={`v4-stat__delta v4-stat__delta--${direction}`} data-direction={direction}>
          <DeltaIcon direction={direction} />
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
const FACET_ICON_PATHS = Object.freeze({
  why: (
    <>
      <path d="M12 3.3a5.7 5.7 0 0 0-3.3 10.4c.5.35.8.85.8 1.4v.5h5v-.5c0-.55.3-1.05.8-1.4A5.7 5.7 0 0 0 12 3.3Z" />
      <path d="M9.6 17.6h4.8M10.4 20.2h3.2" />
    </>
  ),
  effect: (
    <>
      <path d="M4 16.5 9 11l4 4 7-8" />
      <path d="M15 7h5v5" />
    </>
  ),
  cost: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M12 7.5v9M9.4 9.6c0-1.05 1.1-1.9 2.6-1.9s2.6.65 2.6 1.6c0 2.2-5.2 1-5.2 3.2 0 .95 1.15 1.6 2.6 1.6s2.6-.85 2.6-1.9" />
    </>
  ),
  risk: (
    <>
      <path d="M12 3.5 4.5 6.5v5.3c0 4.6 3.2 7.6 7.5 8.7 4.3-1.1 7.5-4.1 7.5-8.7V6.5Z" />
      <path d="M9.4 12l1.9 1.9 3.3-3.9" />
    </>
  ),
})

function FacetIcon({ name }) {
  return (
    <svg
      className="v4-facet__icon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {FACET_ICON_PATHS[name]}
    </svg>
  )
}

export function Recommendation({ recommendation, onApprove, onRevise, onReject, permissions = null, busy = false }) {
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
          <p className="v4-facet__label"><FacetIcon name="why" />Почему</p>
          <ul>
            {(recommendation.why || []).map(item => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>
        <div className="v4-facet">
          <p className="v4-facet__label"><FacetIcon name="effect" />Ожидаемый эффект</p>
          <ul>
            {(recommendation.expected_effect || []).map(item => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>
        <div className="v4-facet">
          <p className="v4-facet__label"><FacetIcon name="cost" />Стоимость</p>
          <ul>
            <li>{recommendation.estimated_cost || 'не оценена'}</li>
          </ul>
        </div>
        <div className="v4-facet">
          <p className="v4-facet__label"><FacetIcon name="risk" />Риск</p>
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
          busy={busy}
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

function DecisionIcon({ kind }) {
  const d =
    kind === 'approve'
      ? 'M5 12.5 9.5 17 19 7'
      : kind === 'revise'
        ? 'M4 20l1-4.8L15.6 4.6l3.8 3.8L8.8 19 4 20Z'
        : 'M6 6l12 12M18 6 6 18'
  return (
    <svg className="v4-decision__icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.1" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      <path d={d} />
    </svg>
  )
}

/**
 * `busy` is a distinct signal from `pending`/`allowed`: a decision already in
 * flight for this exact item disables all three controls and marks the group
 * `aria-busy`, independent of whether the underlying proposal is still
 * decidable. The caller (Today.jsx/Approvals.jsx) is the one who knows which
 * decision belongs to which row, so it computes `busy` per item and passes it
 * in -- this component never guesses it from a global flag that would
 * disable every row on the screen for one row's in-flight request.
 *
 * Every button keeps its visible text as an exact prefix of its `aria-label`
 * (WCAG 2.5.3 Label in Name) -- the suffix only adds the item's own subject
 * so a screen-reader user who jumps a page's button list out of context
 * ("Одобрить", "Одобрить", "Одобрить"...) can still tell them apart, the same
 * way a sighted user already can from the row it sits in.
 */
export function Decisions({ item, permissions = null, onApprove = null, onRevise = null, onReject = null, busy = false }) {
  const pending = item.state === ActionLifecycle.PROPOSED
  const { allowed, reason } = mayDecide(permissions, item.action_type)
  // "Not yours to decide" is a different message from "already decided", and
  // an operator who cannot act deserves to know which one they are looking at.
  const title = allowed ? undefined : `Недоступно для вашей роли: ${reason}`
  const subject = item.title || item.intent || item.action_type
  return (
    <div className="v4-decisions" data-decidable={allowed ? 'true' : 'false'} aria-busy={busy ? 'true' : 'false'}>
      <button
        type="button"
        className="v4-decision v4-decision--approve"
        onClick={() => onApprove && onApprove(item)}
        disabled={!onApprove || !pending || !allowed || busy}
        title={title}
        aria-label={`Одобрить: ${subject}`}
      >
        <DecisionIcon kind="approve" /> Одобрить
      </button>
      <button
        type="button"
        className="v4-decision v4-decision--revise"
        onClick={() => onRevise && onRevise(item)}
        disabled={!onRevise || !pending || !allowed || busy}
        title={title}
        aria-label={`Изменить: ${subject}`}
      >
        <DecisionIcon kind="revise" /> Изменить
      </button>
      <button
        type="button"
        className="v4-decision v4-decision--reject"
        onClick={() => onReject && onReject(item)}
        disabled={!onReject || !pending || !allowed || busy}
        title={title}
        aria-label={`Отклонить: ${subject}`}
      >
        <DecisionIcon kind="reject" /> Отклонить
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

/** alerts_core's own severity vocabulary -- distinct from, but overlapping
 * with (see `severityTone` above), the risk taxonomy `RISK_LABELS` covers. */
export const SEVERITY_LABELS = Object.freeze({
  info: 'Информация',
  warning: 'Предупреждение',
  critical: 'Критично',
})

/**
 * `SeverityIcon` varies only by color -- not an accessible way to convey
 * severity on its own (WCAG 1.4.1). Every row that shows the icon must show
 * this text beside it. A given value may come from either the risk taxonomy
 * (high/standard/medium/low) or alerts_core's own severities
 * (info/warning/critical); callers do not have to know which one a
 * particular field uses.
 */
export function severityLabel(value) {
  return RISK_LABELS[value] || SEVERITY_LABELS[value] || value
}
