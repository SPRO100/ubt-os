/**
 * Orchestrator First — the primary Dashboard V4 composition.
 *
 * It puts the active project context, the current recommendation, everything
 * waiting for approval, risk alerts, KPI, supporting evidence and the
 * decision audit on one screen, so a decision and the reason for it are never
 * separated by navigation.
 */
import { ActionLifecycle, DataState } from './contracts'
import { Envelope } from './states'

const RISK_LABELS = { high: 'Высокий риск', standard: 'Обычный риск' }

const LIFECYCLE_LABELS = {
  [ActionLifecycle.PROPOSED]: 'Предложено',
  [ActionLifecycle.APPROVED]: 'Одобрено',
  [ActionLifecycle.REJECTED]: 'Отклонено',
  [ActionLifecycle.REVISION_REQUESTED]: 'На доработке',
  [ActionLifecycle.RETRYABLE]: 'Повтор возможен',
  [ActionLifecycle.DLQ]: 'В очереди разбора',
  [ActionLifecycle.DUPLICATE]: 'Дубликат',
  [ActionLifecycle.UNAVAILABLE]: 'Недоступно',
  [ActionLifecycle.READY]: 'Готово',
}

function ActiveContext({ context }) {
  if (!context) return null
  return (
    <dl className="v4-context" aria-label="Активный контекст">
      <div>
        <dt>Workspace</dt>
        <dd>{context.workspace_id}</dd>
      </div>
      <div>
        <dt>Проект</dt>
        <dd>{context.project_id}</dd>
      </div>
      <div>
        <dt>Подпроект</dt>
        <dd>{context.subproject_id || '—'}</dd>
      </div>
      <div>
        <dt>Версия контекста</dt>
        <dd>{context.version}</dd>
      </div>
    </dl>
  )
}

/**
 * Approvals are rendered read-only here. The dashboard shows what the server
 * proposed and its lifecycle; it never decides on the operator's behalf, and
 * an owner-only action stays labelled as such even when the current viewer
 * could not approve it.
 */
function Approvals({ approvals, onApprove }) {
  if (!approvals || approvals.length === 0) {
    return <p className="v4-empty">Ничего не ждёт решения.</p>
  }
  return (
    <ul className="v4-approvals" aria-label="Ожидают решения">
      {approvals.map(item => (
        <li key={item.action_id} className="v4-approval" data-risk={item.risk}>
          <span className="v4-approval__type">{item.action_type}</span>
          <span className="v4-approval__state" data-lifecycle={item.state}>
            {LIFECYCLE_LABELS[item.state] || item.state}
          </span>
          <span className="v4-approval__risk">{RISK_LABELS[item.risk] || item.risk}</span>
          {item.approval_required ? (
            <button
              type="button"
              className="v4-approval__action"
              onClick={() => onApprove && onApprove(item)}
              disabled={!onApprove || item.state !== ActionLifecycle.PROPOSED}
            >
              Отправить на подтверждение
            </button>
          ) : null}
        </li>
      ))}
    </ul>
  )
}

export default function OrchestratorFirst({ value, onApprove = null }) {
  return (
    <section className="v4-screen v4-screen--orchestrator" aria-labelledby="v4-orchestrator-title">
      <h2 id="v4-orchestrator-title">Orchestrator First</h2>
      <Envelope value={value}>
        {data => {
          if (!data) return null
          return (
            <div className="v4-orchestrator">
              <section aria-labelledby="v4-context-title">
                <h3 id="v4-context-title">Активный контекст</h3>
                <ActiveContext context={data.active_context} />
              </section>

              <section aria-labelledby="v4-recommendation-title">
                <h3 id="v4-recommendation-title">Рекомендация</h3>
                {data.recommendation ? (
                  <article className="v4-recommendation">
                    <p className="v4-recommendation__headline">{data.recommendation.headline}</p>
                    <p className="v4-recommendation__rationale">{data.recommendation.rationale}</p>
                    <p className="v4-recommendation__confidence">
                      Уверенность: <strong>{data.recommendation.confidence}</strong>
                    </p>
                  </article>
                ) : (
                  <p className="v4-empty">Рекомендации нет.</p>
                )}
              </section>

              <section aria-labelledby="v4-approvals-title">
                <h3 id="v4-approvals-title">Ожидают решения</h3>
                <Approvals approvals={data.approvals} onApprove={onApprove} />
              </section>

              <section aria-labelledby="v4-risk-title">
                <h3 id="v4-risk-title">Риски</h3>
                {data.risk_alerts && data.risk_alerts.length > 0 ? (
                  <ul className="v4-risks">
                    {data.risk_alerts.map(alert => (
                      <li key={alert.code} data-severity={alert.severity}>
                        <code>{alert.code}</code> — {alert.message}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="v4-empty">Активных рисков нет.</p>
                )}
              </section>

              <section aria-labelledby="v4-kpi-title">
                <h3 id="v4-kpi-title">KPI</h3>
                <ul className="v4-kpi">
                  {(data.kpi || []).map(item => (
                    <li key={item.label}>
                      <span className="v4-kpi__label">{item.label}</span>
                      <span className="v4-kpi__value">{item.value ?? '—'}</span>
                    </li>
                  ))}
                </ul>
              </section>

              <section aria-labelledby="v4-evidence-title">
                <h3 id="v4-evidence-title">Доказательства</h3>
                <ul className="v4-evidence">
                  {(data.evidence || []).map(item => (
                    <li key={item.reference}>
                      {item.label}: <code>{item.reference}</code>
                    </li>
                  ))}
                </ul>
              </section>

              <section aria-labelledby="v4-audit-title">
                <h3 id="v4-audit-title">Аудит решений</h3>
                <ol className="v4-audit">
                  {(data.decision_audit || []).map(entry => (
                    <li key={`${entry.occurred_at}:${entry.event}`}>
                      <time dateTime={entry.occurred_at}>{entry.occurred_at}</time> — {entry.actor} — {entry.event}
                    </li>
                  ))}
                </ol>
              </section>
            </div>
          )
        }}
      </Envelope>
    </section>
  )
}

export { DataState }
