import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

function response(status, data) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: vi.fn().mockResolvedValue(data),
  }
}

async function loadBffApi() {
  vi.resetModules()
  vi.stubEnv('VITE_DASHBOARD_BFF_ENABLED', 'true')
  vi.stubEnv('VITE_API_BASE', '/api/v1')
  return import('./index')
}

describe('dashboard BFF client', () => {
  beforeEach(() => {
    localStorage.clear()
  })

  afterEach(() => {
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
    vi.unstubAllEnvs()
  })

  it('does not read or attach the legacy Agents token in BFF mode', async () => {
    localStorage.setItem('agents_api_token', 'browser-secret')
    const api = await loadBffApi()

    expect(api.DASHBOARD_BFF_ENABLED).toBe(true)
    expect(api.AGENTS_SERVER).toBe('')
    expect(api.getAgentsToken()).toBe('')
    expect(api.agentsHeaders({ 'X-Test': '1' })).toEqual({ 'X-Test': '1' })
  })

  it('reads the session with credentials included', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      response(200, { user: { email: 'owner@example.com' } }),
    )
    vi.stubGlobal('fetch', fetchMock)
    const api = await loadBffApi()

    await expect(api.getDashboardSession()).resolves.toEqual({
      user: { email: 'owner@example.com' },
    })
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/auth/session')
    expect(fetchMock.mock.calls[0][1].credentials).toBe('include')
    expect(fetchMock.mock.calls[0][1].headers).toBeUndefined()
  })

  it('runs an agent through the allowlisted BFF contract', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      response(200, { result: { status: 'ok', job_id: 'job-1' } }),
    )
    vi.stubGlobal('fetch', fetchMock)
    const api = await loadBffApi()

    await expect(
      api.runAgentAPI('content_creator', { topic: 'organic' }),
    ).resolves.toEqual({ status: 'ok', job_id: 'job-1' })

    const [url, options] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/v1/dashboard/actions/agents-run')
    expect(options.credentials).toBe('include')
    expect(options.headers.Authorization).toBeUndefined()
    expect(options.headers['Idempotency-Key'].length).toBeGreaterThanOrEqual(8)
    expect(JSON.parse(options.body)).toEqual({
      payload: {
        agent: 'content_creator',
        params: { topic: 'organic' },
      },
    })
  })

  it('refreshes an expired session and retries with the same idempotency key', async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(response(401, {
        error: { code: 'session_invalid', message: 'Session expired' },
      }))
      .mockResolvedValueOnce(response(200, {
        user: { email: 'owner@example.com' },
      }))
      .mockResolvedValueOnce(response(200, {
        result: { status: 'ok' },
      }))
    vi.stubGlobal('fetch', fetchMock)
    const api = await loadBffApi()

    await expect(
      api.postAgents('/video/delete', { video_id: 'video-1', dry_run: true }),
    ).resolves.toEqual({ status: 'ok' })

    expect(fetchMock.mock.calls.map(call => call[0])).toEqual([
      '/api/v1/dashboard/actions/video-delete',
      '/api/v1/auth/refresh',
      '/api/v1/dashboard/actions/video-delete',
    ])
    expect(
      fetchMock.mock.calls[0][1].headers['Idempotency-Key'],
    ).toBe(fetchMock.mock.calls[2][1].headers['Idempotency-Key'])
  })

  it('uses cookie-authenticated health and allowlisted environment reads', async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(response(503, {
        status: 'degraded',
        dependencies: { supabase: 'error', redis: 'ok' },
      }))
      .mockResolvedValueOnce(response(200, {
        configured: { ANTHROPIC_API_KEY: true },
      }))
    vi.stubGlobal('fetch', fetchMock)
    const api = await loadBffApi()

    await expect(api.checkHealth()).resolves.toEqual({
      supabase: 'error',
      redis: 'ok',
    })
    await expect(api.getEnvironmentStatus()).resolves.toEqual({
      ANTHROPIC_API_KEY: true,
    })
    expect(fetchMock.mock.calls.map(call => call[0])).toEqual([
      '/api/v1/dashboard/health',
      '/api/v1/dashboard/environment',
    ])
  })

  it('uses the n8n BFF without reading or attaching a browser API key', async () => {
    localStorage.setItem('n8n_api_key', 'browser-n8n-secret')
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(response(200, {
        workflows: [{ id: 'wf-1', name: 'health-monitor', active: true }],
      }))
      .mockResolvedValueOnce(response(200, { status: 'ok' }))
    vi.stubGlobal('fetch', fetchMock)
    const api = await loadBffApi()

    expect(api.getN8nApiKey()).toBe('')
    await expect(api.fetchN8nWorkflows()).resolves.toEqual({
      error: null,
      workflows: [{ id: 'wf-1', name: 'health-monitor', active: true }],
    })
    await expect(api.toggleN8nWorkflow('wf-1', false)).resolves.toEqual({
      status: 'ok',
    })

    expect(fetchMock.mock.calls.map(call => call[0])).toEqual([
      '/api/v1/dashboard/n8n/workflows',
      '/api/v1/dashboard/n8n/workflows/wf-1/deactivate',
    ])
    expect(fetchMock.mock.calls[0][1].headers).toBeUndefined()
    expect(fetchMock.mock.calls[1][1].headers['X-N8N-API-KEY']).toBeUndefined()
    expect(fetchMock.mock.calls[1][1].headers['Idempotency-Key']).toBeTruthy()
  })

  it('rejects a legacy path that is not in the client allowlist', async () => {
    const fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    const api = await loadBffApi()

    await expect(
      api.postAgents('/system/emergency-pause', {}),
    ).rejects.toThrow('Unsupported dashboard action')
    expect(fetchMock).not.toHaveBeenCalled()
  })
})
