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

  it('routes every account and project mutation through typed BFF endpoints', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      response(200, { status: 'ok', submitted: 1, resource_id: null }),
    )
    vi.stubGlobal('fetch', fetchMock)
    const api = await loadBffApi()

    await api.createDashboardAccount({ id: 'account-1', platform: 'tiktok' })
    await api.importDashboardAccounts([{ id: 'account-2', platform: 'facebook' }])
    await api.assignDashboardAccounts(['account-1'], 'project-1')
    await api.deleteDashboardAccount('account@example.com')
    await api.createDashboardProject({ name: 'Project', category: 'affiliate' })
    await api.renameDashboardProject('project-1', 'Renamed')
    await api.deleteDashboardProject('project-1')

    expect(fetchMock.mock.calls.map(call => [call[0], call[1].method])).toEqual([
      ['/api/v1/dashboard/data/accounts', 'POST'],
      ['/api/v1/dashboard/data/accounts/import', 'POST'],
      ['/api/v1/dashboard/data/accounts/assignment', 'PATCH'],
      ['/api/v1/dashboard/data/accounts/account%40example.com', 'DELETE'],
      ['/api/v1/dashboard/data/projects', 'POST'],
      ['/api/v1/dashboard/data/projects/project-1', 'PATCH'],
      ['/api/v1/dashboard/data/projects/project-1', 'DELETE'],
    ])
    for (const [, options] of fetchMock.mock.calls) {
      expect(options.credentials).toBe('include')
      expect(options.headers['Idempotency-Key']).toBeTruthy()
      expect(options.headers.apikey).toBeUndefined()
      expect(options.headers.Authorization).toBeUndefined()
    }
  })

  it('retries a mutation after refresh with the same idempotency key', async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(response(401, {
        error: { code: 'session_invalid', message: 'Session expired' },
      }))
      .mockResolvedValueOnce(response(200, {
        user: { email: 'owner@example.com' },
      }))
      .mockResolvedValueOnce(response(200, {
        status: 'ok',
        submitted: 1,
        resource_id: 'account-1',
      }))
    vi.stubGlobal('fetch', fetchMock)
    const api = await loadBffApi()

    await api.createDashboardAccount({ id: 'account-1', platform: 'tiktok' })

    expect(fetchMock.mock.calls.map(call => call[0])).toEqual([
      '/api/v1/dashboard/data/accounts',
      '/api/v1/auth/refresh',
      '/api/v1/dashboard/data/accounts',
    ])
    expect(
      fetchMock.mock.calls[0][1].headers['Idempotency-Key'],
    ).toBe(fetchMock.mock.calls[2][1].headers['Idempotency-Key'])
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

  it('maps every current dashboard read to the closed data BFF contract', async () => {
    const fetchMock = vi.fn().mockImplementation(async url => {
      if (url.includes('/counts/')) return response(200, { count: 7 })
      if (url.includes('/sums/')) return response(200, { total: 12.5 })
      return response(200, { rows: [{ id: 'row-1' }] })
    })
    vi.stubGlobal('fetch', fetchMock)
    const api = await loadBffApi()

    const counts = [
      ['accounts', ''],
      ['videos', ''],
      ['revenue_events', ''],
      ['kb_entries', '&is_current=eq.true'],
      ['strategy_briefs', ''],
      ['accounts', '&platform=eq.tiktok'],
      ['accounts', '&platform=eq.facebook'],
      ['accounts', '&platform=eq.instagram'],
      ['accounts', '&platform=eq.pinterest'],
      ['videos', '&parent_video_id=is.null'],
    ]
    for (const [table, filter] of counts) {
      const result = await api.countOf(table, filter)
      expect(result, `count mapping: ${table}|${filter}`).toBe(7)
    }

    const rows = [
      ['kb_entries', 'select=entry_key,title,category,vertical,tags,version,changed_by,created_at&is_current=eq.true&order=category.asc,entry_key.asc&limit=200'],
      ['videos', 'select=id,status,storage_url,duration_sec,created_at,content_plan_id,account_id&parent_video_id=is.null&order=created_at.desc&limit=60'],
      ['content_plans', 'select=id,title,vertical,format&order=created_at.desc&limit=200'],
      ['accounts', 'select=id,platform,project_id'],
      ['vertical_configs', 'select=id,name&order=name.asc'],
      ['vertical_configs', 'select=id,name,category,config_yaml&order=created_at.asc'],
      ['accounts', 'select=id,platform,status&project_id=eq.project-1&order=created_at.asc'],
      ['videos', 'select=id,status,storage_url,duration_sec,account_id,parent_video_id,expires_at,created_at&account_id=in.("account-1","account-2")&order=created_at.desc&limit=200'],
      ['kb_entries', 'select=entry_key,title,category,vertical&is_current=eq.true&vertical=eq.nutra&order=category.asc,entry_key.asc&limit=100'],
      ['kb_entries', 'select=entry_key,title,category,vertical&is_current=eq.true&order=created_at.desc&limit=30'],
      ['chat_messages', 'select=role,content,created_at&vertical_id=eq.project-1&order=created_at.asc&limit=30'],
      ['v_platform_engagement', 'select=*&order=total_impressions.desc'],
      ['v_post_metrics_latest', 'select=*&order=fetched_at.desc&limit=20'],
      ['revenue_events', 'select=net_amount&limit=10000'],
      ['accounts', 'select=id,platform,status,proxy,publer_profile_id,project_id,account_type,warming_day,warming_phase,created_at&order=created_at.desc&limit=50'],
    ]
    for (const [table, query] of rows) {
      await expect(api.fetchRows(table, query)).resolves.toEqual([
        { id: 'row-1' },
      ])
    }

    await expect(
      api.sumColumn('revenue_events', 'net_amount'),
    ).resolves.toBe(12.5)

    const urls = fetchMock.mock.calls.map(call => call[0])
    expect(urls).toHaveLength(26)
    expect(urls).toContain('/api/v1/dashboard/data/counts/accounts')
    expect(urls).toContain('/api/v1/dashboard/data/rows/projects')
    expect(urls).toContain(
      '/api/v1/dashboard/data/rows/accounts-by-project?project_id=project-1',
    )
    expect(urls).toContain(
      '/api/v1/dashboard/data/rows/videos-by-accounts?account_id=account-1&account_id=account-2',
    )
    expect(urls).toContain(
      '/api/v1/dashboard/data/rows/kb-by-vertical?vertical=nutra',
    )
    expect(urls).toContain(
      '/api/v1/dashboard/data/rows/chat-by-project?project_id=project-1',
    )
    expect(urls).toContain('/api/v1/dashboard/data/sums/revenue-net')
    expect(urls.every(url => url.startsWith('/api/v1/dashboard/data/'))).toBe(true)
    expect(fetchMock.mock.calls.every(call => call[1].credentials === 'include')).toBe(true)
  })

  it('does not fall back to direct Supabase for an unknown BFF read', async () => {
    const fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    const api = await loadBffApi()

    await expect(
      api.fetchRows('private_secrets', 'select=*'),
    ).resolves.toEqual([])
    await expect(
      api.countOf('private_secrets'),
    ).resolves.toBe(0)

    expect(fetchMock).not.toHaveBeenCalled()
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

  it('routes task state and durable job visibility through workspace APIs', async () => {
    const workspaceId = '11111111-1111-4111-8111-111111111111'
    const taskId = '22222222-2222-4222-8222-222222222222'
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(response(200, {
        items: [{ id: workspaceId, name: 'Travel Lab' }],
        next_cursor: null,
      }))
      .mockResolvedValueOnce(response(200, {
        items: [{ id: taskId, status: 'pending', version: 1 }],
        next_cursor: null,
      }))
      .mockResolvedValueOnce(response(200, {
        id: taskId,
        status: 'pending',
        version: 1,
      }))
      .mockResolvedValueOnce(response(200, {
        task_id: taskId,
        job_id: 'job-1',
        task_status: 'queued',
        job_status: 'queued',
        task_version: 2,
      }))
      .mockResolvedValueOnce(response(200, {
        id: taskId,
        status: 'rejected',
        version: 2,
      }))
      .mockResolvedValueOnce(response(200, {
        id: taskId,
        status: 'cancelled',
        version: 3,
      }))
      .mockResolvedValueOnce(response(200, {
        id: taskId,
        status: 'done',
        archived_at: '2026-07-26T09:00:00Z',
        version: 4,
      }))
      .mockResolvedValueOnce(response(200, {
        items: [{ id: 'job-1', task_id: taskId, status: 'queued' }],
        next_cursor: null,
      }))
    vi.stubGlobal('fetch', fetchMock)
    const api = await loadBffApi()

    await api.fetchWorkspaces()
    await api.fetchWorkspaceTasks(workspaceId)
    await api.createWorkspaceTask(workspaceId, {
      title: 'Create white-pilot content',
    })
    await api.approveWorkspaceTask(workspaceId, taskId, 1)
    await api.rejectWorkspaceTask(workspaceId, taskId, 1)
    await api.cancelWorkspaceTask(workspaceId, taskId, 2)
    await api.archiveWorkspaceTask(workspaceId, taskId, 3)
    await api.fetchWorkspaceJobs(workspaceId)

    expect(fetchMock.mock.calls.map(call => [
      call[0],
      call[1].method || 'GET',
    ])).toEqual([
      ['/api/v1/workspaces?limit=50', 'GET'],
      [`/api/v1/workspaces/${workspaceId}/tasks?limit=50`, 'GET'],
      [`/api/v1/workspaces/${workspaceId}/tasks`, 'POST'],
      [`/api/v1/workspaces/${workspaceId}/tasks/${taskId}/approve`, 'POST'],
      [`/api/v1/workspaces/${workspaceId}/tasks/${taskId}/reject`, 'POST'],
      [`/api/v1/workspaces/${workspaceId}/tasks/${taskId}/cancel`, 'POST'],
      [
        `/api/v1/workspaces/${workspaceId}/tasks/${taskId}?expected_version=3`,
        'DELETE',
      ],
      [`/api/v1/workspaces/${workspaceId}/jobs?limit=50`, 'GET'],
    ])
    const mutations = fetchMock.mock.calls.filter(
      call => call[1].method && call[1].method !== 'GET',
    )
    for (const [, options] of mutations) {
      expect(options.credentials).toBe('include')
      expect(options.headers['Idempotency-Key']).toBeTruthy()
      expect(options.headers.Authorization).toBeUndefined()
      expect(options.headers.apikey).toBeUndefined()
    }
  })
})
