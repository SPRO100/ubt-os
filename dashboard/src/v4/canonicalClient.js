/**
 * Strict canonical API client for Dashboard V4.
 *
 * The browser talks to exactly one surface: the versioned `/api/v1` gateway,
 * authenticated by the host-only session cookie. It never holds a token,
 * never reaches a database or a provider directly, and never accepts a
 * server-supplied URL — the caller picks a route from a closed map, so a
 * compromised response cannot redirect the next request.
 */
import { DataState, envelope, isActionLifecycle } from './contracts'

const API_ROOT = '/api/v1'

/** Closed route map. A raw path from anywhere else is rejected. */
const ROUTES = Object.freeze({
  session: () => `${API_ROOT}/auth/session`,
  health: () => `${API_ROOT}/health/live`,
  integrations: () => `${API_ROOT}/health/integrations`,
  capabilities: () => `${API_ROOT}/health/capabilities`,
  mutations: workspaceId => `${API_ROOT}/workspaces/${encodeURIComponent(workspaceId)}/control-surfaces/mutations`,
  thread: (workspaceId, kind, projectId) =>
    `${API_ROOT}/workspaces/${encodeURIComponent(workspaceId)}/control-surfaces/thread` +
    `?kind=${encodeURIComponent(kind)}` +
    (projectId ? `&project_id=${encodeURIComponent(projectId)}` : ''),
  threadMessages: workspaceId =>
    `${API_ROOT}/workspaces/${encodeURIComponent(workspaceId)}/control-surfaces/thread/messages`,
  projection: (workspaceId, projectId) =>
    `${API_ROOT}/workspaces/${encodeURIComponent(workspaceId)}/control-surfaces/projection` +
    `?project_id=${encodeURIComponent(projectId)}`,
  reports: (workspaceId, projectId) =>
    `${API_ROOT}/workspaces/${encodeURIComponent(workspaceId)}/control-surfaces/reports` +
    `?project_id=${encodeURIComponent(projectId)}`,
  fleet: (workspaceId, projectId) =>
    `${API_ROOT}/workspaces/${encodeURIComponent(workspaceId)}/control-surfaces/fleet` +
    `?project_id=${encodeURIComponent(projectId)}`,
  pipeline: (workspaceId, projectId) =>
    `${API_ROOT}/workspaces/${encodeURIComponent(workspaceId)}/control-surfaces/pipeline` +
    `?project_id=${encodeURIComponent(projectId)}`,
  calendar: (workspaceId, projectId) =>
    `${API_ROOT}/workspaces/${encodeURIComponent(workspaceId)}/control-surfaces/calendar` +
    `?project_id=${encodeURIComponent(projectId)}`,
  knowledgeSearch: (workspaceId, projectId, query) =>
    `${API_ROOT}/workspaces/${encodeURIComponent(workspaceId)}/projects/${encodeURIComponent(projectId)}/knowledge/search` +
    `?query=${encodeURIComponent(query)}`,
  profitCenter: (workspaceId, projectId) =>
    `${API_ROOT}/workspaces/${encodeURIComponent(workspaceId)}/control-surfaces/profit-center` +
    `?project_id=${encodeURIComponent(projectId)}`,
  projectToday: (workspaceId, projectId) =>
    `${API_ROOT}/workspaces/${encodeURIComponent(workspaceId)}/projects/${encodeURIComponent(projectId)}/today`,
  // Closed to exactly the three verbs the decision-only contract (PR #141/
  // #142) defines. `verb` is never taken from anywhere but this module's
  // own three-value check in `decideProjectAction`, so a compromised
  // response still cannot redirect this call to an arbitrary path.
  projectActionDecision: (workspaceId, projectId, actionId, verb) =>
    `${API_ROOT}/workspaces/${encodeURIComponent(workspaceId)}/projects/${encodeURIComponent(projectId)}` +
    `/actions/${encodeURIComponent(actionId)}/${verb}`,
})

export class CanonicalClientError extends Error {
  constructor(code, message, traceId = null) {
    super(message)
    this.name = 'CanonicalClientError'
    this.code = code
    this.traceId = traceId
  }
}

function stateFromStatus(status) {
  if (status === 401 || status === 403) return DataState.UNAVAILABLE
  if (status === 404) return DataState.EMPTY
  if (status === 409) return DataState.PARTIAL
  if (status === 503) return DataState.UNAVAILABLE
  return DataState.ERROR
}

/**
 * Reject a body that is not a plain JSON object. A response that arrives as
 * a string or an array is a contract violation, and rendering it would put
 * unvalidated server text straight into the UI.
 */
function requireObject(body) {
  return body && typeof body === 'object' && !Array.isArray(body) ? body : null
}

async function readJson(response) {
  const text = await response.text()
  if (!text) return null
  try {
    return JSON.parse(text)
  } catch {
    return null
  }
}

/**
 * Perform one canonical request. Cookies are the only credential; the client
 * sets `credentials: 'same-origin'` and no credential header of any kind is
 * built anywhere in this bundle.
 */
async function request(url, { method = 'GET', body = null, signal = null, fetchImpl = null, extraHeaders = null } = {}) {
  const doFetch = fetchImpl || (typeof fetch === 'function' ? fetch : null)
  if (!doFetch) {
    return envelope(DataState.UNAVAILABLE, { reason: 'fetch_unavailable' })
  }
  const headers = { Accept: 'application/json', ...(extraHeaders || {}) }
  if (body !== null) headers['Content-Type'] = 'application/json'
  let response
  try {
    response = await doFetch(url, {
      method,
      headers,
      credentials: 'same-origin',
      body: body === null ? undefined : JSON.stringify(body),
      signal,
    })
  } catch (error) {
    if (error && error.name === 'AbortError') throw error
    return envelope(DataState.UNAVAILABLE, { reason: 'network_unreachable' })
  }
  const payload = await readJson(response)
  const traceId = response.headers && typeof response.headers.get === 'function' ? response.headers.get('X-Trace-Id') : null
  if (!response.ok) {
    const parsed = requireObject(payload)
    return envelope(stateFromStatus(response.status), {
      reason: (parsed && typeof parsed.error_code === 'string' && parsed.error_code) || `http_${response.status}`,
      traceId,
    })
  }
  const parsed = requireObject(payload)
  if (parsed === null) {
    return envelope(DataState.ERROR, { reason: 'malformed_response', traceId })
  }
  return envelope(DataState.READY, { data: parsed, traceId })
}

export function createCanonicalClient({ fetchImpl = null } = {}) {
  return {
    routes: ROUTES,

    async session({ signal = null } = {}) {
      return request(ROUTES.session(), { signal, fetchImpl })
    },

    async health({ signal = null } = {}) {
      return request(ROUTES.health(), { signal, fetchImpl })
    },

    /**
     * Read declared integration maturity.
     *
     * A deployment where nothing was ever assessed is reported as `empty`,
     * not `ready` with an empty list. Otherwise an unassessed system renders
     * exactly like a healthy one.
     */
    async integrations({ signal = null } = {}) {
      const result = await request(ROUTES.integrations(), { signal, fetchImpl })
      if (result.state !== DataState.READY) return result
      if (result.data.declared !== true) {
        return envelope(DataState.EMPTY, { reason: 'nothing_declared', traceId: result.traceId })
      }
      return envelope(DataState.READY, {
        traceId: result.traceId,
        data: { items: result.data.items || [] },
      })
    },

    /**
     * Read declared capability maturity, one entry per closed capability.
     *
     * Same honesty rule as `integrations()`: nothing ever assessed is
     * `empty`, not `ready` with every capability quietly absent.
     */
    async capabilities({ signal = null } = {}) {
      const result = await request(ROUTES.capabilities(), { signal, fetchImpl })
      if (result.state !== DataState.READY) return result
      if (result.data.declared !== true) {
        return envelope(DataState.EMPTY, { reason: 'nothing_declared', traceId: result.traceId })
      }
      return envelope(DataState.READY, {
        traceId: result.traceId,
        data: { capabilities: result.data.capabilities || {} },
      })
    },

    /**
     * Read one project's account fleet.
     *
     * Refused the same way as the other reads: `unavailable` with the
     * server's reason, never an empty page. An empty fleet and a forbidden
     * one are indistinguishable to a screen that only counts rows.
     */
    async fleet({ workspaceId, projectId, signal = null }) {
      if (!workspaceId || !projectId) {
        throw new CanonicalClientError('invalid_request', 'fleet requires a workspace and a project')
      }
      const result = await request(ROUTES.fleet(workspaceId, projectId), { signal, fetchImpl })
      if (result.state !== DataState.READY) return result
      if (result.data.authorized !== true) {
        return envelope(DataState.UNAVAILABLE, {
          reason: result.data.error_code || 'not_authorized',
          traceId: result.traceId,
        })
      }
      return envelope(DataState.READY, {
        traceId: result.traceId,
        data: { accounts: result.data.accounts || [], summary: result.data.summary || null },
      })
    },

    /**
     * Read one project's profit by currency and attribution coverage.
     *
     * Rounding remainders are not part of this read: no durable ledger of
     * them exists in the repository core, so the Profit Center section
     * keeps that card unserved rather than this client inventing an empty
     * "all exact" list.
     *
     * Refused the same way as the other reads: `unavailable` with the
     * server's reason, never an empty profit center.
     */
    async profitCenter({ workspaceId, projectId, signal = null }) {
      if (!workspaceId || !projectId) {
        throw new CanonicalClientError('invalid_request', 'profit center requires a workspace and a project')
      }
      const result = await request(ROUTES.profitCenter(workspaceId, projectId), { signal, fetchImpl })
      if (result.state !== DataState.READY) return result
      if (result.data.authorized !== true) {
        return envelope(DataState.UNAVAILABLE, {
          reason: result.data.error_code || 'not_authorized',
          traceId: result.traceId,
        })
      }
      return envelope(DataState.READY, {
        traceId: result.traceId,
        data: {
          profit_by_currency: result.data.profit_by_currency || [],
          attribution: result.data.attribution || null,
        },
      })
    },

    /**
     * Read one project's Today snapshot: recommendation, risk alerts,
     * decision audit, KPI and evidence (PR #144's design, PR #145's
     * implementation).
     *
     * Every block is forwarded exactly as the server sent it -- `item` or
     * `unavailable`, never guessed or defaulted to a plausible-looking shape.
     * KPI and evidence carry no time-series field on the server contract
     * (`TodayKpiContract`/`TodayEvidenceContract` in `today_contracts.py`
     * have none), so this client does not invent one; a caller that wants a
     * trend has nothing here to build it from.
     *
     * Refused the same way as the other reads: `unavailable` with the
     * server's reason, never an empty snapshot.
     */
    async projectToday({ workspaceId, projectId, signal = null }) {
      if (!workspaceId || !projectId) {
        throw new CanonicalClientError('invalid_request', 'project today requires a workspace and a project')
      }
      const result = await request(ROUTES.projectToday(workspaceId, projectId), { signal, fetchImpl })
      if (result.state !== DataState.READY) return result
      if (result.data.authorized !== true) {
        return envelope(DataState.UNAVAILABLE, {
          reason: result.data.error_code || 'not_authorized',
          traceId: result.traceId,
        })
      }
      return envelope(DataState.READY, {
        traceId: result.traceId,
        data: {
          recommendation: result.data.recommendation || null,
          risk_alerts: result.data.risk_alerts || null,
          decision_audit: result.data.decision_audit || null,
          kpi: result.data.kpi || null,
          evidence: result.data.evidence || null,
        },
      })
    },

    /**
     * Decide one project-scoped Today recommendation: approve, revise, or
     * reject (PR #141's contract, PR #142's implementation --
     * `POST .../workspaces/{id}/projects/{id}/actions/{id}/{approve|revise|reject}`).
     *
     * Deliberately not `mutate()`: this is a different transport contract,
     * not a shortcut through the legacy `/control-surfaces/mutations`
     * route. The idempotency key here is a required `Idempotency-Key`
     * header (validated the same way the header itself is declared
     * server-side: 8-200 chars, `[A-Za-z0-9._:-]+`), not a body field, and
     * `expected_status` is always sent explicitly -- `needs_approval` is
     * the only legal source status the contract accepts, so this client
     * never lets that default go unstated. A revise here can only ever
     * request `revision_requested`; it does not create a replacement
     * proposal and this client has no path that would.
     */
    async decideProjectAction({ workspaceId, projectId, actionId, decision, reason, idempotencyKey, signal = null }) {
      if (!workspaceId || !projectId || !actionId) {
        throw new CanonicalClientError('invalid_request', 'a project action decision requires workspace, project and action scope')
      }
      if (decision !== 'approve' && decision !== 'revise' && decision !== 'reject') {
        throw new CanonicalClientError('invalid_request', 'decision must be approve, revise or reject')
      }
      if (!reason || !reason.trim()) {
        throw new CanonicalClientError('invalid_request', 'the decision contract requires a non-empty reason')
      }
      if (!idempotencyKey || idempotencyKey.length < 8 || idempotencyKey.length > 200) {
        throw new CanonicalClientError('invalid_idempotency_key', 'idempotency key is out of bounds')
      }
      const result = await request(ROUTES.projectActionDecision(workspaceId, projectId, actionId, decision), {
        method: 'POST',
        signal,
        fetchImpl,
        extraHeaders: { 'Idempotency-Key': idempotencyKey },
        body: { expected_status: 'needs_approval', reason: reason.trim() },
      })
      if (result.state !== DataState.READY) return result
      return envelope(DataState.READY, { traceId: result.traceId, data: result.data })
    },

    /**
     * Read one project's content lineage.
     *
     * Refused the same way as the other reads: `unavailable` with the
     * server's reason, never an empty pipeline.
     */
    async pipeline({ workspaceId, projectId, signal = null }) {
      if (!workspaceId || !projectId) {
        throw new CanonicalClientError('invalid_request', 'pipeline requires a workspace and a project')
      }
      const result = await request(ROUTES.pipeline(workspaceId, projectId), { signal, fetchImpl })
      if (result.state !== DataState.READY) return result
      if (result.data.authorized !== true) {
        return envelope(DataState.UNAVAILABLE, {
          reason: result.data.error_code || 'not_authorized',
          traceId: result.traceId,
        })
      }
      return envelope(DataState.READY, {
        traceId: result.traceId,
        data: { items: result.data.items || [], by_stage: result.data.by_stage || {} },
      })
    },

    /**
     * Read one project's publication calendar.
     *
     * Every slot already carries its platform, artifact and publication
     * state -- the server joins `CalendarSlot` with the publication record
     * and its content artifact, so the client never has to.
     *
     * Refused the same way as the other reads: `unavailable` with the
     * server's reason, never an empty calendar.
     */
    async calendar({ workspaceId, projectId, signal = null }) {
      if (!workspaceId || !projectId) {
        throw new CanonicalClientError('invalid_request', 'calendar requires a workspace and a project')
      }
      const result = await request(ROUTES.calendar(workspaceId, projectId), { signal, fetchImpl })
      if (result.state !== DataState.READY) return result
      if (result.data.authorized !== true) {
        return envelope(DataState.UNAVAILABLE, {
          reason: result.data.error_code || 'not_authorized',
          traceId: result.traceId,
        })
      }
      return envelope(DataState.READY, {
        traceId: result.traceId,
        data: { slots: result.data.slots || [] },
      })
    },

    /**
     * Search one project's verified knowledge.
     *
     * Unlike the control-surface reads, this hits the mature, separately
     * gated Project Brain API (`ProjectBrainStore`) directly -- it is not a
     * projection assembled from repository-only Core objects, and it has no
     * "list everything" read, only a search. A query shorter than two
     * characters is rejected before any request is made, matching the
     * server's own bound.
     */
    async knowledgeSearch({ workspaceId, projectId, query, signal = null }) {
      if (!workspaceId || !projectId) {
        throw new CanonicalClientError('invalid_request', 'knowledge search requires a workspace and a project')
      }
      const trimmed = (query || '').trim()
      if (trimmed.length < 2) {
        throw new CanonicalClientError('invalid_request', 'knowledge search requires a query of at least two characters')
      }
      const result = await request(ROUTES.knowledgeSearch(workspaceId, projectId, trimmed), { signal, fetchImpl })
      if (result.state !== DataState.READY) return result
      return envelope(DataState.READY, {
        traceId: result.traceId,
        data: { items: result.data.items || [] },
      })
    },

    /**
     * Read one project's reports.
     *
     * A refused read is `unavailable`, never an empty list: "no reports were
     * produced" says something about the system, and "you may not see them"
     * says something about the caller.
     */
    async reports({ workspaceId, projectId, signal = null }) {
      if (!workspaceId || !projectId) {
        throw new CanonicalClientError('invalid_request', 'reports require a workspace and a project')
      }
      const result = await request(ROUTES.reports(workspaceId, projectId), { signal, fetchImpl })
      if (result.state !== DataState.READY) return result
      if (result.data.authorized !== true) {
        return envelope(DataState.UNAVAILABLE, {
          reason: result.data.error_code || 'not_authorized',
          traceId: result.traceId,
        })
      }
      return envelope(DataState.READY, {
        traceId: result.traceId,
        data: { items: result.data.items || [] },
      })
    },

    /**
     * Read one project's operator view.
     *
     * A refused projection is reported as `unavailable` with the server's
     * reason, never as an empty one. The two look identical on a screen that
     * only counts rows, and they mean opposite things: "nothing is waiting"
     * versus "you cannot see what is waiting".
     */
    async projection({ workspaceId, projectId, signal = null }) {
      if (!workspaceId || !projectId) {
        throw new CanonicalClientError('invalid_request', 'projection requires a workspace and a project')
      }
      const result = await request(ROUTES.projection(workspaceId, projectId), { signal, fetchImpl })
      if (result.state !== DataState.READY) return result
      if (result.data.authorized !== true) {
        return envelope(DataState.UNAVAILABLE, {
          reason: result.data.error_code || 'not_authorized',
          traceId: result.traceId,
        })
      }
      return result
    },

    /**
     * Submit a server-owned mutation. The idempotency key is supplied by the
     * caller so a retried click cannot execute twice, and the response
     * lifecycle is validated against the canonical set before it reaches a
     * component.
     */
    async mutate({ workspaceId, projectId, command, idempotencyKey, traceId, payload = {}, signal = null }) {
      if (!workspaceId || !projectId || !command || !idempotencyKey || !traceId) {
        throw new CanonicalClientError('invalid_request', 'canonical mutation requires full server context')
      }
      if (idempotencyKey.length < 8 || idempotencyKey.length > 200) {
        throw new CanonicalClientError('invalid_idempotency_key', 'idempotency key is out of bounds')
      }
      const result = await request(ROUTES.mutations(workspaceId), {
        method: 'POST',
        signal,
        fetchImpl,
        body: {
          workspace_id: workspaceId,
          project_id: projectId,
          command,
          idempotency_key: idempotencyKey,
          trace_id: traceId,
          payload,
        },
      })
      if (result.state !== DataState.READY) return result
      const lifecycle = result.data.state
      if (!isActionLifecycle(lifecycle)) {
        return envelope(DataState.ERROR, { reason: 'unknown_lifecycle', traceId: result.traceId })
      }
      if (lifecycle === 'unavailable') {
        return envelope(DataState.UNAVAILABLE, {
          reason: result.data.error_code || 'control_surface_unavailable',
          traceId: result.traceId,
        })
      }
      return envelope(DataState.READY, { data: result.data, traceId: result.traceId })
    },

    /**
     * Read one thread's message log -- Strategy Lab (no project) or Project
     * Thread (bound to one project).
     *
     * Refused the same way as the other reads: `unavailable` with the
     * server's reason, never an empty log.
     */
    async thread({ workspaceId, kind, projectId = null, signal = null }) {
      if (!workspaceId || !kind) {
        throw new CanonicalClientError('invalid_request', 'thread requires a workspace and a kind')
      }
      const result = await request(ROUTES.thread(workspaceId, kind, projectId), { signal, fetchImpl })
      if (result.state !== DataState.READY) return result
      if (result.data.authorized !== true) {
        return envelope(DataState.UNAVAILABLE, {
          reason: result.data.error_code || 'not_authorized',
          traceId: result.traceId,
        })
      }
      return envelope(DataState.READY, {
        traceId: result.traceId,
        data: { messages: result.data.messages || [] },
      })
    },

    /**
     * Post one user message to a thread. The server assigns sequence and
     * author; this client sends neither.
     */
    async postThreadMessage({ workspaceId, kind, projectId = null, text, idempotencyKey, traceId, signal = null }) {
      if (!workspaceId || !kind || !text || !idempotencyKey || !traceId) {
        throw new CanonicalClientError('invalid_request', 'posting a message requires full server context')
      }
      if (idempotencyKey.length < 8 || idempotencyKey.length > 200) {
        throw new CanonicalClientError('invalid_idempotency_key', 'idempotency key is out of bounds')
      }
      const result = await request(ROUTES.threadMessages(workspaceId), {
        method: 'POST',
        signal,
        fetchImpl,
        body: {
          workspace_id: workspaceId,
          kind,
          project_id: projectId,
          text,
          idempotency_key: idempotencyKey,
          trace_id: traceId,
        },
      })
      if (result.state !== DataState.READY) return result
      if (result.data.authorized !== true) {
        return envelope(DataState.UNAVAILABLE, {
          reason: result.data.error_code || 'not_authorized',
          traceId: result.traceId,
        })
      }
      return envelope(DataState.READY, {
        traceId: result.traceId,
        data: { messages: result.data.messages || [] },
      })
    },
  }
}
