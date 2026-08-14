import { describe, expect, it } from 'vitest'
import { CAPABILITIES, Maturity, assertProviderNeutral, deriveCapability, deriveMaturityView } from './capability'
import { DataState, envelope } from './contracts'

describe('capability maturity derivation', () => {
  it('separates "switched off" from "waiting for an external connection"', () => {
    expect(deriveCapability('messaging', { available: false, reason: 'disabled_by_flag' }).maturity).toBe(
      Maturity.UNAVAILABLE,
    )
    expect(deriveCapability('publication', { available: false, requires_external: true }).maturity).toBe(
      Maturity.PENDING_EXTERNAL,
    )
  })

  it('treats a missing snapshot as unknown rather than unavailable', () => {
    const row = deriveCapability('storage', null)
    expect(row.maturity).toBe(Maturity.UNKNOWN)
    expect(row.reason).toBe('no_snapshot')
  })

  it('marks an available capability with blockers as partial', () => {
    expect(deriveCapability('storage', { available: true, blocking: ['quota_unverified'] }).maturity).toBe(
      Maturity.PARTIAL,
    )
    expect(deriveCapability('language', { available: true }).maturity).toBe(Maturity.READY)
  })

  it('refuses an unregistered capability name', () => {
    expect(deriveCapability('some_vendor_api', { available: true }).maturity).toBe(Maturity.UNKNOWN)
  })
})

describe('capability maturity view', () => {
  it('lists every registered capability even when the server omitted it', () => {
    const view = deriveMaturityView(envelope(DataState.READY, { data: { capabilities: { language: { available: true } } } }))
    expect(view.rows).toHaveLength(CAPABILITIES.length)
    expect(view.state).toBe(DataState.PARTIAL)
    expect(view.uncertainty).toEqual(['capability_snapshot_incomplete'])
  })

  it('is ready only when every capability was reported', () => {
    const capabilities = Object.fromEntries(CAPABILITIES.map(name => [name, { available: true }]))
    const view = deriveMaturityView(envelope(DataState.READY, { data: { capabilities } }))
    expect(view.state).toBe(DataState.READY)
    expect(view.uncertainty).toEqual([])
  })

  it('keeps the full row set during an outage so nothing silently disappears', () => {
    const view = deriveMaturityView(envelope(DataState.UNAVAILABLE, { reason: 'network_unreachable' }))
    expect(view.state).toBe(DataState.UNAVAILABLE)
    expect(view.rows).toHaveLength(CAPABILITIES.length)
    expect(view.rows.every(row => row.maturity === Maturity.UNKNOWN)).toBe(true)
  })

  it('never names a concrete provider', () => {
    const capabilities = Object.fromEntries(CAPABILITIES.map(name => [name, { available: true }]))
    const view = deriveMaturityView(envelope(DataState.READY, { data: { capabilities } }))
    expect(assertProviderNeutral(view.rows)).toBe(true)
    const serialized = JSON.stringify(view)
    for (const vendor of ['higgsfield', 'supabase', 'publer', 'anthropic', 'elevenlabs', 'telegram', 'keitaro']) {
      expect(serialized.toLowerCase()).not.toContain(vendor)
    }
  })
})
