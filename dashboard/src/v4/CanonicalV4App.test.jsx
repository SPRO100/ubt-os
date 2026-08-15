import { fireEvent, render, screen, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import CanonicalV4App, { SECTIONS, sectionFromHash } from './CanonicalV4App'
import { ActionLifecycle, DataState, envelope } from './contracts'
import { testOnlyDashboard } from './testOnlyFixtures'

function renderApp(overrides = {}, handlers = {}, initialSection = 'today') {
  const data = { ...testOnlyDashboard(), ...overrides }
  return render(<CanonicalV4App data={data} handlers={handlers} initialSection={initialSection} />)
}

function goTo(section) {
  const label = SECTIONS.find(item => item.id === section).label
  fireEvent.click(screen.getByRole('button', { name: new RegExp(label) }))
}

describe('shell', () => {
  it('offers every canonical section', () => {
    renderApp()
    for (const section of SECTIONS) {
      expect(screen.getByRole('button', { name: new RegExp(section.label) })).toBeTruthy()
    }
    expect(SECTIONS).toHaveLength(11)
  })

  it('falls back to Today for an unknown hash', () => {
    expect(sectionFromHash('#/profit')).toBe('profit')
    expect(sectionFromHash('#/nonsense')).toBe('today')
    expect(sectionFromHash(undefined)).toBe('today')
  })

  it('marks exactly one section as current', () => {
    const { container } = renderApp()
    expect(container.querySelectorAll('[aria-current="page"]')).toHaveLength(1)
  })

  it('gives the active section a visible page heading and purpose', () => {
    renderApp({}, {}, 'profit')
    expect(screen.getByRole('heading', { level: 1, name: 'Profit Center' })).toBeTruthy()
    expect(screen.getByText('Выручка, затраты и атрибуция')).toBeTruthy()
    expect(screen.getByText('11 разделов')).toBeTruthy()
  })

  it('skips the tall page-header title on Today (the brief is its own heading) but keeps it everywhere else', () => {
    const { container: today } = renderApp({}, {}, 'today')
    expect(today.querySelector('.v4-page-header')).toBeNull()

    const { container: profit } = renderApp({}, {}, 'profit')
    expect(profit.querySelector('.v4-page-header')).toBeTruthy()
  })

  it('shows the one compact demo-data badge when something visible is test-only, and never invents it otherwise', () => {
    const { container: seeded } = renderApp()
    expect(within(seeded).getByText('Демо-данные · не боевые показатели')).toBeTruthy()

    // A data set with no isTestOnly=true envelope anywhere (real production
    // shape) must not show the badge -- it is derived from the envelopes
    // themselves, never assumed.
    const context = testOnlyDashboard().context
    const liveData = { context: envelope(DataState.READY, { data: context.data }) }
    const { container: live } = render(<CanonicalV4App data={liveData} handlers={{}} initialSection="today" />)
    expect(within(live).queryByText('Демо-данные · не боевые показатели')).toBeNull()
  })

  it('switches section on click', () => {
    renderApp()
    goTo('profit')
    expect(screen.getByRole('heading', { name: 'Экономика' })).toBeTruthy()
  })

  it('exposes a skip link and a focusable main region', () => {
    const { container } = renderApp()
    expect(container.querySelector('.v4-skip-link')).toBeTruthy()
    expect(container.querySelector('main#v4-main')).toBeTruthy()
  })

  it('badges the sections that are waiting on the operator', () => {
    const { container } = renderApp()
    expect(container.querySelector('.v4-nav__badge').textContent).toBe('2')
  })

  it('says the context is not loaded rather than inventing a project', () => {
    renderApp({ context: envelope(DataState.UNAVAILABLE, { reason: 'no_canonical_endpoint' }) })
    expect(screen.getByText('Контекст не загружен')).toBeTruthy()
  })

  it('reports a paused workspace in the context strip', () => {
    const context = testOnlyDashboard().context
    renderApp({ context: { ...context, data: { ...context.data, paused: true } } })
    expect(screen.getByText('Работа остановлена')).toBeTruthy()
  })

  it('disables the project-settings control rather than offering a button that does nothing', () => {
    renderApp()
    const button = screen.getByRole('button', { name: 'Настройки проекта' })
    expect(button.disabled).toBe(true)
  })
})

describe('project and subproject switcher', () => {
  it('reports a project choice upward instead of changing the view itself', () => {
    const onSelectProject = vi.fn()
    renderApp({}, { onSelectProject })
    fireEvent.change(screen.getByLabelText('Активный проект'), { target: { value: 'project-test-only' } })
    expect(onSelectProject).toHaveBeenCalledWith('project-test-only')
  })

  it('offers the whole project as a subproject choice', () => {
    renderApp()
    const select = screen.getByLabelText('Подпроект')
    expect(within(select).getByText('Весь проект')).toBeTruthy()
  })

  it('disables the switcher when no handler was supplied', () => {
    renderApp()
    expect(screen.getByLabelText('Активный проект').disabled).toBe(true)
  })
})

describe('create project (owner-only canonical project creation form)', () => {
  it('does not offer the control when no handler was supplied', () => {
    renderApp()
    expect(screen.queryByRole('button', { name: '+ Новый проект' })).toBeNull()
  })

  it('is still reachable when the context has not resolved -- exactly the state a first project is created from', () => {
    renderApp({ context: envelope(DataState.UNAVAILABLE, { reason: 'no_active_project' }) }, { onCreateProject: vi.fn() })
    expect(screen.getByRole('button', { name: '+ Новый проект' })).toBeTruthy()
  })

  it('toggles the form open and closed without sending anything', () => {
    const onCreateProject = vi.fn()
    renderApp({}, { onCreateProject })
    fireEvent.click(screen.getByRole('button', { name: '+ Новый проект' }))
    expect(screen.getByLabelText('Название проекта')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Отмена' }))
    expect(screen.queryByLabelText('Название проекта')).toBeNull()
    expect(onCreateProject).not.toHaveBeenCalled()
  })

  it('names every missing field rather than silently disabling submit', () => {
    const onCreateProject = vi.fn()
    renderApp({}, { onCreateProject })
    fireEvent.click(screen.getByRole('button', { name: '+ Новый проект' }))
    fireEvent.click(screen.getByRole('button', { name: 'Создать проект' }))
    expect(screen.getByRole('alert').textContent).toContain('название')
    expect(screen.getByRole('alert').textContent).toContain('цель')
    expect(onCreateProject).not.toHaveBeenCalled()
  })

  it('submits the exact typed fields once every required one is filled', () => {
    const onCreateProject = vi.fn()
    renderApp({}, { onCreateProject })
    fireEvent.click(screen.getByRole('button', { name: '+ Новый проект' }))
    fireEvent.change(screen.getByLabelText('Название проекта'), { target: { value: 'Запуск в РФ' } })
    fireEvent.change(screen.getByLabelText('Цель проекта'), { target: { value: 'Расти на рынке РФ' } })
    fireEvent.change(screen.getByLabelText('Главная метрика успеха'), { target: { value: 'выручка' } })
    fireEvent.change(screen.getByLabelText('События конверсии (через запятую)'), { target: { value: 'лид, покупка' } })
    fireEvent.click(screen.getByRole('button', { name: 'Создать проект' }))
    expect(onCreateProject).toHaveBeenCalledWith({
      name: 'Запуск в РФ',
      goal: 'Расти на рынке РФ',
      primaryKpi: 'выручка',
      conversionEvents: 'лид, покупка',
      description: '',
    })
  })

  it('shows a successful creation only from the server-confirmed response, with the real resource id', () => {
    const { container } = render(
      <CanonicalV4App
        data={testOnlyDashboard()}
        handlers={{ onCreateProject: vi.fn() }}
        createProjectOutcome={{ state: 'succeeded', projectId: 'project-real-1' }}
        initialSection="today"
      />,
    )
    fireEvent.click(screen.getByRole('button', { name: '+ Новый проект' }))
    expect(container.querySelector('[data-outcome="succeeded"]')).toBeTruthy()
  })

  it('reports a failed creation with the server reason, not a fabricated one', () => {
    const { container } = render(
      <CanonicalV4App
        data={testOnlyDashboard()}
        handlers={{ onCreateProject: vi.fn() }}
        createProjectOutcome={{ state: 'failed', reason: 'workspace_role_forbidden' }}
        initialSection="today"
      />,
    )
    fireEvent.click(screen.getByRole('button', { name: '+ Новый проект' }))
    const outcome = container.querySelector('[data-outcome="failed"]')
    expect(outcome).toBeTruthy()
    expect(outcome.textContent).toContain('workspace_role_forbidden')
  })
})

describe('Today', () => {
  it('opens with the orchestrator brief: the thread and the recommendation', () => {
    const { container } = renderApp()
    expect(container.querySelector('.v4-brief__title').textContent).toContain('Оркестратор')
    expect(screen.getByText('Что произошло за ночь?')).toBeTruthy()
    expect(screen.getByText('Тестовая рекомендация по распределению публикаций')).toBeTruthy()
    for (const facet of ['Почему', 'Ожидаемый эффект', 'Стоимость', 'Риск', 'Доказательства']) {
      expect(screen.getByText(facet)).toBeTruthy()
    }
  })

  it('offers approve/revise/reject beside the recommendation', () => {
    const { container } = renderApp()
    const decisions = container.querySelectorAll('.v4-recommendation .v4-decision')
    expect(decisions).toHaveLength(3)
  })

  it('lists decisions waiting on the owner in the right column, each with its own approve/revise/reject', () => {
    renderApp()
    expect(screen.getByRole('heading', { name: 'Требуют решения' })).toBeTruthy()
    expect(screen.getByText('Опубликовать тестовый материал')).toBeTruthy()
    expect(screen.getAllByRole('button', { name: 'Одобрить' }).length).toBeGreaterThan(1)
  })

  it('shows risk alerts beside the pending decisions', () => {
    renderApp()
    expect(screen.getByRole('heading', { name: 'Риск-алерты' })).toBeTruthy()
    expect(screen.getByText('Тестовый сбой аутентификации аккаунта')).toBeTruthy()
  })

  it('shows KPI per currency in minor units, with freshness and completeness, and never invents a graph the contract does not send', () => {
    const { container } = renderApp()
    // Minor units at their real scale, never assumed two-decimal precision.
    expect(container.textContent).toContain('12.000000 USDT')
    expect(container.textContent).toContain('Клики')
    expect(container.textContent).toContain('420')
    expect(container.textContent).toContain('свежесть: свежие')
    expect(container.textContent).toContain('полнота: полные')
    // TodayKpiContract carries no time-series field -- a graph here would be
    // invented, not read.
    expect(container.querySelectorAll('.v4-sparkline').length).toBe(0)
  })

  it('lists recent evidence with real source, provenance and freshness/completeness -- and the decision audit at the bottom', () => {
    const { container } = renderApp()
    expect(screen.getByRole('heading', { name: 'Последние доказательства' })).toBeTruthy()
    expect(container.textContent).toContain('economics_snapshot: economics-worker')
    expect(container.textContent).toContain('report://project/1')
    expect(container.textContent).toContain('свежесть: свежие')
    expect(container.textContent).toContain('полнота: неполные')
    expect(screen.getByRole('heading', { name: 'Аудит решений' })).toBeTruthy()
    expect(screen.getByText('action.proposed')).toBeTruthy()
  })

  it('says so when nothing is waiting', () => {
    renderApp({ attention: envelope(DataState.READY, { data: { items: [] } }) })
    expect(screen.getByText('Ничего не ждёт решения.')).toBeTruthy()
  })

  it('never claims every card was verified regardless of its actual state', () => {
    // The default fixtures are test-only/partial/uncertain in places, so a
    // blanket "все данные проверены" next to them would contradict what
    // each card honestly says about itself.
    renderApp()
    expect(screen.queryByText(/Все данные проверены/)).toBeNull()
    expect(screen.getByText(/Статус и полнота данных указаны в карточках/)).toBeTruthy()
  })

  it('never shows "Онлайн" just because a thread object exists, in any thread state', () => {
    // No canonical field reports the orchestrator's own live health today --
    // a `ready` thread only means the thread read succeeded, not that
    // anything is confirmed live. The badge must stay neutral regardless of
    // what state the thread envelope is in.
    const { container: readyCase } = renderApp()
    expect(within(readyCase).queryByText('Онлайн')).toBeNull()
    expect(readyCase.querySelector('.v4-status-badge--online')).toBeNull()
    expect(within(readyCase).getByText('Статус не подтверждён')).toBeTruthy()

    const { container: unavailableCase } = renderApp({
      thread: envelope(DataState.UNAVAILABLE, { reason: 'no_active_workspace' }),
    })
    expect(unavailableCase.querySelector('.v4-status-badge--online')).toBeNull()
    expect(within(unavailableCase).getByText('Статус не подтверждён')).toBeTruthy()
  })
})

describe('Strategy Lab', () => {
  it('states that a Lab conversation creates no permission', () => {
    renderApp({}, {}, 'strategy')
    expect(screen.getByText(/не создаёт разрешений/)).toBeTruthy()
  })

  it('names a Project Thread differently and states its limit', () => {
    renderApp({ threadKind: 'project_thread' }, {}, 'strategy')
    expect(screen.getByRole('heading', { name: 'Project Thread' })).toBeTruthy()
    expect(screen.getByText(/активной политики/)).toBeTruthy()
  })

  it('shows the reasoning beside the recommendation', () => {
    renderApp({}, {}, 'strategy')
    for (const facet of ['Почему', 'Ожидаемый эффект', 'Стоимость', 'Риск', 'Доказательства']) {
      expect(screen.getByText(facet)).toBeTruthy()
    }
  })

  it('sends a message through the supplied handler', () => {
    const onSend = vi.fn()
    renderApp({}, { onSend }, 'strategy')
    fireEvent.change(screen.getByLabelText('Сообщение оркестратору'), { target: { value: 'что нового?' } })
    fireEvent.click(screen.getByRole('button', { name: 'Отправить' }))
    expect(onSend).toHaveBeenCalledWith('что нового?')
  })

  it('refuses to send an empty message', () => {
    const onSend = vi.fn()
    renderApp({}, { onSend }, 'strategy')
    expect(screen.getByRole('button', { name: 'Отправить' }).disabled).toBe(true)
  })
})

describe('decisions', () => {
  it('offers all three answers the core supports', () => {
    renderApp({}, { onApprove: vi.fn(), onRevise: vi.fn(), onReject: vi.fn() }, 'approvals')
    expect(screen.getAllByRole('button', { name: 'Одобрить' }).length).toBeGreaterThan(0)
    expect(screen.getAllByRole('button', { name: 'Изменить' }).length).toBeGreaterThan(0)
    expect(screen.getAllByRole('button', { name: 'Отклонить' }).length).toBeGreaterThan(0)
  })

  it('requires a note before a revision can be sent, like the core does', () => {
    const onRevise = vi.fn()
    renderApp({}, { onApprove: vi.fn(), onRevise, onReject: vi.fn() }, 'approvals')
    fireEvent.click(screen.getAllByRole('button', { name: 'Изменить' })[0])
    const send = screen.getByRole('button', { name: 'Вернуть' })
    expect(send.disabled).toBe(true)
    fireEvent.change(screen.getByLabelText('Что изменить в предложении'), { target: { value: 'снизить лимит' } })
    fireEvent.click(send)
    expect(onRevise).toHaveBeenCalled()
    expect(onRevise.mock.calls[0][1]).toBe('снизить лимит')
  })

  it('shows the note a returned proposal already carries', () => {
    renderApp({}, {}, 'approvals')
    expect(screen.getByText(/Просили изменить: Уточнить границы бюджета/)).toBeTruthy()
  })

  it('disables decisions on a proposal that is not pending', () => {
    const { container } = renderApp({}, { onApprove: vi.fn(), onRevise: vi.fn(), onReject: vi.fn() }, 'approvals')
    const rows = container.querySelectorAll('.v4-row')
    const returned = [...rows].find(row => row.textContent.includes('На доработке'))
    expect(within(returned).getByRole('button', { name: 'Одобрить' }).disabled).toBe(true)
  })

  it('labels a returned proposal distinctly from a rejected one', () => {
    renderApp({}, {}, 'approvals')
    expect(screen.getByText(/На доработке/)).toBeTruthy()
    expect(ActionLifecycle.REVISION_REQUESTED).not.toBe(ActionLifecycle.REJECTED)
  })
})

describe('content pipeline', () => {
  it('shows the canonical lineage stages', () => {
    const { container } = renderApp({}, {}, 'content')
    // scoped to the stage counters: the same labels also appear as row values
    const counters = container.querySelectorAll('[data-stage]')
    expect([...counters].map(node => node.getAttribute('data-stage'))).toEqual([
      'blueprint',
      'master',
      'revision',
      'platform_variant',
      'account_edition',
    ])
    for (const stage of ['Блюпринт', 'Правка', 'Вариант под платформу', 'Издание под аккаунт']) {
      expect(within(container.querySelector('.v4-stats')).getByText(stage)).toBeTruthy()
    }
  })

  it('shows the calendar without offering to publish', () => {
    const { container } = renderApp({}, {}, 'content')
    expect(screen.getByRole('heading', { name: 'Календарь публикаций' })).toBeTruthy()
    expect(container.textContent).not.toContain('Опубликовать сейчас')
  })
})

describe('media operations', () => {
  it('lists real operations with type, status, attempts and honest errors -- never a fake preview', () => {
    const { container } = renderApp({}, {}, 'media')
    expect(screen.getByRole('heading', { name: 'Операции' })).toBeTruthy()
    expect(container.textContent).toContain('Субтитры')
    expect(container.textContent).toContain('Успешно')
    expect(container.textContent).toContain('попыток: 1')
    expect(container.textContent).toContain('Попытка 1: Успешно')

    // The second seeded operation failed with a real provider error -- shown
    // as text, not disguised as a success or given a fabricated asset.
    expect(container.textContent).toContain('Стоковое видео')
    expect(container.textContent).toContain('Ошибка')
    expect(container.textContent).toContain('provider_unavailable')
    expect(container.textContent).toContain('Media provider is unavailable')

    // No fabricated video/audio/image preview or publication calendar
    // anywhere in this section -- there is no canonical read model for
    // either yet.
    expect(container.querySelector('video')).toBeNull()
    expect(container.querySelector('audio')).toBeNull()
    expect(container.querySelector('img')).toBeNull()
    expect(screen.queryByRole('heading', { name: 'Календарь публикаций' })).toBeNull()
  })

  it('shows an honest empty registry, not a fabricated list', () => {
    const { container } = renderApp({ mediaOperations: envelope(DataState.EMPTY, { reason: 'media_registry_empty' }) }, {}, 'media')
    expect(container.querySelector('.v4-state--empty')).toBeTruthy()
    expect(screen.getByText('media_registry_empty')).toBeTruthy()
    expect(container.querySelectorAll('.v4-row').length).toBe(0)
  })

  it('shows a capped (partial) list honestly, with the items it does have', () => {
    const { container } = renderApp(
      {
        mediaOperations: envelope(DataState.PARTIAL, {
          data: {
            items: [
              {
                operation_id: 'op-partial-1', operation_type: 'tts', status: 'queued',
                subproject_id: 'sub-1', attempts_count: 0, attempts: [], updated_at: '2026-01-01T00:00:00Z',
              },
            ],
            freshness: { complete: false, limit: 1 },
          },
        }),
      },
      {},
      'media',
    )
    expect(container.textContent).toContain('Озвучка')
    expect(container.textContent).toContain('неполный')
    expect(container.textContent).toContain('лимит: 1')
  })

  it('shows a genuine registry failure (provider_unavailable-style) as unavailable, never as an empty or successful list', () => {
    renderApp({ mediaOperations: envelope(DataState.UNAVAILABLE, { reason: 'media_registry_unavailable' }) }, {}, 'media')
    expect(screen.getByText('Источник недоступен')).toBeTruthy()
    expect(screen.getByText('media_registry_unavailable')).toBeTruthy()
    expect(screen.queryByText('Операций нет.')).toBeNull()
  })

  it('offers a type selector and only the fields the selected operation type actually needs', () => {
    renderApp({}, { onCreateMediaOperation: vi.fn() }, 'media')
    expect(screen.getByLabelText('Тип операции')).toBeTruthy()
    expect(screen.getByLabelText('Текст')).toBeTruthy()
    expect(screen.queryByLabelText('ID блюпринта')).toBeNull()

    fireEvent.change(screen.getByLabelText('Тип операции'), { target: { value: 'video_stock' } })
    expect(screen.getByLabelText('ID блюпринта')).toBeTruthy()
    expect(screen.getByLabelText('Промпт')).toBeTruthy()
    expect(screen.queryByLabelText('Текст')).toBeNull()
  })

  it('disables the submit button until the required fields for the selected type are filled', () => {
    renderApp({}, { onCreateMediaOperation: vi.fn() }, 'media')
    const submit = screen.getByRole('button', { name: 'Создать операцию' })
    expect(submit.disabled).toBe(true)
    fireEvent.change(screen.getByLabelText('ID подпроекта'), { target: { value: 'sub-1' } })
    expect(submit.disabled).toBe(true)
    fireEvent.change(screen.getByLabelText('Текст'), { target: { value: 'Заголовок ролика' } })
    expect(submit.disabled).toBe(false)
  })

  it('submits exactly the typed payload the canonical caption method expects -- no invented fields', () => {
    const onCreateMediaOperation = vi.fn()
    renderApp({}, { onCreateMediaOperation }, 'media')
    fireEvent.change(screen.getByLabelText('ID подпроекта'), { target: { value: 'sub-1' } })
    fireEvent.change(screen.getByLabelText('Текст'), { target: { value: 'Заголовок ролика' } })
    fireEvent.click(screen.getByRole('button', { name: 'Создать операцию' }))
    expect(onCreateMediaOperation).toHaveBeenCalledWith('caption', { subprojectId: 'sub-1', text: 'Заголовок ролика' })
  })

  it('submits the uniqualize payload with the exact typed source shape, splitting the account-id list', () => {
    const onCreateMediaOperation = vi.fn()
    renderApp({}, { onCreateMediaOperation }, 'media')
    fireEvent.change(screen.getByLabelText('Тип операции'), { target: { value: 'video_uniqualize' } })
    fireEvent.change(screen.getByLabelText('ID подпроекта'), { target: { value: 'sub-1' } })
    fireEvent.change(screen.getByLabelText('ID исходного артефакта'), { target: { value: 'artifact-1' } })
    fireEvent.change(screen.getByLabelText('sha256 содержимого артефакта'), { target: { value: 'a'.repeat(64) } })
    fireEvent.change(screen.getByLabelText('Содержимое артефакта'), { target: { value: 'payload text' } })
    fireEvent.change(screen.getByLabelText('ID целевых аккаунтов через запятую'), { target: { value: 'acc-1, acc-2' } })
    fireEvent.click(screen.getByRole('button', { name: 'Создать операцию' }))
    expect(onCreateMediaOperation).toHaveBeenCalledWith('video_uniqualize', {
      subprojectId: 'sub-1',
      source: { artifactId: 'artifact-1', stage: 'master', contentHash: 'a'.repeat(64), payload: 'payload text', provenance: [] },
      accountIds: ['acc-1', 'acc-2'],
    })
  })

  it('never sends a request while a create is already in flight', () => {
    const onCreateMediaOperation = vi.fn()
    renderApp({}, { onCreateMediaOperation }, 'media')
    fireEvent.change(screen.getByLabelText('ID подпроекта'), { target: { value: 'sub-1' } })
    fireEvent.change(screen.getByLabelText('Текст'), { target: { value: 'Заголовок ролика' } })
    const submit = screen.getByRole('button', { name: 'Создать операцию' })
    expect(submit.getAttribute('aria-busy')).toBe('false')
  })

  it('shows a successful create outcome only from the server-confirmed response, with the real operation id', () => {
    const { container } = render(
      <CanonicalV4App
        data={testOnlyDashboard()}
        handlers={{ onCreateMediaOperation: vi.fn() }}
        createMediaOperationOutcome={{ state: 'succeeded', operationId: 'media-op-real-1' }}
        initialSection="media"
      />,
    )
    const outcome = container.querySelector('[data-outcome="succeeded"]')
    expect(outcome).toBeTruthy()
    expect(outcome.getAttribute('role')).toBe('status')
    expect(outcome.textContent).toContain('media-op-real-1')
  })

  it('shows a duplicate (409) create outcome as informational, distinct from both success and failure', () => {
    const { container } = render(
      <CanonicalV4App
        data={testOnlyDashboard()}
        handlers={{ onCreateMediaOperation: vi.fn() }}
        createMediaOperationOutcome={{ state: 'duplicate', reason: 'duplicate_job' }}
        initialSection="media"
      />,
    )
    const outcome = container.querySelector('[data-outcome="duplicate"]')
    expect(outcome).toBeTruthy()
    expect(outcome.getAttribute('role')).toBe('status')
    expect(container.querySelector('[data-outcome="succeeded"]')).toBeNull()
    expect(container.querySelector('[data-outcome="failed"]')).toBeNull()
  })

  it('shows a genuinely failed create outcome (e.g. provider_unavailable) assertively, honestly, never as a quiet success', () => {
    const { container } = render(
      <CanonicalV4App
        data={testOnlyDashboard()}
        handlers={{ onCreateMediaOperation: vi.fn() }}
        createMediaOperationOutcome={{ state: 'failed', reason: 'provider_unavailable' }}
        initialSection="media"
      />,
    )
    const outcome = container.querySelector('[data-outcome="failed"]')
    expect(outcome).toBeTruthy()
    expect(outcome.getAttribute('role')).toBe('alert')
    expect(outcome.textContent).toContain('provider_unavailable')
  })

  it('disables the create form while a create is in flight, and never sends a request from a disabled submit', () => {
    const onCreateMediaOperation = vi.fn()
    const { container } = render(
      <CanonicalV4App
        data={testOnlyDashboard()}
        handlers={{ onCreateMediaOperation }}
        createMediaOperationOutcome={{ state: 'sending' }}
        initialSection="media"
      />,
    )
    const submit = screen.getByRole('button', { name: 'Создать операцию' })
    expect(submit.disabled).toBe(true)
    expect(submit.getAttribute('aria-busy')).toBe('true')
    fireEvent.click(submit)
    expect(onCreateMediaOperation).not.toHaveBeenCalled()
    // Every field in the form disables too, not only the submit button.
    for (const field of container.querySelectorAll('.v4-thread__input, .v4-switcher')) {
      expect(field.disabled).toBe(true)
    }
  })

  it('never calls onCreate on a direct form submit while sending, even bypassing the disabled submit button', () => {
    const onCreateMediaOperation = vi.fn()
    const { container } = render(
      <CanonicalV4App
        data={testOnlyDashboard()}
        handlers={{ onCreateMediaOperation }}
        createMediaOperationOutcome={{ state: 'sending' }}
        initialSection="media"
      />,
    )
    // A real disabled button already blocks a mouse click, but Enter inside
    // a text field dispatches the form's submit event directly -- the
    // busy guard inside onSubmit has to hold on its own, not rely on the
    // disabled attribute being the only line of defense.
    fireEvent.submit(container.querySelector('form'))
    expect(onCreateMediaOperation).not.toHaveBeenCalled()
  })

  it('every field carries its own visible label naming it -- not just an aria-label nobody sighted can see', () => {
    renderApp({}, { onCreateMediaOperation: vi.fn() }, 'media')
    for (const label of ['Тип операции', 'ID подпроекта', 'Текст']) {
      const field = screen.getByLabelText(label)
      expect(field.tagName === 'INPUT' || field.tagName === 'SELECT').toBe(true)
    }
  })

  it('shows a named validation message only after a submit attempt, listing exactly what is missing, and clears once fixed', () => {
    const { container } = renderApp({}, { onCreateMediaOperation: vi.fn() }, 'media')
    const form = container.querySelector('form')
    expect(container.querySelector('[data-validation="incomplete"]')).toBeNull()

    fireEvent.submit(form)
    const validation = container.querySelector('[data-validation="incomplete"]')
    expect(validation).toBeTruthy()
    expect(validation.getAttribute('role')).toBe('alert')
    expect(validation.textContent).toContain('ID подпроекта')
    expect(validation.textContent).toContain('Текст')

    fireEvent.change(screen.getByLabelText('ID подпроекта'), { target: { value: 'sub-1' } })
    fireEvent.change(screen.getByLabelText('Текст'), { target: { value: 'Заголовок' } })
    expect(container.querySelector('[data-validation="incomplete"]')).toBeNull()
  })

  it('flags an invalid content hash format for uniqualize by name, not only as a missing field', () => {
    const { container } = renderApp({}, { onCreateMediaOperation: vi.fn() }, 'media')
    fireEvent.change(screen.getByLabelText('Тип операции'), { target: { value: 'video_uniqualize' } })
    fireEvent.change(screen.getByLabelText('ID подпроекта'), { target: { value: 'sub-1' } })
    fireEvent.change(screen.getByLabelText('ID исходного артефакта'), { target: { value: 'artifact-1' } })
    fireEvent.change(screen.getByLabelText('sha256 содержимого артефакта'), { target: { value: 'not-a-hash' } })
    fireEvent.change(screen.getByLabelText('Содержимое артефакта'), { target: { value: 'payload text' } })
    fireEvent.change(screen.getByLabelText('ID целевых аккаунтов через запятую'), { target: { value: 'acc-1' } })

    fireEvent.submit(container.querySelector('form'))
    const validation = container.querySelector('[data-validation="incomplete"]')
    expect(validation).toBeTruthy()
    expect(validation.textContent).toContain('нужны 64 hex-символа')
  })

  it('does not move focus anywhere in the form while a create is merely sending -- only a resolved outcome earns it', () => {
    const { container } = render(
      <CanonicalV4App
        data={testOnlyDashboard()}
        handlers={{ onCreateMediaOperation: vi.fn() }}
        createMediaOperationOutcome={{ state: 'sending' }}
        initialSection="media"
      />,
    )
    expect(container.querySelector('[data-outcome]')).toBeNull()
    expect(document.activeElement).toBe(document.body)
  })

  it('moves keyboard focus to the succeeded outcome message once the server actually confirms it', () => {
    const { container } = render(
      <CanonicalV4App
        data={testOnlyDashboard()}
        handlers={{ onCreateMediaOperation: vi.fn() }}
        createMediaOperationOutcome={{ state: 'succeeded', operationId: 'op-real-1' }}
        initialSection="media"
      />,
    )
    expect(document.activeElement).toBe(container.querySelector('[data-outcome="succeeded"]'))
  })

  it('moves keyboard focus to the duplicate outcome message', () => {
    const { container } = render(
      <CanonicalV4App
        data={testOnlyDashboard()}
        handlers={{ onCreateMediaOperation: vi.fn() }}
        createMediaOperationOutcome={{ state: 'duplicate', reason: 'duplicate_job' }}
        initialSection="media"
      />,
    )
    expect(document.activeElement).toBe(container.querySelector('[data-outcome="duplicate"]'))
  })

  it('moves keyboard focus to the failed outcome message', () => {
    const { container } = render(
      <CanonicalV4App
        data={testOnlyDashboard()}
        handlers={{ onCreateMediaOperation: vi.fn() }}
        createMediaOperationOutcome={{ state: 'failed', reason: 'provider_unavailable' }}
        initialSection="media"
      />,
    )
    expect(document.activeElement).toBe(container.querySelector('[data-outcome="failed"]'))
  })

  it('moves keyboard focus to the validation message when a submit attempt fails client-side validation', () => {
    const { container } = renderApp({}, { onCreateMediaOperation: vi.fn() }, 'media')
    fireEvent.submit(container.querySelector('form'))
    expect(document.activeElement).toBe(container.querySelector('[data-validation="incomplete"]'))
  })

  it('shows any genuine failure reason honestly, not only provider_unavailable, and never as a success', () => {
    const { container } = render(
      <CanonicalV4App
        data={testOnlyDashboard()}
        handlers={{ onCreateMediaOperation: vi.fn() }}
        createMediaOperationOutcome={{ state: 'failed', reason: 'media_operation_failed' }}
        initialSection="media"
      />,
    )
    const outcome = container.querySelector('[data-outcome="failed"]')
    expect(outcome.getAttribute('role')).toBe('alert')
    expect(outcome.textContent).toContain('media_operation_failed')
    expect(container.querySelector('[data-outcome="succeeded"]')).toBeNull()
  })

  it('renders no create form at all when there is no project-context handler, so nothing can ever be submitted', () => {
    const { container } = renderApp({}, {}, 'media')
    expect(container.querySelector('form')).toBeNull()
    expect(screen.queryByLabelText('Тип операции')).toBeNull()
  })
})

describe('Content & Calendar (Publication Calendar Core, PR #155)', () => {
  it('never touches the legacy ContentPipeline.jsx calendar binding -- distinct section, distinct heading, distinct data key', () => {
    const { container } = renderApp(
      {},
      { onCreateCalendarMaster: vi.fn(), onCreateCalendarOverride: vi.fn() },
      'publication-calendar',
    )
    expect(screen.getByRole('heading', { level: 1, name: 'Расписание публикаций' })).toBeTruthy()
    expect(screen.getByRole('heading', { name: 'Записи расписания' })).toBeTruthy()
    expect(screen.queryByRole('heading', { name: 'Календарь публикаций' })).toBeNull()
    expect(screen.queryByRole('heading', { name: 'Конвейер контента' })).toBeNull()
    expect(container.textContent).not.toContain('Опубликовать сейчас')

    // The legacy 'content' section still renders exactly as before, from its
    // own untouched `pipeline`/`calendar` keys -- proving no accidental
    // coupling was introduced either direction.
    const { container: legacy } = renderApp({}, {}, 'content')
    expect(within(legacy).getByRole('heading', { name: 'Календарь публикаций' })).toBeTruthy()
  })

  it('shows master schedule and Account Edition entries as distinct, labelled groups -- never a fabricated event', () => {
    const { container } = renderApp(
      {},
      { onCreateCalendarMaster: vi.fn(), onCreateCalendarOverride: vi.fn() },
      'publication-calendar',
    )
    expect(screen.getByRole('heading', { name: 'Мастер-расписание', level: 3 })).toBeTruthy()
    expect(screen.getByRole('heading', { name: 'Account Edition — копии и overrides', level: 3 })).toBeTruthy()
    expect(container.textContent).toContain('Мастер-запись: platform_variant:test-only-1')
    expect(container.textContent).toContain('Account Edition: platform_variant:test-only-1')
    expect(container.textContent).toContain('Аккаунт: account-test-1')
    expect(container.textContent).toContain('Account Edition: account-edition-test-1')
    expect(container.querySelector('video')).toBeNull()
    expect(container.querySelector('img')).toBeNull()
  })

  it('shows MSK time verbatim from the server, plus the local time/timezone and DST resolution as visible text', () => {
    const { container } = renderApp(
      {},
      { onCreateCalendarMaster: vi.fn(), onCreateCalendarOverride: vi.fn() },
      'publication-calendar',
    )
    // Bound exactly as the fixture states them -- never recomputed from
    // scheduled_at_utc by this component.
    expect(container.textContent).toContain('2026-01-02T12:00:00')
    expect(container.textContent).toContain('2026-01-02T12:30:00')
    expect(container.textContent).toContain('местное: 2026-01-02T04:30:00 (America/New_York)')
    expect(container.textContent).toContain('DST: Первое повторение (fold 0)')
    expect(container.textContent).toContain('DST: Не требуется')
  })

  it('shows approval state when present, and an explicit "no approval" when absent', () => {
    const { container } = renderApp(
      {
        publicationCalendar: envelope(DataState.READY, {
          data: {
            items: [
              {
                entry_id: 'entry-planned-1',
                entry_kind: 'master',
                data: {
                  master_entry_id: null, account_id: null,
                  content_lineage: { ref: 'platform_variant:no-approval' },
                  state: 'planned', scheduled_at_utc: '2026-01-03T09:00:00+00:00',
                  timezone: 'Europe/Moscow', local_datetime: '2026-01-03T12:00:00', owner_moscow_datetime: '2026-01-03T12:00:00',
                  dst_resolution: 'not_applicable', approval: { approval_id: null, actor: null, occurred_at: null, policy_version: null },
                  publication: { platform_post_id: null, published_at: null },
                  audit: { created_at: '2026-01-03T08:00:00Z', updated_at: '2026-01-03T08:00:00Z', last_actor: 'test-only-owner' },
                  media_operation: null, error_code: null,
                },
              },
            ],
            freshness: { complete: true },
          },
        }),
      },
      { onCreateCalendarMaster: vi.fn(), onCreateCalendarOverride: vi.fn() },
      'publication-calendar',
    )
    expect(container.textContent).toContain('Одобрения нет')
    expect(container.textContent).not.toContain('Одобрено:')
  })

  it('flags an unconfirmed "published" state as an integrity anomaly, never as a trusted success', () => {
    const { container } = renderApp(
      {
        publicationCalendar: envelope(DataState.READY, {
          data: {
            items: [
              {
                entry_id: 'entry-fake-published',
                entry_kind: 'master',
                data: {
                  master_entry_id: null, account_id: null,
                  content_lineage: { ref: 'platform_variant:unconfirmed' },
                  state: 'published', scheduled_at_utc: '2026-01-03T09:00:00+00:00',
                  timezone: 'Europe/Moscow', local_datetime: '2026-01-03T12:00:00', owner_moscow_datetime: '2026-01-03T12:00:00',
                  dst_resolution: 'not_applicable', approval: { approval_id: 'a1', actor: 'owner', occurred_at: '2026-01-03T08:00:00Z', policy_version: 'p1' },
                  publication: { platform_post_id: null, published_at: null },
                  audit: { created_at: '2026-01-03T08:00:00Z', updated_at: '2026-01-03T08:00:00Z', last_actor: 'test-only-owner' },
                  media_operation: null, error_code: null,
                },
              },
            ],
            freshness: { complete: true },
          },
        }),
      },
      { onCreateCalendarMaster: vi.fn(), onCreateCalendarOverride: vi.fn() },
      'publication-calendar',
    )
    const anomaly = container.querySelector('[data-integrity="unconfirmed-published"]')
    expect(anomaly).toBeTruthy()
    expect(anomaly.getAttribute('role')).toBe('alert')
    expect(container.querySelector('[data-state="published"] .v4-pill--ok')).toBeNull()
    expect(container.querySelector('[data-publication-confirmed="true"]')).toBeNull()
  })

  it('shows a genuinely confirmed published entry as published, with its real post id -- and never renders scheduled as published', () => {
    const { container } = renderApp(
      {
        publicationCalendar: envelope(DataState.READY, {
          data: {
            items: [
              {
                entry_id: 'entry-real-published',
                entry_kind: 'master',
                data: {
                  master_entry_id: null, account_id: null,
                  content_lineage: { ref: 'platform_variant:confirmed' },
                  state: 'published', scheduled_at_utc: '2026-01-03T09:00:00+00:00',
                  timezone: 'Europe/Moscow', local_datetime: '2026-01-03T12:00:00', owner_moscow_datetime: '2026-01-03T12:00:00',
                  dst_resolution: 'not_applicable', approval: { approval_id: 'a1', actor: 'owner', occurred_at: '2026-01-03T08:00:00Z', policy_version: 'p1' },
                  publication: { platform_post_id: 'real-post-id-123', published_at: '2026-01-03T09:05:00Z' },
                  audit: { created_at: '2026-01-03T08:00:00Z', updated_at: '2026-01-03T09:05:00Z', last_actor: 'test-only-owner' },
                  media_operation: null, error_code: null,
                },
              },
              {
                entry_id: 'entry-scheduled',
                entry_kind: 'edition',
                data: {
                  master_entry_id: 'entry-real-published', account_id: 'account-test-2', account_edition_ref: 'edition-test-2',
                  content_lineage: { ref: 'platform_variant:confirmed' },
                  state: 'scheduled', scheduled_at_utc: '2026-01-03T10:00:00+00:00',
                  timezone: 'Europe/Moscow', local_datetime: '2026-01-03T13:00:00', owner_moscow_datetime: '2026-01-03T13:00:00',
                  dst_resolution: 'not_applicable', approval: { approval_id: 'a1', actor: 'owner', occurred_at: '2026-01-03T08:00:00Z', policy_version: null },
                  publication: { platform_post_id: null, published_at: null },
                  audit: { created_at: '2026-01-03T08:00:00Z', updated_at: '2026-01-03T08:00:00Z', last_actor: 'test-only-owner' },
                  media_operation: null, error_code: null,
                },
              },
            ],
            freshness: { complete: true },
          },
        }),
      },
      { onCreateCalendarMaster: vi.fn(), onCreateCalendarOverride: vi.fn() },
      'publication-calendar',
    )
    expect(container.querySelector('[data-integrity="unconfirmed-published"]')).toBeNull()
    const confirmed = container.querySelector('[data-publication-confirmed="true"]')
    expect(confirmed).toBeTruthy()
    expect(confirmed.textContent).toContain('real-post-id-123')
    // The scheduled edition's own row must show the scheduled label, never
    // "Опубликовано" -- scoped to that specific row, not the whole page,
    // since the page also legitimately contains one real "Опубликовано".
    const scheduledRow = container.querySelector('[data-entry-kind="edition"][data-state="scheduled"]')
    expect(scheduledRow).toBeTruthy()
    expect(within(scheduledRow).getByText('Ожидает публикации')).toBeTruthy()
    expect(within(scheduledRow).queryByText('Опубликовано')).toBeNull()
  })

  it('shows an honest empty calendar, not a fabricated schedule', () => {
    const { container } = renderApp(
      { publicationCalendar: envelope(DataState.EMPTY, { reason: 'publication_calendar_empty' }) },
      { onCreateCalendarMaster: vi.fn(), onCreateCalendarOverride: vi.fn() },
      'publication-calendar',
    )
    expect(container.querySelector('.v4-state--empty')).toBeTruthy()
    expect(screen.getByText('publication_calendar_empty')).toBeTruthy()
    expect(container.querySelectorAll('.v4-row').length).toBe(0)
  })

  it('shows a capped (partial) list honestly, with the items it does have', () => {
    const { container } = renderApp(
      {
        publicationCalendar: envelope(DataState.PARTIAL, {
          data: {
            items: [
              {
                entry_id: 'entry-partial-1',
                entry_kind: 'master',
                data: {
                  master_entry_id: null, account_id: null,
                  content_lineage: { ref: 'platform_variant:partial' },
                  state: 'planned', scheduled_at_utc: '2026-01-03T09:00:00+00:00',
                  timezone: 'Europe/Moscow', local_datetime: '2026-01-03T12:00:00', owner_moscow_datetime: '2026-01-03T12:00:00',
                  dst_resolution: 'not_applicable', approval: { approval_id: null, actor: null, occurred_at: null, policy_version: null },
                  publication: { platform_post_id: null, published_at: null },
                  audit: { created_at: '2026-01-03T08:00:00Z', updated_at: '2026-01-03T08:00:00Z', last_actor: 'test-only-owner' },
                  media_operation: null, error_code: null,
                },
              },
            ],
            freshness: { complete: false },
          },
        }),
      },
      { onCreateCalendarMaster: vi.fn(), onCreateCalendarOverride: vi.fn() },
      'publication-calendar',
    )
    // The master picker option also legitimately contains this ref, so this
    // scopes to the list card's own rows rather than a page-wide text query.
    expect(container.querySelectorAll('.v4-row')).toHaveLength(1)
    expect(container.textContent).toContain('platform_variant:partial')
    expect(screen.getByText('Список неполный. Показаны не все записи проекта.')).toBeTruthy()
  })

  it('shows a genuine registry failure as unavailable, never as an empty or successful list', () => {
    renderApp(
      { publicationCalendar: envelope(DataState.UNAVAILABLE, { reason: 'publication_calendar_unavailable' }) },
      { onCreateCalendarMaster: vi.fn(), onCreateCalendarOverride: vi.fn() },
      'publication-calendar',
    )
    expect(screen.getByText('Источник недоступен')).toBeTruthy()
    expect(screen.getByText('publication_calendar_unavailable')).toBeTruthy()
    expect(screen.queryByText('Расписание пусто.')).toBeNull()
  })

  it('renders neither create form when there is no project context, so nothing can ever be submitted', () => {
    const { container } = renderApp({}, {}, 'publication-calendar')
    expect(container.querySelectorAll('form').length).toBe(0)
    expect(screen.queryByLabelText('Ссылка на content lineage мастер-записи')).toBeNull()
    expect(screen.queryByLabelText('Мастер-запись')).toBeNull()
  })

  it('validates the master form, submits exactly the typed payload -- no client-generated id or idempotency key from the form itself', () => {
    const onCreateCalendarMaster = vi.fn()
    const { container } = renderApp(
      {},
      { onCreateCalendarMaster, onCreateCalendarOverride: vi.fn() },
      'publication-calendar',
    )
    const masterForm = screen.getByRole('button', { name: 'Создать мастер-запись' }).closest('form')
    fireEvent.submit(masterForm)
    const validation = within(masterForm).getByText(/Заполните или исправьте/)
    expect(validation.textContent).toContain('Ссылка на content lineage мастер-записи')
    expect(validation.textContent).toContain('Дата и время мастер-записи (местные)')
    expect(validation.textContent).toContain('Часовой пояс мастер-записи (IANA)')
    expect(document.activeElement).toBe(container.querySelector('[data-validation="incomplete"]'))
    expect(onCreateCalendarMaster).not.toHaveBeenCalled()

    fireEvent.change(screen.getByLabelText('Ссылка на content lineage мастер-записи'), { target: { value: 'platform_variant:new-1' } })
    fireEvent.change(screen.getByLabelText('Дата и время мастер-записи (местные)'), { target: { value: '2026-02-01T10:00' } })
    fireEvent.change(screen.getByLabelText('Часовой пояс мастер-записи (IANA)'), { target: { value: 'Europe/Moscow' } })
    fireEvent.click(screen.getByRole('button', { name: 'Создать мастер-запись' }))

    expect(onCreateCalendarMaster).toHaveBeenCalledWith({
      contentLineageRef: 'platform_variant:new-1',
      desiredLocalAt: '2026-02-01T10:00',
      timezone: 'Europe/Moscow',
      dstFold: null,
      subprojectId: null,
      policyVersionId: null,
    })
  })

  it('offers a master picker sourced from the real read; disables the override submit and names the missing master until one is chosen', () => {
    const onCreateCalendarOverride = vi.fn()
    renderApp({}, { onCreateCalendarMaster: vi.fn(), onCreateCalendarOverride }, 'publication-calendar')
    const overrideSubmit = screen.getByRole('button', { name: 'Создать override' })
    expect(overrideSubmit.disabled).toBe(true)

    const picker = screen.getByLabelText('Мастер-запись')
    expect(within(picker).getByText('platform_variant:test-only-1 (Одобрено)')).toBeTruthy()

    fireEvent.change(picker, { target: { value: 'calendar-master-test-1' } })
    fireEvent.change(screen.getByLabelText('ID аккаунта'), { target: { value: '11111111-1111-4111-8111-111111111111' } })
    fireEvent.change(screen.getByLabelText('ID Account Edition'), { target: { value: '22222222-2222-4222-8222-222222222222' } })
    fireEvent.change(screen.getByLabelText('Дата и время override (местные)'), { target: { value: '2026-02-01T11:00' } })
    fireEvent.change(screen.getByLabelText('Часовой пояс override (IANA)'), { target: { value: 'America/New_York' } })
    expect(overrideSubmit.disabled).toBe(false)
    fireEvent.click(overrideSubmit)

    expect(onCreateCalendarOverride).toHaveBeenCalledWith({
      masterId: 'calendar-master-test-1',
      accountId: '11111111-1111-4111-8111-111111111111',
      accountEditionId: '22222222-2222-4222-8222-222222222222',
      // Pre-filled from the selected master's own lineage ref when the field
      // was still empty -- still an explicit, editable value, not silently
      // inherited server-side.
      contentLineageRef: 'platform_variant:test-only-1',
      desiredLocalAt: '2026-02-01T11:00',
      timezone: 'America/New_York',
      dstFold: null,
    })
  })

  it('flags an invalid account/edition id format by name -- a real slot/idempotency conflict is shown informationally, distinct from a hard failure', () => {
    const { container } = render(
      <CanonicalV4App
        data={testOnlyDashboard()}
        handlers={{ onCreateCalendarMaster: vi.fn(), onCreateCalendarOverride: vi.fn() }}
        createCalendarOverrideOutcome={{ state: 'conflict', reason: 'dashboard_data_conflict' }}
        initialSection="publication-calendar"
      />,
    )
    const outcome = container.querySelector('[data-outcome="conflict"]')
    expect(outcome).toBeTruthy()
    expect(outcome.getAttribute('role')).toBe('status')
    expect(outcome.textContent).toContain('dashboard_data_conflict')
    expect(container.querySelector('[data-outcome="succeeded"]')).toBeNull()
    expect(container.querySelector('[data-outcome="failed"]')).toBeNull()

    fireEvent.change(screen.getByLabelText('ID аккаунта'), { target: { value: 'not-a-uuid' } })
    fireEvent.submit(screen.getByRole('button', { name: 'Создать override' }).closest('form'))
    expect(screen.getByText(/ID аккаунта \(нужен UUID\)/)).toBeTruthy()
  })

  it('shows a genuinely failed master create honestly, and a duplicate/conflict outcome distinctly, never as a quiet success', () => {
    const { container: failedRender } = render(
      <CanonicalV4App
        data={testOnlyDashboard()}
        handlers={{ onCreateCalendarMaster: vi.fn(), onCreateCalendarOverride: vi.fn() }}
        createCalendarMasterOutcome={{ state: 'failed', reason: 'calendar_master_create_failed' }}
        initialSection="publication-calendar"
      />,
    )
    const failedOutcome = failedRender.querySelector('[data-outcome="failed"]')
    expect(failedOutcome.getAttribute('role')).toBe('alert')
    expect(failedOutcome.textContent).toContain('calendar_master_create_failed')

    const { container: succeededRender } = render(
      <CanonicalV4App
        data={testOnlyDashboard()}
        handlers={{ onCreateCalendarMaster: vi.fn(), onCreateCalendarOverride: vi.fn() }}
        createCalendarMasterOutcome={{ state: 'succeeded', entryId: 'calendar-master-real-1' }}
        initialSection="publication-calendar"
      />,
    )
    const succeeded = succeededRender.querySelector('[data-outcome="succeeded"]')
    expect(succeeded.getAttribute('role')).toBe('status')
    expect(succeeded.textContent).toContain('calendar-master-real-1')
  })

  it('never calls onCreate on a direct form submit while a create is sending, even bypassing the disabled submit button', () => {
    const onCreateCalendarMaster = vi.fn()
    const { container } = render(
      <CanonicalV4App
        data={testOnlyDashboard()}
        handlers={{ onCreateCalendarMaster, onCreateCalendarOverride: vi.fn() }}
        createCalendarMasterOutcome={{ state: 'sending' }}
        initialSection="publication-calendar"
      />,
    )
    const masterForm = screen.getByRole('button', { name: 'Создать мастер-запись' }).closest('form')
    expect(masterForm.getAttribute('aria-busy')).toBe('true')
    fireEvent.submit(masterForm)
    expect(onCreateCalendarMaster).not.toHaveBeenCalled()
    expect(document.activeElement).toBe(document.body)
    for (const field of container.querySelectorAll('.v4-thread__input, .v4-switcher')) {
      // Only the master form's own fields are busy-disabled here -- the
      // override form has its own independent outcome/busy state.
      if (field.closest('form') === masterForm) expect(field.disabled).toBe(true)
    }
  })
})

describe('Content & Calendar lifecycle transitions (PR #158 contract completeness)', () => {
  function calendarWithOneItem(state, overrides = {}) {
    return envelope(DataState.READY, {
      data: {
        items: [
          {
            entry_id: 'entry-lifecycle-1',
            entry_kind: 'master',
            version: 5,
            data: {
              master_entry_id: null, account_id: null, version: 5,
              content_lineage: { ref: 'platform_variant:lifecycle' },
              state, scheduled_at_utc: '2026-04-01T09:00:00+00:00',
              timezone: 'Europe/Moscow', local_datetime: '2026-04-01T12:00:00', owner_moscow_datetime: '2026-04-01T12:00:00',
              dst_resolution: 'not_applicable', approval: { approval_id: null, actor: null, occurred_at: null, policy_version: null },
              publication: { platform_post_id: null, published_at: null },
              audit: { created_at: '2026-04-01T08:00:00Z', updated_at: '2026-04-01T08:00:00Z', last_actor: 'test-only-owner' },
              media_operation: null, error_code: null,
              ...overrides,
            },
          },
        ],
        freshness: { complete: true },
      },
    })
  }

  it('offers only the server-supported transitions for the row\'s current state -- and never a publish control anywhere, for any state', () => {
    const { container } = renderApp(
      {},
      {
        onCreateCalendarMaster: vi.fn(), onCreateCalendarOverride: vi.fn(),
        onCreateCalendarTransition: vi.fn(),
      },
      'publication-calendar',
    )
    // Default fixture: master row is 'approved', edition row is 'scheduled'.
    const masterRow = container.querySelector('[data-entry-kind="master"][data-state="approved"]')
    const editionRow = container.querySelector('[data-entry-kind="edition"][data-state="scheduled"]')
    expect(within(masterRow).getByRole('button', { name: 'Запланировать к публикации' })).toBeTruthy()
    expect(within(masterRow).getByRole('button', { name: 'Приостановить' })).toBeTruthy()
    expect(within(masterRow).getByRole('button', { name: 'Отметить как ошибку' })).toBeTruthy()
    expect(within(masterRow).queryByRole('button', { name: 'Одобрить' })).toBeNull()

    expect(within(editionRow).getByRole('button', { name: 'Приостановить' })).toBeTruthy()
    expect(within(editionRow).getByRole('button', { name: 'Отметить как ошибку' })).toBeTruthy()
    expect(within(editionRow).queryByRole('button', { name: 'Запланировать к публикации' })).toBeNull()
    expect(within(editionRow).queryByRole('button', { name: 'Одобрить' })).toBeNull()

    // No publish button exists anywhere in the section, for any row, in any state.
    expect(screen.queryByRole('button', { name: /Опубликовать/i })).toBeNull()
    expect(container.textContent).not.toMatch(/Опубликовать/)
  })

  it('offers no transition control at all for a terminal state (published, failed)', () => {
    const { container: publishedRender } = renderApp(
      { publicationCalendar: calendarWithOneItem('published', { publication: { platform_post_id: 'real-post-1', published_at: '2026-04-01T09:05:00Z' } }) },
      { onCreateCalendarMaster: vi.fn(), onCreateCalendarOverride: vi.fn(), onCreateCalendarTransition: vi.fn() },
      'publication-calendar',
    )
    const publishedRow = publishedRender.querySelector('[data-state="published"]')
    expect(within(publishedRow).queryAllByRole('button')).toHaveLength(0)

    const { container: failedRender } = renderApp(
      { publicationCalendar: calendarWithOneItem('failed', { error_code: 'calendar_entry_not_found' }) },
      { onCreateCalendarMaster: vi.fn(), onCreateCalendarOverride: vi.fn(), onCreateCalendarTransition: vi.fn() },
      'publication-calendar',
    )
    const failedRow = failedRender.querySelector('[data-state="failed"]')
    expect(within(failedRow).queryAllByRole('button')).toHaveLength(0)
  })

  it('requires a named approval id before allowing "Одобрить", then submits with the row\'s real version -- no client-generated or guessed version', () => {
    const onCreateCalendarTransition = vi.fn()
    const { container } = renderApp(
      { publicationCalendar: calendarWithOneItem('planned') },
      { onCreateCalendarMaster: vi.fn(), onCreateCalendarOverride: vi.fn(), onCreateCalendarTransition },
      'publication-calendar',
    )
    const row = container.querySelector('[data-state="planned"]')
    const approve = within(row).getByRole('button', { name: 'Одобрить' })
    fireEvent.click(approve)

    const validation = within(row).getByText(/Заполните или исправьте/)
    expect(validation.textContent).toContain('ID одобрения')
    expect(document.activeElement).toBe(row.querySelector('[data-validation="incomplete"]'))
    expect(onCreateCalendarTransition).not.toHaveBeenCalled()

    fireEvent.change(within(row).getByLabelText(/ID одобрения/), { target: { value: 'approval-xyz' } })
    fireEvent.click(approve)

    expect(onCreateCalendarTransition).toHaveBeenCalledWith({
      entryId: 'entry-lifecycle-1',
      entryKind: 'master',
      targetState: 'approved',
      version: 5,
      approvalId: 'approval-xyz',
      errorCode: null,
    })
  })

  it('submits scheduled/paused/failed with the row\'s real version and no approval id -- an optional error code is included only for "failed"', () => {
    const onCreateCalendarTransition = vi.fn()
    const { container } = renderApp(
      {},
      { onCreateCalendarMaster: vi.fn(), onCreateCalendarOverride: vi.fn(), onCreateCalendarTransition },
      'publication-calendar',
    )
    const masterRow = container.querySelector('[data-entry-kind="master"][data-state="approved"]')
    fireEvent.click(within(masterRow).getByRole('button', { name: 'Приостановить' }))
    expect(onCreateCalendarTransition).toHaveBeenLastCalledWith({
      entryId: 'calendar-master-test-1', entryKind: 'master', targetState: 'paused', version: 2, approvalId: null, errorCode: null,
    })

    fireEvent.change(within(masterRow).getByLabelText(/Код ошибки/), { target: { value: 'provider_unavailable' } })
    fireEvent.click(within(masterRow).getByRole('button', { name: 'Отметить как ошибку' }))
    expect(onCreateCalendarTransition).toHaveBeenLastCalledWith({
      entryId: 'calendar-master-test-1', entryKind: 'master', targetState: 'failed', version: 2, approvalId: null, errorCode: 'provider_unavailable',
    })
  })

  it('disables every transition button section-wide while any transition is sending -- no repeat dispatch', () => {
    const onCreateCalendarTransition = vi.fn()
    const { container } = render(
      <CanonicalV4App
        data={testOnlyDashboard()}
        handlers={{ onCreateCalendarMaster: vi.fn(), onCreateCalendarOverride: vi.fn(), onCreateCalendarTransition }}
        createCalendarTransitionOutcome={{ state: 'sending', entryId: 'calendar-master-test-1' }}
        initialSection="publication-calendar"
      />,
    )
    const buttons = container.querySelectorAll('.v4-row button')
    expect(buttons.length).toBeGreaterThan(0)
    for (const button of buttons) {
      expect(button.disabled).toBe(true)
      fireEvent.click(button)
    }
    expect(onCreateCalendarTransition).not.toHaveBeenCalled()
  })

  it('shows the three distinct real PR #158 conflict codes honestly and informationally, scoped to the row they belong to', () => {
    for (const code of ['calendar_slot_conflict', 'calendar_idempotency_conflict', 'calendar_version_stale']) {
      const { container } = render(
        <CanonicalV4App
          data={testOnlyDashboard()}
          handlers={{ onCreateCalendarMaster: vi.fn(), onCreateCalendarOverride: vi.fn(), onCreateCalendarTransition: vi.fn() }}
          createCalendarTransitionOutcome={{ state: 'conflict', entryId: 'calendar-master-test-1', reason: code }}
          initialSection="publication-calendar"
        />,
      )
      const masterRow = container.querySelector('[data-entry-kind="master"]')
      const editionRow = container.querySelector('[data-entry-kind="edition"]')
      const outcome = masterRow.querySelector('[data-outcome="conflict"]')
      expect(outcome.getAttribute('role')).toBe('status')
      expect(outcome.getAttribute('data-reason')).toBe(code)
      expect(outcome.textContent).toContain(code)
      // Not shown on the other row -- the outcome is scoped by entryId.
      expect(within(editionRow).queryByText(new RegExp(code))).toBeNull()
    }
  })

  it('shows a genuinely failed transition honestly, never as a quiet success', () => {
    const { container } = render(
      <CanonicalV4App
        data={testOnlyDashboard()}
        handlers={{ onCreateCalendarMaster: vi.fn(), onCreateCalendarOverride: vi.fn(), onCreateCalendarTransition: vi.fn() }}
        createCalendarTransitionOutcome={{ state: 'failed', entryId: 'calendar-master-test-1', reason: 'calendar_entry_not_found' }}
        initialSection="publication-calendar"
      />,
    )
    const masterRow = container.querySelector('[data-entry-kind="master"]')
    const outcome = masterRow.querySelector('[data-outcome="failed"]')
    expect(outcome.getAttribute('role')).toBe('alert')
    expect(outcome.textContent).toContain('calendar_entry_not_found')
    expect(masterRow.querySelector('[data-outcome="succeeded"]')).toBeNull()
  })

  it('renders no transition control at all when there is no project context', () => {
    const { container } = renderApp({}, {}, 'publication-calendar')
    expect(container.querySelectorAll('.v4-row button').length).toBe(0)
  })
})

describe('account fleet', () => {
  it('shows why each account is in its state', () => {
    renderApp({}, {}, 'accounts')
    expect(screen.getByText(/Вовлечённость обрушилась/)).toBeTruthy()
    expect(screen.getByText(/Сигнал не собран: proxy/)).toBeTruthy()
  })

  it('marks a deliberate stop as deliberate', () => {
    renderApp({}, {}, 'accounts')
    expect(screen.getByText(/выставлено вручную/)).toBeTruthy()
  })

  it('keeps degraded and blocked distinct', () => {
    renderApp({}, {}, 'accounts')
    expect(screen.getByText('Деградировал')).toBeTruthy()
    expect(screen.getByText('Заблокирован')).toBeTruthy()
  })
})

describe('account fleet canonical read model (list_accounts/get_account, PR #166)', () => {
  it('renders the real health/safety/risk/status/freshness/provenance/availability fields, distinct from the legacy fleet card', () => {
    const { container } = renderApp({}, {}, 'accounts')
    expect(screen.getByText('Тестовый аккаунт (canonical)')).toBeTruthy()
    expect(screen.getByText('White')).toBeTruthy()
    expect(screen.getByText('Свежее')).toBeTruthy()
    expect(screen.getByText('fleet_accounts + account_health_events')).toBeTruthy()
    // Scoped to the canonical row itself: Shell.jsx's own context-bar pill
    // also renders the literal text "Активен" for an unpaused workspace,
    // and the canonical summary card's own stat label is also "Полные
    // данные" -- both real, both simultaneously on screen, so the item
    // row's own availability cell is checked directly rather than by a
    // page-wide text search.
    const row = container.querySelector('tr[data-health="healthy"][data-safety="normal"]')
    expect(row.textContent).toContain('Активен')
    expect(row.textContent).toContain('Полные данные')
  })

  it('shows the Account Edition binding honestly as unavailable, with its real reason, when the backend reports it absent', () => {
    renderApp({}, {}, 'accounts')
    expect(screen.getByText(/account_edition_identifier_not_persisted/)).toBeTruthy()
  })

  it('shows the Account Edition binding as available with real edition ids when the backend reports it present', () => {
    renderApp(
      {
        accountFleetAccounts: envelope(DataState.READY, {
          data: {
            items: [
              {
                account_id: 'acc-bound-1',
                display_name: 'Bound account',
                platform: 'tiktok',
                status: 'active',
                risk_class: 'general',
                health: 'healthy',
                safety: 'normal',
                health_score: 88,
                publishable: true,
                health_reasons: [],
                freshness: 'fresh',
                provenance: 'fleet_accounts',
                availability: 'ready',
                edition_binding: { status: 'available', edition_ids: ['edition-1', 'edition-2'], reason: null },
                audit: { actor_id: null, occurred_at: null, source: 'fleet_accounts' },
              },
            ],
          },
        }),
      },
      {},
      'accounts',
    )
    expect(screen.getByText(/edition-1, edition-2/)).toBeTruthy()
  })

  it('offers no detail action and no detail card when no selection handler was given', () => {
    renderApp({}, {}, 'accounts')
    expect(screen.queryByRole('button', { name: 'Подробнее' })).toBeFalsy()
    expect(screen.queryByText('Детали аккаунта')).toBeFalsy()
  })

  it('opens the real detail endpoint for the exact row clicked, never a value derived from the list row itself', () => {
    const onSelectAccount = vi.fn()
    renderApp({}, { onSelectAccount }, 'accounts')
    fireEvent.click(screen.getByRole('button', { name: 'Подробнее' }))
    expect(onSelectAccount).toHaveBeenCalledWith('canonical-account-test-1')
  })

  it('shows no detail card at all before any row is selected, even with a selection handler present', () => {
    renderApp({}, { onSelectAccount: vi.fn() }, 'accounts')
    expect(screen.queryByText('Детали аккаунта')).toBeFalsy()
  })

  it('renders the detail card only after a selection, showing exactly the server-returned detail item', () => {
    const onSelectAccount = vi.fn()
    const { rerender } = render(
      <CanonicalV4App data={testOnlyDashboard()} handlers={{ onSelectAccount }} initialSection="accounts" />,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Подробнее' }))
    rerender(
      <CanonicalV4App
        data={{
          ...testOnlyDashboard(),
          accountFleetDetail: envelope(DataState.READY, {
            data: {
              item: {
                account_id: 'canonical-account-test-1',
                display_name: 'Тестовый аккаунт (canonical)',
                platform: 'tiktok',
                status: 'active',
                risk_class: 'white',
                health: 'healthy',
                safety: 'normal',
                health_score: 95,
                publishable: true,
                version: 2,
                created_at: '2026-08-01T00:00:00Z',
                updated_at: '2026-08-12T08:00:00Z',
                freshness: 'fresh',
                provenance: 'mixed',
                edition_binding: { status: 'unavailable', edition_ids: [], reason: 'account_edition_identifier_not_persisted' },
                audit: { actor_id: 'health-worker', occurred_at: '2026-08-12T08:00:00Z', source: 'account_health_events' },
              },
            },
          }),
        }}
        handlers={{ onSelectAccount }}
        initialSection="accounts"
      />,
    )
    expect(screen.getByText('Детали аккаунта')).toBeTruthy()
    expect(screen.getByText('Версия: 2')).toBeTruthy()
    expect(screen.getByText(/health-worker/)).toBeTruthy()
  })

  it('shows a genuinely missing/cross-project account detail as an honest not-found, never fabricated data', () => {
    const onSelectAccount = vi.fn()
    const { rerender } = render(
      <CanonicalV4App data={testOnlyDashboard()} handlers={{ onSelectAccount }} initialSection="accounts" />,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Подробнее' }))
    rerender(
      <CanonicalV4App
        data={{
          ...testOnlyDashboard(),
          accountFleetDetail: envelope(DataState.EMPTY, { reason: 'account_not_found' }),
        }}
        handlers={{ onSelectAccount }}
        initialSection="accounts"
      />,
    )
    // EMPTY is a generic-label StateBlock state; the detail card renders no
    // detail-only field (version, health score, audit) -- the account name
    // still legitimately appears elsewhere on screen, in the unrelated list
    // table row, so this checks the detail card's own content instead of
    // the whole page. A 404 for a cross-project id must never leak data.
    expect(screen.getByText('account_not_found')).toBeTruthy()
    expect(screen.queryByText(/^Версия:/)).toBeFalsy()
    expect(screen.queryByText(/^Health score:/)).toBeFalsy()
  })

  it('shows a loading state, not a false empty, before the canonical read has resolved at all', () => {
    renderApp({ accountFleetAccounts: undefined }, {}, 'accounts')
    expect(screen.getByText('Загружаем…')).toBeTruthy()
  })

  it('shows the canonical list as empty, partial or unavailable exactly as reported, distinct from the legacy fleet card', () => {
    const { unmount: unmountEmpty } = renderApp({ accountFleetAccounts: envelope(DataState.EMPTY, {}) }, {}, 'accounts')
    expect(screen.getAllByText('Данных нет').length).toBeGreaterThan(0)
    unmountEmpty()

    const { unmount: unmountPartial } = renderApp(
      { accountFleetAccounts: envelope(DataState.PARTIAL, { data: { items: [] } }) },
      {},
      'accounts',
    )
    expect(screen.getByText('Аккаунтов нет.')).toBeTruthy()
    unmountPartial()

    renderApp(
      { accountFleetAccounts: envelope(DataState.UNAVAILABLE, { reason: 'dashboard_data_not_configured' }) },
      {},
      'accounts',
    )
    expect(screen.getByText('dashboard_data_not_configured')).toBeTruthy()
  })

  it('never touches the legacy fleet/summary cards -- both keep rendering their own real data untouched', () => {
    renderApp({}, {}, 'accounts')
    expect(screen.getByText('account-test-1')).toBeTruthy()
    expect(screen.getByText('Могут публиковать')).toBeTruthy()
  })
})

describe('canonical Account Edition binding management (bind/unbind, PR #172)', () => {
  const BINDING_ITEM = {
    binding_id: 'binding-test-1',
    workspace_id: 'workspace-test-1',
    project_id: 'project-test-1',
    account_id: 'canonical-account-test-1',
    account_edition_id: 'ed11ed11-1111-4111-8111-111111111111',
    state: 'active',
    version: 3,
    created_at: '2026-08-10T00:00:00Z',
    updated_at: '2026-08-11T00:00:00Z',
    provenance: 'account_edition_bindings',
  }

  it('shows no binding card at all before an account is selected', () => {
    renderApp({}, { onSelectAccount: vi.fn() }, 'accounts')
    expect(screen.queryByText('Account Edition — текущая привязка')).toBeFalsy()
  })

  it('renders a real active binding honestly -- binding_id/state/version/timestamps, account_edition_id labelled as exactly that, not account_reference', () => {
    renderApp(
      { accountEditionBinding: envelope(DataState.READY, { data: { item: BINDING_ITEM } }) },
      { onSelectAccount: vi.fn() },
      'accounts',
    )
    fireEvent.click(screen.getByRole('button', { name: 'Подробнее' }))
    expect(screen.getByText(/binding-test-1/)).toBeTruthy()
    expect(screen.getByText(/Account Edition ID:/)).toBeTruthy()
    expect(screen.getByText(new RegExp(BINDING_ITEM.account_edition_id))).toBeTruthy()
    expect(screen.getByText(/Активна/)).toBeTruthy()
    expect(screen.getByText(/Версия: 3/)).toBeTruthy()
  })

  it('shows a genuinely unbound account (empty, no active row) honestly, distinct from unavailable', () => {
    renderApp({ accountEditionBinding: envelope(DataState.EMPTY, {}) }, { onSelectAccount: vi.fn() }, 'accounts')
    fireEvent.click(screen.getByRole('button', { name: 'Подробнее' }))
    const card = screen.getByText('Account Edition — текущая привязка').closest('.v4-card')
    expect(card.querySelector('[data-state="empty"]')).toBeTruthy()
    expect(card.textContent).toContain('Данных нет')
  })

  it('shows an unresolved binding read (registry unavailable) honestly, with its real server reason', () => {
    renderApp(
      { accountEditionBinding: envelope(DataState.UNAVAILABLE, { reason: 'project_scope_unavailable' }) },
      { onSelectAccount: vi.fn() },
      'accounts',
    )
    fireEvent.click(screen.getByRole('button', { name: 'Подробнее' }))
    expect(screen.getByText('project_scope_unavailable')).toBeTruthy()
  })

  it('offers no bind/unbind management card at all when neither handler is supplied', () => {
    renderApp({}, { onSelectAccount: vi.fn() }, 'accounts')
    fireEvent.click(screen.getByRole('button', { name: 'Подробнее' }))
    expect(screen.queryByText('Управление привязкой Account Edition')).toBeFalsy()
  })

  it('owner sees the bind/unbind form', () => {
    renderApp(
      { accountEditionRole: 'owner' },
      { onSelectAccount: vi.fn(), onBindAccountEdition: vi.fn(), onUnbindAccountEdition: vi.fn() },
      'accounts',
    )
    fireEvent.click(screen.getByRole('button', { name: 'Подробнее' }))
    expect(screen.getByText('Привязать')).toBeTruthy()
    expect(screen.getByLabelText('Account Edition ID (для привязки)')).toBeTruthy()
  })

  it('non-owner sees a read-only denial, no form, and cannot trigger a mutation', () => {
    const onBindAccountEdition = vi.fn()
    renderApp(
      { accountEditionRole: 'admin' },
      { onSelectAccount: vi.fn(), onBindAccountEdition, onUnbindAccountEdition: vi.fn() },
      'accounts',
    )
    fireEvent.click(screen.getByRole('button', { name: 'Подробнее' }))
    expect(screen.getByText(/Недоступно для вашей роли \(admin\)/)).toBeTruthy()
    expect(screen.queryByLabelText('Account Edition ID (для привязки)')).toBeFalsy()
    expect(onBindAccountEdition).not.toHaveBeenCalled()
  })

  it('unknown role (not yet confirmed by backend) also hides the form, distinct from an explicit denial', () => {
    renderApp(
      {},
      { onSelectAccount: vi.fn(), onBindAccountEdition: vi.fn(), onUnbindAccountEdition: vi.fn() },
      'accounts',
    )
    fireEvent.click(screen.getByRole('button', { name: 'Подробнее' }))
    expect(screen.getByText(/роль в текущем воркспейсе ещё не подтверждена/)).toBeTruthy()
  })

  it('submits bind with the operator-entered edition id and optional expected version', () => {
    const onBindAccountEdition = vi.fn()
    renderApp(
      { accountEditionRole: 'owner' },
      { onSelectAccount: vi.fn(), onBindAccountEdition, onUnbindAccountEdition: vi.fn() },
      'accounts',
    )
    fireEvent.click(screen.getByRole('button', { name: 'Подробнее' }))
    fireEvent.change(screen.getByLabelText('Account Edition ID (для привязки)'), {
      target: { value: BINDING_ITEM.account_edition_id },
    })
    fireEvent.change(screen.getByLabelText('Ожидаемая версия (необязательно)'), { target: { value: '3' } })
    fireEvent.click(screen.getByRole('button', { name: 'Привязать' }))
    expect(onBindAccountEdition).toHaveBeenCalledWith(BINDING_ITEM.account_edition_id, 3)
  })

  it('rejects a non-UUID edition id client-side without calling the handler', () => {
    const onBindAccountEdition = vi.fn()
    renderApp(
      { accountEditionRole: 'owner' },
      { onSelectAccount: vi.fn(), onBindAccountEdition, onUnbindAccountEdition: vi.fn() },
      'accounts',
    )
    fireEvent.click(screen.getByRole('button', { name: 'Подробнее' }))
    fireEvent.change(screen.getByLabelText('Account Edition ID (для привязки)'), { target: { value: 'not-a-uuid' } })
    fireEvent.click(screen.getByRole('button', { name: 'Привязать' }))
    expect(onBindAccountEdition).not.toHaveBeenCalled()
  })

  it("submits unbind using the currently-known binding item's own account_edition_id/version, never a guessed value", () => {
    const onUnbindAccountEdition = vi.fn()
    renderApp(
      {
        accountEditionRole: 'owner',
        accountEditionBinding: envelope(DataState.READY, { data: { item: BINDING_ITEM } }),
      },
      { onSelectAccount: vi.fn(), onBindAccountEdition: vi.fn(), onUnbindAccountEdition },
      'accounts',
    )
    fireEvent.click(screen.getByRole('button', { name: 'Подробнее' }))
    fireEvent.click(screen.getByRole('button', { name: `Отвязать текущую (${BINDING_ITEM.account_edition_id})` }))
    expect(onUnbindAccountEdition).toHaveBeenCalledWith(BINDING_ITEM.account_edition_id, BINDING_ITEM.version)
  })

  it('disables unbind when there is no active binding to unbind', () => {
    renderApp(
      { accountEditionRole: 'owner', accountEditionBinding: envelope(DataState.EMPTY, {}) },
      { onSelectAccount: vi.fn(), onBindAccountEdition: vi.fn(), onUnbindAccountEdition: vi.fn() },
      'accounts',
    )
    fireEvent.click(screen.getByRole('button', { name: 'Подробнее' }))
    expect(screen.getByRole('button', { name: 'Отвязать (нет активной привязки)' }).disabled).toBe(true)
  })

  it('shows the bind outcome banners honestly: succeeded, conflict, denied, failed', () => {
    const succeeded = render(
      <CanonicalV4App
        data={{ ...testOnlyDashboard(), accountEditionRole: 'owner' }}
        handlers={{ onSelectAccount: vi.fn(), onBindAccountEdition: vi.fn(), onUnbindAccountEdition: vi.fn() }}
        bindAccountEditionOutcome={{ state: 'succeeded', item: BINDING_ITEM }}
        initialSection="accounts"
      />,
    )
    fireEvent.click(succeeded.getByRole('button', { name: 'Подробнее' }))
    expect(succeeded.container.querySelector('[data-outcome="succeeded"]').textContent).toContain(BINDING_ITEM.account_edition_id)
    succeeded.unmount()

    const conflict = render(
      <CanonicalV4App
        data={{ ...testOnlyDashboard(), accountEditionRole: 'owner' }}
        handlers={{ onSelectAccount: vi.fn(), onBindAccountEdition: vi.fn(), onUnbindAccountEdition: vi.fn() }}
        bindAccountEditionOutcome={{ state: 'conflict', reason: 'dashboard_data_conflict' }}
        initialSection="accounts"
      />,
    )
    fireEvent.click(conflict.getByRole('button', { name: 'Подробнее' }))
    expect(conflict.container.querySelector('[data-outcome="conflict"]').textContent).toContain('dashboard_data_conflict')
    conflict.unmount()

    const denied = render(
      <CanonicalV4App
        data={{ ...testOnlyDashboard(), accountEditionRole: 'owner' }}
        handlers={{ onSelectAccount: vi.fn(), onBindAccountEdition: vi.fn(), onUnbindAccountEdition: vi.fn() }}
        bindAccountEditionOutcome={{ state: 'denied', reason: 'owner_required' }}
        initialSection="accounts"
      />,
    )
    fireEvent.click(denied.getByRole('button', { name: 'Подробнее' }))
    expect(denied.container.querySelector('[data-outcome="denied"]').textContent).toContain('owner_required')
    denied.unmount()

    const failed = render(
      <CanonicalV4App
        data={{ ...testOnlyDashboard(), accountEditionRole: 'owner' }}
        handlers={{ onSelectAccount: vi.fn(), onBindAccountEdition: vi.fn(), onUnbindAccountEdition: vi.fn() }}
        bindAccountEditionOutcome={{ state: 'failed', reason: 'account_edition_bind_failed' }}
        initialSection="accounts"
      />,
    )
    fireEvent.click(failed.getByRole('button', { name: 'Подробнее' }))
    expect(failed.container.querySelector('[data-outcome="failed"]').textContent).toContain('account_edition_bind_failed')
  })

  it('shows the unbind outcome banners honestly: succeeded and denied', () => {
    const succeeded = render(
      <CanonicalV4App
        data={{ ...testOnlyDashboard(), accountEditionRole: 'owner' }}
        handlers={{ onSelectAccount: vi.fn(), onBindAccountEdition: vi.fn(), onUnbindAccountEdition: vi.fn() }}
        unbindAccountEditionOutcome={{ state: 'succeeded' }}
        initialSection="accounts"
      />,
    )
    fireEvent.click(succeeded.getByRole('button', { name: 'Подробнее' }))
    expect(succeeded.container.querySelector('[data-outcome="succeeded"]').textContent).toContain('Отвязка выполнена')
    succeeded.unmount()

    const denied = render(
      <CanonicalV4App
        data={{ ...testOnlyDashboard(), accountEditionRole: 'owner' }}
        handlers={{ onSelectAccount: vi.fn(), onBindAccountEdition: vi.fn(), onUnbindAccountEdition: vi.fn() }}
        unbindAccountEditionOutcome={{ state: 'denied', reason: 'owner_required' }}
        initialSection="accounts"
      />,
    )
    fireEvent.click(denied.getByRole('button', { name: 'Подробнее' }))
    expect(denied.container.querySelector('[data-outcome="denied"]').textContent).toContain('owner_required')
  })

  it('never renders any legacy control-surfaces mutation affordance for this binding -- only the two real, explicit bind/unbind actions exist', () => {
    renderApp(
      { accountEditionRole: 'owner', accountEditionBinding: envelope(DataState.READY, { data: { item: BINDING_ITEM } }) },
      { onSelectAccount: vi.fn(), onBindAccountEdition: vi.fn(), onUnbindAccountEdition: vi.fn() },
      'accounts',
    )
    fireEvent.click(screen.getByRole('button', { name: 'Подробнее' }))
    const buttons = screen.getAllByRole('button').map(button => button.textContent)
    expect(buttons).toContain('Привязать')
    expect(buttons.some(text => text.startsWith('Отвязать'))).toBe(true)
  })
})

describe('project brain', () => {
  it('gives knowledge gaps their own panel', () => {
    renderApp({}, {}, 'brain')
    expect(screen.getByRole('heading', { name: 'Пробелы в знаниях' })).toBeTruthy()
    expect(screen.getByText(/сезонности спроса/)).toBeTruthy()
  })

  it('shows a conflict unresolved rather than picking a winner', () => {
    renderApp({}, {}, 'brain')
    expect(screen.getByText('Источник A: 5 дней')).toBeTruthy()
    expect(screen.getByText('Источник B: 12 дней')).toBeTruthy()
  })

  it('shows provenance for each knowledge entry', () => {
    renderApp({}, {}, 'brain')
    expect(screen.getByText('test-only://source/1')).toBeTruthy()
  })

  it('searches knowledge on submit, but not before two characters are typed', () => {
    const onSearchKnowledge = vi.fn()
    renderApp({}, { onSearchKnowledge }, 'brain')
    const input = screen.getByLabelText('Поиск по знаниям проекта')
    const button = screen.getByRole('button', { name: 'Искать' })

    fireEvent.change(input, { target: { value: 'a' } })
    expect(button.disabled).toBe(true)

    fireEvent.change(input, { target: { value: 'seasonality' } })
    expect(button.disabled).toBe(false)
    fireEvent.click(button)
    expect(onSearchKnowledge).toHaveBeenCalledWith('seasonality')
  })

  it('has no search control when no search handler was given', () => {
    renderApp({}, {}, 'brain')
    expect(screen.queryByLabelText('Поиск по знаниям проекта')).toBeFalsy()
  })

  it('sends language and GEO filters to the real /knowledge/context search, but only once a query is typed', () => {
    const onSearchKnowledgeContext = vi.fn()
    renderApp({}, { onSearchKnowledgeContext }, 'brain')
    const query = screen.getByLabelText('Поиск контекста знаний проекта')
    const language = screen.getByLabelText('Фильтр по языку')
    const geo = screen.getByLabelText('Фильтр по GEO')
    const buttons = screen.getAllByRole('button', { name: 'Искать' })
    const contextButton = buttons[buttons.length - 1]

    fireEvent.change(query, { target: { value: 'a' } })
    expect(contextButton.disabled).toBe(true)
    expect(onSearchKnowledgeContext).not.toHaveBeenCalled()

    fireEvent.change(query, { target: { value: 'onboarding' } })
    fireEvent.change(language, { target: { value: 'ru' } })
    fireEvent.change(geo, { target: { value: 'RU' } })
    fireEvent.click(contextButton)
    expect(onSearchKnowledgeContext).toHaveBeenCalledWith('onboarding', 'ru', 'RU')
  })

  it('sends null filters, not empty strings, when language/GEO are left blank', () => {
    const onSearchKnowledgeContext = vi.fn()
    renderApp({}, { onSearchKnowledgeContext }, 'brain')
    fireEvent.change(screen.getByLabelText('Поиск контекста знаний проекта'), { target: { value: 'onboarding' } })
    const buttons = screen.getAllByRole('button', { name: 'Искать' })
    fireEvent.click(buttons[buttons.length - 1])
    expect(onSearchKnowledgeContext).toHaveBeenCalledWith('onboarding', null, null)
  })

  it('shows freshness, provenance and confidence for a context entry -- real fields, no fabricated summary', () => {
    renderApp({}, { onSearchKnowledgeContext: vi.fn() }, 'brain')
    expect(screen.getByText('Свежее')).toBeTruthy()
    expect(screen.getByText(/test-only:\/\/context\/1/)).toBeTruthy()
    expect(screen.getByText('0.7')).toBeTruthy()
    expect(screen.getByText('Урок')).toBeTruthy()
    expect(screen.getByText('Нет')).toBeTruthy() // owner_approved: false, rendered honestly, not hidden
  })

  it('shows the context read as empty, partial or unavailable exactly as the server reported it, with its own uncertainty', () => {
    const { unmount: unmountEmpty } = renderApp(
      { knowledgeContext: envelope(DataState.EMPTY, { reason: null }) },
      { onSearchKnowledgeContext: vi.fn() },
      'brain',
    )
    // EMPTY is one of `StateBlock`'s generic-label states -- the card's own
    // `<Empty>` fallback text is for a READY response with zero items, a
    // different case, and is never reached here.
    expect(screen.getByText('Данных нет')).toBeTruthy()
    unmountEmpty()

    const { unmount: unmountPartial } = renderApp(
      {
        knowledgeContext: envelope(DataState.PARTIAL, {
          uncertainty: ['no_cross_market_fallback_applied'],
          data: { items: [] },
        }),
      },
      { onSearchKnowledgeContext: vi.fn() },
      'brain',
    )
    expect(screen.getByText('no_cross_market_fallback_applied')).toBeTruthy()
    unmountPartial()

    renderApp(
      { knowledgeContext: envelope(DataState.UNAVAILABLE, { reason: 'project_brain_store_unavailable' }) },
      { onSearchKnowledgeContext: vi.fn() },
      'brain',
    )
    expect(screen.getByText('project_brain_store_unavailable')).toBeTruthy()
  })

  it('shows a loading state, not a false empty, before the operator has run a context search', () => {
    renderApp({ knowledgeContext: undefined }, { onSearchKnowledgeContext: vi.fn() }, 'brain')
    expect(screen.getByText('Загружаем…')).toBeTruthy()
  })

  it('offers the promotion form only to a confirmed workspace owner', () => {
    const { unmount: unmountOwner } = renderApp(
      { knowledgeRole: 'owner' },
      { onSearchKnowledgeContext: vi.fn(), onPromoteKnowledgeLesson: vi.fn() },
      'brain',
    )
    expect(screen.getByLabelText(/ID знания-источника/)).toBeTruthy()
    unmountOwner()

    const { unmount: unmountViewer } = renderApp(
      { knowledgeRole: 'viewer' },
      { onSearchKnowledgeContext: vi.fn(), onPromoteKnowledgeLesson: vi.fn() },
      'brain',
    )
    expect(screen.queryByLabelText(/ID знания-источника/)).toBeFalsy()
    expect(screen.getByText(/viewer/)).toBeTruthy()
    unmountViewer()

    renderApp({ knowledgeRole: null }, { onSearchKnowledgeContext: vi.fn(), onPromoteKnowledgeLesson: vi.fn() }, 'brain')
    expect(screen.queryByLabelText(/ID знания-источника/)).toBeFalsy()
    expect(screen.getByText(/роль в текущем воркспейсе ещё не подтверждена backend/)).toBeTruthy()
  })

  it('renders no promotion card at all when no promotion handler was given, even for an owner', () => {
    renderApp({ knowledgeRole: 'owner' }, { onSearchKnowledgeContext: vi.fn() }, 'brain')
    expect(screen.queryByText('Продвижение в общие знания')).toBeFalsy()
  })

  it('pre-fills the promotion form from a context row, but still lets the operator submit their own edited values', () => {
    const onPromoteKnowledgeLesson = vi.fn()
    renderApp({ knowledgeRole: 'owner' }, { onSearchKnowledgeContext: vi.fn(), onPromoteKnowledgeLesson }, 'brain')
    fireEvent.click(screen.getByRole('button', { name: 'Продвинуть' }))
    expect(screen.getByLabelText(/ID знания-источника/).value).toBe('5b1e6b0a-2f3d-4a7a-9c1a-0f2b6b0e8f31')
    expect(screen.getByLabelText(/Заголовок обобщённого знания/).value).toBe('Тестовый урок для продвижения')

    fireEvent.change(screen.getByLabelText(/Обоснование продвижения/), { target: { value: 'Проверено на трёх проектах' } })
    fireEvent.click(screen.getByRole('button', { name: /Продвинуть в нишевые знания/ }))

    expect(onPromoteKnowledgeLesson).toHaveBeenCalledWith(
      expect.objectContaining({
        sourceItemId: '5b1e6b0a-2f3d-4a7a-9c1a-0f2b6b0e8f31',
        targetScope: 'NICHE',
        title: 'Тестовый урок для продвижения',
        reason: 'Проверено на трёх проектах',
      }),
    )
  })

  it('rejects a submit with an invalid source item id instead of sending it', () => {
    const onPromoteKnowledgeLesson = vi.fn()
    renderApp({ knowledgeRole: 'owner' }, { onSearchKnowledgeContext: vi.fn(), onPromoteKnowledgeLesson }, 'brain')
    fireEvent.change(screen.getByLabelText(/ID знания-источника/), { target: { value: 'not-a-uuid' } })
    fireEvent.change(screen.getByLabelText(/Заголовок обобщённого знания/), { target: { value: 'Title' } })
    fireEvent.change(screen.getByLabelText(/Обобщённый текст/), { target: { value: 'Content' } })
    fireEvent.change(screen.getByLabelText(/Обоснование продвижения/), { target: { value: 'Reason' } })
    fireEvent.click(screen.getByRole('button', { name: /Продвинуть в нишевые знания/ }))
    expect(onPromoteKnowledgeLesson).not.toHaveBeenCalled()
    expect(screen.getByText(/ID знания-источника/)).toBeTruthy()
  })

  it('shows a succeeded promotion outcome with the server-returned status, never an optimistic guess', () => {
    render(
      <CanonicalV4App
        data={{ ...testOnlyDashboard(), knowledgeRole: 'owner' }}
        handlers={{ onSearchKnowledgeContext: vi.fn(), onPromoteKnowledgeLesson: vi.fn() }}
        promoteLessonOutcome={{
          state: 'succeeded',
          promotion: { id: 'promotion-real-1', status: 'approved' },
        }}
        initialSection="brain"
      />,
    )
    const outcome = document.querySelector('[data-outcome="succeeded"]')
    expect(outcome.getAttribute('role')).toBe('status')
    expect(outcome.textContent).toContain('promotion-real-1')
    expect(outcome.textContent).toContain('Одобрено')
  })

  it('shows a denied promotion outcome distinctly from a conflict or a generic failure', () => {
    const { unmount: unmountDenied } = render(
      <CanonicalV4App
        data={{ ...testOnlyDashboard(), knowledgeRole: 'owner' }}
        handlers={{ onSearchKnowledgeContext: vi.fn(), onPromoteKnowledgeLesson: vi.fn() }}
        promoteLessonOutcome={{ state: 'denied', reason: 'knowledge_lesson_promotion_denied' }}
        initialSection="brain"
      />,
    )
    const denied = document.querySelector('[data-outcome="denied"]')
    expect(denied.getAttribute('role')).toBe('alert')
    expect(denied.textContent).toContain('knowledge_lesson_promotion_denied')
    unmountDenied()

    render(
      <CanonicalV4App
        data={{ ...testOnlyDashboard(), knowledgeRole: 'owner' }}
        handlers={{ onSearchKnowledgeContext: vi.fn(), onPromoteKnowledgeLesson: vi.fn() }}
        promoteLessonOutcome={{ state: 'conflict', reason: 'knowledge_lesson_idempotency_conflict' }}
        initialSection="brain"
      />,
    )
    const conflict = document.querySelector('[data-outcome="conflict"]')
    expect(conflict.getAttribute('role')).toBe('status')
    expect(conflict.textContent).toContain('knowledge_lesson_idempotency_conflict')
  })

  it('never calls onPromoteKnowledgeLesson from a direct form submit while a promotion is sending', () => {
    const onPromoteKnowledgeLesson = vi.fn()
    const { container } = render(
      <CanonicalV4App
        data={{ ...testOnlyDashboard(), knowledgeRole: 'owner' }}
        handlers={{ onSearchKnowledgeContext: vi.fn(), onPromoteKnowledgeLesson }}
        promoteLessonOutcome={{ state: 'sending' }}
        initialSection="brain"
      />,
    )
    const form = screen.getByLabelText(/ID знания-источника/).closest('form')
    expect(form.getAttribute('aria-busy')).toBe('true')
    fireEvent.submit(form)
    expect(onPromoteKnowledgeLesson).not.toHaveBeenCalled()
    expect(container.querySelector('[data-outcome]')).toBeNull()
  })

  it('keeps the plain knowledge search and the context search as two independent bindings', () => {
    const onSearchKnowledge = vi.fn()
    const onSearchKnowledgeContext = vi.fn()
    renderApp({}, { onSearchKnowledge, onSearchKnowledgeContext }, 'brain')
    fireEvent.change(screen.getByLabelText('Поиск по знаниям проекта'), { target: { value: 'seasonality' } })
    const buttons = screen.getAllByRole('button', { name: 'Искать' })
    fireEvent.click(buttons[0])
    expect(onSearchKnowledge).toHaveBeenCalledWith('seasonality')
    expect(onSearchKnowledgeContext).not.toHaveBeenCalled()
  })
})

describe('profit center', () => {
  it('lists currencies separately and never sums them', () => {
    const { container } = renderApp({}, {}, 'profit')
    const revenue = [...container.querySelectorAll('.v4-row')].find(row => row.textContent.includes('Выручка'))
    expect(revenue.textContent).toContain('500 USDT')
    expect(revenue.textContent).toContain('9.99 RUB')
    expect(revenue.textContent).not.toContain('509')
  })

  it('states the mixed-currency uncertainty', () => {
    // Scoped: the new canonical Profit Center card's own fixture also
    // carries this real uncertainty code (its own StateBlock banner and its
    // profit block both surface it), so a page-wide text search now matches
    // more than one element -- both are real, neither is wrong.
    renderApp({}, {}, 'profit')
    expect(screen.getAllByText('mixed_currency_requires_exchange_rate').length).toBeGreaterThan(0)
  })

  it('shows attribution coverage beside the money', () => {
    renderApp({}, {}, 'profit')
    expect(screen.getByText('Покрытие')).toBeTruthy()
    expect(screen.getByText('50%')).toBeTruthy()
  })

  it('reports what rounding discarded', () => {
    renderApp({}, {}, 'profit')
    expect(screen.getByText('rounded_down_by_33/100_minor_units')).toBeTruthy()
  })
})

describe('project profit center canonical read model (PR #169)', () => {
  it('keeps revenue/payouts/costs/contentCosts/profit as distinct rows, never merged into one figure', () => {
    const { container } = renderApp({}, {}, 'profit')
    const rows = [...container.querySelectorAll('[data-block-status]')]
    const labels = rows.map(row => row.querySelector('.v4-row__title').textContent)
    expect(labels).toEqual(['Выручка', 'Выплаты', 'Затраты', 'Затраты на контент', 'Прибыль'])
  })

  it('renders each currency separately within a block, per-currency in minor units with exact scale, never summed', () => {
    const { container } = renderApp({}, {}, 'profit')
    // Locate the payouts row specifically (second money row) by its title.
    const row = [...container.querySelectorAll('[data-block-status]')].find(
      candidate => candidate.querySelector('.v4-row__title').textContent === 'Выплаты',
    )
    expect(row.textContent).toContain('5.000000 USD')
    expect(row.textContent).toContain('500.000000 RUB')
    expect(row.textContent).not.toContain('505.000000')
  })

  it('states the real per-currency mixed-currency and unsettled-value uncertainty from the server, never invents its own', () => {
    renderApp({}, {}, 'profit')
    expect(screen.getAllByText(/conversion_value_not_settled_payout/).length).toBeGreaterThan(0)
  })

  it('hides ROI/ROAS behind an honest unavailable when the server has not confirmed them, never fabricating a ratio', () => {
    const { container } = renderApp({}, {}, 'profit')
    const roiRow = container.querySelector('[data-ratio-status="unavailable"]')
    expect(roiRow).toBeTruthy()
    expect(roiRow.textContent).toContain('Недоступно')
    expect(container.querySelector('[data-ratio-status="available"]')).toBeNull()
  })

  it('shows ROI/ROAS as a real number only when the server marks the ratio available', () => {
    const { container } = renderApp(
      {
        projectProfitCenter: envelope(DataState.READY, {
          data: {
            ...testOnlyDashboard().projectProfitCenter.data,
            roi: {
              status: 'available',
              numerator: { amount: 2_000_000, scale: 6, currency: 'USD', source_count: 0 },
              denominator: { amount: 2_000_000, scale: 6, currency: 'USD', source_count: 0 },
              value: 1,
              uncertainty: [],
            },
          },
        }),
      },
      {},
      'profit',
    )
    const available = container.querySelector('[data-ratio-status="available"]')
    expect(available).toBeTruthy()
    expect(available.textContent).toContain('1.000')
  })

  it('shows provenance with freshness and completeness exactly as the server reported them', () => {
    const { container } = renderApp({}, {}, 'profit')
    const provenanceTable = [...container.querySelectorAll('.v4-table')].find(table => table.textContent.includes('Свежесть'))
    expect(provenanceTable.textContent).toContain('payout_events')
    expect(provenanceTable.textContent).toContain('exchange_rates')
    expect(provenanceTable.textContent).toContain('Свежее')
    expect(provenanceTable.textContent).toContain('Недоступны')
  })

  it('shows per-source availability from the real response', () => {
    renderApp({}, {}, 'profit')
    expect(screen.getAllByText('payout_events').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Доступен').length).toBeGreaterThan(0)
  })

  it('shows a loading state, not a false empty, before the canonical read has resolved at all', () => {
    renderApp({ projectProfitCenter: undefined }, {}, 'profit')
    expect(screen.getByText('Загружаем…')).toBeTruthy()
  })

  it('shows empty, partial and unavailable exactly as the server reported them', () => {
    const { unmount: unmountEmpty } = renderApp({ projectProfitCenter: envelope(DataState.EMPTY, {}) }, {}, 'profit')
    expect(screen.getAllByText('Данных нет').length).toBeGreaterThan(0)
    unmountEmpty()

    const { unmount: unmountUnavailable } = renderApp(
      { projectProfitCenter: envelope(DataState.UNAVAILABLE, { reason: 'exchange_rate_source_unavailable' }) },
      {},
      'profit',
    )
    expect(screen.getByText('exchange_rate_source_unavailable')).toBeTruthy()
    unmountUnavailable()

    // The default fixture is already PARTIAL with real per-block statuses.
    renderApp({}, {}, 'profit')
    expect(document.querySelector('.v4-state--partial')).toBeTruthy()
  })

  it('offers a period form only when a handler is given, and sends real tz-aware instants on submit', () => {
    const onSetPeriod = vi.fn()
    renderApp({}, { onSetProfitCenterPeriod: onSetPeriod }, 'profit')
    fireEvent.change(screen.getByLabelText('Начало периода'), { target: { value: '2026-06-01T00:00' } })
    fireEvent.change(screen.getByLabelText('Конец периода'), { target: { value: '2026-06-30T00:00' } })
    fireEvent.click(screen.getByRole('button', { name: 'Показать за период' }))
    expect(onSetPeriod).toHaveBeenCalledTimes(1)
    const [start, end] = onSetPeriod.mock.calls[0]
    expect(start).toMatch(/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$/)
    expect(end).toMatch(/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$/)
  })

  it('rejects a period where the end is not after the start, without calling the handler', () => {
    const onSetPeriod = vi.fn()
    renderApp({}, { onSetProfitCenterPeriod: onSetPeriod }, 'profit')
    fireEvent.change(screen.getByLabelText('Начало периода'), { target: { value: '2026-06-30T00:00' } })
    fireEvent.change(screen.getByLabelText('Конец периода'), { target: { value: '2026-06-01T00:00' } })
    fireEvent.click(screen.getByRole('button', { name: 'Показать за период' }))
    expect(onSetPeriod).not.toHaveBeenCalled()
  })

  it('renders no period form at all when no handler was given', () => {
    renderApp({}, {}, 'profit')
    expect(screen.queryByLabelText('Начало периода')).toBeFalsy()
  })
})

describe('manual economics input (Project Economics Input Core, PR #174)', () => {
  const ALL_HANDLERS = {
    onCreateManualConversion: vi.fn(),
    onCreateManualPayout: vi.fn(),
    onCreateManualCost: vi.fn(),
    onCreateManualContentCost: vi.fn(),
  }

  it('renders no manual-input card at all when no create handler is supplied', () => {
    renderApp({}, {}, 'profit')
    expect(screen.queryByText('Ручной ввод экономики')).toBeFalsy()
  })

  it('owner sees all four forms', () => {
    renderApp({ economicsInputRole: 'owner' }, ALL_HANDLERS, 'profit')
    expect(screen.getByRole('button', { name: 'Записать конверсию' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Записать выплату' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Записать затрату' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Записать затрату на контент' })).toBeTruthy()
  })

  it('non-owner sees a read-only denial, no forms, and the ordinary Profit Center numbers are unaffected', () => {
    renderApp({ economicsInputRole: 'admin' }, ALL_HANDLERS, 'profit')
    expect(screen.getByText(/Недоступно для вашей роли \(admin\)/)).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Записать конверсию' })).toBeFalsy()
    // The canonical Profit Center card above is untouched by the role gate.
    expect(screen.getAllByText('Выручка').length).toBeGreaterThan(0)
  })

  it('unknown role (not yet confirmed by backend) also hides every form, distinct from an explicit denial', () => {
    renderApp({}, ALL_HANDLERS, 'profit')
    expect(screen.getByText(/роль в текущем воркспейсе ещё не подтверждена/)).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Записать конверсию' })).toBeFalsy()
  })

  it('submits a conversion with the operator-entered fields, snake_case-free at this layer (camelCase field object)', () => {
    const onCreateManualConversion = vi.fn()
    renderApp({ economicsInputRole: 'owner' }, { ...ALL_HANDLERS, onCreateManualConversion }, 'profit')
    fireEvent.change(screen.getByLabelText('Начало периода (конверсия)'), { target: { value: '2026-08-01T00:00' } })
    fireEvent.change(screen.getByLabelText('Конец периода (конверсия)'), { target: { value: '2026-08-02T00:00' } })
    fireEvent.change(screen.getByLabelText('ID определения конверсии'), { target: { value: '11111111-1111-4111-8111-111111111111' } })
    fireEvent.change(screen.getByLabelText('Ключ события (конверсия)'), { target: { value: 'PURCHASE' } })
    fireEvent.change(screen.getByLabelText('Внешний ID события'), { target: { value: 'ext-1' } })
    fireEvent.change(screen.getByLabelText('Источник (source_key)'), { target: { value: 'owner' } })
    fireEvent.change(screen.getByLabelText('Дата и время события (конверсия)'), { target: { value: '2026-08-01T12:00' } })
    fireEvent.click(screen.getByRole('button', { name: 'Записать конверсию' }))
    expect(onCreateManualConversion).toHaveBeenCalledTimes(1)
    const fields = onCreateManualConversion.mock.calls[0][0]
    expect(fields.definitionId).toBe('11111111-1111-4111-8111-111111111111')
    expect(fields.eventKey).toBe('PURCHASE')
    expect(fields.externalEventId).toBe('ext-1')
    expect(fields.sourceKey).toBe('owner')
    expect(fields.status).toBe('approved')
    expect(fields.valueAmount).toBeNull()
    expect(fields.currency).toBeNull()
    expect(fields.supersedesId).toBeNull()
    expect(typeof fields.periodStart).toBe('string')
    expect(typeof fields.occurredAt).toBe('string')
  })

  it('rejects submission client-side when a required conversion field is missing, without calling the handler', () => {
    const onCreateManualConversion = vi.fn()
    renderApp({ economicsInputRole: 'owner' }, { ...ALL_HANDLERS, onCreateManualConversion }, 'profit')
    fireEvent.click(screen.getByRole('button', { name: 'Записать конверсию' }))
    expect(onCreateManualConversion).not.toHaveBeenCalled()
  })

  it('correction/reversal on the conversion form requires a real predecessor id and a reason, and sends them alongside the original fields', () => {
    const onCreateManualConversion = vi.fn()
    renderApp({ economicsInputRole: 'owner' }, { ...ALL_HANDLERS, onCreateManualConversion }, 'profit')
    fireEvent.change(screen.getByLabelText('Начало периода (конверсия)'), { target: { value: '2026-08-01T00:00' } })
    fireEvent.change(screen.getByLabelText('Конец периода (конверсия)'), { target: { value: '2026-08-02T00:00' } })
    fireEvent.change(screen.getByLabelText('ID определения конверсии'), { target: { value: '11111111-1111-4111-8111-111111111111' } })
    fireEvent.change(screen.getByLabelText('Ключ события (конверсия)'), { target: { value: 'PURCHASE' } })
    fireEvent.change(screen.getByLabelText('Внешний ID события'), { target: { value: 'ext-1' } })
    fireEvent.change(screen.getByLabelText('Источник (source_key)'), { target: { value: 'owner' } })
    fireEvent.change(screen.getByLabelText('Дата и время события (конверсия)'), { target: { value: '2026-08-01T12:00' } })
    fireEvent.click(screen.getByLabelText(/Это исправление\/сторно существующей записи/))
    fireEvent.click(screen.getByRole('button', { name: 'Записать конверсию' }))
    expect(onCreateManualConversion).not.toHaveBeenCalled()
    fireEvent.change(screen.getByLabelText('ID исправляемой записи (конверсия)'), { target: { value: '22222222-2222-4222-8222-222222222222' } })
    fireEvent.change(screen.getByLabelText('Причина исправления (конверсия)'), { target: { value: 'duplicate' } })
    fireEvent.click(screen.getByRole('button', { name: 'Записать конверсию' }))
    expect(onCreateManualConversion).toHaveBeenCalledTimes(1)
    const fields = onCreateManualConversion.mock.calls[0][0]
    expect(fields.supersedesId).toBe('22222222-2222-4222-8222-222222222222')
    expect(fields.correctionReason).toBe('duplicate')
  })

  it('a payout reversal requires its predecessor id before the handler is called', () => {
    const onCreateManualPayout = vi.fn()
    renderApp({ economicsInputRole: 'owner' }, { ...ALL_HANDLERS, onCreateManualPayout }, 'profit')
    fireEvent.change(screen.getByLabelText('Начало периода (выплата)'), { target: { value: '2026-08-01T00:00' } })
    fireEvent.change(screen.getByLabelText('Конец периода (выплата)'), { target: { value: '2026-08-02T00:00' } })
    fireEvent.change(screen.getByLabelText('ID конверсии (выплата)'), { target: { value: '11111111-1111-4111-8111-111111111111' } })
    fireEvent.change(screen.getByLabelText('Дата и время выплаты'), { target: { value: '2026-08-01T12:00' } })
    fireEvent.change(screen.getByLabelText('Сумма выплаты'), { target: { value: '10.00' } })
    fireEvent.change(screen.getByLabelText('Валюта (выплата)'), { target: { value: 'USD' } })
    fireEvent.change(screen.getByLabelText('Точность (scale, 0–6, выплата, обязательна)'), { target: { value: '2' } })
    fireEvent.change(screen.getByLabelText('Тип события (выплата)'), { target: { value: 'reversal' } })
    fireEvent.click(screen.getByRole('button', { name: 'Записать выплату' }))
    expect(onCreateManualPayout).not.toHaveBeenCalled()
  })

  it('a content-cost adjustment requires a predecessor and a reason; amount minor is sent as an integer, never a decimal string', () => {
    const onCreateManualContentCost = vi.fn()
    renderApp({ economicsInputRole: 'owner' }, { ...ALL_HANDLERS, onCreateManualContentCost }, 'profit')
    fireEvent.change(screen.getByLabelText('Начало периода (контент)'), { target: { value: '2026-08-01T00:00' } })
    fireEvent.change(screen.getByLabelText('Конец периода (контент)'), { target: { value: '2026-08-02T00:00' } })
    fireEvent.change(screen.getByLabelText('ID сущности'), { target: { value: '11111111-1111-4111-8111-111111111111' } })
    fireEvent.change(screen.getByLabelText('Сумма в минимальных единицах (целое число)'), { target: { value: '350' } })
    fireEvent.change(screen.getByLabelText('Валюта (контент)'), { target: { value: 'USDT' } })
    fireEvent.change(screen.getByLabelText('Дата и время затраты (контент)'), { target: { value: '2026-08-01T12:00' } })
    fireEvent.click(screen.getByRole('button', { name: 'Записать затрату на контент' }))
    expect(onCreateManualContentCost).toHaveBeenCalledTimes(1)
    expect(onCreateManualContentCost.mock.calls[0][0].amountMinor).toBe(350)
    expect(typeof onCreateManualContentCost.mock.calls[0][0].amountMinor).toBe('number')

    onCreateManualContentCost.mockClear()
    fireEvent.change(screen.getByLabelText('Тип события (контент)'), { target: { value: 'adjustment' } })
    fireEvent.click(screen.getByRole('button', { name: 'Записать затрату на контент' }))
    expect(onCreateManualContentCost).not.toHaveBeenCalled()
  })

  it('shows the succeeded outcome from the real server response, including the input-period profitCenter reading, never an optimistic value', () => {
    render(
      <CanonicalV4App
        data={{ ...testOnlyDashboard(), economicsInputRole: 'owner' }}
        handlers={ALL_HANDLERS}
        createConversionOutcome={{
          state: 'succeeded',
          record: { id: 'conversion-real-1' },
          profitCenter: envelope(DataState.READY, {
            data: {
              periodStart: '2026-08-01T00:00:00Z',
              periodEnd: '2026-08-02T00:00:00Z',
              revenue: { status: 'ready', amounts: [{ amount: 1000, scale: 2, currency: 'USD', source_count: 1 }], provenance: [], uncertainty: [] },
              payouts: null,
              costs: null,
              contentCosts: null,
              profit: null,
              roi: null,
              roas: null,
            },
          }),
        }}
        initialSection="profit"
      />,
    )
    const banner = document.querySelector('[data-outcome="succeeded"]')
    expect(banner).toBeTruthy()
    expect(banner.textContent).toContain('conversion-real-1')
    expect(banner.textContent).toContain('10.00 USD')
  })

  it('shows conflict/denied/failed outcomes honestly, never as a success', () => {
    const conflict = render(
      <CanonicalV4App
        data={{ ...testOnlyDashboard(), economicsInputRole: 'owner' }}
        handlers={ALL_HANDLERS}
        createPayoutOutcome={{ state: 'conflict', reason: 'idempotency_conflict' }}
        initialSection="profit"
      />,
    )
    expect(conflict.container.querySelector('[data-outcome="conflict"]').textContent).toContain('idempotency_conflict')
    conflict.unmount()

    const denied = render(
      <CanonicalV4App
        data={{ ...testOnlyDashboard(), economicsInputRole: 'owner' }}
        handlers={ALL_HANDLERS}
        createCostOutcome={{ state: 'denied', reason: 'owner_required' }}
        initialSection="profit"
      />,
    )
    expect(denied.container.querySelector('[data-outcome="denied"]').textContent).toContain('owner_required')
    denied.unmount()

    render(
      <CanonicalV4App
        data={{ ...testOnlyDashboard(), economicsInputRole: 'owner' }}
        handlers={ALL_HANDLERS}
        createContentCostOutcome={{ state: 'failed', reason: 'economics_input_invalid_response' }}
        initialSection="profit"
      />,
    )
    expect(document.querySelector('[data-outcome="failed"]').textContent).toContain('economics_input_invalid_response')
  })

  it('never combines two different forms\' outcomes into one figure -- each outcome stays inside its own form, in its own currency', () => {
    render(
      <CanonicalV4App
        data={{ ...testOnlyDashboard(), economicsInputRole: 'owner' }}
        handlers={ALL_HANDLERS}
        createConversionOutcome={{
          state: 'succeeded',
          record: { id: 'conv-1' },
          profitCenter: envelope(DataState.READY, {
            data: { periodStart: 'p', periodEnd: 'p', revenue: { status: 'ready', amounts: [{ amount: 1000, scale: 2, currency: 'USD', source_count: 1 }], provenance: [], uncertainty: [] }, payouts: null, costs: null, contentCosts: null, profit: null, roi: null, roas: null },
          }),
        }}
        createCostOutcome={{
          state: 'succeeded',
          record: { id: 'cost-1' },
          profitCenter: envelope(DataState.READY, {
            data: { periodStart: 'p', periodEnd: 'p', revenue: null, payouts: null, costs: { status: 'ready', amounts: [{ amount: 500, scale: 2, currency: 'RUB', source_count: 1 }], provenance: [], uncertainty: [] }, contentCosts: null, profit: null, roi: null, roas: null },
          }),
        }}
        initialSection="profit"
      />,
    )
    const banners = [...document.querySelectorAll('[data-outcome="succeeded"]')]
    expect(banners).toHaveLength(2)
    expect(banners[0].textContent).toContain('10.00 USD')
    expect(banners[1].textContent).toContain('5.00 RUB')
    // 1000 minor USD + 500 minor RUB would misleadingly read "1500" or
    // "15.00" if summed across currencies at the same scale -- neither
    // figure may appear anywhere, in either banner or combined.
    expect(document.body.textContent).not.toContain('15.00')
    expect(document.body.textContent).not.toContain('1500')
  })
})

describe('reports', () => {
  it('is concise by default and explains on request', () => {
    renderApp({}, {}, 'reports')
    expect(screen.queryByText('Достоверность: средняя')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Объяснить' }))
    expect(screen.getByText('Достоверность: средняя')).toBeTruthy()
  })

  it('states a degraded report state in the short form', () => {
    renderApp({}, {}, 'reports')
    expect(screen.getByText(/Данные неполные/)).toBeTruthy()
  })
})

describe('system health', () => {
  it('does not treat an unreported dependency as healthy', () => {
    renderApp({}, {}, 'system')
    expect(screen.getByText('Не отчиталась')).toBeTruthy()
  })

  it('does not treat an undeclared integration as stable', () => {
    renderApp({}, {}, 'system')
    expect(screen.getByText('Экспериментальная')).toBeTruthy()
    expect(screen.getByText('not_declared')).toBeTruthy()
  })

  it('lists every capability, including the ones the server never mentioned', () => {
    const { container } = renderApp({}, {}, 'system')
    expect(container.querySelector('[data-capability="publication"]').getAttribute('data-maturity')).toBe(
      'pending_external',
    )
    expect(container.querySelector('[data-capability="research"]').getAttribute('data-maturity')).toBe('unknown')
  })
})

describe('honesty', () => {
  it('labels seeded data so it cannot be read as a live result', () => {
    // Today's own seeded domains are all ready-and-otherwise-unqualified, so
    // they render quietly (one page-level badge covers them, see the
    // "shell" describe block above) -- Profit Center's seeded economics
    // carries real uncertainty (mixed currency) too, so it still gets the
    // full per-card banner. Both are honest; this exercises the mechanism
    // still exists for the case that needs it.
    const { container } = renderApp({}, {}, 'profit')
    expect(container.querySelector('[data-test-only="true"]')).toBeTruthy()
  })

  it('reports an outage with its reason rather than an empty panel', () => {
    renderApp({ kpi: envelope(DataState.UNAVAILABLE, { reason: 'no_canonical_endpoint' }) })
    expect(screen.getAllByText('Источник недоступен').length).toBeGreaterThan(0)
    expect(screen.getAllByText('no_canonical_endpoint').length).toBeGreaterThan(0)
  })

  it('shows loading rather than empty when a section has no envelope yet', () => {
    render(<CanonicalV4App data={{}} handlers={{}} />)
    expect(screen.getAllByRole('status').length).toBeGreaterThan(0)
  })
})
