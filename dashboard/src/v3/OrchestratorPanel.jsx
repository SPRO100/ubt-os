import { useCallback, useEffect, useState } from 'react'
import {
  createOrchestratorThread,
  decideOrchestratorAction,
  fetchOrchestratorThread,
  fetchOrchestratorThreads,
  sendOrchestratorTurn,
} from '../api'
import { CURRENCY_CODES, formatMinorUnits } from './money'

const EMPTY_INTAKE = {
  slug: '',
  name: '',
  goal: '',
  kpi: 'qualified_leads',
  market: '',
  geo: 'RU',
  language: 'ru',
  timezone: 'Europe/Moscow',
  source: '',
  sourceType: 'owned_business',
  offer: '',
  campaign: '',
  monetization: 'CPL',
  conversion: 'LEAD',
  budget: '0',
  currency: 'RUB',
  riskClass: 'low',
  autonomy: 'L0_ADVISORY',
  prohibitedActions: 'external.publish,external.spend',
  reportSchedule: 'daily',
}

const EMPTY_IDEA = {
  name: '',
  summary: '',
  expectedEffect: '',
  evidence: '',
  cost: '',
  currency: 'RUB',
  risk: '',
  signalDays: '',
}

const EMPTY_ACTION = {
  actionType: 'report.preview',
  intent: '',
  rationale: '',
  expectedEffect: '',
  payload: '{}',
  cost: '0',
  currency: 'RUB',
  risk: '10',
  evidence: '{}',
  rollbackPlan: 'Отменить внутренний результат и сверить журнал действий',
}

const ACTION_DOMAINS = {
  'runbook.checklist': 'runbook',
  'policy.propose': 'policy',
  'policy.activate': 'policy',
  'project_brain.bootstrap': 'project_brain',
  'task.create': 'task',
  'report.preview': 'reporting',
  'project.pause': 'project',
  'project.resume': 'project',
}

function canDecideAction(role, action) {
  if (role === 'owner') return true
  if (role !== 'admin') return false
  return !(
    action.risk_score >= 80
    || action.autonomy_level === 'L3_EMERGENCY_CONTROL'
    || ['project.create', 'policy.activate', 'project.resume']
      .includes(action.action_type)
  )
}

function approvalLabel(action) {
  if (action.status === 'needs_approval') return 'Да, ожидается решение'
  const reason = action.policy_decision?.reason || ''
  if (reason.includes('approval')) return 'Требовалось; решение зафиксировано'
  return 'Нет'
}

export default function OrchestratorPanel({ workspaceId, project, role }) {
  const [mode, setMode] = useState('strategy_lab')
  const [thread, setThread] = useState(null)
  const [message, setMessage] = useState('')
  const [intake, setIntake] = useState(EMPTY_INTAKE)
  const [showIntake, setShowIntake] = useState(false)
  const [showIdeas, setShowIdeas] = useState(false)
  const [ideas, setIdeas] = useState([
    { ...EMPTY_IDEA },
    { ...EMPTY_IDEA },
  ])
  const [showAction, setShowAction] = useState(false)
  const [actionDraft, setActionDraft] = useState(EMPTY_ACTION)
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

  async function submitIdeas(event) {
    event.preventDefault()
    await submitTurn({
      content: message.trim() || 'Сравни идеи и предложи безопасный следующий шаг.',
      ideas: ideas.map(idea => ({
        name: idea.name,
        summary: idea.summary,
        expected_effect: idea.expectedEffect || null,
        evidence: idea.evidence
          .split('\n')
          .map(item => item.trim())
          .filter(Boolean),
        estimated_cost_minor: idea.cost === '' ? null : Number(idea.cost),
        currency: idea.cost === '' ? null : idea.currency,
        risk_score: idea.risk === '' ? null : Number(idea.risk),
        time_to_signal_days: idea.signalDays === ''
          ? null
          : Number(idea.signalDays),
      })),
    })
    setShowIdeas(false)
  }

  async function submitAction(event) {
    event.preventDefault()
    try {
      const cost = Number(actionDraft.cost || 0)
      await submitTurn({
        content: `Подготовь typed proposal «${actionDraft.actionType}».`,
        action: {
          project_id: projectId,
          action_domain: ACTION_DOMAINS[actionDraft.actionType],
          action_type: actionDraft.actionType,
          intent: actionDraft.intent,
          rationale: actionDraft.rationale,
          expected_effect: actionDraft.expectedEffect,
          payload: JSON.parse(actionDraft.payload || '{}'),
          estimated_cost_minor: cost,
          currency: cost > 0 ? actionDraft.currency : null,
          risk_score: Number(actionDraft.risk),
          evidence: JSON.parse(actionDraft.evidence || '{}'),
          rollback_plan: actionDraft.rollbackPlan,
        },
      })
      setShowAction(false)
    } catch (requestError) {
      setError(requestError.message || 'Payload и evidence должны быть JSON')
    }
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
          source_type: intake.sourceType,
          name: intake.source,
          configuration: {},
        },
        offer: { name: intake.offer, terms: {} },
        campaign: {
          monetization_model_key: intake.monetization,
          name: intake.campaign,
          objective: intake.goal,
          primary_conversion_key: intake.conversion.toUpperCase(),
          conversion_schema: { type: 'lead' },
          budget_minor: budget,
          budget_currency: budget === null ? null : intake.currency,
        },
        initial_policy: {
          goal: intake.goal,
          primary_kpi: intake.kpi,
          conversion_events: [intake.conversion.toUpperCase()],
          risk_class: intake.riskClass,
          autonomy_levels: { project: intake.autonomy },
          approved_runbooks: [],
          budget_envelope: budget === null ? null : {
            limit_minor: budget,
            currency: intake.currency,
            period: 'campaign',
          },
          prohibited_actions: intake.prohibitedActions
            .split(',')
            .map(item => item.trim())
            .filter(Boolean),
          reporting_schedule: intake.reportSchedule,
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
            <>
              <button
                type="button"
                className="btn"
                onClick={() => setShowIdeas(value => !value)}
                disabled={busy}
              >
                Сравнить идеи
              </button>
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => setShowIntake(value => !value)}
                disabled={busy}
              >
                Новый проект
              </button>
            </>
          )}
          {mode === 'project' && project && (
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => setShowAction(value => !value)}
              disabled={busy}
            >
              Typed action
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
        {showIdeas && (
          <form className="v3-intake" onSubmit={submitIdeas}>
            <p>
              Сравнение использует одинаковые критерии. Пустые данные будут
              явно отмечены как недостаточные.
            </p>
            {ideas.map((idea, index) => (
              <fieldset key={index}>
                <legend>Идея {index + 1}</legend>
                <label>Название
                  <input
                    required
                    className="form-control"
                    value={idea.name}
                    onChange={event => setIdeas(current => current.map(
                      (item, itemIndex) => itemIndex === index
                        ? { ...item, name: event.target.value }
                        : item,
                    ))}
                  />
                </label>
                <label>Гипотеза / краткое описание
                  <textarea
                    required
                    className="form-control"
                    value={idea.summary}
                    onChange={event => setIdeas(current => current.map(
                      (item, itemIndex) => itemIndex === index
                        ? { ...item, summary: event.target.value }
                        : item,
                    ))}
                  />
                </label>
                {[
                  ['expectedEffect', 'Ожидаемый эффект', 'text'],
                  ['cost', 'Оценка стоимости, minor units', 'number'],
                  ['risk', 'Риск, 0–100', 'number'],
                  ['signalDays', 'Дней до первого сигнала', 'number'],
                ].map(([key, label, type]) => (
                  <label key={key}>{label}
                    <input
                      type={type}
                      min={type === 'number' ? '0' : undefined}
                      max={key === 'risk' ? '100' : undefined}
                      className="form-control"
                      value={idea[key]}
                      onChange={event => setIdeas(current => current.map(
                        (item, itemIndex) => itemIndex === index
                          ? { ...item, [key]: event.target.value }
                          : item,
                      ))}
                    />
                  </label>
                ))}
                <label>Evidence, по одному пункту на строку
                  <textarea
                    className="form-control"
                    value={idea.evidence}
                    onChange={event => setIdeas(current => current.map(
                      (item, itemIndex) => itemIndex === index
                        ? { ...item, evidence: event.target.value }
                        : item,
                    ))}
                  />
                </label>
                <label>Валюта
                  <select
                    className="form-control"
                    value={idea.currency}
                    onChange={event => setIdeas(current => current.map(
                      (item, itemIndex) => itemIndex === index
                        ? { ...item, currency: event.target.value }
                        : item,
                    ))}
                  >
                    {CURRENCY_CODES.map(value => (
                      <option key={value}>{value}</option>
                    ))}
                  </select>
                </label>
              </fieldset>
            ))}
            <button className="btn btn-primary" disabled={busy}>
              Сформировать рекомендацию
            </button>
          </form>
        )}
        {showIntake && (
          <form className="v3-intake" onSubmit={submitIntake}>
            {[
              ['name', 'Название проекта'],
              ['slug', 'Slug проекта'],
              ['goal', 'Цель'],
              ['kpi', 'Основной KPI'],
              ['market', 'Рынок'],
              ['source', 'Источник'],
              ['offer', 'Оффер'],
              ['campaign', 'Кампания'],
              ['conversion', 'Основная conversion'],
              ['timezone', 'Часовой пояс'],
              ['reportSchedule', 'Расписание отчётов'],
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
            <label>Monetization model
              <select
                className="form-control"
                value={intake.monetization}
                onChange={event => setIntake(value => ({
                  ...value,
                  monetization: event.target.value,
                }))}
              >
                {['CPL', 'CPA', 'CPS', 'REV_SHARE', 'CPC', 'CPM',
                  'FIXED_REWARD', 'DIRECT_LEAD', 'MARGIN', 'SUBSCRIPTION',
                  'CUSTOM', 'HYBRID', 'USAGE_BASED', 'LICENSE', 'RENTAL',
                  'DONATION'].map(value => <option key={value}>{value}</option>)}
              </select>
            </label>
            <label>Тип источника
              <select
                className="form-control"
                value={intake.sourceType}
                onChange={event => setIntake(value => ({
                  ...value,
                  sourceType: event.target.value,
                }))}
              >
                {['owned_business', 'partner_network', 'advertiser',
                  'marketplace', 'content_rewards', 'other'].map(value => (
                  <option key={value}>{value}</option>
                ))}
              </select>
            </label>
            <label>Бюджет (minor units)
              <input
                required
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
            <label>Валюта
              <select
                required
                className="form-control"
                value={intake.currency}
                onChange={event => setIntake(value => ({
                  ...value,
                  currency: event.target.value,
                }))}
              >
                {CURRENCY_CODES.map(value => (
                  <option key={value}>{value}</option>
                ))}
              </select>
            </label>
            <label>Risk class
              <select
                className="form-control"
                value={intake.riskClass}
                onChange={event => setIntake(value => ({
                  ...value,
                  riskClass: event.target.value,
                }))}
              >
                {['low', 'medium', 'high', 'critical'].map(value => (
                  <option key={value}>{value}</option>
                ))}
              </select>
            </label>
            <label>Autonomy
              <select
                className="form-control"
                value={intake.autonomy}
                onChange={event => setIntake(value => ({
                  ...value,
                  autonomy: event.target.value,
                }))}
              >
                {['L0_ADVISORY', 'L1_APPROVED_RUNBOOK',
                  'L2_BOUNDED_AUTONOMY', 'L3_EMERGENCY_CONTROL'].map(value => (
                  <option key={value}>{value}</option>
                ))}
              </select>
            </label>
            <label>Prohibited actions, через запятую
              <textarea
                required
                className="form-control"
                value={intake.prohibitedActions}
                onChange={event => setIntake(value => ({
                  ...value,
                  prohibitedActions: event.target.value,
                }))}
              />
            </label>
            <button className="btn btn-primary" disabled={busy}>
              Подготовить на подтверждение
            </button>
          </form>
        )}
        {showAction && (
          <form className="v3-intake" onSubmit={submitAction}>
            <p>
              Это создаёт только typed proposal. Выполнение возможно лишь после
              policy-check и обязательного approval.
            </p>
            <label>Тип из закрытого registry
              <select
                className="form-control"
                value={actionDraft.actionType}
                onChange={event => setActionDraft(value => ({
                  ...value,
                  actionType: event.target.value,
                }))}
              >
                {Object.keys(ACTION_DOMAINS).map(value => (
                  <option key={value}>{value}</option>
                ))}
              </select>
            </label>
            {[
              ['intent', 'Что предлагается'],
              ['rationale', 'Почему'],
              ['expectedEffect', 'Ожидаемый эффект'],
              ['rollbackPlan', 'Rollback plan'],
            ].map(([key, label]) => (
              <label key={key}>{label}
                <textarea
                  required
                  className="form-control"
                  value={actionDraft[key]}
                  onChange={event => setActionDraft(value => ({
                    ...value,
                    [key]: event.target.value,
                  }))}
                />
              </label>
            ))}
            {[
              ['cost', 'Estimated cost (minor units)'],
              ['risk', 'Risk, 0–100'],
            ].map(([key, label]) => (
              <label key={key}>{label}
                <input
                  required
                  type="number"
                  min="0"
                  max={key === 'risk' ? '100' : undefined}
                  className="form-control"
                  value={actionDraft[key]}
                  onChange={event => setActionDraft(value => ({
                    ...value,
                    [key]: event.target.value,
                  }))}
                />
              </label>
            ))}
            <label>Currency
              <select
                className="form-control"
                value={actionDraft.currency}
                onChange={event => setActionDraft(value => ({
                  ...value,
                  currency: event.target.value,
                }))}
              >
                {CURRENCY_CODES.map(value => (
                  <option key={value}>{value}</option>
                ))}
              </select>
            </label>
            {[
              ['payload', 'Typed payload (JSON)'],
              ['evidence', 'Evidence (JSON)'],
            ].map(([key, label]) => (
              <label key={key}>{label}
                <textarea
                  required
                  className="form-control"
                  value={actionDraft[key]}
                  onChange={event => setActionDraft(value => ({
                    ...value,
                    [key]: event.target.value,
                  }))}
                />
              </label>
            ))}
            <button className="btn btn-primary" disabled={busy}>
              Создать typed proposal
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
            <dl className="v3-action-lifecycle">
              <div><dt>Что предлагается</dt><dd>{action.intent}</dd></div>
              <div><dt>Почему</dt><dd>{action.rationale}</dd></div>
              <div><dt>Project</dt><dd>{action.project_id || 'workspace scope'}</dd></div>
              <div><dt>Policy version</dt><dd>{action.policy_version_id || 'не зафиксирована'}</dd></div>
              <div><dt>Expected effect</dt><dd>{action.expected_effect}</dd></div>
              <div>
                <dt>Estimated cost</dt>
                <dd>
                  {formatMinorUnits(
                    action.estimated_cost_minor,
                    action.currency,
                  )}
                </dd>
              </div>
              <div><dt>Risk</dt><dd>{action.risk_score}/100 · {action.autonomy_level}</dd></div>
              <div>
                <dt>Evidence</dt>
                <dd><pre>{JSON.stringify(action.evidence || {}, null, 2)}</pre></dd>
              </div>
              <div>
                <dt>Требуется approval</dt>
                <dd>{approvalLabel(action)}</dd>
              </div>
              <div><dt>Current state</dt><dd>{action.status}</dd></div>
              <div>
                <dt>Policy decision</dt>
                <dd>{action.policy_decision?.reason || 'не указано'}</dd>
              </div>
              <div>
                <dt>Execution result</dt>
                <dd>
                  {action.latest_result
                    ? <pre>{JSON.stringify(action.latest_result, null, 2)}</pre>
                    : 'результата пока нет'}
                </dd>
              </div>
              <div><dt>Error</dt><dd>{action.latest_error_summary || 'нет'}</dd></div>
              <div><dt>Rollback plan</dt><dd>{action.rollback_plan}</dd></div>
            </dl>
            {action.status === 'needs_approval' && (
              <div className="v3-actions">
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={busy || !canDecideAction(role, action)}
                  onClick={() => decide(action, 'approve')}
                >
                  Подтвердить
                </button>
                <button
                  type="button"
                  className="btn"
                  disabled={busy || !canDecideAction(role, action)}
                  onClick={() => decide(action, 'reject')}
                >
                  Отклонить
                </button>
                {!canDecideAction(role, action) && (
                  <small>Для этого решения роль {role || 'unknown'} недостаточна.</small>
                )}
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
