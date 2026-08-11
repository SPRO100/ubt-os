/**
 * Today / Orchestrator — the landing surface.
 *
 * Redesigned against the owner's UBT OS Orchestrator Dashboard reference:
 * a central orchestrator brief (thread + recommendation, with its reasoning,
 * evidence, expected effect, cost, risk and the three decisions beside it),
 * a right column for what is waiting on the owner (decisions, risk alerts),
 * and a bottom row of key KPIs, recent evidence and the decision audit.
 *
 * Every panel is wrapped in `Envelope`, so a domain with no canonical
 * endpoint yet (most of these, today) reports `unavailable` honestly rather
 * than rendering an empty card that could be mistaken for "nothing to
 * report". Nothing on this screen is a number this component invented.
 */
import { useEffect, useRef, useState } from 'react'
import { Envelope } from '../states'
import {
  Card,
  CardIcon,
  Decisions,
  Empty,
  LIFECYCLE_LABELS,
  MoneyRow,
  RISK_LABELS,
  Recommendation,
  severityLabel,
  SeverityIcon,
  Stat,
} from '../ui'

/**
 * Shared with the KPI and evidence cards below -- both blocks carry the same
 * `freshness`/`completeness` vocabulary from `today_contracts.py`
 * (`TodayKpiContract`/`TodayEvidenceContract`), so one honest label set
 * covers both rather than two copies drifting apart.
 */
const FRESHNESS_LABELS = Object.freeze({ fresh: 'свежие', stale: 'устарели', unknown: 'неизвестно' })
const COMPLETENESS_LABELS = Object.freeze({ complete: 'полные', partial: 'неполные', unavailable: 'недоступны' })
const EVIDENCE_STATUS_LABELS = Object.freeze({
  verified: 'подтверждено',
  unverified: 'не подтверждено',
  conflicted: 'конфликт',
  unavailable: 'недоступно',
})

/**
 * "Онлайn" is a live-health claim, not "a thread object exists" -- no
 * canonical field reports the orchestrator's own live health today, so
 * this must not guess one from the thread envelope's state (a `ready`
 * thread only means the thread read succeeded, not that anything is
 * confirmed live). Neutral and unconfirmed until a real field exists.
 */
function OrchestratorHeader() {
  return (
    <header className="v4-brief__header">
      <span className="v4-orchestrator-avatar" aria-hidden="true" />
      <div>
        <p className="v4-brief__title">
          Оркестратор
          <span className="v4-status-badge">
            <span aria-hidden="true">●</span> Статус не подтверждён
          </span>
        </p>
        {/* Not "все данные проверены" -- that claimed every card was
            verified regardless of its actual state (test-only, partial,
            unavailable, uncertain). Each card already says its own state;
            this line must not contradict it. */}
        <p className="v4-brief__subtitle">
          Ваш ИИ-партнёр по росту. Статус и полнота данных указаны в карточках. Решения — за вами.
        </p>
      </div>
    </header>
  )
}

function ThreadLog({ messages, onSend }) {
  const [draft, setDraft] = useState('')
  return (
    <div className="v4-thread">
      {messages.length ? (
        <ul className="v4-thread__log">
          {messages.map(message => (
            <li
              key={message.sequence}
              className="v4-message"
              data-author={message.author === 'orchestrator' ? 'orchestrator' : 'user'}
            >
              <p>{message.text}</p>
              <p className="v4-message__meta">
                {message.author === 'orchestrator' ? 'Оркестратор' : 'Вы'}
                {message.occurred_at ? ` · ${message.occurred_at}` : ''}
              </p>
            </li>
          ))}
        </ul>
      ) : (
        <Empty>Диалог пуст.</Empty>
      )}
      <form
        className="v4-thread__composer"
        onSubmit={event => {
          event.preventDefault()
          if (onSend && draft.trim()) {
            onSend(draft.trim())
            setDraft('')
          }
        }}
      >
        <input
          className="v4-thread__input"
          type="text"
          value={draft}
          onChange={event => setDraft(event.target.value)}
          placeholder="Спросить оркестратора…"
          aria-label="Сообщение оркестратору"
          disabled={!onSend}
        />
        <button type="submit" className="v4-thread__send" disabled={!onSend || !draft.trim()}>
          Отправить
        </button>
      </form>
    </div>
  )
}

/**
 * Collects the one thing every revise decision needs that approve/reject do
 * not: an operator-authored note. Reuses the thread composer's own markup
 * and classes (same as Approvals.jsx's own RevisionPrompt) -- no new CSS.
 * Submitting always sends `revision_requested` through the decision-only
 * contract; nothing here builds a replacement proposal or invents payload
 * beyond the text the operator actually typed.
 *
 * Focus moves into the note field the moment this form appears -- opening it
 * is itself the result of a keyboard/AT action ("Изменить"), so the very
 * next thing the operator needs (the text field) should already have focus
 * rather than leaving them to hunt for it. `aria-busy` mirrors the same
 * `sending` state the disabled submit/cancel buttons already reflect, so a
 * screen reader announces the in-flight submit too, not only a sighted user
 * seeing the greyed-out buttons.
 */
function RecommendationRevisePrompt({ onSubmit, onCancel, sending }) {
  const [note, setNote] = useState('')
  const inputRef = useRef(null)
  useEffect(() => {
    inputRef.current?.focus()
  }, [])
  return (
    <form
      className="v4-thread__composer"
      aria-busy={sending ? 'true' : 'false'}
      onSubmit={event => {
        event.preventDefault()
        if (note.trim()) onSubmit(note.trim())
      }}
    >
      <input
        ref={inputRef}
        className="v4-thread__input"
        type="text"
        value={note}
        onChange={event => setNote(event.target.value)}
        placeholder="Что изменить в рекомендации?"
        aria-label="Что изменить в рекомендации"
        disabled={sending}
      />
      <button type="submit" className="v4-thread__send" disabled={sending || !note.trim()}>
        Вернуть на доработку
      </button>
      <button type="button" className="v4-decision" onClick={onCancel} disabled={sending}>
        Отмена
      </button>
    </form>
  )
}

export default function Today({
  thread = null,
  recommendation = null,
  recommendationAction = null,
  recommendationDecision = null,
  attention = null,
  alerts = null,
  kpi = null,
  evidence = null,
  audit = null,
  permissions = null,
  decision = null,
  onSend = null,
  onApprove = null,
  onRevise = null,
  onReject = null,
  onApproveRecommendation = null,
  onReviseRecommendation = null,
  onRejectRecommendation = null,
}) {
  // Which action_id currently has its revise note prompt open -- at most
  // one at a time, since only one recommendation is ever shown.
  const [revisingActionId, setRevisingActionId] = useState(null)
  // Whichever element had focus when "Изменить" opened the note prompt --
  // restored on cancel/submit so focus never silently falls back to <body>
  // once the prompt (and the button that opened it, still the same DOM node)
  // is gone from under the operator.
  const reviseTriggerRef = useRef(null)
  const recommendationBusy =
    Boolean(recommendationAction) &&
    Boolean(recommendationDecision) &&
    recommendationDecision.state === 'sending' &&
    recommendationDecision.actionId === recommendationAction.action_id
  const recommendationOutcome =
    Boolean(recommendationAction) &&
    Boolean(recommendationDecision) &&
    recommendationDecision.actionId === recommendationAction.action_id
      ? recommendationDecision
      : null
  const recommendationFailed = recommendationOutcome && recommendationOutcome.state === 'failed'
  const recommendationStale = recommendationOutcome && recommendationOutcome.state === 'stale'
  const recommendationSucceeded = recommendationOutcome && recommendationOutcome.state === 'succeeded'

  function closeRevisePrompt() {
    setRevisingActionId(null)
    reviseTriggerRef.current?.focus()
  }

  return (
    <div className="v4-today">
      <div className="v4-today__brief">
        {/* Not the shared Card: its header is a plain <h2> title bar, and the
            brief's header is a distinct hero (avatar, status, subtitle) that
            must not nest a <header> element inside an <h2>. */}
        <section className="v4-card v4-card--wide v4-brief">
          <OrchestratorHeader />

          <Envelope value={thread}>{data => <ThreadLog messages={(data && data.messages) || []} onSend={onSend} />}</Envelope>

          <Envelope value={recommendation}>
            {data =>
              data ? (
                <>
                  <Recommendation
                    // `action` is Today-exclusive (V4Root's `recommendationAction`,
                    // never part of the shared `recommendation` envelope Strategy
                    // Lab also reads) -- merged in only here, so Strategy Lab's own
                    // copy of this same recommendation never grows decision buttons
                    // wired to the wrong mutation contract.
                    recommendation={{ ...data, action: recommendationAction }}
                    permissions={permissions}
                    busy={recommendationBusy}
                    onApprove={onApproveRecommendation}
                    onRevise={item => {
                      // `Decisions`' own onClick only passes `item`, not the
                      // native event -- but a button's click handler only
                      // ever runs after the browser has already focused it,
                      // so `document.activeElement` at this exact point in
                      // the call stack is reliably the "Изменить" button
                      // itself, with no event-threading needed to get there.
                      reviseTriggerRef.current = document.activeElement
                      setRevisingActionId(item.action_id)
                    }}
                    onReject={onRejectRecommendation}
                  />
                  {recommendationAction && revisingActionId === recommendationAction.action_id ? (
                    <RecommendationRevisePrompt
                      sending={recommendationBusy}
                      onSubmit={note => {
                        closeRevisePrompt()
                        if (onReviseRecommendation) onReviseRecommendation(recommendationAction, note)
                      }}
                      onCancel={closeRevisePrompt}
                    />
                  ) : null}
                  {/* Three distinct, non-overlapping live outcomes -- never a
                      success shown ahead of the server's own confirmation.
                      `succeeded`/`stale` are informational (`role="status"`,
                      polite); a real failure keeps the existing assertive
                      `role="alert"`. */}
                  {recommendationSucceeded ? (
                    <p className="v4-row__meta" role="status" aria-live="polite" data-decision="succeeded">
                      Решение принято
                      {recommendationDecision.status
                        ? `: ${LIFECYCLE_LABELS[recommendationDecision.status] || recommendationDecision.status}`
                        : ''}
                      .
                    </p>
                  ) : null}
                  {recommendationStale ? (
                    <p className="v4-row__meta" role="status" aria-live="polite" data-decision="stale">
                      Статус рекомендации изменился с момента загрузки — обновляем данные.{' '}
                      <code>{recommendationDecision.reason}</code>
                    </p>
                  ) : null}
                  {recommendationFailed ? (
                    <p className="v4-row__meta" role="alert" data-decision="failed">
                      Решение не применено: {recommendationDecision.reason}
                    </p>
                  ) : null}
                </>
              ) : (
                <Empty>Рекомендаций нет.</Empty>
              )
            }
          </Envelope>
        </section>
      </div>

      <div className="v4-today__side">
        <Card title="Требуют решения" icon="attention">
          <Envelope value={attention}>
            {data => {
              const items = (data && data.items) || []
              if (!items.length) return <Empty>Ничего не ждёт решения.</Empty>
              return (
                <ul className="v4-list">
                  {items.map(item => (
                    <li key={item.action_id} className="v4-row v4-row--attention" data-risk={item.risk}>
                      <SeverityIcon value={item.risk} />
                      <div style={{ display: 'grid', gap: '0.2rem', width: '100%' }}>
                        <span className="v4-row__title">{item.title || item.action_type}</span>
                        <span className="v4-row__meta">{RISK_LABELS[item.risk] || item.risk}</span>
                        <Decisions
                          item={item}
                          permissions={permissions}
                          onApprove={onApprove}
                          onRevise={onRevise}
                          onReject={onReject}
                          busy={Boolean(decision) && decision.state === 'sending' && decision.actionId === item.action_id}
                        />
                      </div>
                    </li>
                  ))}
                </ul>
              )
            }}
          </Envelope>
        </Card>

        <Card title="Риск-алерты" icon="alerts">
          <Envelope value={alerts}>
            {data => {
              const items = (data && data.items) || []
              if (!items.length) return <Empty>Активных алертов нет.</Empty>
              return (
                <ul className="v4-list">
                  {items.map(alert => (
                    <li key={`${alert.kind}:${alert.reason}`} className="v4-row v4-row--alert" data-severity={alert.severity}>
                      <SeverityIcon value={alert.severity} />
                      <div style={{ display: 'grid', gap: '0.15rem', flex: '1 1 auto', minWidth: 0 }}>
                        <span className="v4-row__title">{alert.reason}</span>
                        <span className="v4-row__meta">
                          {severityLabel(alert.severity)} · <code>{alert.kind}</code>
                          {alert.occurrence > 1 ? ` · повторов: ${alert.occurrence}` : ''}
                        </span>
                      </div>
                      {/* Same field Approvals.jsx already surfaces for this alert
                          shape -- delivery cadence, not a fabricated timestamp
                          the canonical envelope does not carry. */}
                      {alert.delivery ? <span className="v4-row__delivery">{alert.delivery}</span> : null}
                    </li>
                  ))}
                </ul>
              )
            }}
          </Envelope>
        </Card>
      </div>

      <div className="v4-today__bottom">
        <Card title="Ключевые KPI" hint="По последнему снимку экономики проекта" icon="kpi">
          <Envelope value={kpi}>
            {data => {
              if (!data) return null
              const money = data.moneyByCurrency || []
              const metrics = data.metrics || {}
              const toEntries = field => money.map(item => ({ amount: item[field], scale: item.scale, currency: item.currency }))
              return (
                <>
                  <ul className="v4-list">
                    <MoneyRow label="Выручка" entries={toEntries('revenue_minor')} />
                    <MoneyRow label="Затраты" entries={toEntries('cost_minor')} />
                    <MoneyRow label="Чистые" entries={toEntries('net_minor')} />
                  </ul>
                  <ul className="v4-stats">
                    <Stat label="Клики" value={metrics.clicks ?? '—'} />
                    <Stat label="Конверсии" value={metrics.conversions ?? '—'} />
                    <Stat label="С атрибуцией" value={metrics.attributed_conversions ?? '—'} />
                    <Stat label="Без атрибуции" value={metrics.attribution_unknown ?? '—'} />
                    <Stat
                      label="Покрытие атрибуции"
                      value={
                        typeof metrics.attribution_coverage === 'number'
                          ? `${Math.round(metrics.attribution_coverage * 100)}%`
                          : '—'
                      }
                    />
                  </ul>
                  <p className="v4-row__meta">
                    Снимок {data.capturedAt || '—'} · свежесть: {FRESHNESS_LABELS[data.freshness] || data.freshness || '—'} ·
                    полнота: {COMPLETENESS_LABELS[data.completeness] || data.completeness || '—'}
                  </p>
                </>
              )
            }}
          </Envelope>
        </Card>

        <Card title="Последние доказательства" icon="evidence">
          <Envelope value={evidence}>
            {data => {
              const items = (data && data.items) || []
              if (!items.length) return <Empty>Доказательств нет.</Empty>
              return (
                <ul className="v4-list">
                  {items.map(item => (
                    <li key={item.evidence_id} className="v4-row v4-row--evidence">
                      <CardIcon name="evidence" />
                      <div style={{ display: 'grid', gap: '0.15rem', minWidth: 0 }}>
                        <span className="v4-row__title">
                          {item.source_kind}
                          {item.provenance && item.provenance.source_reference ? `: ${item.provenance.source_reference}` : ''}
                        </span>
                        <span className="v4-row__meta">
                          {item.source_field} · статус: {EVIDENCE_STATUS_LABELS[item.status] || item.status} ·{' '}
                          свежесть: {FRESHNESS_LABELS[item.freshness] || item.freshness} · полнота:{' '}
                          {COMPLETENESS_LABELS[item.completeness] || item.completeness}
                          {item.captured_at ? ` · зафиксировано ${item.captured_at}` : ''}
                        </span>
                        {item.reason ? (
                          <span className="v4-row__meta">
                            Причина: <code>{item.reason}</code>
                          </span>
                        ) : null}
                      </div>
                    </li>
                  ))}
                </ul>
              )
            }}
          </Envelope>
        </Card>

        <Card title="Аудит решений" icon="audit">
          <Envelope value={audit}>
            {data => {
              const items = (data && data.items) || []
              if (!items.length) return <Empty>Записей нет.</Empty>
              return (
                <ol className="v4-list v4-list--timeline">
                  {items.map(entry => (
                    <li key={`${entry.occurred_at}:${entry.event}`} className="v4-row v4-row--audit">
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
    </div>
  )
}
