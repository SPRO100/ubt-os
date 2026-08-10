/**
 * Honest state presentation for Dashboard V4.
 *
 * Each non-ready state renders a distinct, labelled block. The dashboard
 * must never show an empty panel that could be mistaken for "no results" when
 * the real cause was an outage, stale data, or a partial answer.
 */
import { DataState, RUSSIAN_STATE_LABELS } from './contracts'

export function StateBlock({ state, reason = null, uncertainty = [], testOnly = false, children = null }) {
  // "Clean" means genuinely live and unqualified -- no seeded-data banner, no
  // named uncertainty. Only this case may ever show a success indicator: a
  // ready render that also carries testOnly or uncertainty falls through to
  // the general branch below and gets the same neutral "i" icon every other
  // caveated state gets, never the checkmark, so a viewer can never read
  // "confirmed good" next to "this is not real data" / "this figure is
  // uncertain" (see v4.css's `.v4-state--clean` vs `.v4-state[data-state]`).
  if (state === DataState.READY && !testOnly && uncertainty.length === 0) {
    return (
      <div className="v4-state v4-state--clean" data-state="ready" data-clean="true">
        {children}
      </div>
    )
  }
  const label = RUSSIAN_STATE_LABELS[state] || RUSSIAN_STATE_LABELS[DataState.ERROR]
  const isBusy = state === DataState.LOADING
  return (
    <div className={`v4-state v4-state--${state}`} data-state={state}>
      <p
        className="v4-state__label"
        role="status"
        aria-live={isBusy ? 'polite' : 'off'}
        aria-busy={isBusy ? 'true' : 'false'}
      >
        {label}
      </p>
      {reason ? (
        <p className="v4-state__reason" data-reason={reason}>
          Причина: <code>{reason}</code>
        </p>
      ) : null}
      {uncertainty.length > 0 ? (
        <ul className="v4-state__uncertainty" aria-label="Неопределённость данных">
          {uncertainty.map(item => (
            <li key={item}>
              <code>{item}</code>
            </li>
          ))}
        </ul>
      ) : null}
      {testOnly ? (
        <p className="v4-state__test-only" data-test-only="true">
          Тестовые данные — не боевые показатели
        </p>
      ) : null}
      {state === DataState.READY || state === DataState.PARTIAL || state === DataState.STALE ? children : null}
    </div>
  )
}

/** Render an envelope, keeping its state and uncertainty visible. */
export function Envelope({ value, children }) {
  if (!value) {
    return <StateBlock state={DataState.LOADING} />
  }
  return (
    <StateBlock
      state={value.state}
      reason={value.reason}
      uncertainty={value.uncertainty || []}
      testOnly={value.isTestOnly === true}
    >
      {typeof children === 'function' ? children(value.data) : children}
    </StateBlock>
  )
}
