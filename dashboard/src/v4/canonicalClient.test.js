import { describe, expect, it, vi } from 'vitest'
import { CanonicalClientError, createCanonicalClient } from './canonicalClient'
import { DataState } from './contracts'

function response(status, body, headers = {}) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: { get: name => headers[name] ?? null },
    text: async () => (body === undefined ? '' : JSON.stringify(body)),
  }
}

const CONTEXT = {
  workspaceId: 'workspace-1',
  projectId: 'project-1',
  command: 'action.propose',
  idempotencyKey: 'idem-key-1234',
  traceId: 'trace-1',
}

describe('canonical client transport', () => {
  it('sends only the session cookie and never an authorization header', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { ok: true }))
    await createCanonicalClient({ fetchImpl }).session()
    const [url, init] = fetchImpl.mock.calls[0]
    expect(url).toBe('/api/v1/auth/session')
    expect(init.credentials).toBe('same-origin')
    expect(Object.keys(init.headers)).not.toContain('Authorization')
    expect(JSON.stringify(init.headers)).not.toMatch(/bearer|apikey|token/i)
  })

  it('builds mutation routes from the closed map and escapes the workspace id', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { state: 'proposed', trace_id: 't', idempotent: false }))
    await createCanonicalClient({ fetchImpl }).mutate({ ...CONTEXT, workspaceId: 'a/../b' })
    expect(fetchImpl.mock.calls[0][0]).toBe('/api/v1/workspaces/a%2F..%2Fb/control-surfaces/mutations')
  })

  it('reports an outage as unavailable rather than an empty result', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(503, { error_code: 'dependency_down' }))
    const result = await createCanonicalClient({ fetchImpl }).health()
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('dependency_down')
  })

  it('reports an unreachable network as unavailable, not as an error to retry blindly', async () => {
    const fetchImpl = vi.fn().mockRejectedValue(new Error('offline'))
    const result = await createCanonicalClient({ fetchImpl }).health()
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('network_unreachable')
  })

  it('rejects a body that is not a JSON object instead of rendering it', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, ['not', 'an', 'object']))
    const result = await createCanonicalClient({ fetchImpl }).session()
    expect(result.state).toBe(DataState.ERROR)
    expect(result.reason).toBe('malformed_response')
  })

  it('propagates an abort instead of hiding it as an outage', async () => {
    const abort = new Error('aborted')
    abort.name = 'AbortError'
    const fetchImpl = vi.fn().mockRejectedValue(abort)
    await expect(createCanonicalClient({ fetchImpl }).health()).rejects.toThrow('aborted')
  })
})

describe('canonical client mutations', () => {
  it('requires the full server context', async () => {
    const client = createCanonicalClient({ fetchImpl: vi.fn() })
    await expect(client.mutate({ ...CONTEXT, projectId: '' })).rejects.toBeInstanceOf(CanonicalClientError)
  })

  it('rejects an idempotency key outside the server bounds', async () => {
    const client = createCanonicalClient({ fetchImpl: vi.fn() })
    await expect(client.mutate({ ...CONTEXT, idempotencyKey: 'short' })).rejects.toMatchObject({
      code: 'invalid_idempotency_key',
    })
  })

  it('rejects a lifecycle the canonical core never defines', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { state: 'totally-made-up', trace_id: 't' }))
    const result = await createCanonicalClient({ fetchImpl }).mutate(CONTEXT)
    expect(result.state).toBe(DataState.ERROR)
    expect(result.reason).toBe('unknown_lifecycle')
  })

  it('surfaces a server-declared unavailable lifecycle honestly', async () => {
    const fetchImpl = vi
      .fn()
      .mockResolvedValue(response(200, { state: 'unavailable', error_code: 'control_surface_resolver_unavailable' }))
    const result = await createCanonicalClient({ fetchImpl }).mutate(CONTEXT)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('control_surface_resolver_unavailable')
  })

  it('passes a valid lifecycle through with its trace id', async () => {
    const fetchImpl = vi
      .fn()
      .mockResolvedValue(response(200, { state: 'proposed', trace_id: 't', idempotent: false }, { 'X-Trace-Id': 'tr-9' }))
    const result = await createCanonicalClient({ fetchImpl }).mutate(CONTEXT)
    expect(result.state).toBe(DataState.READY)
    expect(result.data.state).toBe('proposed')
    expect(result.traceId).toBe('tr-9')
  })
})

describe('projection read', () => {
  const PROJECTION = { workspaceId: 'workspace-1', projectId: 'project-1' }

  it('builds the route from the closed map and escapes both identifiers', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { authorized: true, awaiting_decision: [] }))
    await createCanonicalClient({ fetchImpl }).projection({ workspaceId: 'a/../b', projectId: 'p 1&x=2' })
    expect(fetchImpl.mock.calls[0][0]).toBe(
      '/api/v1/workspaces/a%2F..%2Fb/control-surfaces/projection?project_id=p%201%26x%3D2',
    )
  })

  it('refuses to build a request without a full context', async () => {
    const client = createCanonicalClient({ fetchImpl: vi.fn() })
    await expect(client.projection({ workspaceId: 'w' })).rejects.toBeInstanceOf(CanonicalClientError)
    await expect(client.projection({ projectId: 'p' })).rejects.toBeInstanceOf(CanonicalClientError)
  })

  it('reports a refused projection as unavailable, not as an empty queue', async () => {
    // an empty list and a forbidden read look identical to a screen that only
    // counts rows, and they mean opposite things
    const fetchImpl = vi
      .fn()
      .mockResolvedValue(response(200, { authorized: false, error_code: 'not_authorized', awaiting_decision: [] }))
    const result = await createCanonicalClient({ fetchImpl }).projection(PROJECTION)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('not_authorized')
  })

  it('does not mistake a missing authorized flag for permission', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { awaiting_decision: [] }))
    const result = await createCanonicalClient({ fetchImpl }).projection(PROJECTION)
    expect(result.state).toBe(DataState.UNAVAILABLE)
  })

  it('passes an authorized projection through with its data intact', async () => {
    const body = {
      authorized: true,
      paused: false,
      state_is_durable: false,
      awaiting_decision: [{ action_id: 'a1', action_type: 'publication.publish', state: 'proposed', risk: 'high' }],
      settled: [],
    }
    const fetchImpl = vi.fn().mockResolvedValue(response(200, body))
    const result = await createCanonicalClient({ fetchImpl }).projection(PROJECTION)
    expect(result.state).toBe(DataState.READY)
    expect(result.data.awaiting_decision).toHaveLength(1)
  })
})

describe('integration maturity read', () => {
  it('reports an unassessed deployment as empty, not as healthy', async () => {
    // an empty list from a registry nobody filled in renders exactly like a
    // clean bill of health unless the two are kept apart
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { declared: false, items: [] }))
    const result = await createCanonicalClient({ fetchImpl }).integrations()
    expect(result.state).toBe(DataState.EMPTY)
    expect(result.reason).toBe('nothing_declared')
  })

  it('passes declared integrations through', async () => {
    const body = {
      declared: true,
      items: [{ integration: 'video-generation', maturity: 'experimental', may_take_production_traffic: false }],
    }
    const fetchImpl = vi.fn().mockResolvedValue(response(200, body))
    const result = await createCanonicalClient({ fetchImpl }).integrations()
    expect(result.state).toBe(DataState.READY)
    expect(result.data.items).toHaveLength(1)
  })

  it('does not treat a missing declared flag as an assessment', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { items: [] }))
    const result = await createCanonicalClient({ fetchImpl }).integrations()
    expect(result.state).toBe(DataState.EMPTY)
  })
})

describe('capability maturity read', () => {
  it('reports an unassessed deployment as empty, not as healthy', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { declared: false, capabilities: {} }))
    const result = await createCanonicalClient({ fetchImpl }).capabilities()
    expect(result.state).toBe(DataState.EMPTY)
    expect(result.reason).toBe('nothing_declared')
  })

  it('passes declared capabilities through', async () => {
    const body = {
      declared: true,
      capabilities: { language: { capability: 'language', available: true, blocking: [], requires_external: false } },
    }
    const fetchImpl = vi.fn().mockResolvedValue(response(200, body))
    const result = await createCanonicalClient({ fetchImpl }).capabilities()
    expect(result.state).toBe(DataState.READY)
    expect(result.data.capabilities.language.available).toBe(true)
  })

  it('does not treat a missing declared flag as an assessment', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { capabilities: {} }))
    const result = await createCanonicalClient({ fetchImpl }).capabilities()
    expect(result.state).toBe(DataState.EMPTY)
  })
})

describe('thread read', () => {
  it('escapes the workspace and kind, and omits project_id when absent', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { authorized: true, messages: [] }))
    await createCanonicalClient({ fetchImpl }).thread({ workspaceId: 'a/../b', kind: 'strategy_lab' })
    expect(fetchImpl.mock.calls[0][0]).toBe('/api/v1/workspaces/a%2F..%2Fb/control-surfaces/thread?kind=strategy_lab')
  })

  it('includes project_id for a project thread', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { authorized: true, messages: [] }))
    await createCanonicalClient({ fetchImpl }).thread({ workspaceId: 'w', kind: 'project_thread', projectId: 'p&x' })
    expect(fetchImpl.mock.calls[0][0]).toBe('/api/v1/workspaces/w/control-surfaces/thread?kind=project_thread&project_id=p%26x')
  })

  it('reports a refused thread as unavailable, not as an empty one', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { authorized: false, error_code: 'not_authorized', messages: [] }))
    const result = await createCanonicalClient({ fetchImpl }).thread({ workspaceId: 'w', kind: 'strategy_lab' })
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('not_authorized')
  })

  it('requires a workspace and a kind', async () => {
    const client = createCanonicalClient({ fetchImpl: vi.fn() })
    await expect(client.thread({ workspaceId: 'w' })).rejects.toBeInstanceOf(CanonicalClientError)
  })
})

describe('posting a thread message', () => {
  const BASE = { workspaceId: 'workspace-1', kind: 'strategy_lab', text: 'hello', idempotencyKey: 'msg-request-1', traceId: 'trace-1' }

  it('sends the server-owned request shape, never a sequence or author', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { authorized: true, messages: [{ sequence: 1, author: 'user', text: 'hello', occurred_at: '2026-08-07T12:00:00Z' }] }))
    await createCanonicalClient({ fetchImpl }).postThreadMessage(BASE)
    const body = JSON.parse(fetchImpl.mock.calls[0][1].body)
    expect(body).toEqual({
      workspace_id: 'workspace-1',
      kind: 'strategy_lab',
      project_id: null,
      text: 'hello',
      idempotency_key: 'msg-request-1',
      trace_id: 'trace-1',
    })
  })

  it('rejects an idempotency key that is out of bounds without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    await expect(client.postThreadMessage({ ...BASE, idempotencyKey: 'short' })).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('reports a refused post as unavailable, not as an empty log', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { authorized: false, error_code: 'invalid_message', messages: [] }))
    const result = await createCanonicalClient({ fetchImpl }).postThreadMessage(BASE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('invalid_message')
  })

  it('requires full server context', async () => {
    const client = createCanonicalClient({ fetchImpl: vi.fn() })
    await expect(client.postThreadMessage({ workspaceId: 'w' })).rejects.toBeInstanceOf(CanonicalClientError)
  })
})

describe('reports read', () => {
  const SCOPE = { workspaceId: 'workspace-1', projectId: 'project-1' }

  it('escapes both identifiers in the route', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { authorized: true, items: [] }))
    await createCanonicalClient({ fetchImpl }).reports({ workspaceId: 'a/../b', projectId: 'p&x' })
    expect(fetchImpl.mock.calls[0][0]).toBe(
      '/api/v1/workspaces/a%2F..%2Fb/control-surfaces/reports?project_id=p%26x',
    )
  })

  it('reports a refused read as unavailable, not as "no reports produced"', async () => {
    const fetchImpl = vi
      .fn()
      .mockResolvedValue(response(200, { authorized: false, error_code: 'not_authorized', items: [] }))
    const result = await createCanonicalClient({ fetchImpl }).reports(SCOPE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('not_authorized')
  })

  it('requires a full scope', async () => {
    const client = createCanonicalClient({ fetchImpl: vi.fn() })
    await expect(client.reports({ workspaceId: 'w' })).rejects.toBeInstanceOf(CanonicalClientError)
  })
})

describe('fleet read', () => {
  const SCOPE = { workspaceId: 'workspace-1', projectId: 'project-1' }

  it('escapes both identifiers in the route', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { authorized: true, accounts: [] }))
    await createCanonicalClient({ fetchImpl }).fleet({ workspaceId: 'a/../b', projectId: 'p&x' })
    expect(fetchImpl.mock.calls[0][0]).toBe(
      '/api/v1/workspaces/a%2F..%2Fb/control-surfaces/fleet?project_id=p%26x',
    )
  })

  it('reports a refused fleet as unavailable, not as an empty fleet', async () => {
    const fetchImpl = vi
      .fn()
      .mockResolvedValue(response(200, { authorized: false, error_code: 'not_authorized', accounts: [] }))
    const result = await createCanonicalClient({ fetchImpl }).fleet(SCOPE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('not_authorized')
  })

  it('requires a full scope', async () => {
    const client = createCanonicalClient({ fetchImpl: vi.fn() })
    await expect(client.fleet({ workspaceId: 'w' })).rejects.toBeInstanceOf(CanonicalClientError)
  })
})

describe('pipeline read', () => {
  const SCOPE = { workspaceId: 'workspace-1', projectId: 'project-1' }

  it('escapes both identifiers in the route', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { authorized: true, items: [] }))
    await createCanonicalClient({ fetchImpl }).pipeline({ workspaceId: 'a/../b', projectId: 'p&x' })
    expect(fetchImpl.mock.calls[0][0]).toBe(
      '/api/v1/workspaces/a%2F..%2Fb/control-surfaces/pipeline?project_id=p%26x',
    )
  })

  it('reports a refused pipeline as unavailable, not as an empty one', async () => {
    const fetchImpl = vi
      .fn()
      .mockResolvedValue(response(200, { authorized: false, error_code: 'not_authorized', items: [] }))
    const result = await createCanonicalClient({ fetchImpl }).pipeline(SCOPE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('not_authorized')
  })

  it('requires a full scope', async () => {
    const client = createCanonicalClient({ fetchImpl: vi.fn() })
    await expect(client.pipeline({ workspaceId: 'w' })).rejects.toBeInstanceOf(CanonicalClientError)
  })
})

describe('calendar read', () => {
  const SCOPE = { workspaceId: 'workspace-1', projectId: 'project-1' }

  it('escapes both identifiers in the route', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { authorized: true, slots: [] }))
    await createCanonicalClient({ fetchImpl }).calendar({ workspaceId: 'a/../b', projectId: 'p&x' })
    expect(fetchImpl.mock.calls[0][0]).toBe(
      '/api/v1/workspaces/a%2F..%2Fb/control-surfaces/calendar?project_id=p%26x',
    )
  })

  it('reports a refused calendar as unavailable, not as an empty one', async () => {
    const fetchImpl = vi
      .fn()
      .mockResolvedValue(response(200, { authorized: false, error_code: 'not_authorized', slots: [] }))
    const result = await createCanonicalClient({ fetchImpl }).calendar(SCOPE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('not_authorized')
  })

  it('returns the server-joined slots as given, without re-deriving anything', async () => {
    const slot = { slot_id: 's1', account_id: 'a1', scheduled_at: '2026-08-07T12:00:00Z', platform: 'tiktok', artifact_id: 'art-1', state: 'scheduled' }
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { authorized: true, slots: [slot] }))
    const result = await createCanonicalClient({ fetchImpl }).calendar(SCOPE)
    expect(result.state).toBe(DataState.READY)
    expect(result.data.slots).toEqual([slot])
  })

  it('requires a full scope', async () => {
    const client = createCanonicalClient({ fetchImpl: vi.fn() })
    await expect(client.calendar({ workspaceId: 'w' })).rejects.toBeInstanceOf(CanonicalClientError)
  })
})

describe('knowledge search', () => {
  const SCOPE = { workspaceId: 'workspace-1', projectId: 'project-1' }

  it('escapes both identifiers and the query in the route', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { items: [], sources_included: true }))
    await createCanonicalClient({ fetchImpl }).knowledgeSearch({ ...SCOPE, query: 'a b&c' })
    expect(fetchImpl.mock.calls[0][0]).toBe(
      '/api/v1/workspaces/workspace-1/projects/project-1/knowledge/search?query=a%20b%26c',
    )
  })

  it('trims the query before sending it', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { items: [] }))
    await createCanonicalClient({ fetchImpl }).knowledgeSearch({ ...SCOPE, query: '  term  ' })
    expect(fetchImpl.mock.calls[0][0]).toContain('query=term')
  })

  it('rejects a query shorter than two characters without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    await expect(client.knowledgeSearch({ ...SCOPE, query: 'a' })).rejects.toBeInstanceOf(CanonicalClientError)
    await expect(client.knowledgeSearch({ ...SCOPE, query: '  ' })).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('reports a denied search as unavailable via the generic error path', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(403, { error_code: 'workspace_role_denied' }))
    const result = await createCanonicalClient({ fetchImpl }).knowledgeSearch({ ...SCOPE, query: 'term' })
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('workspace_role_denied')
  })

  it('requires a full scope', async () => {
    const client = createCanonicalClient({ fetchImpl: vi.fn() })
    await expect(client.knowledgeSearch({ workspaceId: 'w', query: 'term' })).rejects.toBeInstanceOf(CanonicalClientError)
  })
})

describe('knowledge context (PR #162 reconciliation -- the only route with language/GEO filters)', () => {
  const SCOPE = { workspaceId: 'workspace-1', projectId: 'project-1' }

  it('escapes both identifiers and the query, and sends the requested limit', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { status: 'ready', items: [] }))
    await createCanonicalClient({ fetchImpl }).knowledgeContext({ ...SCOPE, query: 'a b&c', limit: 5 })
    expect(fetchImpl.mock.calls[0][0]).toBe(
      '/api/v1/workspaces/workspace-1/projects/project-1/knowledge/context?query=a%20b%26c&limit=5',
    )
  })

  it('omits language/geo from the route when neither is supplied, and includes both, escaped, when they are', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { status: 'ready', items: [] }))
    const client = createCanonicalClient({ fetchImpl })

    await client.knowledgeContext({ ...SCOPE, query: 'term' })
    expect(fetchImpl.mock.calls[0][0]).not.toContain('language=')
    expect(fetchImpl.mock.calls[0][0]).not.toContain('geo=')

    await client.knowledgeContext({ ...SCOPE, query: 'term', language: 'en-US', geo: 'US' })
    expect(fetchImpl.mock.calls[1][0]).toContain('language=en-US')
    expect(fetchImpl.mock.calls[1][0]).toContain('geo=US')
  })

  it('trims the query before sending it', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { status: 'ready', items: [] }))
    await createCanonicalClient({ fetchImpl }).knowledgeContext({ ...SCOPE, query: '  term  ' })
    expect(fetchImpl.mock.calls[0][0]).toContain('query=term')
  })

  it('rejects a query shorter than two characters without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    await expect(client.knowledgeContext({ ...SCOPE, query: 'a' })).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('requires a full scope', async () => {
    const client = createCanonicalClient({ fetchImpl: vi.fn() })
    await expect(client.knowledgeContext({ workspaceId: 'w', query: 'term' })).rejects.toBeInstanceOf(CanonicalClientError)
  })

  it("honours the response's own domain status (ready/empty/partial/unavailable), never collapsing it to a bare ready", async () => {
    const cases = [
      ['ready', DataState.READY],
      ['empty', DataState.EMPTY],
      ['partial', DataState.PARTIAL],
      ['unavailable', DataState.UNAVAILABLE],
    ]
    for (const [status, expected] of cases) {
      const fetchImpl = vi.fn().mockResolvedValue(response(200, { status, items: [] }))
      const result = await createCanonicalClient({ fetchImpl }).knowledgeContext({ ...SCOPE, query: 'term' })
      expect(result.state).toBe(expected)
    }
  })

  it('carries the uncertainty list through to the envelope', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(
      response(200, { status: 'partial', items: [], uncertainty: ['no_cross_market_fallback_applied'] }),
    )
    const result = await createCanonicalClient({ fetchImpl }).knowledgeContext({ ...SCOPE, query: 'term' })
    expect(result.uncertainty).toEqual(['no_cross_market_fallback_applied'])
  })

  it('reports a denied read (403, workspace role) as unavailable via the generic error path', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(403, { error: { code: 'workspace_role_denied' } }))
    const result = await createCanonicalClient({ fetchImpl }).knowledgeContext({ ...SCOPE, query: 'term' })
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('workspace_role_denied')
  })
})

describe('workspace read (role source for the owner-gated lesson promotion form)', () => {
  it('escapes the workspace id in the route', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { id: 'w-1', slug: 'w', name: 'W', status: 'active', role: 'owner' }))
    await createCanonicalClient({ fetchImpl }).workspace({ workspaceId: 'a/../b' })
    expect(fetchImpl.mock.calls[0][0]).toBe('/api/v1/workspaces/a%2F..%2Fb')
  })

  it('passes the real role straight through, never defaulting it', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { id: 'w-1', slug: 'w', name: 'W', status: 'active', role: 'viewer' }))
    const result = await createCanonicalClient({ fetchImpl }).workspace({ workspaceId: 'w-1' })
    expect(result.state).toBe(DataState.READY)
    expect(result.data.role).toBe('viewer')
  })

  it('reports a denied read (403, non-member) as unavailable', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(403, { error: { code: 'workspace_membership_denied' } }))
    const result = await createCanonicalClient({ fetchImpl }).workspace({ workspaceId: 'w-1' })
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('workspace_membership_denied')
  })

  it('requires a workspace id', async () => {
    const client = createCanonicalClient({ fetchImpl: vi.fn() })
    await expect(client.workspace({})).rejects.toBeInstanceOf(CanonicalClientError)
  })
})

describe('account fleet list (canonical read model, PR #166)', () => {
  const SCOPE = { workspaceId: 'workspace-1', projectId: 'project-1' }
  const ITEM = {
    account_id: 'account-1',
    workspace_id: 'workspace-1',
    project_id: 'project-1',
    display_name: 'Private account',
    platform: 'test-platform',
    status: 'active',
    risk_class: 'white',
    health: 'healthy',
    safety: 'normal',
    health_score: 98,
    publishable: true,
    health_reasons: [],
    version: 3,
    created_at: '2026-08-01T00:00:00Z',
    updated_at: '2026-08-01T01:00:00Z',
    freshness: 'fresh',
    provenance: 'mixed',
    availability: 'ready',
    edition_binding: { status: 'unavailable', edition_ids: [], reason: 'account_edition_identifier_not_persisted' },
    audit: { actor_id: 'health-worker', occurred_at: '2026-08-12T08:00:00Z', source: 'account_health_events' },
  }

  it('escapes both identifiers and sends the requested limit', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { status: 'ready', items: [] }))
    await createCanonicalClient({ fetchImpl }).accountFleetList({ workspaceId: 'a/../b', projectId: 'p&x', limit: 50 })
    expect(fetchImpl.mock.calls[0][0]).toBe('/api/v1/workspaces/a%2F..%2Fb/projects/p%26x/accounts?limit=50')
  })

  it('requires a full scope', async () => {
    const client = createCanonicalClient({ fetchImpl: vi.fn() })
    await expect(client.accountFleetList({ workspaceId: 'w' })).rejects.toBeInstanceOf(CanonicalClientError)
  })

  it('rejects a limit outside the server-declared 1-1000 bound without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    await expect(client.accountFleetList({ ...SCOPE, limit: 0 })).rejects.toBeInstanceOf(CanonicalClientError)
    await expect(client.accountFleetList({ ...SCOPE, limit: 1001 })).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it("honours the response's own domain status (ready/empty/partial), returning the real typed items and summary", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(
      response(200, { status: 'ready', items: [ITEM], summary: { total: 1, ready: 1, partial: 0, unavailable: 0 } }),
    )
    const result = await createCanonicalClient({ fetchImpl }).accountFleetList(SCOPE)
    expect(result.state).toBe(DataState.READY)
    expect(result.data.items).toEqual([ITEM])
    expect(result.data.summary).toEqual({ total: 1, ready: 1, partial: 0, unavailable: 0 })
  })

  it('reports the empty project honestly as empty, distinct from partial or unavailable', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { status: 'empty', items: [], summary: { total: 0, ready: 0, partial: 0, unavailable: 0 } }))
    const result = await createCanonicalClient({ fetchImpl }).accountFleetList(SCOPE)
    expect(result.state).toBe(DataState.EMPTY)
  })

  it('reports a partial answer (e.g. the health-events source failed) as partial, not a false ready', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(
      response(200, { status: 'partial', items: [{ ...ITEM, availability: 'partial' }], summary: { total: 1, ready: 0, partial: 1, unavailable: 0 } }),
    )
    const result = await createCanonicalClient({ fetchImpl }).accountFleetList(SCOPE)
    expect(result.state).toBe(DataState.PARTIAL)
    expect(result.data.items[0].availability).toBe('partial')
  })

  it('reports a structured registry-down 200 body (status: "unavailable") as unavailable, with its own reason -- never as an empty fleet', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(
      response(200, { status: 'unavailable', items: [], summary: { total: 0, ready: 0, partial: 0, unavailable: 0 }, unavailable_reason: 'dashboard_data_not_configured' }),
    )
    const result = await createCanonicalClient({ fetchImpl }).accountFleetList(SCOPE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('dashboard_data_not_configured')
  })

  it('remaps a 404 project-scope guard failure to unavailable, never to an empty fleet', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(404, { error: { code: 'project_scope_not_found' } }))
    const result = await createCanonicalClient({ fetchImpl }).accountFleetList(SCOPE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('project_scope_not_found')
  })

  it('reports a denied read (403, workspace role) as unavailable', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(403, { error: { code: 'workspace_role_denied' } }))
    const result = await createCanonicalClient({ fetchImpl }).accountFleetList(SCOPE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('workspace_role_denied')
  })

  it('reports a 401 (no session) as unavailable', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(401, { error: { code: 'session_required' } }))
    const result = await createCanonicalClient({ fetchImpl }).accountFleetList(SCOPE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
  })
})

describe('account fleet detail (canonical read model, PR #166)', () => {
  const SCOPE = { workspaceId: 'workspace-1', projectId: 'project-1', accountId: 'account-1' }
  const ITEM = {
    account_id: 'account-1',
    workspace_id: 'workspace-1',
    project_id: 'project-1',
    display_name: 'Private account',
    platform: 'test-platform',
    status: 'active',
    risk_class: 'white',
    health: 'healthy',
    safety: 'normal',
    health_score: 98,
    publishable: true,
    health_reasons: [],
    version: 3,
    created_at: '2026-08-01T00:00:00Z',
    updated_at: '2026-08-01T01:00:00Z',
    freshness: 'fresh',
    provenance: 'mixed',
    availability: 'ready',
    edition_binding: { status: 'unavailable', edition_ids: [], reason: 'account_edition_identifier_not_persisted' },
    audit: { actor_id: 'health-worker', occurred_at: '2026-08-12T08:00:00Z', source: 'account_health_events' },
  }

  it('escapes all three identifiers in the route', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { status: 'ready', item: ITEM }))
    await createCanonicalClient({ fetchImpl }).accountFleetDetail({
      workspaceId: 'a/../b', projectId: 'p&x', accountId: 'c/d',
    })
    expect(fetchImpl.mock.calls[0][0]).toBe('/api/v1/workspaces/a%2F..%2Fb/projects/p%26x/accounts/c%2Fd')
  })

  it('requires workspace, project and account scope', async () => {
    const client = createCanonicalClient({ fetchImpl: vi.fn() })
    await expect(client.accountFleetDetail({ workspaceId: 'w', projectId: 'p' })).rejects.toBeInstanceOf(CanonicalClientError)
  })

  it('returns the real typed item on success', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { status: 'ready', item: ITEM }))
    const result = await createCanonicalClient({ fetchImpl }).accountFleetDetail(SCOPE)
    expect(result.state).toBe(DataState.READY)
    expect(result.data.item).toEqual(ITEM)
  })

  it('reports a partial detail (no health event yet) as partial', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { status: 'partial', item: { ...ITEM, availability: 'partial' } }))
    const result = await createCanonicalClient({ fetchImpl }).accountFleetDetail(SCOPE)
    expect(result.state).toBe(DataState.PARTIAL)
  })

  it('remaps the project-scope guard 404 to unavailable', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(404, { error: { code: 'project_scope_not_found' } }))
    const result = await createCanonicalClient({ fetchImpl }).accountFleetDetail(SCOPE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('project_scope_not_found')
  })

  it('remaps a cross-workspace access-scope 404 (workspace_not_found -- the merged core\'s own isolation test) to unavailable too, not just the project-scope one', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(404, { error: { code: 'workspace_not_found' } }))
    const result = await createCanonicalClient({ fetchImpl }).accountFleetDetail(SCOPE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('workspace_not_found')
  })

  it('keeps a genuinely missing / cross-project account as an honest empty with its own distinct reason, never unavailable and never leaking data', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(404, { error: { code: 'account_not_found' } }))
    const result = await createCanonicalClient({ fetchImpl }).accountFleetDetail(SCOPE)
    expect(result.state).toBe(DataState.EMPTY)
    expect(result.reason).toBe('account_not_found')
    expect(result.data).toBeNull()
  })

  it('reports a structured registry-down body as unavailable', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { status: 'unavailable', unavailable_reason: 'dashboard_data_not_configured' }))
    const result = await createCanonicalClient({ fetchImpl }).accountFleetDetail(SCOPE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('dashboard_data_not_configured')
  })

  it('reports a denied read (403) as unavailable', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(403, { error: { code: 'workspace_role_denied' } }))
    const result = await createCanonicalClient({ fetchImpl }).accountFleetDetail(SCOPE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
  })
})

describe('account edition binding read (canonical identity, PR #172)', () => {
  const SCOPE = { workspaceId: 'workspace-1', projectId: 'project-1', accountId: 'account-1' }
  const ITEM = {
    binding_id: 'binding-1',
    workspace_id: 'workspace-1',
    project_id: 'project-1',
    account_id: 'account-1',
    account_edition_id: 'edition-1',
    state: 'active',
    version: 2,
    created_at: '2026-08-12T00:00:00Z',
    updated_at: '2026-08-12T00:00:00Z',
    provenance: 'account_edition_bindings',
  }

  it('escapes all three identifiers in the route', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { status: 'empty', item: null }))
    await createCanonicalClient({ fetchImpl }).accountEditionBinding({ workspaceId: 'a/../b', projectId: 'p&x', accountId: 'c/d' })
    expect(fetchImpl.mock.calls[0][0]).toBe('/api/v1/workspaces/a%2F..%2Fb/projects/p%26x/accounts/c%2Fd/account-edition-binding')
  })

  it('requires workspace, project and account scope', async () => {
    const client = createCanonicalClient({ fetchImpl: vi.fn() })
    await expect(client.accountEditionBinding({ workspaceId: 'w', projectId: 'p' })).rejects.toBeInstanceOf(CanonicalClientError)
  })

  it('returns the real typed item when a binding is available', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { status: 'available', item: ITEM }))
    const result = await createCanonicalClient({ fetchImpl }).accountEditionBinding(SCOPE)
    expect(result.state).toBe(DataState.READY)
    expect(result.data.item).toEqual(ITEM)
  })

  it('reports a genuinely unbound account as empty (200), never a 404 or a fabricated item', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { status: 'empty', item: null }))
    const result = await createCanonicalClient({ fetchImpl }).accountEditionBinding(SCOPE)
    expect(result.state).toBe(DataState.EMPTY)
    expect(result.data.item).toBeNull()
  })

  it('reports a registry-down body as unavailable with the real reason', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { status: 'unavailable', item: null, reason: 'dashboard_data_not_configured' }))
    const result = await createCanonicalClient({ fetchImpl }).accountEditionBinding(SCOPE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('dashboard_data_not_configured')
  })

  it('remaps every scope-guard 404 to unavailable, never an empty binding', async () => {
    for (const code of ['project_scope_not_found', 'workspace_not_found']) {
      const fetchImpl = vi.fn().mockResolvedValue(response(404, { error: { code } }))
      const result = await createCanonicalClient({ fetchImpl }).accountEditionBinding(SCOPE)
      expect(result.state).toBe(DataState.UNAVAILABLE)
      expect(result.reason).toBe(code)
    }
  })

  it('reports a denied read (401/403) as unavailable', async () => {
    for (const status of [401, 403]) {
      const fetchImpl = vi.fn().mockResolvedValue(response(status, { error: { code: 'workspace_role_denied' } }))
      const result = await createCanonicalClient({ fetchImpl }).accountEditionBinding(SCOPE)
      expect(result.state).toBe(DataState.UNAVAILABLE)
    }
  })
})

describe('bind account edition (owner-only, migration 36)', () => {
  const BASE = {
    workspaceId: 'workspace-1',
    projectId: 'project-1',
    accountId: 'account-1',
    accountEditionId: 'edition-1',
    idempotencyKey: 'bind-key-1234',
  }
  const ITEM = {
    binding_id: 'binding-1',
    workspace_id: 'workspace-1',
    project_id: 'project-1',
    account_id: 'account-1',
    account_edition_id: 'edition-1',
    state: 'active',
    version: 1,
    created_at: '2026-08-12T00:00:00Z',
    updated_at: '2026-08-12T00:00:00Z',
    provenance: 'account_edition_bindings',
  }

  it('builds the exact route, POSTs with the Idempotency-Key header and the typed snake_case body', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { status: 'available', item: ITEM }))
    await createCanonicalClient({ fetchImpl }).bindAccountEdition({ ...BASE, workspaceId: 'a/../b', expectedVersion: 2 })
    const [url, init] = fetchImpl.mock.calls[0]
    expect(url).toBe('/api/v1/workspaces/a%2F..%2Fb/projects/project-1/accounts/account-1/account-edition-binding')
    expect(init.method).toBe('POST')
    expect(init.headers['Idempotency-Key']).toBe('bind-key-1234')
    expect(JSON.parse(init.body)).toEqual({ account_edition_id: 'edition-1', expected_version: 2 })
  })

  it('sends expected_version as null when omitted, never a guessed value', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { status: 'available', item: ITEM }))
    await createCanonicalClient({ fetchImpl }).bindAccountEdition(BASE)
    expect(JSON.parse(fetchImpl.mock.calls[0][1].body).expected_version).toBeNull()
  })

  it('requires every field the typed contract requires, without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    for (const missing of ['workspaceId', 'projectId', 'accountId', 'accountEditionId', 'idempotencyKey']) {
      const args = { ...BASE }
      delete args[missing]
      await expect(client.bindAccountEdition(args)).rejects.toBeInstanceOf(CanonicalClientError)
    }
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('rejects a non-positive expected version without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    await expect(client.bindAccountEdition({ ...BASE, expectedVersion: 0 })).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('rejects an idempotency key outside the server-declared 8-200 bound without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    await expect(client.bindAccountEdition({ ...BASE, idempotencyKey: 'short' })).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('returns the real bound item on success', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { status: 'available', item: ITEM }))
    const result = await createCanonicalClient({ fetchImpl }).bindAccountEdition(BASE)
    expect(result.state).toBe(DataState.READY)
    expect(result.data.item).toEqual(ITEM)
  })

  it('reports a denied bind (403, non-owner) as unavailable, distinguishable by reason', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(403, { error: { code: 'owner_required' } }))
    const result = await createCanonicalClient({ fetchImpl }).bindAccountEdition(BASE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('owner_required')
  })

  it('reports the RPC\'s generic mutation-rejected 422 honestly -- covers unknown scope and stale version alike, never a fabricated specific code', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(422, { error: { code: 'dashboard_data_mutation_rejected' } }))
    const result = await createCanonicalClient({ fetchImpl }).bindAccountEdition(BASE)
    expect(result.state).toBe(DataState.ERROR)
    expect(result.reason).toBe('dashboard_data_mutation_rejected')
  })

  it('reports an idempotency-key-reuse conflict (409) as partial', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(409, { error: { code: 'idempotency_conflict' } }))
    const result = await createCanonicalClient({ fetchImpl }).bindAccountEdition(BASE)
    expect(result.state).toBe(DataState.PARTIAL)
    expect(result.reason).toBe('idempotency_conflict')
  })

  it('reports a request-in-progress conflict (409) as partial too', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(409, { error: { code: 'request_in_progress' } }))
    const result = await createCanonicalClient({ fetchImpl }).bindAccountEdition(BASE)
    expect(result.state).toBe(DataState.PARTIAL)
    expect(result.reason).toBe('request_in_progress')
  })

  it('remaps a scope-guard 404 to unavailable', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(404, { error: { code: 'project_scope_not_found' } }))
    const result = await createCanonicalClient({ fetchImpl }).bindAccountEdition(BASE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
  })
})

describe('unbind account edition (owner-only, migration 36)', () => {
  const BASE = {
    workspaceId: 'workspace-1',
    projectId: 'project-1',
    accountId: 'account-1',
    accountEditionId: 'edition-1',
    expectedVersion: 2,
    idempotencyKey: 'unbind-key-1234',
  }

  it('builds the exact route, sends DELETE with the Idempotency-Key header and the typed body', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { status: 'available', item: { ...BASE, state: 'unbound' } }))
    await createCanonicalClient({ fetchImpl }).unbindAccountEdition(BASE)
    const [url, init] = fetchImpl.mock.calls[0]
    expect(url).toBe('/api/v1/workspaces/workspace-1/projects/project-1/accounts/account-1/account-edition-binding')
    expect(init.method).toBe('DELETE')
    expect(init.headers['Idempotency-Key']).toBe('unbind-key-1234')
    expect(JSON.parse(init.body)).toEqual({ account_edition_id: 'edition-1', expected_version: 2 })
  })

  it('requires every field the typed contract requires, without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    for (const missing of ['workspaceId', 'projectId', 'accountId', 'accountEditionId', 'idempotencyKey']) {
      const args = { ...BASE }
      delete args[missing]
      await expect(client.unbindAccountEdition(args)).rejects.toBeInstanceOf(CanonicalClientError)
    }
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('returns the real server state on success -- never a locally-guessed "unbound"', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(
      response(200, { status: 'empty', item: null }),
    )
    const result = await createCanonicalClient({ fetchImpl }).unbindAccountEdition(BASE)
    expect(result.state).toBe(DataState.EMPTY)
    expect(result.data.item).toBeNull()
  })

  it('reports a denied unbind (403, non-owner) as unavailable', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(403, { error: { code: 'owner_required' } }))
    const result = await createCanonicalClient({ fetchImpl }).unbindAccountEdition(BASE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('owner_required')
  })

  it('reports a stale-version rejection (422) honestly, never as a silent success', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(422, { error: { code: 'dashboard_data_mutation_rejected' } }))
    const result = await createCanonicalClient({ fetchImpl }).unbindAccountEdition(BASE)
    expect(result.state).toBe(DataState.ERROR)
  })

  it('reports an idempotency-key-reuse conflict (409) as partial', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(409, { error: { code: 'idempotency_conflict' } }))
    const result = await createCanonicalClient({ fetchImpl }).unbindAccountEdition(BASE)
    expect(result.state).toBe(DataState.PARTIAL)
  })
})

describe('promote knowledge lesson (owner-only NICHE/GLOBAL promotion, migration 35)', () => {
  const BASE = {
    workspaceId: 'workspace-1',
    sourceProjectId: 'project-1',
    sourceItemId: 'item-1',
    targetScope: 'NICHE',
    title: 'Title',
    generalizedContent: 'Content',
    confidence: 0.6,
    reason: 'Reason',
    idempotencyKey: 'promote-key-1234',
  }

  it('builds the exact workspace-scoped promotion route and sends the typed snake_case body', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { id: 'promotion-1', status: 'approved' }))
    await createCanonicalClient({ fetchImpl }).promoteKnowledgeLesson({ ...BASE, workspaceId: 'a/../b' })
    const [url, init] = fetchImpl.mock.calls[0]
    expect(url).toBe('/api/v1/workspaces/a%2F..%2Fb/knowledge/lessons/promote')
    expect(init.method).toBe('POST')
    expect(init.headers['Idempotency-Key']).toBe('promote-key-1234')
    const body = JSON.parse(init.body)
    expect(body).toEqual({
      source_project_id: 'project-1',
      source_item_id: 'item-1',
      target_scope: 'NICHE',
      language: 'und',
      geo: null,
      title: 'Title',
      generalized_content: 'Content',
      confidence: 0.6,
      reason: 'Reason',
      expires_at: null,
    })
  })

  it('sends language/geo/expiresAt when supplied', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { id: 'promotion-1', status: 'approved' }))
    await createCanonicalClient({ fetchImpl }).promoteKnowledgeLesson({
      ...BASE,
      language: 'ru',
      geo: 'RU',
      expiresAt: '2027-01-01T00:00',
    })
    const body = JSON.parse(fetchImpl.mock.calls[0][1].body)
    expect(body.language).toBe('ru')
    expect(body.geo).toBe('RU')
    expect(body.expires_at).toBe('2027-01-01T00:00')
  })

  it('requires every field the typed contract requires, without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    for (const missing of [
      'workspaceId', 'sourceProjectId', 'sourceItemId', 'title', 'generalizedContent', 'reason', 'idempotencyKey',
    ]) {
      const args = { ...BASE }
      delete args[missing]
      await expect(client.promoteKnowledgeLesson(args)).rejects.toBeInstanceOf(CanonicalClientError)
    }
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('accepts NICHE/GLOBAL but rejects any other target scope without a request', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { id: 'promotion-1', status: 'approved' }))
    const client = createCanonicalClient({ fetchImpl })
    await expect(client.promoteKnowledgeLesson({ ...BASE, targetScope: 'GLOBAL' })).resolves.toBeTruthy()
    expect(fetchImpl).toHaveBeenCalledTimes(1)
    await expect(client.promoteKnowledgeLesson({ ...BASE, targetScope: 'PROJECT' })).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).toHaveBeenCalledTimes(1)
  })

  it('rejects a confidence outside 0-1 without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    await expect(client.promoteKnowledgeLesson({ ...BASE, confidence: 1.5 })).rejects.toBeInstanceOf(CanonicalClientError)
    await expect(client.promoteKnowledgeLesson({ ...BASE, confidence: -0.1 })).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('rejects an idempotency key outside the server-declared 8-200 bound without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    await expect(client.promoteKnowledgeLesson({ ...BASE, idempotencyKey: 'short' })).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('reports a denied promotion (403, non-owner) as unavailable, distinguishable by reason from any other 403', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(403, { error: { code: 'knowledge_lesson_promotion_denied' } }))
    const result = await createCanonicalClient({ fetchImpl }).promoteKnowledgeLesson(BASE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('knowledge_lesson_promotion_denied')
  })

  it('reports an idempotency-key replay conflict (409) as PARTIAL, the same shared 409 mapping as every other route', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(409, { error: { code: 'dashboard_data_conflict' } }))
    const result = await createCanonicalClient({ fetchImpl }).promoteKnowledgeLesson(BASE)
    expect(result.state).toBe(DataState.PARTIAL)
    expect(result.reason).toBe('dashboard_data_conflict')
  })

  it('returns the server-approved promotion, including its status, on success', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { id: 'promotion-1', status: 'approved' }))
    const result = await createCanonicalClient({ fetchImpl }).promoteKnowledgeLesson(BASE)
    expect(result.state).toBe(DataState.READY)
    expect(result.data).toEqual({ id: 'promotion-1', status: 'approved' })
  })
})

describe('profit center read', () => {
  const SCOPE = { workspaceId: 'workspace-1', projectId: 'project-1' }

  it('escapes both identifiers in the route', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { authorized: true, profit_by_currency: [] }))
    await createCanonicalClient({ fetchImpl }).profitCenter({ workspaceId: 'a/../b', projectId: 'p&x' })
    expect(fetchImpl.mock.calls[0][0]).toBe(
      '/api/v1/workspaces/a%2F..%2Fb/control-surfaces/profit-center?project_id=p%26x',
    )
  })

  it('reports a refused profit center as unavailable, not as empty', async () => {
    const fetchImpl = vi
      .fn()
      .mockResolvedValue(response(200, { authorized: false, error_code: 'not_authorized', profit_by_currency: [] }))
    const result = await createCanonicalClient({ fetchImpl }).profitCenter(SCOPE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('not_authorized')
  })

  it('requires a full scope', async () => {
    const client = createCanonicalClient({ fetchImpl: vi.fn() })
    await expect(client.profitCenter({ workspaceId: 'w' })).rejects.toBeInstanceOf(CanonicalClientError)
  })
})

describe('project profit center read (canonical read model, PR #169)', () => {
  const SCOPE = { workspaceId: 'workspace-1', projectId: 'project-1', periodStart: '2026-07-01T00:00:00.000Z', periodEnd: '2026-08-01T00:00:00.000Z' }
  const READY_BODY = {
    status: 'ready',
    workspace_id: 'workspace-1',
    project_id: 'project-1',
    period_start: '2026-07-01T00:00:00Z',
    period_end: '2026-08-01T00:00:00Z',
    revenue: { status: 'ready', amounts: [{ amount: 10_000_000, scale: 6, currency: 'USD', source_count: 1 }], provenance: [], uncertainty: [] },
    payouts: { status: 'ready', amounts: [{ amount: 7_000_000, scale: 6, currency: 'USD', source_count: 1 }], provenance: [], uncertainty: [] },
    costs: { status: 'ready', amounts: [{ amount: 2_000_000, scale: 6, currency: 'USD', source_count: 1 }], provenance: [], uncertainty: [] },
    content_costs: { status: 'ready', amounts: [{ amount: 3, scale: 0, currency: 'USD', source_count: 1 }], provenance: [], uncertainty: [] },
    profit: { status: 'ready', amounts: [{ amount: 2_000_000, scale: 6, currency: 'USD', source_count: 0 }], provenance: [], uncertainty: [] },
    conversions: { status: 'ready', total: 1, attributed: 1, attribution_unknown: 0, pending: 0, reversed: 0, coverage: 1, provenance: [], uncertainty: [] },
    roi: { status: 'available', numerator: { amount: 2_000_000, scale: 6, currency: 'USD', source_count: 0 }, denominator: { amount: 2_000_000, scale: 6, currency: 'USD', source_count: 0 }, value: 1, uncertainty: [] },
    roas: { status: 'available', numerator: { amount: 7_000_000, scale: 6, currency: 'USD', source_count: 0 }, denominator: { amount: 2_000_000, scale: 6, currency: 'USD', source_count: 0 }, value: 3.5, uncertainty: [] },
    provenance: [],
    uncertainty: [],
    availability: { conversion_events: 'available' },
    generated_at: '2026-08-12T00:00:00Z',
    audit: { source: 'read_only', actor_id: null, occurred_at: null },
  }

  it('escapes both identifiers and sends the period as query params', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, READY_BODY))
    await createCanonicalClient({ fetchImpl }).projectProfitCenter({ ...SCOPE, workspaceId: 'a/../b', projectId: 'p&x' })
    expect(fetchImpl.mock.calls[0][0]).toBe(
      '/api/v1/workspaces/a%2F..%2Fb/projects/p%26x/profit-center' +
        '?period_start=2026-07-01T00%3A00%3A00.000Z&period_end=2026-08-01T00%3A00%3A00.000Z',
    )
  })

  it('requires a full scope and a period', async () => {
    const client = createCanonicalClient({ fetchImpl: vi.fn() })
    await expect(client.projectProfitCenter({ workspaceId: 'w', projectId: 'p', periodEnd: 'e' })).rejects.toBeInstanceOf(CanonicalClientError)
    await expect(client.projectProfitCenter({ workspaceId: 'w', projectId: 'p', periodStart: 's' })).rejects.toBeInstanceOf(CanonicalClientError)
  })

  it('returns the real typed blocks on success, revenue/payouts/costs/contentCosts/profit kept distinct', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, READY_BODY))
    const result = await createCanonicalClient({ fetchImpl }).projectProfitCenter(SCOPE)
    expect(result.state).toBe(DataState.READY)
    expect(result.data.revenue.amounts[0].amount).toBe(10_000_000)
    expect(result.data.payouts.amounts[0].amount).toBe(7_000_000)
    expect(result.data.costs.amounts[0].amount).toBe(2_000_000)
    expect(result.data.contentCosts.amounts[0].amount).toBe(3)
    expect(result.data.profit.amounts[0].amount).toBe(2_000_000)
    expect(result.data.roi.status).toBe('available')
    expect(result.data.roas.value).toBe(3.5)
  })

  it("honours the response's own domain status (ready/empty/partial/unavailable)", async () => {
    const fetchImpl = vi.fn()
    for (const [status, expected] of [
      ['ready', DataState.READY],
      ['empty', DataState.EMPTY],
      ['partial', DataState.PARTIAL],
      ['unavailable', DataState.UNAVAILABLE],
    ]) {
      const scopedFetch = vi.fn().mockResolvedValue(response(200, { ...READY_BODY, status }))
      const result = await createCanonicalClient({ fetchImpl: scopedFetch }).projectProfitCenter(SCOPE)
      expect(result.state).toBe(expected)
    }
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('carries the uncertainty list through to the envelope (mixed currency / stale or missing FX)', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(
      response(200, { ...READY_BODY, status: 'partial', uncertainty: ['mixed_currency_requires_exchange_rate', 'exchange_rate_confirmation_unavailable'] }),
    )
    const result = await createCanonicalClient({ fetchImpl }).projectProfitCenter(SCOPE)
    expect(result.uncertainty).toEqual(['mixed_currency_requires_exchange_rate', 'exchange_rate_confirmation_unavailable'])
  })

  it('derives a reason from the real uncertainty list when the overall read is unavailable -- never a fabricated code', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(
      response(200, { ...READY_BODY, status: 'unavailable', uncertainty: ['exchange_rate_source_unavailable'] }),
    )
    const result = await createCanonicalClient({ fetchImpl }).projectProfitCenter(SCOPE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('exchange_rate_source_unavailable')
  })

  it('remaps every 404 (project-scope guard, workspace guard, or a disabled flag) to unavailable, never a false empty', async () => {
    for (const code of ['project_scope_not_found', 'workspace_not_found', 'dashboard_v3_disabled', 'attribution_v7_disabled']) {
      const fetchImpl = vi.fn().mockResolvedValue(response(404, { error: { code } }))
      const result = await createCanonicalClient({ fetchImpl }).projectProfitCenter(SCOPE)
      expect(result.state).toBe(DataState.UNAVAILABLE)
      expect(result.reason).toBe(code)
    }
  })

  it('reports a denied read (403) and an unauthenticated read (401) as unavailable', async () => {
    for (const status of [401, 403]) {
      const fetchImpl = vi.fn().mockResolvedValue(response(status, { error: { code: 'workspace_role_denied' } }))
      const result = await createCanonicalClient({ fetchImpl }).projectProfitCenter(SCOPE)
      expect(result.state).toBe(DataState.UNAVAILABLE)
    }
  })

  it('reports the genuinely invalid-period 422 honestly, never as a success', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(422, { error: { code: 'invalid_profit_period' } }))
    const result = await createCanonicalClient({ fetchImpl }).projectProfitCenter(SCOPE)
    expect(result.state).toBe(DataState.ERROR)
    expect(result.reason).toBe('invalid_profit_period')
  })
})

function emptyProfitCenterBody(periodStart, periodEnd, overrides = {}) {
  return {
    status: 'empty',
    period_start: periodStart,
    period_end: periodEnd,
    revenue: null,
    payouts: null,
    costs: null,
    content_costs: null,
    profit: null,
    conversions: null,
    roi: null,
    roas: null,
    provenance: [],
    uncertainty: [],
    availability: {},
    generated_at: null,
    ...overrides,
  }
}

describe('economics input: manual conversion (create_conversion, PR #174)', () => {
  const BASE = {
    workspaceId: 'workspace-1',
    projectId: 'project-1',
    periodStart: '2026-08-01T00:00:00.000Z',
    periodEnd: '2026-08-02T00:00:00.000Z',
    definitionId: 'definition-uuid-1',
    eventKey: 'PURCHASE',
    externalEventId: 'ext-1',
    sourceKey: 'owner',
    status: 'approved',
    occurredAt: '2026-08-01T12:00:00.000Z',
    idempotencyKey: 'conversion-key-1234',
  }
  const READY_BODY = {
    operation: 'conversion',
    record: { id: 'conversion-1', status: 'approved' },
    profit_center: emptyProfitCenterBody(BASE.periodStart, BASE.periodEnd),
  }

  it('builds the exact route and snake_case body, optional fields defaulted to null', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, READY_BODY))
    await createCanonicalClient({ fetchImpl }).createManualConversion({ ...BASE, workspaceId: 'a/../b', projectId: 'p&x' })
    const [url, init] = fetchImpl.mock.calls[0]
    expect(url).toBe('/api/v1/workspaces/a%2F..%2Fb/projects/p%26x/economics/inputs/conversions')
    expect(init.method).toBe('POST')
    expect(init.headers['Idempotency-Key']).toBe('conversion-key-1234')
    const body = JSON.parse(init.body)
    expect(body).toEqual({
      period_start: BASE.periodStart,
      period_end: BASE.periodEnd,
      definition_id: 'definition-uuid-1',
      event_key: 'PURCHASE',
      external_event_id: 'ext-1',
      source_key: 'owner',
      status: 'approved',
      value_amount: null,
      currency: null,
      amount_scale: 6,
      occurred_at: BASE.occurredAt,
      supersedes_id: null,
      source_reference: null,
      correction_reason: null,
      event_data: {},
    })
  })

  it('sends value_amount/currency and correction fields when supplied', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, READY_BODY))
    await createCanonicalClient({ fetchImpl }).createManualConversion({
      ...BASE,
      valueAmount: '10.50',
      currency: 'USD',
      supersedesId: 'prev-1',
      correctionReason: 'duplicate',
    })
    const body = JSON.parse(fetchImpl.mock.calls[0][1].body)
    expect(body.value_amount).toBe('10.50')
    expect(body.currency).toBe('USD')
    expect(body.supersedes_id).toBe('prev-1')
    expect(body.correction_reason).toBe('duplicate')
  })

  it('requires every field the typed contract requires, without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    for (const missing of [
      'workspaceId', 'projectId', 'periodStart', 'periodEnd', 'definitionId',
      'eventKey', 'externalEventId', 'sourceKey', 'status', 'occurredAt', 'idempotencyKey',
    ]) {
      const args = { ...BASE }
      delete args[missing]
      await expect(client.createManualConversion(args)).rejects.toBeInstanceOf(CanonicalClientError)
    }
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('rejects an unrecognized status without a request', async () => {
    const fetchImpl = vi.fn()
    await expect(
      createCanonicalClient({ fetchImpl }).createManualConversion({ ...BASE, status: 'not-a-status' }),
    ).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('rejects value_amount without currency, or currency without value_amount, without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    await expect(client.createManualConversion({ ...BASE, valueAmount: '10' })).rejects.toBeInstanceOf(CanonicalClientError)
    await expect(client.createManualConversion({ ...BASE, currency: 'USD' })).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('rejects a non-decimal value_amount and an invalid currency code without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    await expect(client.createManualConversion({ ...BASE, valueAmount: 'abc', currency: 'USD' })).rejects.toBeInstanceOf(CanonicalClientError)
    await expect(client.createManualConversion({ ...BASE, valueAmount: '10', currency: 'x' })).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('accepts a currency outside USDT/USD/RUB that still matches the real backend pattern -- never silently restricted to the three known codes', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, READY_BODY))
    await createCanonicalClient({ fetchImpl }).createManualConversion({ ...BASE, valueAmount: '5', currency: 'USDC' })
    expect(fetchImpl).toHaveBeenCalled()
  })

  it('rejects an out-of-range amount_scale without a request', async () => {
    const fetchImpl = vi.fn()
    await expect(
      createCanonicalClient({ fetchImpl }).createManualConversion({ ...BASE, amountScale: 7 }),
    ).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('requires a correction_reason when supersedes_id is set -- correction/reversal is this same form, never a separate one', async () => {
    const fetchImpl = vi.fn()
    await expect(
      createCanonicalClient({ fetchImpl }).createManualConversion({ ...BASE, supersedesId: 'prev-1' }),
    ).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('rejects an idempotency key outside the server-declared 8-200 bound without a request', async () => {
    const fetchImpl = vi.fn()
    await expect(
      createCanonicalClient({ fetchImpl }).createManualConversion({ ...BASE, idempotencyKey: 'short' }),
    ).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('maps a successful response into the real record plus a full profitCenter envelope scoped to the input period, never optimistic', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(
      response(200, {
        operation: 'conversion',
        record: { id: 'conversion-1', status: 'approved' },
        profit_center: emptyProfitCenterBody(BASE.periodStart, BASE.periodEnd, {
          status: 'ready',
          revenue: { status: 'ready', amounts: [{ amount: 1000, scale: 2, currency: 'USD', source_count: 1 }], provenance: [], uncertainty: [] },
          generated_at: '2026-08-01T12:05:00Z',
        }),
      }),
    )
    const result = await createCanonicalClient({ fetchImpl }).createManualConversion(BASE)
    expect(result.state).toBe(DataState.READY)
    expect(result.data.operation).toBe('conversion')
    expect(result.data.record).toEqual({ id: 'conversion-1', status: 'approved' })
    expect(result.data.profitCenter.state).toBe(DataState.READY)
    expect(result.data.profitCenter.data.periodStart).toBe(BASE.periodStart)
    expect(result.data.profitCenter.data.revenue.amounts[0].amount).toBe(1000)
  })

  it('reports the owner gate (403 owner_required) as unavailable, never an optimistic success', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(403, { error: { code: 'owner_required' } }))
    const result = await createCanonicalClient({ fetchImpl }).createManualConversion(BASE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('owner_required')
  })

  it('reports 401 (no session) as unavailable', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(401, { error: { code: 'session_required' } }))
    const result = await createCanonicalClient({ fetchImpl }).createManualConversion(BASE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('session_required')
  })

  it('remaps a 404 project-scope guard failure to unavailable', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(404, { error: { code: 'project_scope_not_found' } }))
    const result = await createCanonicalClient({ fetchImpl }).createManualConversion(BASE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('project_scope_not_found')
  })

  it('reports a genuine idempotency conflict (409) as PARTIAL', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(409, { error: { code: 'idempotency_conflict' } }))
    const result = await createCanonicalClient({ fetchImpl }).createManualConversion(BASE)
    expect(result.state).toBe(DataState.PARTIAL)
    expect(result.reason).toBe('idempotency_conflict')
  })

  it('reports a rejected mutation (422) honestly, never as success', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(422, { error: { code: 'dashboard_data_mutation_rejected' } }))
    const result = await createCanonicalClient({ fetchImpl }).createManualConversion(BASE)
    expect(result.state).toBe(DataState.ERROR)
    expect(result.reason).toBe('dashboard_data_mutation_rejected')
  })

  it('replaying the exact same request (idempotent repeat click) reaches the network again -- idempotency is a server-side guarantee, this client never assumes it locally', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, READY_BODY))
    const client = createCanonicalClient({ fetchImpl })
    await client.createManualConversion(BASE)
    await client.createManualConversion(BASE)
    expect(fetchImpl).toHaveBeenCalledTimes(2)
  })
})

describe('economics input: manual payout (create_payout, PR #174)', () => {
  const BASE = {
    workspaceId: 'workspace-1',
    projectId: 'project-1',
    periodStart: '2026-08-01T00:00:00.000Z',
    periodEnd: '2026-08-02T00:00:00.000Z',
    conversionEventId: 'conversion-uuid-1',
    amount: '10.00',
    currency: 'USD',
    amountScale: 2,
    occurredAt: '2026-08-01T12:00:00.000Z',
    idempotencyKey: 'payout-key-1234',
  }
  const READY_BODY = {
    operation: 'payout',
    record: { id: 'payout-1', status: 'confirmed' },
    profit_center: emptyProfitCenterBody(BASE.periodStart, BASE.periodEnd),
  }

  it('builds the exact route and snake_case body with its own defaults', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, READY_BODY))
    await createCanonicalClient({ fetchImpl }).createManualPayout(BASE)
    const [url, init] = fetchImpl.mock.calls[0]
    expect(url).toBe('/api/v1/workspaces/workspace-1/projects/project-1/economics/inputs/payouts')
    const body = JSON.parse(init.body)
    expect(body).toEqual({
      period_start: BASE.periodStart,
      period_end: BASE.periodEnd,
      conversion_event_id: 'conversion-uuid-1',
      amount: '10.00',
      currency: 'USD',
      amount_scale: 2,
      event_kind: 'payment',
      direction: 'credit',
      status: 'confirmed',
      occurred_at: BASE.occurredAt,
      supersedes_id: null,
      source_reference: null,
      correction_reason: null,
    })
  })

  it('has no default amount_scale -- omitting it is a client-side rejection, not a silent default (unlike the other three operations)', async () => {
    const fetchImpl = vi.fn()
    const args = { ...BASE }
    delete args.amountScale
    await expect(createCanonicalClient({ fetchImpl }).createManualPayout(args)).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('requires a predecessor for a reversal, without a request', async () => {
    const fetchImpl = vi.fn()
    await expect(
      createCanonicalClient({ fetchImpl }).createManualPayout({ ...BASE, eventKind: 'reversal' }),
    ).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('sends a reversal with its predecessor and reason -- correction/reversal is this same form', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, READY_BODY))
    await createCanonicalClient({ fetchImpl }).createManualPayout({
      ...BASE, eventKind: 'reversal', supersedesId: 'payout-prev-1', correctionReason: 'chargeback',
    })
    const body = JSON.parse(fetchImpl.mock.calls[0][1].body)
    expect(body.event_kind).toBe('reversal')
    expect(body.supersedes_id).toBe('payout-prev-1')
    expect(body.correction_reason).toBe('chargeback')
  })

  it('rejects an unrecognized event_kind, direction, or status without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    await expect(client.createManualPayout({ ...BASE, eventKind: 'nope' })).rejects.toBeInstanceOf(CanonicalClientError)
    await expect(client.createManualPayout({ ...BASE, direction: 'nope' })).rejects.toBeInstanceOf(CanonicalClientError)
    await expect(client.createManualPayout({ ...BASE, status: 'nope' })).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('rejects a negative amount or an invalid currency code without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    await expect(client.createManualPayout({ ...BASE, amount: '-1' })).rejects.toBeInstanceOf(CanonicalClientError)
    await expect(client.createManualPayout({ ...BASE, currency: 'x' })).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('maps a successful response into record + profitCenter', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, READY_BODY))
    const result = await createCanonicalClient({ fetchImpl }).createManualPayout(BASE)
    expect(result.state).toBe(DataState.READY)
    expect(result.data.operation).toBe('payout')
    expect(result.data.profitCenter.state).toBe(DataState.EMPTY)
  })

  it('reports the standard 401/403/404/409/422 taxonomy exactly as the shared mapping does', async () => {
    const denied = await createCanonicalClient({
      fetchImpl: vi.fn().mockResolvedValue(response(403, { error: { code: 'owner_required' } })),
    }).createManualPayout(BASE)
    expect(denied.state).toBe(DataState.UNAVAILABLE)

    const noSession = await createCanonicalClient({
      fetchImpl: vi.fn().mockResolvedValue(response(401, { error: { code: 'session_required' } })),
    }).createManualPayout(BASE)
    expect(noSession.state).toBe(DataState.UNAVAILABLE)

    const notFound = await createCanonicalClient({
      fetchImpl: vi.fn().mockResolvedValue(response(404, { error: { code: 'project_scope_not_found' } })),
    }).createManualPayout(BASE)
    expect(notFound.state).toBe(DataState.UNAVAILABLE)

    const conflict = await createCanonicalClient({
      fetchImpl: vi.fn().mockResolvedValue(response(409, { error: { code: 'idempotency_conflict' } })),
    }).createManualPayout(BASE)
    expect(conflict.state).toBe(DataState.PARTIAL)

    const rejected = await createCanonicalClient({
      fetchImpl: vi.fn().mockResolvedValue(response(422, { error: { code: 'dashboard_data_mutation_rejected' } })),
    }).createManualPayout(BASE)
    expect(rejected.state).toBe(DataState.ERROR)
  })
})

describe('economics input: manual regular cost (create_cost, PR #174)', () => {
  const BASE = {
    workspaceId: 'workspace-1',
    projectId: 'project-1',
    periodStart: '2026-08-01T00:00:00.000Z',
    periodEnd: '2026-08-02T00:00:00.000Z',
    operation: 'ads',
    units: '1',
    unit: 'click',
    amount: '2.50',
    currency: 'RUB',
    status: 'incurred',
    occurredAt: '2026-08-01T12:00:00.000Z',
    idempotencyKey: 'cost-key-1234',
  }
  const READY_BODY = {
    operation: 'cost',
    record: { id: 'cost-1', status: 'incurred' },
    profit_center: emptyProfitCenterBody(BASE.periodStart, BASE.periodEnd),
  }

  it('builds the exact route and snake_case body with defaults -- never sending an FX field the router hard-codes server-side', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, READY_BODY))
    await createCanonicalClient({ fetchImpl }).createManualCost(BASE)
    const [url, init] = fetchImpl.mock.calls[0]
    expect(url).toBe('/api/v1/workspaces/workspace-1/projects/project-1/economics/inputs/costs')
    const body = JSON.parse(init.body)
    expect(body).toEqual({
      period_start: BASE.periodStart,
      period_end: BASE.periodEnd,
      operation: 'ads',
      units: '1',
      unit: 'click',
      amount: '2.50',
      currency: 'RUB',
      amount_scale: 6,
      status: 'incurred',
      event_kind: 'source',
      source_event_id: null,
      occurred_at: BASE.occurredAt,
      source_reference: null,
      correction_reason: null,
      metadata: {},
    })
    expect(body).not.toHaveProperty('exchange_rate_snapshot')
    expect(body).not.toHaveProperty('base_amount')
    expect(body).not.toHaveProperty('base_currency')
  })

  it('rejects a source cost that carries a predecessor, without a request', async () => {
    const fetchImpl = vi.fn()
    await expect(
      createCanonicalClient({ fetchImpl }).createManualCost({ ...BASE, sourceEventId: 'prev-1' }),
    ).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('requires a predecessor and a reason for an adjustment, without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    await expect(client.createManualCost({ ...BASE, eventKind: 'adjustment' })).rejects.toBeInstanceOf(CanonicalClientError)
    await expect(
      client.createManualCost({ ...BASE, eventKind: 'adjustment', sourceEventId: 'prev-1' }),
    ).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('sends a correction/adjustment with its predecessor and reason -- correction/reversal is this same form', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, READY_BODY))
    await createCanonicalClient({ fetchImpl }).createManualCost({
      ...BASE, eventKind: 'adjustment', sourceEventId: 'prev-1', correctionReason: 'duplicate', status: 'credited',
    })
    const body = JSON.parse(fetchImpl.mock.calls[0][1].body)
    expect(body.event_kind).toBe('adjustment')
    expect(body.source_event_id).toBe('prev-1')
    expect(body.correction_reason).toBe('duplicate')
  })

  it('rejects a non-positive units value, a negative amount, and an invalid currency, without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    await expect(client.createManualCost({ ...BASE, units: '0' })).rejects.toBeInstanceOf(CanonicalClientError)
    await expect(client.createManualCost({ ...BASE, amount: '-1' })).rejects.toBeInstanceOf(CanonicalClientError)
    await expect(client.createManualCost({ ...BASE, currency: 'x' })).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('rejects an out-of-range amount_scale without a request', async () => {
    const fetchImpl = vi.fn()
    await expect(
      createCanonicalClient({ fetchImpl }).createManualCost({ ...BASE, amountScale: 7 }),
    ).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('maps a successful response into record + profitCenter, and reports the standard 401/403/404/409/422 taxonomy', async () => {
    const ready = await createCanonicalClient({ fetchImpl: vi.fn().mockResolvedValue(response(200, READY_BODY)) }).createManualCost(BASE)
    expect(ready.state).toBe(DataState.READY)
    expect(ready.data.operation).toBe('cost')

    const denied = await createCanonicalClient({
      fetchImpl: vi.fn().mockResolvedValue(response(403, { error: { code: 'owner_required' } })),
    }).createManualCost(BASE)
    expect(denied.state).toBe(DataState.UNAVAILABLE)

    const conflict = await createCanonicalClient({
      fetchImpl: vi.fn().mockResolvedValue(response(409, { error: { code: 'idempotency_conflict' } })),
    }).createManualCost(BASE)
    expect(conflict.state).toBe(DataState.PARTIAL)

    const rejected = await createCanonicalClient({
      fetchImpl: vi.fn().mockResolvedValue(response(422, { error: { code: 'dashboard_data_mutation_rejected' } })),
    }).createManualCost(BASE)
    expect(rejected.state).toBe(DataState.ERROR)
  })
})

describe('economics input: manual content cost (create_content_cost, PR #174)', () => {
  const BASE = {
    workspaceId: 'workspace-1',
    projectId: 'project-1',
    periodStart: '2026-08-01T00:00:00.000Z',
    periodEnd: '2026-08-02T00:00:00.000Z',
    entityType: 'master',
    entityId: 'entity-uuid-1',
    component: 'tts',
    amountMinor: 350,
    currency: 'USDT',
    occurredAt: '2026-08-01T12:00:00.000Z',
    idempotencyKey: 'content-cost-key-1234',
  }
  const READY_BODY = {
    operation: 'content_cost',
    record: { id: 'content-cost-1' },
    profit_center: emptyProfitCenterBody(BASE.periodStart, BASE.periodEnd),
  }

  it('builds the exact route and snake_case body with defaults', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, READY_BODY))
    await createCanonicalClient({ fetchImpl }).createManualContentCost(BASE)
    const [url, init] = fetchImpl.mock.calls[0]
    expect(url).toBe('/api/v1/workspaces/workspace-1/projects/project-1/economics/inputs/content-costs')
    const body = JSON.parse(init.body)
    expect(body).toEqual({
      period_start: BASE.periodStart,
      period_end: BASE.periodEnd,
      entity_type: 'master',
      entity_id: 'entity-uuid-1',
      event_kind: 'incurred',
      component: 'tts',
      provider: null,
      model: null,
      quantity: 1,
      unit: 'operation',
      amount_minor: 350,
      currency: 'USDT',
      amount_scale: 0,
      occurred_at: BASE.occurredAt,
      source_event_id: null,
      source_reference: null,
      correction_reason: null,
      metadata: {},
    })
  })

  it('accepts amount_scale up to 18 -- wider than the 0-6 range every other operation uses -- and rejects 19', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, READY_BODY))
    await createCanonicalClient({ fetchImpl }).createManualContentCost({ ...BASE, amountScale: 18 })
    expect(fetchImpl).toHaveBeenCalled()
    const rejectFetch = vi.fn()
    await expect(
      createCanonicalClient({ fetchImpl: rejectFetch }).createManualContentCost({ ...BASE, amountScale: 19 }),
    ).rejects.toBeInstanceOf(CanonicalClientError)
    expect(rejectFetch).not.toHaveBeenCalled()
  })

  it('rejects a non-integer, negative, or string amount_minor without a request -- this is an integer field, never a decimal string', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    await expect(client.createManualContentCost({ ...BASE, amountMinor: 1.5 })).rejects.toBeInstanceOf(CanonicalClientError)
    await expect(client.createManualContentCost({ ...BASE, amountMinor: -1 })).rejects.toBeInstanceOf(CanonicalClientError)
    await expect(client.createManualContentCost({ ...BASE, amountMinor: '350' })).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('rejects an incurred cost that carries a predecessor, without a request', async () => {
    const fetchImpl = vi.fn()
    await expect(
      createCanonicalClient({ fetchImpl }).createManualContentCost({ ...BASE, sourceEventId: 'prev-1' }),
    ).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('requires a predecessor and a reason for an adjustment, without a request', async () => {
    const fetchImpl = vi.fn()
    await expect(
      createCanonicalClient({ fetchImpl }).createManualContentCost({ ...BASE, eventKind: 'adjustment' }),
    ).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('sends a correction/adjustment, provider/model, and a non-default quantity/unit when supplied', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, READY_BODY))
    await createCanonicalClient({ fetchImpl }).createManualContentCost({
      ...BASE,
      eventKind: 'adjustment',
      sourceEventId: 'prev-1',
      correctionReason: 'wrong provider',
      provider: 'elevenlabs',
      model: 'v3',
      quantity: 2.5,
      unit: 'second',
    })
    const body = JSON.parse(fetchImpl.mock.calls[0][1].body)
    expect(body.event_kind).toBe('adjustment')
    expect(body.source_event_id).toBe('prev-1')
    expect(body.correction_reason).toBe('wrong provider')
    expect(body.provider).toBe('elevenlabs')
    expect(body.model).toBe('v3')
    expect(body.quantity).toBe(2.5)
    expect(body.unit).toBe('second')
  })

  it('rejects an unrecognized entity_type or component without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    await expect(client.createManualContentCost({ ...BASE, entityType: 'nope' })).rejects.toBeInstanceOf(CanonicalClientError)
    await expect(client.createManualContentCost({ ...BASE, component: 'nope' })).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('maps a successful response into record + profitCenter, and reports the standard 401/403/404 taxonomy', async () => {
    const ready = await createCanonicalClient({
      fetchImpl: vi.fn().mockResolvedValue(response(200, READY_BODY)),
    }).createManualContentCost(BASE)
    expect(ready.state).toBe(DataState.READY)
    expect(ready.data.operation).toBe('content_cost')

    const denied = await createCanonicalClient({
      fetchImpl: vi.fn().mockResolvedValue(response(403, { error: { code: 'owner_required' } })),
    }).createManualContentCost(BASE)
    expect(denied.state).toBe(DataState.UNAVAILABLE)

    const notFound = await createCanonicalClient({
      fetchImpl: vi.fn().mockResolvedValue(response(404, { error: { code: 'project_scope_not_found' } })),
    }).createManualContentCost(BASE)
    expect(notFound.state).toBe(DataState.UNAVAILABLE)
  })
})

describe('project today read', () => {
  const SCOPE = { workspaceId: 'workspace-1', projectId: 'project-1' }

  it('escapes both identifiers in the project-scoped today route', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(
      response(200, {
        authorized: true,
        recommendation: { unavailable: { reason_code: 'no_saved_typed_action' } },
        risk_alerts: { items: [] },
        decision_audit: { items: [] },
        kpi: { unavailable: { reason_code: 'no_economics_snapshot' } },
        evidence: { unavailable: { reason_code: 'no_saved_evidence' } },
      }),
    )
    await createCanonicalClient({ fetchImpl }).projectToday({ workspaceId: 'a/../b', projectId: 'p&x' })
    expect(fetchImpl.mock.calls[0][0]).toBe('/api/v1/workspaces/a%2F..%2Fb/projects/p%26x/today')
  })

  it('uses only the session cookie (BFF boundary) for the KPI/evidence-carrying today read, same as every other canonical read', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(
      response(200, {
        authorized: true,
        recommendation: { unavailable: { reason_code: 'no_saved_typed_action' } },
        risk_alerts: { items: [] },
        decision_audit: { items: [] },
        kpi: { unavailable: { reason_code: 'no_economics_snapshot' } },
        evidence: { unavailable: { reason_code: 'no_saved_evidence' } },
      }),
    )
    await createCanonicalClient({ fetchImpl }).projectToday(SCOPE)
    const [, init] = fetchImpl.mock.calls[0]
    expect(init.credentials).toBe('same-origin')
    expect(Object.keys(init.headers)).not.toContain('Authorization')
    expect(JSON.stringify(init.headers)).not.toMatch(/bearer|apikey/i)
  })

  it('requires a full scope', async () => {
    const client = createCanonicalClient({ fetchImpl: vi.fn() })
    await expect(client.projectToday({ workspaceId: 'w' })).rejects.toBeInstanceOf(CanonicalClientError)
  })

  it('reports a refused read as unavailable, not as empty', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { authorized: false, error_code: 'not_authorized' }))
    const result = await createCanonicalClient({ fetchImpl }).projectToday(SCOPE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('not_authorized')
  })

  // ORCHESTRATOR_V3=false (the production default) and "no such project in
  // this workspace" both surface as a plain 404 from the router -- the same
  // access/not-found path every other canonical read already goes through.
  it('reports a 404 (flag disabled or project not found) through the shared not-found mapping, never as a crash', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(404, { error_code: 'project_scope_not_found' }))
    const result = await createCanonicalClient({ fetchImpl }).projectToday(SCOPE)
    expect(result.state).toBe(DataState.EMPTY)
  })

  it('reports a missing session as unavailable', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(401, { error_code: 'session_required' }))
    const result = await createCanonicalClient({ fetchImpl }).projectToday(SCOPE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('session_required')
  })

  it('reports a role the identity lacks as unavailable', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(403, { error_code: 'workspace_role_forbidden' }))
    const result = await createCanonicalClient({ fetchImpl }).projectToday(SCOPE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('workspace_role_forbidden')
  })

  it('forwards recommendation, risk_alerts, decision_audit, kpi and evidence exactly as the server sent them (PR #145)', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(
      response(200, {
        authorized: true,
        recommendation: { unavailable: { reason_code: 'no_saved_typed_action' } },
        risk_alerts: { items: [] },
        decision_audit: { items: [] },
        kpi: { unavailable: { reason_code: 'no_economics_snapshot' } },
        evidence: { unavailable: { reason_code: 'no_saved_evidence' } },
      }),
    )
    const result = await createCanonicalClient({ fetchImpl }).projectToday(SCOPE)
    expect(result.state).toBe(DataState.READY)
    expect(Object.keys(result.data).sort()).toEqual(['decision_audit', 'evidence', 'kpi', 'recommendation', 'risk_alerts'])
    expect(result.data.kpi.unavailable.reason_code).toBe('no_economics_snapshot')
    expect(result.data.evidence.unavailable.reason_code).toBe('no_saved_evidence')
  })

  it('forwards no time-series/trend field for KPI -- the server contract carries none to invent one from', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(
      response(200, {
        authorized: true,
        recommendation: { unavailable: { reason_code: 'no_saved_typed_action' } },
        risk_alerts: { items: [] },
        decision_audit: { items: [] },
        kpi: {
          item: {
            state: 'ready',
            workspace_id: 'workspace-1',
            project_id: 'project-1',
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
              { currency: 'USDT', revenue_minor: 1_000_000, cost_minor: 200_000, net_minor: 800_000, scale: 6, source_count: 1 },
            ],
            captured_at: '2026-08-10T23:00:00Z',
            latest_source_at: '2026-08-10T23:00:00Z',
            freshness: 'fresh',
            completeness: 'complete',
            missing_sources: [],
            unavailable_reasons: [],
          },
        },
        evidence: { unavailable: { reason_code: 'no_saved_evidence' } },
      }),
    )
    const result = await createCanonicalClient({ fetchImpl }).projectToday(SCOPE)
    expect(result.state).toBe(DataState.READY)
    expect(Object.keys(result.data.kpi.item)).not.toContain('trend')
    expect(result.data.kpi.item.money_by_currency).toHaveLength(1)
  })

  it('reads a real recommendation, risk alert and audit entry through untouched', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(
      response(200, {
        authorized: true,
        recommendation: {
          item: {
            action_id: 'a1',
            workspace_id: 'workspace-1',
            project_id: 'project-1',
            action_type: 'publication.publish',
            intent: 'Опубликовать вечерний ролик',
            status: 'needs_approval',
            risk_score: 42,
            policy_decision: {},
            created_at: '2026-08-10T09:00:00Z',
          },
        },
        risk_alerts: {
          items: [
            {
              id: 'alert-1',
              workspace_id: 'workspace-1',
              project_id: 'project-1',
              severity: 'critical',
              kind: 'auth_failure',
              category: 'auth_failure',
              message: 'Аккаунт потерял авторизацию',
              status: 'open',
              uncertainty: [],
              occurred_at: '2026-08-10T08:00:00Z',
            },
          ],
        },
        decision_audit: {
          items: [
            {
              id: 'event-1',
              workspace_id: 'workspace-1',
              project_id: 'project-1',
              event_type: 'action.approved',
              actor_type: 'operator',
              actor_id: 'owner-1',
              explanation: 'Одобрено вручную',
              occurred_at: '2026-08-10T07:00:00Z',
            },
          ],
        },
        kpi: { reason_code: 'canonical_kpi_model_unavailable' },
        evidence: { reason_code: 'canonical_evidence_model_unavailable' },
      }),
    )
    const result = await createCanonicalClient({ fetchImpl }).projectToday(SCOPE)
    expect(result.state).toBe(DataState.READY)
    expect(result.data.recommendation.item.intent).toBe('Опубликовать вечерний ролик')
    expect(result.data.risk_alerts.items[0].kind).toBe('auth_failure')
    expect(result.data.decision_audit.items[0].event_type).toBe('action.approved')
  })
})

describe('project action decision (approve/revise/reject, PR #141/#142 contract)', () => {
  const DECISION_SCOPE = {
    workspaceId: 'workspace-1',
    projectId: 'project-1',
    actionId: 'action-1',
    reason: 'operator note',
    idempotencyKey: 'today-recommendation-approve-action-1',
  }

  function decisionResponse(status) {
    return {
      action_id: 'action-1',
      workspace_id: 'workspace-1',
      project_id: 'project-1',
      status,
      previous_status: 'needs_approval',
      decided_by_auth_user_id: 'user-1',
      decided_at: '2026-08-11T09:00:00Z',
      reason: 'operator note',
      replayed: false,
    }
  }

  it('builds the exact project-scoped decision route for each verb and escapes every identifier', async () => {
    for (const [decision, verb] of [['approve', 'approve'], ['revise', 'revise'], ['reject', 'reject']]) {
      const fetchImpl = vi.fn().mockResolvedValue(response(200, decisionResponse(verb)))
      await createCanonicalClient({ fetchImpl }).decideProjectAction({
        ...DECISION_SCOPE,
        workspaceId: 'a/../b',
        projectId: 'p&x',
        actionId: 'act/1',
        decision,
      })
      expect(fetchImpl.mock.calls[0][0]).toBe(
        `/api/v1/workspaces/a%2F..%2Fb/projects/p%26x/actions/act%2F1/${verb}`,
      )
    }
  })

  it('never calls the legacy control-surfaces mutations route', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, decisionResponse('approved')))
    await createCanonicalClient({ fetchImpl }).decideProjectAction({ ...DECISION_SCOPE, decision: 'approve' })
    expect(fetchImpl.mock.calls[0][0]).not.toContain('control-surfaces')
  })

  it('uses only the session cookie (BFF boundary): same-origin credentials, no Authorization header', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, decisionResponse('approved')))
    await createCanonicalClient({ fetchImpl }).decideProjectAction({ ...DECISION_SCOPE, decision: 'approve' })
    const [, init] = fetchImpl.mock.calls[0]
    expect(init.credentials).toBe('same-origin')
    expect(Object.keys(init.headers)).not.toContain('Authorization')
    expect(JSON.stringify(init.headers)).not.toMatch(/bearer|apikey/i)
  })

  it('sends the idempotency key as a header, not a body field, and always states expected_status explicitly', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, decisionResponse('approved')))
    await createCanonicalClient({ fetchImpl }).decideProjectAction({ ...DECISION_SCOPE, decision: 'approve' })
    const [, init] = fetchImpl.mock.calls[0]
    expect(init.headers['Idempotency-Key']).toBe('today-recommendation-approve-action-1')
    const body = JSON.parse(init.body)
    expect(body).toEqual({ expected_status: 'needs_approval', reason: 'operator note' })
  })

  it('requires workspace, project and action scope', async () => {
    const client = createCanonicalClient({ fetchImpl: vi.fn() })
    await expect(
      client.decideProjectAction({ ...DECISION_SCOPE, workspaceId: '', decision: 'approve' }),
    ).rejects.toBeInstanceOf(CanonicalClientError)
    await expect(
      client.decideProjectAction({ ...DECISION_SCOPE, actionId: '', decision: 'approve' }),
    ).rejects.toBeInstanceOf(CanonicalClientError)
  })

  it('rejects a decision outside approve/revise/reject without a request', async () => {
    const fetchImpl = vi.fn()
    await expect(
      createCanonicalClient({ fetchImpl }).decideProjectAction({ ...DECISION_SCOPE, decision: 'delete' }),
    ).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('rejects an empty or blank reason without a request -- never a fabricated replacement payload', async () => {
    const fetchImpl = vi.fn()
    await expect(
      createCanonicalClient({ fetchImpl }).decideProjectAction({ ...DECISION_SCOPE, decision: 'revise', reason: '   ' }),
    ).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('rejects an idempotency key outside the server-declared 8-200 bound', async () => {
    const fetchImpl = vi.fn()
    await expect(
      createCanonicalClient({ fetchImpl }).decideProjectAction({ ...DECISION_SCOPE, decision: 'approve', idempotencyKey: 'short' }),
    ).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('passes a successful decision through with its typed status and replayed flag intact', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, decisionResponse('revision_requested')))
    const result = await createCanonicalClient({ fetchImpl }).decideProjectAction({ ...DECISION_SCOPE, decision: 'revise' })
    expect(result.state).toBe(DataState.READY)
    expect(result.data.status).toBe('revision_requested')
    expect(result.data.replayed).toBe(false)
  })

  it('reports a stale/already-decided action (409) as partial, carrying the server reason', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(409, { error: { code: 'action_status_changed', message: 'stale' } }))
    const result = await createCanonicalClient({ fetchImpl }).decideProjectAction({ ...DECISION_SCOPE, decision: 'approve' })
    expect(result.state).toBe(DataState.PARTIAL)
  })

  it('reports a missing session (401) as unavailable, not a false success', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(401, { error: { code: 'session_required' } }))
    const result = await createCanonicalClient({ fetchImpl }).decideProjectAction({ ...DECISION_SCOPE, decision: 'approve' })
    expect(result.state).toBe(DataState.UNAVAILABLE)
  })

  it('reports a role the identity lacks (403) as unavailable, not a false success', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(403, { error: { code: 'workspace_role_forbidden' } }))
    const result = await createCanonicalClient({ fetchImpl }).decideProjectAction({ ...DECISION_SCOPE, decision: 'approve' })
    expect(result.state).toBe(DataState.UNAVAILABLE)
  })

  it('reports an action outside this project scope (404) as empty, not a false success', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(404, { error: { code: 'action_not_found' } }))
    const result = await createCanonicalClient({ fetchImpl }).decideProjectAction({ ...DECISION_SCOPE, decision: 'approve' })
    expect(result.state).toBe(DataState.EMPTY)
  })

  it('marks a genuine repeat click as replayed rather than a second decision', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { ...decisionResponse('approved'), replayed: true }))
    const result = await createCanonicalClient({ fetchImpl }).decideProjectAction({ ...DECISION_SCOPE, decision: 'approve' })
    expect(result.state).toBe(DataState.READY)
    expect(result.data.replayed).toBe(true)
  })
})

describe('create project (owner-only canonical project creation, `routers/domain.py::create_project`)', () => {
  const CREATE_SCOPE = {
    workspaceId: 'workspace-1',
    name: 'Запуск в РФ',
    goal: 'Расти в рынке РФ',
    primaryKpi: 'Выручка',
    conversionEvents: 'лид, покупка',
    idempotencyKey: 'project-create-1234567',
  }

  function creationResponse() {
    return { status: 'ok', resource_type: 'project', resource_id: 'project-1', workspace_id: 'workspace-1', version: 1 }
  }

  it('posts to the workspace-scoped projects route with the idempotency key as a header', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, creationResponse()))
    await createCanonicalClient({ fetchImpl }).createProject(CREATE_SCOPE)
    const [url, init] = fetchImpl.mock.calls[0]
    expect(url).toBe('/api/v1/workspaces/workspace-1/projects')
    expect(init.headers['Idempotency-Key']).toBe('project-create-1234567')
  })

  it('transliterates and normalizes free-text Russian input into the server\'s pattern-constrained fields', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, creationResponse()))
    await createCanonicalClient({ fetchImpl }).createProject(CREATE_SCOPE)
    const body = JSON.parse(fetchImpl.mock.calls[0][1].body)
    expect(body.slug).toMatch(/^[a-z0-9][a-z0-9-]{1,78}[a-z0-9]$/)
    expect(body.name).toBe('Запуск в РФ')
    expect(body.initial_policy.primary_kpi).toMatch(/^[a-z][a-z0-9_.-]{1,79}$/)
    expect(body.initial_policy.goal).toBe('Расти в рынке РФ')
    expect(body.initial_policy.conversion_events).toHaveLength(2)
    for (const event of body.initial_policy.conversion_events) {
      expect(event).toMatch(/^[A-Z][A-Z0-9_]{1,99}$/)
    }
    expect(body.policy_reason).toBe('Initial project policy')
  })

  it('omits description entirely rather than sending an empty string', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, creationResponse()))
    await createCanonicalClient({ fetchImpl }).createProject({ ...CREATE_SCOPE, description: '   ' })
    const body = JSON.parse(fetchImpl.mock.calls[0][1].body)
    expect(body.description).toBeNull()
  })

  it('requires only a workspace and a name -- the one thing a first-time operator actually has', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    await expect(client.createProject({ ...CREATE_SCOPE, workspaceId: '' })).rejects.toBeInstanceOf(CanonicalClientError)
    await expect(client.createProject({ ...CREATE_SCOPE, name: '  ' })).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('defaults goal, primary KPI and conversion events instead of blocking on fields a new project has no answer for yet', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, creationResponse()))
    await createCanonicalClient({ fetchImpl }).createProject({
      workspaceId: 'workspace-1', name: 'Запуск в РФ', idempotencyKey: 'project-create-1234567',
      // goal / primaryKpi / conversionEvents deliberately omitted
    })
    const body = JSON.parse(fetchImpl.mock.calls[0][1].body)
    expect(body.initial_policy.goal).toBe('Запуск в РФ')
    expect(body.initial_policy.primary_kpi).toBe('revenue')
    expect(body.initial_policy.conversion_events).toEqual(['LEAD'])
  })

  it('also defaults conversion events that normalize to nothing (e.g. only punctuation)', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, creationResponse()))
    await createCanonicalClient({ fetchImpl }).createProject({ ...CREATE_SCOPE, conversionEvents: ' , ,,' })
    const body = JSON.parse(fetchImpl.mock.calls[0][1].body)
    expect(body.initial_policy.conversion_events).toEqual(['LEAD'])
  })

  it('rejects an idempotency key outside the server-declared 8-200 bound', async () => {
    const fetchImpl = vi.fn()
    await expect(
      createCanonicalClient({ fetchImpl }).createProject({ ...CREATE_SCOPE, idempotencyKey: 'short' }),
    ).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('passes a successful creation through with its resource id intact', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, creationResponse()))
    const result = await createCanonicalClient({ fetchImpl }).createProject(CREATE_SCOPE)
    expect(result.state).toBe(DataState.READY)
    expect(result.data.resource_id).toBe('project-1')
  })

  it('reports a replayed idempotency key with a different payload (409) as partial', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(409, { error: { code: 'idempotency_conflict' } }))
    const result = await createCanonicalClient({ fetchImpl }).createProject(CREATE_SCOPE)
    expect(result.state).toBe(DataState.PARTIAL)
  })

  it('reports a caller without write access (403) as unavailable, not a false success', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(403, { error: { code: 'workspace_role_forbidden' } }))
    const result = await createCanonicalClient({ fetchImpl }).createProject(CREATE_SCOPE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
  })
})

describe('canonical media dispatch (caption/TTS/stock video/uniqualize/delete/cleanup, PR #147 contract)', () => {
  const MEDIA_SCOPE = { workspaceId: 'workspace-1', projectId: 'project-1', idempotencyKey: 'media-key-12345' }

  function successBody(route, extra = {}) {
    return {
      route,
      status: 'accepted',
      workspace_id: 'workspace-1',
      project_id: 'project-1',
      subproject_id: 'sub-1',
      idempotency_key: 'media-key-12345',
      result: { ok: true },
      ...extra,
    }
  }

  const MEDIA_METHODS = [
    {
      name: 'mediaCaption',
      action: 'caption',
      call: (client, overrides = {}) => client.mediaCaption({ ...MEDIA_SCOPE, subprojectId: 'sub-1', text: 'hello', ...overrides }),
      expectedBody: { subproject_id: 'sub-1', text: 'hello' },
    },
    {
      name: 'mediaTts',
      action: 'tts',
      call: (client, overrides = {}) => client.mediaTts({ ...MEDIA_SCOPE, subprojectId: 'sub-1', text: 'hello', ...overrides }),
      expectedBody: { subproject_id: 'sub-1', text: 'hello' },
    },
    {
      name: 'mediaVideoStock',
      action: 'video/stock',
      call: (client, overrides = {}) =>
        client.mediaVideoStock({ ...MEDIA_SCOPE, subprojectId: 'sub-1', blueprintId: 'bp-1', prompt: 'a cat', ...overrides }),
      expectedBody: {
        subproject_id: 'sub-1',
        blueprint_id: 'bp-1',
        prompt: 'a cat',
        width: 1920,
        height: 1080,
        duration_ms: 10000,
        output_format: 'mp4',
        model_profile: 'default',
        operation: 'text-to-video',
        frame_rate: 30,
        input_artifact_refs: [],
        parameters: [],
      },
    },
    {
      name: 'mediaVideoUniqualize',
      action: 'video/uniqualize',
      call: (client, overrides = {}) =>
        client.mediaVideoUniqualize({
          ...MEDIA_SCOPE,
          subprojectId: 'sub-1',
          source: { artifactId: 'artifact-1', stage: 'master', contentHash: 'a'.repeat(64), payload: 'payload', provenance: ['core'] },
          accountIds: ['account-a'],
          ...overrides,
        }),
      expectedBody: {
        subproject_id: 'sub-1',
        source: { artifact_id: 'artifact-1', stage: 'master', content_hash: 'a'.repeat(64), payload: 'payload', provenance: ['core'] },
        account_ids: ['account-a'],
      },
    },
    {
      name: 'mediaVideoDelete',
      action: 'video/delete',
      call: (client, overrides = {}) => client.mediaVideoDelete({ ...MEDIA_SCOPE, subprojectId: 'sub-1', storageRef: 'storage://x', ...overrides }),
      expectedBody: { subproject_id: 'sub-1', storage_ref: 'storage://x' },
    },
    {
      name: 'mediaVideoCleanupExpired',
      action: 'video/cleanup-expired',
      call: (client, overrides = {}) =>
        client.mediaVideoCleanupExpired({ ...MEDIA_SCOPE, subprojectId: 'sub-1', storageRefs: ['storage://x'], ...overrides }),
      expectedBody: { subproject_id: 'sub-1', storage_refs: ['storage://x'] },
    },
  ]

  describe.each(MEDIA_METHODS)('$name', ({ action, call, expectedBody }) => {
    it('builds the exact project-scoped media route and escapes both identifiers', async () => {
      const fetchImpl = vi.fn().mockResolvedValue(response(200, successBody(`/${action}`)))
      const client = createCanonicalClient({ fetchImpl })
      await call(client, { workspaceId: 'a/../b', projectId: 'p&x' })
      expect(fetchImpl.mock.calls[0][0]).toBe(`/api/v1/workspaces/a%2F..%2Fb/projects/p%26x/media/${action}`)
    })

    it('never reaches a legacy control-surfaces route -- exactly one request, to the canonical media path', async () => {
      const fetchImpl = vi.fn().mockResolvedValue(response(200, successBody(`/${action}`)))
      const client = createCanonicalClient({ fetchImpl })
      await call(client)
      expect(fetchImpl).toHaveBeenCalledTimes(1)
      const [url] = fetchImpl.mock.calls[0]
      expect(url).toContain('/media/')
      expect(url).not.toContain('control-surfaces')
    })

    it('sends the exact typed body the server contract expects', async () => {
      const fetchImpl = vi.fn().mockResolvedValue(response(200, successBody(`/${action}`)))
      const client = createCanonicalClient({ fetchImpl })
      await call(client)
      const [, init] = fetchImpl.mock.calls[0]
      expect(JSON.parse(init.body)).toEqual(expectedBody)
    })

    it('sends the idempotency key as a header (BFF boundary: same-origin credentials, no Authorization header)', async () => {
      const fetchImpl = vi.fn().mockResolvedValue(response(200, successBody(`/${action}`)))
      const client = createCanonicalClient({ fetchImpl })
      await call(client)
      const [, init] = fetchImpl.mock.calls[0]
      expect(init.method).toBe('POST')
      expect(init.headers['Idempotency-Key']).toBe('media-key-12345')
      expect(init.credentials).toBe('same-origin')
      expect(Object.keys(init.headers)).not.toContain('Authorization')
      expect(JSON.stringify(init.headers)).not.toMatch(/bearer|apikey/i)
    })

    it('rejects an idempotency key outside the server-declared 8-200 bound without a request', async () => {
      const fetchImpl = vi.fn()
      const client = createCanonicalClient({ fetchImpl })
      await expect(call(client, { idempotencyKey: 'short' })).rejects.toBeInstanceOf(CanonicalClientError)
      expect(fetchImpl).not.toHaveBeenCalled()
    })

    it('requires workspace and project scope without a request', async () => {
      const fetchImpl = vi.fn()
      const client = createCanonicalClient({ fetchImpl })
      await expect(call(client, { workspaceId: '' })).rejects.toBeInstanceOf(CanonicalClientError)
      await expect(call(client, { projectId: '' })).rejects.toBeInstanceOf(CanonicalClientError)
      expect(fetchImpl).not.toHaveBeenCalled()
    })

    it('passes a successful dispatch through with its typed response intact', async () => {
      const fetchImpl = vi.fn().mockResolvedValue(response(200, successBody(`/${action}`, { status: 'completed' })))
      const client = createCanonicalClient({ fetchImpl })
      const result = await call(client)
      expect(result.state).toBe(DataState.READY)
      expect(result.data.route).toBe(`/${action}`)
      expect(result.data.status).toBe('completed')
      expect(result.data.idempotency_key).toBe('media-key-12345')
    })
  })

  it('mediaCaption rejects an empty subproject or empty text without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    await expect(client.mediaCaption({ ...MEDIA_SCOPE, subprojectId: '  ', text: 'hello' })).rejects.toBeInstanceOf(CanonicalClientError)
    await expect(client.mediaCaption({ ...MEDIA_SCOPE, subprojectId: 'sub-1', text: '' })).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('mediaVideoStock rejects a missing blueprint or prompt without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    await expect(
      client.mediaVideoStock({ ...MEDIA_SCOPE, subprojectId: 'sub-1', blueprintId: '', prompt: 'a cat' }),
    ).rejects.toBeInstanceOf(CanonicalClientError)
    await expect(
      client.mediaVideoStock({ ...MEDIA_SCOPE, subprojectId: 'sub-1', blueprintId: 'bp-1', prompt: '' }),
    ).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('mediaVideoUniqualize rejects an invalid stage, a malformed content hash, or no target accounts without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    const base = { ...MEDIA_SCOPE, subprojectId: 'sub-1', accountIds: ['account-a'] }
    await expect(
      client.mediaVideoUniqualize({
        ...base,
        source: { artifactId: 'artifact-1', stage: 'not-a-real-stage', contentHash: 'a'.repeat(64), payload: 'payload' },
      }),
    ).rejects.toBeInstanceOf(CanonicalClientError)
    await expect(
      client.mediaVideoUniqualize({
        ...base,
        source: { artifactId: 'artifact-1', stage: 'master', contentHash: 'not-hex', payload: 'payload' },
      }),
    ).rejects.toBeInstanceOf(CanonicalClientError)
    await expect(
      client.mediaVideoUniqualize({
        ...base,
        accountIds: [],
        source: { artifactId: 'artifact-1', stage: 'master', contentHash: 'a'.repeat(64), payload: 'payload' },
      }),
    ).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('mediaVideoCleanupExpired rejects an empty storage-ref list without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    await expect(client.mediaVideoCleanupExpired({ ...MEDIA_SCOPE, subprojectId: 'sub-1', storageRefs: [] })).rejects.toBeInstanceOf(
      CanonicalClientError,
    )
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  describe('shared media outcome mapping (one representative call; the state/reason logic is common transport code)', () => {
    function caption(fetchImpl) {
      return createCanonicalClient({ fetchImpl }).mediaCaption({ ...MEDIA_SCOPE, subprojectId: 'sub-1', text: 'hello' })
    }

    it('reports a 503 provider_unavailable as unavailable -- the media provider itself is not configured or failed', async () => {
      const fetchImpl = vi.fn().mockResolvedValue(response(503, { error: { code: 'provider_unavailable' } }))
      const result = await caption(fetchImpl)
      expect(result.state).toBe(DataState.UNAVAILABLE)
      expect(result.reason).toBe('provider_unavailable')
    })

    it('reports a 503 project_scope_unavailable as unavailable, distinguishable from provider_unavailable only by reason', async () => {
      const fetchImpl = vi.fn().mockResolvedValue(response(503, { error: { code: 'project_scope_unavailable' } }))
      const result = await caption(fetchImpl)
      expect(result.state).toBe(DataState.UNAVAILABLE)
      expect(result.reason).toBe('project_scope_unavailable')
    })

    it('reports a missing session (401) as unavailable -- access, not provider', async () => {
      const fetchImpl = vi.fn().mockResolvedValue(response(401, { error: { code: 'session_required' } }))
      const result = await caption(fetchImpl)
      expect(result.state).toBe(DataState.UNAVAILABLE)
      expect(result.reason).toBe('session_required')
    })

    it('reports a denied write role (403) as unavailable', async () => {
      const fetchImpl = vi.fn().mockResolvedValue(response(403, { error: { code: 'workspace_write_denied' } }))
      const result = await caption(fetchImpl)
      expect(result.state).toBe(DataState.UNAVAILABLE)
      expect(result.reason).toBe('workspace_write_denied')
    })

    it('remaps a project/flag not-found (404) to unavailable -- a write dispatch has no benign empty result', async () => {
      const fetchImpl = vi.fn().mockResolvedValue(response(404, { error: { code: 'project_scope_not_found' } }))
      const result = await caption(fetchImpl)
      expect(result.state).toBe(DataState.UNAVAILABLE)
      expect(result.reason).toBe('project_scope_not_found')
    })

    it('also remaps a disabled content_v3 flag (404) to unavailable', async () => {
      const fetchImpl = vi.fn().mockResolvedValue(response(404, { error: { code: 'content_v3_disabled' } }))
      const result = await caption(fetchImpl)
      expect(result.state).toBe(DataState.UNAVAILABLE)
      expect(result.reason).toBe('content_v3_disabled')
    })

    it('reports a duplicate job (409) as partial -- already recorded, not a fresh success and not a hard failure', async () => {
      const fetchImpl = vi.fn().mockResolvedValue(response(409, { error: { code: 'duplicate_job' } }))
      const result = await caption(fetchImpl)
      expect(result.state).toBe(DataState.PARTIAL)
      expect(result.reason).toBe('duplicate_job')
    })

    it('reports a request-validation failure (422) as error, carrying the server\'s own content-error code', async () => {
      const fetchImpl = vi.fn().mockResolvedValue(response(422, { error: { code: 'invalid_artifact' } }))
      const result = await caption(fetchImpl)
      expect(result.state).toBe(DataState.ERROR)
      expect(result.reason).toBe('invalid_artifact')
    })

    it('reports a malformed (non-object) success body as a genuine failure, not a false success', async () => {
      const fetchImpl = vi.fn().mockResolvedValue(response(200, ['not', 'an', 'object']))
      const result = await caption(fetchImpl)
      expect(result.state).toBe(DataState.ERROR)
      expect(result.reason).toBe('malformed_response')
    })

    it('reports an unexpected status as a genuine, unclassified failure', async () => {
      const fetchImpl = vi.fn().mockResolvedValue(response(500, { error: { code: 'internal_error' } }))
      const result = await caption(fetchImpl)
      expect(result.state).toBe(DataState.ERROR)
    })

    it('reports an unreachable network as unavailable, not as a plausible result to retry blindly', async () => {
      const fetchImpl = vi.fn().mockRejectedValue(new Error('offline'))
      const result = await caption(fetchImpl)
      expect(result.state).toBe(DataState.UNAVAILABLE)
      expect(result.reason).toBe('network_unreachable')
    })
  })
})

describe('media operations registry: list (PR #151 contract)', () => {
  const SCOPE = { workspaceId: 'workspace-1', projectId: 'project-1' }

  function operationItem(overrides = {}) {
    return {
      operation_id: 'op-1',
      operation_type: 'caption',
      status: 'succeeded',
      workspace_id: 'workspace-1',
      project_id: 'project-1',
      subproject_id: 'sub-1',
      idempotency_key: 'media-key-1',
      provider: null,
      result: { text_ref: 'ref' },
      error: null,
      lineage: null,
      audit: { actor_id: 'user-1', occurred_at: '2026-08-11T00:00:00Z', source: 'media_operations.created_by', security_event_linked: false },
      attempts_count: 1,
      attempts: [],
      created_at: '2026-08-11T00:00:00Z',
      updated_at: '2026-08-11T00:05:00Z',
      completed_at: '2026-08-11T00:05:00Z',
      ...overrides,
    }
  }

  it('escapes both identifiers and sends the limit as a query parameter', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(
      response(200, { status: 'empty', workspace_id: 'workspace-1', project_id: 'project-1', items: [], freshness: { complete: true } }),
    )
    await createCanonicalClient({ fetchImpl }).mediaOperations({ workspaceId: 'a/../b', projectId: 'p&x', limit: 10 })
    expect(fetchImpl.mock.calls[0][0]).toBe('/api/v1/workspaces/a%2F..%2Fb/projects/p%26x/media-operations?limit=10')
  })

  it('never reaches a legacy or dispatch route -- exactly one GET to media-operations', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(
      response(200, { status: 'empty', workspace_id: 'workspace-1', project_id: 'project-1', items: [], freshness: { complete: true } }),
    )
    await createCanonicalClient({ fetchImpl }).mediaOperations(SCOPE)
    expect(fetchImpl).toHaveBeenCalledTimes(1)
    const [url, init] = fetchImpl.mock.calls[0]
    expect(url).toContain('/media-operations')
    expect(url).not.toContain('/media/')
    expect(url).not.toContain('control-surfaces')
    expect(init.method === 'GET' || init.method === undefined).toBe(true)
    expect(init.credentials).toBe('same-origin')
    expect(Object.keys(init.headers)).not.toContain('Authorization')
  })

  it('requires workspace and project scope without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    await expect(client.mediaOperations({ workspaceId: '', projectId: 'project-1' })).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('rejects a limit outside the server-declared 1-100 bound without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    await expect(client.mediaOperations({ ...SCOPE, limit: 0 })).rejects.toBeInstanceOf(CanonicalClientError)
    await expect(client.mediaOperations({ ...SCOPE, limit: 101 })).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('reports a genuinely empty project as empty, with no items', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(
      response(200, { status: 'empty', workspace_id: 'workspace-1', project_id: 'project-1', items: [], freshness: { complete: true } }),
    )
    const result = await createCanonicalClient({ fetchImpl }).mediaOperations(SCOPE)
    expect(result.state).toBe(DataState.EMPTY)
    expect(result.data.items).toEqual([])
  })

  it('passes real operations through untouched on ready, including attempts', async () => {
    const item = operationItem({ attempts_count: 2, attempts: [{ attempt_id: 'a1', attempt_no: 1, status: 'failed', started_at: 't1', ended_at: 't2', error_code: 'provider_unavailable', error_summary: 'down' }] })
    const fetchImpl = vi.fn().mockResolvedValue(
      response(200, { status: 'ready', workspace_id: 'workspace-1', project_id: 'project-1', items: [item], freshness: { complete: true } }),
    )
    const result = await createCanonicalClient({ fetchImpl }).mediaOperations(SCOPE)
    expect(result.state).toBe(DataState.READY)
    expect(result.data.items).toHaveLength(1)
    expect(result.data.items[0].attempts_count).toBe(2)
    expect(result.data.items[0].attempts[0].status).toBe('failed')
  })

  it('reports a capped list as partial, still carrying the returned items', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(
      response(200, {
        status: 'partial', workspace_id: 'workspace-1', project_id: 'project-1',
        items: [operationItem()], freshness: { complete: false, limit: 1 },
      }),
    )
    const result = await createCanonicalClient({ fetchImpl }).mediaOperations({ ...SCOPE, limit: 1 })
    expect(result.state).toBe(DataState.PARTIAL)
    expect(result.data.items).toHaveLength(1)
    expect(result.data.freshness).toEqual({ complete: false, limit: 1 })
  })

  it('reports a registry failure as unavailable from the 200 body, not as a false empty result', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(
      response(200, {
        status: 'unavailable', workspace_id: 'workspace-1', project_id: 'project-1',
        items: [], unavailable_reason: 'media_registry_unavailable', freshness: { complete: false },
      }),
    )
    const result = await createCanonicalClient({ fetchImpl }).mediaOperations(SCOPE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('media_registry_unavailable')
  })

  it('reports a denied read (403) as unavailable via the normal HTTP-status path', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(403, { error: { code: 'workspace_write_denied' } }))
    const result = await createCanonicalClient({ fetchImpl }).mediaOperations(SCOPE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('workspace_write_denied')
  })
})

describe('media operations registry: detail (PR #151 contract)', () => {
  const SCOPE = { workspaceId: 'workspace-1', projectId: 'project-1', operationId: 'op-1' }

  it('escapes all three identifiers in the detail route', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { operation_id: 'op-1', operation_type: 'caption', status: 'succeeded', workspace_id: 'w', project_id: 'p', subproject_id: 's', idempotency_key: 'k', audit: {}, attempts_count: 0, attempts: [], created_at: 't', updated_at: 't' }))
    await createCanonicalClient({ fetchImpl }).mediaOperation({ workspaceId: 'a/../b', projectId: 'p&x', operationId: 'op/1' })
    expect(fetchImpl.mock.calls[0][0]).toBe('/api/v1/workspaces/a%2F..%2Fb/projects/p%26x/media-operations/op%2F1')
  })

  it('never reaches a legacy or dispatch route', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { operation_id: 'op-1', operation_type: 'caption', status: 'succeeded', workspace_id: 'w', project_id: 'p', subproject_id: 's', idempotency_key: 'k', audit: {}, attempts_count: 0, attempts: [], created_at: 't', updated_at: 't' }))
    await createCanonicalClient({ fetchImpl }).mediaOperation(SCOPE)
    const [url] = fetchImpl.mock.calls[0]
    expect(url).toContain('/media-operations/')
    expect(url).not.toContain('/media/')
    expect(url).not.toContain('control-surfaces')
  })

  it('requires workspace, project and operation scope without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    await expect(client.mediaOperation({ ...SCOPE, operationId: '' })).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('passes a real operation detail through untouched, including its attempts', async () => {
    const body = {
      operation_id: 'op-1', operation_type: 'caption', status: 'succeeded',
      workspace_id: 'workspace-1', project_id: 'project-1', subproject_id: 'sub-1', idempotency_key: 'media-key-1',
      audit: { actor_id: 'user-1', occurred_at: 't', source: 'x', security_event_linked: false },
      attempts_count: 1,
      attempts: [{ attempt_id: 'a1', attempt_no: 1, status: 'succeeded', started_at: 't1', ended_at: 't2', error_code: null, error_summary: null }],
      created_at: 't', updated_at: 't', completed_at: 't',
    }
    const fetchImpl = vi.fn().mockResolvedValue(response(200, body))
    const result = await createCanonicalClient({ fetchImpl }).mediaOperation(SCOPE)
    expect(result.state).toBe(DataState.READY)
    expect(result.data.attempts_count).toBe(1)
    expect(result.data.attempts[0].attempt_id).toBe('a1')
  })

  it('reports a genuinely missing or cross-project operation (404) as empty', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(404, { error: { code: 'media_operation_not_found' } }))
    const result = await createCanonicalClient({ fetchImpl }).mediaOperation(SCOPE)
    expect(result.state).toBe(DataState.EMPTY)
    expect(result.reason).toBe('media_operation_not_found')
  })

  it('reports a registry failure (503) as unavailable', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(503, { error: { code: 'media_registry_unavailable' } }))
    const result = await createCanonicalClient({ fetchImpl }).mediaOperation(SCOPE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('media_registry_unavailable')
  })
})

describe('publication calendar: list (Publication Calendar Core, PR #155 contract)', () => {
  const SCOPE = { workspaceId: 'workspace-1', projectId: 'project-1' }

  function masterItem(overrides = {}) {
    return {
      entry_id: 'entry-1',
      entry_kind: 'master',
      data: {
        master_entry_id: null,
        account_id: null,
        content_lineage: { ref: 'platform_variant:1' },
        state: 'approved',
        scheduled_at_utc: '2026-08-11T09:00:00+00:00',
        timezone: 'Europe/Moscow',
        local_datetime: '2026-08-11T12:00:00',
        owner_moscow_datetime: '2026-08-11T12:00:00',
        dst_resolution: 'not_applicable',
        approval: { approval_id: 'appr-1', actor: 'owner', occurred_at: '2026-08-11T08:00:00Z', policy_version: null },
        publication: { platform_post_id: null, published_at: null },
        audit: { created_at: '2026-08-11T07:00:00Z', updated_at: '2026-08-11T08:00:00Z', last_actor: 'owner' },
        media_operation: null,
        error_code: null,
      },
      ...overrides,
    }
  }

  it('escapes both identifiers and sends the limit as a query parameter, on a route distinct from the legacy calendar path', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(
      response(200, { status: 'empty', workspace_id: 'workspace-1', project_id: 'project-1', items: [], freshness: { complete: true } }),
    )
    await createCanonicalClient({ fetchImpl }).publicationCalendar({ workspaceId: 'a/../b', projectId: 'p&x', limit: 10 })
    const [url] = fetchImpl.mock.calls[0]
    expect(url).toBe('/api/v1/workspaces/a%2F..%2Fb/projects/p%26x/publication-calendar?limit=10')
    expect(url).not.toContain('control-surfaces')
  })

  it('requires workspace and project scope without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    await expect(client.publicationCalendar({ workspaceId: '', projectId: 'project-1' })).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('rejects a limit outside the server-declared 1-500 bound without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    await expect(client.publicationCalendar({ ...SCOPE, limit: 0 })).rejects.toBeInstanceOf(CanonicalClientError)
    await expect(client.publicationCalendar({ ...SCOPE, limit: 501 })).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('reports a genuinely empty project as empty, with no items', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(
      response(200, { status: 'empty', workspace_id: 'workspace-1', project_id: 'project-1', items: [], freshness: { complete: true } }),
    )
    const result = await createCanonicalClient({ fetchImpl }).publicationCalendar(SCOPE)
    expect(result.state).toBe(DataState.EMPTY)
    expect(result.data.items).toEqual([])
  })

  it('passes real master and edition entries through untouched on ready, in their real nested {entry_id, entry_kind, data} shape', async () => {
    const item = masterItem()
    const fetchImpl = vi.fn().mockResolvedValue(
      response(200, { status: 'ready', workspace_id: 'workspace-1', project_id: 'project-1', items: [item], freshness: { complete: true } }),
    )
    const result = await createCanonicalClient({ fetchImpl }).publicationCalendar(SCOPE)
    expect(result.state).toBe(DataState.READY)
    expect(result.data.items).toHaveLength(1)
    expect(result.data.items[0].entry_kind).toBe('master')
    expect(result.data.items[0].data.owner_moscow_datetime).toBe('2026-08-11T12:00:00')
  })

  it('reports a capped list as partial, still carrying the returned items', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(
      response(200, {
        status: 'partial', workspace_id: 'workspace-1', project_id: 'project-1',
        items: [masterItem()], freshness: { complete: false, limit: 1 },
      }),
    )
    const result = await createCanonicalClient({ fetchImpl }).publicationCalendar({ ...SCOPE, limit: 1 })
    expect(result.state).toBe(DataState.PARTIAL)
    expect(result.data.items).toHaveLength(1)
  })

  it('reports a registry failure as unavailable from a populated 200-body "unavailable" value, not as a false empty result', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(
      response(200, {
        status: 'unavailable', workspace_id: 'workspace-1', project_id: 'project-1',
        items: [], unavailable: { reason: 'publication_calendar_unavailable' }, freshness: { complete: false },
      }),
    )
    const result = await createCanonicalClient({ fetchImpl }).publicationCalendar(SCOPE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('publication_calendar_unavailable')
  })

  it('remaps a 404 project-scope guard failure to unavailable, not empty -- a genuinely empty project is the 200-body "empty" case above', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(404, { error: { code: 'project_scope_not_found' } }))
    const result = await createCanonicalClient({ fetchImpl }).publicationCalendar(SCOPE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('project_scope_not_found')
  })

  it('reports a denied read (403) as unavailable via the normal HTTP-status path', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(403, { error: { code: 'workspace_access_denied' } }))
    const result = await createCanonicalClient({ fetchImpl }).publicationCalendar(SCOPE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('workspace_access_denied')
  })
})

describe('publication calendar: create master (Publication Calendar Core, PR #155 contract)', () => {
  const BASE = {
    workspaceId: 'workspace-1',
    projectId: 'project-1',
    masterId: 'master-uuid-1',
    contentLineageRef: 'platform_variant:1',
    desiredLocalAt: '2026-09-01T10:00',
    timezone: 'Europe/Moscow',
    idempotencyKey: 'calendar-master-key-1234',
  }

  it('builds the exact project-scoped masters route and sends the typed snake_case body, including the client-supplied master id', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { id: 'master-uuid-1', state: 'planned', version: 1 }))
    await createCanonicalClient({ fetchImpl }).publicationCalendarCreateMaster({ ...BASE, workspaceId: 'a/../b', projectId: 'p&x' })
    const [url, init] = fetchImpl.mock.calls[0]
    expect(url).toBe('/api/v1/workspaces/a%2F..%2Fb/projects/p%26x/publication-calendar/masters')
    expect(init.method).toBe('POST')
    expect(init.headers['Idempotency-Key']).toBe('calendar-master-key-1234')
    const body = JSON.parse(init.body)
    expect(body).toEqual({
      master_id: 'master-uuid-1',
      content_lineage_ref: 'platform_variant:1',
      desired_local_at: '2026-09-01T10:00',
      timezone: 'Europe/Moscow',
      dst_fold: null,
      subproject_id: null,
      policy_version_id: null,
    })
  })

  it('sends dst_fold and the optional subproject/policy-version fields when supplied', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { id: 'master-uuid-1', state: 'planned', version: 1 }))
    await createCanonicalClient({ fetchImpl }).publicationCalendarCreateMaster({
      ...BASE, dstFold: 1, subprojectId: 'sub-1', policyVersionId: 'policy-1',
    })
    const body = JSON.parse(fetchImpl.mock.calls[0][1].body)
    expect(body.dst_fold).toBe(1)
    expect(body.subproject_id).toBe('sub-1')
    expect(body.policy_version_id).toBe('policy-1')
  })

  it('requires every field the typed contract requires, without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    for (const missing of ['workspaceId', 'projectId', 'masterId', 'contentLineageRef', 'desiredLocalAt', 'timezone', 'idempotencyKey']) {
      const args = { ...BASE }
      delete args[missing]
      await expect(client.publicationCalendarCreateMaster(args)).rejects.toBeInstanceOf(CanonicalClientError)
    }
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('rejects an idempotency key outside the server-declared 8-200 bound without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    await expect(client.publicationCalendarCreateMaster({ ...BASE, idempotencyKey: 'short' })).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('reports a genuine conflict (409 -- idempotency-key reuse or a concurrent race) as PARTIAL, the same shared 409 mapping as every other route', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(409, { error: { code: 'dashboard_data_conflict' } }))
    const result = await createCanonicalClient({ fetchImpl }).publicationCalendarCreateMaster(BASE)
    expect(result.state).toBe(DataState.PARTIAL)
    expect(result.reason).toBe('dashboard_data_conflict')
  })

  it('reports a rejected mutation (422 -- e.g. an invalid IANA timezone) honestly, never as success', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(422, { error: { code: 'dashboard_data_mutation_rejected' } }))
    const result = await createCanonicalClient({ fetchImpl }).publicationCalendarCreateMaster(BASE)
    expect(result.state).toBe(DataState.ERROR)
    expect(result.reason).toBe('dashboard_data_mutation_rejected')
  })

  it('remaps a 404 project-scope guard failure to unavailable', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(404, { error: { code: 'project_scope_not_found' } }))
    const result = await createCanonicalClient({ fetchImpl }).publicationCalendarCreateMaster(BASE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('project_scope_not_found')
  })

  it('reports a denied write (403, viewer role) as unavailable', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(403, { error: { code: 'workspace_write_denied' } }))
    const result = await createCanonicalClient({ fetchImpl }).publicationCalendarCreateMaster(BASE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('workspace_write_denied')
  })
})

describe('publication calendar: create Account Edition override (Publication Calendar Core, PR #155 contract)', () => {
  const BASE = {
    workspaceId: 'workspace-1',
    projectId: 'project-1',
    masterId: 'master-uuid-1',
    editionScheduleId: 'edition-uuid-1',
    accountId: 'account-uuid-1',
    accountEditionId: 'edition-ref-uuid-1',
    contentLineageRef: 'platform_variant:1',
    desiredLocalAt: '2026-09-01T11:00',
    timezone: 'America/New_York',
    idempotencyKey: 'calendar-override-key-1234',
  }

  it('builds the exact project- and master-scoped editions route and sends the typed snake_case body', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { id: 'edition-uuid-1', state: 'planned', version: 1 }))
    await createCanonicalClient({ fetchImpl }).publicationCalendarCreateOverride({ ...BASE, workspaceId: 'a/../b', projectId: 'p&x' })
    const [url, init] = fetchImpl.mock.calls[0]
    expect(url).toBe('/api/v1/workspaces/a%2F..%2Fb/projects/p%26x/publication-calendar/masters/master-uuid-1/editions')
    expect(init.method).toBe('POST')
    expect(init.headers['Idempotency-Key']).toBe('calendar-override-key-1234')
    const body = JSON.parse(init.body)
    expect(body).toEqual({
      edition_schedule_id: 'edition-uuid-1',
      master_id: 'master-uuid-1',
      account_id: 'account-uuid-1',
      account_edition_id: 'edition-ref-uuid-1',
      content_lineage_ref: 'platform_variant:1',
      desired_local_at: '2026-09-01T11:00',
      timezone: 'America/New_York',
      dst_fold: null,
    })
  })

  it('requires every field the typed contract requires, without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    for (const missing of [
      'workspaceId', 'projectId', 'masterId', 'editionScheduleId', 'accountId', 'accountEditionId',
      'contentLineageRef', 'desiredLocalAt', 'timezone', 'idempotencyKey',
    ]) {
      const args = { ...BASE }
      delete args[missing]
      await expect(client.publicationCalendarCreateOverride(args)).rejects.toBeInstanceOf(CanonicalClientError)
    }
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('reports a genuine slot conflict as PARTIAL -- the migration has no dedicated calendar_conflict code, only the gateway generic 409', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(409, { error: { code: 'dashboard_data_conflict' } }))
    const result = await createCanonicalClient({ fetchImpl }).publicationCalendarCreateOverride(BASE)
    expect(result.state).toBe(DataState.PARTIAL)
    expect(result.reason).toBe('dashboard_data_conflict')
  })

  it('reports a rejected mutation (422 -- e.g. an out-of-project account/edition id) honestly, never as success', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(422, { error: { code: 'dashboard_data_mutation_rejected' } }))
    const result = await createCanonicalClient({ fetchImpl }).publicationCalendarCreateOverride(BASE)
    expect(result.state).toBe(DataState.ERROR)
    expect(result.reason).toBe('dashboard_data_mutation_rejected')
  })

  it('remaps a 404 project-scope guard failure to unavailable', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(404, { error: { code: 'project_scope_not_found' } }))
    const result = await createCanonicalClient({ fetchImpl }).publicationCalendarCreateOverride(BASE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('project_scope_not_found')
  })
})

describe('publication calendar: lifecycle transition (PR #158 contract completeness)', () => {
  const BASE = {
    workspaceId: 'workspace-1',
    projectId: 'project-1',
    entryId: 'entry-uuid-1',
    entryKind: 'master',
    targetState: 'approved',
    expectedVersion: 3,
    approvalId: 'approval-uuid-1',
    idempotencyKey: 'calendar-transition-key-1234',
  }

  it('builds the exact project- and entry-scoped transition route and sends the typed snake_case body', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { entry_id: 'entry-uuid-1', state: 'approved', version: 4 }))
    await createCanonicalClient({ fetchImpl }).publicationCalendarTransition({ ...BASE, workspaceId: 'a/../b', projectId: 'p&x' })
    const [url, init] = fetchImpl.mock.calls[0]
    expect(url).toBe('/api/v1/workspaces/a%2F..%2Fb/projects/p%26x/publication-calendar/entry-uuid-1/transition')
    expect(init.method).toBe('POST')
    expect(init.headers['Idempotency-Key']).toBe('calendar-transition-key-1234')
    const body = JSON.parse(init.body)
    expect(body).toEqual({
      expected_version: 3,
      entry_kind: 'master',
      target_state: 'approved',
      approval_id: 'approval-uuid-1',
      confirmed_platform_post_id: null,
      error_code: null,
    })
  })

  it('sends error_code when supplied (target_state "failed")', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { entry_id: 'entry-uuid-1', state: 'failed', version: 4 }))
    await createCanonicalClient({ fetchImpl }).publicationCalendarTransition({
      ...BASE, targetState: 'failed', approvalId: null, errorCode: 'provider_unavailable',
    })
    const body = JSON.parse(fetchImpl.mock.calls[0][1].body)
    expect(body.target_state).toBe('failed')
    expect(body.approval_id).toBeNull()
    expect(body.error_code).toBe('provider_unavailable')
  })

  it('never confirmed_platform_post_id: the field is always null, this client has no way to supply a trusted receipt', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { entry_id: 'entry-uuid-1', state: 'scheduled', version: 4 }))
    await createCanonicalClient({ fetchImpl }).publicationCalendarTransition({ ...BASE, targetState: 'scheduled', approvalId: null })
    const body = JSON.parse(fetchImpl.mock.calls[0][1].body)
    expect(body.confirmed_platform_post_id).toBeNull()
  })

  it('rejects target_state "published" before building any request -- no fetch call at all', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    await expect(client.publicationCalendarTransition({ ...BASE, targetState: 'published' })).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('rejects an unknown target_state without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    await expect(client.publicationCalendarTransition({ ...BASE, targetState: 'archived' })).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('requires a real integer expectedVersion (>= 1), never a guessed or fractional one, without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    await expect(client.publicationCalendarTransition({ ...BASE, expectedVersion: 0 })).rejects.toBeInstanceOf(CanonicalClientError)
    await expect(client.publicationCalendarTransition({ ...BASE, expectedVersion: 1.5 })).rejects.toBeInstanceOf(CanonicalClientError)
    await expect(client.publicationCalendarTransition({ ...BASE, expectedVersion: undefined })).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('requires an approval id when the target state is "approved", without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    await expect(client.publicationCalendarTransition({ ...BASE, targetState: 'approved', approvalId: null })).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('does not require an approval id for scheduled/paused/failed', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(200, { entry_id: 'entry-uuid-1', state: 'paused', version: 4 }))
    await createCanonicalClient({ fetchImpl }).publicationCalendarTransition({ ...BASE, targetState: 'paused', approvalId: null })
    expect(fetchImpl).toHaveBeenCalledTimes(1)
  })

  it('requires entryKind to be exactly "master" or "edition", without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    await expect(client.publicationCalendarTransition({ ...BASE, entryKind: 'other' })).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('rejects an idempotency key outside the server-declared 8-200 bound without a request', async () => {
    const fetchImpl = vi.fn()
    const client = createCanonicalClient({ fetchImpl })
    await expect(client.publicationCalendarTransition({ ...BASE, idempotencyKey: 'short' })).rejects.toBeInstanceOf(CanonicalClientError)
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it('reports a real slot conflict by its exact PR #158 code, mapped to PARTIAL', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(409, { error: { code: 'calendar_slot_conflict' } }))
    const result = await createCanonicalClient({ fetchImpl }).publicationCalendarTransition(BASE)
    expect(result.state).toBe(DataState.PARTIAL)
    expect(result.reason).toBe('calendar_slot_conflict')
  })

  it('reports a real idempotency-key-reuse conflict by its exact PR #158 code, mapped to PARTIAL', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(409, { error: { code: 'calendar_idempotency_conflict' } }))
    const result = await createCanonicalClient({ fetchImpl }).publicationCalendarTransition(BASE)
    expect(result.state).toBe(DataState.PARTIAL)
    expect(result.reason).toBe('calendar_idempotency_conflict')
  })

  it('reports a real stale-version conflict by its exact PR #158 code, mapped to PARTIAL -- the caller must re-read, never resend the same version', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(409, { error: { code: 'calendar_version_stale' } }))
    const result = await createCanonicalClient({ fetchImpl }).publicationCalendarTransition(BASE)
    expect(result.state).toBe(DataState.PARTIAL)
    expect(result.reason).toBe('calendar_version_stale')
  })

  it('reports a genuinely missing entry (404, calendar_entry_not_found) as unavailable, distinct from the scope-guard 404', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(404, { error: { code: 'calendar_entry_not_found' } }))
    const result = await createCanonicalClient({ fetchImpl }).publicationCalendarTransition(BASE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('calendar_entry_not_found')
  })

  it('remaps a 404 project-scope guard failure to unavailable', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(404, { error: { code: 'project_scope_not_found' } }))
    const result = await createCanonicalClient({ fetchImpl }).publicationCalendarTransition(BASE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('project_scope_not_found')
  })

  it('reports a denied write (403, viewer role) as unavailable', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(403, { error: { code: 'workspace_write_denied' } }))
    const result = await createCanonicalClient({ fetchImpl }).publicationCalendarTransition(BASE)
    expect(result.state).toBe(DataState.UNAVAILABLE)
    expect(result.reason).toBe('workspace_write_denied')
  })

  it('reports the server publishing refusal honestly if it were ever reached (defense in depth; this client never sends target_state "published" itself)', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(response(422, { error: { code: 'calendar_platform_receipt_required' } }))
    const result = await createCanonicalClient({ fetchImpl }).publicationCalendarTransition({ ...BASE, targetState: 'paused' })
    expect(result.state).toBe(DataState.ERROR)
    expect(result.reason).toBe('calendar_platform_receipt_required')
  })
})
