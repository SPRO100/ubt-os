import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import {
  agentsHeaders,
  checkHealth,
  getAgentsToken,
  getEnvironmentStatus,
  notifyApiError,
} from './index'

describe('agentsHeaders', () => {
  beforeEach(() => localStorage.clear())

  it('returns no Authorization when token is not set', () => {
    const h = agentsHeaders({ 'Content-Type': 'application/json' })
    expect(h['Content-Type']).toBe('application/json')
    expect(h.Authorization).toBeUndefined()
  })

  it('adds Bearer Authorization when token is set', () => {
    localStorage.setItem('agents_api_token', 'secret123')
    expect(getAgentsToken()).toBe('secret123')
    const h = agentsHeaders()
    expect(h.Authorization).toBe('Bearer secret123')
  })

  it('preserves extra headers alongside the token', () => {
    localStorage.setItem('agents_api_token', 't')
    const h = agentsHeaders({ 'X-Test': '1' })
    expect(h['X-Test']).toBe('1')
    expect(h.Authorization).toBe('Bearer t')
  })
})

describe('notifyApiError', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  it('dispatches a ubt:api-error event with source and message', () => {
    const handler = vi.fn()
    window.addEventListener('ubt:api-error', handler)
    notifyApiError('fetch:accounts', new Error('boom'))
    expect(handler).toHaveBeenCalledTimes(1)
    expect(handler.mock.calls[0][0].detail).toEqual({ source: 'fetch:accounts', message: 'boom' })
    window.removeEventListener('ubt:api-error', handler)
  })

  it('maps AbortError to a timeout message', () => {
    const handler = vi.fn()
    window.addEventListener('ubt:api-error', handler)
    const err = new Error('aborted'); err.name = 'AbortError'
    notifyApiError('count:videos', err)
    expect(handler.mock.calls[0][0].detail.message).toBe('таймаут запроса')
    window.removeEventListener('ubt:api-error', handler)
  })
})

describe('protected diagnostics', () => {
  beforeEach(() => {
    localStorage.clear()
    localStorage.setItem('agents_api_token', 'diagnostic-token')
  })

  afterEach(() => vi.unstubAllGlobals())

  it('authenticates the dependency health request', async () => {
    const json = vi.fn().mockResolvedValue({ supabase: 'ok', redis: 'ok' })
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json })
    vi.stubGlobal('fetch', fetchMock)

    await expect(checkHealth()).resolves.toEqual({ supabase: 'ok', redis: 'ok' })
    expect(fetchMock.mock.calls[0][1].headers.Authorization).toBe('Bearer diagnostic-token')
  })

  it('authenticates the environment status request', async () => {
    const json = vi.fn().mockResolvedValue({ ANTHROPIC_API_KEY: true })
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json })
    vi.stubGlobal('fetch', fetchMock)

    await expect(getEnvironmentStatus()).resolves.toEqual({ ANTHROPIC_API_KEY: true })
    expect(fetchMock.mock.calls[0][1].headers.Authorization).toBe('Bearer diagnostic-token')
  })
})
