/**
 * Reports — daily operational, weekly strategic, on demand.
 *
 * Concise by default with an explanation on request, matching the reporting
 * core. The short form is the one people actually read, so a stale, partial
 * or no-data state is stated there rather than hidden in the detail nobody
 * opens.
 */
import { useState } from 'react'
import { Envelope } from '../states'
import { Card, Empty } from '../ui'

const PERIOD_LABELS = Object.freeze({
  daily: 'Ежедневный',
  weekly: 'Недельный',
  on_demand: 'По запросу',
})

const FRAMING_LABELS = Object.freeze({
  operational: 'операционный',
  strategic: 'стратегический',
  ad_hoc: 'разовый',
})

function Report({ report, expanded, onToggle }) {
  return (
    <li className="v4-row" style={{ alignItems: 'flex-start' }}>
      <div style={{ display: 'grid', gap: '0.35rem', flex: 1 }}>
        <span className="v4-row__title">{report.headline}</span>
        <span className="v4-row__meta">
          {PERIOD_LABELS[report.period] || report.period} · {FRAMING_LABELS[report.framing] || report.framing}
        </span>
        <ul className="v4-list" style={{ gap: '0.2rem' }}>
          {(expanded ? report.explained_lines || report.lines : report.lines || []).map(line => (
            <li key={line} className="v4-row__meta">
              {line}
            </li>
          ))}
        </ul>
        {(report.uncertainty || []).length ? (
          <ul className="v4-state__uncertainty">
            {report.uncertainty.map(item => (
              <li key={item}>
                <code>{item}</code>
              </li>
            ))}
          </ul>
        ) : null}
      </div>
      <button type="button" className="v4-decision" onClick={() => onToggle(report.report_id)}>
        {expanded ? 'Свернуть' : 'Объяснить'}
      </button>
    </li>
  )
}

export default function Reports({ reports = null, onRequest = null, decision = null }) {
  const [expanded, setExpanded] = useState(() => new Set())

  const toggle = id =>
    setExpanded(previous => {
      const next = new Set(previous)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })

  const requestFailed = decision && decision.actionId === 'report-request' && decision.state === 'failed'

  return (
    <div className="v4-grid">
      <Card
        title="Отчёты"
        wide
        hint="Кратко по умолчанию, подробно — по запросу"
        headerRight={
          onRequest ? (
            <button type="button" className="v4-decision" onClick={() => onRequest('on_demand')}>
              Собрать сейчас
            </button>
          ) : null
        }
      >
        {/* A refused request must say so on the same card it was made
            from — otherwise the click looks like it simply did nothing. */}
        {requestFailed ? (
          <p className="v4-row__meta" role="alert" data-decision="failed">
            Отчёт не собран: {decision.reason}
          </p>
        ) : null}
        <Envelope value={reports}>
          {data => {
            const items = (data && data.items) || []
            if (!items.length) return <Empty>Отчётов пока нет.</Empty>
            return (
              <ul className="v4-list">
                {items.map(report => (
                  <Report
                    key={report.report_id}
                    report={report}
                    expanded={expanded.has(report.report_id)}
                    onToggle={toggle}
                  />
                ))}
              </ul>
            )
          }}
        </Envelope>
      </Card>
    </div>
  )
}
