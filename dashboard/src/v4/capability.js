/**
 * Provider-neutral capability and maturity views (R6-AC-15).
 *
 * The dashboard describes what the system *can* do in terms of capabilities,
 * never in terms of a named vendor. A capability that depends on an external
 * integration is reported as pending or unavailable with its blocking reason
 * shown, so an operator is never left guessing whether a quiet panel means
 * "nothing happened" or "this was never connected".
 */
import { DataState } from './contracts'

/** Closed capability set, mirrored from the provider-neutral core ports. */
export const CAPABILITIES = Object.freeze([
  'research',
  'language',
  'media',
  'storage',
  'publication',
  'source',
  'exchange_rate',
  'messaging',
])

export const Maturity = Object.freeze({
  READY: 'ready',
  PARTIAL: 'partial',
  PENDING_EXTERNAL: 'pending_external',
  UNAVAILABLE: 'unavailable',
  UNKNOWN: 'unknown',
})

export const MATURITY_LABELS = Object.freeze({
  [Maturity.READY]: 'Готово',
  [Maturity.PARTIAL]: 'Частично',
  [Maturity.PENDING_EXTERNAL]: 'Ждёт внешнего подключения',
  [Maturity.UNAVAILABLE]: 'Недоступно',
  [Maturity.UNKNOWN]: 'Состояние неизвестно',
})

/**
 * Derive one capability row from a snapshot.
 *
 * A missing snapshot is `unknown`, not `unavailable`: the difference matters,
 * because "we did not hear back" and "this is switched off" call for
 * different operator actions.
 */
export function deriveCapability(capability, snapshot) {
  if (!CAPABILITIES.includes(capability)) {
    return { capability, maturity: Maturity.UNKNOWN, reason: 'unregistered_capability', allowedRoles: [], blocking: [] }
  }
  if (!snapshot || typeof snapshot !== 'object') {
    return { capability, maturity: Maturity.UNKNOWN, reason: 'no_snapshot', allowedRoles: [], blocking: [] }
  }
  const blocking = Array.isArray(snapshot.blocking) ? [...snapshot.blocking] : []
  const allowedRoles = Array.isArray(snapshot.allowed_roles) ? [...snapshot.allowed_roles] : []
  let maturity = Maturity.UNKNOWN
  if (snapshot.available === true) {
    maturity = blocking.length > 0 ? Maturity.PARTIAL : Maturity.READY
  } else if (snapshot.available === false) {
    maturity = snapshot.requires_external === true ? Maturity.PENDING_EXTERNAL : Maturity.UNAVAILABLE
  }
  return {
    capability,
    maturity,
    reason: snapshot.reason || (maturity === Maturity.READY ? null : 'capability_unavailable'),
    allowedRoles,
    blocking,
  }
}

/**
 * Build the whole maturity view. Every registered capability appears, even
 * when the server said nothing about it — an omitted row would silently
 * shrink the picture the operator is judging.
 */
export function deriveMaturityView(envelopeValue) {
  if (!envelopeValue || envelopeValue.state === DataState.LOADING) {
    return { state: DataState.LOADING, rows: [], uncertainty: [] }
  }
  if (envelopeValue.state !== DataState.READY) {
    return {
      state: envelopeValue.state,
      rows: CAPABILITIES.map(capability => deriveCapability(capability, null)),
      uncertainty: [...(envelopeValue.uncertainty || [])],
    }
  }
  const snapshots = (envelopeValue.data && envelopeValue.data.capabilities) || {}
  const rows = CAPABILITIES.map(capability => deriveCapability(capability, snapshots[capability]))
  const unknown = rows.filter(row => row.maturity === Maturity.UNKNOWN)
  const uncertainty = unknown.length > 0 ? ['capability_snapshot_incomplete'] : []
  const state = unknown.length > 0 ? DataState.PARTIAL : DataState.READY
  return { state, rows, uncertainty }
}

/** No concrete provider may ever be named by a capability view. */
export function assertProviderNeutral(rows) {
  return (rows || []).every(row => CAPABILITIES.includes(row.capability))
}
