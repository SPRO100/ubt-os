/**
 * Strategy Lab and Project Thread — the conversation with the orchestrator.
 *
 * The canonical core draws a hard line between the two, and so does this
 * screen: a Strategy Lab conversation creates no permission and can only turn
 * an idea into a draft proposal, while a Project Thread is bound to one
 * project. The banner states which one you are in, because the difference
 * decides what your words can cause.
 *
 * A recommendation is shown with its reasoning, expected effect, cost and
 * risk side by side — a decision and the grounds for it should not be
 * separated by navigation.
 */
import { useState } from 'react'
import { Envelope } from '../states'
import { Card, ConfidenceGauge, Decisions, Empty } from '../ui'

function Recommendation({ recommendation, onApprove, onRevise, onReject }) {
  if (!recommendation) return null
  return (
    <article className="v4-recommendation">
      <div className="v4-recommendation__header">
        <p className="v4-recommendation__headline">{recommendation.headline}</p>
        {recommendation.confidence !== undefined && recommendation.confidence !== null ? (
          <ConfidenceGauge value={recommendation.confidence} />
        ) : (
          <span className="v4-row__meta">Уверенность неизвестна</span>
        )}
      </div>
      <div className="v4-recommendation__facets">
        <div className="v4-facet">
          <p className="v4-facet__label">Почему</p>
          <ul>
            {(recommendation.why || []).map(item => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>
        <div className="v4-facet">
          <p className="v4-facet__label">Ожидаемый эффект</p>
          <ul>
            {(recommendation.expected_effect || []).map(item => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>
        <div className="v4-facet">
          <p className="v4-facet__label">Стоимость</p>
          <ul>
            <li>{recommendation.estimated_cost || 'не оценена'}</li>
          </ul>
        </div>
        <div className="v4-facet">
          <p className="v4-facet__label">Риск</p>
          <ul>
            <li>{recommendation.risk || 'не оценён'}</li>
            {recommendation.risk_reason ? <li className="v4-row__meta">{recommendation.risk_reason}</li> : null}
          </ul>
        </div>
      </div>

      {(recommendation.evidence || []).length ? (
        <div>
          <p className="v4-facet__label">Доказательства</p>
          <ul className="v4-evidence-chips">
            {recommendation.evidence.map(item => (
              <li key={item.reference} className="v4-chip">
                {item.label}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {recommendation.action ? (
        <Decisions item={recommendation.action} onApprove={onApprove} onRevise={onRevise} onReject={onReject} />
      ) : null}
    </article>
  )
}

export default function StrategyLab({
  thread = null,
  recommendation = null,
  kind = 'strategy_lab',
  onSend = null,
  onApprove = null,
  onRevise = null,
  onReject = null,
}) {
  const [draft, setDraft] = useState('')
  const isLab = kind === 'strategy_lab'

  return (
    <div className="v4-grid">
      <Card
        title={isLab ? 'Strategy Lab' : 'Project Thread'}
        wide
        hint={
          isLab
            ? 'Исследовательский режим: разговор не создаёт разрешений'
            : 'Привязан к одному проекту; исполнение — только в рамках активной политики'
        }
      >
        <Envelope value={thread}>
          {data => {
            const messages = (data && data.messages) || []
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
                    placeholder={isLab ? 'Обсудить идею…' : 'Спросить по проекту…'}
                    aria-label="Сообщение оркестратору"
                    disabled={!onSend}
                  />
                  <button type="submit" className="v4-thread__send" disabled={!onSend || !draft.trim()}>
                    Отправить
                  </button>
                </form>
              </div>
            )
          }}
        </Envelope>
      </Card>

      <Card title="Рекомендация" wide>
        <Envelope value={recommendation}>
          {data =>
            data ? (
              <Recommendation
                recommendation={data}
                onApprove={onApprove}
                onRevise={onRevise}
                onReject={onReject}
              />
            ) : (
              <Empty>Рекомендаций нет.</Empty>
            )
          }
        </Envelope>
      </Card>
    </div>
  )
}
