/**
 * V4Root binds the canonical client to the shell.
 *
 * The interesting behaviour is not what it renders when everything works —
 * it is what it refuses to claim when something is missing. A screen that
 * quietly reports "nothing waiting" or "active" on absent data is worse than
 * one that admits it does not know.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import V4Root from './V4Root'
import { DataState, envelope } from './contracts'

function clientWith({
  session,
  projection = null,
  health = null,
  projectToday = null,
  mediaOperations = null,
  publicationCalendar = null,
}) {
  return {
    session: vi.fn().mockResolvedValue(session),
    workspace: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { role: 'owner' } })),
    health: vi.fn().mockResolvedValue(health || envelope(DataState.UNAVAILABLE, { reason: 'not_checked' })),
    projection: vi.fn().mockResolvedValue(projection || envelope(DataState.UNAVAILABLE, { reason: 'not_checked' })),
    integrations: vi.fn().mockResolvedValue(envelope(DataState.EMPTY, { reason: 'nothing_declared' })),
    capabilities: vi.fn().mockResolvedValue(envelope(DataState.EMPTY, { reason: 'nothing_declared' })),
    thread: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { messages: [] } })),
    reports: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [] } })),
    fleet: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { accounts: [], summary: {} } })),
    accountFleetList: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], summary: { total: 0, ready: 0, partial: 0, unavailable: 0 } } })),
    accountFleetDetail: vi.fn(),
    accountEditionBinding: vi.fn().mockResolvedValue(envelope(DataState.EMPTY, {})),
    bindAccountEdition: vi.fn(),
    unbindAccountEdition: vi.fn(),
    pipeline: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], by_stage: {} } })),
    calendar: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { slots: [] } })),
    mediaOperations: vi.fn().mockResolvedValue(
      mediaOperations || envelope(DataState.READY, { data: { items: [], freshness: { complete: true } } }),
    ),
    publicationCalendar: vi.fn().mockResolvedValue(
      publicationCalendar || envelope(DataState.READY, { data: { items: [], freshness: { complete: true } } }),
    ),
    profitCenter: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { profit_by_currency: [], attribution: null } })),
    projectProfitCenter: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { periodStart: '2026-07-01T00:00:00Z', periodEnd: '2026-08-01T00:00:00Z', revenue: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, payouts: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, costs: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, contentCosts: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, profit: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, conversions: { status: 'empty', total: 0, attributed: 0, attribution_unknown: 0, pending: 0, reversed: 0, coverage: null, provenance: [], uncertainty: [] }, roi: { status: 'unavailable', uncertainty: [] }, roas: { status: 'unavailable', uncertainty: [] }, provenance: [], availability: {}, generatedAt: '2026-08-12T00:00:00Z' } })),
    projectToday: vi.fn().mockResolvedValue(
      projectToday || envelope(DataState.READY, { data: { recommendation: null, risk_alerts: null, decision_audit: null } }),
    ),
  }
}

const SCOPED_SESSION = envelope(DataState.READY, {
  data: {
    user: { id: 'user-1', email: 'owner@example.com' },
    active_context: { workspace_id: 'w-1', project_id: 'p-1' },
  },
})

describe('V4Root projection binding', () => {
  it('reads the projection with the server-supplied active_context only', async () => {
    const client = clientWith({ session: SCOPED_SESSION })
    render(<V4Root client={client} />)
    await waitFor(() => expect(client.projection).toHaveBeenCalled())
    const call = client.projection.mock.calls[0][0]
    expect(call.workspaceId).toBe('w-1')
    expect(call.projectId).toBe('p-1')
  })

  it('does not guess a scope when the session has no project', async () => {
    const client = clientWith({
      session: envelope(DataState.READY, { data: { user: { id: 'user-1', email: 'o@e.com' } } }),
    })
    render(<V4Root client={client} />)
    await waitFor(() => expect(client.session).toHaveBeenCalled())
    expect(client.projection).not.toHaveBeenCalled()
  })

  it('shows pending proposals from the projection on Approvals', async () => {
    const client = clientWith({
      session: SCOPED_SESSION,
      projection: envelope(DataState.READY, {
        data: {
          paused: false,
          awaiting_decision: [
            { action_id: 'a1', action_type: 'publication.publish', state: 'proposed', risk: 'high' },
          ],
          settled: [],
        },
      }),
    })
    render(<V4Root client={client} initialSection="approvals" />)
    expect(await screen.findByText('publication.publish')).toBeTruthy()
  })

  it('reports a refused projection instead of an empty approval queue', async () => {
    const client = clientWith({
      session: SCOPED_SESSION,
      projection: envelope(DataState.UNAVAILABLE, { reason: 'not_authorized' }),
    })
    const { container } = render(<V4Root client={client} initialSection="approvals" />)
    await waitFor(() => expect(container.textContent).toContain('not_authorized'))
    expect(container.textContent).not.toContain('Ничего не ждёт решения')
  })

  it('never claims the workspace is active while the pause state is unknown', async () => {
    const client = clientWith({
      session: SCOPED_SESSION,
      projection: envelope(DataState.UNAVAILABLE, { reason: 'not_authorized' }),
    })
    const { container } = render(<V4Root client={client} />)
    await waitFor(() => expect(container.textContent).toContain('Статус неизвестен'))
    expect(container.textContent).not.toContain('Активен')
  })

  it('reports a confirmed pause as stopped', async () => {
    const client = clientWith({
      session: SCOPED_SESSION,
      projection: envelope(DataState.READY, { data: { paused: true, awaiting_decision: [], settled: [] } }),
    })
    const { container } = render(<V4Root client={client} />)
    await waitFor(() => expect(container.textContent).toContain('Работа остановлена'))
  })

  it('reports a confirmed running workspace as active', async () => {
    const client = clientWith({
      session: SCOPED_SESSION,
      projection: envelope(DataState.READY, { data: { paused: false, awaiting_decision: [], settled: [] } }),
    })
    const { container } = render(<V4Root client={client} />)
    await waitFor(() => expect(container.textContent).toContain('Активен'))
  })

  it('never renders seeded fixtures', async () => {
    const client = clientWith({ session: SCOPED_SESSION })
    const { container } = render(<V4Root client={client} />)
    await waitFor(() => expect(client.session).toHaveBeenCalled())
    expect(container.textContent).not.toContain('Тестовые данные')
  })
})

describe('decision permissions', () => {
  const proposal = { action_id: 'a1', action_type: 'publication.publish', state: 'proposed', risk: 'high' }

  function renderWith(permissions) {
    const client = clientWith({
      session: SCOPED_SESSION,
      projection: envelope(DataState.READY, {
        data: { paused: false, awaiting_decision: [proposal], settled: [], permissions },
      }),
    })
    return render(
      <V4Root client={client} initialSection="approvals" />,
    )
  }

  it('does not offer a decision the caller may not make', async () => {
    const { container } = renderWith([
      { capability: 'publication.publish', available: false, reason: 'capability_unavailable', allowed_roles: ['owner'] },
    ])
    await waitFor(() => expect(container.querySelector('.v4-decisions')).toBeTruthy())
    expect(container.querySelector('.v4-decisions').getAttribute('data-decidable')).toBe('false')
    for (const button of container.querySelectorAll('.v4-decision')) {
      expect(button.disabled).toBe(true)
    }
  })

  it('treats an action the permission list never mentions as not permitted', async () => {
    const { container } = renderWith([
      { capability: 'report.preview', available: true, reason: null, allowed_roles: ['owner'] },
    ])
    await waitFor(() => expect(container.querySelector('.v4-decisions')).toBeTruthy())
    expect(container.querySelector('.v4-decisions').getAttribute('data-decidable')).toBe('false')
  })

  it('offers the decision when the caller may make it', async () => {
    const { container } = renderWith([
      { capability: 'publication.publish', available: true, reason: null, allowed_roles: ['owner'] },
    ])
    await waitFor(() => expect(container.querySelector('.v4-decisions')).toBeTruthy())
    expect(container.querySelector('.v4-decisions').getAttribute('data-decidable')).toBe('true')
  })
})

describe('sending a decision', () => {
  const proposal = { action_id: 'a1', action_type: 'publication.publish', state: 'proposed', risk: 'high' }
  const permissions = [
    { capability: 'publication.publish', available: true, reason: null, allowed_roles: ['owner'] },
  ]

  function clientForDecision(mutateResult) {
    return {
      session: vi.fn().mockResolvedValue(SCOPED_SESSION),
      workspace: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { role: 'owner' } })),
      health: vi.fn().mockResolvedValue(envelope(DataState.UNAVAILABLE, { reason: 'not_checked' })),
      projection: vi.fn().mockResolvedValue(
        envelope(DataState.READY, {
          data: { paused: false, awaiting_decision: [proposal], settled: [], permissions },
        }),
      ),
      integrations: vi.fn().mockResolvedValue(envelope(DataState.EMPTY, { reason: 'nothing_declared' })),
      capabilities: vi.fn().mockResolvedValue(envelope(DataState.EMPTY, { reason: 'nothing_declared' })),
      thread: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { messages: [] } })),
      reports: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [] } })),
      fleet: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { accounts: [], summary: {} } })),
      accountFleetList: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], summary: { total: 0, ready: 0, partial: 0, unavailable: 0 } } })),
      accountFleetDetail: vi.fn(),
      pipeline: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], by_stage: {} } })),
    calendar: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { slots: [] } })),
      mediaOperations: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], freshness: { complete: true } } })),
      publicationCalendar: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], freshness: { complete: true } } })),
      profitCenter: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { profit_by_currency: [], attribution: null } })),
      projectProfitCenter: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { periodStart: '2026-07-01T00:00:00Z', periodEnd: '2026-08-01T00:00:00Z', revenue: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, payouts: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, costs: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, contentCosts: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, profit: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, conversions: { status: 'empty', total: 0, attributed: 0, attribution_unknown: 0, pending: 0, reversed: 0, coverage: null, provenance: [], uncertainty: [] }, roi: { status: 'unavailable', uncertainty: [] }, roas: { status: 'unavailable', uncertainty: [] }, provenance: [], availability: {}, generatedAt: '2026-08-12T00:00:00Z' } })),
      projectToday: vi.fn().mockResolvedValue(
        envelope(DataState.READY, { data: { recommendation: null, risk_alerts: null, decision_audit: null } }),
      ),
      mutate: vi.fn().mockResolvedValue(mutateResult),
    }
  }

  it('names the proposal by id and never sends a confirmation token', async () => {
    const client = clientForDecision(envelope(DataState.READY, { data: { state: 'approved' } }))
    const { container } = render(<V4Root client={client} initialSection="approvals" />)
    await waitFor(() => expect(container.querySelector('.v4-decision--approve')).toBeTruthy())
    fireEvent.click(container.querySelector('.v4-decision--approve'))

    await waitFor(() => expect(client.mutate).toHaveBeenCalled())
    const call = client.mutate.mock.calls[0][0]
    expect(call.command).toBe('action.confirm')
    expect(call.payload).toEqual({ action_id: 'a1' })
    expect(JSON.stringify(call)).not.toContain('confirmation_token')
  })

  it('re-reads the projection instead of flipping the row locally', async () => {
    const client = clientForDecision(envelope(DataState.READY, { data: { state: 'approved' } }))
    const { container } = render(<V4Root client={client} initialSection="approvals" />)
    await waitFor(() => expect(client.projection).toHaveBeenCalledTimes(1))
    fireEvent.click(container.querySelector('.v4-decision--approve'))
    await waitFor(() => expect(client.projection).toHaveBeenCalledTimes(2))
  })

  it('shows a refused decision on the row rather than swallowing it', async () => {
    const client = clientForDecision(envelope(DataState.UNAVAILABLE, { reason: 'approval_forbidden' }))
    const { container } = render(<V4Root client={client} initialSection="approvals" />)
    await waitFor(() => expect(container.querySelector('.v4-decision--approve')).toBeTruthy())
    fireEvent.click(container.querySelector('.v4-decision--approve'))
    await waitFor(() => expect(container.querySelector('[data-decision="failed"]')).toBeTruthy())
    expect(container.textContent).toContain('approval_forbidden')
  })

  it('uses a different idempotency key for a different decision', async () => {
    const client = clientForDecision(envelope(DataState.READY, { data: { state: 'approved' } }))
    const { container } = render(<V4Root client={client} initialSection="approvals" />)
    await waitFor(() => expect(container.querySelector('.v4-decision--approve')).toBeTruthy())
    fireEvent.click(container.querySelector('.v4-decision--approve'))
    await waitFor(() => expect(client.mutate).toHaveBeenCalledTimes(1))
    fireEvent.click(container.querySelector('.v4-decision--reject'))
    await waitFor(() => expect(client.mutate).toHaveBeenCalledTimes(2))

    const [first, second] = client.mutate.mock.calls.map(call => call[0].idempotencyKey)
    expect(first).not.toBe(second)
    for (const key of [first, second]) {
      expect(key.length).toBeGreaterThanOrEqual(8)
      expect(key.length).toBeLessThanOrEqual(200)
    }
  })

  it('leaves the controls inert when there is no project scope', async () => {
    const client = {
      session: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { user: { id: 'u', email: 'e' } } })),
      health: vi.fn().mockResolvedValue(envelope(DataState.UNAVAILABLE, { reason: 'not_checked' })),
      projection: vi.fn(),
      integrations: vi.fn().mockResolvedValue(envelope(DataState.EMPTY, { reason: 'nothing_declared' })),
      capabilities: vi.fn().mockResolvedValue(envelope(DataState.EMPTY, { reason: 'nothing_declared' })),
      thread: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { messages: [] } })),
      reports: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [] } })),
      fleet: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { accounts: [], summary: {} } })),
      accountFleetList: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], summary: { total: 0, ready: 0, partial: 0, unavailable: 0 } } })),
      accountFleetDetail: vi.fn(),
      pipeline: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], by_stage: {} } })),
    calendar: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { slots: [] } })),
      mediaOperations: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], freshness: { complete: true } } })),
      publicationCalendar: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], freshness: { complete: true } } })),
      profitCenter: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { profit_by_currency: [], attribution: null } })),
      projectProfitCenter: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { periodStart: '2026-07-01T00:00:00Z', periodEnd: '2026-08-01T00:00:00Z', revenue: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, payouts: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, costs: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, contentCosts: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, profit: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, conversions: { status: 'empty', total: 0, attributed: 0, attribution_unknown: 0, pending: 0, reversed: 0, coverage: null, provenance: [], uncertainty: [] }, roi: { status: 'unavailable', uncertainty: [] }, roas: { status: 'unavailable', uncertainty: [] }, provenance: [], availability: {}, generatedAt: '2026-08-12T00:00:00Z' } })),
      projectToday: vi.fn().mockResolvedValue(
        envelope(DataState.READY, { data: { recommendation: null, risk_alerts: null, decision_audit: null } }),
      ),
      mutate: vi.fn(),
    }
    const { container } = render(<V4Root client={client} initialSection="approvals" />)
    await waitFor(() => expect(client.session).toHaveBeenCalled())
    expect(client.mutate).not.toHaveBeenCalled()
    expect(container.querySelector('.v4-decision--approve')).toBeFalsy()
  })
})

describe('account fleet binding', () => {
  function clientWithFleet(fleetResult) {
    return {
      session: vi.fn().mockResolvedValue(SCOPED_SESSION),
      workspace: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { role: 'owner' } })),
      health: vi.fn().mockResolvedValue(envelope(DataState.UNAVAILABLE, { reason: 'not_checked' })),
      projection: vi.fn().mockResolvedValue(envelope(DataState.UNAVAILABLE, { reason: 'not_checked' })),
      integrations: vi.fn().mockResolvedValue(envelope(DataState.EMPTY, { reason: 'nothing_declared' })),
      capabilities: vi.fn().mockResolvedValue(envelope(DataState.EMPTY, { reason: 'nothing_declared' })),
      thread: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { messages: [] } })),
      reports: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [] } })),
      fleet: vi.fn().mockResolvedValue(fleetResult),
      // A non-empty default so this describe block's assertions about the
      // legacy fleet card's own "Аккаунтов нет" text are never coincidentally
      // satisfied by the separate, additive canonical card instead -- the two
      // bindings are independent and neither test suite should leak into the
      // other's text expectations.
      accountFleetList: vi.fn().mockResolvedValue(
        envelope(DataState.READY, {
          data: {
            items: [
              {
                account_id: 'canonical-acc-1',
                workspace_id: 'w-1',
                project_id: 'p-1',
                display_name: 'Canonical account',
                platform: 'tiktok',
                status: 'active',
                risk_class: 'white',
                health: 'healthy',
                safety: 'normal',
                health_score: 90,
                publishable: true,
                health_reasons: [],
                version: 1,
                created_at: '2026-08-01T00:00:00Z',
                updated_at: '2026-08-01T00:00:00Z',
                freshness: 'fresh',
                provenance: 'mixed',
                availability: 'ready',
                edition_binding: { status: 'unavailable', edition_ids: [], reason: 'account_edition_identifier_not_persisted' },
                audit: { actor_id: 'health-worker', occurred_at: '2026-08-01T00:00:00Z', source: 'account_health_events' },
              },
            ],
            summary: { total: 1, ready: 1, partial: 0, unavailable: 0 },
          },
        }),
      ),
      accountFleetDetail: vi.fn(),
      pipeline: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], by_stage: {} } })),
    calendar: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { slots: [] } })),
      mediaOperations: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], freshness: { complete: true } } })),
      publicationCalendar: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], freshness: { complete: true } } })),
      profitCenter: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { profit_by_currency: [], attribution: null } })),
      projectProfitCenter: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { periodStart: '2026-07-01T00:00:00Z', periodEnd: '2026-08-01T00:00:00Z', revenue: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, payouts: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, costs: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, contentCosts: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, profit: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, conversions: { status: 'empty', total: 0, attributed: 0, attribution_unknown: 0, pending: 0, reversed: 0, coverage: null, provenance: [], uncertainty: [] }, roi: { status: 'unavailable', uncertainty: [] }, roas: { status: 'unavailable', uncertainty: [] }, provenance: [], availability: {}, generatedAt: '2026-08-12T00:00:00Z' } })),
      projectToday: vi.fn().mockResolvedValue(
        envelope(DataState.READY, { data: { recommendation: null, risk_alerts: null, decision_audit: null } }),
      ),
    }
  }

  it('shows accounts and the summary from one fleet read', async () => {
    const client = clientWithFleet(
      envelope(DataState.READY, {
        data: {
          accounts: [
            {
              account_id: 'acc-1',
              project_id: 'p-1',
              health: 'degraded',
              safety: 'normal',
              publishable: true,
              reasons: ['proxy_unhealthy'],
            },
          ],
          summary: { total: 1, publishable: 1, needs_attention: 1, warming: 0 },
        },
      }),
    )
    const { container } = render(<V4Root client={client} initialSection="accounts" />)
    await waitFor(() => expect(container.textContent).toContain('acc-1'))
    expect(container.textContent).toContain('1')
  })

  it('reports a refused fleet read instead of an empty table', async () => {
    const client = clientWithFleet(envelope(DataState.UNAVAILABLE, { reason: 'not_authorized' }))
    const { container } = render(<V4Root client={client} initialSection="accounts" />)
    await waitFor(() => expect(container.textContent).toContain('not_authorized'))
    expect(container.textContent).not.toContain('Аккаунтов нет')
  })
})

describe('account fleet canonical read model wiring (list_accounts/get_account, PR #166)', () => {
  const ACCOUNT_ITEM = {
    account_id: 'canonical-acc-1',
    workspace_id: 'w-1',
    project_id: 'p-1',
    display_name: 'Canonical account',
    platform: 'tiktok',
    status: 'active',
    risk_class: 'white',
    health: 'healthy',
    safety: 'normal',
    health_score: 90,
    publishable: true,
    health_reasons: [],
    version: 1,
    created_at: '2026-08-01T00:00:00Z',
    updated_at: '2026-08-01T00:00:00Z',
    freshness: 'fresh',
    provenance: 'mixed',
    availability: 'ready',
    edition_binding: { status: 'unavailable', edition_ids: [], reason: 'account_edition_identifier_not_persisted' },
    audit: { actor_id: 'health-worker', occurred_at: '2026-08-01T00:00:00Z', source: 'account_health_events' },
  }

  function clientForCanonicalFleet(overrides = {}) {
    return {
      ...clientWith({ session: SCOPED_SESSION }),
      // Non-empty so this block's own assertions are never coincidentally
      // satisfied by the separate, untouched legacy fleet card instead.
      fleet: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { accounts: [{ account_id: 'legacy-acc-1', project_id: 'p-1', health: 'healthy', safety: 'normal', publishable: true, reasons: [] }], summary: {} } })),
      accountFleetList: vi.fn().mockResolvedValue(
        envelope(DataState.READY, { data: { items: [ACCOUNT_ITEM], summary: { total: 1, ready: 1, partial: 0, unavailable: 0 } } }),
      ),
      accountFleetDetail: vi.fn(),
      ...overrides,
    }
  }

  it('reads with the exact server-supplied workspace and project scope, never a guessed or partial one', async () => {
    const client = clientForCanonicalFleet()
    render(<V4Root client={client} initialSection="accounts" />)
    await waitFor(() => expect(client.accountFleetList).toHaveBeenCalled())
    const call = client.accountFleetList.mock.calls[0][0]
    expect(call.workspaceId).toBe('w-1')
    expect(call.projectId).toBe('p-1')
  })

  it('eventually shows the real ready data once an in-flight read resolves, never a fabricated interim value', async () => {
    let resolveFn
    const client = clientForCanonicalFleet({
      accountFleetList: vi.fn().mockReturnValue(new Promise(resolve => { resolveFn = resolve })),
    })
    const { container } = render(<V4Root client={client} initialSection="accounts" />)
    await waitFor(() => expect(client.accountFleetList).toHaveBeenCalled())
    expect(container.textContent).not.toContain('Canonical account')
    resolveFn(envelope(DataState.READY, { data: { items: [ACCOUNT_ITEM], summary: { total: 1, ready: 1, partial: 0, unavailable: 0 } } }))
    await waitFor(() => expect(container.textContent).toContain('Canonical account'))
  })

  it('shows the real empty project honestly, distinct from unavailable', async () => {
    const client = clientForCanonicalFleet({
      accountFleetList: vi.fn().mockResolvedValue(envelope(DataState.EMPTY, {})),
    })
    const { container } = render(<V4Root client={client} initialSection="accounts" />)
    await waitFor(() => expect(client.accountFleetList).toHaveBeenCalled())
    await waitFor(() => expect(container.textContent).toContain('Данных нет'))
  })

  it('shows a partial answer (e.g. the health-events source failed) as partial, never a false ready', async () => {
    const client = clientForCanonicalFleet({
      accountFleetList: vi.fn().mockResolvedValue(
        envelope(DataState.PARTIAL, { data: { items: [{ ...ACCOUNT_ITEM, availability: 'partial' }], summary: { total: 1, ready: 0, partial: 1, unavailable: 0 } } }),
      ),
    })
    const { container } = render(<V4Root client={client} initialSection="accounts" />)
    await waitFor(() => expect(container.textContent).toContain('Canonical account'))
    expect(container.querySelector('.v4-state--partial')).toBeTruthy()
  })

  it('shows a structured registry-down read as unavailable with its real reason', async () => {
    const client = clientForCanonicalFleet({
      accountFleetList: vi.fn().mockResolvedValue(envelope(DataState.UNAVAILABLE, { reason: 'dashboard_data_not_configured' })),
    })
    const { container } = render(<V4Root client={client} initialSection="accounts" />)
    await waitFor(() => expect(container.textContent).toContain('dashboard_data_not_configured'))
  })

  it.each([
    ['401 (no session)', 'session_required'],
    ['403 (workspace role denied)', 'workspace_role_denied'],
    ['404 (project-scope guard)', 'project_scope_not_found'],
  ])('shows %s as unavailable, never as an empty fleet', async (_label, reason) => {
    const client = clientForCanonicalFleet({
      accountFleetList: vi.fn().mockResolvedValue(envelope(DataState.UNAVAILABLE, { reason })),
    })
    const { container } = render(<V4Root client={client} initialSection="accounts" />)
    await waitFor(() => expect(container.textContent).toContain(reason))
    expect(container.textContent).not.toContain('Аккаунтов нет.')
  })

  it('opens the real detail endpoint with full workspace/project/account scope when a row is selected', async () => {
    const client = clientForCanonicalFleet({
      accountFleetDetail: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { item: ACCOUNT_ITEM } })),
    })
    const { container } = render(<V4Root client={client} initialSection="accounts" />)
    await waitFor(() => expect(client.accountFleetList).toHaveBeenCalled())
    fireEvent.click(screen.getByRole('button', { name: 'Подробнее' }))
    await waitFor(() => expect(client.accountFleetDetail).toHaveBeenCalled())
    const call = client.accountFleetDetail.mock.calls[0][0]
    expect(call.workspaceId).toBe('w-1')
    expect(call.projectId).toBe('p-1')
    expect(call.accountId).toBe('canonical-acc-1')
    await waitFor(() => expect(container.textContent).toContain('Детали аккаунта'))
  })

  it('shows a cross-project/missing account detail as an honest not-found, never leaking data from another scope', async () => {
    const client = clientForCanonicalFleet({
      accountFleetDetail: vi.fn().mockResolvedValue(envelope(DataState.EMPTY, { reason: 'account_not_found' })),
    })
    const { container } = render(<V4Root client={client} initialSection="accounts" />)
    await waitFor(() => expect(client.accountFleetList).toHaveBeenCalled())
    fireEvent.click(screen.getByRole('button', { name: 'Подробнее' }))
    await waitFor(() => expect(container.textContent).toContain('account_not_found'))
    expect(container.textContent).not.toContain('Версия:')
  })

  it("marks the Account Edition binding honestly unavailable, with the backend's real reason -- no relationship is guessed", async () => {
    const client = clientForCanonicalFleet()
    const { container } = render(<V4Root client={client} initialSection="accounts" />)
    await waitFor(() => expect(container.textContent).toContain('account_edition_identifier_not_persisted'))
  })

  it('never calls the legacy control-surfaces mutate() transport for any of this read-only binding\'s requests', async () => {
    const client = clientForCanonicalFleet({ mutate: vi.fn() })
    render(<V4Root client={client} initialSection="accounts" />)
    await waitFor(() => expect(client.accountFleetList).toHaveBeenCalled())
    fireEvent.click(screen.getByRole('button', { name: 'Подробнее' }))
    await waitFor(() => expect(client.accountFleetDetail).toHaveBeenCalled())
    expect(client.mutate).not.toHaveBeenCalled()
  })

  it('does not read the legacy control-surfaces/fleet route through this binding -- fleet() and accountFleetList() are called independently', async () => {
    const client = clientForCanonicalFleet()
    render(<V4Root client={client} initialSection="accounts" />)
    await waitFor(() => expect(client.accountFleetList).toHaveBeenCalledTimes(1))
    expect(client.fleet).toHaveBeenCalledTimes(1)
  })

  it('offers no detail action and never reads account detail when there is no project scope', async () => {
    const client = {
      ...clientWith({ session: envelope(DataState.READY, { data: { user: { id: 'u', email: 'e' } } }) }),
      accountFleetList: vi.fn(),
      accountFleetDetail: vi.fn(),
    }
    const { container } = render(<V4Root client={client} initialSection="accounts" />)
    await waitFor(() => expect(client.session).toHaveBeenCalled())
    expect(client.accountFleetList).not.toHaveBeenCalled()
    expect(container.querySelector('.v4-decision')).toBeFalsy()
  })
})

describe('canonical Account Edition binding management (bind/unbind, PR #172)', () => {
  const ACCOUNT_ITEM = {
    account_id: 'canonical-acc-1',
    workspace_id: 'w-1',
    project_id: 'p-1',
    display_name: 'Canonical account',
    platform: 'tiktok',
    status: 'active',
    risk_class: 'white',
    health: 'healthy',
    safety: 'normal',
    health_score: 90,
    publishable: true,
    health_reasons: [],
    version: 1,
    created_at: '2026-08-01T00:00:00Z',
    updated_at: '2026-08-01T00:00:00Z',
    freshness: 'fresh',
    provenance: 'mixed',
    availability: 'ready',
    edition_binding: { status: 'unavailable', edition_ids: [], reason: 'account_edition_identifier_not_persisted' },
    audit: { actor_id: 'health-worker', occurred_at: '2026-08-01T00:00:00Z', source: 'account_health_events' },
  }

  const BINDING_ITEM = {
    binding_id: 'binding-1',
    workspace_id: 'w-1',
    project_id: 'p-1',
    account_id: 'canonical-acc-1',
    account_edition_id: 'ed11ed11-1111-4111-8111-111111111111',
    state: 'active',
    version: 2,
    created_at: '2026-08-10T00:00:00Z',
    updated_at: '2026-08-10T00:00:00Z',
    provenance: 'account_edition_bindings',
  }

  function clientForBinding(overrides = {}) {
    return {
      ...clientWith({ session: SCOPED_SESSION }),
      fleet: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { accounts: [], summary: {} } })),
      accountFleetList: vi.fn().mockResolvedValue(
        envelope(DataState.READY, { data: { items: [ACCOUNT_ITEM], summary: { total: 1, ready: 1, partial: 0, unavailable: 0 } } }),
      ),
      accountFleetDetail: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { item: ACCOUNT_ITEM } })),
      accountEditionBinding: vi.fn().mockResolvedValue(envelope(DataState.EMPTY, {})),
      bindAccountEdition: vi.fn(),
      unbindAccountEdition: vi.fn(),
      ...overrides,
    }
  }

  async function openAccountDetail(client) {
    const view = render(<V4Root client={client} initialSection="accounts" />)
    await waitFor(() => expect(client.accountFleetList).toHaveBeenCalled())
    fireEvent.click(view.getByRole('button', { name: 'Подробнее' }))
    await waitFor(() => expect(client.accountEditionBinding).toHaveBeenCalled())
    return view
  }

  it('reads the binding with full workspace/project/account scope, never guessed', async () => {
    const client = clientForBinding()
    await openAccountDetail(client)
    const call = client.accountEditionBinding.mock.calls[0][0]
    expect(call.workspaceId).toBe('w-1')
    expect(call.projectId).toBe('p-1')
    expect(call.accountId).toBe('canonical-acc-1')
  })

  it('renders a real active binding honestly, labelling account_edition_id as an edition identifier, never as account_reference', async () => {
    const client = clientForBinding({
      accountEditionBinding: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { item: BINDING_ITEM } })),
    })
    const { container } = await openAccountDetail(client)
    await waitFor(() => expect(container.textContent).toContain(BINDING_ITEM.binding_id))
    expect(container.textContent).toContain('Account Edition ID')
    expect(container.textContent).toContain(BINDING_ITEM.account_edition_id)
  })

  it('shows an unresolved binding (registry unavailable) honestly, with the real server reason', async () => {
    const client = clientForBinding({
      accountEditionBinding: vi.fn().mockResolvedValue(envelope(DataState.UNAVAILABLE, { reason: 'project_scope_unavailable' })),
    })
    const { container } = await openAccountDetail(client)
    await waitFor(() => expect(container.textContent).toContain('project_scope_unavailable'))
  })

  it('shows a genuinely empty (no active binding) account honestly, distinct from unavailable', async () => {
    const client = clientForBinding()
    const { getByText } = await openAccountDetail(client)
    await waitFor(() => expect(getByText('Account Edition — текущая привязка')).toBeTruthy())
    const card = getByText('Account Edition — текущая привязка').closest('.v4-card')
    expect(card.textContent).toContain('Данных нет')
    expect(card.querySelector('[data-state="empty"]')).toBeTruthy()
  })

  it.each([
    ['401 (no session)', 'session_required'],
    ['403 (workspace role denied)', 'workspace_role_denied'],
    ['404 (project-scope guard)', 'project_scope_not_found'],
  ])('remaps %s to an honest unavailable state, not a fabricated empty binding', async (_label, reason) => {
    const client = clientForBinding({
      accountEditionBinding: vi.fn().mockResolvedValue(envelope(DataState.UNAVAILABLE, { reason })),
    })
    const { container } = await openAccountDetail(client)
    await waitFor(() => expect(container.textContent).toContain(reason))
  })

  it('cross-project/cross-workspace scope mismatch is denied honestly, never rendered as this project\'s empty binding', async () => {
    const client = clientForBinding({
      accountEditionBinding: vi.fn().mockResolvedValue(envelope(DataState.UNAVAILABLE, { reason: 'project_scope_not_found' })),
    })
    const { container, getByText } = await openAccountDetail(client)
    await waitFor(() => expect(container.textContent).toContain('project_scope_not_found'))
    const card = getByText('Account Edition — текущая привязка').closest('.v4-card')
    expect(card.querySelector('[data-state="empty"]')).toBeFalsy()
    expect(card.querySelector('[data-state="unavailable"]')).toBeTruthy()
  })

  it('owner sees the bind/unbind form; non-owner sees a read-only denial with no form and no mutation', async () => {
    const ownerClient = clientForBinding()
    const ownerView = await openAccountDetail(ownerClient)
    await waitFor(() => expect(ownerView.container.querySelector('input[placeholder^="00000000"]')).toBeTruthy())
    ownerView.unmount()

    const nonOwnerClient = clientForBinding({
      workspace: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { role: 'admin' } })),
    })
    const { container: nonOwnerContainer } = await openAccountDetail(nonOwnerClient)
    await waitFor(() => expect(nonOwnerContainer.textContent).toContain('Недоступно для вашей роли (admin)'))
    expect(nonOwnerContainer.querySelector('input[placeholder^="00000000"]')).toBeFalsy()
    expect(nonOwnerClient.bindAccountEdition).not.toHaveBeenCalled()
  })

  it('owner bind: sends the real fields, shows the server outcome, then re-reads the binding -- never applies an optimistic result', async () => {
    let resolveBind
    const client = clientForBinding({
      bindAccountEdition: vi.fn().mockReturnValue(new Promise(resolve => { resolveBind = resolve })),
    })
    const { container } = await openAccountDetail(client)
    const editionInput = container.querySelector('input[placeholder^="00000000"]')
    fireEvent.change(editionInput, { target: { value: BINDING_ITEM.account_edition_id } })
    fireEvent.click(screen.getByRole('button', { name: 'Привязать' }))
    await waitFor(() => expect(client.bindAccountEdition).toHaveBeenCalled())
    const call = client.bindAccountEdition.mock.calls[0][0]
    expect(call.workspaceId).toBe('w-1')
    expect(call.projectId).toBe('p-1')
    expect(call.accountId).toBe('canonical-acc-1')
    expect(call.accountEditionId).toBe(BINDING_ITEM.account_edition_id)
    expect(typeof call.idempotencyKey).toBe('string')
    expect(client.accountEditionBinding).toHaveBeenCalledTimes(1)
    resolveBind(envelope(DataState.READY, { data: { item: BINDING_ITEM } }))
    await waitFor(() => expect(container.textContent).toContain('Привязка выполнена'))
    await waitFor(() => expect(client.accountEditionBinding).toHaveBeenCalledTimes(2))
  })

  it("owner unbind: uses the currently-known item's own account_edition_id/version, shows the outcome, then re-reads", async () => {
    let resolveUnbind
    const client = clientForBinding({
      accountEditionBinding: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { item: BINDING_ITEM } })),
      unbindAccountEdition: vi.fn().mockReturnValue(new Promise(resolve => { resolveUnbind = resolve })),
    })
    const { container } = await openAccountDetail(client)
    await waitFor(() => expect(container.textContent).toContain(BINDING_ITEM.binding_id))
    fireEvent.click(screen.getByRole('button', { name: `Отвязать текущую (${BINDING_ITEM.account_edition_id})` }))
    await waitFor(() => expect(client.unbindAccountEdition).toHaveBeenCalled())
    const call = client.unbindAccountEdition.mock.calls[0][0]
    expect(call.accountEditionId).toBe(BINDING_ITEM.account_edition_id)
    expect(call.expectedVersion).toBe(BINDING_ITEM.version)
    expect(client.accountEditionBinding).toHaveBeenCalledTimes(1)
    resolveUnbind(envelope(DataState.EMPTY, {}))
    await waitFor(() => expect(container.textContent).toContain('Отвязка выполнена.'))
    await waitFor(() => expect(client.accountEditionBinding).toHaveBeenCalledTimes(2))
  })

  it('shows a stale-version conflict from bind honestly, as a conflict -- not a silent failure or success', async () => {
    const client = clientForBinding({
      bindAccountEdition: vi.fn().mockResolvedValue(envelope(DataState.PARTIAL, { reason: 'dashboard_data_conflict' })),
    })
    const { container } = await openAccountDetail(client)
    const editionInput = container.querySelector('input[placeholder^="00000000"]')
    fireEvent.change(editionInput, { target: { value: BINDING_ITEM.account_edition_id } })
    fireEvent.click(screen.getByRole('button', { name: 'Привязать' }))
    await waitFor(() => expect(container.textContent).toContain('Конфликт версии'))
    expect(container.textContent).toContain('dashboard_data_conflict')
  })

  it("shows a 403 denial from bind honestly, as a denial -- the owner-only gate is still the server's own", async () => {
    const client = clientForBinding({
      bindAccountEdition: vi.fn().mockResolvedValue(envelope(DataState.UNAVAILABLE, { reason: 'owner_required' })),
    })
    const { container } = await openAccountDetail(client)
    const editionInput = container.querySelector('input[placeholder^="00000000"]')
    fireEvent.change(editionInput, { target: { value: BINDING_ITEM.account_edition_id } })
    fireEvent.click(screen.getByRole('button', { name: 'Привязать' }))
    await waitFor(() => expect(container.textContent).toContain('Backend отклонил привязку'))
    expect(container.textContent).toContain('owner_required')
  })

  it('shows a generic 422 rejection from bind honestly, as a failure -- never invents a more specific code than the backend gave', async () => {
    const client = clientForBinding({
      bindAccountEdition: vi.fn().mockResolvedValue(envelope(DataState.ERROR, { reason: 'dashboard_data_mutation_rejected' })),
    })
    const { container } = await openAccountDetail(client)
    const editionInput = container.querySelector('input[placeholder^="00000000"]')
    fireEvent.change(editionInput, { target: { value: BINDING_ITEM.account_edition_id } })
    fireEvent.click(screen.getByRole('button', { name: 'Привязать' }))
    await waitFor(() => expect(container.textContent).toContain('Не удалось привязать'))
    expect(container.textContent).toContain('dashboard_data_mutation_rejected')
  })

  it('never calls the legacy control-surfaces mutate() transport for bind/unbind', async () => {
    let resolveBind
    const client = clientForBinding({
      mutate: vi.fn(),
      bindAccountEdition: vi.fn().mockReturnValue(new Promise(resolve => { resolveBind = resolve })),
    })
    const { container } = await openAccountDetail(client)
    const editionInput = container.querySelector('input[placeholder^="00000000"]')
    fireEvent.change(editionInput, { target: { value: BINDING_ITEM.account_edition_id } })
    fireEvent.click(screen.getByRole('button', { name: 'Привязать' }))
    await waitFor(() => expect(client.bindAccountEdition).toHaveBeenCalled())
    resolveBind(envelope(DataState.READY, { data: { item: BINDING_ITEM } }))
    await waitFor(() => expect(container.textContent).toContain('Привязка выполнена'))
    expect(client.mutate).not.toHaveBeenCalled()
  })

  it('does not offer bind/unbind controls and never reads the binding when there is no project scope', async () => {
    const client = {
      ...clientWith({ session: envelope(DataState.READY, { data: { user: { id: 'u', email: 'e' } } }) }),
      accountFleetList: vi.fn(),
      accountFleetDetail: vi.fn(),
      accountEditionBinding: vi.fn(),
    }
    render(<V4Root client={client} initialSection="accounts" />)
    await waitFor(() => expect(client.session).toHaveBeenCalled())
    expect(client.accountFleetList).not.toHaveBeenCalled()
    expect(client.accountEditionBinding).not.toHaveBeenCalled()
  })
})

describe('content pipeline binding', () => {
  function clientWithPipeline(pipelineResult, calendarResult = envelope(DataState.READY, { data: { slots: [] } })) {
    return {
      session: vi.fn().mockResolvedValue(SCOPED_SESSION),
      workspace: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { role: 'owner' } })),
      health: vi.fn().mockResolvedValue(envelope(DataState.UNAVAILABLE, { reason: 'not_checked' })),
      projection: vi.fn().mockResolvedValue(envelope(DataState.UNAVAILABLE, { reason: 'not_checked' })),
      integrations: vi.fn().mockResolvedValue(envelope(DataState.EMPTY, { reason: 'nothing_declared' })),
      capabilities: vi.fn().mockResolvedValue(envelope(DataState.EMPTY, { reason: 'nothing_declared' })),
      thread: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { messages: [] } })),
      reports: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [] } })),
      fleet: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { accounts: [], summary: {} } })),
      accountFleetList: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], summary: { total: 0, ready: 0, partial: 0, unavailable: 0 } } })),
      accountFleetDetail: vi.fn(),
      pipeline: vi.fn().mockResolvedValue(pipelineResult),
      calendar: vi.fn().mockResolvedValue(calendarResult),
      mediaOperations: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], freshness: { complete: true } } })),
      publicationCalendar: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], freshness: { complete: true } } })),
      profitCenter: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { profit_by_currency: [], attribution: null } })),
      projectProfitCenter: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { periodStart: '2026-07-01T00:00:00Z', periodEnd: '2026-08-01T00:00:00Z', revenue: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, payouts: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, costs: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, contentCosts: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, profit: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, conversions: { status: 'empty', total: 0, attributed: 0, attribution_unknown: 0, pending: 0, reversed: 0, coverage: null, provenance: [], uncertainty: [] }, roi: { status: 'unavailable', uncertainty: [] }, roas: { status: 'unavailable', uncertainty: [] }, provenance: [], availability: {}, generatedAt: '2026-08-12T00:00:00Z' } })),
      projectToday: vi.fn().mockResolvedValue(
        envelope(DataState.READY, { data: { recommendation: null, risk_alerts: null, decision_audit: null } }),
      ),
    }
  }

  it('shows lineage items and stage counts from one pipeline read', async () => {
    const client = clientWithPipeline(
      envelope(DataState.READY, {
        data: {
          items: [{ artifact_id: 'art-1', stage: 'master', moderation: 'passed', project_id: 'p-1' }],
          by_stage: { blueprint: 1, master: 1 },
        },
      }),
    )
    const { container } = render(<V4Root client={client} initialSection="content" />)
    await waitFor(() => expect(container.textContent).toContain('art-1'))
  })

  it('reports a refused pipeline read instead of an empty conveyor', async () => {
    const client = clientWithPipeline(envelope(DataState.UNAVAILABLE, { reason: 'not_authorized' }))
    const { container } = render(<V4Root client={client} initialSection="content" />)
    await waitFor(() => expect(container.textContent).toContain('not_authorized'))
    expect(container.textContent).not.toContain('В конвейере пусто')
  })

  it('shows a scheduled slot from one calendar read', async () => {
    const client = clientWithPipeline(
      envelope(DataState.READY, { data: { items: [], by_stage: {} } }),
      envelope(DataState.READY, {
        data: {
          slots: [
            {
              slot_id: 'slot-1',
              account_id: 'acc-1',
              scheduled_at: '2026-08-07T12:00:00Z',
              platform: 'tiktok',
              artifact_id: 'art-1',
              state: 'scheduled',
            },
          ],
        },
      }),
    )
    const { container } = render(<V4Root client={client} initialSection="content" />)
    await waitFor(() => expect(container.textContent).toContain('acc-1'))
    expect(container.textContent).toContain('tiktok')
  })

  it('reports a refused calendar read instead of an empty schedule', async () => {
    const client = clientWithPipeline(
      envelope(DataState.READY, { data: { items: [], by_stage: {} } }),
      envelope(DataState.UNAVAILABLE, { reason: 'not_authorized' }),
    )
    const { container } = render(<V4Root client={client} initialSection="content" />)
    await waitFor(() => expect(container.textContent).toContain('not_authorized'))
    expect(container.textContent).not.toContain('Запланированных публикаций нет')
  })
})

describe('profit center binding', () => {
  function clientWithProfitCenter(profitCenterResult) {
    return {
      session: vi.fn().mockResolvedValue(SCOPED_SESSION),
      workspace: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { role: 'owner' } })),
      health: vi.fn().mockResolvedValue(envelope(DataState.UNAVAILABLE, { reason: 'not_checked' })),
      projection: vi.fn().mockResolvedValue(envelope(DataState.UNAVAILABLE, { reason: 'not_checked' })),
      integrations: vi.fn().mockResolvedValue(envelope(DataState.EMPTY, { reason: 'nothing_declared' })),
      capabilities: vi.fn().mockResolvedValue(envelope(DataState.EMPTY, { reason: 'nothing_declared' })),
      thread: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { messages: [] } })),
      reports: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [] } })),
      fleet: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { accounts: [], summary: {} } })),
      accountFleetList: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], summary: { total: 0, ready: 0, partial: 0, unavailable: 0 } } })),
      accountFleetDetail: vi.fn(),
      pipeline: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], by_stage: {} } })),
    calendar: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { slots: [] } })),
      mediaOperations: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], freshness: { complete: true } } })),
      publicationCalendar: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], freshness: { complete: true } } })),
      profitCenter: vi.fn().mockResolvedValue(profitCenterResult),
      projectProfitCenter: vi.fn().mockResolvedValue(
        envelope(DataState.EMPTY, { data: { periodStart: '2026-07-01T00:00:00Z', periodEnd: '2026-08-01T00:00:00Z' } }),
      ),
      projectToday: vi.fn().mockResolvedValue(
        envelope(DataState.READY, { data: { recommendation: null, risk_alerts: null, decision_audit: null } }),
      ),
    }
  }

  it('shows revenue by currency and coverage from one profit-center read', async () => {
    const client = clientWithProfitCenter(
      envelope(DataState.READY, {
        data: {
          profit_by_currency: [
            {
              currency: 'USD',
              revenue: { amount: 500, scale: 0, currency: 'USD' },
              cost: { amount: 100, scale: 0, currency: 'USD' },
              profit: { amount: 400, scale: 0, currency: 'USD' },
            },
          ],
          attribution: { conversions: 4, unattributed: 1, coverage: 0.75 },
        },
      }),
    )
    const { container } = render(<V4Root client={client} initialSection="profit" />)
    await waitFor(() => expect(container.textContent).toContain('500 USD'))
    expect(container.textContent).toContain('75%')
  })

  it('reports a refused profit-center read instead of an empty screen', async () => {
    const client = clientWithProfitCenter(envelope(DataState.UNAVAILABLE, { reason: 'not_authorized' }))
    const { container } = render(<V4Root client={client} initialSection="profit" />)
    await waitFor(() => expect(container.textContent).toContain('not_authorized'))
  })

  it('never claims rounding remainders are all exact when no ledger exists', async () => {
    const client = clientWithProfitCenter(envelope(DataState.READY, { data: { profit_by_currency: [], attribution: null } }))
    const { container } = render(<V4Root client={client} initialSection="profit" />)
    await waitFor(() => expect(container.textContent).toContain('no_canonical_endpoint'))
    expect(container.textContent).not.toContain('Все расчёты были точными')
  })

  it('shows dashes rather than zero for coverage with no conversions', async () => {
    const client = clientWithProfitCenter(
      envelope(DataState.READY, { data: { profit_by_currency: [], attribution: { conversions: 0, unattributed: 0, coverage: null } } }),
    )
    const { container } = render(<V4Root client={client} initialSection="profit" />)
    await waitFor(() => expect(client.profitCenter).toHaveBeenCalled())
    expect(container.textContent).toContain('—')
  })
})

describe('project profit center canonical read model wiring (project_profit_center, PR #169)', () => {
  const READY_BODY = envelope(DataState.READY, {
    data: {
      periodStart: '2026-07-01T00:00:00Z',
      periodEnd: '2026-08-01T00:00:00Z',
      revenue: { status: 'ready', amounts: [{ amount: 10_000_000, scale: 6, currency: 'USD', source_count: 1 }], provenance: [], uncertainty: [] },
      payouts: { status: 'ready', amounts: [{ amount: 7_000_000, scale: 6, currency: 'USD', source_count: 1 }], provenance: [], uncertainty: [] },
      costs: { status: 'ready', amounts: [{ amount: 2_000_000, scale: 6, currency: 'USD', source_count: 1 }], provenance: [], uncertainty: [] },
      contentCosts: { status: 'ready', amounts: [{ amount: 3, scale: 0, currency: 'USD', source_count: 1 }], provenance: [], uncertainty: [] },
      profit: { status: 'ready', amounts: [{ amount: 2_000_000, scale: 6, currency: 'USD', source_count: 0 }], provenance: [], uncertainty: [] },
      conversions: { status: 'ready', total: 1, attributed: 1, attribution_unknown: 0, pending: 0, reversed: 0, coverage: 1, provenance: [], uncertainty: [] },
      roi: { status: 'available', numerator: { amount: 2_000_000, scale: 6, currency: 'USD', source_count: 0 }, denominator: { amount: 2_000_000, scale: 6, currency: 'USD', source_count: 0 }, value: 1, uncertainty: [] },
      roas: { status: 'available', numerator: { amount: 7_000_000, scale: 6, currency: 'USD', source_count: 0 }, denominator: { amount: 2_000_000, scale: 6, currency: 'USD', source_count: 0 }, value: 3.5, uncertainty: [] },
      provenance: [],
      availability: {},
      generatedAt: '2026-08-12T00:00:00Z',
    },
  })

  function clientForCanonicalProfitCenter(overrides = {}) {
    return {
      ...clientWith({ session: SCOPED_SESSION }),
      projectProfitCenter: vi.fn().mockResolvedValue(READY_BODY),
      ...overrides,
    }
  }

  it('reads with the exact server-supplied workspace and project scope, and a real tz-aware period', async () => {
    const client = clientForCanonicalProfitCenter()
    render(<V4Root client={client} initialSection="profit" />)
    await waitFor(() => expect(client.projectProfitCenter).toHaveBeenCalled())
    const call = client.projectProfitCenter.mock.calls[0][0]
    expect(call.workspaceId).toBe('w-1')
    expect(call.projectId).toBe('p-1')
    expect(call.periodStart).toMatch(/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$/)
    expect(call.periodEnd).toMatch(/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$/)
    expect(new Date(call.periodEnd).getTime()).toBeGreaterThan(new Date(call.periodStart).getTime())
  })

  it('eventually shows the real ready data once an in-flight read resolves, never a fabricated interim value', async () => {
    let resolveFn
    const client = clientForCanonicalProfitCenter({
      projectProfitCenter: vi.fn().mockReturnValue(new Promise(resolve => { resolveFn = resolve })),
    })
    const { container } = render(<V4Root client={client} initialSection="profit" />)
    await waitFor(() => expect(client.projectProfitCenter).toHaveBeenCalled())
    expect(container.textContent).not.toContain('3.500')
    resolveFn(READY_BODY)
    await waitFor(() => expect(container.textContent).toContain('3.500'))
  })

  it('shows the real empty project honestly, distinct from unavailable', async () => {
    const client = clientForCanonicalProfitCenter({
      projectProfitCenter: vi.fn().mockResolvedValue(envelope(DataState.EMPTY, {})),
    })
    const { container } = render(<V4Root client={client} initialSection="profit" />)
    await waitFor(() => expect(client.projectProfitCenter).toHaveBeenCalled())
    await waitFor(() => expect(container.textContent).toContain('Данных нет'))
  })

  it('shows a partial answer (e.g. one source failed) as partial, never a false ready', async () => {
    const client = clientForCanonicalProfitCenter({
      projectProfitCenter: vi.fn().mockResolvedValue(
        envelope(DataState.PARTIAL, { uncertainty: ['mixed_currency_requires_exchange_rate'], data: READY_BODY.data }),
      ),
    })
    const { container } = render(<V4Root client={client} initialSection="profit" />)
    await waitFor(() => expect(container.textContent).toContain('mixed_currency_requires_exchange_rate'))
    expect(container.querySelector('.v4-state--partial')).toBeTruthy()
  })

  it('shows a fully unavailable read with the real uncertainty-derived reason, never a fabricated code', async () => {
    const client = clientForCanonicalProfitCenter({
      projectProfitCenter: vi.fn().mockResolvedValue(
        envelope(DataState.UNAVAILABLE, { reason: 'exchange_rate_source_unavailable' }),
      ),
    })
    const { container } = render(<V4Root client={client} initialSection="profit" />)
    await waitFor(() => expect(container.textContent).toContain('exchange_rate_source_unavailable'))
  })

  it.each([
    ['401 (no session)', 'session_required'],
    ['403 (workspace role denied)', 'workspace_role_denied'],
    ['404 (project-scope guard)', 'project_scope_not_found'],
    ['404 (cross-workspace guard)', 'workspace_not_found'],
    ['404 (dashboard v3 disabled)', 'dashboard_v3_disabled'],
  ])('shows %s as unavailable, never as a false empty profit center', async (_label, reason) => {
    const client = clientForCanonicalProfitCenter({
      projectProfitCenter: vi.fn().mockResolvedValue(envelope(DataState.UNAVAILABLE, { reason })),
    })
    const { container } = render(<V4Root client={client} initialSection="profit" />)
    await waitFor(() => expect(container.textContent).toContain(reason))
  })

  it('keeps revenue/payout/cost/content-cost distinct and never sums a mixed-currency payout', async () => {
    const client = clientForCanonicalProfitCenter({
      projectProfitCenter: vi.fn().mockResolvedValue(
        envelope(DataState.PARTIAL, {
          uncertainty: ['mixed_currency_requires_exchange_rate'],
          data: {
            ...READY_BODY.data,
            payouts: {
              status: 'ready',
              amounts: [
                { amount: 5_000_000, scale: 6, currency: 'USD', source_count: 1 },
                { amount: 500_000_000, scale: 6, currency: 'RUB', source_count: 1 },
              ],
              provenance: [],
              uncertainty: [],
            },
            roi: { status: 'unavailable', uncertainty: ['mixed_currency_requires_exchange_rate'] },
            roas: { status: 'unavailable', uncertainty: ['mixed_currency_requires_exchange_rate'] },
          },
        }),
      ),
    })
    const { container } = render(<V4Root client={client} initialSection="profit" />)
    await waitFor(() => expect(container.textContent).toContain('5.000000 USD'))
    expect(container.textContent).toContain('500.000000 RUB')
    expect(container.textContent).not.toContain('505.000000')
    // ROI/ROAS both marked unavailable under the mixed-currency guard.
    expect(container.querySelectorAll('[data-ratio-status="unavailable"]').length).toBe(2)
  })

  it('shows stale/missing FX honestly and keeps ROI/ROAS unavailable, never fabricating a cross-currency comparison', async () => {
    const client = clientForCanonicalProfitCenter({
      projectProfitCenter: vi.fn().mockResolvedValue(
        envelope(DataState.PARTIAL, {
          uncertainty: ['mixed_currency_requires_exchange_rate', 'exchange_rate_confirmation_unavailable'],
          data: {
            ...READY_BODY.data,
            roi: { status: 'unavailable', uncertainty: ['mixed_currency_requires_exchange_rate'] },
            roas: { status: 'unavailable', uncertainty: ['mixed_currency_requires_exchange_rate'] },
          },
        }),
      ),
    })
    const { container } = render(<V4Root client={client} initialSection="profit" />)
    await waitFor(() => expect(container.textContent).toContain('exchange_rate_confirmation_unavailable'))
    expect(container.querySelectorAll('[data-ratio-status="unavailable"]').length).toBe(2)
  })

  it('shows a confirmed FX source in provenance even when no target currency is declared, without ever inventing a converted total', async () => {
    const client = clientForCanonicalProfitCenter({
      projectProfitCenter: vi.fn().mockResolvedValue(
        envelope(DataState.PARTIAL, {
          uncertainty: ['mixed_currency_target_not_declared'],
          data: {
            ...READY_BODY.data,
            provenance: [
              { source_table: 'exchange_rates', source_count: 1, freshness: 'fresh', completeness: 'complete', reason: null },
            ],
            roi: { status: 'unavailable', uncertainty: ['mixed_currency_target_not_declared'] },
            roas: { status: 'unavailable', uncertainty: ['mixed_currency_target_not_declared'] },
          },
        }),
      ),
    })
    const { container } = render(<V4Root client={client} initialSection="profit" />)
    await waitFor(() => expect(container.textContent).toContain('mixed_currency_target_not_declared'))
    expect(container.textContent).toContain('exchange_rates')
    expect(container.querySelectorAll('[data-ratio-status="unavailable"]').length).toBe(2)
  })

  it('re-reads with an operator-chosen period, then shows the real result -- never an optimistic local change', async () => {
    const client = clientForCanonicalProfitCenter()
    render(<V4Root client={client} initialSection="profit" />)
    await waitFor(() => expect(client.projectProfitCenter).toHaveBeenCalledTimes(1))

    fireEvent.change(screen.getByLabelText('Начало периода'), { target: { value: '2026-06-01T00:00' } })
    fireEvent.change(screen.getByLabelText('Конец периода'), { target: { value: '2026-06-30T00:00' } })
    fireEvent.click(screen.getByRole('button', { name: 'Показать за период' }))

    await waitFor(() => expect(client.projectProfitCenter).toHaveBeenCalledTimes(2))
    const call = client.projectProfitCenter.mock.calls[1][0]
    expect(call.workspaceId).toBe('w-1')
    expect(call.projectId).toBe('p-1')
    expect(call.periodStart).toBe(new Date('2026-06-01T00:00').toISOString())
  })

  it('never calls the legacy control-surfaces mutate() transport, and reads the legacy profitCenter() independently', async () => {
    const client = clientForCanonicalProfitCenter({ mutate: vi.fn() })
    render(<V4Root client={client} initialSection="profit" />)
    await waitFor(() => expect(client.projectProfitCenter).toHaveBeenCalled())
    expect(client.profitCenter).toHaveBeenCalledTimes(1)
    expect(client.mutate).not.toHaveBeenCalled()
  })

  it('offers no period form and never reads the canonical profit center when there is no project scope', async () => {
    const client = {
      ...clientWith({ session: envelope(DataState.READY, { data: { user: { id: 'u', email: 'e' } } }) }),
      projectProfitCenter: vi.fn(),
    }
    const { container } = render(<V4Root client={client} initialSection="profit" />)
    await waitFor(() => expect(client.session).toHaveBeenCalled())
    expect(client.projectProfitCenter).not.toHaveBeenCalled()
    expect(container.querySelector('input[type="datetime-local"]')).toBeNull()
  })
})

describe('manual economics input (Project Economics Input Core, PR #174)', () => {
  function clientForEconomicsInput(overrides = {}) {
    return {
      ...clientWith({ session: SCOPED_SESSION }),
      projectProfitCenter: vi.fn().mockResolvedValue(envelope(DataState.EMPTY, {})),
      createManualConversion: vi.fn(),
      createManualPayout: vi.fn(),
      createManualCost: vi.fn(),
      createManualContentCost: vi.fn(),
      ...overrides,
    }
  }

  function fillConversionForm() {
    fireEvent.change(screen.getByLabelText('Начало периода (конверсия)'), { target: { value: '2026-08-01T00:00' } })
    fireEvent.change(screen.getByLabelText('Конец периода (конверсия)'), { target: { value: '2026-08-02T00:00' } })
    fireEvent.change(screen.getByLabelText('ID определения конверсии'), { target: { value: '11111111-1111-4111-8111-111111111111' } })
    fireEvent.change(screen.getByLabelText('Ключ события (конверсия)'), { target: { value: 'PURCHASE' } })
    fireEvent.change(screen.getByLabelText('Внешний ID события'), { target: { value: 'ext-1' } })
    fireEvent.change(screen.getByLabelText('Источник (source_key)'), { target: { value: 'owner' } })
    fireEvent.change(screen.getByLabelText('Дата и время события (конверсия)'), { target: { value: '2026-08-01T12:00' } })
  }

  it('non-owner sees no manual-input forms and cannot trigger a mutation', async () => {
    const client = clientForEconomicsInput({
      workspace: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { role: 'admin' } })),
    })
    render(<V4Root client={client} initialSection="profit" />)
    await waitFor(() => expect(screen.getByText(/Недоступно для вашей роли \(admin\)/)).toBeTruthy())
    expect(screen.queryByRole('button', { name: 'Записать конверсию' })).toBeFalsy()
    expect(client.createManualConversion).not.toHaveBeenCalled()
  })

  it('owner submit reaches the client with the exact server-supplied workspace/project scope and a real idempotency key', async () => {
    const client = clientForEconomicsInput({
      createManualConversion: vi.fn().mockResolvedValue(
        envelope(DataState.READY, {
          data: { operation: 'conversion', record: { id: 'conversion-1' }, profitCenter: envelope(DataState.EMPTY, {}) },
        }),
      ),
    })
    render(<V4Root client={client} initialSection="profit" />)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Записать конверсию' })).toBeTruthy())
    fillConversionForm()
    fireEvent.click(screen.getByRole('button', { name: 'Записать конверсию' }))
    await waitFor(() => expect(client.createManualConversion).toHaveBeenCalled())
    const call = client.createManualConversion.mock.calls[0][0]
    expect(call.workspaceId).toBe('w-1')
    expect(call.projectId).toBe('p-1')
    expect(typeof call.idempotencyKey).toBe('string')
    expect(call.idempotencyKey.length).toBeGreaterThanOrEqual(8)
    expect(call.idempotencyKey.length).toBeLessThanOrEqual(200)
  })

  it('send-then-re-read: after a successful submit, the currently-selected Profit Center period is unconditionally re-read -- never patched from the response\'s own input-period profitCenter', async () => {
    const client = clientForEconomicsInput({
      createManualConversion: vi.fn().mockResolvedValue(
        envelope(DataState.READY, {
          data: { operation: 'conversion', record: { id: 'conversion-1' }, profitCenter: envelope(DataState.EMPTY, {}) },
        }),
      ),
    })
    render(<V4Root client={client} initialSection="profit" />)
    await waitFor(() => expect(client.projectProfitCenter).toHaveBeenCalledTimes(1))
    fillConversionForm()
    fireEvent.click(screen.getByRole('button', { name: 'Записать конверсию' }))
    await waitFor(() => expect(client.createManualConversion).toHaveBeenCalled())
    await waitFor(() => expect(client.projectProfitCenter).toHaveBeenCalledTimes(2))
    // The re-read uses the same currently-displayed period both times.
    const [firstCall, secondCall] = client.projectProfitCenter.mock.calls.map(args => args[0])
    expect(secondCall.periodStart).toBe(firstCall.periodStart)
    expect(secondCall.periodEnd).toBe(firstCall.periodEnd)
  })

  it('send-then-re-read also happens after a failed submit -- the dashboard always shows the current real state, not a guess', async () => {
    const client = clientForEconomicsInput({
      createManualConversion: vi.fn().mockResolvedValue(envelope(DataState.UNAVAILABLE, { reason: 'owner_required' })),
    })
    render(<V4Root client={client} initialSection="profit" />)
    await waitFor(() => expect(client.projectProfitCenter).toHaveBeenCalledTimes(1))
    fillConversionForm()
    fireEvent.click(screen.getByRole('button', { name: 'Записать конверсию' }))
    await waitFor(() => expect(client.createManualConversion).toHaveBeenCalled())
    await waitFor(() => expect(client.projectProfitCenter).toHaveBeenCalledTimes(2))
  })

  it('idempotent repeat click: submitting again reaches the network again with a different idempotency key, never assumed as a duplicate client-side', async () => {
    const client = clientForEconomicsInput({
      createManualConversion: vi.fn().mockResolvedValue(
        envelope(DataState.READY, {
          data: { operation: 'conversion', record: { id: 'conversion-1' }, profitCenter: envelope(DataState.EMPTY, {}) },
        }),
      ),
    })
    render(<V4Root client={client} initialSection="profit" />)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Записать конверсию' })).toBeTruthy())
    fillConversionForm()
    fireEvent.click(screen.getByRole('button', { name: 'Записать конверсию' }))
    await waitFor(() => expect(client.createManualConversion).toHaveBeenCalledTimes(1))
    fireEvent.click(screen.getByRole('button', { name: 'Записать конверсию' }))
    await waitFor(() => expect(client.createManualConversion).toHaveBeenCalledTimes(2))
    const [firstKey, secondKey] = client.createManualConversion.mock.calls.map(args => args[0].idempotencyKey)
    expect(firstKey).not.toBe(secondKey)
  })

  it.each([
    ['401 (no session)', envelope(DataState.UNAVAILABLE, { reason: 'session_required' }), 'denied'],
    ['403 (owner_required)', envelope(DataState.UNAVAILABLE, { reason: 'owner_required' }), 'denied'],
    ['404 (project-scope guard)', envelope(DataState.UNAVAILABLE, { reason: 'project_scope_not_found' }), 'denied'],
    ['409 (idempotency conflict)', envelope(DataState.PARTIAL, { reason: 'idempotency_conflict' }), 'conflict'],
    ['422 (rejected mutation)', envelope(DataState.ERROR, { reason: 'dashboard_data_mutation_rejected' }), 'failed'],
  ])('shows %s honestly as the real outcome, never an optimistic success', async (_label, result, expectedOutcome) => {
    const client = clientForEconomicsInput({ createManualConversion: vi.fn().mockResolvedValue(result) })
    render(<V4Root client={client} initialSection="profit" />)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Записать конверсию' })).toBeTruthy())
    fillConversionForm()
    fireEvent.click(screen.getByRole('button', { name: 'Записать конверсию' }))
    await waitFor(() => expect(document.querySelector(`[data-outcome="${expectedOutcome}"]`)).toBeTruthy())
    expect(document.querySelector(`[data-outcome="${expectedOutcome}"]`).textContent).toContain(result.reason)
  })

  it('never calls the legacy control-surfaces mutate() transport for any of the four create operations', async () => {
    const client = clientForEconomicsInput({
      mutate: vi.fn(),
      createManualConversion: vi.fn().mockResolvedValue(
        envelope(DataState.READY, {
          data: { operation: 'conversion', record: { id: 'conversion-1' }, profitCenter: envelope(DataState.EMPTY, {}) },
        }),
      ),
    })
    render(<V4Root client={client} initialSection="profit" />)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Записать конверсию' })).toBeTruthy())
    fillConversionForm()
    fireEvent.click(screen.getByRole('button', { name: 'Записать конверсию' }))
    await waitFor(() => expect(client.createManualConversion).toHaveBeenCalled())
    expect(client.mutate).not.toHaveBeenCalled()
  })

  it('does not offer any manual-input form and never calls a create method when there is no project scope', async () => {
    const client = {
      ...clientWith({ session: envelope(DataState.READY, { data: { user: { id: 'u', email: 'e' } } }) }),
      createManualConversion: vi.fn(),
      createManualPayout: vi.fn(),
      createManualCost: vi.fn(),
      createManualContentCost: vi.fn(),
    }
    render(<V4Root client={client} initialSection="profit" />)
    await waitFor(() => expect(client.session).toHaveBeenCalled())
    expect(screen.queryByText('Ручной ввод экономики')).toBeFalsy()
    expect(client.createManualConversion).not.toHaveBeenCalled()
  })

  it('owner payout submit reaches the client with real scope, using its own route', async () => {
    const client = clientForEconomicsInput({
      createManualPayout: vi.fn().mockResolvedValue(
        envelope(DataState.READY, {
          data: { operation: 'payout', record: { id: 'payout-1' }, profitCenter: envelope(DataState.EMPTY, {}) },
        }),
      ),
    })
    render(<V4Root client={client} initialSection="profit" />)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Записать выплату' })).toBeTruthy())
    fireEvent.change(screen.getByLabelText('Начало периода (выплата)'), { target: { value: '2026-08-01T00:00' } })
    fireEvent.change(screen.getByLabelText('Конец периода (выплата)'), { target: { value: '2026-08-02T00:00' } })
    fireEvent.change(screen.getByLabelText('ID конверсии (выплата)'), { target: { value: '11111111-1111-4111-8111-111111111111' } })
    fireEvent.change(screen.getByLabelText('Дата и время выплаты'), { target: { value: '2026-08-01T12:00' } })
    fireEvent.change(screen.getByLabelText('Сумма выплаты'), { target: { value: '10.00' } })
    fireEvent.change(screen.getByLabelText('Валюта (выплата)'), { target: { value: 'USD' } })
    fireEvent.change(screen.getByLabelText('Точность (scale, 0–6, выплата, обязательна)'), { target: { value: '2' } })
    fireEvent.click(screen.getByRole('button', { name: 'Записать выплату' }))
    await waitFor(() => expect(client.createManualPayout).toHaveBeenCalled())
    expect(client.createManualPayout.mock.calls[0][0].workspaceId).toBe('w-1')
    expect(client.createManualPayout.mock.calls[0][0].projectId).toBe('p-1')
    expect(client.createManualCost).not.toHaveBeenCalled()
    expect(client.createManualContentCost).not.toHaveBeenCalled()
  })

  it('owner regular-cost submit reaches the client with real scope, using its own route', async () => {
    const client = clientForEconomicsInput({
      createManualCost: vi.fn().mockResolvedValue(
        envelope(DataState.READY, {
          data: { operation: 'cost', record: { id: 'cost-1' }, profitCenter: envelope(DataState.EMPTY, {}) },
        }),
      ),
    })
    render(<V4Root client={client} initialSection="profit" />)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Записать затрату' })).toBeTruthy())
    fireEvent.change(screen.getByLabelText('Начало периода (затрата)'), { target: { value: '2026-08-01T00:00' } })
    fireEvent.change(screen.getByLabelText('Конец периода (затрата)'), { target: { value: '2026-08-02T00:00' } })
    fireEvent.change(screen.getByLabelText('Операция'), { target: { value: 'ads' } })
    fireEvent.change(screen.getByLabelText('Единица измерения (затрата)'), { target: { value: 'click' } })
    fireEvent.change(screen.getByLabelText('Количество единиц'), { target: { value: '1' } })
    fireEvent.change(screen.getByLabelText('Сумма затраты'), { target: { value: '2.50' } })
    fireEvent.change(screen.getByLabelText('Валюта (затрата)'), { target: { value: 'RUB' } })
    fireEvent.change(screen.getByLabelText('Дата и время затраты (регулярная)'), { target: { value: '2026-08-01T12:00' } })
    fireEvent.click(screen.getByRole('button', { name: 'Записать затрату' }))
    await waitFor(() => expect(client.createManualCost).toHaveBeenCalled())
    expect(client.createManualCost.mock.calls[0][0].workspaceId).toBe('w-1')
    expect(client.createManualCost.mock.calls[0][0].projectId).toBe('p-1')
  })

  it('owner content-cost submit reaches the client with real scope, using its own route', async () => {
    const client = clientForEconomicsInput({
      createManualContentCost: vi.fn().mockResolvedValue(
        envelope(DataState.READY, {
          data: { operation: 'content_cost', record: { id: 'content-cost-1' }, profitCenter: envelope(DataState.EMPTY, {}) },
        }),
      ),
    })
    render(<V4Root client={client} initialSection="profit" />)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Записать затрату на контент' })).toBeTruthy())
    fireEvent.change(screen.getByLabelText('Начало периода (контент)'), { target: { value: '2026-08-01T00:00' } })
    fireEvent.change(screen.getByLabelText('Конец периода (контент)'), { target: { value: '2026-08-02T00:00' } })
    fireEvent.change(screen.getByLabelText('ID сущности'), { target: { value: '11111111-1111-4111-8111-111111111111' } })
    fireEvent.change(screen.getByLabelText('Сумма в минимальных единицах (целое число)'), { target: { value: '350' } })
    fireEvent.change(screen.getByLabelText('Валюта (контент)'), { target: { value: 'USDT' } })
    fireEvent.change(screen.getByLabelText('Дата и время затраты (контент)'), { target: { value: '2026-08-01T12:00' } })
    fireEvent.click(screen.getByRole('button', { name: 'Записать затрату на контент' }))
    await waitFor(() => expect(client.createManualContentCost).toHaveBeenCalled())
    expect(client.createManualContentCost.mock.calls[0][0].workspaceId).toBe('w-1')
    expect(client.createManualContentCost.mock.calls[0][0].projectId).toBe('p-1')
    expect(client.createManualContentCost.mock.calls[0][0].amountMinor).toBe(350)
  })
})

describe('system health capabilities binding', () => {
  function clientWithCapabilities(capabilitiesResult) {
    return {
      session: vi.fn().mockResolvedValue(SCOPED_SESSION),
      workspace: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { role: 'owner' } })),
      health: vi.fn().mockResolvedValue(envelope(DataState.UNAVAILABLE, { reason: 'not_checked' })),
      projection: vi.fn().mockResolvedValue(envelope(DataState.UNAVAILABLE, { reason: 'not_checked' })),
      integrations: vi.fn().mockResolvedValue(envelope(DataState.EMPTY, { reason: 'nothing_declared' })),
      capabilities: vi.fn().mockResolvedValue(capabilitiesResult),
      thread: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { messages: [] } })),
      reports: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [] } })),
      fleet: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { accounts: [], summary: {} } })),
      accountFleetList: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], summary: { total: 0, ready: 0, partial: 0, unavailable: 0 } } })),
      accountFleetDetail: vi.fn(),
      pipeline: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], by_stage: {} } })),
      calendar: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { slots: [] } })),
      mediaOperations: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], freshness: { complete: true } } })),
      publicationCalendar: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], freshness: { complete: true } } })),
      profitCenter: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { profit_by_currency: [], attribution: null } })),
      projectProfitCenter: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { periodStart: '2026-07-01T00:00:00Z', periodEnd: '2026-08-01T00:00:00Z', revenue: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, payouts: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, costs: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, contentCosts: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, profit: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, conversions: { status: 'empty', total: 0, attributed: 0, attribution_unknown: 0, pending: 0, reversed: 0, coverage: null, provenance: [], uncertainty: [] }, roi: { status: 'unavailable', uncertainty: [] }, roas: { status: 'unavailable', uncertainty: [] }, provenance: [], availability: {}, generatedAt: '2026-08-12T00:00:00Z' } })),
      projectToday: vi.fn().mockResolvedValue(
        envelope(DataState.READY, { data: { recommendation: null, risk_alerts: null, decision_audit: null } }),
      ),
    }
  }

  it('shows a ready capability from one capabilities read', async () => {
    const client = clientWithCapabilities(
      envelope(DataState.READY, {
        data: { capabilities: { language: { available: true, blocking: [], requires_external: false, reason: null } } },
      }),
    )
    const { container } = render(<V4Root client={client} initialSection="system" />)
    await waitFor(() => expect(client.capabilities).toHaveBeenCalled())
    expect(container.querySelector('[data-capability="language"][data-maturity="ready"]')).toBeTruthy()
  })

  it('reports an unassessed deployment as unknown rather than a clean bill of health', async () => {
    const client = clientWithCapabilities(envelope(DataState.EMPTY, { reason: 'nothing_declared' }))
    const { container } = render(<V4Root client={client} initialSection="system" />)
    await waitFor(() => expect(client.capabilities).toHaveBeenCalled())
    expect(container.querySelector('[data-capability="language"][data-maturity="unknown"]')).toBeTruthy()
  })
})

describe('strategy lab thread binding', () => {
  function clientWithThread(threadResult, postResult) {
    return {
      session: vi.fn().mockResolvedValue(SCOPED_SESSION),
      workspace: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { role: 'owner' } })),
      health: vi.fn().mockResolvedValue(envelope(DataState.UNAVAILABLE, { reason: 'not_checked' })),
      projection: vi.fn().mockResolvedValue(envelope(DataState.UNAVAILABLE, { reason: 'not_checked' })),
      integrations: vi.fn().mockResolvedValue(envelope(DataState.EMPTY, { reason: 'nothing_declared' })),
      capabilities: vi.fn().mockResolvedValue(envelope(DataState.EMPTY, { reason: 'nothing_declared' })),
      reports: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [] } })),
      fleet: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { accounts: [], summary: {} } })),
      accountFleetList: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], summary: { total: 0, ready: 0, partial: 0, unavailable: 0 } } })),
      accountFleetDetail: vi.fn(),
      pipeline: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], by_stage: {} } })),
      calendar: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { slots: [] } })),
      mediaOperations: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], freshness: { complete: true } } })),
      publicationCalendar: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], freshness: { complete: true } } })),
      profitCenter: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { profit_by_currency: [], attribution: null } })),
      projectProfitCenter: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { periodStart: '2026-07-01T00:00:00Z', periodEnd: '2026-08-01T00:00:00Z', revenue: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, payouts: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, costs: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, contentCosts: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, profit: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, conversions: { status: 'empty', total: 0, attributed: 0, attribution_unknown: 0, pending: 0, reversed: 0, coverage: null, provenance: [], uncertainty: [] }, roi: { status: 'unavailable', uncertainty: [] }, roas: { status: 'unavailable', uncertainty: [] }, provenance: [], availability: {}, generatedAt: '2026-08-12T00:00:00Z' } })),
      projectToday: vi.fn().mockResolvedValue(
        envelope(DataState.READY, { data: { recommendation: null, risk_alerts: null, decision_audit: null } }),
      ),
      thread: vi.fn().mockResolvedValue(threadResult),
      postThreadMessage: vi.fn().mockResolvedValue(postResult),
    }
  }

  it('reads a project thread, not strategy lab, once a project has resolved', async () => {
    const client = clientWithThread(
      envelope(DataState.READY, { data: { messages: [{ sequence: 1, author: 'user', text: 'hello there', occurred_at: '2026-08-07T12:00:00Z' }] } }),
    )
    const { container } = render(<V4Root client={client} initialSection="strategy" />)
    await waitFor(() => expect(client.thread).toHaveBeenCalled())
    expect(client.thread.mock.calls[0][0]).toMatchObject({ workspaceId: 'w-1', kind: 'project_thread', projectId: 'p-1' })
    expect(container.textContent).toContain('hello there')
  })

  it('sends a message to the same project thread and re-reads instead of appending it locally', async () => {
    const client = clientWithThread(
      envelope(DataState.READY, { data: { messages: [] } }),
      envelope(DataState.READY, { data: { messages: [{ sequence: 1, author: 'user', text: 'a new idea', occurred_at: '2026-08-07T12:00:00Z' }] } }),
    )
    const { container } = render(<V4Root client={client} initialSection="strategy" />)
    await waitFor(() => expect(client.thread).toHaveBeenCalledTimes(1))

    const input = container.querySelector('.v4-thread__input')
    fireEvent.change(input, { target: { value: 'a new idea' } })
    fireEvent.submit(container.querySelector('.v4-thread__composer'))

    await waitFor(() => expect(client.postThreadMessage).toHaveBeenCalled())
    expect(client.postThreadMessage.mock.calls[0][0]).toMatchObject({
      workspaceId: 'w-1',
      kind: 'project_thread',
      projectId: 'p-1',
      text: 'a new idea',
    })
    await waitFor(() => expect(client.thread).toHaveBeenCalledTimes(2))
  })

  it('reports a refused thread read instead of an empty conversation', async () => {
    const client = clientWithThread(envelope(DataState.UNAVAILABLE, { reason: 'not_authorized' }))
    const { container } = render(<V4Root client={client} initialSection="strategy" />)
    await waitFor(() => expect(container.textContent).toContain('not_authorized'))
  })

  it('never guesses a workspace when active_context did not resolve -- Strategy Lab stays honestly unscoped', async () => {
    // active_context only resolves when the caller has exactly one active
    // workspace membership AND that workspace has exactly one active
    // project (see `_resolve_active_context`, ubt_os/api/routers/auth.py).
    // A session without it -- e.g. several workspaces, or none -- must never
    // fall back to a half-guessed workspace-only scope.
    const client = clientWithThread(envelope(DataState.READY, { data: { messages: [] } }))
    client.session = vi.fn().mockResolvedValue(
      envelope(DataState.READY, { data: { user: { id: 'user-1', email: 'o@e.com' } } }),
    )
    const { container } = render(<V4Root client={client} initialSection="strategy" />)
    await waitFor(() => expect(client.session).toHaveBeenCalled())
    expect(client.thread).not.toHaveBeenCalled()
    expect(container.textContent).toContain('Нет выбранного рабочего пространства')
  })
})

describe('requesting an on-demand report', () => {
  function clientForReportRequest(mutateResult) {
    return {
      session: vi.fn().mockResolvedValue(SCOPED_SESSION),
      workspace: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { role: 'owner' } })),
      health: vi.fn().mockResolvedValue(envelope(DataState.UNAVAILABLE, { reason: 'not_checked' })),
      projection: vi.fn().mockResolvedValue(envelope(DataState.UNAVAILABLE, { reason: 'not_checked' })),
      integrations: vi.fn().mockResolvedValue(envelope(DataState.EMPTY, { reason: 'nothing_declared' })),
      capabilities: vi.fn().mockResolvedValue(envelope(DataState.EMPTY, { reason: 'nothing_declared' })),
      thread: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { messages: [] } })),
      reports: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [] } })),
      fleet: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { accounts: [], summary: {} } })),
      accountFleetList: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], summary: { total: 0, ready: 0, partial: 0, unavailable: 0 } } })),
      accountFleetDetail: vi.fn(),
      pipeline: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], by_stage: {} } })),
    calendar: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { slots: [] } })),
      mediaOperations: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], freshness: { complete: true } } })),
      publicationCalendar: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], freshness: { complete: true } } })),
      profitCenter: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { profit_by_currency: [], attribution: null } })),
      projectProfitCenter: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { periodStart: '2026-07-01T00:00:00Z', periodEnd: '2026-08-01T00:00:00Z', revenue: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, payouts: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, costs: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, contentCosts: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, profit: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, conversions: { status: 'empty', total: 0, attributed: 0, attribution_unknown: 0, pending: 0, reversed: 0, coverage: null, provenance: [], uncertainty: [] }, roi: { status: 'unavailable', uncertainty: [] }, roas: { status: 'unavailable', uncertainty: [] }, provenance: [], availability: {}, generatedAt: '2026-08-12T00:00:00Z' } })),
      projectToday: vi.fn().mockResolvedValue(
        envelope(DataState.READY, { data: { recommendation: null, risk_alerts: null, decision_audit: null } }),
      ),
      mutate: vi.fn().mockResolvedValue(mutateResult),
    }
  }

  it('sends report.request with the server-supplied scope and no invented fields', async () => {
    const client = clientForReportRequest(envelope(DataState.READY, { data: { state: 'ready' } }))
    const { container } = render(<V4Root client={client} initialSection="reports" />)
    await waitFor(() => expect(container.querySelector('.v4-decision')).toBeTruthy())
    fireEvent.click(container.querySelector('.v4-decision'))

    await waitFor(() => expect(client.mutate).toHaveBeenCalled())
    const call = client.mutate.mock.calls[0][0]
    expect(call.command).toBe('report.request')
    expect(call.workspaceId).toBe('w-1')
    expect(call.projectId).toBe('p-1')
    expect(call.idempotencyKey.length).toBeGreaterThanOrEqual(8)
  })

  it('uses a different idempotency key on each click', async () => {
    const client = clientForReportRequest(envelope(DataState.READY, { data: { state: 'ready' } }))
    const { container } = render(<V4Root client={client} initialSection="reports" />)
    await waitFor(() => expect(container.querySelector('.v4-decision')).toBeTruthy())
    fireEvent.click(container.querySelector('.v4-decision'))
    await waitFor(() => expect(client.mutate).toHaveBeenCalledTimes(1))
    fireEvent.click(container.querySelector('.v4-decision'))
    await waitFor(() => expect(client.mutate).toHaveBeenCalledTimes(2))

    const [first, second] = client.mutate.mock.calls.map(call => call[0].idempotencyKey)
    expect(first).not.toBe(second)
  })

  it('shows a refused report request on the card rather than pretending the click did nothing', async () => {
    const client = clientForReportRequest(envelope(DataState.UNAVAILABLE, { reason: 'report_request_denied' }))
    const { container } = render(<V4Root client={client} initialSection="reports" />)
    await waitFor(() => expect(container.querySelector('.v4-decision')).toBeTruthy())
    fireEvent.click(container.querySelector('.v4-decision'))
    await waitFor(() => expect(container.querySelector('[data-decision="failed"]')).toBeTruthy())
    expect(container.textContent).toContain('report_request_denied')
  })

  it('does not offer the button when there is no project scope', async () => {
    const client = {
      session: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { user: { id: 'u', email: 'e' } } })),
      health: vi.fn().mockResolvedValue(envelope(DataState.UNAVAILABLE, { reason: 'not_checked' })),
      projection: vi.fn(),
      integrations: vi.fn().mockResolvedValue(envelope(DataState.EMPTY, { reason: 'nothing_declared' })),
      capabilities: vi.fn().mockResolvedValue(envelope(DataState.EMPTY, { reason: 'nothing_declared' })),
      thread: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { messages: [] } })),
      reports: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [] } })),
      fleet: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { accounts: [], summary: {} } })),
      accountFleetList: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], summary: { total: 0, ready: 0, partial: 0, unavailable: 0 } } })),
      accountFleetDetail: vi.fn(),
      pipeline: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], by_stage: {} } })),
    calendar: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { slots: [] } })),
      mediaOperations: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], freshness: { complete: true } } })),
      publicationCalendar: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], freshness: { complete: true } } })),
      profitCenter: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { profit_by_currency: [], attribution: null } })),
      projectProfitCenter: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { periodStart: '2026-07-01T00:00:00Z', periodEnd: '2026-08-01T00:00:00Z', revenue: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, payouts: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, costs: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, contentCosts: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, profit: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, conversions: { status: 'empty', total: 0, attributed: 0, attribution_unknown: 0, pending: 0, reversed: 0, coverage: null, provenance: [], uncertainty: [] }, roi: { status: 'unavailable', uncertainty: [] }, roas: { status: 'unavailable', uncertainty: [] }, provenance: [], availability: {}, generatedAt: '2026-08-12T00:00:00Z' } })),
      projectToday: vi.fn().mockResolvedValue(
        envelope(DataState.READY, { data: { recommendation: null, risk_alerts: null, decision_audit: null } }),
      ),
      mutate: vi.fn(),
    }
    const { container } = render(<V4Root client={client} initialSection="reports" />)
    await waitFor(() => expect(client.session).toHaveBeenCalled())
    expect(container.querySelector('.v4-decision')).toBeFalsy()
    expect(client.mutate).not.toHaveBeenCalled()
  })
})

describe('Today/Orchestrator real-data wiring', () => {
  /**
   * Today mixes two kinds of block: the ones the repository already has a
   * canonical read for (attention -- `projection.awaiting_decision`, the
   * thread, and now recommendation/risk alerts/decision audit -- see the
   * "project today read" describe block below for that wiring) and the ones
   * it does not yet (kpi, evidence -- both unconditionally `unavailable` on
   * the server's own `ProjectTodayResponse` this milestone, no canonical
   * model exists for either). This pins that split: real blocks show the
   * server's actual data, and the unserved ones show the same honest
   * `unavailable`/`no_canonical_endpoint` envelope V4Root already builds for
   * every other not-yet-served section -- never a plausible-looking
   * placeholder number.
   */
  it('renders the projection and thread from the canonical client, and reports kpi/evidence as honestly unavailable', async () => {
    const client = {
      session: vi.fn().mockResolvedValue(SCOPED_SESSION),
      workspace: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { role: 'owner' } })),
      health: vi.fn().mockResolvedValue(envelope(DataState.UNAVAILABLE, { reason: 'not_checked' })),
      projection: vi.fn().mockResolvedValue(
        envelope(DataState.READY, {
          data: {
            paused: false,
            awaiting_decision: [
              { action_id: 'a1', action_type: 'publication.publish', state: 'proposed', risk: 'high' },
            ],
            settled: [],
            permissions: [],
          },
        }),
      ),
      integrations: vi.fn().mockResolvedValue(envelope(DataState.EMPTY, { reason: 'nothing_declared' })),
      capabilities: vi.fn().mockResolvedValue(envelope(DataState.EMPTY, { reason: 'nothing_declared' })),
      thread: vi.fn().mockResolvedValue(
        envelope(DataState.READY, {
          data: { messages: [{ sequence: 0, author: 'orchestrator', text: 'Реальное сообщение от сервера', occurred_at: '09:00' }] },
        }),
      ),
      reports: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [] } })),
      fleet: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { accounts: [], summary: {} } })),
      accountFleetList: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], summary: { total: 0, ready: 0, partial: 0, unavailable: 0 } } })),
      accountFleetDetail: vi.fn(),
      pipeline: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], by_stage: {} } })),
      calendar: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { slots: [] } })),
      mediaOperations: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], freshness: { complete: true } } })),
      publicationCalendar: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], freshness: { complete: true } } })),
      profitCenter: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { profit_by_currency: [], attribution: null } })),
      projectProfitCenter: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { periodStart: '2026-07-01T00:00:00Z', periodEnd: '2026-08-01T00:00:00Z', revenue: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, payouts: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, costs: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, contentCosts: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, profit: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, conversions: { status: 'empty', total: 0, attributed: 0, attribution_unknown: 0, pending: 0, reversed: 0, coverage: null, provenance: [], uncertainty: [] }, roi: { status: 'unavailable', uncertainty: [] }, roas: { status: 'unavailable', uncertainty: [] }, provenance: [], availability: {}, generatedAt: '2026-08-12T00:00:00Z' } })),
      projectToday: vi.fn().mockResolvedValue(
        envelope(DataState.READY, {
          data: {
            recommendation: { item: { intent: 'Опубликовать вечерний ролик', risk_score: 42 } },
            risk_alerts: { items: [] },
            decision_audit: { items: [] },
          },
        }),
      ),
    }
    const { container } = render(<V4Root client={client} initialSection="today" />)

    // Real: the attention queue, the thread message and the recommendation
    // headline all came from the mocked server reads, not a seeded fixture.
    expect(await screen.findByText('publication.publish')).toBeTruthy()
    expect(screen.getByText('Реальное сообщение от сервера')).toBeTruthy()
    expect(screen.getByText('Опубликовать вечерний ролик')).toBeTruthy()

    // Not yet served: kpi and evidence still show the honest unavailable
    // state with their reason, never a plausible number nobody sent.
    const unavailable = container.querySelectorAll('[data-reason="no_canonical_endpoint"]')
    expect(unavailable.length).toBe(2)
    expect(screen.queryByText('Тестовая рекомендация по распределению публикаций')).toBeNull()
  })

  it('never marks a real production read as test-only, so the demo badge cannot appear outside a seeded render', async () => {
    const client = clientWith({
      session: SCOPED_SESSION,
      projection: envelope(DataState.READY, { data: { paused: false, awaiting_decision: [], settled: [] } }),
    })
    const { container } = render(<V4Root client={client} initialSection="today" />)
    await waitFor(() => expect(client.projection).toHaveBeenCalled())
    expect(container.textContent).not.toContain('Демо-данные')
  })
})

describe('project today read (recommendation / risk alerts / decision audit)', () => {
  it('reads with the server-supplied workspace and project scope, the same as every other project-scoped read', async () => {
    const client = clientWith({ session: SCOPED_SESSION })
    render(<V4Root client={client} initialSection="today" />)
    await waitFor(() => expect(client.projectToday).toHaveBeenCalled())
    const call = client.projectToday.mock.calls[0][0]
    expect(call.workspaceId).toBe('w-1')
    expect(call.projectId).toBe('p-1')
  })

  it('shows the same honest not-yet-served placeholder while the read is in flight, never a plausible number ahead of the response', async () => {
    let resolveToday
    const client = clientWith({ session: SCOPED_SESSION })
    client.projectToday = vi.fn().mockReturnValue(new Promise(resolve => { resolveToday = resolve }))
    render(<V4Root client={client} initialSection="today" />)
    await waitFor(() => expect(client.projectToday).toHaveBeenCalled())

    // In flight: no headline exists yet, and the block reads exactly like
    // any other not-yet-resolved project-scoped read on this screen.
    expect(screen.queryByText('Опубликовать вечерний ролик')).toBeNull()
    expect(screen.getAllByText('Источник недоступен').length).toBeGreaterThan(0)

    resolveToday(
      envelope(DataState.READY, {
        data: {
          recommendation: { item: { intent: 'Опубликовать вечерний ролик', risk_score: 42 } },
          risk_alerts: { items: [] },
          decision_audit: { items: [] },
        },
      }),
    )
    expect(await screen.findByText('Опубликовать вечерний ролик')).toBeTruthy()
  })

  it('shows an honest empty result for a project with nothing to recommend and no open alerts or audit entries', async () => {
    const client = clientWith({
      session: SCOPED_SESSION,
      projectToday: envelope(DataState.READY, {
        data: {
          recommendation: { unavailable: { reason_code: 'no_saved_typed_action' } },
          risk_alerts: { items: [] },
          decision_audit: { items: [] },
        },
      }),
    })
    render(<V4Root client={client} initialSection="today" />)
    await waitFor(() => expect(client.projectToday).toHaveBeenCalled())

    // A genuinely empty recommendation is `no_saved_typed_action`, not a
    // read failure -- shown with its reason, not as "Источник недоступен"
    // dressed up as a plausible zero.
    expect(await screen.findByText('no_saved_typed_action')).toBeTruthy()
    // Risk alerts and decision audit read fine and are simply empty -- each
    // section's own honest copy shows, not a generic placeholder.
    expect(screen.getByText('Активных алертов нет.')).toBeTruthy()
    expect(screen.getByText('Записей нет.')).toBeTruthy()
  })

  it('reports an access failure (401/403/404) on the whole read as unavailable across every block, never a partial fake success', async () => {
    const client = clientWith({
      session: SCOPED_SESSION,
      projectToday: envelope(DataState.UNAVAILABLE, { reason: 'not_authorized' }),
    })
    const { container } = render(<V4Root client={client} initialSection="today" />)
    await waitFor(() => expect(client.projectToday).toHaveBeenCalled())
    // recommendation, risk alerts, decision audit, kpi and evidence all come
    // from the same project-scoped read -- a refused read refuses all five.
    expect(container.querySelectorAll('[data-reason="not_authorized"]').length).toBe(5)
  })

  it('reports a 404 (ORCHESTRATOR_V3 disabled, or no such project in this workspace) as empty, not as a crash or a fake queue', async () => {
    const client = clientWith({ session: SCOPED_SESSION })
    client.projectToday = vi.fn().mockResolvedValue(envelope(DataState.EMPTY, { reason: 'project_scope_not_found' }))
    const { container } = render(<V4Root client={client} initialSection="today" />)
    await waitFor(() => expect(client.projectToday).toHaveBeenCalled())
    expect(container.querySelectorAll('[data-reason="project_scope_not_found"]').length).toBe(5)
  })

  it('fails closed per block: one source failing does not blank out the others in the same response', async () => {
    const client = clientWith({
      session: SCOPED_SESSION,
      projectToday: envelope(DataState.READY, {
        data: {
          recommendation: { item: { intent: 'Активировать резервный источник', risk_score: 18 } },
          // Alerts specifically failed to read this time -- the recommendation
          // and the audit trail must still render, not disappear with it.
          risk_alerts: { unavailable: { reason_code: 'alerts_source_unavailable' } },
          decision_audit: {
            items: [
              {
                event_type: 'action.approved',
                actor_type: 'operator',
                actor_id: 'owner-1',
                occurred_at: '2026-08-10T07:00:00Z',
              },
            ],
          },
        },
      }),
    })
    const { container } = render(<V4Root client={client} initialSection="today" />)
    expect(await screen.findByText('Активировать резервный источник')).toBeTruthy()
    expect(screen.getByText('action.approved')).toBeTruthy()
    // `actor` sits next to `<time>` as a plain text fragment ("... · operator:owner-1"),
    // not its own element -- checked against the row's combined text.
    expect(container.textContent).toContain('operator:owner-1')
    expect(container.querySelector('[data-reason="alerts_source_unavailable"]')).toBeTruthy()
  })
})

describe('project today read (KPI / evidence, PR #144/#145 contract)', () => {
  function kpiItem(overrides = {}) {
    return {
      state: 'ready',
      workspace_id: 'w-1',
      project_id: 'p-1',
      period_start: '2026-08-10T00:00:00Z',
      period_end: '2026-08-11T00:00:00Z',
      timezone: 'UTC',
      metrics: {
        clicks: 10,
        conversions: 2,
        attributed_conversions: 2,
        attribution_unknown: 0,
        pending_conversions: 0,
        reversed_conversions: 0,
        attribution_coverage: 1,
      },
      money_by_currency: [
        { currency: 'USDT', revenue_minor: 5_000_000, cost_minor: 1_000_000, net_minor: 4_000_000, scale: 6, source_count: 1 },
      ],
      captured_at: '2026-08-10T23:00:00Z',
      latest_source_at: '2026-08-10T23:00:00Z',
      freshness: 'fresh',
      completeness: 'complete',
      missing_sources: [],
      unavailable_reasons: [],
      ...overrides,
    }
  }

  function todayWith(overrides) {
    return envelope(DataState.READY, {
      data: {
        recommendation: { unavailable: { reason_code: 'no_saved_typed_action' } },
        risk_alerts: { items: [] },
        decision_audit: { items: [] },
        kpi: { unavailable: { reason_code: 'no_economics_snapshot' } },
        evidence: { unavailable: { reason_code: 'no_saved_evidence' } },
        ...overrides,
      },
    })
  }

  it('reads real KPI money per currency in minor units, with no summing, and never renders a graph the contract carries no field for', async () => {
    const client = clientWith({
      session: SCOPED_SESSION,
      projectToday: todayWith({ kpi: { item: kpiItem() } }),
    })
    const { container } = render(<V4Root client={client} initialSection="today" />)
    expect(await screen.findByText(/5\.000000 USDT/)).toBeTruthy()
    expect(container.textContent).toContain('1.000000 USDT')
    expect(container.textContent).toContain('4.000000 USDT')
    expect(container.textContent).toContain('10')
    expect(container.querySelectorAll('.v4-sparkline').length).toBe(0)
  })

  it('shows an honest empty KPI when the source read fine and this project has none yet, not a plausible zero', async () => {
    const client = clientWith({
      session: SCOPED_SESSION,
      projectToday: todayWith({ kpi: { unavailable: { reason_code: 'no_economics_snapshot' } } }),
    })
    const { container } = render(<V4Root client={client} initialSection="today" />)
    await waitFor(() => expect(client.projectToday).toHaveBeenCalled())
    expect(container.querySelector('[data-reason="no_economics_snapshot"]')).toBeTruthy()
    expect(container.querySelector('[data-state="empty"] [data-reason="no_economics_snapshot"]')).toBeTruthy()
  })

  it('shows a genuine KPI read failure as unavailable, not as an empty result', async () => {
    const client = clientWith({
      session: SCOPED_SESSION,
      projectToday: todayWith({ kpi: { unavailable: { reason_code: 'economics_snapshot_source_unavailable' } } }),
    })
    const { container } = render(<V4Root client={client} initialSection="today" />)
    await waitFor(() => expect(client.projectToday).toHaveBeenCalled())
    expect(container.querySelector('[data-state="unavailable"] [data-reason="economics_snapshot_source_unavailable"]')).toBeTruthy()
  })

  it('shows a partial KPI with mixed-currency uncertainty instead of summing USDT, USD and RUB together', async () => {
    const client = clientWith({
      session: SCOPED_SESSION,
      projectToday: todayWith({
        kpi: {
          item: kpiItem({
            state: 'partial',
            money_by_currency: [
              { currency: 'RUB', revenue_minor: 900_000, cost_minor: 100_000, net_minor: 800_000, scale: 6, source_count: 1 },
              { currency: 'USD', revenue_minor: 5_000_000, cost_minor: 1_000_000, net_minor: 4_000_000, scale: 6, source_count: 1 },
            ],
            missing_sources: ['mixed_currency_requires_exchange_rate'],
            unavailable_reasons: ['mixed_currency_requires_exchange_rate'],
          }),
        },
      }),
    })
    const { container } = render(<V4Root client={client} initialSection="today" />)
    expect(await screen.findByText(/0\.900000 RUB/)).toBeTruthy()
    expect(container.textContent).toContain('5.000000 USD')
    expect(container.querySelector('[data-state="partial"]')).toBeTruthy()
    expect(container.textContent).toContain('mixed_currency_requires_exchange_rate')
  })

  it('reads real evidence provenance, source kind and freshness/completeness through untouched', async () => {
    const client = clientWith({
      session: SCOPED_SESSION,
      projectToday: todayWith({
        evidence: {
          items: [
            {
              evidence_id: 'ev-1',
              source_kind: 'claim_evidence',
              source_field: 'evidence_summary',
              workspace_id: 'w-1',
              project_id: 'p-1',
              provenance: { source_reference: 'report://project/9', content_hash: 'd'.repeat(64) },
              occurred_at: '2026-08-09T12:00:00Z',
              captured_at: '2026-08-09T12:05:00Z',
              freshness: 'stale',
              completeness: 'complete',
              status: 'verified',
              reason: null,
            },
          ],
        },
      }),
    })
    const { container } = render(<V4Root client={client} initialSection="today" />)
    expect(await screen.findByText(/claim_evidence: report:\/\/project\/9/)).toBeTruthy()
    expect(container.textContent).toContain('статус: подтверждено')
    expect(container.textContent).toContain('свежесть: устарели')
    expect(container.textContent).toContain('полнота: полные')
  })

  it('shows an honest empty evidence result when the source read fine and nothing was saved, not a plausible list', async () => {
    const client = clientWith({
      session: SCOPED_SESSION,
      projectToday: todayWith({ evidence: { unavailable: { reason_code: 'no_saved_evidence' } } }),
    })
    const { container } = render(<V4Root client={client} initialSection="today" />)
    await waitFor(() => expect(client.projectToday).toHaveBeenCalled())
    expect(container.querySelector('[data-state="empty"] [data-reason="no_saved_evidence"]')).toBeTruthy()
  })

  it('shows a genuine evidence read failure as unavailable, not as an empty result', async () => {
    const client = clientWith({
      session: SCOPED_SESSION,
      projectToday: todayWith({ evidence: { unavailable: { reason_code: 'evidence_source_unavailable' } } }),
    })
    const { container } = render(<V4Root client={client} initialSection="today" />)
    await waitFor(() => expect(client.projectToday).toHaveBeenCalled())
    expect(container.querySelector('[data-state="unavailable"] [data-reason="evidence_source_unavailable"]')).toBeTruthy()
  })

  it('reads KPI and evidence from the same single project-scoped BFF request as recommendation/alerts/audit, never a second route', async () => {
    const client = clientWith({
      session: SCOPED_SESSION,
      projectToday: todayWith({ kpi: { item: kpiItem() } }),
    })
    render(<V4Root client={client} initialSection="today" />)
    await waitFor(() => expect(client.projectToday).toHaveBeenCalledTimes(1))
    const call = client.projectToday.mock.calls[0][0]
    expect(call.workspaceId).toBe('w-1')
    expect(call.projectId).toBe('p-1')
  })
})

describe('deciding the Today recommendation (project-scoped decision-only contract, PR #141/#142)', () => {
  const recommendationItem = {
    action_id: 'rec-action-1',
    action_type: 'publication.publish',
    intent: 'Опубликовать вечерний ролик',
    status: 'needs_approval',
    risk_score: 42,
  }

  function todayWithRecommendation(overrides = {}) {
    return envelope(DataState.READY, {
      data: {
        recommendation: { item: { ...recommendationItem, ...overrides } },
        risk_alerts: { items: [] },
        decision_audit: { items: [] },
      },
    })
  }

  function decisionResult(status, extra = {}) {
    return {
      action_id: 'rec-action-1',
      workspace_id: 'w-1',
      project_id: 'p-1',
      status,
      previous_status: 'needs_approval',
      decided_by_auth_user_id: 'user-1',
      decided_at: '2026-08-11T09:00:00Z',
      reason: 'reason',
      replayed: false,
      ...extra,
    }
  }

  function clientForRecommendationDecision({ decideResult = null, projectToday = null } = {}) {
    return {
      session: vi.fn().mockResolvedValue(SCOPED_SESSION),
      workspace: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { role: 'owner' } })),
      health: vi.fn().mockResolvedValue(envelope(DataState.UNAVAILABLE, { reason: 'not_checked' })),
      projection: vi.fn().mockResolvedValue(
        envelope(DataState.READY, { data: { paused: false, awaiting_decision: [], settled: [], permissions: [] } }),
      ),
      integrations: vi.fn().mockResolvedValue(envelope(DataState.EMPTY, { reason: 'nothing_declared' })),
      capabilities: vi.fn().mockResolvedValue(envelope(DataState.EMPTY, { reason: 'nothing_declared' })),
      thread: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { messages: [] } })),
      reports: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [] } })),
      fleet: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { accounts: [], summary: {} } })),
      accountFleetList: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], summary: { total: 0, ready: 0, partial: 0, unavailable: 0 } } })),
      accountFleetDetail: vi.fn(),
      pipeline: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], by_stage: {} } })),
      calendar: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { slots: [] } })),
      mediaOperations: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], freshness: { complete: true } } })),
      publicationCalendar: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [], freshness: { complete: true } } })),
      profitCenter: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { profit_by_currency: [], attribution: null } })),
      projectProfitCenter: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { periodStart: '2026-07-01T00:00:00Z', periodEnd: '2026-08-01T00:00:00Z', revenue: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, payouts: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, costs: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, contentCosts: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, profit: { status: 'empty', amounts: [], provenance: [], uncertainty: [] }, conversions: { status: 'empty', total: 0, attributed: 0, attribution_unknown: 0, pending: 0, reversed: 0, coverage: null, provenance: [], uncertainty: [] }, roi: { status: 'unavailable', uncertainty: [] }, roas: { status: 'unavailable', uncertainty: [] }, provenance: [], availability: {}, generatedAt: '2026-08-12T00:00:00Z' } })),
      projectToday: projectToday || vi.fn().mockResolvedValue(todayWithRecommendation()),
      // The legacy control-surfaces transport -- every test in this block
      // asserts this is never called for a recommendation decision.
      mutate: vi.fn(),
      decideProjectAction: vi.fn().mockResolvedValue(decideResult || envelope(DataState.READY, { data: decisionResult('approved') })),
    }
  }

  it.each([
    ['approve', '.v4-decision--approve', 'approved'],
    ['reject', '.v4-decision--reject', 'rejected'],
  ])(
    'sends %s through the decision-only contract with workspace, project, action id and expected_status -- never the legacy route',
    async (kind, selector, expectedStatus) => {
      const client = clientForRecommendationDecision({
        decideResult: envelope(DataState.READY, { data: decisionResult(expectedStatus) }),
      })
      const { container } = render(<V4Root client={client} initialSection="today" />)
      await waitFor(() => expect(container.querySelector(`.v4-recommendation ${selector}`)).toBeTruthy())
      fireEvent.click(container.querySelector(`.v4-recommendation ${selector}`))

      await waitFor(() => expect(client.decideProjectAction).toHaveBeenCalled())
      const call = client.decideProjectAction.mock.calls[0][0]
      expect(call.workspaceId).toBe('w-1')
      expect(call.projectId).toBe('p-1')
      expect(call.actionId).toBe('rec-action-1')
      expect(call.decision).toBe(kind)
      expect(call.reason).toBeTruthy()
      expect(client.mutate).not.toHaveBeenCalled()
    },
  )

  it('sends revise as revision_requested with the operator-typed note as the reason, never a fabricated replacement payload', async () => {
    const client = clientForRecommendationDecision({
      decideResult: envelope(DataState.READY, { data: decisionResult('revision_requested') }),
    })
    const { container } = render(<V4Root client={client} initialSection="today" />)
    await waitFor(() => expect(container.querySelector('.v4-recommendation .v4-decision--revise')).toBeTruthy())
    fireEvent.click(container.querySelector('.v4-recommendation .v4-decision--revise'))

    const input = screen.getByLabelText('Что изменить в рекомендации')
    fireEvent.change(input, { target: { value: 'Уточнить бюджет кампании' } })
    fireEvent.click(screen.getByRole('button', { name: 'Вернуть на доработку' }))

    await waitFor(() => expect(client.decideProjectAction).toHaveBeenCalled())
    const call = client.decideProjectAction.mock.calls[0][0]
    expect(call.decision).toBe('revise')
    expect(call.reason).toBe('Уточнить бюджет кампании')
    expect(Object.keys(call).sort()).toEqual(
      ['actionId', 'decision', 'idempotencyKey', 'projectId', 'reason', 'workspaceId'].sort(),
    )
    expect(client.mutate).not.toHaveBeenCalled()
  })

  it('does not show success or change the card before the server responds', async () => {
    let resolveDecision
    const client = clientForRecommendationDecision()
    client.decideProjectAction = vi.fn().mockReturnValue(new Promise(resolve => { resolveDecision = resolve }))
    const { container } = render(<V4Root client={client} initialSection="today" />)
    await waitFor(() => expect(container.querySelector('.v4-recommendation .v4-decision--approve')).toBeTruthy())
    fireEvent.click(container.querySelector('.v4-recommendation .v4-decision--approve'))
    await waitFor(() => expect(client.decideProjectAction).toHaveBeenCalled())

    // In flight: no failure message, and the control disables itself rather
    // than the card flipping to an approved look ahead of the response.
    expect(container.querySelector('[data-decision="failed"]')).toBeNull()
    expect(container.querySelector('.v4-recommendation .v4-decision--approve').disabled).toBe(true)
    expect(screen.getByText('Опубликовать вечерний ролик')).toBeTruthy()

    resolveDecision(envelope(DataState.READY, { data: decisionResult('approved') }))
    await waitFor(() => expect(client.projectToday).toHaveBeenCalledTimes(2))
  })

  it('reuses the same idempotency key on a genuine repeat click, and treats a replayed response as success, not an error', async () => {
    const client = clientForRecommendationDecision()
    client.decideProjectAction = vi
      .fn()
      .mockResolvedValueOnce(envelope(DataState.READY, { data: decisionResult('approved', { replayed: false }) }))
      .mockResolvedValueOnce(envelope(DataState.READY, { data: decisionResult('approved', { replayed: true }) }))
    const { container } = render(<V4Root client={client} initialSection="today" />)
    await waitFor(() => expect(container.querySelector('.v4-recommendation .v4-decision--approve')).toBeTruthy())

    fireEvent.click(container.querySelector('.v4-recommendation .v4-decision--approve'))
    await waitFor(() => expect(client.decideProjectAction).toHaveBeenCalledTimes(1))
    await waitFor(() => expect(container.querySelector('.v4-recommendation .v4-decision--approve').disabled).toBe(false))
    fireEvent.click(container.querySelector('.v4-recommendation .v4-decision--approve'))
    await waitFor(() => expect(client.decideProjectAction).toHaveBeenCalledTimes(2))

    const [first, second] = client.decideProjectAction.mock.calls.map(call => call[0].idempotencyKey)
    expect(first).toBe(second)
    expect(container.querySelector('[data-decision="failed"]')).toBeNull()
  })

  it('shows an honest failed state on a 409 stale/already-decided response, and refreshes the Today read so status catches up', async () => {
    const client = clientForRecommendationDecision({
      decideResult: envelope(DataState.PARTIAL, { reason: 'action_status_changed' }),
    })
    const { container } = render(<V4Root client={client} initialSection="today" />)
    await waitFor(() => expect(client.projectToday).toHaveBeenCalledTimes(1))
    fireEvent.click(container.querySelector('.v4-recommendation .v4-decision--approve'))

    await waitFor(() => expect(container.querySelector('[data-decision="failed"]')).toBeTruthy())
    expect(container.textContent).toContain('action_status_changed')
    // A stale decision still triggers the same unconditional reload as a
    // successful one -- the next real Today read, not a local guess, is what
    // corrects the card.
    await waitFor(() => expect(client.projectToday).toHaveBeenCalledTimes(2))
  })

  it('preserves the recommendation on a 401/403/404 access error rather than showing a false success', async () => {
    const client = clientForRecommendationDecision({
      decideResult: envelope(DataState.UNAVAILABLE, { reason: 'workspace_role_forbidden' }),
    })
    const { container } = render(<V4Root client={client} initialSection="today" />)
    await waitFor(() => expect(container.querySelector('.v4-recommendation .v4-decision--approve')).toBeTruthy())
    fireEvent.click(container.querySelector('.v4-recommendation .v4-decision--approve'))

    await waitFor(() => expect(container.querySelector('[data-decision="failed"]')).toBeTruthy())
    expect(container.textContent).toContain('workspace_role_forbidden')
    // The recommendation itself is never dropped just because the decision
    // on it was refused -- a refused decision is not a refused read.
    expect(screen.getByText('Опубликовать вечерний ролик')).toBeTruthy()
  })

  it('disables every recommendation decision once the action is no longer needs_approval', async () => {
    const client = clientForRecommendationDecision({
      projectToday: vi.fn().mockResolvedValue(todayWithRecommendation({ status: 'approved' })),
    })
    const { container } = render(<V4Root client={client} initialSection="today" />)
    await waitFor(() => expect(container.querySelector('.v4-recommendation .v4-decision')).toBeTruthy())
    for (const button of container.querySelectorAll('.v4-recommendation .v4-decision')) {
      expect(button.disabled).toBe(true)
    }
    fireEvent.click(container.querySelector('.v4-recommendation .v4-decision--approve'))
    expect(client.decideProjectAction).not.toHaveBeenCalled()
  })
})

describe('media operations (registry list + create dispatch, PR #147/#150/#151 contract)', () => {
  it('reads the media operations registry with the server-supplied workspace and project scope', async () => {
    const client = clientWith({ session: SCOPED_SESSION })
    render(<V4Root client={client} initialSection="media" />)
    await waitFor(() => expect(client.mediaOperations).toHaveBeenCalled())
    const call = client.mediaOperations.mock.calls[0][0]
    expect(call.workspaceId).toBe('w-1')
    expect(call.projectId).toBe('p-1')
  })

  it('shows real operations from the registry, including their attempt history', async () => {
    const client = clientWith({
      session: SCOPED_SESSION,
      mediaOperations: envelope(DataState.READY, {
        data: {
          items: [
            {
              operation_id: 'op-real-1',
              operation_type: 'caption',
              status: 'succeeded',
              subproject_id: 'sub-1',
              attempts_count: 1,
              attempts: [{ attempt_id: 'a1', attempt_no: 1, status: 'succeeded', started_at: 't1', ended_at: 't2' }],
              updated_at: '2026-08-11T00:00:00Z',
            },
          ],
          freshness: { complete: true },
        },
      }),
    })
    render(<V4Root client={client} initialSection="media" />)
    expect(await screen.findByText('Субтитры')).toBeTruthy()
    expect(screen.getByText('Попытка 1: Успешно')).toBeTruthy()
  })

  it('shows a registry read failure as unavailable, never as an empty or successful list', async () => {
    const client = clientWith({
      session: SCOPED_SESSION,
      mediaOperations: envelope(DataState.UNAVAILABLE, { reason: 'media_registry_unavailable' }),
    })
    const { container } = render(<V4Root client={client} initialSection="media" />)
    await waitFor(() => expect(client.mediaOperations).toHaveBeenCalled())
    expect(container.querySelector('[data-reason="media_registry_unavailable"]')).toBeTruthy()
  })

  function clientForCreate(dispatchMocks = {}) {
    const client = clientWith({ session: SCOPED_SESSION })
    return {
      ...client,
      mediaCaption: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { operation_id: 'op-new-1', status: 'accepted' } })),
      mediaTts: vi.fn(),
      mediaVideoStock: vi.fn(),
      mediaVideoUniqualize: vi.fn(),
      mediaVideoDelete: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { operation_id: 'op-new-2', status: 'completed' } })),
      mediaVideoCleanupExpired: vi.fn(),
      mutate: vi.fn(),
      ...dispatchMocks,
    }
  }

  it('creates a caption operation through the canonical media BFF client, with full scope and a fresh idempotency key -- never mutate()', async () => {
    const client = clientForCreate()
    render(<V4Root client={client} initialSection="media" />)
    await waitFor(() => expect(client.mediaOperations).toHaveBeenCalled())

    fireEvent.change(screen.getByLabelText('ID подпроекта'), { target: { value: 'sub-1' } })
    fireEvent.change(screen.getByLabelText('Текст'), { target: { value: 'Заголовок' } })
    fireEvent.click(screen.getByRole('button', { name: 'Создать операцию' }))

    await waitFor(() => expect(client.mediaCaption).toHaveBeenCalled())
    const call = client.mediaCaption.mock.calls[0][0]
    expect(call.workspaceId).toBe('w-1')
    expect(call.projectId).toBe('p-1')
    expect(call.subprojectId).toBe('sub-1')
    expect(call.text).toBe('Заголовок')
    expect(typeof call.idempotencyKey).toBe('string')
    expect(call.idempotencyKey.length).toBeGreaterThanOrEqual(8)
    expect(client.mutate).not.toHaveBeenCalled()
  })

  it('routes a video-delete create to the video-delete method, not caption or any legacy route', async () => {
    const client = clientForCreate()
    render(<V4Root client={client} initialSection="media" />)
    await waitFor(() => expect(client.mediaOperations).toHaveBeenCalled())

    fireEvent.change(screen.getByLabelText('Тип операции'), { target: { value: 'video_delete' } })
    fireEvent.change(screen.getByLabelText('ID подпроекта'), { target: { value: 'sub-1' } })
    fireEvent.change(screen.getByLabelText('Ссылка на файл в хранилище'), { target: { value: 'storage://x' } })
    fireEvent.click(screen.getByRole('button', { name: 'Создать операцию' }))

    await waitFor(() => expect(client.mediaVideoDelete).toHaveBeenCalled())
    expect(client.mediaCaption).not.toHaveBeenCalled()
    expect(client.mutate).not.toHaveBeenCalled()
  })

  it('re-reads the registry after a successful create instead of inventing a row locally', async () => {
    const client = clientForCreate()
    render(<V4Root client={client} initialSection="media" />)
    await waitFor(() => expect(client.mediaOperations).toHaveBeenCalledTimes(1))

    fireEvent.change(screen.getByLabelText('ID подпроекта'), { target: { value: 'sub-1' } })
    fireEvent.change(screen.getByLabelText('Текст'), { target: { value: 'Заголовок' } })
    fireEvent.click(screen.getByRole('button', { name: 'Создать операцию' }))

    await waitFor(() => expect(client.mediaOperations).toHaveBeenCalledTimes(2))
  })

  it('shows a genuinely failed create (provider_unavailable) honestly, never a false success, and still re-reads', async () => {
    const client = clientForCreate({
      mediaCaption: vi.fn().mockResolvedValue(envelope(DataState.UNAVAILABLE, { reason: 'provider_unavailable' })),
    })
    const { container } = render(<V4Root client={client} initialSection="media" />)
    await waitFor(() => expect(client.mediaOperations).toHaveBeenCalledTimes(1))

    fireEvent.change(screen.getByLabelText('ID подпроекта'), { target: { value: 'sub-1' } })
    fireEvent.change(screen.getByLabelText('Текст'), { target: { value: 'Заголовок' } })
    fireEvent.click(screen.getByRole('button', { name: 'Создать операцию' }))

    await waitFor(() => expect(container.querySelector('[data-outcome="failed"]')).toBeTruthy())
    expect(container.textContent).toContain('provider_unavailable')
    expect(container.querySelector('[data-outcome="succeeded"]')).toBeNull()
    await waitFor(() => expect(client.mediaOperations).toHaveBeenCalledTimes(2))
  })

  it('shows a duplicate (409) create outcome as informational, not as a hard failure', async () => {
    const client = clientForCreate({
      mediaCaption: vi.fn().mockResolvedValue(envelope(DataState.PARTIAL, { reason: 'duplicate_job' })),
    })
    const { container } = render(<V4Root client={client} initialSection="media" />)
    await waitFor(() => expect(client.mediaOperations).toHaveBeenCalledTimes(1))

    fireEvent.change(screen.getByLabelText('ID подпроекта'), { target: { value: 'sub-1' } })
    fireEvent.change(screen.getByLabelText('Текст'), { target: { value: 'Заголовок' } })
    fireEvent.click(screen.getByRole('button', { name: 'Создать операцию' }))

    await waitFor(() => expect(container.querySelector('[data-outcome="duplicate"]')).toBeTruthy())
    expect(container.querySelector('[data-outcome="failed"]')).toBeNull()
  })

  it('never sends a create request when the required field for the selected type is missing', async () => {
    const client = clientForCreate()
    render(<V4Root client={client} initialSection="media" />)
    await waitFor(() => expect(client.mediaOperations).toHaveBeenCalled())
    const submit = screen.getByRole('button', { name: 'Создать операцию' })
    expect(submit.disabled).toBe(true)
    fireEvent.click(submit)
    expect(client.mediaCaption).not.toHaveBeenCalled()
  })

  it('does not read the registry, render a create form, or issue any request when there is no project scope', async () => {
    const client = clientWith({
      session: envelope(DataState.READY, { data: { user: { id: 'u', email: 'e' } } }),
    })
    const { container } = render(<V4Root client={client} initialSection="media" />)
    await waitFor(() => expect(client.session).toHaveBeenCalled())
    expect(client.mediaOperations).not.toHaveBeenCalled()
    expect(container.querySelector('form')).toBeNull()
  })

  it('shows an honest empty registry from a real read, not a fabricated list', async () => {
    const client = clientWith({
      session: SCOPED_SESSION,
      mediaOperations: envelope(DataState.EMPTY, { reason: 'media_registry_empty' }),
    })
    const { container } = render(<V4Root client={client} initialSection="media" />)
    await waitFor(() => expect(client.mediaOperations).toHaveBeenCalled())
    expect(container.querySelector('.v4-state--empty')).toBeTruthy()
    expect(screen.getByText('media_registry_empty')).toBeTruthy()
  })

  it('does not send a second create request if the operator submits again before the first one resolves', async () => {
    let resolveCaption
    const captionPromise = new Promise(resolve => {
      resolveCaption = resolve
    })
    const client = clientForCreate({ mediaCaption: vi.fn().mockReturnValue(captionPromise) })
    render(<V4Root client={client} initialSection="media" />)
    await waitFor(() => expect(client.mediaOperations).toHaveBeenCalledTimes(1))

    fireEvent.change(screen.getByLabelText('ID подпроекта'), { target: { value: 'sub-1' } })
    fireEvent.change(screen.getByLabelText('Текст'), { target: { value: 'Заголовок' } })
    const submit = screen.getByRole('button', { name: 'Создать операцию' })
    fireEvent.click(submit)

    await waitFor(() => expect(submit.disabled).toBe(true))
    // Click again and submit the form directly -- neither should reach the
    // dispatch a second time while the first request is still in flight.
    fireEvent.click(submit)
    fireEvent.submit(submit.closest('form'))
    expect(client.mediaCaption).toHaveBeenCalledTimes(1)

    resolveCaption(envelope(DataState.READY, { data: { operation_id: 'op-real-1' } }))
    await waitFor(() => expect(client.mediaOperations).toHaveBeenCalledTimes(2))
  })

  it('shows a genuine failure from a thrown transport error honestly, using its error code as the reason', async () => {
    const client = clientForCreate({
      mediaCaption: vi.fn().mockRejectedValue({ code: 'network_error' }),
    })
    const { container } = render(<V4Root client={client} initialSection="media" />)
    await waitFor(() => expect(client.mediaOperations).toHaveBeenCalledTimes(1))

    fireEvent.change(screen.getByLabelText('ID подпроекта'), { target: { value: 'sub-1' } })
    fireEvent.change(screen.getByLabelText('Текст'), { target: { value: 'Заголовок' } })
    fireEvent.click(screen.getByRole('button', { name: 'Создать операцию' }))

    await waitFor(() => expect(container.querySelector('[data-outcome="failed"]')).toBeTruthy())
    expect(container.textContent).toContain('network_error')
    expect(container.querySelector('[data-outcome="succeeded"]')).toBeNull()
  })

  it('moves focus to the outcome message after a real async create round-trip resolves', async () => {
    const client = clientForCreate()
    const { container } = render(<V4Root client={client} initialSection="media" />)
    await waitFor(() => expect(client.mediaOperations).toHaveBeenCalledTimes(1))

    fireEvent.change(screen.getByLabelText('ID подпроекта'), { target: { value: 'sub-1' } })
    fireEvent.change(screen.getByLabelText('Текст'), { target: { value: 'Заголовок' } })
    fireEvent.click(screen.getByRole('button', { name: 'Создать операцию' }))

    await waitFor(() => expect(container.querySelector('[data-outcome="succeeded"]')).toBeTruthy())
    expect(document.activeElement).toBe(container.querySelector('[data-outcome="succeeded"]'))
  })
})

describe('publication calendar (Publication Calendar Core, PR #155 contract)', () => {
  const ONE_MASTER_CALENDAR = envelope(DataState.READY, {
    data: {
      items: [
        {
          entry_id: 'calendar-master-real-1',
          entry_kind: 'master',
          version: 3,
          data: {
            master_entry_id: null,
            account_id: null,
            version: 3,
            content_lineage: { ref: 'platform_variant:real-1' },
            state: 'approved',
            scheduled_at_utc: '2026-02-01T10:00:00+00:00',
            timezone: 'Europe/Moscow',
            local_datetime: '2026-02-01T13:00:00',
            owner_moscow_datetime: '2026-02-01T13:00:00',
            dst_resolution: 'not_applicable',
            approval: { approval_id: 'approval-real-1', actor: 'owner', occurred_at: '2026-02-01T09:00:00Z', policy_version: null },
            publication: { platform_post_id: null, published_at: null },
            audit: { created_at: '2026-02-01T08:00:00Z', updated_at: '2026-02-01T09:00:00Z', last_actor: 'owner' },
            media_operation: null,
            error_code: null,
          },
        },
      ],
      freshness: { complete: true },
    },
  })

  it('reads the publication calendar with the server-supplied workspace and project scope, as a call distinct from the legacy calendar() read', async () => {
    const client = clientWith({ session: SCOPED_SESSION })
    render(<V4Root client={client} initialSection="publication-calendar" />)
    await waitFor(() => expect(client.publicationCalendar).toHaveBeenCalled())
    const call = client.publicationCalendar.mock.calls[0][0]
    expect(call.workspaceId).toBe('w-1')
    expect(call.projectId).toBe('p-1')
    // Both routes are real and both fire (V4Root reads every project-scoped
    // section eagerly, same as every other section) -- this pins that they
    // are two distinct client methods, neither masquerading as the other.
    expect(client.calendar).toHaveBeenCalled()
    expect(client.publicationCalendar).not.toBe(client.calendar)
  })

  it('shows real master and Account Edition entries from the registry, distinct entry kinds', async () => {
    const client = clientWith({ session: SCOPED_SESSION, publicationCalendar: ONE_MASTER_CALENDAR })
    const { container } = render(<V4Root client={client} initialSection="publication-calendar" />)
    await waitFor(() => expect(container.querySelector('.v4-row')).toBeTruthy())
    // The same ref also legitimately appears in the override form's master
    // picker <option>, so this scopes to the list card's own row text.
    const row = container.querySelector('.v4-row')
    expect(row.textContent).toContain('platform_variant:real-1')
    expect(row.textContent).toContain('2026-02-01T13:00:00')
  })

  it('shows a registry read failure as unavailable, never as an empty or successful list', async () => {
    const client = clientWith({
      session: SCOPED_SESSION,
      publicationCalendar: envelope(DataState.UNAVAILABLE, { reason: 'publication_calendar_unavailable' }),
    })
    const { container } = render(<V4Root client={client} initialSection="publication-calendar" />)
    await waitFor(() => expect(client.publicationCalendar).toHaveBeenCalled())
    expect(container.querySelector('[data-reason="publication_calendar_unavailable"]')).toBeTruthy()
  })

  it('shows an honest empty calendar from a real read, not a fabricated schedule', async () => {
    const client = clientWith({
      session: SCOPED_SESSION,
      publicationCalendar: envelope(DataState.EMPTY, { reason: 'publication_calendar_empty' }),
    })
    const { container } = render(<V4Root client={client} initialSection="publication-calendar" />)
    await waitFor(() => expect(client.publicationCalendar).toHaveBeenCalled())
    expect(container.querySelector('.v4-state--empty')).toBeTruthy()
    expect(screen.getByText('publication_calendar_empty')).toBeTruthy()
  })

  function clientForCalendarCreate(overrides = {}) {
    const client = clientWith({ session: SCOPED_SESSION, publicationCalendar: ONE_MASTER_CALENDAR })
    return {
      ...client,
      publicationCalendarCreateMaster: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { id: 'calendar-master-new-1' } })),
      publicationCalendarCreateOverride: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { id: 'calendar-edition-new-1' } })),
      publicationCalendarTransition: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { entry_id: 'calendar-master-real-1', version: 4 } })),
      mutate: vi.fn(),
      ...overrides,
    }
  }

  it('creates a master schedule entry through the canonical client, with full scope, a client-generated UUID master id and a fresh idempotency key -- never mutate()', async () => {
    const client = clientForCalendarCreate()
    render(<V4Root client={client} initialSection="publication-calendar" />)
    await waitFor(() => expect(client.publicationCalendar).toHaveBeenCalled())

    fireEvent.change(screen.getByLabelText('Ссылка на content lineage мастер-записи'), { target: { value: 'platform_variant:new-1' } })
    fireEvent.change(screen.getByLabelText('Дата и время мастер-записи (местные)'), { target: { value: '2026-03-01T09:00' } })
    fireEvent.change(screen.getByLabelText('Часовой пояс мастер-записи (IANA)'), { target: { value: 'Europe/Moscow' } })
    fireEvent.click(screen.getByRole('button', { name: 'Создать мастер-запись' }))

    await waitFor(() => expect(client.publicationCalendarCreateMaster).toHaveBeenCalled())
    const call = client.publicationCalendarCreateMaster.mock.calls[0][0]
    expect(call.workspaceId).toBe('w-1')
    expect(call.projectId).toBe('p-1')
    expect(call.contentLineageRef).toBe('platform_variant:new-1')
    expect(call.timezone).toBe('Europe/Moscow')
    expect(typeof call.masterId).toBe('string')
    expect(call.masterId).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i)
    expect(typeof call.idempotencyKey).toBe('string')
    expect(call.idempotencyKey.length).toBeGreaterThanOrEqual(8)
    expect(client.mutate).not.toHaveBeenCalled()
  })

  it('creates an Account Edition override through the canonical client, routed to its own method -- never the master method or mutate()', async () => {
    const client = clientForCalendarCreate()
    render(<V4Root client={client} initialSection="publication-calendar" />)
    await waitFor(() => expect(client.publicationCalendar).toHaveBeenCalled())

    fireEvent.change(screen.getByLabelText('Мастер-запись'), { target: { value: 'calendar-master-real-1' } })
    fireEvent.change(screen.getByLabelText('ID аккаунта'), { target: { value: '11111111-1111-4111-8111-111111111111' } })
    fireEvent.change(screen.getByLabelText('ID Account Edition'), { target: { value: '22222222-2222-4222-8222-222222222222' } })
    fireEvent.change(screen.getByLabelText('Дата и время override (местные)'), { target: { value: '2026-03-01T10:00' } })
    fireEvent.change(screen.getByLabelText('Часовой пояс override (IANA)'), { target: { value: 'America/New_York' } })
    fireEvent.click(screen.getByRole('button', { name: 'Создать override' }))

    await waitFor(() => expect(client.publicationCalendarCreateOverride).toHaveBeenCalled())
    const call = client.publicationCalendarCreateOverride.mock.calls[0][0]
    expect(call.workspaceId).toBe('w-1')
    expect(call.projectId).toBe('p-1')
    expect(call.masterId).toBe('calendar-master-real-1')
    expect(call.accountId).toBe('11111111-1111-4111-8111-111111111111')
    expect(typeof call.editionScheduleId).toBe('string')
    expect(call.editionScheduleId).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i)
    expect(client.publicationCalendarCreateMaster).not.toHaveBeenCalled()
    expect(client.mutate).not.toHaveBeenCalled()
  })

  it('re-reads the calendar after a successful master create instead of inventing a row locally', async () => {
    const client = clientForCalendarCreate()
    render(<V4Root client={client} initialSection="publication-calendar" />)
    await waitFor(() => expect(client.publicationCalendar).toHaveBeenCalledTimes(1))

    fireEvent.change(screen.getByLabelText('Ссылка на content lineage мастер-записи'), { target: { value: 'platform_variant:new-1' } })
    fireEvent.change(screen.getByLabelText('Дата и время мастер-записи (местные)'), { target: { value: '2026-03-01T09:00' } })
    fireEvent.change(screen.getByLabelText('Часовой пояс мастер-записи (IANA)'), { target: { value: 'Europe/Moscow' } })
    fireEvent.click(screen.getByRole('button', { name: 'Создать мастер-запись' }))

    await waitFor(() => expect(client.publicationCalendar).toHaveBeenCalledTimes(2))
  })

  it('shows a genuine slot/idempotency conflict (409) as an informational outcome, not a hard failure -- and still re-reads', async () => {
    const client = clientForCalendarCreate({
      publicationCalendarCreateOverride: vi.fn().mockResolvedValue(envelope(DataState.PARTIAL, { reason: 'dashboard_data_conflict' })),
    })
    const { container } = render(<V4Root client={client} initialSection="publication-calendar" />)
    await waitFor(() => expect(client.publicationCalendar).toHaveBeenCalledTimes(1))

    fireEvent.change(screen.getByLabelText('Мастер-запись'), { target: { value: 'calendar-master-real-1' } })
    fireEvent.change(screen.getByLabelText('ID аккаунта'), { target: { value: '11111111-1111-4111-8111-111111111111' } })
    fireEvent.change(screen.getByLabelText('ID Account Edition'), { target: { value: '22222222-2222-4222-8222-222222222222' } })
    fireEvent.change(screen.getByLabelText('Дата и время override (местные)'), { target: { value: '2026-03-01T10:00' } })
    fireEvent.change(screen.getByLabelText('Часовой пояс override (IANA)'), { target: { value: 'America/New_York' } })
    fireEvent.click(screen.getByRole('button', { name: 'Создать override' }))

    await waitFor(() => expect(container.querySelector('[data-outcome="conflict"]')).toBeTruthy())
    expect(container.textContent).toContain('dashboard_data_conflict')
    expect(container.querySelector('[data-outcome="failed"]')).toBeNull()
    await waitFor(() => expect(client.publicationCalendar).toHaveBeenCalledTimes(2))
  })

  it('shows a genuinely failed master create honestly, never a false success, and still re-reads', async () => {
    const client = clientForCalendarCreate({
      publicationCalendarCreateMaster: vi.fn().mockResolvedValue(envelope(DataState.UNAVAILABLE, { reason: 'workspace_write_denied' })),
    })
    const { container } = render(<V4Root client={client} initialSection="publication-calendar" />)
    await waitFor(() => expect(client.publicationCalendar).toHaveBeenCalledTimes(1))

    fireEvent.change(screen.getByLabelText('Ссылка на content lineage мастер-записи'), { target: { value: 'platform_variant:new-1' } })
    fireEvent.change(screen.getByLabelText('Дата и время мастер-записи (местные)'), { target: { value: '2026-03-01T09:00' } })
    fireEvent.change(screen.getByLabelText('Часовой пояс мастер-записи (IANA)'), { target: { value: 'Europe/Moscow' } })
    fireEvent.click(screen.getByRole('button', { name: 'Создать мастер-запись' }))

    await waitFor(() => expect(container.querySelector('[data-outcome="failed"]')).toBeTruthy())
    expect(container.textContent).toContain('workspace_write_denied')
    expect(container.querySelector('[data-outcome="succeeded"]')).toBeNull()
    await waitFor(() => expect(client.publicationCalendar).toHaveBeenCalledTimes(2))
  })

  it('never sends a create request and renders neither create form when there is no project scope', async () => {
    const client = clientWith({
      session: envelope(DataState.READY, { data: { user: { id: 'u', email: 'e' } } }),
    })
    const { container } = render(<V4Root client={client} initialSection="publication-calendar" />)
    await waitFor(() => expect(client.session).toHaveBeenCalled())
    expect(client.publicationCalendar).not.toHaveBeenCalled()
    expect(container.querySelectorAll('form').length).toBe(0)
  })

  describe('lifecycle transitions (PR #158 contract completeness)', () => {
    it('transitions an entry through the canonical client with its real version and scope, a fresh idempotency key -- never mutate()', async () => {
      const client = clientForCalendarCreate()
      const { container } = render(<V4Root client={client} initialSection="publication-calendar" />)
      await waitFor(() => expect(container.querySelector('.v4-row')).toBeTruthy())

      fireEvent.click(screen.getByRole('button', { name: 'Приостановить' }))

      await waitFor(() => expect(client.publicationCalendarTransition).toHaveBeenCalled())
      const call = client.publicationCalendarTransition.mock.calls[0][0]
      expect(call.workspaceId).toBe('w-1')
      expect(call.projectId).toBe('p-1')
      expect(call.entryId).toBe('calendar-master-real-1')
      expect(call.entryKind).toBe('master')
      expect(call.targetState).toBe('paused')
      // The real version read from ONE_MASTER_CALENDAR (3), never guessed or incremented client-side.
      expect(call.expectedVersion).toBe(3)
      expect(typeof call.idempotencyKey).toBe('string')
      expect(call.idempotencyKey.length).toBeGreaterThanOrEqual(8)
      expect(client.mutate).not.toHaveBeenCalled()
    })

    it('never sends target_state "published" through this UI -- there is no control that can produce it', async () => {
      const client = clientForCalendarCreate()
      render(<V4Root client={client} initialSection="publication-calendar" />)
      await waitFor(() => expect(client.publicationCalendar).toHaveBeenCalled())
      expect(screen.queryByRole('button', { name: /Опубликовать/i })).toBeNull()
      fireEvent.click(screen.getByRole('button', { name: 'Приостановить' }))
      await waitFor(() => expect(client.publicationCalendarTransition).toHaveBeenCalled())
      expect(client.publicationCalendarTransition.mock.calls[0][0].targetState).not.toBe('published')
    })

    it('re-reads the calendar after every transition attempt -- succeeded, conflict, or failed alike', async () => {
      const client = clientForCalendarCreate()
      render(<V4Root client={client} initialSection="publication-calendar" />)
      await waitFor(() => expect(client.publicationCalendar).toHaveBeenCalledTimes(1))

      fireEvent.click(screen.getByRole('button', { name: 'Приостановить' }))
      await waitFor(() => expect(client.publicationCalendar).toHaveBeenCalledTimes(2))
    })

    it('does not send a second transition request if the operator clicks again before the first one resolves', async () => {
      let resolveTransition
      const transitionPromise = new Promise(resolve => {
        resolveTransition = resolve
      })
      const client = clientForCalendarCreate({ publicationCalendarTransition: vi.fn().mockReturnValue(transitionPromise) })
      render(<V4Root client={client} initialSection="publication-calendar" />)
      await waitFor(() => expect(client.publicationCalendar).toHaveBeenCalledTimes(1))

      const pause = screen.getByRole('button', { name: 'Приостановить' })
      fireEvent.click(pause)
      await waitFor(() => expect(pause.disabled).toBe(true))
      // Click again while the first request is still in flight -- every
      // transition button in the section is disabled during this window
      // (a single section-wide "sending" slot), so a repeat click reaches
      // neither this button's own handler nor a second dispatch.
      fireEvent.click(pause)
      expect(client.publicationCalendarTransition).toHaveBeenCalledTimes(1)

      resolveTransition(envelope(DataState.READY, { data: { entry_id: 'calendar-master-real-1', version: 4 } }))
      await waitFor(() => expect(client.publicationCalendar).toHaveBeenCalledTimes(2))
    })

    it('shows a real stale-version conflict honestly and re-reads so the next attempt uses the fresh version', async () => {
      const client = clientForCalendarCreate({
        publicationCalendarTransition: vi.fn().mockResolvedValue(envelope(DataState.PARTIAL, { reason: 'calendar_version_stale' })),
      })
      const { container } = render(<V4Root client={client} initialSection="publication-calendar" />)
      await waitFor(() => expect(client.publicationCalendar).toHaveBeenCalledTimes(1))

      fireEvent.click(screen.getByRole('button', { name: 'Приостановить' }))

      await waitFor(() => expect(container.querySelector('[data-outcome="conflict"]')).toBeTruthy())
      expect(container.querySelector('[data-outcome="conflict"]').getAttribute('data-reason')).toBe('calendar_version_stale')
      expect(container.textContent).toContain('calendar_version_stale')
      await waitFor(() => expect(client.publicationCalendar).toHaveBeenCalledTimes(2))
    })

    it('shows a real slot conflict honestly, distinct from a stale-version conflict', async () => {
      const client = clientForCalendarCreate({
        publicationCalendarTransition: vi.fn().mockResolvedValue(envelope(DataState.PARTIAL, { reason: 'calendar_slot_conflict' })),
      })
      const { container } = render(<V4Root client={client} initialSection="publication-calendar" />)
      await waitFor(() => expect(client.publicationCalendar).toHaveBeenCalledTimes(1))

      fireEvent.click(screen.getByRole('button', { name: 'Приостановить' }))

      await waitFor(() => expect(container.querySelector('[data-outcome="conflict"]')).toBeTruthy())
      expect(container.querySelector('[data-outcome="conflict"]').getAttribute('data-reason')).toBe('calendar_slot_conflict')
    })

    it('shows a genuine access/scope failure honestly, never a false success', async () => {
      const client = clientForCalendarCreate({
        publicationCalendarTransition: vi.fn().mockResolvedValue(envelope(DataState.UNAVAILABLE, { reason: 'workspace_write_denied' })),
      })
      const { container } = render(<V4Root client={client} initialSection="publication-calendar" />)
      await waitFor(() => expect(client.publicationCalendar).toHaveBeenCalledTimes(1))

      fireEvent.click(screen.getByRole('button', { name: 'Приостановить' }))

      await waitFor(() => expect(container.querySelector('[data-outcome="failed"]')).toBeTruthy())
      expect(container.textContent).toContain('workspace_write_denied')
      expect(container.querySelector('[data-outcome="succeeded"]')).toBeNull()
    })

    it('never issues a transition request and offers no transition control when there is no project scope', async () => {
      const client = clientWith({
        session: envelope(DataState.READY, { data: { user: { id: 'u', email: 'e' } } }),
      })
      const { container } = render(<V4Root client={client} initialSection="publication-calendar" />)
      await waitFor(() => expect(client.session).toHaveBeenCalled())
      expect(container.querySelectorAll('.v4-row button').length).toBe(0)
    })
  })
})

describe('project brain (knowledge context, lesson promotion, workspace role -- PR #162 reconciliation)', () => {
  const REAL_ITEM_ID = '5b1e6b0a-2f3d-4a7a-9c1a-0f2b6b0e8f31'

  function clientForBrain(overrides = {}) {
    return {
      ...clientWith({ session: SCOPED_SESSION }),
      knowledgeContext: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { items: [] } })),
      promoteKnowledgeLesson: vi.fn(),
      ...overrides,
    }
  }

  function fillPromotionForm() {
    fireEvent.change(screen.getByLabelText(/ID знания-источника/), { target: { value: REAL_ITEM_ID } })
    fireEvent.change(screen.getByLabelText(/Заголовок обобщённого знания/), { target: { value: 'Title' } })
    fireEvent.change(screen.getByLabelText(/Обобщённый текст/), { target: { value: 'Content' } })
    fireEvent.change(screen.getByLabelText(/Обоснование продвижения/), { target: { value: 'Reason' } })
  }

  it("reads the caller's real workspace role and never assumes owner", async () => {
    const client = clientForBrain({
      workspace: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { role: 'viewer' } })),
    })
    render(<V4Root client={client} initialSection="brain" />)
    await waitFor(() => expect(client.workspace).toHaveBeenCalledWith(expect.objectContaining({ workspaceId: 'w-1' })))
    expect(await screen.findByText(/viewer/)).toBeTruthy()
    expect(screen.queryByLabelText(/ID знания-источника/)).toBeFalsy()
  })

  it('hides the promotion form when the workspace role read itself fails, never defaulting to permissive', async () => {
    const client = clientForBrain({
      workspace: vi.fn().mockResolvedValue(envelope(DataState.UNAVAILABLE, { reason: 'domain_read_failed' })),
    })
    render(<V4Root client={client} initialSection="brain" />)
    await waitFor(() => expect(client.workspace).toHaveBeenCalled())
    expect(await screen.findByText(/роль в текущем воркспейсе ещё не подтверждена backend/)).toBeTruthy()
  })

  it('searches /knowledge/context with full scope and the typed language/GEO filters', async () => {
    const client = clientForBrain()
    render(<V4Root client={client} initialSection="brain" />)
    await waitFor(() => expect(client.workspace).toHaveBeenCalled())

    fireEvent.change(screen.getByLabelText('Поиск контекста знаний проекта'), { target: { value: 'onboarding' } })
    fireEvent.change(screen.getByLabelText('Фильтр по языку'), { target: { value: 'ru' } })
    fireEvent.change(screen.getByLabelText('Фильтр по GEO'), { target: { value: 'RU' } })
    const buttons = screen.getAllByRole('button', { name: 'Искать' })
    fireEvent.click(buttons[buttons.length - 1])

    await waitFor(() => expect(client.knowledgeContext).toHaveBeenCalled())
    const call = client.knowledgeContext.mock.calls[0][0]
    expect(call.workspaceId).toBe('w-1')
    expect(call.projectId).toBe('p-1')
    expect(call.query).toBe('onboarding')
    expect(call.language).toBe('ru')
    expect(call.geo).toBe('RU')
  })

  it('promotes a lesson scoped to the current project with a fresh idempotency key, then shows the real server outcome', async () => {
    const client = clientForBrain({
      promoteKnowledgeLesson: vi
        .fn()
        .mockResolvedValue(envelope(DataState.READY, { data: { id: 'promotion-real-1', status: 'approved' } })),
    })
    render(<V4Root client={client} initialSection="brain" />)
    await waitFor(() => expect(client.workspace).toHaveBeenCalled())

    fillPromotionForm()
    fireEvent.click(screen.getByRole('button', { name: /Продвинуть в нишевые знания/ }))

    await waitFor(() => expect(client.promoteKnowledgeLesson).toHaveBeenCalled())
    const call = client.promoteKnowledgeLesson.mock.calls[0][0]
    expect(call.workspaceId).toBe('w-1')
    expect(call.sourceProjectId).toBe('p-1')
    expect(call.sourceItemId).toBe(REAL_ITEM_ID)
    expect(call.targetScope).toBe('NICHE')
    expect(typeof call.idempotencyKey).toBe('string')
    expect(call.idempotencyKey.length).toBeGreaterThanOrEqual(8)

    await waitFor(() => expect(screen.getByText(/promotion-real-1/)).toBeTruthy())
  })

  it('re-reads the last /knowledge/context query after a successful promotion instead of leaving it stale (send-then-re-read)', async () => {
    const client = clientForBrain({
      promoteKnowledgeLesson: vi
        .fn()
        .mockResolvedValue(envelope(DataState.READY, { data: { id: 'promotion-real-2', status: 'approved' } })),
    })
    render(<V4Root client={client} initialSection="brain" />)
    await waitFor(() => expect(client.workspace).toHaveBeenCalled())

    fireEvent.change(screen.getByLabelText('Поиск контекста знаний проекта'), { target: { value: 'onboarding' } })
    const searchButtons = screen.getAllByRole('button', { name: 'Искать' })
    fireEvent.click(searchButtons[searchButtons.length - 1])
    await waitFor(() => expect(client.knowledgeContext).toHaveBeenCalledTimes(1))

    fillPromotionForm()
    fireEvent.click(screen.getByRole('button', { name: /Продвинуть в нишевые знания/ }))

    await waitFor(() => expect(client.knowledgeContext).toHaveBeenCalledTimes(2))
    expect(client.knowledgeContext.mock.calls[1][0].query).toBe('onboarding')
  })

  it('shows a denied outcome exactly as the server sent it when promotion is refused (403), never as a silent success', async () => {
    const client = clientForBrain({
      promoteKnowledgeLesson: vi
        .fn()
        .mockResolvedValue(envelope(DataState.UNAVAILABLE, { reason: 'knowledge_lesson_promotion_denied' })),
    })
    render(<V4Root client={client} initialSection="brain" />)
    await waitFor(() => expect(client.workspace).toHaveBeenCalled())

    fillPromotionForm()
    fireEvent.click(screen.getByRole('button', { name: /Продвинуть в нишевые знания/ }))

    await waitFor(() => expect(screen.getByText(/knowledge_lesson_promotion_denied/)).toBeTruthy())
    expect(document.querySelector('[data-outcome="succeeded"]')).toBeNull()
  })

  it('offers no context search and no promotion form at all when there is no project scope', async () => {
    const client = {
      ...clientWith({ session: envelope(DataState.READY, { data: { user: { id: 'u', email: 'e' } } }) }),
      workspace: vi.fn().mockResolvedValue(envelope(DataState.READY, { data: { role: 'owner' } })),
      knowledgeContext: vi.fn(),
      promoteKnowledgeLesson: vi.fn(),
    }
    render(<V4Root client={client} initialSection="brain" />)
    await waitFor(() => expect(client.session).toHaveBeenCalled())
    expect(screen.queryByLabelText('Поиск контекста знаний проекта')).toBeFalsy()
    expect(client.knowledgeContext).not.toHaveBeenCalled()
  })
})
