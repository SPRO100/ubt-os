import { useCallback, useEffect, useState } from 'react'
import {
  createOrchestratorThread,
  decideOrchestratorAction,
  fetchOrchestratorThread,
  fetchOrchestratorThreads,
  sendOrchestratorTurn,
} from '../api'

const EMPTY_INTAKE = {
  slug: '',
  name: '',
  goal: '',
  market: '',
  geo: 'RU',
  language: 'ru',
  timezone: 'Europe/Moscow',
  source: '',
  offer: '',
  campaign: '',
  conversion: 'LEAD',
  budget: '',
  currency: 'RUB',
}

export default function OrchestratorPanel({ workspaceId, project }) {
  const [mode, setMode] = useState('strategy_lab')
  const [thread, setThread] = useState(null)
  const [message, setMessage] = useState('')
  const [intake, setIntake] = useState(EMPTY_INTAKE)
  const [showIntake, setShowIntake] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const projectId = mode === 'project' ? project?.id : null

  const loadThread = useCallback(async () => {
    if (!workspaceId || (mode === 'project' && !projectId)) {
      setThread(null)
      return
    }
    setError('')
    try {
      const threads = await fetchOrchestratorThreads(workspaceId, {
        kind: mode,
        projectId,
        limit: 1,
      })
      setThread(threads.length
        ? await fetchOrchestratorThread(workspaceId, threads[0].id)
        : null)
    } catch (requestError) {
      setThread(null)
      setError(requestError.message || 'Контур оркестратора недоступен')
    }
  }, [mode, projectId, workspaceId])

  useEffect(() => {
    loadThread()
  }, [loadThread])

  useEffect(() => {
    if (!thread?.thread?.id) return undefined
    const timer = setInterval(loadThread, 10000)
    return () => clearInterval(timer)
  }, [loadThread, thread?.thread?.id])

  async function ensureThread() {
    if (thread?.thread) return thread.thread
    return createOrchestratorThread(workspaceId, {
      kind: mode,
      project_id: projectId,
      title: mode === 'strategy_lab'
        ? 'Strategy Lab'
        : `${project?.name || 'Project'} · рабочий диалог`,
    })
  }

  async function submitTurn(payload) {
    setBusy(true)
    setError('')
    try {
      const activeThread = await ensureThread()
      await sendOrchestratorTurn(workspaceId, activeThread.id, payload)
      setMessage('')
      setShowIntake(false)
      setThread(await fetchOrchestratorThread(workspaceId, activeThread.id))
    } catch (requestError) {
      setError(requestError.message || 'Не удалось обработать сообщение')
    } finally {
      setBusy(false)
    }
  }

  async function submitMessage(event) {
    event.preventDefault()
    if (message.trim()) await submitTurn({ content: message.trim() })
  }

  async function submitIntake(event) {
    event.preventDefault()
    const budget = intake.budget === '' ? null : Number(intake.budget)
    await submitTurn({
      content: `Подготовь создание проекта «${intake.name}» по заполненному паспорту.`,
      project_intake: {
        slug: intake.slug,
        name: intake.name,
        description: intake.goal,
        market: {
          name: intake.market,
          geo_country_codes: [intake.geo.toUpperCase()],
          languages: [intake.language],
          timezone: intake.timezone,
          local_policy: {},
        },
        source: {
          source_type: 'owned_business',
          name: intake.source,
          configuration: {},
        },
        offer: { name: intake.offer, terms: {} },
        campaign: {
          monetization_model_key: 'CPL',
          name: intake.campaign,
          objective: intake.goal,
          primary_conversion_key: intake.conversion.toUpperCase(),
          conversion_schema: { type: 'lead' },
          budget_minor: budget,
          budget_currency: budget === null ? null : intake.currency,
        },
        initial_policy: {
          goal: intake.goal,
          primary_kpi: 'qualified_leads',
          conversion_events: [intake.conversion.toUpperCase()],
          risk_class: 'low',
          autonomy_levels: { project: 'L1_APPROVED_RUNBOOK' },
          approved_runbooks: [],
          budget_envelope: budget === null ? null : {
            limit_minor: budget,
            currency: intake.currency,
            period: 'campaign',
          },
          reporting_schedule: 'daily',
        },
      },
    })
  }

  async function decide(action, decision) {
    setBusy(true)
    setError('')
    try {
      await decideOrchestratorAction(
        workspaceId,
        action.id,
        decision,
        decision === 'approve'
          ? 'Подтверждено владельцем в Strategy Lab'
          : 'Отклонено владельцем в Strategy Lab',
      )
      await loadThread()
    } catch (requestError) {
      setError(requestError.message || 'Не удалось сохранить решение')
    } finally {
      setBusy(false)
    }
  }

  const messages = thread?.messages || []
  const actions = thread?.actions || []
  return (
    <section className="card v3-card v3-orchestrator">
      <div className="card-header">
        <span className="card-title">Оркестратор · диалог и решения</span>
        <div className="v3-actions">
          <select
            aria-label="Контекст диалога"
            value={mode}
            onChange={event => setMode(event.target.value)}
            disabled={busy}
          >
            <option value="strategy_lab">Strategy Lab</option>
            <option value="project" disabled={!project}>Project Thread</option>
          </select>
          {mode === 'strategy_lab' && (
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => setShowIntake(value => !value)}
              disabled={busy}
            >
              Новый проект
            </button>
          )}
        </div>
      </div>
      <div className="card-body">
        <p className="v3-orchestrator-note">
          Свободный текст формирует рекомендации. Любое действие проходит typed
          contract, policy-check и, когда требуется, отдельное подтверждение.
        </p>
        {error && <p className="v3-error-text">{error}</p>}
        {showIntake && (
          <form className="v3-intake" onSubmit={submitIntake}>
            {[
              ['name', 'Название проекта'],
              ['slug', 'Slug проекта'],
              ['goal', 'Цель'],
              ['market', 'Рынок'],
              ['source', 'Источник'],
              ['offer', 'Оффер'],
              ['campaign', 'Кампания'],
            ].map(([key, label]) => (
              <label key={key}>{label}
                <input
                  required
                  className="form-control"
                  value={intake[key]}
                  onChange={event => setIntake(value => ({
                    ...value,
                    [key]: event.target.value,
                  }))}
                />
              </label>
            ))}
            <label>GEO
              <input
                required
                maxLength="2"
                className="form-control"
                value={intake.geo}
                onChange={event => setIntake(value => ({
                  ...value,
                  geo: event.target.value,
                }))}
              />
            </label>
            <label>Язык
              <input
                required
                className="form-control"
                value={intake.language}
                onChange={event => setIntake(value => ({
                  ...value,
                  language: event.target.value,
                }))}
              />
            </label>
            <label>Бюджет в минимальных единицах
              <input
                min="0"
                type="number"
                className="form-control"
                value={intake.budget}
                onChange={event => setIntake(value => ({
                  ...value,
                  budget: event.target.value,
                }))}
              />
            </label>
            <button className="btn btn-primary" disabled={busy}>
              Подготовить на подтверждение
            </button>
          </form>
        )}
        <div className="v3-conversation" aria-live="polite">
          {messages.length ? messages.map(item => (
            <article className={`v3-message ${item.role}`} key={item.id}>
              <b>{item.role === 'user' ? 'Вы' : 'Оркестратор'}</b>
              <p>{item.content}</p>
            </article>
          )) : (
            <div className="v3-empty">
              Начните диалог или заполните паспорт нового проекта.
            </div>
          )}
        </div>
        {actions.map(action => (
          <article className="v3-action-card" key={action.id}>
            <div>
              <b>{action.intent}</b>
              <span className="badge">{action.status}</span>
            </div>
            <p>{action.rationale}</p>
            <small>
              Решение policy: {action.policy_decision?.reason || 'не указано'}
            </small>
            {action.latest_result && (
              <details className="v3-details">
                <summary>Результат выполнения</summary>
                <pre>{JSON.stringify(action.latest_result, null, 2)}</pre>
              </details>
            )}
            {action.latest_error_summary && (
              <p className="v3-error-text">{action.latest_error_summary}</p>
            )}
            {action.status === 'needs_approval' && (
              <div className="v3-actions">
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={busy}
                  onClick={() => decide(action, 'approve')}
                >
                  Подтвердить
                </button>
                <button
                  type="button"
                  className="btn"
                  disabled={busy}
                  onClick={() => decide(action, 'reject')}
                >
                  Отклонить
                </button>
              </div>
            )}
          </article>
        ))}
        <form className="v3-message-form" onSubmit={submitMessage}>
          <textarea
            className="form-control"
            placeholder="Напишите вопрос или запрос на рекомендацию…"
            value={message}
            onChange={event => setMessage(event.target.value)}
            maxLength="20000"
          />
          <button className="btn btn-primary" disabled={busy || !message.trim()}>
            Отправить
          </button>
        </form>
      </div>
    </section>
  )
}
