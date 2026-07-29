import { describe, expect, it } from 'vitest'
import { CURRENCY_CODES, formatMinorUnits } from './money'

describe('C1 money formatter', () => {
  it('supports the UBT-OS base currencies without assuming precision', () => {
    expect(CURRENCY_CODES).toEqual(['USDT', 'USD', 'RUB'])
    expect(formatMinorUnits(500, 'USDT')).toBe('500 minor units (USDT)')
    expect(formatMinorUnits(500, 'USD')).toBe('500 minor units (USD)')
    expect(formatMinorUnits(500, 'RUB')).toBe('500 minor units (RUB)')
  })

  it('never renders an integer minor-unit value as a major-unit amount', () => {
    expect(formatMinorUnits(500, 'USDT')).not.toBe('500 USDT')
    expect(formatMinorUnits(null, 'RUB')).toBe('—')
  })
})
