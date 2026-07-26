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

it('uses only cookie-authenticated server routes for Dashboard V3', async () => {
  const fetchMock = vi.fn().mockResolvedValue(response(200, { items: [] }))
  vi.stubGlobal('fetch', fetchMock)
  const api = await loadApi()

  await api.fetchTodayV3('workspace-1')
  await api.fetchProjectsV3('workspace-1')
  await api.fetchProject360V3('workspace-1', 'project-1')
  await api.fetchAlertsV3('workspace-1', { status: 'open' })
  await api.fetchReportsV3('workspace-1', { projectId: 'project-1' })

  expect(api.DASHBOARD_V3).toBe(true)
  expect(fetchMock.mock.calls.map(call => call[0])).toEqual([
    '/api/v1/workspaces/workspace-1/today',
    '/api/v1/workspaces/workspace-1/projects?limit=100',
    '/api/v1/workspaces/workspace-1/projects/project-1/overview',
    '/api/v1/workspaces/workspace-1/alerts?limit=25&status=open',
    '/api/v1/workspaces/workspace-1/reports?limit=25&project_id=project-1',
  ])
  expect(fetchMock.mock.calls.every(call => call[1].credentials === 'include')).toBe(true)
})

it('sends every Dashboard V3 mutation through the authenticated BFF', async () => {
  const fetchMock = vi.fn().mockResolvedValue(response(200, { status: 'queued' }))
  vi.stubGlobal('fetch', fetchMock)
  const api = await loadApi()

  await api.acknowledgeAlertV3('workspace-1', 'alert-1', 3)
  await api.resolveAlertV3('workspace-1', 'alert-2', 4)
  await api.scheduleReportV3('workspace-1', {
    report_type: 'daily',
    period_start: '2026-07-25T00:00:00Z',
    period_end: '2026-07-26T00:00:00Z',
    timezone: 'UTC',
  })

  expect(fetchMock.mock.calls.map(call => [call[0], call[1].method])).toEqual([
    ['/api/v1/workspaces/workspace-1/alerts/alert-1/acknowledge', 'POST'],
    ['/api/v1/workspaces/workspace-1/alerts/alert-2/resolve', 'POST'],
    ['/api/v1/workspaces/workspace-1/reports', 'POST'],
  ])
  for (const [, options] of fetchMock.mock.calls) {
    expect(options.credentials).toBe('include')
    expect(options.headers.Authorization).toBeUndefined()
    expect(options.headers['Idempotency-Key'].length).toBeGreaterThanOrEqual(8)
  }
})
