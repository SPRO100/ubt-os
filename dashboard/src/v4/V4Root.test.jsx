/**
 * V4Root binds the canonical client to the shell.
 *
 * The interesting behaviour is not what it renders when everything works —
 * it is what it refuses to claim when something is missing. A screen that
 * quietly reports "nothing waiting" or "active" on absent data is worse than
 * one that admits it does not know.
 */
import { render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import V4Root from './V4Root'
import { DataState, envelope } from './contracts'

function clientWith({ session, projection = null, health = null }) {
  return {
    session: vi.fn().mockResolvedValue(session),
    health: vi.fn().mockResolvedValue(health || envelope(DataState.UNAVAILABLE, { reason: 'not_checked' })),
    projection: vi.fn().mockResolvedValue(projection || envelope(DataState.UNAVAILABLE, { reason: 'not_checked' })),
  }
}

const SCOPED_SESSION = envelope(DataState.READY, {
  data: { user: { id: 'user-1', email: 'owner@example.com', workspace_id: 'w-1', project_id: 'p-1' } },
})

describe('V4Root projection binding', () => {
  it('reads the projection with the server-supplied scope only', async () => {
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
