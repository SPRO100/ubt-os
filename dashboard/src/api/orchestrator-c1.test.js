import { afterEach, expect, it, vi } from 'vitest'

function response(status, data) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: vi.fn().mockResolvedValue(data),
  }
}

async function loadApi() {
  vi.resetModules()
  vi.stubEnv('VITE_DASHBOARD_BFF_ENABLED', 'true')
  vi.stubEnv('VITE_DASHBOARD_V3', 'true')
  vi.stubEnv('VITE_API_BASE', '/api/v1')
  return import('./index')
}

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  vi.unstubAllEnvs()
})

it('uses cookie-authenticated C1 thread and turn routes', async () => {
  const fetchMock = vi.fn().mockResolvedValue(response(200, []))
  vi.stubGlobal('fetch', fetchMock)
  const api = await loadApi()

  await api.fetchOrchestratorThreads('workspace-1', {
    kind: 'strategy_lab',
    limit: 1,
  })
  await api.createOrchestratorThread('workspace-1', {
    kind: 'strategy_lab',
    project_id: null,
    title: 'Strategy Lab',
  })
  await api.sendOrchestratorTurn('workspace-1', 'thread-1', {
    content: 'Prepare a recommendation',
  })
  await api.decideOrchestratorAction(
    'workspace-1',
    'action-1',
    'approve',
    'Owner approved',
  )

  expect(fetchMock.mock.calls.map(call => [call[0], call[1].method])).toEqual([
    [
      '/api/v1/workspaces/workspace-1/orchestrator/threads?limit=1&kind=strategy_lab',
      undefined,
    ],
    ['/api/v1/workspaces/workspace-1/orchestrator/threads', 'POST'],
    [
      '/api/v1/workspaces/workspace-1/orchestrator/threads/thread-1/turns',
      'POST',
    ],
    [
      '/api/v1/workspaces/workspace-1/orchestrator/actions/action-1/approve',
      'POST',
    ],
  ])
  for (const [, options] of fetchMock.mock.calls) {
    expect(options.credentials).toBe('include')
    expect(options.headers?.Authorization).toBeUndefined()
  }
})

it('rejects an unknown decision before making a request', async () => {
  const fetchMock = vi.fn()
  vi.stubGlobal('fetch', fetchMock)
  const api = await loadApi()

  expect(() => api.decideOrchestratorAction(
    'workspace-1',
    'action-1',
    'execute',
    'No',
  )).toThrow('Unsupported orchestrator decision')
  expect(fetchMock).not.toHaveBeenCalled()
})
