/**
 * Honest state presentation for Dashboard V4.
 *
 * Each non-ready state renders a distinct, labelled block. The dashboard
 * must never show an empty panel that could be mistaken for "no results" when
 * the real cause was an outage, stale data, or a partial answer.
 */
import { DataState, RUSSIAN_STATE_LABELS } from './contracts'

// Reason codes the whole app can surface through the shared `Envelope`/
// `StateBlock` machinery, translated to a short honest sentence. An unmapped
// reason still renders as its raw code (see `reasonLabel` below) rather than
// being guessed at -- this list only grows when a code is common enough to
// need its own explanation everywhere it appears.
const REASON_LABELS = Object.freeze({
  no_active_workspace: 'Нет выбранного рабочего пространства',
  no_active_project: 'Нет выбранного проекта',
})

function reasonLabel(reason) {
  return REASON_LABELS[reason] || reason
}

export function StateBlock({ state, reason = null, uncertainty = [], testOnly = false, children = null }) {
  // "Clean" means genuinely live and unqualified -- no seeded-data banner, no
  // named uncertainty. Only this case may ever show a success indicator: a
  // ready render that also carries named uncertainty falls through to the
  // general branch below and gets the same neutral "i" icon every other
  // caveated state gets, never the checkmark, so a viewer can never read
  // "confirmed good" next to "this figure is uncertain" (see v4.css's
  // `.v4-state--clean` vs `.v4-state[data-state]`).
  const unqualifiedReady = state === DataState.READY && uncertainty.length === 0
  if (unqualifiedReady && !testOnly) {
    return (
      <div className="v4-state v4-state--clean" data-state="ready" data-clean="true">
        {children}
      </div>
    )
  }
  // Seeded but otherwise unqualified: no per-card "Данные полные" label and
  // no repeated amber banner -- the one honest, page-level "this screen is
  // showing demo data" signal (Shell.jsx's context-bar badge, driven by the
  // same isTestOnly flags) already covers it, so eight further repetitions
  // are noise, not honesty. Never the checkmark though: `--quiet` has no
  // `::before` at all, unlike `--clean`'s `✓` -- this must never be read as
  // "verified", only as "nothing extra to add here". A test-only card that
  // also carries real uncertainty still gets the full banner below: seeded
  // data with an unresolved caveat (e.g. mixed currency) is not the same
  // claim as seeded-and-otherwise-fine.
  if (unqualifiedReady && testOnly) {
    return (
      <div className="v4-state v4-state--quiet" data-state="ready" data-test-only-quiet="true">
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
          Причина: {REASON_LABELS[reason] ? reasonLabel(reason) : <code>{reason}</code>}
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
  // `StateBlock` only ever *displays* its children for ready/partial/stale
  // (see the `state === ... ? children : null` line above) -- but a
  // function child must not even be *called* outside that set, because
  // `value.data` is `null` for every other state (unavailable/error/empty/
  // loading) and a caller destructuring it immediately (the common,
  // reasonable shape for a render-prop) crashes before StateBlock gets the
  // chance to discard the result.
  const isShown = value.state === DataState.READY || value.state === DataState.PARTIAL || value.state === DataState.STALE
  return (
    <StateBlock
      state={value.state}
      reason={value.reason}
      uncertainty={value.uncertainty || []}
      testOnly={value.isTestOnly === true}
    >
      {isShown ? (typeof children === 'function' ? children(value.data) : children) : null}
    </StateBlock>
  )
}
