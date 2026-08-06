/**
 * Profit Center — revenue, cost, profit and attribution quality.
 *
 * Currencies are reported separately and never summed without a confirmed
 * rate. A single reassuring total across USDT, USD and RUB would be an
 * invented number, and this is the screen where an invented number does the
 * most damage.
 *
 * Attribution coverage is shown beside the money rather than below it. A
 * profit figure computed from half the conversions is a different claim from
 * the same figure computed from all of them.
 */
import { Envelope } from '../states'
import { Card, Empty, MoneyRow, Stat } from '../ui'

export default function ProfitCenter({ economics = null, attribution = null, rounding = null }) {
  return (
    <div className="v4-grid">
      <Card title="Экономика" wide hint="По валютам раздельно; кросс-валютный итог не выводится">
        <Envelope value={economics}>
          {data => {
            if (!data) return null
            return (
              <ul className="v4-list">
                <MoneyRow label="Выручка" entries={data.revenue || []} />
                <MoneyRow label="Затраты" entries={data.cost || []} />
                <MoneyRow label="Прибыль" entries={data.profit || []} />
              </ul>
            )
          }}
        </Envelope>
      </Card>

      <Card title="Качество атрибуции" hint="Сколько результатов удалось связать с источником">
        <Envelope value={attribution}>
          {data => {
            if (!data) return null
            return (
              <ul className="v4-stats">
                <Stat
                  label="Покрытие"
                  value={typeof data.coverage === 'number' ? `${Math.round(data.coverage * 100)}%` : '—'}
                />
                <Stat label="Конверсии" value={data.conversions ?? 0} trend={data.conversions_trend || []} />
                <Stat label="Без атрибуции" value={data.unattributed ?? 0} />
                {/* No source reports this yet, and 0 would claim "nothing
                    pending" rather than "unknown" — the same distinction
                    coverage already makes above. */}
                <Stat label="Не завершены" value={typeof data.pending === 'number' ? data.pending : '—'} />
              </ul>
            )
          }}
        </Envelope>
      </Card>

      <Card title="Округления" hint="Остатки не исчезают">
        <Envelope value={rounding}>
          {data => {
            const items = (data && data.items) || []
            if (!items.length) return <Empty>Все расчёты были точными.</Empty>
            return (
              <ul className="v4-list">
                {items.map(item => (
                  <li key={item.source_event_id} className="v4-row">
                    <span className="v4-row__title">{item.source_event_id}</span>
                    <span className="v4-row__spacer" />
                    <span className="v4-row__meta">{item.note}</span>
                  </li>
                ))}
              </ul>
            )
          }}
        </Envelope>
      </Card>
    </div>
  )
}
