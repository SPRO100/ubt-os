/**
 * Personal Cabinet — the operator's own overview, status and recent activity.
 *
 * It is deliberately compact: identity, role, status, what happened recently
 * and a few shortcuts. It holds no business state of its own and stores
 * nothing in the browser, so signing out leaves nothing behind.
 */
import { Envelope } from './states'
import { MATURITY_LABELS, deriveMaturityView } from './capability'
import { DataState } from './contracts'

function CapabilityList({ capabilityValue }) {
  const view = deriveMaturityView(capabilityValue)
  return (
    <div className="v4-capabilities" data-state={view.state}>
      <h3 id="v4-capability-title">Возможности системы</h3>
      {view.state === DataState.LOADING ? (
        <p role="status" aria-live="polite">
          Загружаем…
        </p>
      ) : (
        <ul aria-labelledby="v4-capability-title">
          {view.rows.map(row => (
            <li key={row.capability} data-capability={row.capability} data-maturity={row.maturity}>
              <span className="v4-capability__name">{row.capability}</span>
              <span className="v4-capability__maturity">{MATURITY_LABELS[row.maturity]}</span>
              {row.reason ? (
                <span className="v4-capability__reason">
                  <code>{row.reason}</code>
                </span>
              ) : null}
            </li>
          ))}
        </ul>
      )}
      {view.uncertainty.length > 0 ? (
        <p className="v4-capabilities__uncertainty">
          <code>{view.uncertainty[0]}</code>
        </p>
      ) : null}
    </div>
  )
}

export default function PersonalCabinet({ value, capabilityValue = null }) {
  return (
    <section className="v4-screen v4-screen--cabinet" aria-labelledby="v4-cabinet-title">
      <h2 id="v4-cabinet-title">Personal Cabinet</h2>
      <Envelope value={value}>
        {data => {
          if (!data) return null
          return (
            <div className="v4-cabinet">
              <dl className="v4-cabinet__identity">
                <div>
                  <dt>Пользователь</dt>
                  <dd>{data.display_name}</dd>
                </div>
                <div>
                  <dt>Роль</dt>
                  <dd>{data.role}</dd>
                </div>
                <div>
                  <dt>Статус</dt>
                  <dd data-status={data.status}>{data.status}</dd>
                </div>
              </dl>

              <section aria-labelledby="v4-activity-title">
                <h3 id="v4-activity-title">Активность</h3>
                {data.activity && data.activity.length > 0 ? (
                  <ol className="v4-cabinet__activity">
                    {data.activity.map(entry => (
                      <li key={entry.occurred_at}>
                        <time dateTime={entry.occurred_at}>{entry.occurred_at}</time> — {entry.summary}
                      </li>
                    ))}
                  </ol>
                ) : (
                  <p className="v4-empty">Активности нет.</p>
                )}
              </section>

              <nav aria-label="Быстрые переходы">
                <ul className="v4-cabinet__shortcuts">
                  {(data.shortcuts || []).map(item => (
                    <li key={item.id}>
                      <a href={`#/${item.id}`}>{item.label}</a>
                    </li>
                  ))}
                </ul>
              </nav>
            </div>
          )
        }}
      </Envelope>
      <CapabilityList capabilityValue={capabilityValue} />
    </section>
  )
}
