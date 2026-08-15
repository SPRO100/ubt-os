/**
 * Dashboard V4 shell: left navigation, project context strip, one main area.
 *
 * The sections come from the owner's canonical intent, not from the reference
 * image's own navigation — the reference supplies the visual treatment, the
 * information architecture is UBT-OS's.
 *
 * The shell owns the selected section and nothing else. Every value it shows
 * arrives as a typed envelope from above, so it cannot invent a project name
 * or a count.
 */
import { useMemo, useState } from 'react'
import { DataState } from './contracts'
import { Field } from './ui'

export const SECTIONS = Object.freeze([
  { id: 'today', label: 'Оркестратор', hint: 'Утренний брифинг, рекомендация и решения на сегодня' },
  { id: 'strategy', label: 'Strategy Lab', hint: 'Диалог с оркестратором и решения' },
  { id: 'approvals', label: 'Решения и алерты', hint: 'Что ждёт вас и что сломалось' },
  { id: 'content', label: 'Контент и календарь', hint: 'Конвейер от блюпринта до публикации' },
  { id: 'media', label: 'Медиа-операции', hint: 'Создание и статус canonical media-операций' },
  { id: 'publication-calendar', label: 'Расписание публикаций', hint: 'Мастер-расписание и Account Edition — Publication Calendar Core' },
  { id: 'accounts', label: 'Флот аккаунтов', hint: 'Здоровье и безопасность аккаунтов' },
  { id: 'brain', label: 'Project Brain', hint: 'Знания, источники и пробелы' },
  { id: 'profit', label: 'Profit Center', hint: 'Выручка, затраты и атрибуция' },
  { id: 'reports', label: 'Отчёты', hint: 'Ежедневные, недельные и по запросу' },
  { id: 'system', label: 'Система', hint: 'Здоровье интеграций и возможности' },
])

const SECTION_IDS = new Set(SECTIONS.map(section => section.id))

// Small hand-rolled line icons -- no emoji, no icon-font dependency (matches
// the existing no-external-icon-library convention in this codebase). One
// simple stroke shape per section, just enough to give the sidebar visual
// anchors the way the reference layout does.
const NAV_ICON_PATHS = Object.freeze({
  today: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M14.3 9.7 10 10.2 9.5 14.5l4.3-.5.5-4.3Z" />
    </>
  ),
  strategy: <path d="M4 5h16v10.5H8.5L4 19.5V5Z" />,
  approvals: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M8 12.3l2.6 2.6L16 9.3" />
    </>
  ),
  content: (
    <>
      <rect x="3.5" y="5" width="17" height="15.5" rx="2" />
      <path d="M3.5 9.5h17M8 3v4M16 3v4" />
    </>
  ),
  media: (
    <>
      <rect x="3.5" y="5.5" width="17" height="13" rx="2" />
      <path d="M10 9.3v5.4l4.6-2.7Z" fill="currentColor" stroke="none" />
    </>
  ),
  'publication-calendar': (
    <>
      <rect x="3.5" y="5" width="17" height="15.5" rx="2" />
      <path d="M3.5 9.5h17M8 3v4M16 3v4M8 13h2M8 17h2M14 13h2M14 17h2" />
    </>
  ),
  accounts: (
    <>
      <circle cx="9" cy="8.5" r="3" />
      <circle cx="17" cy="9.5" r="2.3" />
      <path d="M3.3 20c0-3.2 2.6-5.5 5.7-5.5s5.7 2.3 5.7 5.5M15.6 20c0-2.5 1.8-4.3 4.1-4.3" />
    </>
  ),
  brain: (
    <>
      <path d="M12 3.2a6 6 0 0 0-3.4 10.9c.5.4.8.9.8 1.5v.6h5.2v-.6c0-.6.3-1.1.8-1.5A6 6 0 0 0 12 3.2Z" />
      <path d="M9.3 18.2h5.4M10.2 21h3.6" />
    </>
  ),
  profit: (
    <>
      <path d="M4 16.5 9 11l4 4 7-8" />
      <path d="M15 7h5v5" />
    </>
  ),
  reports: <path d="M4.5 20V10M10.3 20V4M16 20v-7M4.5 20h15.5" />,
  system: (
    <>
      <circle cx="12" cy="12" r="3.1" />
      <path d="M12 3v2.4M12 18.6V21M3 12h2.4M18.6 12H21M5.7 5.7l1.7 1.7M16.6 16.6l1.7 1.7M18.3 5.7l-1.7 1.7M7.4 16.6l-1.7 1.7" />
    </>
  ),
})

function NavIcon({ id }) {
  return (
    <svg
      className="v4-nav__icon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {NAV_ICON_PATHS[id] || null}
    </svg>
  )
}

export function sectionFromHash(hash) {
  const value = String(hash || '').replace(/^#\/?/, '')
  return SECTION_IDS.has(value) ? value : 'today'
}

function ContextField({ label, children }) {
  return (
    <div className="v4-context-field">
      <span className="v4-context-field__label">{label}</span>
      <span className="v4-context-field__value">{children}</span>
    </div>
  )
}

/**
 * Inline project creation form, collapsed behind a toggle button next to the
 * project switcher. Free-text: the caller (`V4Root.createProject`) is the
 * one that normalizes into the server's pattern-constrained fields
 * (slug/primary_kpi/conversion_events) via `canonicalClient.createProject` --
 * this component only collects what a first-time operator can describe in
 * plain Russian and reports a named outcome, never a fabricated success.
 */
function CreateProjectForm({ onCreate, outcome, onDone }) {
  const [name, setName] = useState('')
  const [goal, setGoal] = useState('')
  const [primaryKpi, setPrimaryKpi] = useState('')
  const [conversionEvents, setConversionEvents] = useState('')
  const [description, setDescription] = useState('')
  const [attemptedSubmit, setAttemptedSubmit] = useState(false)
  const busy = Boolean(outcome) && outcome.state === 'sending'

  const problems = []
  if (!name.trim()) problems.push('название')
  if (!goal.trim()) problems.push('цель')
  if (!primaryKpi.trim()) problems.push('ключевую метрику')
  if (!conversionEvents.split(',').map(value => value.trim()).filter(Boolean).length) {
    problems.push('хотя бы одно событие конверсии')
  }

  return (
    <form
      className="v4-create-project"
      aria-busy={busy ? 'true' : 'false'}
      onSubmit={event => {
        event.preventDefault()
        setAttemptedSubmit(true)
        if (busy || !onCreate || problems.length > 0) return
        onCreate({ name, goal, primaryKpi, conversionEvents, description })
      }}
    >
      <Field label="Название проекта">
        <input
          className="v4-thread__input"
          type="text"
          value={name}
          onChange={event => setName(event.target.value)}
          placeholder="Напр. Запуск в РФ"
          disabled={busy}
        />
      </Field>
      <Field label="Цель проекта">
        <input
          className="v4-thread__input"
          type="text"
          value={goal}
          onChange={event => setGoal(event.target.value)}
          placeholder="Что этот проект должен сделать"
          disabled={busy}
        />
      </Field>
      <Field label="Главная метрика успеха">
        <input
          className="v4-thread__input"
          type="text"
          value={primaryKpi}
          onChange={event => setPrimaryKpi(event.target.value)}
          placeholder="Напр. выручка"
          disabled={busy}
        />
      </Field>
      <Field label="События конверсии (через запятую)">
        <input
          className="v4-thread__input"
          type="text"
          value={conversionEvents}
          onChange={event => setConversionEvents(event.target.value)}
          placeholder="Напр. лид, покупка"
          disabled={busy}
        />
      </Field>
      <Field label="Описание (необязательно)">
        <input
          className="v4-thread__input"
          type="text"
          value={description}
          onChange={event => setDescription(event.target.value)}
          placeholder="Короткое описание"
          disabled={busy}
        />
      </Field>

      <div className="v4-thread__composer">
        <button type="submit" className="v4-thread__send" disabled={busy} aria-busy={busy ? 'true' : 'false'}>
          Создать проект
        </button>
        <button type="button" className="v4-settings-button" onClick={onDone} disabled={busy}>
          Отмена
        </button>
      </div>

      {attemptedSubmit && problems.length > 0 ? (
        <p className="v4-row__meta" role="alert">
          Заполните: {problems.join(', ')}.
        </p>
      ) : null}
      {busy ? (
        <p className="v4-row__meta" role="status" aria-live="polite">
          Создание…
        </p>
      ) : null}
      {outcome && outcome.state === 'succeeded' ? (
        <p className="v4-row__meta" role="status" aria-live="polite" data-outcome="succeeded">
          Проект создан. Выберите его в списке выше.
        </p>
      ) : null}
      {outcome && outcome.state === 'duplicate' ? (
        <p className="v4-row__meta" role="status" aria-live="polite" data-outcome="duplicate">
          Такой проект уже создавался — новый не добавлен.
        </p>
      ) : null}
      {outcome && outcome.state === 'failed' ? (
        <p className="v4-row__meta" role="alert" data-outcome="failed">
          Не удалось создать проект: <code>{outcome.reason}</code>
        </p>
      ) : null}
    </form>
  )
}

/**
 * Project and subproject switcher.
 *
 * Switching context is a server-owned decision in the core — it invalidates
 * pending confirmations — so this control reports the choice upward and never
 * changes what is displayed on its own.
 */
function ContextStrip({
  context,
  projects,
  demoData = false,
  onSelectProject,
  onSelectSubproject,
  onCreateProject,
  createProjectOutcome,
}) {
  const [creatingProject, setCreatingProject] = useState(false)
  const value = context && context.state === DataState.READY ? context.data : null
  // Only rendered while the form is closed: once open, the form's own
  // "Отмена" button is the sole way to close it -- two same-labelled buttons
  // (this one relabelled plus the form's) would be ambiguous to both a
  // screen reader and `getByRole`.
  const createProjectButton = onCreateProject && !creatingProject ? (
    <button type="button" className="v4-settings-button" onClick={() => setCreatingProject(true)} aria-expanded="false">
      + Новый проект
    </button>
  ) : null
  if (!value) {
    return (
      <div className="v4-context-strip">
        <ContextField label="Активный проект">—</ContextField>
        <span className="v4-pill v4-pill--warn">Контекст не загружен</span>
        {createProjectButton}
        {creatingProject ? (
          <CreateProjectForm
            onCreate={onCreateProject}
            outcome={createProjectOutcome}
            onDone={() => setCreatingProject(false)}
          />
        ) : null}
      </div>
    )
  }
  const options = (projects && projects.state === DataState.READY && projects.data) || { projects: [], subprojects: [] }
  return (
    <div className="v4-context-strip">
      <div className="v4-context-field">
        <span className="v4-context-field__label">Активный проект</span>
        <select
          className="v4-switcher"
          aria-label="Активный проект"
          value={value.project_id || ''}
          onChange={event => onSelectProject && onSelectProject(event.target.value)}
          disabled={!onSelectProject || !(options.projects || []).length}
        >
          {(options.projects || []).map(project => (
            <option key={project.id} value={project.id}>
              {project.name || project.id}
            </option>
          ))}
        </select>
      </div>

      <div className="v4-context-field">
        <span className="v4-context-field__label">Подпроект</span>
        <select
          className="v4-switcher"
          aria-label="Подпроект"
          value={value.subproject_id || ''}
          onChange={event => onSelectSubproject && onSelectSubproject(event.target.value || null)}
          disabled={!onSelectSubproject}
        >
          <option value="">Весь проект</option>
          {(options.subprojects || []).map(subproject => (
            <option key={subproject.id} value={subproject.id}>
              {subproject.name || subproject.id}
            </option>
          ))}
        </select>
      </div>

      <ContextField label="Период">{value.period || '—'}</ContextField>
      <ContextField label="Цель">{value.goal || '—'}</ContextField>
      {/* Three states, not two. `null` means the server has not told us
          whether the workspace is paused, and rendering that as "Активен"
          would assert the one thing we cannot confirm. */}
      {value.paused === true ? (
        <span className="v4-pill v4-pill--danger">Работа остановлена</span>
      ) : value.paused === false ? (
        <span className="v4-pill v4-pill--ok">Активен</span>
      ) : (
        <span className="v4-pill v4-pill--warn">Статус неизвестен</span>
      )}

      {/* One compact, honest signal for the whole screen, replacing a large
          banner repeated in every card -- appears only when at least one
          envelope actually visible right now carries isTestOnly=true.
          Real partial/unavailable/error states are unaffected: those stay
          exactly as visible as before, on the card that has them. */}
      {demoData ? <span className="v4-pill v4-pill--demo">Демо-данные · не боевые показатели</span> : null}

      {/* No settings screen exists yet in this SPA -- disabled and says so,
          the same honesty a Decisions button uses when a capability is not
          actually available, rather than a button that looks live and does
          nothing when clicked. */}
      <button
        type="button"
        className="v4-settings-button"
        disabled
        title="Настройки проекта пока не подключены"
        aria-label="Настройки проекта"
      >
        <span aria-hidden="true">⚙</span> Настройки
      </button>

      {createProjectButton}
      {creatingProject ? (
        <CreateProjectForm
          onCreate={onCreateProject}
          outcome={createProjectOutcome}
          onDone={() => setCreatingProject(false)}
        />
      ) : null}
    </div>
  )
}

export default function Shell({
  initialSection = 'today',
  context = null,
  projects = null,
  badges = {},
  demoData = false,
  onSelectProject = null,
  onSelectSubproject = null,
  onCreateProject = null,
  createProjectOutcome = null,
  children,
}) {
  const [section, setSection] = useState(() => (SECTION_IDS.has(initialSection) ? initialSection : 'today'))
  const current = useMemo(() => SECTIONS.find(item => item.id === section) || SECTIONS[0], [section])

  return (
    <div className="v4-app" data-section={section}>
      <a className="v4-skip-link" href="#v4-main">
        Перейти к содержимому
      </a>

      <aside className="v4-sidebar">
        <div className="v4-brand">
          <span className="v4-brand__mark" aria-hidden="true" />
          <span>UBT OS</span>
        </div>
        <nav aria-label="Разделы">
          <ul className="v4-nav">
            {SECTIONS.map(item => (
              <li key={item.id}>
                <button
                  type="button"
                  className="v4-nav__item"
                  onClick={() => setSection(item.id)}
                  aria-current={section === item.id ? 'page' : undefined}
                >
                  <NavIcon id={item.id} />
                  <span>{item.label}</span>
                  {badges[item.id] ? <span className="v4-nav__badge">{badges[item.id]}</span> : null}
                </button>
              </li>
            ))}
          </ul>
        </nav>
      </aside>

      <div>
        <ContextStrip
          context={context}
          projects={projects}
          demoData={demoData}
          onSelectProject={onSelectProject}
          onSelectSubproject={onSelectSubproject}
          onCreateProject={onCreateProject}
          createProjectOutcome={createProjectOutcome}
        />
        <main id="v4-main" className="v4-main" tabIndex={-1} aria-label={current.label}>
          {/* The orchestrator brief already carries its own heading and
              status right at the top of the page -- a second, taller page
              title above it would just push the actual content down for no
              reason. Every other section keeps it unchanged. */}
          {current.id !== 'today' ? (
            <header className="v4-page-header" data-section-id={current.id}>
              <div>
                <p className="v4-page-header__eyebrow">UBT OS <span aria-hidden="true">/</span> {current.id}</p>
                <h1 className="v4-page-header__title">{current.label}</h1>
                <p className="v4-page-header__hint">{current.hint}</p>
              </div>
              <span className="v4-page-header__section-count" aria-label={`${SECTIONS.length} разделов`}>
                {String(SECTIONS.length).padStart(2, '0')} разделов
              </span>
            </header>
          ) : null}
          {typeof children === 'function' ? children(section) : children}
        </main>
      </div>
    </div>
  )
}
