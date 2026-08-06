import { describe, expect, it } from 'vitest'
import { DataState, envelope, formatMoney, testOnlyEnvelope, totalsByCurrency } from './contracts'

describe('Dashboard V4 money contract', () => {
  it('renders an explicit amount and scale without assuming two decimals', () => {
    expect(formatMoney({ amount: 500, scale: 0, currency: 'USDT' })).toBe('500 USDT')
    expect(formatMoney({ amount: 999, scale: 2, currency: 'RUB' })).toBe('9.99 RUB')
    expect(formatMoney({ amount: 5, scale: 3, currency: 'USD' })).toBe('0.005 USD')
    expect(formatMoney({ amount: -250, scale: 2, currency: 'USD' })).toBe('-2.50 USD')
  })

  it('refuses to render an unknown currency or a malformed amount', () => {
    expect(formatMoney({ amount: 1, scale: 0, currency: 'EUR' })).toBe('—')
    expect(formatMoney({ amount: 'many', scale: 0, currency: 'USD' })).toBe('—')
    expect(formatMoney(null)).toBe('—')
  })

  it('never sums across currencies and reports the uncertainty instead', () => {
    const mixed = totalsByCurrency([
      { amount: 500, scale: 0, currency: 'USDT' },
      { amount: 10, scale: 0, currency: 'USD' },
    ])
    expect(mixed.rows).toHaveLength(2)
    expect(mixed.uncertainty).toEqual(['mixed_currency_requires_exchange_rate'])
  })

  it('adds within one currency and scale and stays certain', () => {
    const single = totalsByCurrency([
      { amount: 500, scale: 0, currency: 'USDT' },
      { amount: 250, scale: 0, currency: 'USDT' },
    ])
    expect(single.rows).toEqual([{ currency: 'USDT', scale: 0, amount: 750 }])
    expect(single.uncertainty).toEqual([])
  })

  it('keeps different scales of one currency apart rather than adding them', () => {
    const scaled = totalsByCurrency([
      { amount: 1, scale: 0, currency: 'USD' },
      { amount: 1, scale: 2, currency: 'USD' },
    ])
    expect(scaled.rows).toHaveLength(2)
  })
})

describe('Dashboard V4 envelopes', () => {
  it('collapses an unknown state to error instead of passing it through', () => {
    const value = envelope('definitely-not-a-state')
    expect(value.state).toBe(DataState.ERROR)
    expect(value.reason).toBe('unknown_state')
  })

  it('marks seeded data so it cannot be presented as live', () => {
    expect(testOnlyEnvelope(DataState.READY, { data: {} }).isTestOnly).toBe(true)
    expect(envelope(DataState.READY, { data: {} }).isTestOnly).toBe(false)
  })

  it('freezes the envelope so a component cannot mutate shared state', () => {
    const value = envelope(DataState.READY, { data: { a: 1 } })
    expect(Object.isFrozen(value)).toBe(true)
  })
})
