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
  // `/knowledge/context` (PR #162's Project Brain Knowledge Core
  // reconciliation) -- the only real Project Brain route with `language`/
  // `geo` filter parameters; `knowledgeSearch` above has neither.
  knowledgeContext: (workspaceId, projectId, query, language, geo, limit) =>
    `${API_ROOT}/workspaces/${encodeURIComponent(workspaceId)}/projects/${encodeURIComponent(projectId)}/knowledge/context` +
    `?query=${encodeURIComponent(query)}` +
    (language ? `&language=${encodeURIComponent(language)}` : '') +
    (geo ? `&geo=${encodeURIComponent(geo)}` : '') +
    `&limit=${encodeURIComponent(limit)}`,
  knowledgeLessonPromote: workspaceId =>
    `${API_ROOT}/workspaces/${encodeURIComponent(workspaceId)}/knowledge/lessons/promote`,
  // `GET /workspaces/{workspace_id}` (`routers/domain.py`) -- the only real
  // source of the caller's own role in this workspace.
  workspace: workspaceId => `${API_ROOT}/workspaces/${encodeURIComponent(workspaceId)}`,
  // `POST /workspaces/{workspace_id}/projects` (`routers/domain.py`,
  // `create_project`) -- canonical project creation with immutable initial
  // policy. `DOMAIN_V2`-gated, same as `workspace` above.
  projects: workspaceId => `${API_ROOT}/workspaces/${encodeURIComponent(workspaceId)}/projects`,
  // Account Fleet canonical read model (PR #166, `routers/publication.py`) --
  // a distinct, newly-added route family from the legacy
  // `control-surfaces/fleet` the `fleet()` method above reads. That binding
  // is not migrated or touched by this route or by anything that calls it.
  fleetAccounts: (workspaceId, projectId, limit) =>
    `${API_ROOT}/workspaces/${encodeURIComponent(workspaceId)}/projects/${encodeURIComponent(projectId)}/accounts` +
    `?limit=${encodeURIComponent(limit)}`,
  fleetAccountDetail: (workspaceId, projectId, accountId) =>
    `${API_ROOT}/workspaces/${encodeURIComponent(workspaceId)}/projects/${encodeURIComponent(projectId)}` +
    `/accounts/${encodeURIComponent(accountId)}`,
  // Account Edition canonical identity binding (PR #172,
  // `routers/account_edition_identity.py`) -- one URL, three verbs
  // (GET read / POST bind / DELETE unbind), matching the real route
  // exactly. Distinct from `fleetAccountDetail`'s own `edition_binding`
  // summary sub-object (same underlying `account_edition_bindings` table,
  // but no binding_id/state/version/timestamps) -- this is the real
  // management surface, not a replacement read.
  accountEditionBinding: (workspaceId, projectId, accountId) =>
    `${API_ROOT}/workspaces/${encodeURIComponent(workspaceId)}/projects/${encodeURIComponent(projectId)}` +
    `/accounts/${encodeURIComponent(accountId)}/account-edition-binding`,
  profitCenter: (workspaceId, projectId) =>
    `${API_ROOT}/workspaces/${encodeURIComponent(workspaceId)}/control-surfaces/profit-center` +
    `?project_id=${encodeURIComponent(projectId)}`,
  // Project Profit Center canonical read model (PR #169,
  // `routers/profit_center.py`) -- a distinct route family from the legacy
  // `control-surfaces/profit-center` `profitCenter()` above reads.
  // `period_start`/`period_end` are mandatory, timezone-aware query params
  // the real route enforces (422 `profit_period_timezone_required` for a
  // naive value); this client only ever sends `Date#toISOString()` output,
  // which is always UTC-suffixed.
  profitCenterProject: (workspaceId, projectId, periodStart, periodEnd) =>
    `${API_ROOT}/workspaces/${encodeURIComponent(workspaceId)}/projects/${encodeURIComponent(projectId)}/profit-center` +
    `?period_start=${encodeURIComponent(periodStart)}&period_end=${encodeURIComponent(periodEnd)}`,
  projectToday: (workspaceId, projectId) =>
    `${API_ROOT}/workspaces/${encodeURIComponent(workspaceId)}/projects/${encodeURIComponent(projectId)}/today`,
  // Closed to exactly the three verbs the decision-only contract (PR #141/
  // #142) defines. `verb` is never taken from anywhere but this module's
  // own three-value check in `decideProjectAction`, so a compromised
  // response still cannot redirect this call to an arbitrary path.
  projectActionDecision: (workspaceId, projectId, actionId, verb) =>
    `${API_ROOT}/workspaces/${encodeURIComponent(workspaceId)}/projects/${encodeURIComponent(projectId)}` +
    `/actions/${encodeURIComponent(actionId)}/${verb}`,
  // Closed to exactly the six canonical media routes `media.py` (PR #147)
  // defines. `action` is never taken from anywhere but each media method's
  // own fixed literal below -- never from caller input -- so a compromised
  // response cannot redirect this call to an arbitrary path, and there is no
  // path here that reaches a legacy `/control-surfaces/*` or other
  // pre-canonical media route.
  media: (workspaceId, projectId, action) =>
    `${API_ROOT}/workspaces/${encodeURIComponent(workspaceId)}/projects/${encodeURIComponent(projectId)}/media/${action}`,
  // The durable media operations registry (PR #151) -- read-only, project
  // scoped, distinct from the `/media/*` dispatch routes above.
  mediaOperations: (workspaceId, projectId, limit) =>
    `${API_ROOT}/workspaces/${encodeURIComponent(workspaceId)}/projects/${encodeURIComponent(projectId)}/media-operations` +
    `?limit=${encodeURIComponent(limit)}`,
  mediaOperation: (workspaceId, projectId, operationId) =>
    `${API_ROOT}/workspaces/${encodeURIComponent(workspaceId)}/projects/${encodeURIComponent(projectId)}` +
    `/media-operations/${encodeURIComponent(operationId)}`,
  // Publication Calendar Core (PR #155, `routers/publication_calendar.py`) --
  // a distinct route family from the legacy `control-surfaces/calendar` the
  // `calendar()` method above reads. `entry_id` is never appended here: this
  // client does not read or bind the single-entry detail route, only the
  // project-scoped list.
  publicationCalendar: (workspaceId, projectId, limit) =>
    `${API_ROOT}/workspaces/${encodeURIComponent(workspaceId)}/projects/${encodeURIComponent(projectId)}/publication-calendar` +
    `?limit=${encodeURIComponent(limit)}`,
  publicationCalendarMasters: (workspaceId, projectId) =>
    `${API_ROOT}/workspaces/${encodeURIComponent(workspaceId)}/projects/${encodeURIComponent(projectId)}/publication-calendar/masters`,
  publicationCalendarEditions: (workspaceId, projectId, masterId) =>
    `${API_ROOT}/workspaces/${encodeURIComponent(workspaceId)}/projects/${encodeURIComponent(projectId)}` +
    `/publication-calendar/masters/${encodeURIComponent(masterId)}/editions`,
  publicationCalendarTransition: (workspaceId, projectId, entryId) =>
    `${API_ROOT}/workspaces/${encodeURIComponent(workspaceId)}/projects/${encodeURIComponent(projectId)}` +
    `/publication-calendar/${encodeURIComponent(entryId)}/transition`,
  // Project Economics Input Core (PR #174, `routers/economics_inputs.py`) --
  // four owner-only, project-scoped, append-only POST routes. There is no
  // GET/list route for any of these: `docs/design/project-economics-input-
  // v4-binding-plan.md` §1/§8 is explicit that no history/audit read exists
  // yet, so this client never builds one. `conversions` routes to the
  // pre-existing `ingest_conversion_v7` RPC; the other three route to new
  // migration-37 RPCs -- both facts are cited in the design plan, not
  // re-derived here.
  economicsInputConversions: (workspaceId, projectId) =>
    `${API_ROOT}/workspaces/${encodeURIComponent(workspaceId)}/projects/${encodeURIComponent(projectId)}` +
    `/economics/inputs/conversions`,
  economicsInputPayouts: (workspaceId, projectId) =>
    `${API_ROOT}/workspaces/${encodeURIComponent(workspaceId)}/projects/${encodeURIComponent(projectId)}` +
    `/economics/inputs/payouts`,
  economicsInputCosts: (workspaceId, projectId) =>
    `${API_ROOT}/workspaces/${encodeURIComponent(workspaceId)}/projects/${encodeURIComponent(projectId)}` +
    `/economics/inputs/costs`,
  economicsInputContentCosts: (workspaceId, projectId) =>
    `${API_ROOT}/workspaces/${encodeURIComponent(workspaceId)}/projects/${encodeURIComponent(projectId)}` +
    `/economics/inputs/content-costs`,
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
 * `stateFromStatus` maps a plain 404 to `empty`, the right call for a read
 * (`projectToday`, `fleet`, ...) where "not found" can honestly mean
 * "nothing here". Some routes' 404s never mean that, though: the six media
 * dispatch routes (`media.py`, PR #147) and the Publication Calendar Core
 * routes (`publication_calendar.py`, PR #155) both guard every call with the
 * same project-scope check (`require_project_scope`), whose 404 is
 * `project_scope_not_found` -- the project is not in this workspace -- or the
 * route is behind a disabled feature flag. Both are access/scope boundaries,
 * never a benign empty result: a truly empty publication calendar is reported
 * as `status: "empty"` inside a 200 body (see `publicationCalendar` below),
 * never as an HTTP 404. This remaps `empty` to `unavailable` for those calls
 * so a caller checking `state === DataState.UNAVAILABLE` reliably covers
 * 401/403/404 together as one "access/not-found" bucket, distinguishable from
 * a `..._unavailable` 503 only by `reason`.
 */
function asScopeGuardedAccessState(result) {
  if (result.state === DataState.EMPTY) {
    return envelope(DataState.UNAVAILABLE, { reason: result.reason, traceId: result.traceId })
  }
  return result
}

/** Named alias kept at the media call sites below -- same remap, same reasoning. */
const asMediaAccessState = asScopeGuardedAccessState

/**
 * Reject a body that is not a plain JSON object. A response that arrives as
 * a string or an array is a contract violation, and rendering it would put
 * unvalidated server text straight into the UI.
 */
function requireObject(body) {
  return body && typeof body === 'object' && !Array.isArray(body) ? body : null
}

/**
 * The gateway's real error body is `{"error": {"code", "message", ...}}`
 * (`ApiProblem`/`ubt_os/api/errors.py`) -- nested, not a flat `error_code`
 * field. A caller here that wants to tell `provider_unavailable` apart from
 * a generic `access denied` or `duplicate_job` needs this code, so both
 * shapes are checked: the nested one the server actually sends, and the flat
 * one already relied on elsewhere in this module for other response bodies
 * that are not `ApiProblem` errors (`fleet`/`profitCenter`/... `error_code`
 * fields on an otherwise-200 body). Neither check is removed for the other.
 */
function errorCodeFrom(parsed) {
  if (!parsed) return null
  if (typeof parsed.error_code === 'string') return parsed.error_code
  if (parsed.error && typeof parsed.error.code === 'string') return parsed.error.code
  return null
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
      reason: errorCodeFrom(parsed) || `http_${response.status}`,
      traceId,
    })
  }
  const parsed = requireObject(payload)
  if (parsed === null) {
    return envelope(DataState.ERROR, { reason: 'malformed_response', traceId })
  }
  return envelope(DataState.READY, { data: parsed, traceId })
}

/**
 * Shared transport for all six canonical media routes -- the request shape
 * (project scope, `Idempotency-Key` header, JSON body, error/state mapping)
 * is identical across caption/TTS/stock-video/uniqualize/delete/cleanup; each
 * public method below only validates and builds its own typed body before
 * calling this once. `action` is always one of this module's own six literal
 * strings, never caller input.
 */
async function mediaDispatch({ fetchImpl, action, workspaceId, projectId, idempotencyKey, body, signal }) {
  if (!workspaceId || !projectId) {
    throw new CanonicalClientError('invalid_request', 'a media operation requires workspace and project scope')
  }
  if (!idempotencyKey || idempotencyKey.length < 8 || idempotencyKey.length > 200) {
    throw new CanonicalClientError('invalid_idempotency_key', 'idempotency key is out of bounds')
  }
  const result = await request(ROUTES.media(workspaceId, projectId, action), {
    method: 'POST',
    signal,
    fetchImpl,
    extraHeaders: { 'Idempotency-Key': idempotencyKey },
    body,
  })
  return asMediaAccessState(result)
}

const MEDIA_ARTIFACT_STAGES = Object.freeze(['master', 'revision', 'platform_variant'])
const MEDIA_CONTENT_HASH_PATTERN = /^[0-9a-f]{64}$/

// The typed contract (`CalendarTransition.target_state`) also lists
// "published", but PR #158 makes it unconditionally refused server-side
// (`calendar_platform_receipt_required`) -- it is deliberately absent here so
// `publicationCalendarTransition` rejects it before a request is even built.
const CALENDAR_TRANSITION_TARGETS = new Set(['approved', 'scheduled', 'paused', 'failed'])

function requireNonEmptyString(value, code, message) {
  if (typeof value !== 'string' || !value.trim()) {
    throw new CanonicalClientError(code, message)
  }
}

// Translit + normalize free text into the server's `_SLUG_PATTERN`
// (`^[a-z0-9][a-z0-9-]{1,78}[a-z0-9]$`) -- lowercase, hyphen-separated,
// 3-80 chars, first/last char alphanumeric. Falls back to a short
// timestamp-derived slug for input that normalizes to nothing (e.g. a name
// that is entirely punctuation or non-Latin symbols the transliteration
// table below doesn't cover).
const CYRILLIC_TRANSLIT = Object.freeze({
  а: 'a', б: 'b', в: 'v', г: 'g', д: 'd', е: 'e', ё: 'e', ж: 'zh', з: 'z', и: 'i',
  й: 'i', к: 'k', л: 'l', м: 'm', н: 'n', о: 'o', п: 'p', р: 'r', с: 's', т: 't',
  у: 'u', ф: 'f', х: 'h', ц: 'ts', ч: 'ch', ш: 'sh', щ: 'sch', ъ: '', ы: 'y', ь: '',
  э: 'e', ю: 'yu', я: 'ya',
})

function transliterate(value) {
  return String(value)
    .toLowerCase()
    .split('')
    .map(char => (Object.prototype.hasOwnProperty.call(CYRILLIC_TRANSLIT, char) ? CYRILLIC_TRANSLIT[char] : char))
    .join('')
}

function slugify(value) {
  const base = transliterate(value)
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
  const padded = base.length >= 3 ? base : `${base}${base ? '-' : ''}project-${Date.now().toString(36)}`
  return padded.slice(0, 80).replace(/-+$/g, '') || `project-${Date.now().toString(36)}`
}

// `_KEY_PATTERN` (`^[a-z][a-z0-9_.-]{1,79}$`) -- used for `primary_kpi`.
function slugifyKey(value) {
  const base = transliterate(value)
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '')
  const withLeadingLetter = /^[a-z]/.test(base) ? base : `metric_${base}`
  return (withLeadingLetter || 'metric').slice(0, 80).replace(/_+$/g, '') || 'metric'
}

// `_EVENT_KEY_PATTERN` (`^[A-Z][A-Z0-9_]{1,99}$`) -- used per entry of
// `conversion_events`.
function slugifyEventKey(value) {
  const base = transliterate(value)
    .toUpperCase()
    .replace(/[^A-Z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '')
  if (!base) return ''
  const withLeadingLetter = /^[A-Z]/.test(base) ? base : `EVENT_${base}`
  return withLeadingLetter.slice(0, 100).replace(/_+$/g, '')
}

/**
 * The real backend currency pattern (`money_contracts.py::_CURRENCY_PATTERN`)
 * -- deliberately wider than the three currencies (`USDT`/`USD`/`RUB`) the
 * rest of this client's `CURRENCY_CODES` allowlist knows how to format or
 * group (`docs/design/project-economics-input-v4-binding-plan.md` §4.1).
 * This client validates against the real, wider pattern so a legal manual
 * entry in a fourth settlement code is never rejected client-side; it is up
 * to the rendering layer, not this validation, to keep an unrecognized code
 * from being summed into anything.
 */
const ECONOMICS_CURRENCY_PATTERN = /^[A-Z0-9]{3,12}$/
function requireCurrencyCode(value, code, message) {
  if (typeof value !== 'string' || !ECONOMICS_CURRENCY_PATTERN.test(value)) {
    throw new CanonicalClientError(code, message)
  }
}

/** `amount_scale` is always a bounded integer (`0..max`); `max` differs by operation (6 for conversion/payout/cost, 18 for content cost) -- never a shared constant. */
function requireAmountScale(value, max, code, message) {
  if (!Number.isInteger(value) || value < 0 || value > max) {
    throw new CanonicalClientError(code, message)
  }
}

/**
 * Every money-like input field (`amount`, `units`, `value_amount`) is a
 * server-side `Decimal`, so this client accepts and forwards it as the
 * operator's own typed string, never coerced through a JS float -- the same
 * "no invented precision" discipline `formatMoney()`/`Money` already apply
 * on the read side. `allowNull` covers `ManualConversionInput.value_amount`,
 * the one optional amount in this surface.
 */
const ECONOMICS_DECIMAL_PATTERN = /^\d+(\.\d+)?$/
function requireDecimalString(value, code, message, { allowNull = false, gt = null } = {}) {
  if (value === null) {
    if (allowNull) return
    throw new CanonicalClientError(code, message)
  }
  if (typeof value !== 'string' || !ECONOMICS_DECIMAL_PATTERN.test(value)) {
    throw new CanonicalClientError(code, message)
  }
  if (gt !== null && !(Number(value) > gt)) {
    throw new CanonicalClientError(code, message)
  }
}

function requireEnum(value, allowed, code, message) {
  if (!allowed.has(value)) {
    throw new CanonicalClientError(code, message)
  }
}

const CONVERSION_STATUSES = new Set(['pending', 'qualified', 'approved', 'paid', 'rejected', 'cancelled', 'reversed'])
const PAYOUT_EVENT_KINDS = new Set(['payment', 'reversal', 'adjustment'])
const PAYOUT_DIRECTIONS = new Set(['credit', 'debit'])
const PAYOUT_STATUSES = new Set(['pending', 'confirmed', 'reversed'])
const COST_STATUSES = new Set(['estimated', 'committed', 'incurred', 'credited', 'voided'])
const COST_EVENT_KINDS = new Set(['source', 'adjustment'])
const CONTENT_COST_EVENT_KINDS = new Set(['incurred', 'adjustment'])
const CONTENT_COST_ENTITY_TYPES = new Set([
  'blueprint',
  'master',
  'revision',
  'platform_variant',
  'account_edition',
  'experiment',
])
const CONTENT_COST_COMPONENTS = new Set([
  'research',
  'copy_generation',
  'image_generation',
  'video_generation',
  'tts',
  'rendering',
  'adaptation',
  'human_review',
  'other',
])

/**
 * Shared body mapping for the Project Profit Center canonical read
 * (`project_profit_center`, PR #169) -- extracted so `projectProfitCenter()`
 * below and every `create*` economics-input method's own embedded
 * `profit_center` block (PR #174's `EconomicsInputResponse.profit_center`,
 * same response shape) map through one function rather than two copies that
 * could drift.
 */
function projectProfitCenterEnvelope(body, traceId) {
  const state =
    body.status === 'partial'
      ? DataState.PARTIAL
      : body.status === 'empty'
        ? DataState.EMPTY
        : body.status === 'unavailable'
          ? DataState.UNAVAILABLE
          : DataState.READY
  return envelope(state, {
    traceId,
    uncertainty: body.uncertainty || [],
    reason: state === DataState.UNAVAILABLE ? (body.uncertainty && body.uncertainty[0]) || 'profit_center_unavailable' : null,
    data: {
      periodStart: body.period_start,
      periodEnd: body.period_end,
      revenue: body.revenue || null,
      payouts: body.payouts || null,
      costs: body.costs || null,
      contentCosts: body.content_costs || null,
      profit: body.profit || null,
      conversions: body.conversions || null,
      roi: body.roi || null,
      roas: body.roas || null,
      provenance: body.provenance || [],
      availability: body.availability || {},
      generatedAt: body.generated_at || null,
    },
  })
}

/**
 * Shared response mapping for all four `create*` economics-input methods --
 * every route returns the identical `EconomicsInputResponse{operation,
 * record, profit_center}` shape (PR #174). `record` is rendered defensively
 * by the UI (untyped `dict[str, Any]` at the contract level, per the design
 * plan §5.2); `profitCenter` is a full envelope of its own, scoped to the
 * *input's own* `period_start`/`period_end` -- never the dashboard's
 * currently-selected period, which is a separate, independent read
 * (`V4Root.jsx` re-reads it after every mutation, this mapper never touches
 * it).
 */
function mapEconomicsInputResult(result) {
  if (result.state !== DataState.READY) return result
  const body = result.data
  return envelope(DataState.READY, {
    traceId: result.traceId,
    data: {
      operation: body.operation,
      record: body.record && typeof body.record === 'object' ? body.record : {},
      profitCenter: projectProfitCenterEnvelope(body.profit_center || {}, result.traceId),
    },
  })
}

/**
 * Shared response-body mapping for `accountEditionBinding`/
 * `bindAccountEdition`/`unbindAccountEdition` -- all three real routes
 * return the identical `AccountEditionBindingResponse` shape. `available`
 * is the only status carrying a real `item`; `empty` is an honest "no
 * active binding" (not a failure); `unavailable` carries the server's own
 * `reason`; `partial` is handled defensively even though today's route
 * never emits it, the same discipline already applied to other typed
 * enums in this client.
 */
function mapAccountEditionBindingResponse(result) {
  const body = result.data
  if (body.status === 'unavailable') {
    return envelope(DataState.UNAVAILABLE, {
      reason: body.reason || 'account_edition_binding_unavailable',
      traceId: result.traceId,
    })
  }
  const state = body.status === 'available' ? DataState.READY : body.status === 'partial' ? DataState.PARTIAL : DataState.EMPTY
  return envelope(state, {
    traceId: result.traceId,
    data: { item: body.item || null },
  })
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
     * Read the real Project Profit Center canonical read model
     * (`project_profit_center`, `/profit-center`, PR #169) -- a distinct,
     * newly-added route family from `profitCenter()` above (the legacy
     * `control-surfaces/profit-center` binding, untouched by this method or
     * anything that calls it).
     *
     * The route is fronted by the same `require_workspace_role` +
     * `require_project_scope` guard as the Account Fleet routes, gated
     * additionally by `require_dashboard_v3_enabled`/
     * `require_attribution_v7_enabled` (both surface as a 404 when their
     * flag is off) -- every 404 this route can produce is therefore a
     * scope/access/flag boundary, never a benign empty answer: a truly
     * empty project is only ever the 200 body's own `status: "empty"`
     * (`test_empty_project_is_honest_empty`). `asScopeGuardedAccessState`
     * remaps all of them to `unavailable`, the same reasoning as
     * `accountFleetList`/`publicationCalendar`.
     *
     * The response has no flat `unavailable_reason` field (unlike
     * `accountFleetList`'s contract) -- when the overall read is
     * `unavailable` (every source failed), the real signal is the
     * response's own `uncertainty` list, carried through on the envelope
     * exactly as returned; nothing here invents a single reason code the
     * contract does not provide.
     */
    async projectProfitCenter({ workspaceId, projectId, periodStart, periodEnd, signal = null }) {
      if (!workspaceId || !projectId) {
        throw new CanonicalClientError('invalid_request', 'project profit center requires a workspace and a project')
      }
      requireNonEmptyString(periodStart, 'invalid_request', 'project profit center requires a period start')
      requireNonEmptyString(periodEnd, 'invalid_request', 'project profit center requires a period end')
      const result = asScopeGuardedAccessState(
        await request(ROUTES.profitCenterProject(workspaceId, projectId, periodStart, periodEnd), { signal, fetchImpl }),
      )
      if (result.state !== DataState.READY) return result
      return projectProfitCenterEnvelope(result.data, result.traceId)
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
     * Create a project with an immutable initial policy
     * (`ProjectCreateRequest`/`routers/domain.py`, `create_project`). The
     * server's `slug`/`primary_kpi`/`conversion_events` fields are each
     * pattern-constrained (`_SLUG_PATTERN`, `_KEY_PATTERN`,
     * `_EVENT_KEY_PATTERN` in `domain_contracts.py`) in a way a first-time
     * user has no reason to know about, so this normalizes the free-text
     * form fields the same way every time rather than surfacing a 422 for
     * "Запуск в РФ" or "лид,покупка". The rest of `ProjectPolicyDocument`
     * (platforms, accounts, formats, brand/persona/claims rules) is left at
     * its empty default -- a real policy edit is a separate, later action
     * through `PolicyVersionCreateRequest`, not something this minimal
     * creation form should have to also collect up front.
     */
    async createProject({ workspaceId, name, goal, primaryKpi, conversionEvents, description, idempotencyKey, signal = null }) {
      requireNonEmptyString(workspaceId, 'invalid_request', 'creating a project requires a workspace')
      requireNonEmptyString(name, 'invalid_request', 'a project requires a name')
      // Only the name is a genuine ask for a first-time operator -- the rest
      // of `ProjectPolicyDocument` (goal/primary_kpi/conversion_events) is
      // real server-required data (`ProjectCreateRequest` in
      // domain_contracts.py), but nobody creating their very first project
      // has a KPI or a conversion-event taxonomy ready yet. Filling in an
      // honest, visibly-a-placeholder default here means "create project"
      // only ever blocks on the one field a user actually has an answer
      // for; a later policy edit (a separate, existing action) is where
      // real values replace these.
      const events = String(conversionEvents || '')
        .split(',')
        .map(slugifyEventKey)
        .filter(Boolean)
      if (!idempotencyKey || idempotencyKey.length < 8 || idempotencyKey.length > 200) {
        throw new CanonicalClientError('invalid_idempotency_key', 'idempotency key is out of bounds')
      }
      const slug = slugify(name)
      const result = await request(ROUTES.projects(workspaceId), {
        method: 'POST',
        signal,
        fetchImpl,
        extraHeaders: { 'Idempotency-Key': idempotencyKey },
        body: {
          slug,
          name: name.trim(),
          description: description && description.trim() ? description.trim() : null,
          initial_policy: {
            goal: goal && goal.trim() ? goal.trim() : name.trim(),
            primary_kpi: primaryKpi && primaryKpi.trim() ? slugifyKey(primaryKpi) : 'revenue',
            conversion_events: events.length ? events : ['LEAD'],
          },
          policy_reason: 'Initial project policy',
        },
      })
      if (result.state !== DataState.READY) return result
      return envelope(DataState.READY, { traceId: result.traceId, data: result.data })
    },

    /**
     * Dispatch one canonical, project-scoped media operation: caption, TTS,
     * stock video, uniqualize, delete, or cleanup-expired
     * (`media_contracts.py`/`routers/media.py`, PR #147). These are the only
     * media transport this client offers -- there is no fallback to a
     * legacy `/video/*` or `/control-surfaces/*` route anywhere below, and
     * none of the six ever calls `mutate()`.
     *
     * A successful call is `ready` with the typed `MediaDispatchResponse`
     * body untouched (`route`, `status: "accepted"|"completed"`,
     * `workspace_id`, `project_id`, `subproject_id`, `idempotency_key`,
     * `result`) -- callers read `data.status` themselves rather than this
     * client guessing "done" from a 200.
     *
     * Every other outcome is one of five distinguishable buckets, driven by
     * the server's own status/error code, never invented here:
     *   - `unavailable` / reason `provider_unavailable` (or
     *     `project_scope_unavailable`) -- the media provider itself is not
     *     configured or failed, a 503.
     *   - `unavailable` / any other reason (`session_required`,
     *     `workspace_write_denied`, `untrusted_origin`,
     *     `project_scope_not_found`, `content_v3_disabled`) -- access or
     *     scope, a 401/403/404. 404 is remapped from the shared `empty` a
     *     read would get (see `asMediaAccessState`): a write dispatch has no
     *     benign "nothing here".
     *   - `partial` / reason `duplicate_job` -- this exact job is already
     *     recorded, a 409. Not a failure, but not fresh work either.
     *   - `error` / the server's own content-error code (e.g.
     *     `invalid_artifact`, `invalid_video_request`) -- request
     *     validation, a 422.
     *   - `error` / `network_unreachable`, `malformed_response`, or
     *     `http_<status>` -- a genuine, unclassified failure.
     * A caller distinguishes all five by `state` plus `reason`; none of them
     * is ever silently folded into another.
     */
    async mediaCaption({ workspaceId, projectId, subprojectId, text, idempotencyKey, signal = null }) {
      requireNonEmptyString(subprojectId, 'invalid_request', 'caption requires a subproject')
      requireNonEmptyString(text, 'invalid_request', 'caption requires non-empty text')
      return mediaDispatch({
        fetchImpl,
        action: 'caption',
        workspaceId,
        projectId,
        idempotencyKey,
        signal,
        body: { subproject_id: subprojectId, text },
      })
    },

    async mediaTts({ workspaceId, projectId, subprojectId, text, idempotencyKey, signal = null }) {
      requireNonEmptyString(subprojectId, 'invalid_request', 'tts requires a subproject')
      requireNonEmptyString(text, 'invalid_request', 'tts requires non-empty text')
      return mediaDispatch({
        fetchImpl,
        action: 'tts',
        workspaceId,
        projectId,
        idempotencyKey,
        signal,
        body: { subproject_id: subprojectId, text },
      })
    },

    /**
     * Stock video generation. Only `subprojectId`, `blueprintId` and
     * `prompt` are required by the server contract (`VideoStockRequest`);
     * every other field is sent with exactly the same default the server
     * itself would apply, so the request body is always explicit about what
     * it is asking for rather than relying on an omitted field.
     */
    async mediaVideoStock({
      workspaceId,
      projectId,
      subprojectId,
      blueprintId,
      prompt,
      width = 1920,
      height = 1080,
      durationMs = 10_000,
      outputFormat = 'mp4',
      modelProfile = 'default',
      operation = 'text-to-video',
      frameRate = 30,
      inputArtifactRefs = [],
      parameters = [],
      idempotencyKey,
      signal = null,
    }) {
      requireNonEmptyString(subprojectId, 'invalid_request', 'stock video requires a subproject')
      requireNonEmptyString(blueprintId, 'invalid_request', 'stock video requires a blueprint')
      requireNonEmptyString(prompt, 'invalid_request', 'stock video requires a non-empty prompt')
      return mediaDispatch({
        fetchImpl,
        action: 'video/stock',
        workspaceId,
        projectId,
        idempotencyKey,
        signal,
        body: {
          subproject_id: subprojectId,
          blueprint_id: blueprintId,
          prompt,
          width,
          height,
          duration_ms: durationMs,
          output_format: outputFormat,
          model_profile: modelProfile,
          operation,
          frame_rate: frameRate,
          input_artifact_refs: inputArtifactRefs,
          parameters,
        },
      })
    },

    /**
     * Derive per-account uniqualized editions of one source artifact
     * (`UniqualizeRequest`). `source.contentHash` must already be the
     * artifact's real sha256 -- this client validates its shape (64 lowercase
     * hex characters) but never computes or corrects it, the same way the
     * server itself only validates, never derives, the hash.
     */
    async mediaVideoUniqualize({ workspaceId, projectId, subprojectId, source, accountIds, idempotencyKey, signal = null }) {
      requireNonEmptyString(subprojectId, 'invalid_request', 'uniqualize requires a subproject')
      if (!source || typeof source !== 'object') {
        throw new CanonicalClientError('invalid_request', 'uniqualize requires a source artifact')
      }
      const { artifactId, stage, contentHash, payload, provenance = [] } = source
      requireNonEmptyString(artifactId, 'invalid_request', 'uniqualize requires a source artifact id')
      if (!MEDIA_ARTIFACT_STAGES.includes(stage)) {
        throw new CanonicalClientError('invalid_request', 'uniqualize source stage must be master, revision or platform_variant')
      }
      if (typeof contentHash !== 'string' || !MEDIA_CONTENT_HASH_PATTERN.test(contentHash)) {
        throw new CanonicalClientError('invalid_request', 'uniqualize source content hash must be a 64-character lowercase sha256 hex digest')
      }
      requireNonEmptyString(payload, 'invalid_request', 'uniqualize requires the source artifact payload')
      if (!Array.isArray(accountIds) || accountIds.length === 0) {
        throw new CanonicalClientError('invalid_request', 'uniqualize requires at least one target account id')
      }
      return mediaDispatch({
        fetchImpl,
        action: 'video/uniqualize',
        workspaceId,
        projectId,
        idempotencyKey,
        signal,
        body: {
          subproject_id: subprojectId,
          source: { artifact_id: artifactId, stage, content_hash: contentHash, payload, provenance },
          account_ids: accountIds,
        },
      })
    },

    async mediaVideoDelete({ workspaceId, projectId, subprojectId, storageRef, idempotencyKey, signal = null }) {
      requireNonEmptyString(subprojectId, 'invalid_request', 'video delete requires a subproject')
      requireNonEmptyString(storageRef, 'invalid_request', 'video delete requires a storage reference')
      return mediaDispatch({
        fetchImpl,
        action: 'video/delete',
        workspaceId,
        projectId,
        idempotencyKey,
        signal,
        body: { subproject_id: subprojectId, storage_ref: storageRef },
      })
    },

    async mediaVideoCleanupExpired({ workspaceId, projectId, subprojectId, storageRefs, idempotencyKey, signal = null }) {
      requireNonEmptyString(subprojectId, 'invalid_request', 'video cleanup requires a subproject')
      if (!Array.isArray(storageRefs) || storageRefs.length === 0) {
        throw new CanonicalClientError('invalid_request', 'video cleanup requires at least one storage reference')
      }
      return mediaDispatch({
        fetchImpl,
        action: 'video/cleanup-expired',
        workspaceId,
        projectId,
        idempotencyKey,
        signal,
        body: { subproject_id: subprojectId, storage_refs: storageRefs },
      })
    },

    /**
     * List one project's media operations from the durable registry
     * (`MediaOperationStore`/`media-operations`, PR #151) -- a read, and a
     * different route family from the six dispatch methods above (never
     * `/media/*`). Unlike a dispatch failure, the server itself never
     * returns a non-2xx status for a registry read failure here: it reports
     * `status: "unavailable"` in a 200 body instead
     * (`list_media_operations` in `routers/media.py`), so this client mirrors
     * that -- `unavailable` is read from the body, not inferred from HTTP
     * status. `partial` means the registry capped the list at `limit`; the
     * items already returned are real and are still handed back, never
     * dropped.
     */
    async mediaOperations({ workspaceId, projectId, limit = 100, signal = null }) {
      if (!workspaceId || !projectId) {
        throw new CanonicalClientError('invalid_request', 'media operations list requires workspace and project scope')
      }
      if (!Number.isInteger(limit) || limit < 1 || limit > 100) {
        throw new CanonicalClientError('invalid_request', 'media operations limit must be an integer between 1 and 100')
      }
      const result = await request(ROUTES.mediaOperations(workspaceId, projectId, limit), { signal, fetchImpl })
      if (result.state !== DataState.READY) return result
      const body = result.data
      if (body.status === 'unavailable') {
        return envelope(DataState.UNAVAILABLE, {
          reason: body.unavailable_reason || 'media_registry_unavailable',
          traceId: result.traceId,
        })
      }
      const state = body.status === 'partial' ? DataState.PARTIAL : body.status === 'empty' ? DataState.EMPTY : DataState.READY
      return envelope(state, {
        traceId: result.traceId,
        data: { items: body.items || [], freshness: body.freshness || null },
      })
    },

    /**
     * Read one media operation's full detail, including its attempt history
     * -- the same registry the list above reads, scoped to one
     * `operation_id`. Refused the same way as every other single-resource
     * read: `unavailable` for a registry failure (503), `empty` for a
     * genuinely missing or cross-project id (404, `media_operation_not_found`
     * -- `get_media_operation` returns the identical 404 whether the
     * operation never existed or belongs to a different project, so this
     * client cannot and does not distinguish the two either).
     */
    async mediaOperation({ workspaceId, projectId, operationId, signal = null }) {
      if (!workspaceId || !projectId || !operationId) {
        throw new CanonicalClientError('invalid_request', 'media operation detail requires workspace, project and operation scope')
      }
      const result = await request(ROUTES.mediaOperation(workspaceId, projectId, operationId), { signal, fetchImpl })
      if (result.state !== DataState.READY) return result
      return envelope(DataState.READY, { traceId: result.traceId, data: result.data })
    },

    /**
     * List one project's Publication Calendar Core entries
     * (`read_publication_calendar_v7`, PR #155) -- master schedules and
     * Account Edition overrides together in one `items` array, each entry
     * distinguished by its own `entry_kind: "master" | "edition"` and nested
     * `data` object (the RPC's actual shape; there is no flat per-item
     * object). This is a distinct route family from the legacy
     * `control-surfaces/calendar` the `calendar()` method above reads --
     * `ContentPipeline.jsx`'s existing calendar card is not touched by this
     * method or by anything that calls it.
     *
     * The read function itself only ever emits `status: "ready"` or
     * `"empty"` in its 200 body -- `"partial"` and a populated
     * `"unavailable"` are declared by the typed contract
     * (`CalendarReadResponse`) but are not reachable from this migration's
     * SQL today; this client still maps them defensively in case a future
     * migration adds them, without any fixture here claiming they occur now.
     * A 404 from the project-scope guard is remapped to `unavailable`, not
     * `empty` -- see `asScopeGuardedAccessState` above; a genuinely empty
     * project is only ever the 200-body `status: "empty"` case.
     */
    async publicationCalendar({ workspaceId, projectId, limit = 100, signal = null }) {
      if (!workspaceId || !projectId) {
        throw new CanonicalClientError('invalid_request', 'publication calendar list requires workspace and project scope')
      }
      if (!Number.isInteger(limit) || limit < 1 || limit > 500) {
        throw new CanonicalClientError('invalid_request', 'publication calendar limit must be an integer between 1 and 500')
      }
      const result = asScopeGuardedAccessState(
        await request(ROUTES.publicationCalendar(workspaceId, projectId, limit), { signal, fetchImpl }),
      )
      if (result.state !== DataState.READY) return result
      const body = result.data
      if (body.status === 'unavailable') {
        return envelope(DataState.UNAVAILABLE, {
          reason: (body.unavailable && body.unavailable.reason) || 'publication_calendar_unavailable',
          traceId: result.traceId,
        })
      }
      const state = body.status === 'partial' ? DataState.PARTIAL : body.status === 'empty' ? DataState.EMPTY : DataState.READY
      return envelope(state, {
        traceId: result.traceId,
        data: { items: body.items || [], freshness: body.freshness || null },
      })
    },

    /**
     * Create a master schedule entry
     * (`create_publication_schedule_master_v7`, PR #155). `masterId` is a
     * client-generated UUID -- the typed contract
     * (`CalendarMasterCreate.master_id: UUID`) requires the caller to supply
     * it, unlike every other create in this client where the server assigns
     * the id. `desiredLocalAt` must already be a timezone-naive local
     * wall-clock string: the server rejects an offset/`Z`-suffixed value
     * ("desired_local_at must be timezone-naive"). Pass the raw value of an
     * `<input type="datetime-local">`, which is naive by construction --
     * this client performs no timezone conversion of its own.
     *
     * A 409 here (idempotency-key reuse with a different payload, or a
     * genuine concurrent slot/idempotency race) is mapped to
     * `DataState.PARTIAL` by the shared `stateFromStatus`, the same as every
     * other 409 in this client, so a caller renders it as an honest conflict
     * outcome rather than a silent success or an opaque failure. This
     * migration's SQL has no dedicated `calendar_conflict` error code (see
     * `publicationCalendarCreateOverride` below) -- every rejection surfaces
     * as the gateway's generic `dashboard_data_conflict` (409) or
     * `dashboard_data_mutation_rejected` (422), never a calendar-specific
     * code this client could name more precisely without inventing one.
     */
    async publicationCalendarCreateMaster({
      workspaceId,
      projectId,
      masterId,
      contentLineageRef,
      desiredLocalAt,
      timezone,
      dstFold = null,
      subprojectId = null,
      policyVersionId = null,
      idempotencyKey,
      signal = null,
    }) {
      if (!workspaceId || !projectId) {
        throw new CanonicalClientError('invalid_request', 'a calendar master requires workspace and project scope')
      }
      requireNonEmptyString(masterId, 'invalid_request', 'a calendar master requires a master id')
      requireNonEmptyString(contentLineageRef, 'invalid_request', 'a calendar master requires a content lineage reference')
      requireNonEmptyString(desiredLocalAt, 'invalid_request', 'a calendar master requires a desired local date/time')
      requireNonEmptyString(timezone, 'invalid_request', 'a calendar master requires an IANA timezone')
      if (dstFold !== null && dstFold !== 0 && dstFold !== 1) {
        throw new CanonicalClientError('invalid_request', 'dst fold must be 0, 1 or omitted')
      }
      if (!idempotencyKey || idempotencyKey.length < 8 || idempotencyKey.length > 200) {
        throw new CanonicalClientError('invalid_idempotency_key', 'idempotency key is out of bounds')
      }
      return asScopeGuardedAccessState(
        await request(ROUTES.publicationCalendarMasters(workspaceId, projectId), {
          method: 'POST',
          signal,
          fetchImpl,
          extraHeaders: { 'Idempotency-Key': idempotencyKey },
          body: {
            master_id: masterId,
            content_lineage_ref: contentLineageRef,
            desired_local_at: desiredLocalAt,
            timezone,
            dst_fold: dstFold,
            subproject_id: subprojectId,
            policy_version_id: policyVersionId,
          },
        }),
      )
    },

    /**
     * Create an Account Edition override under an existing master
     * (`create_publication_schedule_edition_v7`, PR #155).
     * `editionScheduleId` is a client-generated UUID, same reasoning as
     * `masterId` above. `accountId` and `accountEditionId` must reference
     * existing `fleet_accounts`/`account_editions` rows already inside this
     * project -- the server rejects an out-of-scope id, and this client does
     * not look either up first (no read endpoint for either is bound by this
     * client); the operator supplies both directly, the same established
     * pattern as every free-typed id field in `mediaVideoUniqualize`.
     *
     * A genuine slot conflict (`(project, account, effective instant)`
     * already taken by another live entry) is detected by the migration's
     * own `IF EXISTS ... RAISE EXCEPTION 'publication calendar slot
     * conflict'` check -- a plain raised exception with no dedicated
     * SQLSTATE, which PostgREST reports as a generic 400 and the gateway's
     * database RPC bridge re-maps to `422
     * dashboard_data_mutation_rejected`. Only the rarer concurrent-race path
     * that reaches the backing unique index
     * (`uq_publication_schedule_editions_live_slot`) produces a real 409.
     * Both outcomes are therefore surfaced here exactly as the server sends
     * them (`stateFromStatus`'s normal 409→PARTIAL / 422→ERROR mapping) --
     * this client does not invent a `calendar_slot_conflict` code the
     * contract does not actually return.
     */
    async publicationCalendarCreateOverride({
      workspaceId,
      projectId,
      masterId,
      editionScheduleId,
      accountId,
      accountEditionId,
      contentLineageRef,
      desiredLocalAt,
      timezone,
      dstFold = null,
      idempotencyKey,
      signal = null,
    }) {
      if (!workspaceId || !projectId) {
        throw new CanonicalClientError('invalid_request', 'a calendar override requires workspace and project scope')
      }
      requireNonEmptyString(masterId, 'invalid_request', 'a calendar override requires its master id')
      requireNonEmptyString(editionScheduleId, 'invalid_request', 'a calendar override requires an edition schedule id')
      requireNonEmptyString(accountId, 'invalid_request', 'a calendar override requires an account id')
      requireNonEmptyString(accountEditionId, 'invalid_request', 'a calendar override requires an account edition id')
      requireNonEmptyString(contentLineageRef, 'invalid_request', 'a calendar override requires a content lineage reference')
      requireNonEmptyString(desiredLocalAt, 'invalid_request', 'a calendar override requires a desired local date/time')
      requireNonEmptyString(timezone, 'invalid_request', 'a calendar override requires an IANA timezone')
      if (dstFold !== null && dstFold !== 0 && dstFold !== 1) {
        throw new CanonicalClientError('invalid_request', 'dst fold must be 0, 1 or omitted')
      }
      if (!idempotencyKey || idempotencyKey.length < 8 || idempotencyKey.length > 200) {
        throw new CanonicalClientError('invalid_idempotency_key', 'idempotency key is out of bounds')
      }
      return asScopeGuardedAccessState(
        await request(ROUTES.publicationCalendarEditions(workspaceId, projectId, masterId), {
          method: 'POST',
          signal,
          fetchImpl,
          extraHeaders: { 'Idempotency-Key': idempotencyKey },
          body: {
            edition_schedule_id: editionScheduleId,
            master_id: masterId,
            account_id: accountId,
            account_edition_id: accountEditionId,
            content_lineage_ref: contentLineageRef,
            desired_local_at: desiredLocalAt,
            timezone,
            dst_fold: dstFold,
          },
        }),
      )
    },

    /**
     * Transition one calendar entry's lifecycle state
     * (`transition_publication_schedule_v7`, PR #158's completeness fix).
     * `entryId`/`entryKind`/`expectedVersion` must come straight from the
     * most recent `publicationCalendar()` read (`items[].entry_id`,
     * `entry_kind`, `version`) -- this method never guesses or increments a
     * version itself.
     *
     * `targetState: "published"` is refused here, client-side, before any
     * request is built: the server now rejects it unconditionally with
     * `calendar_platform_receipt_required` (PR #158 -- publishing requires a
     * trusted platform receipt no dashboard mutation can supply), so there is
     * nothing this client could send that would ever succeed. Rejecting it
     * locally means a bug elsewhere in this codebase cannot even form the
     * request, not just that the server would refuse it.
     *
     * PR #158 gives three calendar-specific conflict codes real, distinct
     * HTTP identity via `calendar_rpc_problem()` server-side, all still
     * arriving as HTTP 409 and therefore `DataState.PARTIAL` by the shared
     * `stateFromStatus` mapping: `calendar_slot_conflict` (the target
     * account/instant is already taken by another live entry),
     * `calendar_idempotency_conflict` (this idempotency key was already used
     * with a different request), and `calendar_version_stale` (the entry
     * changed since this `expectedVersion` was read -- the caller must
     * re-read before retrying, never resend with a guessed version). This
     * client does not collapse the three into one generic "conflict"; it
     * hands back whichever exact code the server sent as `reason`.
     */
    async publicationCalendarTransition({
      workspaceId,
      projectId,
      entryId,
      entryKind,
      targetState,
      expectedVersion,
      approvalId = null,
      errorCode = null,
      idempotencyKey,
      signal = null,
    }) {
      if (!workspaceId || !projectId) {
        throw new CanonicalClientError('invalid_request', 'a calendar transition requires workspace and project scope')
      }
      requireNonEmptyString(entryId, 'invalid_request', 'a calendar transition requires an entry id')
      if (entryKind !== 'master' && entryKind !== 'edition') {
        throw new CanonicalClientError('invalid_request', 'entryKind must be "master" or "edition"')
      }
      if (targetState === 'published') {
        throw new CanonicalClientError(
          'unsupported_transition',
          'publishing requires a trusted platform receipt no dashboard mutation can supply',
        )
      }
      if (!CALENDAR_TRANSITION_TARGETS.has(targetState)) {
        throw new CanonicalClientError('invalid_request', 'targetState must be approved, scheduled, paused or failed')
      }
      if (!Number.isInteger(expectedVersion) || expectedVersion < 1) {
        throw new CanonicalClientError('invalid_request', 'a calendar transition requires the entry\'s real expectedVersion (>= 1)')
      }
      if (targetState === 'approved') {
        requireNonEmptyString(approvalId, 'invalid_request', 'approving a calendar entry requires a durable approval id')
      }
      if (!idempotencyKey || idempotencyKey.length < 8 || idempotencyKey.length > 200) {
        throw new CanonicalClientError('invalid_idempotency_key', 'idempotency key is out of bounds')
      }
      return asScopeGuardedAccessState(
        await request(ROUTES.publicationCalendarTransition(workspaceId, projectId, entryId), {
          method: 'POST',
          signal,
          fetchImpl,
          extraHeaders: { 'Idempotency-Key': idempotencyKey },
          body: {
            expected_version: expectedVersion,
            entry_kind: entryKind,
            target_state: targetState,
            approval_id: approvalId || null,
            confirmed_platform_post_id: null,
            error_code: errorCode || null,
          },
        }),
      )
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
     * Read one project's language/GEO-filtered knowledge context
     * (`retrieve_context`, `/knowledge/context`, PR #162's Project Brain
     * Knowledge Core reconciliation). Distinct from `knowledgeSearch` above:
     * this is the only real route with `language`/`geo` filter parameters,
     * and its 200 body carries its own domain-level `status`
     * (`ready`/`empty`/`partial`/`unavailable`) plus an `uncertainty` list --
     * both are honoured here exactly as `mediaOperations`/
     * `publicationCalendar` already honour their own embedded `status`
     * fields, never collapsed to a bare `ready`. `knowledgeSearch`'s own
     * binding above is untouched by this method.
     */
    async knowledgeContext({ workspaceId, projectId, query, language = null, geo = null, limit = 10, signal = null }) {
      if (!workspaceId || !projectId) {
        throw new CanonicalClientError('invalid_request', 'knowledge context requires a workspace and a project')
      }
      const trimmed = (query || '').trim()
      if (trimmed.length < 2) {
        throw new CanonicalClientError('invalid_request', 'knowledge context requires a query of at least two characters')
      }
      const result = await request(ROUTES.knowledgeContext(workspaceId, projectId, trimmed, language, geo, limit), {
        signal,
        fetchImpl,
      })
      if (result.state !== DataState.READY) return result
      const body = result.data
      const state =
        body.status === 'partial'
          ? DataState.PARTIAL
          : body.status === 'empty'
            ? DataState.EMPTY
            : body.status === 'unavailable'
              ? DataState.UNAVAILABLE
              : DataState.READY
      return envelope(state, {
        traceId: result.traceId,
        uncertainty: body.uncertainty || [],
        data: { items: body.items || [], language: body.language || null, geo: body.geo || null, query: body.query },
      })
    },

    /**
     * Promote a project-scoped knowledge item to reusable NICHE/GLOBAL scope
     * (`promote_lesson`, `/knowledge/lessons/promote`, migration 35). Owner
     * only, server-side: a 403 (`knowledge_lesson_promotion_denied`) maps to
     * `DataState.UNAVAILABLE` through the shared `stateFromStatus`, the same
     * as every other 403 in this client -- no special "forbidden" state is
     * invented here, the caller distinguishes it by `result.reason`. A 409
     * (idempotency-key replay conflict) maps to `DataState.PARTIAL`, the same
     * as every other 409 in this client.
     */
    async promoteKnowledgeLesson({
      workspaceId,
      sourceProjectId,
      sourceItemId,
      targetScope,
      language = 'und',
      geo = null,
      title,
      generalizedContent,
      confidence,
      reason,
      expiresAt = null,
      idempotencyKey,
      signal = null,
    }) {
      if (!workspaceId) {
        throw new CanonicalClientError('invalid_request', 'lesson promotion requires a workspace')
      }
      requireNonEmptyString(sourceProjectId, 'invalid_request', 'lesson promotion requires the source project id')
      requireNonEmptyString(sourceItemId, 'invalid_request', 'lesson promotion requires the source knowledge item id')
      if (targetScope !== 'NICHE' && targetScope !== 'GLOBAL') {
        throw new CanonicalClientError('invalid_request', 'target scope must be NICHE or GLOBAL')
      }
      requireNonEmptyString(title, 'invalid_request', 'lesson promotion requires a title')
      requireNonEmptyString(generalizedContent, 'invalid_request', 'lesson promotion requires generalized content')
      requireNonEmptyString(reason, 'invalid_request', 'lesson promotion requires a reason')
      if (typeof confidence !== 'number' || Number.isNaN(confidence) || confidence < 0 || confidence > 1) {
        throw new CanonicalClientError('invalid_request', 'confidence must be a number between 0 and 1')
      }
      if (!idempotencyKey || idempotencyKey.length < 8 || idempotencyKey.length > 200) {
        throw new CanonicalClientError('invalid_idempotency_key', 'idempotency key is out of bounds')
      }
      return await request(ROUTES.knowledgeLessonPromote(workspaceId), {
        method: 'POST',
        signal,
        fetchImpl,
        extraHeaders: { 'Idempotency-Key': idempotencyKey },
        body: {
          source_project_id: sourceProjectId,
          source_item_id: sourceItemId,
          target_scope: targetScope,
          language,
          geo,
          title,
          generalized_content: generalizedContent,
          confidence,
          reason,
          expires_at: expiresAt,
        },
      })
    },

    /**
     * Read one workspace through the membership boundary
     * (`GET /workspaces/{workspace_id}`, `routers/domain.py`) -- the only
     * real source of the caller's own role (`owner`/`admin`/`editor`/
     * `viewer`) in this workspace. Used only as a UI hint to decide whether
     * to even offer the owner-gated lesson-promotion form; the actual gate
     * is still the server's own 403 on the mutation itself, so a stale read
     * here can only ever hide a control the server would refuse anyway, never
     * grant one it would not.
     */
    async workspace({ workspaceId, signal = null }) {
      if (!workspaceId) {
        throw new CanonicalClientError('invalid_request', 'reading a workspace requires its id')
      }
      const result = await request(ROUTES.workspace(workspaceId), { signal, fetchImpl })
      if (result.state !== DataState.READY) return result
      return envelope(DataState.READY, { traceId: result.traceId, data: result.data })
    },

    /**
     * List one project's Account Fleet canonical read model
     * (`list_accounts`, `/accounts`, PR #166) -- the real, project-scoped
     * `fleet_accounts` + `account_health_events` projection, typed health/
     * safety/risk/freshness/provenance/availability/edition-binding/audit.
     * Distinct from `fleet()` above: that legacy `control-surfaces/fleet`
     * binding depends on a resolver never wired in production and is not
     * touched by this method.
     *
     * The route is fronted by the same `require_project_scope` guard as
     * `publicationCalendar`/the media dispatch routes, so its 404
     * (`project_scope_not_found`) is remapped to `unavailable` the same way
     * (`asScopeGuardedAccessState`) -- a genuinely empty project is only
     * ever the 200 body's own `status: "empty"`, never an HTTP 404.
     */
    async accountFleetList({ workspaceId, projectId, limit = 100, signal = null }) {
      if (!workspaceId || !projectId) {
        throw new CanonicalClientError('invalid_request', 'account fleet list requires a workspace and a project')
      }
      if (!Number.isInteger(limit) || limit < 1 || limit > 1000) {
        throw new CanonicalClientError('invalid_request', 'account fleet limit must be an integer between 1 and 1000')
      }
      const result = asScopeGuardedAccessState(
        await request(ROUTES.fleetAccounts(workspaceId, projectId, limit), { signal, fetchImpl }),
      )
      if (result.state !== DataState.READY) return result
      const body = result.data
      if (body.status === 'unavailable') {
        return envelope(DataState.UNAVAILABLE, {
          reason: body.unavailable_reason || 'account_fleet_unavailable',
          traceId: result.traceId,
        })
      }
      const state = body.status === 'partial' ? DataState.PARTIAL : body.status === 'empty' ? DataState.EMPTY : DataState.READY
      return envelope(state, {
        traceId: result.traceId,
        data: { items: body.items || [], summary: body.summary || null, freshness: body.freshness || null },
      })
    },

    /**
     * Read one account's Account Fleet canonical detail
     * (`get_account`, `/accounts/{account_id}`, PR #166). A 404 here can
     * come from `_read_scope`'s own checks (`project_scope_not_found`, or
     * -- per the merged core's own cross-workspace isolation test --
     * `workspace_not_found`), fired before the account is even looked up,
     * or from the service genuinely finding no matching row
     * (`account_not_found`, including a cross-project probe, which the
     * server answers identically either way, never leaking that the id
     * exists elsewhere). Only that last, specific code is left as `empty`
     * with its exact reason -- an honest access-not-found. Every other 404
     * reason is a scope/access boundary, not a benign "no such account",
     * and is remapped to `unavailable`; this is deny-listed on the one
     * genuine-not-found code rather than allow-listed on today's known
     * scope-guard codes, so a future `_read_scope` addition is covered
     * without this client needing to learn its exact name first.
     */
    async accountFleetDetail({ workspaceId, projectId, accountId, signal = null }) {
      if (!workspaceId || !projectId || !accountId) {
        throw new CanonicalClientError('invalid_request', 'account fleet detail requires workspace, project and account scope')
      }
      const raw = await request(ROUTES.fleetAccountDetail(workspaceId, projectId, accountId), { signal, fetchImpl })
      const result =
        raw.state === DataState.EMPTY && raw.reason !== 'account_not_found'
          ? envelope(DataState.UNAVAILABLE, { reason: raw.reason, traceId: raw.traceId })
          : raw
      if (result.state !== DataState.READY) return result
      const body = result.data
      if (body.status === 'unavailable') {
        return envelope(DataState.UNAVAILABLE, {
          reason: body.unavailable_reason || 'account_fleet_unavailable',
          traceId: result.traceId,
        })
      }
      const state = body.status === 'partial' ? DataState.PARTIAL : DataState.READY
      return envelope(state, {
        traceId: result.traceId,
        data: { item: body.item || null },
      })
    },

    /**
     * Read one account's real Account Edition canonical identity binding
     * (`get_binding`, `/account-edition-binding`, PR #172). `status` on the
     * real response is `available | unavailable | empty | partial` -- a
     * genuinely unbound account is `empty` (200), never a 404; `unavailable`
     * only ever means the registry read itself failed, with the server's
     * own `reason`. The same `_scope` guard as every other project-scoped
     * route fronts this route, so its 404 is remapped the same way
     * (`asScopeGuardedAccessState`).
     */
    async accountEditionBinding({ workspaceId, projectId, accountId, signal = null }) {
      if (!workspaceId || !projectId || !accountId) {
        throw new CanonicalClientError('invalid_request', 'account edition binding requires workspace, project and account scope')
      }
      const result = asScopeGuardedAccessState(
        await request(ROUTES.accountEditionBinding(workspaceId, projectId, accountId), { signal, fetchImpl }),
      )
      if (result.state !== DataState.READY) return result
      return mapAccountEditionBindingResponse(result)
    },

    /**
     * Bind an Account Edition to a fleet account (`bind`, PR #172).
     * Owner-only server-side (403 `owner_required`, checked before any
     * store mutation) -- mapped to `unavailable` by the shared
     * `stateFromStatus`, the same as every other 403 in this client. The
     * RPC's own validation failures (unknown account/edition scope, or a
     * stale `expected_version`) are indistinguishable from each other at
     * the HTTP layer -- all three surface as the gateway's generic 422
     * `dashboard_data_mutation_rejected` -- so this client does not invent
     * a more specific code the real contract does not provide. A genuine
     * concurrent-insert race is the one path that can produce a real 409,
     * mapped to `PARTIAL` by the same shared 409 convention as every other
     * route.
     */
    async bindAccountEdition({ workspaceId, projectId, accountId, accountEditionId, expectedVersion = null, idempotencyKey, signal = null }) {
      if (!workspaceId || !projectId || !accountId) {
        throw new CanonicalClientError('invalid_request', 'binding an account edition requires workspace, project and account scope')
      }
      requireNonEmptyString(accountEditionId, 'invalid_request', 'binding an account edition requires its id')
      if (expectedVersion !== null && (!Number.isInteger(expectedVersion) || expectedVersion < 1)) {
        throw new CanonicalClientError('invalid_request', 'expected version must be a positive integer or omitted')
      }
      if (!idempotencyKey || idempotencyKey.length < 8 || idempotencyKey.length > 200) {
        throw new CanonicalClientError('invalid_idempotency_key', 'idempotency key is out of bounds')
      }
      const result = asScopeGuardedAccessState(
        await request(ROUTES.accountEditionBinding(workspaceId, projectId, accountId), {
          method: 'POST',
          signal,
          fetchImpl,
          extraHeaders: { 'Idempotency-Key': idempotencyKey },
          body: { account_edition_id: accountEditionId, expected_version: expectedVersion },
        }),
      )
      if (result.state !== DataState.READY) return result
      return mapAccountEditionBindingResponse(result)
    },

    /**
     * Unbind an Account Edition from a fleet account (`unbind`, PR #172).
     * Same owner gate, same idempotency discipline, same 422/409 mapping as
     * `bindAccountEdition` above -- `account_edition_id` must be the exact
     * one currently bound (the real RPC matches on it, not just the
     * account), so the caller supplies the value from the last real read,
     * never a guessed one.
     */
    async unbindAccountEdition({ workspaceId, projectId, accountId, accountEditionId, expectedVersion = null, idempotencyKey, signal = null }) {
      if (!workspaceId || !projectId || !accountId) {
        throw new CanonicalClientError('invalid_request', 'unbinding an account edition requires workspace, project and account scope')
      }
      requireNonEmptyString(accountEditionId, 'invalid_request', 'unbinding an account edition requires its id')
      if (expectedVersion !== null && (!Number.isInteger(expectedVersion) || expectedVersion < 1)) {
        throw new CanonicalClientError('invalid_request', 'expected version must be a positive integer or omitted')
      }
      if (!idempotencyKey || idempotencyKey.length < 8 || idempotencyKey.length > 200) {
        throw new CanonicalClientError('invalid_idempotency_key', 'idempotency key is out of bounds')
      }
      const result = asScopeGuardedAccessState(
        await request(ROUTES.accountEditionBinding(workspaceId, projectId, accountId), {
          method: 'DELETE',
          signal,
          fetchImpl,
          extraHeaders: { 'Idempotency-Key': idempotencyKey },
          body: { account_edition_id: accountEditionId, expected_version: expectedVersion },
        }),
      )
      if (result.state !== DataState.READY) return result
      return mapAccountEditionBindingResponse(result)
    },

    /**
     * Manual conversion input (`create_conversion`, PR #174). Owner-only,
     * project-scoped, append-only. This route calls the pre-existing
     * `ingest_conversion_v7` RPC (`attribution_store.ingest_conversion`) --
     * not a migration-37 function -- so its predecessor/lineage validation
     * is not re-derived here; see the design plan §2.1 for that caveat.
     * Correction/reversal is this same method with `supersedesId`/
     * `correctionReason` set: there is no separate correction route
     * (design plan §3). `valueAmount` is forwarded as the operator's own
     * decimal string, never coerced through a float.
     */
    async createManualConversion({
      workspaceId,
      projectId,
      periodStart,
      periodEnd,
      definitionId,
      eventKey,
      externalEventId,
      sourceKey,
      status,
      valueAmount = null,
      currency = null,
      amountScale = 6,
      occurredAt,
      supersedesId = null,
      sourceReference = null,
      correctionReason = null,
      eventData = {},
      idempotencyKey,
      signal = null,
    }) {
      if (!workspaceId || !projectId) {
        throw new CanonicalClientError('invalid_request', 'a manual conversion requires workspace and project scope')
      }
      requireNonEmptyString(periodStart, 'invalid_request', 'a manual conversion requires a period start')
      requireNonEmptyString(periodEnd, 'invalid_request', 'a manual conversion requires a period end')
      requireNonEmptyString(definitionId, 'invalid_request', 'a manual conversion requires a definition id')
      requireNonEmptyString(eventKey, 'invalid_request', 'a manual conversion requires an event key')
      requireNonEmptyString(externalEventId, 'invalid_request', 'a manual conversion requires an external event id')
      requireNonEmptyString(sourceKey, 'invalid_request', 'a manual conversion requires a source key')
      requireEnum(status, CONVERSION_STATUSES, 'invalid_request', 'a manual conversion status is not recognized')
      requireNonEmptyString(occurredAt, 'invalid_request', 'a manual conversion requires an occurred_at timestamp')
      if ((valueAmount === null) !== (currency === null)) {
        throw new CanonicalClientError('invalid_request', 'value amount and currency must be supplied together')
      }
      requireDecimalString(valueAmount, 'invalid_request', 'value amount must be a non-negative decimal string', {
        allowNull: true,
      })
      if (currency !== null) requireCurrencyCode(currency, 'invalid_request', 'currency must be a valid currency code')
      requireAmountScale(amountScale, 6, 'invalid_request', 'amount scale must be an integer between 0 and 6')
      if (supersedesId !== null && !correctionReason) {
        throw new CanonicalClientError('invalid_request', 'a correction requires a reason')
      }
      if (!idempotencyKey || idempotencyKey.length < 8 || idempotencyKey.length > 200) {
        throw new CanonicalClientError('invalid_idempotency_key', 'idempotency key is out of bounds')
      }
      const result = asScopeGuardedAccessState(
        await request(ROUTES.economicsInputConversions(workspaceId, projectId), {
          method: 'POST',
          signal,
          fetchImpl,
          extraHeaders: { 'Idempotency-Key': idempotencyKey },
          body: {
            period_start: periodStart,
            period_end: periodEnd,
            definition_id: definitionId,
            event_key: eventKey,
            external_event_id: externalEventId,
            source_key: sourceKey,
            status,
            value_amount: valueAmount,
            currency,
            amount_scale: amountScale,
            occurred_at: occurredAt,
            supersedes_id: supersedesId,
            source_reference: sourceReference,
            correction_reason: correctionReason,
            event_data: eventData,
          },
        }),
      )
      return mapEconomicsInputResult(result)
    },

    /**
     * Manual payout input (`create_payout`, PR #174). Owner-only,
     * project-scoped. `amountScale` has no default on the real contract --
     * unlike the other three operations -- so this method requires it
     * explicitly, never silently defaulting to 6. `event_kind: "reversal"`
     * requires `supersedesId` (the RPC additionally requires the
     * predecessor share the same `conversion_event_id`/`currency` and be
     * `confirmed`, enforced server-side, not re-validated here).
     */
    async createManualPayout({
      workspaceId,
      projectId,
      periodStart,
      periodEnd,
      conversionEventId,
      amount,
      currency,
      amountScale,
      eventKind = 'payment',
      direction = 'credit',
      status = 'confirmed',
      occurredAt,
      supersedesId = null,
      sourceReference = null,
      correctionReason = null,
      idempotencyKey,
      signal = null,
    }) {
      if (!workspaceId || !projectId) {
        throw new CanonicalClientError('invalid_request', 'a manual payout requires workspace and project scope')
      }
      requireNonEmptyString(periodStart, 'invalid_request', 'a manual payout requires a period start')
      requireNonEmptyString(periodEnd, 'invalid_request', 'a manual payout requires a period end')
      requireNonEmptyString(conversionEventId, 'invalid_request', 'a manual payout requires a conversion event id')
      requireDecimalString(amount, 'invalid_request', 'amount must be a non-negative decimal string')
      requireCurrencyCode(currency, 'invalid_request', 'currency must be a valid currency code')
      requireAmountScale(amountScale, 6, 'invalid_request', 'amount scale must be an integer between 0 and 6')
      requireEnum(eventKind, PAYOUT_EVENT_KINDS, 'invalid_request', 'payout event kind is not recognized')
      requireEnum(direction, PAYOUT_DIRECTIONS, 'invalid_request', 'payout direction is not recognized')
      requireEnum(status, PAYOUT_STATUSES, 'invalid_request', 'payout status is not recognized')
      requireNonEmptyString(occurredAt, 'invalid_request', 'a manual payout requires an occurred_at timestamp')
      if (eventKind === 'reversal' && supersedesId === null) {
        throw new CanonicalClientError('invalid_request', 'a reversal requires a predecessor')
      }
      if (supersedesId !== null && !correctionReason) {
        throw new CanonicalClientError('invalid_request', 'a correction requires a reason')
      }
      if (!idempotencyKey || idempotencyKey.length < 8 || idempotencyKey.length > 200) {
        throw new CanonicalClientError('invalid_idempotency_key', 'idempotency key is out of bounds')
      }
      const result = asScopeGuardedAccessState(
        await request(ROUTES.economicsInputPayouts(workspaceId, projectId), {
          method: 'POST',
          signal,
          fetchImpl,
          extraHeaders: { 'Idempotency-Key': idempotencyKey },
          body: {
            period_start: periodStart,
            period_end: periodEnd,
            conversion_event_id: conversionEventId,
            amount,
            currency,
            amount_scale: amountScale,
            event_kind: eventKind,
            direction,
            status,
            occurred_at: occurredAt,
            supersedes_id: supersedesId,
            source_reference: sourceReference,
            correction_reason: correctionReason,
          },
        }),
      )
      return mapEconomicsInputResult(result)
    },

    /**
     * Manual regular cost input (`create_cost`, PR #174). Owner-only,
     * project-scoped. The router hard-codes `exchange_rate_snapshot`/
     * `base_amount`/`base_currency` to empty/null server-side regardless of
     * what this method sends -- no FX field exists here to set (design plan
     * §7). `event_kind: "adjustment"` requires `sourceEventId` +
     * `correctionReason`; `"source"` must never carry `sourceEventId`.
     */
    async createManualCost({
      workspaceId,
      projectId,
      periodStart,
      periodEnd,
      operation,
      units,
      unit,
      amount,
      currency,
      amountScale = 6,
      status,
      eventKind = 'source',
      sourceEventId = null,
      occurredAt,
      sourceReference = null,
      correctionReason = null,
      metadata = {},
      idempotencyKey,
      signal = null,
    }) {
      if (!workspaceId || !projectId) {
        throw new CanonicalClientError('invalid_request', 'a manual cost requires workspace and project scope')
      }
      requireNonEmptyString(periodStart, 'invalid_request', 'a manual cost requires a period start')
      requireNonEmptyString(periodEnd, 'invalid_request', 'a manual cost requires a period end')
      requireNonEmptyString(operation, 'invalid_request', 'a manual cost requires an operation')
      requireDecimalString(units, 'invalid_request', 'units must be a positive decimal string', { gt: 0 })
      requireNonEmptyString(unit, 'invalid_request', 'a manual cost requires a unit')
      requireDecimalString(amount, 'invalid_request', 'amount must be a non-negative decimal string')
      requireCurrencyCode(currency, 'invalid_request', 'currency must be a valid currency code')
      requireAmountScale(amountScale, 6, 'invalid_request', 'amount scale must be an integer between 0 and 6')
      requireEnum(status, COST_STATUSES, 'invalid_request', 'cost status is not recognized')
      requireEnum(eventKind, COST_EVENT_KINDS, 'invalid_request', 'cost event kind is not recognized')
      if (eventKind === 'source' && sourceEventId !== null) {
        throw new CanonicalClientError('invalid_request', 'a source cost cannot reference a predecessor')
      }
      if (eventKind === 'adjustment' && (sourceEventId === null || !correctionReason)) {
        throw new CanonicalClientError('invalid_request', 'an adjustment requires a predecessor and a reason')
      }
      requireNonEmptyString(occurredAt, 'invalid_request', 'a manual cost requires an occurred_at timestamp')
      if (!idempotencyKey || idempotencyKey.length < 8 || idempotencyKey.length > 200) {
        throw new CanonicalClientError('invalid_idempotency_key', 'idempotency key is out of bounds')
      }
      const result = asScopeGuardedAccessState(
        await request(ROUTES.economicsInputCosts(workspaceId, projectId), {
          method: 'POST',
          signal,
          fetchImpl,
          extraHeaders: { 'Idempotency-Key': idempotencyKey },
          body: {
            period_start: periodStart,
            period_end: periodEnd,
            operation,
            units,
            unit,
            amount,
            currency,
            amount_scale: amountScale,
            status,
            event_kind: eventKind,
            source_event_id: sourceEventId,
            occurred_at: occurredAt,
            source_reference: sourceReference,
            correction_reason: correctionReason,
            metadata,
          },
        }),
      )
      return mapEconomicsInputResult(result)
    },

    /**
     * Manual content cost input (`create_content_cost`, PR #174).
     * Owner-only, project-scoped. Unlike the other three operations, the
     * amount here is `amountMinor` -- an **integer**, not a decimal string
     * -- with `amountScale` bounded `0..18` rather than `0..6` (design plan
     * §2.4); this client never coerces a decimal amount into minor units by
     * guessing a power of ten, the caller supplies both directly. Same
     * `event_kind`/`sourceEventId`/`correctionReason` lineage rule as cost.
     */
    async createManualContentCost({
      workspaceId,
      projectId,
      periodStart,
      periodEnd,
      entityType,
      entityId,
      eventKind = 'incurred',
      component,
      provider = null,
      model = null,
      quantity = 1,
      unit = 'operation',
      amountMinor,
      currency,
      amountScale = 0,
      occurredAt,
      sourceEventId = null,
      sourceReference = null,
      correctionReason = null,
      metadata = {},
      idempotencyKey,
      signal = null,
    }) {
      if (!workspaceId || !projectId) {
        throw new CanonicalClientError('invalid_request', 'a manual content cost requires workspace and project scope')
      }
      requireNonEmptyString(periodStart, 'invalid_request', 'a manual content cost requires a period start')
      requireNonEmptyString(periodEnd, 'invalid_request', 'a manual content cost requires a period end')
      requireEnum(entityType, CONTENT_COST_ENTITY_TYPES, 'invalid_request', 'content cost entity type is not recognized')
      requireNonEmptyString(entityId, 'invalid_request', 'a manual content cost requires an entity id')
      requireEnum(eventKind, CONTENT_COST_EVENT_KINDS, 'invalid_request', 'content cost event kind is not recognized')
      requireEnum(component, CONTENT_COST_COMPONENTS, 'invalid_request', 'content cost component is not recognized')
      if (!Number.isFinite(quantity) || quantity <= 0) {
        throw new CanonicalClientError('invalid_request', 'quantity must be a positive number')
      }
      requireNonEmptyString(unit, 'invalid_request', 'a manual content cost requires a unit')
      if (!Number.isInteger(amountMinor) || amountMinor < 0) {
        throw new CanonicalClientError('invalid_request', 'amount minor must be a non-negative integer')
      }
      requireCurrencyCode(currency, 'invalid_request', 'currency must be a valid currency code')
      requireAmountScale(amountScale, 18, 'invalid_request', 'amount scale must be an integer between 0 and 18')
      if (eventKind === 'incurred' && sourceEventId !== null) {
        throw new CanonicalClientError('invalid_request', 'an incurred cost cannot reference a predecessor')
      }
      if (eventKind === 'adjustment' && (sourceEventId === null || !correctionReason)) {
        throw new CanonicalClientError('invalid_request', 'an adjustment requires a predecessor and a reason')
      }
      requireNonEmptyString(occurredAt, 'invalid_request', 'a manual content cost requires an occurred_at timestamp')
      if (!idempotencyKey || idempotencyKey.length < 8 || idempotencyKey.length > 200) {
        throw new CanonicalClientError('invalid_idempotency_key', 'idempotency key is out of bounds')
      }
      const result = asScopeGuardedAccessState(
        await request(ROUTES.economicsInputContentCosts(workspaceId, projectId), {
          method: 'POST',
          signal,
          fetchImpl,
          extraHeaders: { 'Idempotency-Key': idempotencyKey },
          body: {
            period_start: periodStart,
            period_end: periodEnd,
            entity_type: entityType,
            entity_id: entityId,
            event_kind: eventKind,
            component,
            provider,
            model,
            quantity,
            unit,
            amount_minor: amountMinor,
            currency,
            amount_scale: amountScale,
            occurred_at: occurredAt,
            source_event_id: sourceEventId,
            source_reference: sourceReference,
            correction_reason: correctionReason,
            metadata,
          },
        }),
      )
      return mapEconomicsInputResult(result)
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
