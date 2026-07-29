export const CURRENCY_CODES = ['USDT', 'USD', 'RUB']

export function formatMinorUnits(amount, currency) {
  if (amount == null) return '—'
  const currencyLabel = currency || 'валюта не указана'
  return `${String(amount)} minor units (${currencyLabel})`
}
