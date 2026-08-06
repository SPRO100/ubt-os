/**
 * System health — dependencies, integration maturity and capabilities.
 *
 * Two honesty rules from the core are visible here because hiding either
 * would mislead exactly when it matters:
 *
 * - a dependency that reported nothing is `unknown`, not healthy. A component
 *   cannot claim to be serving on the strength of silence.
 * - having an adapter in the code does not make an integration `stable`.
 *   Maturity is declared with evidence, and an undeclared integration shows
 *   as experimental rather than fine.
 */
import { Envelope } from '../states'
import { MATURITY_LABELS, deriveMaturityView } from '../capability'
import { DataState } from '../contracts'
import { Card, Empty } from '../ui'

const DEPENDENCY_LABELS = Object.freeze({
  healthy: 'Здорова',
  degraded: 'Деградировала',
  unavailable: 'Недоступна',
  unknown: 'Не отчиталась',
})

const MATURITY_TEXT = Object.freeze({
  experimental: 'Экспериментальная',
  canary: 'Канарейка',
  stable: 'Стабильная',
  degraded: 'Деградировала',
  disabled: 'Выключена',
})

export default function SystemHealth({ dependencies = null, integrations = null, capabilities = null }) {
  const capabilityView = deriveMaturityView(capabilities)

  return (
    <div className="v4-grid">
      <Card title="Зависимости" hint="Молчание — не то же самое, что «в порядке»">
        <Envelope value={dependencies}>
          {data => {
            const items = (data && data.items) || []
            if (!items.length) return <Empty>Нет данных о зависимостях.</Empty>
            return (
              <ul className="v4-list">
                {items.map(item => (
                  <li key={item.name} className="v4-row" data-severity={item.state === 'healthy' ? 'low' : 'medium'}>
                    <span className="v4-row__title">{item.name}</span>
                    <span className="v4-row__spacer" />
                    <span className="v4-row__meta">{DEPENDENCY_LABELS[item.state] || item.state}</span>
                  </li>
                ))}
              </ul>
            )
          }}
        </Envelope>
      </Card>

      <Card title="Интеграции" hint="Наличие кода не делает интеграцию стабильной">
        <Envelope value={integrations}>
          {data => {
            const items = (data && data.items) || []
            if (!items.length) return <Empty>Интеграции не объявлены.</Empty>
            return (
              <ul className="v4-list">
                {items.map(item => (
                  <li key={item.integration} className="v4-row" data-maturity={item.maturity}>
                    <span className="v4-row__title">{item.integration}</span>
                    <span className="v4-row__spacer" />
                    <span className="v4-row__meta">{MATURITY_TEXT[item.maturity] || item.maturity}</span>
                    {item.reason ? (
                      <span className="v4-row__meta">
                        <code>{item.reason}</code>
                      </span>
                    ) : null}
                  </li>
                ))}
              </ul>
            )
          }}
        </Envelope>
      </Card>

      <Card title="Возможности системы" wide hint="Все зарегистрированные, даже те, о которых сервер промолчал">
        <div className="v4-capabilities" data-state={capabilityView.state}>
          {capabilityView.state === DataState.LOADING ? (
            <p role="status" aria-live="polite">
              Загружаем…
            </p>
          ) : (
            <ul className="v4-list">
              {capabilityView.rows.map(row => (
                <li
                  key={row.capability}
                  className="v4-row"
                  data-capability={row.capability}
                  data-maturity={row.maturity}
                >
                  <span className="v4-row__title v4-capability__name">{row.capability}</span>
                  <span className="v4-row__spacer" />
                  <span className="v4-capability__maturity">{MATURITY_LABELS[row.maturity]}</span>
                  {row.reason ? (
                    <span className="v4-row__meta v4-capability__reason">
                      <code>{row.reason}</code>
                    </span>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
          {capabilityView.uncertainty.length ? (
            <p className="v4-state__uncertainty">
              <code>{capabilityView.uncertainty[0]}</code>
            </p>
          ) : null}
        </div>
      </Card>
    </div>
  )
}
