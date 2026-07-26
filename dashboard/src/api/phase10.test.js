import { afterEach, expect, it, vi } from 'vitest'

function response(status, data) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: vi.fn().mockResolvedValue(data),
  }
}

async function loadApi({ enabled = true } = {}) {
  vi.resetModules()
  vi.stubEnv('VITE_DASHBOARD_BFF_ENABLED', 'true')
  vi.stubEnv('VITE_DASHBOARD_V3', 'true')
  vi.stubEnv('VITE_EXPANSION_V10', String(enabled))
  vi.stubEnv('VITE_API_BASE', '/api/v1')
  return import('./index')
}

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  vi.unstubAllEnvs()
})

it('uses the cookie-authenticated Phase 10 overview route', async () => {
  const fetchMock = vi.fn().mockResolvedValue(response(200, {
    public_saas_launch_allowed: false,
  }))
  vi.stubGlobal('fetch', fetchMock)
  const api = await loadApi()

  const overview = await api.fetchExpansionV10('workspace-1')

  expect(api.EXPANSION_V10).toBe(true)
  expect(overview.public_saas_launch_allowed).toBe(false)
  expect(fetchMock).toHaveBeenCalledWith(
    '/api/v1/workspaces/workspace-1/expansion',
    expect.objectContaining({ credentials: 'include' }),
  )
})

it('sends every Phase 10 control mutation through the BFF', async () => {
  const fetchMock = vi.fn().mockResolvedValue(response(200, { status: 'active' }))
  vi.stubGlobal('fetch', fetchMock)
  const api = await loadApi()

  await api.manageStaffMemberV10('workspace-1', 'user-1', {
    role_key: 'viewer',
    status: 'active',
  })
  await api.configurePlatformV10('workspace-1', 'threads', {
    rollout_mode: 'shadow',
    allowed_risk_classes: ['white_general'],
    daily_publication_cap: 1,
  })
  await api.configureDomainGroupV10('workspace-1', 'white-main', {
    group_key: 'white-main',
    risk_class: 'white_general',
  })
  await api.configureRiskProfileV10('workspace-1', 'white-main', {
    profile_key: 'white-main',
    risk_class: 'white_general',
  })
  await api.assessSaasHardeningV10('workspace-1')

  expect(fetchMock.mock.calls.map(call => [call[0], call[1].method])).toEqual([
    ['/api/v1/workspaces/workspace-1/staff/user-1', 'PUT'],
    ['/api/v1/workspaces/workspace-1/platforms/threads', 'PUT'],
    ['/api/v1/workspaces/workspace-1/domain-groups/white-main', 'PUT'],
    ['/api/v1/workspaces/workspace-1/risk-profiles/white-main', 'PUT'],
    ['/api/v1/workspaces/workspace-1/saas-hardening-assessments', 'POST'],
  ])
  for (const [, options] of fetchMock.mock.calls) {
    expect(options.credentials).toBe('include')
    expect(options.headers.Authorization).toBeUndefined()
    expect(options.headers['Idempotency-Key'].length).toBeGreaterThanOrEqual(8)
  }
})

it('does not expose Phase 10 calls when the rollout flag is disabled', async () => {
  const fetchMock = vi.fn()
  vi.stubGlobal('fetch', fetchMock)
  const api = await loadApi({ enabled: false })

  await expect(api.fetchExpansionV10('workspace-1')).rejects.toThrow(
    'Expansion V10 server API is unavailable',
  )
  await expect(
    api.manageStaffMemberV10('workspace-1', 'user-1', {
      role_key: 'viewer',
      status: 'active',
    }),
  ).rejects.toThrow('Expansion V10 server API is unavailable')
  expect(fetchMock).not.toHaveBeenCalled()
})
