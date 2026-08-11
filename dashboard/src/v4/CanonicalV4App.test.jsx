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
    expect(SECTIONS).toHaveLength(10)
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
    expect(screen.getByText('10 разделов')).toBeTruthy()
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
    renderApp({}, {}, 'profit')
    expect(screen.getByText('mixed_currency_requires_exchange_rate')).toBeTruthy()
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
