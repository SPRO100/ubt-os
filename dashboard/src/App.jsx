import { useState, useEffect, useCallback } from 'react'
import Sidebar from './components/Sidebar'
import Topbar from './components/Topbar'
import ErrorBoundary from './components/ErrorBoundary'
import Dashboard from './components/sections/Dashboard'
import Accounts from './components/sections/Accounts'
import Content from './components/sections/Content'
import Pipeline from './components/sections/Pipeline'
import Clients from './components/sections/Clients'
import Agents from './components/sections/Agents'
import Launch from './components/sections/Launch'
import Media from './components/sections/Media'
import Tasks from './components/sections/Tasks'
import Analytics from './components/sections/Analytics'
import Infra from './components/sections/Infra'
import Knowledge from './components/sections/Knowledge'
import {
  approveWorkspaceTask,
  archiveWorkspaceTask,
  cancelWorkspaceTask,
  checkHealth,
  createWorkspaceTask,
  DASHBOARD_BFF_ENABLED,
  fetchWorkspaces,
  fetchWorkspaceJobs,
  fetchWorkspaceTasks,
  rejectWorkspaceTask,
} from './api'

const NAV = [
  // ── Ежедневная работа ──────────────────────────────
  { id:'dashboard', icon:'⚡', label:'Dashboard',       section:'Работа' },
  { id:'tasks',     icon:'📋', label:'Задания',         section:'Работа' },
  { id:'accounts',  icon:'👤', label:'Аккаунты',        section:'Работа' },
  { id:'launch',    icon:'🚀', label:'Запуск агентов',  section:'Работа' },
  // ── Контент и агенты ───────────────────────────────
  { id:'clients',   icon:'📁', label:'Проекты',          section:'Контент' },
  { id:'media',     icon:'🎙️', label:'Медиа',           section:'Контент' },
  { id:'content',   icon:'🎬', label:'Производство',    section:'Контент' },
  { id:'agents',    icon:'🧩', label:'Агенты',          section:'Контент' },
  // ── Система и данные ───────────────────────────────
  { id:'analytics', icon:'📊', label:'Аналитика',       section:'Система' },
  { id:'knowledge', icon:'🧠', label:'База знаний',     section:'Система' },
  { id:'infra',     icon:'🖥️', label:'Инфраструктура',  section:'Система' },
  { id:'pipeline',  icon:'🔄', label:'Пайплайн (n8n)', section:'Система' },
]

const TITLES = {
  dashboard: ['Dashboard',         'Реальное состояние системы прямо сейчас'],
  tasks:     ['Задания',           'Очередь заданий · согласование → пайплайн A21→A26'],
  accounts:  ['Аккаунты',          'TikTok / Facebook / Instagram / Pinterest · прогрев A28'],
  launch:    ['Запуск агентов',    'Прямой запуск агентов из браузера'],
  clients:   ['Проекты',            'Управление проектами · чат с оркестратором → задания'],
  media:     ['Медиа',             'Озвучка скриптов (A35 TTS) + авто-субтитры для видео (A34)'],
  content:   ['Производство',      'Генерация видео · A19–A21 → A25 → A30'],
  agents:    ['Агенты',            'Генерация видео + безопасная доставка на аккаунты'],
  analytics: ['Аналитика',         'Реальная выручка из Supabase · условия партнёрок'],
  knowledge: ['База знаний',       'Obsidian Vault · синхронизация через n8n каждый час'],
  infra:     ['Инфраструктура',    'FirstVDS Амстердам · 4 сервиса live'],
  pipeline:  ['Пайплайн (n8n)',    'Живые статусы воркфлоу · запуск и остановка из браузера'],
}

const VALID_SECTIONS = new Set(NAV.map(n => n.id))
function sectionFromHash() {
  const h = window.location.hash.replace(/^#\/?/, '')
  return VALID_SECTIONS.has(h) ? h : 'dashboard'
}

export default function App({ session = null, onLogout = null }) {
  const [section, setSection] = useState(sectionFromHash)
  const [health,  setHealth]  = useState(null)
  const [tasks,   setTasks]   = useState([])
  const [jobs, setJobs] = useState([])
  const [taskWorkspace, setTaskWorkspace] = useState(null)
  const [tasksLoading, setTasksLoading] = useState(DASHBOARD_BFF_ENABLED)
  const [apiError, setApiError] = useState(null)
  const [menuOpen, setMenuOpen] = useState(false)

  // Hash-роутинг: секция отражается в URL (#/tasks) — работает deep-link и кнопка «назад».
  function navigate(id) { window.location.hash = `/${id}`; setMenuOpen(false) }
  useEffect(() => {
    const onHash = () => setSection(sectionFromHash())
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  // Баннер ошибок API (Supabase/agents недоступны) — авто-скрытие через 6с.
  useEffect(() => {
    let timer
    const onErr = (e) => {
      setApiError(e.detail?.message || 'ошибка запроса')
      clearTimeout(timer)
      timer = setTimeout(() => setApiError(null), 6000)
    }
    window.addEventListener('ubt:api-error', onErr)
    return () => { window.removeEventListener('ubt:api-error', onErr); clearTimeout(timer) }
  }, [])

  const fetchHealth = useCallback(async () => {
    try {
      const h = await checkHealth()
      setHealth(h)
    } catch {
      setHealth({ supabase: 'err', redis: 'err' })
    }
  }, [])

  useEffect(() => {
    fetchHealth()
    const id = setInterval(fetchHealth, 60000)
    return () => clearInterval(id)
  }, [fetchHealth])

  const loadWorkspaceTasks = useCallback(async workspace => {
    if (!workspace || !DASHBOARD_BFF_ENABLED) return
    const [taskPage, jobPage] = await Promise.all([
      fetchWorkspaceTasks(workspace.id),
      fetchWorkspaceJobs(workspace.id),
    ])
    setTasks(taskPage.items || [])
    setJobs(jobPage.items || [])
  }, [])

  useEffect(() => {
    if (!DASHBOARD_BFF_ENABLED) {
      setTasksLoading(false)
      return
    }
    let cancelled = false
    setTasksLoading(true)
    fetchWorkspaces()
      .then(async page => {
        if (cancelled) return
        const workspace = page.items?.[0] || null
        setTaskWorkspace(workspace)
        if (workspace) await loadWorkspaceTasks(workspace)
      })
      .catch(error => {
        if (!cancelled && error.status !== 404) {
          setApiError(error.message)
        }
      })
      .finally(() => {
        if (!cancelled) setTasksLoading(false)
      })
    return () => { cancelled = true }
  }, [loadWorkspaceTasks])

  useEffect(() => {
    if (
      !DASHBOARD_BFF_ENABLED
      || section !== 'tasks'
      || !taskWorkspace
    ) return undefined
    const id = setInterval(() => {
      loadWorkspaceTasks(taskWorkspace).catch(() => {})
    }, 5000)
    return () => clearInterval(id)
  }, [loadWorkspaceTasks, section, taskWorkspace])

  function updateTaskInMemory(id, patch) {
    setTasks(prev => prev.map(task => (
      task.id === id ? { ...task, ...patch } : task
    )))
  }

  async function handleCreateTask(task) {
    if (DASHBOARD_BFF_ENABLED) {
      if (!taskWorkspace) {
        throw new Error('Canonical workspace не настроен')
      }
      const created = await createWorkspaceTask(taskWorkspace.id, {
        task_type: 'content_pipeline',
        title: task.title,
        description: task.description,
        plan: task.plan,
        params: task.params || {},
      })
      setTasks(prev => [created, ...prev.filter(item => item.id !== created.id)])
    } else {
      setTasks(prev => [{
        ...task,
        status: 'pending',
        version: 1,
        created_at: task.createdAt || new Date().toISOString(),
      }, ...prev])
    }
    navigate('tasks') // navigate to tasks after creation
    return task
  }

  async function handleApproveTask(task) {
    if (!DASHBOARD_BFF_ENABLED) {
      const { runLegacyTaskPipeline } = await import('./legacy/taskPipeline')
      await runLegacyTaskPipeline(
        task,
        patch => updateTaskInMemory(task.id, patch),
      )
      return
    }
    const result = await approveWorkspaceTask(
      taskWorkspace.id,
      task.id,
      task.version,
    )
    updateTaskInMemory(task.id, {
      status: result.task_status,
      version: result.task_version,
    })
  }

  async function handleRejectTask(task) {
    if (!DASHBOARD_BFF_ENABLED) {
      updateTaskInMemory(task.id, {
        status: 'rejected',
        version: task.version + 1,
      })
      return
    }
    const updated = await rejectWorkspaceTask(
      taskWorkspace.id,
      task.id,
      task.version,
    )
    updateTaskInMemory(task.id, updated)
  }

  async function handleCancelTask(task) {
    if (!DASHBOARD_BFF_ENABLED) {
      updateTaskInMemory(task.id, {
        status: 'cancelled',
        version: task.version + 1,
      })
      return
    }
    const updated = await cancelWorkspaceTask(
      taskWorkspace.id,
      task.id,
      task.version,
    )
    updateTaskInMemory(task.id, updated)
  }

  async function handleArchiveTask(task) {
    if (DASHBOARD_BFF_ENABLED) {
      await archiveWorkspaceTask(
        taskWorkspace.id,
        task.id,
        task.version,
      )
    }
    setTasks(prev => prev.filter(item => item.id !== task.id))
  }

  const supaOk = health?.supabase === 'ok'
  const redisOk = health?.redis   === 'ok'
  const allOk  = supaOk && redisOk

  const pendingCount = tasks.filter(t => t.status === 'pending').length

  function renderSection() {
    switch (section) {
      case 'dashboard': return <Dashboard health={health} />
      case 'accounts':  return <Accounts />
      case 'content':   return <Content />
      case 'pipeline':  return <Pipeline />
      case 'clients':   return <Clients onCreateTask={handleCreateTask} />
      case 'media':     return <Media />
      case 'tasks':     return (
        <Tasks
          tasks={tasks}
          jobs={jobs}
          workspace={
            taskWorkspace
            || (!DASHBOARD_BFF_ENABLED ? { name: 'Legacy rollback' } : null)
          }
          loading={tasksLoading}
          onApprove={handleApproveTask}
          onReject={handleRejectTask}
          onCancel={handleCancelTask}
          onDelete={handleArchiveTask}
        />
      )
      case 'agents':    return <Agents />
      case 'launch':    return <Launch goToLaunch={() => navigate('launch')} />
      case 'analytics': return <Analytics />
      case 'infra':     return <Infra health={health} />
      case 'knowledge': return <Knowledge />
      default:          return <Dashboard health={health} />
    }
  }

  const [title, sub] = TITLES[section] || ['—', '']

  return (
    <div className="app">
      <Sidebar
        nav={NAV}
        active={section}
        onSelect={navigate}
        allOk={allOk}
        badges={{ tasks: pendingCount }}
        open={menuOpen}
        onClose={() => setMenuOpen(false)}
      />
      <div className="main">
        <Topbar
          title={title}
          sub={sub}
          supaOk={supaOk}
          redisOk={redisOk}
          onMenu={() => setMenuOpen(true)}
          userEmail={session?.user?.email}
          onLogout={onLogout}
        />
        {apiError && (
          <div className="api-error-banner" role="alert">
            <span>⚠️ Проблема со связью: {apiError}</span>
            <button onClick={() => setApiError(null)} aria-label="Закрыть уведомление">✕</button>
          </div>
        )}
        <div className="content">
          <ErrorBoundary key={section}>
            {renderSection()}
          </ErrorBoundary>
        </div>
      </div>
    </div>
  )
}
