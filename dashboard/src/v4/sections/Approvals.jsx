/**
 * Decisions and alerts.
 *
 * Three answers are offered on every pending proposal, matching the core:
 * approve, revise, reject. "Revise" is not a softer rejection — it returns
 * the proposal to its author with a note, and the core keeps the two states
 * apart because the next step differs.
 *
 * The decision audit sits on the same screen. Seeing what was decided
 * yesterday is part of deciding well today.
 */
import { useEffect, useRef, useState } from 'react'
import { Envelope } from '../states'
import { Card, Decisions, Empty, LIFECYCLE_LABELS, RISK_LABELS, severityLabel } from '../ui'

// Focus moves into the note field the instant this form appears -- opening
// it is itself the result of clicking "Изменить", so the next thing the
// operator needs (the text field) should already be focused rather than
// left for them to find.
function RevisionPrompt({ item, onSubmit, onCancel }) {
  const [note, setNote] = useState('')
  const inputRef = useRef(null)
  useEffect(() => {
    inputRef.current?.focus()
  }, [])
  return (
    <form
      className="v4-thread__composer"
      onSubmit={event => {
        event.preventDefault()
        if (note.trim()) onSubmit(item, note.trim())
      }}
    >
      <input
        ref={inputRef}
        className="v4-thread__input"
        type="text"
        value={note}
        onChange={event => setNote(event.target.value)}
        placeholder="Что именно изменить?"
        aria-label="Что изменить в предложении"
      />
      {/* the core refuses a revision without a note, so the button does too */}
      <button type="submit" className="v4-thread__send" disabled={!note.trim()}>
        Вернуть
      </button>
      <button type="button" className="v4-decision" onClick={onCancel}>
        Отмена
      </button>
    </form>
  )
}

export default function Approvals({
  pending = null,
  alerts = null,
  audit = null,
  permissions = null,
  decision = null,
  onApprove = null,
  onRevise = null,
  onReject = null,
}) {
  const [revising, setRevising] = useState(null)
  // Unlike Today.jsx's recommendation card (where the decision buttons stay
  // mounted the whole time), this row swaps `Decisions` for `RevisionPrompt`
  // in the same slot -- the original "Изменить" button is unmounted while
  // revising and a fresh one remounts on cancel/submit, so a stored DOM-node
  // ref would go stale. Instead, each row registers its container by
  // action_id, and once `revising` clears, focus is restored to whichever
  // row's "Изменить" button asked for it -- the row it belongs to, not
  // wherever the browser happens to fall back to once the form is gone.
  const rowRefs = useRef(new Map())
  const pendingFocusActionId = useRef(null)

  useEffect(() => {
    if (revising !== null) return
    const actionId = pendingFocusActionId.current
    if (!actionId) return
    pendingFocusActionId.current = null
    rowRefs.current.get(actionId)?.querySelector('.v4-decision--revise')?.focus()
  }, [revising])

  function closeRevisionPrompt(actionId) {
    pendingFocusActionId.current = actionId
    setRevising(null)
  }

  return (
    <div className="v4-grid">
      <Card title="Ожидают решения" wide>
        <Envelope value={pending}>
          {data => {
            const items = (data && data.items) || []
            if (!items.length) return <Empty>Ничего не ждёт решения.</Empty>
            return (
              <ul className="v4-list">
                {items.map(item => (
                  <li
                    key={item.action_id}
                    className="v4-row"
                    data-risk={item.risk}
                    ref={node => {
                      if (node) rowRefs.current.set(item.action_id, node)
                      else rowRefs.current.delete(item.action_id)
                    }}
                  >
                    <div style={{ display: 'grid', gap: '0.2rem', minWidth: '14rem' }}>
                      <span className="v4-row__title">{item.title || item.action_type}</span>
                      <span className="v4-row__meta">
                        {LIFECYCLE_LABELS[item.state] || item.state} · {RISK_LABELS[item.risk] || item.risk}
                      </span>
                      {item.revision_note ? (
                        <span className="v4-row__meta">Просили изменить: {item.revision_note}</span>
                      ) : null}
                      {/* A refused decision must say so on the row it was
                          made on. Without this the click looks like it
                          simply did nothing. */}
                      {decision && decision.actionId === item.action_id && decision.state === 'failed' ? (
                        <span className="v4-row__meta" role="alert" data-decision="failed">
                          Решение не применено: {decision.reason}
                        </span>
                      ) : null}
                    </div>
                    <span className="v4-row__spacer" />
                    {revising === item.action_id ? (
                      <RevisionPrompt
                        item={item}
                        onSubmit={(target, note) => {
                          closeRevisionPrompt(target.action_id)
                          if (onRevise) onRevise(target, note)
                        }}
                        onCancel={() => closeRevisionPrompt(item.action_id)}
                      />
                    ) : (
                      <Decisions
                        item={item}
                        permissions={permissions}
                        onApprove={onApprove}
                        onRevise={onRevise ? target => setRevising(target.action_id) : null}
                        onReject={onReject}
                        busy={Boolean(decision) && decision.state === 'sending' && decision.actionId === item.action_id}
                      />
                    )}
                  </li>
                ))}
              </ul>
            )
          }}
        </Envelope>
      </Card>

      <Card title="Алерты" hint="Причина указана всегда">
        <Envelope value={alerts}>
          {data => {
            const items = (data && data.items) || []
            if (!items.length) return <Empty>Алертов нет.</Empty>
            return (
              <ul className="v4-list">
                {items.map(alert => (
                  <li key={`${alert.kind}:${alert.reason}`} className="v4-row" data-severity={alert.severity}>
                    <div style={{ display: 'grid', gap: '0.15rem' }}>
                      <span className="v4-row__title">{alert.reason}</span>
                      <span className="v4-row__meta">
                        {severityLabel(alert.severity)} · <code>{alert.kind}</code>
                        {alert.occurrence > 1 ? ` · повторов: ${alert.occurrence}` : ''}
                      </span>
                    </div>
                    <span className="v4-row__spacer" />
                    <span className="v4-row__meta">{alert.delivery}</span>
                  </li>
                ))}
              </ul>
            )
          }}
        </Envelope>
      </Card>

      <Card title="Аудит решений">
        <Envelope value={audit}>
          {data => {
            const items = (data && data.items) || []
            if (!items.length) return <Empty>Записей нет.</Empty>
            return (
              <ol className="v4-list">
                {items.map(entry => (
                  <li key={`${entry.occurred_at}:${entry.event}`} className="v4-row">
                    <div style={{ display: 'grid', gap: '0.15rem' }}>
                      <span className="v4-row__title">{entry.event}</span>
                      <span className="v4-row__meta">
                        <time dateTime={entry.occurred_at}>{entry.occurred_at}</time> · {entry.actor}
                      </span>
                    </div>
                  </li>
                ))}
              </ol>
            )
          }}
        </Envelope>
      </Card>
    </div>
  )
}
