/**
 * Canonical Dashboard V4 view contracts.
 *
 * Every value the UI renders arrives as one of these typed envelopes. The
 * dashboard has no second source of truth: it never reads a provider, a
 * database, or a cached business value from browser storage, so an unknown
 * or degraded server state has to be shown honestly rather than hidden
 * behind a blank panel.
 */

/** Presentation states. `ready` is the only one carrying complete data. */
export const DataState = Object.freeze({
  LOADING: 'loading',
  READY: 'ready',
  EMPTY: 'empty',
  PARTIAL: 'partial',
  STALE: 'stale',
  UNAVAILABLE: 'unavailable',
  ERROR: 'error',
})

const DATA_STATES = new Set(Object.values(DataState))

/** Server-owned action lifecycle, mirrored from the control-surface core. */
export const ActionLifecycle = Object.freeze({
  PROPOSED: 'proposed',
  APPROVED: 'approved',
  REJECTED: 'rejected',
  // Sent back to its author with a note. Distinct from rejected: the author's
  // next step differs, and the client must not collapse the two.
  REVISION_REQUESTED: 'revision_requested',
  RETRYABLE: 'retryable',
  DLQ: 'dlq',
  DUPLICATE: 'duplicate',
  UNAVAILABLE: 'unavailable',
  READY: 'ready',
})

const ACTION_LIFECYCLES = new Set(Object.values(ActionLifecycle))

/** Base currencies. The dashboard never converts between them. */
export const CURRENCY_CODES = Object.freeze(['USDT', 'USD', 'RUB'])

export const RUSSIAN_STATE_LABELS = Object.freeze({
  [DataState.LOADING]: 'Загружаем…',
  [DataState.READY]: 'Данные полные',
  [DataState.EMPTY]: 'Данных нет',
  [DataState.PARTIAL]: 'Данные неполные',
  [DataState.STALE]: 'Данные устарели',
  [DataState.UNAVAILABLE]: 'Источник недоступен',
  [DataState.ERROR]: 'Ошибка загрузки',
})

export function isDataState(value) {
  return DATA_STATES.has(value)
}

export function isActionLifecycle(value) {
  return ACTION_LIFECYCLES.has(value)
}

/**
 * Build a typed envelope. Unknown states collapse to `error` rather than
 * being rendered as if they were valid — a silent pass-through would let a
 * malformed server response look like real data.
 */
export function envelope(state, { data = null, uncertainty = [], reason = null, traceId = null } = {}) {
  const resolved = isDataState(state) ? state : DataState.ERROR
  return Object.freeze({
    state: resolved,
    data,
    uncertainty: Object.freeze([...uncertainty]),
    reason: resolved === DataState.ERROR && !reason ? 'unknown_state' : reason,
    traceId,
    isTestOnly: false,
  })
}

/** Mark seeded data so it can never be presented as live (R6-AC-08). */
export function testOnlyEnvelope(state, options = {}) {
  return Object.freeze({ ...envelope(state, options), isTestOnly: true })
}

/**
 * Money is an integer amount with an explicit scale. There is no assumed
 * two-decimal precision and no invented USDT precision.
 */
export function formatMoney(money) {
  if (!money || typeof money.amount !== 'number' || !CURRENCY_CODES.includes(money.currency)) {
    return '—'
  }
  const scale = Number.isInteger(money.scale) && money.scale >= 0 ? money.scale : 0
  const negative = money.amount < 0
  const digits = String(Math.abs(money.amount)).padStart(scale + 1, '0')
  const whole = digits.slice(0, digits.length - scale)
  const fraction = scale > 0 ? `.${digits.slice(digits.length - scale)}` : ''
  return `${negative ? '-' : ''}${whole}${fraction} ${money.currency}`
}

/**
 * Group totals per currency and never sum across them. Mixing currencies
 * without a confirmed exchange-rate snapshot would invent a number, so the
 * result carries explicit uncertainty instead.
 */
export function totalsByCurrency(entries) {
  const totals = new Map()
  for (const entry of entries || []) {
    if (!entry || !CURRENCY_CODES.includes(entry.currency)) continue
    const key = `${entry.currency}:${Number.isInteger(entry.scale) ? entry.scale : 0}`
    const current = totals.get(key)
    totals.set(key, {
      currency: entry.currency,
      scale: Number.isInteger(entry.scale) ? entry.scale : 0,
      amount: (current ? current.amount : 0) + entry.amount,
    })
  }
  const rows = [...totals.values()].sort((left, right) => left.currency.localeCompare(right.currency))
  const uncertainty = rows.length > 1 ? ['mixed_currency_requires_exchange_rate'] : []
  return { rows, uncertainty }
}
