/**
 * Today — what the project looks like right now and what needs a decision.
 *
 * Laid out the way the owner's reference lays out its own landing screen:
 * a wide main column for the state of the project, and a narrower side
 * column that never scrolls out of view carrying exactly the two things an
 * operator opens this screen to check first -- what needs a decision, and
 * what is actively at risk.
 */
import { Envelope } from '../states'
import { Card, Empty, Stat } from '../ui'
import { LIFECYCLE_LABELS, RISK_LABELS } from '../ui'

export default function Today({ health = null, kpi = null, attention = null, risks = null }) {
  return (
    <div className="v4-today">
      <div className="v4-today__main">
        <Card title="Здоровье проекта">
          <Envelope value={health}>
            {data => {
              if (!data) return null
              return (
                <ul className="v4-list">
                  {(data.checks || []).map(check => (
                    <li key={check.id} className="v4-row" data-severity={check.severity}>
                      <span className="v4-row__title">{check.label}</span>
                      <span className="v4-row__spacer" />
                      <span className="v4-row__meta">{check.state}</span>
                    </li>
                  ))}
                  {!(data.checks || []).length ? <Empty>Проверок нет.</Empty> : null}
                </ul>
              )
            }}
          </Envelope>
        </Card>

        <Card title="Ключевые показатели" hint="за 7 дней">
          <Envelope value={kpi}>
            {data => {
              const items = (data && data.items) || []
              if (!items.length) return <Empty />
              return (
                <ul className="v4-stats">
                  {items.map(item => (
                    <Stat
                      key={item.label}
                      label={item.label}
                      value={item.value}
                      delta={item.delta}
                      deltaLabel={item.delta_label || ''}
                      trend={item.trend || []}
                    />
                  ))}
                </ul>
              )
            }}
          </Envelope>
        </Card>
      </div>

      <div className="v4-today__side">
        <Card title="Требуют вашего решения" hint="Оркестратор не действует сам">
          <Envelope value={attention}>
            {data => {
              const items = (data && data.items) || []
              if (!items.length) return <Empty>Ничего не ждёт решения.</Empty>
              return (
                <ul className="v4-list">
                  {items.map(item => (
                    <li key={item.action_id} className="v4-row" data-risk={item.risk}>
                      <div className="v4-row__stack">
                        <span className="v4-row__title">{item.title || item.action_type}</span>
                        <span className="v4-row__meta">{LIFECYCLE_LABELS[item.state] || item.state}</span>
                      </div>
                      <span className="v4-row__spacer" />
                      <span className="v4-row__meta">{RISK_LABELS[item.risk] || item.risk}</span>
                    </li>
                  ))}
                </ul>
              )
            }}
          </Envelope>
        </Card>

        <Card title="Риски">
          <Envelope value={risks}>
            {data => {
              const items = (data && data.items) || []
              if (!items.length) return <Empty>Активных рисков нет.</Empty>
              return (
                <ul className="v4-list">
                  {items.map(risk => (
                    <li key={risk.code} className="v4-row" data-severity={risk.severity}>
                      <div className="v4-row__stack">
                        <span className="v4-row__title">{risk.message}</span>
                        <span className="v4-row__meta">
                          <code>{risk.code}</code>
                        </span>
                      </div>
                    </li>
                  ))}
                </ul>
              )
            }}
          </Envelope>
        </Card>
      </div>
    </div>
  )
}
