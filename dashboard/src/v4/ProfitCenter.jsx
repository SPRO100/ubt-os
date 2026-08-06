/**
 * Profit Center — revenue, cost and coverage with hard currency boundaries.
 *
 * USDT, USD and RUB are reported separately and never added together. Without
 * a confirmed exchange-rate snapshot a combined total would be an invented
 * number, so the screen shows the per-currency rows plus explicit uncertainty
 * instead of a single reassuring figure.
 */
import { formatMoney, totalsByCurrency } from './contracts'
import { Envelope } from './states'

function CurrencyTable({ caption, entries }) {
  const { rows, uncertainty } = totalsByCurrency(entries)
  return (
    <div className="v4-currency">
      <table className="v4-currency__table">
        <caption>{caption}</caption>
        <thead>
          <tr>
            <th scope="col">Валюта</th>
            <th scope="col">Сумма</th>
          </tr>
        </thead>
        <tbody>
          {rows.length === 0 ? (
            <tr>
              <td colSpan={2}>—</td>
            </tr>
          ) : (
            rows.map(row => (
              <tr key={`${row.currency}:${row.scale}`}>
                <th scope="row">{row.currency}</th>
                <td>{formatMoney(row)}</td>
              </tr>
            ))
          )}
        </tbody>
      </table>
      {uncertainty.length > 0 ? (
        <p className="v4-currency__uncertainty" data-uncertainty={uncertainty[0]}>
          Итог по нескольким валютам не выводится без подтверждённого курса.
        </p>
      ) : null}
    </div>
  )
}

export default function ProfitCenter({ value }) {
  return (
    <section className="v4-screen v4-screen--profit" aria-labelledby="v4-profit-title">
      <h2 id="v4-profit-title">Profit Center</h2>
      <Envelope value={value}>
        {data => {
          if (!data) return null
          return (
            <div className="v4-profit">
              <CurrencyTable caption="Выручка" entries={data.revenue} />
              <CurrencyTable caption="Затраты" entries={data.cost} />
              <p className="v4-profit__coverage">
                Полнота данных:{' '}
                {typeof data.coverage === 'number' ? `${Math.round(data.coverage * 100)}%` : 'неизвестна'}
              </p>
            </div>
          )
        }}
      </Envelope>
    </section>
  )
}
