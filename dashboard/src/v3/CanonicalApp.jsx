import { useCallback, useEffect, useMemo, useState } from 'react'
import ErrorBoundary from '../components/ErrorBoundary'
import CollapsibleCard from '../components/CollapsibleCard'
import Sidebar from '../components/Sidebar'
import Topbar from '../components/Topbar'
import OrchestratorPanel from './OrchestratorPanel'
import { formatMinorUnits } from './money'
import {
  EXPANSION_V10,
  acknowledgeAlertV3,
  assessSaasHardeningV10,
  checkHealth,
  fetchAlertsV3,
  fetchExpansionV10,
  fetchProjectsV3,
  fetchProject360V3,
  fetchReportsV3,
  fetchTodayV3,
  fetchWorkspaces,
  manageStaffMemberV10,
  resolveAlertV3,
  scheduleReportV3,
} from '../api'

const NAV = [
  { id: 'today', icon: '◎', label: 'Today', section: 'Работа' },
  { id: 'strategy', icon: '◇', label: 'Strategy Lab', section: 'Работа' },
  { id: 'projects', icon: '▦', label: 'Projects', section: 'Работа' },
  { id: 'campaigns', icon: '◉', label: 'Campaigns', section: 'Работа' },
  { id: 'content', icon: '▤', label: 'Content', section: 'Контент' },
  { id: 'calendar', icon: '□', label: 'Calendar', section: 'Контент' },
  { id: 'accounts', icon: '◌', label: 'Accounts', section: 'Контент' },
  { id: 'attribution', icon: '⌁', label: 'Attribution', section: 'Система' },
  { id: 'money', icon: '₽', label: 'Money & Costs', section: 'Система' },
  { id: 'knowledge', icon: '◈', label: 'Knowledge', section: 'Система' },
  { id: 'reports', icon: '▥', label: 'Reports', section: 'Система' },
  { id: 'infra', icon: '⌘', label: 'Infrastructure/Admin', section: 'Система' },
]

const TITLES = {
  today: ['Today', 'Решения, риски и результат на сегодня'],
  strategy: ['Strategy Lab', 'Политика, рекомендации и Project Brain'],
  projects: ['Projects', 'Единый Project 360 без локальных копий состояния'],
  campaigns: ['Campaigns', 'Цели, модели монетизации и бюджеты'],
  content: ['Content', 'Каноническая цепочка контента и публикаций'],
  calendar: ['Calendar', 'Фактическое расписание публикаций'],
  accounts: ['Accounts', 'Состояние аккаунтов и причины ограничений'],
  attribution: ['Attribution', 'Конверсии, coverage и качество данных'],
  money: ['Money & Costs', 'Затраты, выручка и подтверждённая экономика'],
  knowledge: ['Knowledge', 'Project Brain и новые знания'],
  reports: ['Reports', 'Daily, weekly и on-demand отчёты'],
  infra: ['Infrastructure/Admin', 'Здоровье интеграций и контрольный контур'],
}

const VALID_SECTIONS = new Set(NAV.map(item => item.id))

function sectionFromHash() {
  const value = window.location.hash.replace(/^#\/?/, '')
  return VALID_SECTIONS.has(value) ? value : 'today'
}

function EmptyState({ children }) {
  return <div className="v3-empty">{children}</div>
}

function LoadingState() {
  return <div className="v3-loading" role="status">Загружаем канонические данные…</div>
}

function SectionCard({ title, action = null, children, className = '' }) {
  return (
    <section className={`card v3-card ${className}`}>
      <div className="card-header">
        <span className="card-title">{title}</span>
        {action}
      </div>
      <div className="card-body">{children}</div>
    </section>
  )
}

function Stat({ label, value, tone = '' }) {
  return (
    <div className={`stat-card v3-stat ${tone}`}>
      <div className="stat-label">{label}</div>
      <div className="stat-value">{value ?? '—'}</div>
    </div>
  )
}

function Direction({ current = 0, previous = 0 }) {
  const delta = current - previous
  const direction = delta > 0 ? 'up' : delta < 0 ? 'down' : 'flat'
  const symbol = direction === 'up' ? '↑' : direction === 'down' ? '↓' : '→'
  return (
    <span className={`v3-direction ${direction}`}>
      {symbol} {Math.abs(delta)} · было {previous}
    </span>
  )
}

function ProjectPicker({ projects, selectedProjectId, onChange }) {
  if (!projects.length) return null
  return (
    <label className="v3-project-picker">
      <span>Активный проект</span>
      <select
        className="form-control"
        value={selectedProjectId || ''}
        onChange={event => onChange(event.target.value)}
      >
        {projects.map(project => (
          <option key={project.id} value={project.id}>{project.name}</option>
        ))}
      </select>
    </label>
  )
}

function AlertsList({ alerts, onAcknowledge, onResolve, busyId }) {
  if (!alerts.length) return <EmptyState>Активных алертов нет.</EmptyState>
  return (
    <div className="v3-alert-list">
      {alerts.map(alert => (
        <article className={`v3-alert ${alert.severity}`} key={alert.id}>
          <div className="v3-alert-head">
            <span className={`badge ${alert.severity === 'critical' ? 'red' : 'amber'}`}>
              {alert.severity}
            </span>
            <span>{alert.message}</span>
          </div>
          <p><b>Причина:</b> {alert.cause}</p>
          <p><b>Что делать:</b> {alert.recommended_action}</p>
          <div className="v3-actions">
            {alert.status === 'open' && (
              <button
                className="btn btn-secondary"
                disabled={busyId === alert.id}
                onClick={() => onAcknowledge(alert)}
              >
                Принять
              </button>
            )}
            <button
              className="btn btn-primary"
              disabled={busyId === alert.id}
              onClick={() => onResolve(alert)}
            >
              Решено
            </button>
          </div>
        </article>
      ))}
    </div>
  )
}

function TodayView({ today, alerts, alertActions }) {
  if (!today) return <LoadingState />
  return (
    <div className="v3-stack">
      <div className="stat-grid v3-stat-grid">
        <Stat label="Ждут решения" value={today.waiting_decisions} tone={today.waiting_decisions ? 'warn' : ''} />
        <Stat label="Действия на паузе" value={today.paused_actions} tone={today.paused_actions ? 'warn' : ''} />
        <Stat label="Публикации сегодня" value={today.publications_today} />
        <Stat label="Failed jobs" value={today.failed_jobs} tone={today.failed_jobs ? 'danger' : ''} />
        <Stat label="Аккаунты с риском" value={`${today.account_health.impaired}/${today.account_health.total}`} />
        <Stat label="Budget alerts" value={today.budget_alerts} tone={today.budget_alerts ? 'warn' : ''} />
        <Stat label="Конверсии" value={today.conversions_today} />
        <Stat label="Knowledge updates" value={today.knowledge_updates} />
      </div>
      <div className="v3-grid-2">
        <SectionCard title="Требуют внимания">
          <AlertsList alerts={alerts} {...alertActions} />
        </SectionCard>
        <SectionCard title="Рекомендации">
          {today.recommendations.length ? (
            <ol className="v3-recommendations">
              {today.recommendations.map((item, index) => <li key={`${item}-${index}`}>{item}</li>)}
            </ol>
          ) : <EmptyState>Новых рекомендаций нет.</EmptyState>}
        </SectionCard>
      </div>
      <SectionCard title={`Публикации · ${today.local_date} · ${today.timezone}`}>
        {today.publications.length ? (
          <div className="v3-table-wrap">
            <table>
              <thead><tr><th>Время</th><th>Платформа</th><th>Статус</th><th>Ошибка</th></tr></thead>
              <tbody>
                {today.publications.map(item => (
                  <tr key={item.id}>
                    <td>{new Date(item.scheduled_for).toLocaleString('ru')}</td>
                    <td>{item.platform}</td>
                    <td><span className="badge">{item.state}</span></td>
                    <td>{item.last_error_summary || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <EmptyState>На сегодня публикаций нет.</EmptyState>}
      </SectionCard>
    </div>
  )
}

function ProjectHeader({ overview }) {
  if (!overview) return null
  return (
    <div className="v3-project-hero">
      <div>
        <span className="v3-eyebrow">PROJECT 360</span>
        <h2>{overview.project.name}</h2>
        <p>{overview.project.description || 'Описание проекта ещё не заполнено.'}</p>
      </div>
      <span className="badge">{overview.project.status}</span>
    </div>
  )
}

function ProjectsView({ overview }) {
  if (!overview) return <EmptyState>Выберите проект для Project 360.</EmptyState>
  const trend = overview.trends.conversions_7d
  return (
    <div className="v3-stack">
      <ProjectHeader overview={overview} />
      <div className="stat-grid v3-stat-grid">
        <Stat label="Кампании" value={overview.campaigns.length} />
        <Stat label="Аккаунты active" value={`${overview.accounts.active}/${overview.accounts.total}`} />
        <Stat label="Master creatives" value={overview.content.masters} />
        <Stat label="Конверсии · 30 дней" value={overview.conversions.total} />
      </div>
      <SectionCard title="Динамика конверсий · 7 дней">
        <div className="v3-trend">
          <strong>{trend.current}</strong>
          <Direction current={trend.current} previous={trend.previous} />
        </div>
      </SectionCard>
      <div className="v3-grid-2">
        <SectionCard title="Политика проекта">
          {overview.policy ? (
            <div className="v3-kv">
              <div><span>Версия</span><b>{overview.policy.version}</b></div>
              <div><span>Причина</span><b>{overview.policy.reason}</b></div>
              <div><span>Primary KPI</span><b>{overview.policy.content?.primary_kpi || '—'}</b></div>
              <div><span>Risk class</span><b>{overview.policy.content?.risk_class || '—'}</b></div>
            </div>
          ) : <EmptyState>Активная политика не найдена.</EmptyState>}
        </SectionCard>
        <SectionCard title="Контур проекта">
          <div className="v3-kv">
            <div><span>Markets</span><b>{overview.markets.length}</b></div>
            <div><span>Sources</span><b>{overview.sources.length}</b></div>
            <div><span>Публикации</span><b>{Object.values(overview.publications).reduce((sum, value) => sum + value, 0)}</b></div>
            <div><span>Active alerts</span><b>{overview.alerts.length}</b></div>
          </div>
        </SectionCard>
      </div>
    </div>
  )
}

function StrategySummaryView({ overview, today }) {
  if (!overview) return <EmptyState>Выберите проект.</EmptyState>
  return (
    <div className="v3-grid-2">
      <SectionCard title="Стратегическая политика">
        {overview.policy ? (
          <>
            <div className="v3-kv">
              <div><span>Цель</span><b>{overview.policy.content?.goal || '—'}</b></div>
              <div><span>Primary KPI</span><b>{overview.policy.content?.primary_kpi || '—'}</b></div>
              <div><span>Reporting</span><b>{overview.policy.content?.reporting_schedule || '—'}</b></div>
            </div>
            <details className="v3-details">
              <summary>Полный policy snapshot</summary>
              <pre>{JSON.stringify(overview.policy.content, null, 2)}</pre>
            </details>
          </>
        ) : <EmptyState>Политика не настроена.</EmptyState>}
      </SectionCard>
      <SectionCard title="Рекомендации к решению">
        {today?.recommendations?.length ? (
          <ol className="v3-recommendations">
            {today.recommendations.map((item, index) => <li key={`${item}-${index}`}>{item}</li>)}
          </ol>
        ) : <EmptyState>Нет рекомендаций, требующих решения.</EmptyState>}
      </SectionCard>
    </div>
  )
}

function StrategyView({ workspaceId, overview, today, role }) {
  return (
    <div className="v3-stack">
      <OrchestratorPanel
        workspaceId={workspaceId}
        project={overview?.project || null}
        role={role}
      />
      {overview
        ? <StrategySummaryView overview={overview} today={today} />
        : <EmptyState>Выберите проект для policy snapshot; Strategy Lab доступен без проекта.</EmptyState>}
    </div>
  )
}

function CampaignsView({ overview }) {
  if (!overview?.campaigns.length) return <EmptyState>Кампаний в проекте пока нет.</EmptyState>
  return (
    <SectionCard title="Кампании проекта">
      <div className="v3-table-wrap">
        <table>
          <thead><tr><th>Кампания</th><th>Модель</th><th>Конверсия</th><th>Бюджет</th><th>Статус</th></tr></thead>
          <tbody>
            {overview.campaigns.map(item => (
              <tr key={item.id}>
                <td><b>{item.name}</b><br /><span className="muted">{item.objective}</span></td>
                <td>{item.model}</td>
                <td>{item.primary_conversion_key}</td>
                <td>{formatMinorUnits(item.budget_minor, item.budget_currency)}</td>
                <td><span className="badge">{item.status}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </SectionCard>
  )
}

function ContentView({ overview }) {
  if (!overview) return <EmptyState>Выберите проект.</EmptyState>
  const content = overview.content
  return (
    <div className="v3-stack">
      <div className="stat-grid v3-stat-grid">
        <Stat label="Blueprints" value={content.blueprints} />
        <Stat label="Masters" value={content.masters} />
        <Stat label="Revisions" value={content.revisions} />
        <Stat label="Platform variants" value={content.platform_variants} />
        <Stat label="Account editions" value={content.account_editions} />
      </div>
      <SectionCard title="Фактические состояния публикации">
        {Object.keys(overview.publications).length ? (
          <div className="v3-status-grid">
            {Object.entries(overview.publications).map(([state, count]) => (
              <div key={state}><span>{state}</span><b>{count}</b></div>
            ))}
          </div>
        ) : <EmptyState>Публикаций пока нет.</EmptyState>}
      </SectionCard>
    </div>
  )
}

function CalendarView({ today }) {
  if (!today) return <LoadingState />
  return (
    <SectionCard title={`Календарь · ${today.local_date}`}>
      {today.publications.length ? (
        <div className="v3-timeline">
          {today.publications.map(item => (
            <article key={item.id}>
              <time>{new Date(item.scheduled_for).toLocaleTimeString('ru', { hour: '2-digit', minute: '2-digit' })}</time>
              <div><b>{item.platform}</b><span>{item.state}</span></div>
            </article>
          ))}
        </div>
      ) : <EmptyState>Зарезервированных слотов на сегодня нет.</EmptyState>}
    </SectionCard>
  )
}

function AccountsView({ overview }) {
  if (!overview) return <EmptyState>Выберите проект.</EmptyState>
  if (!overview.accounts.items.length) return <EmptyState>Аккаунтов в проекте пока нет.</EmptyState>
  return (
    <SectionCard title={`Аккаунты · ${overview.accounts.active}/${overview.accounts.total} active`}>
      <div className="v3-account-grid">
        {overview.accounts.items.map(account => (
          <article key={account.id} className="v3-account">
            <div><b>{account.display_name}</b><span>{account.platform}</span></div>
            <strong>{account.health_score}</strong>
            <p>{account.status} · {account.last_error_code || 'ошибок нет'}</p>
          </article>
        ))}
      </div>
    </SectionCard>
  )
}

function AttributionView({ overview, reports }) {
  if (!overview) return <EmptyState>Выберите проект.</EmptyState>
  const latest = reports.find(report => report.status === 'generated' && report.project_id === overview.project.id)
  const quality = latest?.payload?.quality
  return (
    <div className="v3-stack">
      <div className="stat-grid v3-stat-grid">
        <Stat label="Конверсии · 30 дней" value={overview.conversions.total} />
        <Stat label="Attribution unknown" value={overview.conversions.attribution_unknown} tone={overview.conversions.attribution_unknown ? 'warn' : ''} />
        <Stat label="Coverage" value={quality ? `${Math.round(Number(quality.coverage) * 100)}%` : 'нет отчёта'} />
        <Stat label="Confidence" value={quality?.confidence || 'нет отчёта'} />
      </div>
      <SectionCard title="Статусы конверсий">
        {Object.keys(overview.conversions.by_status).length ? (
          <div className="v3-status-grid">
            {Object.entries(overview.conversions.by_status).map(([status, count]) => (
              <div key={status}><span>{status}</span><b>{count}</b></div>
            ))}
          </div>
        ) : <EmptyState>Событий конверсии за 30 дней нет.</EmptyState>}
      </SectionCard>
      <SectionCard title="Качество отчёта">
        {quality ? (
          <div className="v3-kv">
            <div><span>Missing events</span><b>{quality.missing_events?.join(', ') || 'нет'}</b></div>
            <div><span>Pending / confirmed</span><b>{quality.pending_vs_confirmed?.pending || 0} / {quality.pending_vs_confirmed?.confirmed || 0}</b></div>
            <div><span>Sample</span><b>{quality.sample_size} · sufficient={String(quality.sample_sufficient)}</b></div>
          </div>
        ) : <EmptyState>Сформируйте отчёт для расчёта coverage и confidence.</EmptyState>}
      </SectionCard>
    </div>
  )
}

function MoneyView({ overview, reports }) {
  if (!overview) return <EmptyState>Выберите проект.</EmptyState>
  const latest = reports.find(report => report.status === 'generated' && report.project_id === overview.project.id)
  const revenue = latest?.payload?.revenue?.by_currency || {}
  return (
    <div className="v3-grid-2">
      <SectionCard title="Затраты · 30 дней">
        {Object.keys(overview.costs.by_currency).length ? (
          <div className="v3-money-list">
            {Object.entries(overview.costs.by_currency).map(([currency, amount]) => (
              <div key={currency}><span>{currency}</span><b>{amount}</b></div>
            ))}
          </div>
        ) : <EmptyState>Подтверждённых затрат нет.</EmptyState>}
      </SectionCard>
      <SectionCard title="Выручка последнего отчёта">
        {Object.keys(revenue).length ? (
          <div className="v3-money-list">
            {Object.entries(revenue).map(([currency, amount]) => (
              <div key={currency}><span>{currency}</span><b>{amount}</b></div>
            ))}
          </div>
        ) : <EmptyState>Подтверждённой выручки нет.</EmptyState>}
      </SectionCard>
    </div>
  )
}

function KnowledgeView({ overview, today }) {
  if (!overview) return <EmptyState>Выберите проект.</EmptyState>
  const brain = overview.project_brain
  return (
    <div className="v3-grid-2">
      <SectionCard title="Project Brain">
        {brain ? (
          <>
            <div className="v3-kv">
              <div><span>Версия</span><b>{brain.version}</b></div>
              <div><span>Заголовок</span><b>{brain.title}</b></div>
              <div><span>Обновлён</span><b>{new Date(brain.created_at).toLocaleString('ru')}</b></div>
            </div>
            <details className="v3-details">
              <summary>Snapshot</summary>
              <pre>{JSON.stringify(brain.snapshot, null, 2)}</pre>
            </details>
          </>
        ) : <EmptyState>Project Brain ещё не сформирован.</EmptyState>}
      </SectionCard>
      <SectionCard title="Новые знания сегодня">
        <div className="v3-big-number">{today?.knowledge_updates ?? '—'}</div>
        <p className="muted">Только active/verified knowledge items из канонической базы.</p>
      </SectionCard>
    </div>
  )
}

function ReportQuality({ report }) {
  if (!report || report.status !== 'generated') return null
  return (
    <div className="v3-report-quality">
      <span>coverage {Math.round(Number(report.coverage || 0) * 100)}%</span>
      <span>confidence {report.confidence}</span>
      <span>sample {report.sample_size}</span>
      <span>unknown {report.attribution_unknown}</span>
    </div>
  )
}

function ReportsView({ reports, onSchedule, scheduling, nextCursor, onMore }) {
  return (
    <div className="v3-stack">
      <SectionCard
        title="Сформировать отчёт"
        action={(
          <div className="v3-actions">
            <button className="btn btn-secondary" disabled={scheduling} onClick={() => onSchedule('daily')}>Daily</button>
            <button className="btn btn-primary" disabled={scheduling} onClick={() => onSchedule('weekly')}>Weekly</button>
          </div>
        )}
      >
        <p className="muted">Отчёт создаётся durable job-воркером; queued не считается готовым результатом.</p>
      </SectionCard>
      <SectionCard title="История отчётов">
        {reports.length ? (
          <div className="v3-report-list">
            {reports.map(report => (
              <article key={report.id}>
                <div>
                  <b>{report.report_type}</b>
                  <span>{new Date(report.period_start).toLocaleDateString('ru')} — {new Date(report.period_end).toLocaleDateString('ru')}</span>
                </div>
                <span className="badge">{report.status}</span>
                <ReportQuality report={report} />
                {report.error_summary && <p className="v3-error-text">{report.error_summary}</p>}
              </article>
            ))}
          </div>
        ) : <EmptyState>Отчётов пока нет.</EmptyState>}
        {nextCursor && <button className="btn btn-secondary v3-more" onClick={onMore}>Показать ещё</button>}
      </SectionCard>
    </div>
  )
}

function StaffManagement({ expansion, busy, onManage }) {
  const [authUserId, setAuthUserId] = useState('')
  const [role, setRole] = useState('viewer')
  const [status, setStatus] = useState('active')

  async function submit(event) {
    event.preventDefault()
    const changed = await onManage(authUserId.trim(), {
      role_key: role,
      status,
      expected_updated_at: null,
    })
    if (changed) setAuthUserId('')
  }

  return (
    <CollapsibleCard
      title="Команда workspace"
      count={expansion.members.length}
      defaultOpen
    >
      <form className="v3-staff-form" onSubmit={submit}>
        <label>
          Supabase Auth UUID
          <input
            className="form-control"
            required
            value={authUserId}
            onChange={event => setAuthUserId(event.target.value)}
            placeholder="00000000-0000-4000-8000-000000000000"
          />
        </label>
        <label>
          Роль
          <select className="form-control" value={role} onChange={event => setRole(event.target.value)}>
            <option value="viewer">viewer</option>
            <option value="editor">editor</option>
            <option value="admin">admin</option>
          </select>
        </label>
        <label>
          Статус
          <select className="form-control" value={status} onChange={event => setStatus(event.target.value)}>
            <option value="active">active</option>
            <option value="invited">invited</option>
          </select>
        </label>
        <button className="btn btn-primary" disabled={busy || !authUserId.trim()}>
          Добавить сотрудника
        </button>
      </form>
      <p className="muted">
        Указывается неизменяемый Supabase Auth UUID. Email-приглашения и публичная регистрация не включены.
      </p>
      <div className="v3-table-wrap">
        <table>
          <thead><tr><th>Auth UUID</th><th>Роль</th><th>Статус</th><th>Действие</th></tr></thead>
          <tbody>
            {expansion.members.map(member => (
              <tr key={member.auth_user_id}>
                <td><code>{member.auth_user_id}</code></td>
                <td>{member.role_key}</td>
                <td><span className="badge">{member.status}</span></td>
                <td>
                  {member.role_key === 'owner' ? 'защищён' : (
                    <button
                      className="btn btn-secondary"
                      disabled={busy}
                      onClick={() => onManage(member.auth_user_id, {
                        role_key: member.role_key,
                        status: member.status === 'active' ? 'suspended' : 'active',
                        expected_updated_at: member.updated_at,
                      })}
                    >
                      {member.status === 'active' ? 'Приостановить' : 'Активировать'}
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </CollapsibleCard>
  )
}

function ExpansionAdminView({ expansion, busy, isManager, onManage, onAssess }) {
  if (!EXPANSION_V10) return null
  if (!isManager) {
    return (
      <SectionCard title="Controlled expansion">
        <p className="muted">
          Настройки команды, платформ, рисков и usage доступны только owner/admin workspace.
        </p>
      </SectionCard>
    )
  }
  if (!expansion) return <LoadingState />
  const assessment = expansion.latest_saas_assessment
  const warningQuotas = expansion.usage.quotas.filter(item => item.status !== 'ok')
  return (
    <div className="v3-stack">
      <div className="stat-grid v3-stat-grid">
        <Stat label="Сотрудники active" value={expansion.members.filter(item => item.status === 'active').length} />
        <Stat label="Domain groups" value={expansion.domain_groups.length} />
        <Stat label="Risk profiles" value={expansion.risk_profiles.length} />
        <Stat label="Quota warnings" value={warningQuotas.length} tone={warningQuotas.length ? 'warn' : ''} />
      </div>
      <StaffManagement expansion={expansion} busy={busy} onManage={onManage} />
      <CollapsibleCard title="Платформы и maturity" count={expansion.platform_catalog.length}>
        <div className="v3-table-wrap">
          <table>
            <thead><tr><th>Платформа</th><th>Adapter</th><th>Maturity</th><th>Live write</th></tr></thead>
            <tbody>
              {expansion.platform_catalog.map(platform => (
                <tr key={platform.platform_key}>
                  <td><b>{platform.display_name}</b><br /><span className="muted">{platform.platform_key}</span></td>
                  <td>{platform.adapter_key}</td>
                  <td><span className="badge">{platform.maturity}</span></td>
                  <td>{platform.live_write_enabled ? 'canary allowed' : 'shadow only'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </CollapsibleCard>
      <div className="v3-grid-2">
        <CollapsibleCard title="Domain groups" count={expansion.domain_groups.length}>
          <div className="v3-kv">
            {expansion.domain_groups.map(group => (
              <div key={group.id}>
                <span>{group.group_key} · {group.risk_class}</span>
                <b>{group.status}</b>
              </div>
            ))}
          </div>
        </CollapsibleCard>
        <CollapsibleCard title="High-risk и другие profiles" count={expansion.risk_profiles.length}>
          <div className="v3-kv">
            {expansion.risk_profiles.map(profile => (
              <div key={profile.id}>
                <span>{profile.title} · {profile.risk_class}</span>
                <b>{profile.status}</b>
              </div>
            ))}
          </div>
        </CollapsibleCard>
      </div>
      <CollapsibleCard title="Usage metering и quotas" count={expansion.usage.quotas.length} defaultOpen>
        {expansion.usage.quotas.length ? (
          <div className="v3-table-wrap">
            <table>
              <thead><tr><th>Метрика</th><th>Период</th><th>Использовано</th><th>Лимит</th><th>Статус</th></tr></thead>
              <tbody>
                {expansion.usage.quotas.map(quota => (
                  <tr key={quota.quota_key}>
                    <td>{quota.quota_key}</td>
                    <td>{quota.period}</td>
                    <td>{quota.used_value}</td>
                    <td>{quota.limit_value}</td>
                    <td><span className="badge">{quota.status}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <EmptyState>Quotas ещё не настроены — SaaS hardening останется blocked.</EmptyState>}
      </CollapsibleCard>
      <CollapsibleCard title="Будущие тарифы" count={expansion.tariff_previews.length}>
        <div className="v3-account-grid">
          {expansion.tariff_previews.map(tariff => (
            <article key={tariff.tariff_key} className="v3-account">
              <div><b>{tariff.name}</b><span>{tariff.tariff_key}</span></div>
              <strong>preview</strong>
              <p>{tariff.description} · billing={String(tariff.billing_enabled)}</p>
            </article>
          ))}
        </div>
      </CollapsibleCard>
      <SectionCard
        title="SaaS hardening"
        action={(
          <button className="btn btn-primary" disabled={busy} onClick={onAssess}>
            Проверить gate
          </button>
        )}
      >
        <div className="v3-kv">
          <div><span>Технический статус</span><b>{assessment?.status || 'не проверен'}</b></div>
          <div><span>Public SaaS launch</span><b>заблокирован</b></div>
          <div><span>Blockers</span><b>{assessment?.blockers?.join(', ') || expansion.out_of_scope.join(', ')}</b></div>
        </div>
        <p className="muted">
          Preview-тарифы не включают оплату. Публичная регистрация, billing и внешний security probe остаются отдельными gates.
        </p>
      </SectionCard>
    </div>
  )
}

function InfraView({ overview, health, expansion, expansionActions }) {
  const integrations = overview?.integration_health || []
  return (
    <div className="v3-stack">
      <div className="stat-grid v3-stat-grid">
        <Stat label="Supabase" value={health?.supabase || '—'} />
        <Stat label="Redis" value={health?.redis || '—'} />
        <Stat label="Integration issues" value={integrations.filter(item => item.status !== 'healthy').length} />
      </div>
      <SectionCard title="Integration health">
        {integrations.length ? (
          <div className="v3-alert-list">
            {integrations.map(item => (
              <article className={`v3-alert ${item.status === 'healthy' ? 'info' : 'warning'}`} key={item.id}>
                <div className="v3-alert-head"><b>{item.integration_key}</b><span className="badge">{item.status}</span></div>
                <p><b>Причина:</b> {item.cause}</p>
                <p><b>Что делать:</b> {item.recommended_action}</p>
              </article>
            ))}
          </div>
        ) : <EmptyState>Снимки integration health пока не поступали.</EmptyState>}
      </SectionCard>
      <ExpansionAdminView
        expansion={expansion}
        busy={expansionActions.busy}
        isManager={expansionActions.isManager}
        onManage={expansionActions.onManage}
        onAssess={expansionActions.onAssess}
      />
    </div>
  )
}

export default function CanonicalApp({ session = null, onLogout = null }) {
  const [section, setSection] = useState(sectionFromHash)
  const [menuOpen, setMenuOpen] = useState(false)
  const [health, setHealth] = useState(null)
  const [workspaces, setWorkspaces] = useState([])
  const [workspaceId, setWorkspaceId] = useState('')
  const [projects, setProjects] = useState([])
  const [selectedProjectId, setSelectedProjectId] = useState('')
  const [today, setToday] = useState(null)
  const [overview, setOverview] = useState(null)
  const [alerts, setAlerts] = useState([])
  const [alertCursor, setAlertCursor] = useState(null)
  const [reports, setReports] = useState([])
  const [reportCursor, setReportCursor] = useState(null)
  const [loading, setLoading] = useState(true)
  const [overviewLoading, setOverviewLoading] = useState(false)
  const [error, setError] = useState('')
  const [busyAlertId, setBusyAlertId] = useState('')
  const [scheduling, setScheduling] = useState(false)
  const [expansion, setExpansion] = useState(null)
  const [expansionBusy, setExpansionBusy] = useState(false)
  const selectedWorkspace = useMemo(
    () => workspaces.find(item => item.id === workspaceId),
    [workspaceId, workspaces],
  )
  const isExpansionManager = ['owner', 'admin'].includes(selectedWorkspace?.role)

  function navigate(id) {
    window.location.hash = `/${id}`
    setMenuOpen(false)
  }

  useEffect(() => {
    const onHash = () => setSection(sectionFromHash())
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  const loadWorkspace = useCallback(async targetWorkspaceId => {
    setLoading(true)
    setError('')
    try {
      const [todayData, projectPage, alertPage, reportPage] = await Promise.all([
        fetchTodayV3(targetWorkspaceId),
        fetchProjectsV3(targetWorkspaceId),
        fetchAlertsV3(targetWorkspaceId, { status: 'open' }),
        fetchReportsV3(targetWorkspaceId),
      ])
      setToday(todayData)
      setProjects(projectPage.items || [])
      setAlerts(alertPage.items || [])
      setAlertCursor(alertPage.next_cursor || null)
      setReports(reportPage.items || [])
      setReportCursor(reportPage.next_cursor || null)
      const firstProjectId = projectPage.items?.[0]?.id || ''
      setSelectedProjectId(current => (
        projectPage.items?.some(item => item.id === current) ? current : firstProjectId
      ))
    } catch (requestError) {
      setError(requestError.message || 'Не удалось загрузить Dashboard V3')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    let cancelled = false
    Promise.all([fetchWorkspaces(), checkHealth()])
      .then(([workspacePage, healthData]) => {
        if (cancelled) return
        const items = workspacePage.items || []
        setWorkspaces(items)
        setHealth(healthData)
        setWorkspaceId(items[0]?.id || '')
        if (!items.length) setLoading(false)
      })
      .catch(requestError => {
        if (!cancelled) {
          setError(requestError.message || 'Не удалось открыть Dashboard V3')
          setLoading(false)
        }
      })
    return () => { cancelled = true }
  }, [])

  useEffect(() => {
    if (!workspaceId) return undefined
    loadWorkspace(workspaceId)
    const timer = setInterval(() => loadWorkspace(workspaceId), 60000)
    return () => clearInterval(timer)
  }, [loadWorkspace, workspaceId])

  useEffect(() => {
    if (!workspaceId || !selectedProjectId) {
      setOverview(null)
      return undefined
    }
    let cancelled = false
    setOverviewLoading(true)
    fetchProject360V3(workspaceId, selectedProjectId)
      .then(data => { if (!cancelled) setOverview(data) })
      .catch(requestError => {
        if (!cancelled) setError(requestError.message || 'Project 360 недоступен')
      })
      .finally(() => { if (!cancelled) setOverviewLoading(false) })
    return () => { cancelled = true }
  }, [workspaceId, selectedProjectId])

  useEffect(() => {
    if (!EXPANSION_V10 || !workspaceId || !isExpansionManager) {
      setExpansion(null)
      return undefined
    }
    let cancelled = false
    setExpansion(null)
    fetchExpansionV10(workspaceId)
      .then(data => { if (!cancelled) setExpansion(data) })
      .catch(requestError => {
        if (!cancelled) setError(requestError.message || 'Expansion V10 недоступен')
      })
    return () => { cancelled = true }
  }, [isExpansionManager, workspaceId])

  const refresh = useCallback(async () => {
    if (!workspaceId) return
    await loadWorkspace(workspaceId)
    if (selectedProjectId) {
      setOverview(await fetchProject360V3(workspaceId, selectedProjectId))
    }
    if (EXPANSION_V10 && isExpansionManager) {
      setExpansion(await fetchExpansionV10(workspaceId))
    }
  }, [isExpansionManager, loadWorkspace, selectedProjectId, workspaceId])

  async function manageStaff(authUserId, request) {
    setExpansionBusy(true)
    setError('')
    try {
      await manageStaffMemberV10(workspaceId, authUserId, request)
      setExpansion(await fetchExpansionV10(workspaceId))
      return true
    } catch (requestError) {
      setError(requestError.message || 'Не удалось изменить доступ сотрудника')
      return false
    } finally {
      setExpansionBusy(false)
    }
  }

  async function assessSaas() {
    setExpansionBusy(true)
    setError('')
    try {
      await assessSaasHardeningV10(workspaceId)
      setExpansion(await fetchExpansionV10(workspaceId))
    } catch (requestError) {
      setError(requestError.message || 'Не удалось проверить SaaS hardening')
    } finally {
      setExpansionBusy(false)
    }
  }

  async function transitionAlert(alert, target) {
    setBusyAlertId(alert.id)
    setError('')
    try {
      if (target === 'acknowledged') {
        await acknowledgeAlertV3(workspaceId, alert.id, alert.version)
      } else {
        await resolveAlertV3(workspaceId, alert.id, alert.version)
      }
      await refresh()
    } catch (requestError) {
      setError(requestError.message || 'Не удалось обновить алерт')
    } finally {
      setBusyAlertId('')
    }
  }

  async function scheduleReport(type) {
    const end = new Date()
    const start = new Date(end)
    start.setUTCDate(start.getUTCDate() - (type === 'weekly' ? 7 : 1))
    setScheduling(true)
    setError('')
    try {
      await scheduleReportV3(workspaceId, {
        project_id: selectedProjectId || null,
        report_type: type,
        period_start: start.toISOString(),
        period_end: end.toISOString(),
        timezone: today?.timezone || 'UTC',
      })
      await refresh()
    } catch (requestError) {
      setError(requestError.message || 'Не удалось поставить отчёт в очередь')
    } finally {
      setScheduling(false)
    }
  }

  async function loadMoreAlerts() {
    if (!alertCursor) return
    const page = await fetchAlertsV3(workspaceId, { status: 'open', cursor: alertCursor })
    setAlerts(current => [...current, ...(page.items || [])])
    setAlertCursor(page.next_cursor || null)
  }

  async function loadMoreReports() {
    if (!reportCursor) return
    const page = await fetchReportsV3(workspaceId, { cursor: reportCursor })
    setReports(current => [...current, ...(page.items || [])])
    setReportCursor(page.next_cursor || null)
  }

  const allOk = health?.supabase === 'ok' && health?.redis === 'ok'
  const alertActions = {
    onAcknowledge: alert => transitionAlert(alert, 'acknowledged'),
    onResolve: alert => transitionAlert(alert, 'resolved'),
    busyId: busyAlertId,
  }

  function renderSection() {
    if (loading) return <LoadingState />
    if (!workspaceId) return <EmptyState>Создайте workspace, чтобы открыть Dashboard V3.</EmptyState>
    if (overviewLoading && section !== 'today' && section !== 'reports') return <LoadingState />
    switch (section) {
      case 'today': return <TodayView today={today} alerts={alerts} alertActions={alertActions} />
      case 'strategy': return (
        <StrategyView
          workspaceId={workspaceId}
          overview={overview}
          today={today}
          role={selectedWorkspace?.role}
        />
      )
      case 'projects': return <ProjectsView overview={overview} />
      case 'campaigns': return <CampaignsView overview={overview} />
      case 'content': return <ContentView overview={overview} />
      case 'calendar': return <CalendarView today={today} />
      case 'accounts': return <AccountsView overview={overview} />
      case 'attribution': return <AttributionView overview={overview} reports={reports} />
      case 'money': return <MoneyView overview={overview} reports={reports} />
      case 'knowledge': return <KnowledgeView overview={overview} today={today} />
      case 'reports': return (
        <ReportsView
          reports={reports}
          onSchedule={scheduleReport}
          scheduling={scheduling}
          nextCursor={reportCursor}
          onMore={loadMoreReports}
        />
      )
      case 'infra': return (
        <InfraView
          overview={overview}
          health={health}
          expansion={expansion}
          expansionActions={{
            busy: expansionBusy,
            isManager: isExpansionManager,
            onManage: manageStaff,
            onAssess: assessSaas,
          }}
        />
      )
      default: return <TodayView today={today} alerts={alerts} alertActions={alertActions} />
    }
  }

  const [title, sub] = TITLES[section] || TITLES.today
  return (
    <div className="app v3-app">
      <Sidebar
        nav={NAV}
        active={section}
        onSelect={navigate}
        allOk={allOk}
        badges={{ today: today?.waiting_decisions || 0, reports: reports.filter(item => item.status === 'failed').length }}
        open={menuOpen}
        onClose={() => setMenuOpen(false)}
      />
      <div className="main">
        <Topbar
          title={title}
          sub={sub}
          supaOk={health?.supabase === 'ok'}
          redisOk={health?.redis === 'ok'}
          onMenu={() => setMenuOpen(true)}
          userEmail={session?.user?.email}
          onLogout={onLogout}
        />
        <div className="v3-context-bar">
          <label>
            Workspace
            <select value={workspaceId} onChange={event => setWorkspaceId(event.target.value)}>
              {workspaces.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select>
          </label>
          <ProjectPicker
            projects={projects}
            selectedProjectId={selectedProjectId}
            onChange={setSelectedProjectId}
          />
          <span>{selectedWorkspace?.role || '—'} · server state</span>
          <button className="btn btn-secondary" onClick={refresh}>Обновить</button>
        </div>
        {error && (
          <div className="api-error-banner" role="alert">
            <span>⚠️ {error}</span>
            <button onClick={() => setError('')} aria-label="Закрыть уведомление">✕</button>
          </div>
        )}
        <div className="content">
          <ErrorBoundary key={`${section}-${selectedProjectId}`}>
            {renderSection()}
            {section === 'today' && alertCursor && (
              <button className="btn btn-secondary v3-more" onClick={loadMoreAlerts}>Ещё алерты</button>
            )}
          </ErrorBoundary>
        </div>
      </div>
    </div>
  )
}
