/**
 * Project Brain — what the system knows, where it got it, and what it lacks.
 *
 * Knowledge without provenance is rumour, so every entry shows its source and
 * freshness. The gaps panel is deliberately as prominent as the knowledge
 * itself: what the system does not know shapes a decision as much as what it
 * does, and a brain that only displays its findings quietly implies it has no
 * blind spots.
 *
 * Conflicts are shown unresolved. Picking a winner silently would turn a
 * disagreement between sources into a fact.
 */
import { useState } from 'react'
import { Envelope } from '../states'
import { Card, Empty, severityLabel } from '../ui'

/**
 * `KnowledgeStatus` from the Project Brain API (`candidate`/`active`/
 * `verified`/`rejected`) -- not the richer vocabulary an earlier revision of
 * this screen assumed. That vocabulary belonged to `project_brain_core.py`,
 * a second, less mature engine for the same data this screen never actually
 * reads; wiring this screen to the real, separately-gated `ProjectBrainStore`
 * meant matching its real states instead.
 */
const STATE_LABELS = Object.freeze({
  candidate: 'Ожидает проверки',
  active: 'Действует',
  verified: 'Принято',
  rejected: 'Отклонено',
})

function KnowledgeSearch({ onSearchKnowledge }) {
  const [query, setQuery] = useState('')
  if (!onSearchKnowledge) return null
  return (
    <form
      className="v4-thread__composer"
      onSubmit={event => {
        event.preventDefault()
        if (query.trim().length >= 2) onSearchKnowledge(query.trim())
      }}
    >
      <input
        className="v4-thread__input"
        type="search"
        value={query}
        onChange={event => setQuery(event.target.value)}
        placeholder="Искать в знаниях проекта…"
        aria-label="Поиск по знаниям проекта"
        minLength={2}
      />
      <button type="submit" className="v4-thread__send" disabled={query.trim().length < 2}>
        Искать
      </button>
    </form>
  )
}

export default function ProjectBrain({ knowledge = null, gaps = null, conflicts = null, runs = null, onSearchKnowledge = null }) {
  return (
    <div className="v4-grid">
      <Card title="Пробелы в знаниях" hint="То, чего система не знает">
        <Envelope value={gaps}>
          {data => {
            const items = (data && data.items) || []
            if (!items.length) return <Empty>Пробелов не зафиксировано.</Empty>
            return (
              <ul className="v4-list">
                {items.map(gap => (
                  <li key={gap.id} className="v4-row" data-severity={gap.severity}>
                    <div style={{ display: 'grid', gap: '0.15rem' }}>
                      <span className="v4-row__title">{gap.question}</span>
                      <span className="v4-row__meta">{severityLabel(gap.severity)}</span>
                      {gap.blocks ? <span className="v4-row__meta">Блокирует: {gap.blocks}</span> : null}
                    </div>
                  </li>
                ))}
              </ul>
            )
          }}
        </Envelope>
      </Card>

      <Card title="Конфликты источников" hint="Не разрешаются автоматически">
        <Envelope value={conflicts}>
          {data => {
            const items = (data && data.items) || []
            if (!items.length) return <Empty>Конфликтов нет.</Empty>
            return (
              <ul className="v4-list">
                {items.map(conflict => (
                  <li key={conflict.id} className="v4-row" data-severity="medium">
                    <div style={{ display: 'grid', gap: '0.15rem' }}>
                      <span className="v4-row__title">{conflict.subject}</span>
                      <span className="v4-row__meta">{conflict.left}</span>
                      <span className="v4-row__meta">{conflict.right}</span>
                    </div>
                  </li>
                ))}
              </ul>
            )
          }}
        </Envelope>
      </Card>

      <Card title="Знания проекта" wide hint="Поиск по подтверждённым знаниям; источник и свежесть указаны для каждой записи">
        <KnowledgeSearch onSearchKnowledge={onSearchKnowledge} />
        <Envelope value={knowledge}>
          {data => {
            const items = (data && data.items) || []
            if (!items.length) return <Empty>{onSearchKnowledge ? 'Ничего не найдено.' : 'Записей нет.'}</Empty>
            return (
              <div className="v4-table-wrap">
                <table className="v4-table">
                  <thead>
                    <tr>
                      <th scope="col">Утверждение</th>
                      <th scope="col">Состояние</th>
                      <th scope="col">Уверенность</th>
                      <th scope="col">Источник</th>
                      <th scope="col">Обновлено</th>
                    </tr>
                  </thead>
                  <tbody>
                    {items.map(item => (
                      <tr key={item.id}>
                        <td style={{ whiteSpace: 'normal' }}>{item.title}</td>
                        <td>
                          {STATE_LABELS[item.status] || item.status}
                          {item.conflict_status ? ` · ${item.conflict_status}` : ''}
                        </td>
                        <td>{item.confidence ?? '—'}</td>
                        <td>{item.source_title || item.source_reference || '—'}</td>
                        <td>{item.captured_at || '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )
          }}
        </Envelope>
      </Card>

      <Card title="Ночные прогоны" wide>
        <Envelope value={runs}>
          {data => {
            const items = (data && data.items) || []
            if (!items.length) return <Empty>Прогонов не было.</Empty>
            return (
              <ul className="v4-list">
                {items.map(run => (
                  <li key={run.run_id} className="v4-row">
                    <span className="v4-row__title">{run.started_at}</span>
                    <span className="v4-row__meta">{run.state}</span>
                    <span className="v4-row__spacer" />
                    <span className="v4-row__meta">
                      документов: {run.documents ?? 0} · принято: {run.accepted ?? 0}
                    </span>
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
