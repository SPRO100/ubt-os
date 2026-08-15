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
 *
 * Two knowledge reads live here side by side, both real and both bound to
 * `ProjectBrainStore`, never to each other: the plain query-only search
 * (`/knowledge/search`, unchanged from the previous round) has no
 * language/GEO filters because the real route does not accept any; the
 * context read below it (`/knowledge/context`, PR #162's reconciliation) is
 * the only route that actually does, and is also the only one that returns
 * per-item freshness/provenance/owner-approval and a domain-level
 * ready/empty/partial/unavailable quality signal of its own (`data.status`),
 * separate from the HTTP envelope. Neither read is a replacement for the
 * other; this file does not merge or de-duplicate their results.
 */
import { useEffect, useRef, useState } from 'react'
import { Envelope } from '../states'
import { Card, Empty, Field } from '../ui'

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

/** `KnowledgeContextItem.freshness` -- fixed three-value vocabulary the real `/knowledge/context` route returns, never invented here. */
const FRESHNESS_LABELS = Object.freeze({
  fresh: 'Свежее',
  stale: 'Устарело',
  unknown: 'Неизвестно',
})

/** `KnowledgeContextItem.role` -- what kind of context entry this is, not a knowledge_type taxonomy of its own. */
const ROLE_LABELS = Object.freeze({
  finding: 'Находка',
  hypothesis: 'Гипотеза',
  lesson: 'Урок',
})

/** `KnowledgeLessonPromotionResponse.status` -- the only two values the real contract declares. */
const PROMOTION_STATUS_LABELS = Object.freeze({
  approved: 'Одобрено',
  invalidated: 'Аннулировано',
})

const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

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

/**
 * `/knowledge/context`'s own query form. `language`/`geo` are optional and
 * sent exactly as typed (no normalization the server does not itself
 * declare) -- the route has no cross-market fallback, so an empty filter
 * here means "unfiltered", never "match anything close".
 */
function KnowledgeContextSearch({ onSearchContext }) {
  const [query, setQuery] = useState('')
  const [language, setLanguage] = useState('')
  const [geo, setGeo] = useState('')
  if (!onSearchContext) return null
  return (
    <form
      className="v4-thread__composer"
      onSubmit={event => {
        event.preventDefault()
        if (query.trim().length >= 2) onSearchContext(query.trim(), language.trim() || null, geo.trim() || null)
      }}
    >
      <input
        className="v4-thread__input"
        type="search"
        value={query}
        onChange={event => setQuery(event.target.value)}
        placeholder="Искать с фильтрами language/GEO…"
        aria-label="Поиск контекста знаний проекта"
        minLength={2}
      />
      <input
        className="v4-thread__input"
        type="text"
        value={language}
        onChange={event => setLanguage(event.target.value)}
        placeholder="language (ru, en-US…)"
        aria-label="Фильтр по языку"
        style={{ maxWidth: '9rem' }}
      />
      <input
        className="v4-thread__input"
        type="text"
        value={geo}
        onChange={event => setGeo(event.target.value)}
        placeholder="GEO (RU, US…)"
        aria-label="Фильтр по GEO"
        style={{ maxWidth: '7rem' }}
      />
      <button type="submit" className="v4-thread__send" disabled={query.trim().length < 2}>
        Искать
      </button>
    </form>
  )
}

const PROMOTE_FIELD_LABELS = Object.freeze({
  sourceItemId: 'ID знания-источника (в этом проекте)',
  title: 'Заголовок обобщённого знания',
  generalizedContent: 'Обобщённый текст (без деталей проекта)',
  confidence: 'Уверенность (0–1)',
  reason: 'Обоснование продвижения',
})

/**
 * Owner-only promotion of one project-scoped knowledge item to reusable
 * NICHE/GLOBAL scope (`promote_lesson`, PR #162's migration 35). This form
 * is only ever mounted by the parent when the real workspace role read
 * already says `owner` -- it does not re-check that itself, but it also does
 * not assume success: the server's own 403 is still the actual gate, and a
 * `denied` outcome (role changed between the read and the submit, or any
 * other server-side refusal) is rendered exactly like any other honest
 * rejection, never retried silently.
 *
 * `sourceProjectId` is not a field here: it is always the operator's current
 * project (supplied by the caller), the same "server context, not a typed
 * field" rule `V4Root.jsx` already applies to every other create's scope
 * ids. `sourceItemId` is free-typed with a light UUID-shape check, the same
 * established convention as `ContentCalendar.jsx`'s `accountId`/
 * `accountEditionId` fields -- no lookup exists to validate it further, so
 * this does not pretend to. `draft` (set from a "Продвинуть" click on a
 * context-table row below) only ever pre-fills these same fields; the
 * operator can still edit every one of them before submitting, and nothing
 * here is a knowledge item this screen invented.
 */
function LessonPromotionForm({ onPromote, busy, outcome, draft }) {
  const [sourceItemId, setSourceItemId] = useState('')
  const [targetScope, setTargetScope] = useState('NICHE')
  const [language, setLanguage] = useState('und')
  const [geo, setGeo] = useState('')
  const [title, setTitle] = useState('')
  const [generalizedContent, setGeneralizedContent] = useState('')
  const [confidence, setConfidence] = useState('0.5')
  const [reason, setReason] = useState('')
  const [expiresAt, setExpiresAt] = useState('')
  const [attemptedSubmit, setAttemptedSubmit] = useState(false)
  const [invalidSubmitCount, setInvalidSubmitCount] = useState(0)
  const outcomeRef = useRef(null)
  const validationRef = useRef(null)

  useEffect(() => {
    if (outcome && outcome.state !== 'sending') outcomeRef.current?.focus()
  }, [outcome])
  useEffect(() => {
    if (invalidSubmitCount > 0) validationRef.current?.focus()
  }, [invalidSubmitCount])
  useEffect(() => {
    if (!draft) return
    setSourceItemId(draft.id || '')
    setTitle(draft.title || '')
    setGeneralizedContent(draft.content || '')
    setConfidence(typeof draft.confidence === 'number' ? String(draft.confidence) : '0.5')
    setLanguage(draft.language || 'und')
    setGeo(draft.geo || '')
  }, [draft])

  if (!onPromote) return null

  function missingFields() {
    const problems = []
    if (!UUID_PATTERN.test(sourceItemId.trim())) problems.push(PROMOTE_FIELD_LABELS.sourceItemId)
    if (!title.trim()) problems.push(PROMOTE_FIELD_LABELS.title)
    if (!generalizedContent.trim()) problems.push(PROMOTE_FIELD_LABELS.generalizedContent)
    if (!reason.trim()) problems.push(PROMOTE_FIELD_LABELS.reason)
    const numericConfidence = Number(confidence)
    if (!Number.isFinite(numericConfidence) || numericConfidence < 0 || numericConfidence > 1) {
      problems.push(PROMOTE_FIELD_LABELS.confidence)
    }
    return problems
  }

  const problems = missingFields()

  return (
    <form
      aria-busy={busy ? 'true' : 'false'}
      onSubmit={event => {
        event.preventDefault()
        setAttemptedSubmit(true)
        if (busy || !onPromote) return
        if (problems.length) {
          setInvalidSubmitCount(count => count + 1)
          return
        }
        onPromote({
          sourceItemId: sourceItemId.trim(),
          targetScope,
          language: language.trim() || 'und',
          geo: geo.trim() || null,
          title: title.trim(),
          generalizedContent: generalizedContent.trim(),
          confidence: Number(confidence),
          reason: reason.trim(),
          expiresAt: expiresAt.trim() || null,
        })
      }}
    >
      <div className="v4-thread__composer">
        <Field label={PROMOTE_FIELD_LABELS.sourceItemId}>
          <input
            className="v4-thread__input"
            type="text"
            value={sourceItemId}
            onChange={event => setSourceItemId(event.target.value)}
            placeholder="00000000-0000-0000-0000-000000000000"
            disabled={busy}
          />
        </Field>
        <Field label="Целевой охват">
          <select className="v4-switcher" value={targetScope} onChange={event => setTargetScope(event.target.value)} disabled={busy}>
            <option value="NICHE">NICHE</option>
            <option value="GLOBAL">GLOBAL</option>
          </select>
        </Field>
      </div>
      <div className="v4-thread__composer">
        <Field label={PROMOTE_FIELD_LABELS.title}>
          <input
            className="v4-thread__input"
            type="text"
            value={title}
            onChange={event => setTitle(event.target.value)}
            disabled={busy}
          />
        </Field>
      </div>
      <div className="v4-thread__composer">
        <Field label={PROMOTE_FIELD_LABELS.generalizedContent}>
          <textarea
            className="v4-thread__input"
            value={generalizedContent}
            onChange={event => setGeneralizedContent(event.target.value)}
            rows={3}
            disabled={busy}
          />
        </Field>
      </div>
      <div className="v4-thread__composer">
        <Field label="Язык">
          <input
            className="v4-thread__input"
            type="text"
            value={language}
            onChange={event => setLanguage(event.target.value)}
            placeholder="und"
            disabled={busy}
          />
        </Field>
        <Field label="GEO (необязательно)">
          <input
            className="v4-thread__input"
            type="text"
            value={geo}
            onChange={event => setGeo(event.target.value)}
            placeholder="RU"
            disabled={busy}
          />
        </Field>
        <Field label={PROMOTE_FIELD_LABELS.confidence}>
          <input
            className="v4-thread__input"
            type="number"
            min="0"
            max="1"
            step="0.05"
            value={confidence}
            onChange={event => setConfidence(event.target.value)}
            disabled={busy}
          />
        </Field>
      </div>
      <div className="v4-thread__composer">
        <Field label="Истекает (необязательно)">
          <input
            className="v4-thread__input"
            type="datetime-local"
            value={expiresAt}
            onChange={event => setExpiresAt(event.target.value)}
            disabled={busy}
          />
        </Field>
      </div>
      <div className="v4-thread__composer">
        <Field label={PROMOTE_FIELD_LABELS.reason}>
          <textarea
            className="v4-thread__input"
            value={reason}
            onChange={event => setReason(event.target.value)}
            rows={2}
            disabled={busy}
          />
        </Field>
      </div>
      <div className="v4-thread__composer">
        <button type="submit" className="v4-thread__send" disabled={busy || problems.length > 0} aria-busy={busy ? 'true' : 'false'}>
          Продвинуть в {targetScope === 'GLOBAL' ? 'глобальные' : 'нишевые'} знания
        </button>
      </div>
      <>
        {attemptedSubmit && problems.length > 0 ? (
          <p className="v4-row__meta" role="alert" tabIndex={-1} ref={validationRef} data-validation="incomplete">
            Заполните или исправьте: {problems.join(', ')}.
          </p>
        ) : null}
        {busy ? (
          <p className="v4-row__meta" role="status" aria-live="polite">
            Отправка…
          </p>
        ) : null}
        {outcome && outcome.state === 'succeeded' ? (
          <p className="v4-row__meta" role="status" aria-live="polite" tabIndex={-1} ref={outcomeRef} data-outcome="succeeded">
            Знание продвинуто: {(outcome.promotion && outcome.promotion.id) || '—'}, статус —{' '}
            {(outcome.promotion && PROMOTION_STATUS_LABELS[outcome.promotion.status]) || (outcome.promotion && outcome.promotion.status) || '—'}.
          </p>
        ) : null}
        {outcome && outcome.state === 'conflict' ? (
          <p className="v4-row__meta" role="status" aria-live="polite" tabIndex={-1} ref={outcomeRef} data-outcome="conflict">
            Конфликт: запись с этим ключом идемпотентности уже отправлялась. <code>{outcome.reason}</code>
          </p>
        ) : null}
        {outcome && outcome.state === 'denied' ? (
          <p className="v4-row__meta" role="alert" tabIndex={-1} ref={outcomeRef} data-outcome="denied">
            Backend отклонил продвижение: <code>{outcome.reason}</code>
          </p>
        ) : null}
        {outcome && outcome.state === 'failed' ? (
          <p className="v4-row__meta" role="alert" tabIndex={-1} ref={outcomeRef} data-outcome="failed">
            Не удалось продвинуть знание: <code>{outcome.reason}</code>
          </p>
        ) : null}
      </>
    </form>
  )
}

export default function ProjectBrain({
  knowledge = null,
  context = null,
  role = null,
  gaps = null,
  conflicts = null,
  runs = null,
  onSearchKnowledge = null,
  onSearchContext = null,
  onPromoteLesson = null,
  promoteOutcome = null,
}) {
  // A "Продвинуть" click on a context-table row only ever pre-fills the form
  // below with that row's own real fields -- it never submits anything by
  // itself, and the operator can still edit or abandon it.
  const [promoteDraft, setPromoteDraft] = useState(null)
  const canPromote = role === 'owner' && Boolean(onPromoteLesson)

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

      <Card
        title="Контекст знаний (language/GEO)"
        wide
        hint="Единственный реальный поиск с фильтрами по языку и GEO; provenance, свежесть и уверенность — по каждой записи, без cross-market fallback"
      >
        <KnowledgeContextSearch onSearchContext={onSearchContext} />
        <Envelope value={context}>
          {data => {
            const items = (data && data.items) || []
            if (!items.length) {
              return <Empty>{onSearchContext ? 'Ничего не найдено для этого запроса и фильтров.' : 'Поиск ещё не выполнялся.'}</Empty>
            }
            return (
              <div className="v4-table-wrap">
                <table className="v4-table">
                  <thead>
                    <tr>
                      <th scope="col">Роль</th>
                      <th scope="col">Утверждение</th>
                      <th scope="col">Уверенность</th>
                      <th scope="col">Состояние</th>
                      <th scope="col">Свежесть</th>
                      <th scope="col">Provenance</th>
                      <th scope="col">Язык / GEO</th>
                      <th scope="col">Одобрено владельцем</th>
                      {canPromote ? <th scope="col">Действие</th> : null}
                    </tr>
                  </thead>
                  <tbody>
                    {items.map(item => (
                      <tr key={item.id}>
                        <td>{ROLE_LABELS[item.role] || item.role}</td>
                        <td style={{ whiteSpace: 'normal' }}>{item.title}</td>
                        <td>{item.confidence ?? '—'}</td>
                        <td>{item.status || '—'}</td>
                        <td>{FRESHNESS_LABELS[item.freshness] || item.freshness || '—'}</td>
                        <td>
                          {item.provenance_source
                            ? `${item.provenance_source}${item.provenance_timestamp ? ` · ${item.provenance_timestamp}` : ''}`
                            : '—'}
                        </td>
                        <td>
                          {item.language || '—'}
                          {item.geo ? ` / ${item.geo}` : ''}
                        </td>
                        <td>{item.owner_approved ? 'Да' : 'Нет'}</td>
                        {canPromote ? (
                          <td>
                            <button
                              type="button"
                              className="v4-decision"
                              onClick={() =>
                                setPromoteDraft({
                                  id: item.id,
                                  title: item.title,
                                  content: item.content,
                                  confidence: item.confidence,
                                  language: item.language,
                                  geo: item.geo,
                                })
                              }
                            >
                              Продвинуть
                            </button>
                          </td>
                        ) : null}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )
          }}
        </Envelope>
      </Card>

      {onPromoteLesson ? (
        <Card
          title="Продвижение в общие знания"
          hint="NICHE/GLOBAL — только с одобрением владельца воркспейса"
        >
          {canPromote ? (
            <LessonPromotionForm
              onPromote={onPromoteLesson}
              busy={Boolean(promoteOutcome && promoteOutcome.state === 'sending')}
              outcome={promoteOutcome}
              draft={promoteDraft}
            />
          ) : (
            <p className="v4-row__meta" role="status">
              {role
                ? `Недоступно для вашей роли (${role}): продвижение в общие знания разрешено только владельцу воркспейса.`
                : 'Недоступно: роль в текущем воркспейсе ещё не подтверждена backend — форма продвижения скрыта, пока роль не известна.'}
            </p>
          )}
        </Card>
      ) : null}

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
