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
