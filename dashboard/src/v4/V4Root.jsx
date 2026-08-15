/**
 * Dashboard V4 container.
 *
 * It wires the canonical client to the shell and nothing else. Where the
 * versioned gateway has no canonical endpoint yet — which today is most of
 * it — the section reports `unavailable` with the reason rather than
 * rendering a placeholder that could be mistaken for real data.
 *
 * Seeded fixtures are never imported here. They exist for tests; a screen
 * that quietly filled itself with plausible numbers would be worse than an
 * empty one.
 */
import { useEffect, useMemo, useRef, useState } from 'react'
import CanonicalV4App from './CanonicalV4App'
import { createCanonicalClient } from './canonicalClient'
import { ActionLifecycle, DataState, envelope } from './contracts'
import './v4.css'

/** Sections whose canonical endpoint is not part of the repository gateway. */
const NOT_YET_SERVED = envelope(DataState.UNAVAILABLE, { reason: 'no_canonical_endpoint' })

const UNSERVED_KEYS = [
  'projects',
  'gaps',
  'conflicts',
  'brainRuns',
  'rounding',
]

/** Nothing searched yet reads as "no records", the same as a real empty result -- never as an error or an outage. */
const NO_KNOWLEDGE_SEARCH_YET = envelope(DataState.READY, { data: { items: [] } })

/** Same reasoning as `NO_KNOWLEDGE_SEARCH_YET` above, for `/knowledge/context`'s independent on-demand read. */
const NO_KNOWLEDGE_CONTEXT_YET = envelope(DataState.READY, { data: { items: [] } })

/** Commands the decision controls may send. Closed on purpose. */
const DECISION_COMMANDS = Object.freeze({
  approve: 'action.confirm',
  revise: 'action.revise',
  reject: 'action.reject',
})

/**
 * A client-generated identifier for the two Publication Calendar Core
 * creates (`CalendarMasterCreate.master_id` / `CalendarEditionOverrideCreate.
 * edition_schedule_id`, both typed `UUID`, PR #155) -- unlike every other
 * create in this file, the server does not assign these ids, the caller
 * must supply one. `crypto.randomUUID()` is the same primitive already used
 * elsewhere in this dashboard (`components/sections/Clients.jsx`,
 * `api/index.js`); the fallback below only matters for an environment with
 * no Web Crypto and is still a syntactically valid v4 UUID, never reused.
 */
function newClientId() {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') return crypto.randomUUID()
  const random = () => Math.floor(Math.random() * 16).toString(16)
  return (
    `${Array.from({ length: 8 }, random).join('')}-${Array.from({ length: 4 }, random).join('')}` +
    `-4${Array.from({ length: 3 }, random).join('')}-8${Array.from({ length: 3 }, random).join('')}` +
    `-${Array.from({ length: 12 }, random).join('')}`
  )
}

/**
 * A sensible default reporting window for the Project Profit Center
 * canonical read (`period_start`/`period_end` are mandatory, timezone-aware
 * query params -- the real route has no default of its own). Both bounds
 * are `Date#toISOString()`, always UTC-suffixed, so they satisfy the
 * server's own tz-aware requirement without this client ever needing to
 * guess a timezone.
 */
function defaultProfitCenterPeriod() {
  const periodEnd = new Date()
  const periodStart = new Date(periodEnd.getTime() - 30 * 24 * 60 * 60 * 1000)
  return { periodStart: periodStart.toISOString(), periodEnd: periodEnd.toISOString() }
}

/** Same generation shape as the Account Edition bind/unbind idempotency keys -- unique per submit, never reused across a retry with different fields. */
function economicsInputIdempotencyKey(prefix, projectId) {
  return `economics-${prefix}-${projectId}-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`.slice(0, 200)
}

/**
 * Shared 4-outcome mapping for all four economics-input create mutations
 * (PR #174) -- `succeeded` carries the real server response (the raw
 * `record` and the input's own period-scoped `profitCenter` envelope,
 * PARTIAL/UNAVAILABLE/other map to `conflict`/`denied`/`failed` exactly like
 * every other v4 mutation outcome this session (Account Edition bind/unbind,
 * knowledge lesson promotion).
 */
function economicsInputOutcomeFromResult(result) {
  if (result.state === DataState.READY) {
    return {
      state: 'succeeded',
      operation: result.data.operation,
      record: result.data.record,
      profitCenter: result.data.profitCenter,
    }
  }
  if (result.state === DataState.PARTIAL) {
    return { state: 'conflict', reason: result.reason || 'economics_input_conflict' }
  }
  if (result.state === DataState.UNAVAILABLE) {
    return { state: 'denied', reason: result.reason || 'economics_input_denied' }
  }
  return { state: 'failed', reason: result.reason || 'economics_input_failed' }
}

/**
 * Translate the project-scoped decision contract's `status` (a plain
 * string on `action_proposals`) into the dashboard's shared
 * `ActionLifecycle` vocabulary, so the recommendation's decision buttons
 * reuse the exact same `Decisions` component (and its `pending`/`allowed`
 * gating) the attention queue already does, rather than a second copy of
 * that logic. Only `needs_approval` maps to `PROPOSED` -- the one state
 * `Decisions` treats as decidable -- so a proposal that has already moved
 * to any other status (including `approved`) reads as read-only, never as
 * a status this map does not recognize.
 */
const RECOMMENDATION_STATUS_TO_LIFECYCLE = Object.freeze({
  needs_approval: ActionLifecycle.PROPOSED,
  approved: ActionLifecycle.APPROVED,
  rejected: ActionLifecycle.REJECTED,
  revision_requested: ActionLifecycle.REVISION_REQUESTED,
})

/**
 * Approve and reject need a `reason` (the decision contract requires one,
 * `Field(min_length=1)`), but the recommendation card itself has no text
 * input for either -- only revise carries an operator-authored note, since
 * only revise's reason is meant to say something a human decided to write.
 * These two strings describe exactly what happened and nothing else: they
 * are not a business justification invented on the operator's behalf, the
 * same way `security_audit_events` already distinguishes an actor-authored
 * explanation from a system-recorded fact.
 */
const RECOMMENDATION_DECISION_REASON = Object.freeze({
  approve: 'Подтверждено через карточку рекомендации Today.',
  reject: 'Отклонено через карточку рекомендации Today.',
})

/**
 * Reason codes across every Today block that mean "the source read fine and
 * there is genuinely nothing there" -- an honest empty result, not a
 * failure. `no_saved_typed_action` (recommendation), `no_economics_snapshot`
 * (KPI, `Phase8Store._today_kpi`) and `no_saved_evidence` (evidence,
 * `Phase8Store._today_evidence`) are the only three; every other reason code
 * each block can report (`typed_action_source_unavailable`,
 * `alerts_source_unavailable`, `decision_audit_source_unavailable`,
 * `economics_snapshot_source_unavailable`, `economics_snapshot_invalid`,
 * `economics_snapshot_scope_violation`, `evidence_source_unavailable`,
 * `evidence_source_invalid`, `evidence_scope_violation`) is a real read
 * failure and must never be presented as "nothing here".
 */
const TODAY_EMPTY_REASONS = new Set(['no_saved_typed_action', 'no_economics_snapshot', 'no_saved_evidence'])

/**
 * The recommendation sub-block from `GET .../projects/{id}/today`.
 *
 * The contract guarantees exactly one of `item`/`unavailable` is set. Only
 * `headline` and `risk` are mapped: the real read model carries no
 * confidence, cost, why, expected-effect, evidence or action fields this
 * milestone, and `Recommendation` (ui.jsx) already renders an honest
 * fallback ("не оценён"/"не оценена") or omits the section entirely for
 * each of those rather than showing a number nobody sent. `policy_decision`
 * is an untyped `dict[str, Any]` on the server with no documented shape, so
 * it is not parsed into "why" -- guessing its keys would be inventing a
 * field the contract does not actually promise.
 */
function todayRecommendationEnvelope(block, traceId) {
  if (!block) return NOT_YET_SERVED
  if (block.unavailable) {
    const state = TODAY_EMPTY_REASONS.has(block.unavailable.reason_code) ? DataState.EMPTY : DataState.UNAVAILABLE
    return envelope(state, { reason: block.unavailable.reason_code, traceId })
  }
  const item = block.item
  return envelope(DataState.READY, {
    traceId,
    data: { headline: item.intent, risk: `${item.risk_score}/100` },
  })
}

/**
 * The decidable reference for the recommendation, derived separately from
 * `todayRecommendationEnvelope`'s own display data (headline/risk) rather
 * than folded into it.
 *
 * `recommendation` (the envelope above) is a key `StrategyLab.jsx` also
 * reads via the same `pick('recommendation')`, wired there to the legacy
 * control-surfaces `onApprove`/`onRevise`/`onReject` handlers -- a
 * completely different mutation contract with no relationship to this
 * project-scoped action_id. Putting an `action` object on the shared
 * envelope would make Strategy Lab's own decision buttons appear and call
 * the wrong endpoint with the wrong ID. Keeping this value under its own
 * key, consumed only by Today, is what keeps Strategy Lab byte-for-byte
 * unchanged.
 */
function todayRecommendationAction(block) {
  if (!block || block.unavailable || !block.item) return null
  const item = block.item
  return {
    action_id: item.action_id,
    action_type: item.action_type,
    state: RECOMMENDATION_STATUS_TO_LIFECYCLE[item.status] || ActionLifecycle.UNAVAILABLE,
  }
}

/**
 * The risk-alerts sub-block. `items` may legitimately be empty with no
 * `unavailable` set (the read succeeded, nothing is open right now) -- that
 * stays `ready`, the same convention `fleet`/`pipeline`/`calendar` already
 * use, so the section's own "Активных алертов нет." copy renders instead of
 * a second, generic empty label.
 */
function todayAlertsEnvelope(block, traceId) {
  if (!block) return NOT_YET_SERVED
  if (block.unavailable) {
    return envelope(DataState.UNAVAILABLE, { reason: block.unavailable.reason_code, traceId })
  }
  return envelope(DataState.READY, {
    traceId,
    data: {
      items: (block.items || []).map(alert => ({
        kind: alert.kind,
        severity: alert.severity,
        reason: alert.message,
        occurred_at: alert.occurred_at,
      })),
    },
  })
}

/** The decision-audit sub-block. Same empty-vs-unavailable convention as alerts. */
function todayAuditEnvelope(block, traceId) {
  if (!block) return NOT_YET_SERVED
  if (block.unavailable) {
    return envelope(DataState.UNAVAILABLE, { reason: block.unavailable.reason_code, traceId })
  }
  return envelope(DataState.READY, {
    traceId,
    data: {
      items: (block.items || []).map(entry => ({
        event: entry.event_type,
        occurred_at: entry.occurred_at,
        actor: `${entry.actor_type}:${entry.actor_id}`,
      })),
    },
  })
}

/**
 * The KPI sub-block (`TodayKpiBlock` in `today_contracts.py`).
 *
 * `no_economics_snapshot` is a genuine empty result -- the source read fine
 * and this project has none yet; every other reason code is a real read
 * failure. `item.state` is `ready` only when `completeness === 'complete'`
 * (the server's own validator enforces this), so a `partial` KPI still
 * renders its data -- `StateBlock` already shows `partial`'s children -- with
 * `missing_sources` surfaced as the same named-uncertainty list Profit
 * Center's mixed-currency case already uses, not a second bespoke banner.
 * There is no trend/time-series field on `TodayKpiContract` to forward, so
 * none is invented here.
 */
function todayKpiEnvelope(block, traceId) {
  if (!block) return NOT_YET_SERVED
  if (block.unavailable) {
    const state = TODAY_EMPTY_REASONS.has(block.unavailable.reason_code) ? DataState.EMPTY : DataState.UNAVAILABLE
    return envelope(state, { reason: block.unavailable.reason_code, traceId })
  }
  const item = block.item
  const state = item.state === 'partial' ? DataState.PARTIAL : DataState.READY
  return envelope(state, {
    traceId,
    uncertainty: item.missing_sources || [],
    data: {
      periodStart: item.period_start,
      periodEnd: item.period_end,
      timezone: item.timezone,
      metrics: item.metrics || {},
      // Kept as one currency lane per entry -- never summed or converted.
      // Each lane already carries its own `scale`, so `formatMoney` (ui.jsx)
      // renders it without assuming two decimal places.
      moneyByCurrency: item.money_by_currency || [],
      capturedAt: item.captured_at,
      latestSourceAt: item.latest_source_at,
      freshness: item.freshness,
      completeness: item.completeness,
    },
  })
}

/**
 * The evidence sub-block (`TodayEvidenceBlock` in `today_contracts.py`).
 *
 * `no_saved_evidence` is a genuine empty result; every other reason code is
 * a real read failure. Each item keeps its real `source_kind`, `provenance`,
 * `occurred_at`/`captured_at` and `freshness`/`completeness` -- nothing here
 * invents a title or a service name the server did not send.
 */
function todayEvidenceEnvelope(block, traceId) {
  if (!block) return NOT_YET_SERVED
  if (block.unavailable) {
    const state = TODAY_EMPTY_REASONS.has(block.unavailable.reason_code) ? DataState.EMPTY : DataState.UNAVAILABLE
    return envelope(state, { reason: block.unavailable.reason_code, traceId })
  }
  return envelope(DataState.READY, {
    traceId,
    data: {
      items: (block.items || []).map(item => ({
        evidence_id: item.evidence_id,
        source_kind: item.source_kind,
        source_field: item.source_field,
        provenance: item.provenance || {},
        occurred_at: item.occurred_at,
        captured_at: item.captured_at,
        freshness: item.freshness,
        completeness: item.completeness,
        status: item.status,
        reason: item.reason,
      })),
    },
  })
}

export default function V4Root({ client = null, initialSection = 'today' }) {
  const canonical = useMemo(() => client || createCanonicalClient(), [client])
  const [session, setSession] = useState(null)
  const [dependencies, setDependencies] = useState(null)
  const [capabilities, setCapabilities] = useState(null)
  const [projection, setProjection] = useState(null)
  const [integrations, setIntegrations] = useState(null)
  const [reports, setReports] = useState(null)
  const [fleet, setFleet] = useState(null)
  // Distinct from `fleet` above: `accountFleet` is the real Account Fleet
  // canonical read model (`list_accounts`, PR #166), a separate route
  // family from the legacy `control-surfaces/fleet` `fleet` reads.
  const [accountFleet, setAccountFleet] = useState(null)
  const [accountFleetDetail, setAccountFleetDetail] = useState(null)
  // Account Edition canonical identity binding (PR #172) -- fetched
  // alongside the detail above whenever a row is selected, since both are
  // about the same one account. Distinct state because the two reads can
  // independently be loading/ready/failed.
  const [accountEditionBindingState, setAccountEditionBindingState] = useState(null)
  const [bindAccountEditionOutcome, setBindAccountEditionOutcome] = useState(null)
  const [unbindAccountEditionOutcome, setUnbindAccountEditionOutcome] = useState(null)
  // The account a bind/unbind targets and the binding re-read refreshes --
  // `AccountFleet.jsx`'s own `selectedAccountId` is local component state,
  // so this file needs its own copy to know which account a mutation or a
  // re-read is about.
  const selectedAccountIdRef = useRef(null)
  const [pipeline, setPipeline] = useState(null)
  const [calendar, setCalendar] = useState(null)
  const [profitCenter, setProfitCenter] = useState(null)
  // Distinct from `profitCenter` above: `projectProfitCenter` is the real
  // Project Profit Center canonical read model (PR #169), a separate route
  // family from the legacy `control-surfaces/profit-center` `profitCenter`
  // reads.
  const [projectProfitCenter, setProjectProfitCenter] = useState(null)
  // Remembers the last period the operator asked for (or the default one)
  // so a `reload` re-fetch and the on-demand period-change handler share
  // the same current window rather than silently reverting to "now".
  const lastProfitCenterPeriod = useRef(null)
  // Project Economics Input Core (PR #174) -- four independent owner-only
  // create mutations, four independent outcome states. Each is send-then-
  // re-read: the mutation's own response is shown as the outcome, and the
  // dashboard's currently-selected Profit Center period is unconditionally
  // re-read afterward via `setProjectProfitCenterPeriod` below, never
  // patched locally from the response's own embedded (input-period-scoped)
  // `profit_center` block.
  const [createConversionOutcome, setCreateConversionOutcome] = useState(null)
  const [createPayoutOutcome, setCreatePayoutOutcome] = useState(null)
  const [createCostOutcome, setCreateCostOutcome] = useState(null)
  const [createContentCostOutcome, setCreateContentCostOutcome] = useState(null)
  const [projectToday, setProjectToday] = useState(null)
  const [mediaOperationsResult, setMediaOperationsResult] = useState(null)
  const [publicationCalendarResult, setPublicationCalendarResult] = useState(null)
  const [knowledgeSearch, setKnowledgeSearch] = useState(null)
  const [knowledgeContext, setKnowledgeContext] = useState(null)
  const [workspaceInfo, setWorkspaceInfo] = useState(null)
  const [promoteLessonOutcome, setPromoteLessonOutcome] = useState(null)
  // Remembers the last context query/filters so a successful promotion can
  // re-read it (send-then-re-read) -- the promotion mutation itself has no
  // read endpoint of its own to re-fetch.
  const lastKnowledgeContextQuery = useRef(null)
  const [thread, setThread] = useState(null)
  const [threadReload, setThreadReload] = useState(0)
  const [reload, setReload] = useState(0)
  const [decision, setDecision] = useState(null)
  // Kept separate from `decision` above: that state already serves the
  // attention queue and the report request, both driven through the legacy
  // control-surfaces mutation. Sharing one state would let a failed
  // attention decision show its error on the recommendation card, or the
  // reverse.
  const [recommendationDecision, setRecommendationDecision] = useState(null)
  // Also kept separate: creating a media operation is its own transport
  // contract (`canonicalClient.js`'s six `media*` methods, never `mutate()`),
  // and a refused/duplicate create must show on the Media Operations form,
  // never bleed into an unrelated decision's own outcome banner.
  const [createMediaOperationOutcome, setCreateMediaOperationOutcome] = useState(null)
  // Creating a project is workspace-scoped, not project-scoped -- it must
  // stay reachable even when there is no single unambiguous active project
  // (`scope` below is null), which is exactly the state a first project or a
  // second project gets created from. Its own outcome slot, same reasoning
  // as `createMediaOperationOutcome` above.
  const [createProjectOutcome, setCreateProjectOutcome] = useState(null)
  // Kept as two separate states, not one: a failed override create must show
  // on the override form, never bleed into the master form's own outcome
  // banner, and vice versa -- same reasoning as the split above.
  const [createCalendarMasterOutcome, setCreateCalendarMasterOutcome] = useState(null)
  const [createCalendarOverrideOutcome, setCreateCalendarOverrideOutcome] = useState(null)
  // One section-wide slot, not one per entry: `ContentCalendar.jsx`'s
  // `CalendarRowActions` already treats this as "one transition in flight at
  // a time" and reads `entryId` off it to know which row it belongs to.
  const [createCalendarTransitionOutcome, setCreateCalendarTransitionOutcome] = useState(null)

  const scope = useMemo(() => {
    if (!session || session.state !== DataState.READY) return null
    const activeContext = session.data.active_context
    // Both identifiers must come from the server's own typed active_context.
    // Guessing either one would read a project the operator was never scoped
    // to; the server itself returns null rather than guess when the caller
    // has no single unambiguous workspace/project.
    if (!activeContext || !activeContext.workspace_id || !activeContext.project_id) return null
    return { workspaceId: activeContext.workspace_id, projectId: activeContext.project_id }
  }, [session])

  // Strategy Lab is not project-scoped: it only needs the workspace. Reads
  // the same server-resolved active_context as `scope` above, so today it
  // only resolves alongside an unambiguous active project too -- see
  // `_resolve_active_context` (ubt_os/api/routers/auth.py) for the exact
  // one-workspace/one-active-project rule this depends on.
  const workspaceId = useMemo(() => {
    if (!session || session.state !== DataState.READY) return null
    const activeContext = session.data.active_context
    return (activeContext && activeContext.workspace_id) || null
  }, [session])

  // The caller's own workspace role (`owner`/`admin`/`editor`/`viewer`),
  // read once the workspace resolves -- independent of `scope`/`reload`
  // since it does not change with the project or with any other section's
  // mutation. Only ever used as a UI hint for the lesson-promotion form
  // below; the server's own 403 on that mutation is still the real gate.
  useEffect(() => {
    if (!workspaceId) {
      setWorkspaceInfo(envelope(DataState.UNAVAILABLE, { reason: 'no_active_workspace' }))
      return undefined
    }
    const controller = new AbortController()
    let active = true
    canonical
      .workspace({ workspaceId, signal: controller.signal })
      .then(result => {
        if (active) setWorkspaceInfo(result)
      })
      .catch(error => {
        if (error && error.name === 'AbortError') return
        if (active) setWorkspaceInfo(envelope(DataState.ERROR, { reason: 'workspace_failed' }))
      })
    return () => {
      active = false
      controller.abort()
    }
  }, [canonical, workspaceId])

  useEffect(() => {
    if (!scope) {
      // No server-supplied scope is not the same as an empty project: say
      // which, rather than showing a queue that looks reassuringly clear.
      const unscoped = envelope(DataState.UNAVAILABLE, { reason: 'no_active_project' })
      setProjection(unscoped)
      setReports(unscoped)
      setFleet(unscoped)
      setAccountFleet(unscoped)
      setAccountFleetDetail(null)
      setPipeline(unscoped)
      setCalendar(unscoped)
      setProfitCenter(unscoped)
      setProjectProfitCenter(unscoped)
      setProjectToday(unscoped)
      setMediaOperationsResult(unscoped)
      setPublicationCalendarResult(unscoped)
      return undefined
    }
    const controller = new AbortController()
    let active = true
    canonical
      .projection({ ...scope, signal: controller.signal })
      .then(result => {
        if (active) setProjection(result)
      })
      .catch(error => {
        if (error && error.name === 'AbortError') return
        if (active) setProjection(envelope(DataState.ERROR, { reason: 'projection_failed' }))
      })

    canonical
      .reports({ ...scope, signal: controller.signal })
      .then(result => {
        if (active) setReports(result)
      })
      .catch(error => {
        if (error && error.name === 'AbortError') return
        if (active) setReports(envelope(DataState.ERROR, { reason: 'reports_failed' }))
      })

    canonical
      .fleet({ ...scope, signal: controller.signal })
      .then(result => {
        if (active) setFleet(result)
      })
      .catch(error => {
        if (error && error.name === 'AbortError') return
        if (active) setFleet(envelope(DataState.ERROR, { reason: 'fleet_failed' }))
      })

    canonical
      .accountFleetList({ ...scope, signal: controller.signal })
      .then(result => {
        if (active) setAccountFleet(result)
      })
      .catch(error => {
        if (error && error.name === 'AbortError') return
        if (active) setAccountFleet(envelope(DataState.ERROR, { reason: 'account_fleet_failed' }))
      })

    canonical
      .pipeline({ ...scope, signal: controller.signal })
      .then(result => {
        if (active) setPipeline(result)
      })
      .catch(error => {
        if (error && error.name === 'AbortError') return
        if (active) setPipeline(envelope(DataState.ERROR, { reason: 'pipeline_failed' }))
      })

    canonical
      .calendar({ ...scope, signal: controller.signal })
      .then(result => {
        if (active) setCalendar(result)
      })
      .catch(error => {
        if (error && error.name === 'AbortError') return
        if (active) setCalendar(envelope(DataState.ERROR, { reason: 'calendar_failed' }))
      })

    canonical
      .profitCenter({ ...scope, signal: controller.signal })
      .then(result => {
        if (active) setProfitCenter(result)
      })
      .catch(error => {
        if (error && error.name === 'AbortError') return
        if (active) setProfitCenter(envelope(DataState.ERROR, { reason: 'profit_center_failed' }))
      })

    {
      const period = lastProfitCenterPeriod.current || defaultProfitCenterPeriod()
      lastProfitCenterPeriod.current = period
      canonical
        .projectProfitCenter({ ...scope, ...period, signal: controller.signal })
        .then(result => {
          if (active) setProjectProfitCenter(result)
        })
        .catch(error => {
          if (error && error.name === 'AbortError') return
          if (active) setProjectProfitCenter(envelope(DataState.ERROR, { reason: 'project_profit_center_failed' }))
        })
    }

    canonical
      .projectToday({ ...scope, signal: controller.signal })
      .then(result => {
        if (active) setProjectToday(result)
      })
      .catch(error => {
        if (error && error.name === 'AbortError') return
        if (active) setProjectToday(envelope(DataState.ERROR, { reason: 'project_today_failed' }))
      })

    canonical
      .mediaOperations({ ...scope, signal: controller.signal })
      .then(result => {
        if (active) setMediaOperationsResult(result)
      })
      .catch(error => {
        if (error && error.name === 'AbortError') return
        if (active) setMediaOperationsResult(envelope(DataState.ERROR, { reason: 'media_operations_failed' }))
      })

    canonical
      .publicationCalendar({ ...scope, signal: controller.signal })
      .then(result => {
        if (active) setPublicationCalendarResult(result)
      })
      .catch(error => {
        if (error && error.name === 'AbortError') return
        if (active) setPublicationCalendarResult(envelope(DataState.ERROR, { reason: 'publication_calendar_failed' }))
      })
    return () => {
      active = false
      controller.abort()
    }
  }, [canonical, scope, reload])

  /**
   * Send one decision, then re-read rather than patching local state.
   *
   * The server is the authority on what a decision did — it may have been
   * refused, deduplicated, or overtaken. Optimistically flipping the row
   * would show an approval that never happened.
   *
   * The browser sends the action's id, never a confirmation token: it names
   * which proposal it means and the server proves it may act on it. The
   * idempotency key is derived from the command and the action, so a
   * double-click is one decision while a genuinely different decision on the
   * same proposal is a new one.
   */
  const decide = useMemo(() => {
    if (!scope) return null
    return async (kind, item, note = null) => {
      const command = DECISION_COMMANDS[kind]
      if (!command || !item || !item.action_id) return
      setDecision({ state: 'sending', actionId: item.action_id })
      try {
        const result = await canonical.mutate({
          ...scope,
          command,
          idempotencyKey: `${kind}-${item.action_id}`.slice(0, 200),
          traceId: `v4-${kind}-${item.action_id}`,
          payload: note ? { action_id: item.action_id, revision_note: note } : { action_id: item.action_id },
        })
        if (result.state === DataState.READY) {
          setDecision(null)
        } else {
          // A refused decision has to be visible. Silently reloading would
          // look like the click simply did nothing.
          setDecision({ state: 'failed', actionId: item.action_id, reason: result.reason || 'decision_failed' })
        }
      } catch (error) {
        setDecision({
          state: 'failed',
          actionId: item.action_id,
          reason: (error && error.code) || 'decision_failed',
        })
      }
      setReload(value => value + 1)
    }
  }, [canonical, scope])

  /**
   * Decide the Today recommendation through the project-scoped decision-only
   * contract (PR #141/#142) -- never `canonical.mutate()`, the legacy
   * control-surfaces route this dashboard's other decisions still use.
   *
   * Same "send, then re-read" discipline as `decide` above, for the same
   * reason: the server is the only authority on whether the decision was
   * accepted, deduplicated, or refused as stale. Nothing here flips the
   * recommendation's displayed status before a 200 comes back, and the
   * card's own buttons are what disable themselves while `state ===
   * 'sending'` (V4Root exposes it, `Today.jsx` passes `null` handlers while
   * busy so `Decisions` disables through its own existing prop, not a new
   * one). A 409 (stale/already-decided) and every other failure both still
   * trigger the unconditional reload below, so the very next Today read is
   * what actually corrects a wrong assumption on screen -- never a local
   * guess about what the new status must be.
   *
   * The idempotency key is deterministic per action+decision (not
   * per-click): a genuine repeat click reuses it and replays; a decision
   * against a proposal that already moved on is a fresh RPC call that
   * correctly reports `action_status_changed`, not a key collision.
   */
  const decideRecommendation = useMemo(() => {
    if (!scope) return null
    return async (kind, actionId, note = null) => {
      const reason = kind === 'revise' ? note : RECOMMENDATION_DECISION_REASON[kind]
      if (!actionId || !reason || !reason.trim()) return
      setRecommendationDecision({ state: 'sending', actionId })
      try {
        const result = await canonical.decideProjectAction({
          ...scope,
          actionId,
          decision: kind,
          reason,
          idempotencyKey: `today-recommendation-${kind}-${actionId}`.slice(0, 200),
        })
        if (result.state === DataState.READY) {
          setRecommendationDecision(null)
        } else {
          setRecommendationDecision({ state: 'failed', actionId, reason: result.reason || 'decision_failed' })
        }
      } catch (error) {
        setRecommendationDecision({
          state: 'failed',
          actionId,
          reason: (error && error.code) || 'decision_failed',
        })
      }
      setReload(value => value + 1)
    }
  }, [canonical, scope])

  /**
   * Create one canonical media operation (caption/TTS/stock video/uniqualize/
   * delete/cleanup-expired -- `canonicalClient.js`'s six `media*` methods,
   * PR #150's transport for PR #147/#151's contract), then re-read the
   * registry rather than inventing a row locally: the server assigns the
   * real `operation_id` and decides whether the provider accepted it, so
   * nothing here shows a video, a preview, or a "done" status ahead of that.
   *
   * `MediaOperations.jsx` already built a payload shaped exactly like each
   * method's own argument object (`subprojectId`, `text`, `blueprintId`,
   * `source`, ...); this only adds the server-supplied scope and a fresh
   * idempotency key -- unlike `decideRecommendation`'s deterministic key, a
   * create is a genuinely new operation on every submission (the form
   * disables its own submit button while busy, so an accidental double
   * dispatch is already prevented at the control, not by key reuse here).
   *
   * A 409 (`duplicate_job`, mapped to `DataState.PARTIAL` by
   * `canonicalClient.js`) is real prior work, not a failure -- shown as its
   * own `duplicate` outcome, distinct from both success and a hard failure.
   * `provider_unavailable`, access/not-found and validation failures all
   * still land in `failed`, carrying the server's own reason verbatim.
   */
  const createMediaOperation = useMemo(() => {
    if (!scope) return null
    const dispatch = {
      caption: args => canonical.mediaCaption(args),
      tts: args => canonical.mediaTts(args),
      video_stock: args => canonical.mediaVideoStock(args),
      video_uniqualize: args => canonical.mediaVideoUniqualize(args),
      video_delete: args => canonical.mediaVideoDelete(args),
      video_cleanup_expired: args => canonical.mediaVideoCleanupExpired(args),
    }
    return async (type, payload) => {
      const send = dispatch[type]
      if (!send || !payload) return
      setCreateMediaOperationOutcome({ state: 'sending' })
      try {
        const result = await send({
          ...scope,
          ...payload,
          idempotencyKey: `media-${type}-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`.slice(0, 200),
        })
        if (result.state === DataState.READY) {
          setCreateMediaOperationOutcome({ state: 'succeeded', operationId: result.data && result.data.operation_id })
        } else if (result.state === DataState.PARTIAL) {
          setCreateMediaOperationOutcome({ state: 'duplicate', reason: result.reason || 'duplicate_job' })
        } else {
          setCreateMediaOperationOutcome({ state: 'failed', reason: result.reason || 'media_operation_failed' })
        }
      } catch (error) {
        setCreateMediaOperationOutcome({
          state: 'failed',
          reason: (error && error.code) || 'media_operation_failed',
        })
      }
      setReload(value => value + 1)
    }
  }, [canonical, scope])

  /**
   * Create a project (`create_project`, `routers/domain.py`). Unlike every
   * other mutation here, this one only needs `workspaceId` -- `scope` also
   * requires an already-resolved active project, which is exactly what may
   * not exist yet when this form is the thing an operator reaches for.
   *
   * There is deliberately no local project list to append the new row to
   * (none is read anywhere in this file yet -- the dashboard still only ever
   * shows the server's single resolved `active_context`), so a successful
   * create cannot select the new project automatically. Once a second active
   * project exists, `active_context.project_id` correctly goes back to
   * `null` (the server's own "don't guess" rule) until a real project
   * switcher is built; `setReload` at least re-reads the session so that
   * change is reflected immediately rather than looking stale.
   */
  const createProject = useMemo(() => {
    if (!workspaceId) return null
    return async ({ name, goal, primaryKpi, conversionEvents, description }) => {
      setCreateProjectOutcome({ state: 'sending' })
      try {
        const result = await canonical.createProject({
          workspaceId,
          name,
          goal,
          primaryKpi,
          conversionEvents,
          description,
          idempotencyKey: `project-create-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`.slice(0, 200),
        })
        if (result.state === DataState.READY) {
          setCreateProjectOutcome({ state: 'succeeded', projectId: result.data && result.data.resource_id })
        } else if (result.state === DataState.PARTIAL) {
          setCreateProjectOutcome({ state: 'duplicate', reason: result.reason || 'duplicate_job' })
        } else {
          setCreateProjectOutcome({ state: 'failed', reason: result.reason || 'project_create_failed' })
        }
      } catch (error) {
        setCreateProjectOutcome({
          state: 'failed',
          reason: (error && error.code) || 'project_create_failed',
        })
      }
      setReload(value => value + 1)
    }
  }, [canonical, workspaceId])

  /**
   * Create a master schedule entry
   * (`create_publication_schedule_master_v7`, PR #155), then re-read the
   * calendar rather than inventing a row locally -- the same "send, then
   * re-read" discipline as `createMediaOperation` above.
   * `ContentCalendar.jsx`'s form already built a payload shaped exactly
   * like `publicationCalendarCreateMaster`'s own argument object
   * (`contentLineageRef`, `desiredLocalAt`, `timezone`, ...); this adds the
   * server-supplied scope, the client-generated `master_id`, and a fresh
   * idempotency key.
   *
   * A 409 (idempotency-key reuse with a different payload, or a genuine
   * concurrent race) is mapped to `DataState.PARTIAL` by
   * `canonicalClient.js`'s shared `stateFromStatus` -- shown as its own
   * `conflict` outcome, distinct from both success and a hard failure. This
   * migration has no dedicated calendar-specific conflict error code (see
   * `publicationCalendarCreateMaster`'s own comment); `failed` carries
   * whatever reason the server actually returned, never a fabricated one.
   */
  const createCalendarMaster = useMemo(() => {
    if (!scope) return null
    return async payload => {
      if (!payload) return
      setCreateCalendarMasterOutcome({ state: 'sending' })
      try {
        const result = await canonical.publicationCalendarCreateMaster({
          ...scope,
          ...payload,
          masterId: newClientId(),
          idempotencyKey: `calendar-master-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`.slice(0, 200),
        })
        if (result.state === DataState.READY) {
          setCreateCalendarMasterOutcome({ state: 'succeeded', entryId: result.data && result.data.id })
        } else if (result.state === DataState.PARTIAL) {
          setCreateCalendarMasterOutcome({ state: 'conflict', reason: result.reason || 'calendar_conflict' })
        } else {
          setCreateCalendarMasterOutcome({ state: 'failed', reason: result.reason || 'calendar_master_create_failed' })
        }
      } catch (error) {
        setCreateCalendarMasterOutcome({
          state: 'failed',
          reason: (error && error.code) || 'calendar_master_create_failed',
        })
      }
      setReload(value => value + 1)
    }
  }, [canonical, scope])

  /**
   * Create an Account Edition override under an existing master
   * (`create_publication_schedule_edition_v7`, PR #155). Same discipline as
   * `createCalendarMaster` above; `edition_schedule_id` is the other
   * client-generated id this contract requires.
   */
  const createCalendarOverride = useMemo(() => {
    if (!scope) return null
    return async payload => {
      if (!payload) return
      setCreateCalendarOverrideOutcome({ state: 'sending' })
      try {
        const result = await canonical.publicationCalendarCreateOverride({
          ...scope,
          ...payload,
          editionScheduleId: newClientId(),
          idempotencyKey: `calendar-override-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`.slice(0, 200),
        })
        if (result.state === DataState.READY) {
          setCreateCalendarOverrideOutcome({ state: 'succeeded', entryId: result.data && result.data.id })
        } else if (result.state === DataState.PARTIAL) {
          setCreateCalendarOverrideOutcome({ state: 'conflict', reason: result.reason || 'calendar_conflict' })
        } else {
          setCreateCalendarOverrideOutcome({ state: 'failed', reason: result.reason || 'calendar_override_create_failed' })
        }
      } catch (error) {
        setCreateCalendarOverrideOutcome({
          state: 'failed',
          reason: (error && error.code) || 'calendar_override_create_failed',
        })
      }
      setReload(value => value + 1)
    }
  }, [canonical, scope])

  /**
   * Transition one calendar entry's lifecycle state
   * (`transition_publication_schedule_v7`, PR #158's completeness fix), then
   * unconditionally re-read the calendar -- the same "send, then re-read"
   * discipline as every other mutation in this file, and specifically what
   * resolves a `calendar_version_stale` conflict: the next read carries the
   * entry's real current version, so the operator's next attempt (if any)
   * uses a value this handler never guessed or incremented itself.
   *
   * `payload.version` is `item.version` from `ContentCalendar.jsx`'s own
   * click handler -- always the exact value the row was last rendered with,
   * never recomputed here.
   *
   * PR #158 gives three calendar-specific conflicts real HTTP identity
   * (`calendar_slot_conflict`, `calendar_idempotency_conflict`,
   * `calendar_version_stale`), all still arriving as `DataState.PARTIAL`
   * (409) through the shared `stateFromStatus` mapping -- `result.reason`
   * carries whichever exact code the server sent, shown verbatim on the row
   * rather than collapsed into one generic "conflict" message.
   * `canonicalClient.js`'s `publicationCalendarTransition` already refuses
   * `targetState: "published"` before building a request, so this handler
   * never has to guard against it separately.
   */
  const createCalendarTransition = useMemo(() => {
    if (!scope) return null
    return async payload => {
      if (!payload) return
      const { entryId, entryKind, targetState, version, approvalId, errorCode } = payload
      setCreateCalendarTransitionOutcome({ state: 'sending', entryId })
      try {
        const result = await canonical.publicationCalendarTransition({
          ...scope,
          entryId,
          entryKind,
          targetState,
          expectedVersion: version,
          approvalId,
          errorCode,
          idempotencyKey: `calendar-transition-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`.slice(0, 200),
        })
        if (result.state === DataState.READY) {
          setCreateCalendarTransitionOutcome({ state: 'succeeded', entryId })
        } else if (result.state === DataState.PARTIAL) {
          setCreateCalendarTransitionOutcome({ state: 'conflict', entryId, reason: result.reason || 'calendar_conflict' })
        } else {
          setCreateCalendarTransitionOutcome({ state: 'failed', entryId, reason: result.reason || 'calendar_transition_failed' })
        }
      } catch (error) {
        setCreateCalendarTransitionOutcome({
          state: 'failed',
          entryId,
          reason: (error && error.code) || 'calendar_transition_failed',
        })
      }
      setReload(value => value + 1)
    }
  }, [canonical, scope])

  /**
   * Ask the server to produce (or confirm) the on-demand report.
   *
   * report.request is idempotent one level up from this call: the server
   * derives a stable report id from the identity, project and period, so a
   * second click within the same thread returns the existing report rather
   * than creating a duplicate. The idempotency key here only has to make
   * one HTTP retry safe, not the report itself — a fresh key per click is
   * correct, not a workaround.
   */
  const requestReport = useMemo(() => {
    if (!scope) return null
    return async () => {
      setDecision({ state: 'sending', actionId: 'report-request' })
      try {
        const result = await canonical.mutate({
          ...scope,
          command: 'report.request',
          idempotencyKey: `report-request-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`,
          traceId: `v4-report-request-${Date.now()}`,
          payload: {},
        })
        if (result.state === DataState.READY) {
          setDecision(null)
        } else {
          setDecision({ state: 'failed', actionId: 'report-request', reason: result.reason || 'report_request_failed' })
        }
      } catch (error) {
        setDecision({
          state: 'failed',
          actionId: 'report-request',
          reason: (error && error.code) || 'report_request_failed',
        })
      }
      setReload(value => value + 1)
    }
  }, [canonical, scope])

  /**
   * Search Project Brain's verified knowledge for this project.
   *
   * Unlike the other reads, nothing is fetched until the operator asks: the
   * server has no "list everything" read here, only a search, so there is
   * no honest default page to show before a query exists.
   */
  const searchKnowledge = useMemo(() => {
    if (!scope) return null
    return async query => {
      setKnowledgeSearch(envelope(DataState.LOADING))
      try {
        const result = await canonical.knowledgeSearch({ ...scope, query })
        setKnowledgeSearch(result)
      } catch (error) {
        setKnowledgeSearch(envelope(DataState.ERROR, { reason: (error && error.code) || 'knowledge_search_failed' }))
      }
    }
  }, [canonical, scope])

  /**
   * Search Project Brain's `/knowledge/context` -- the only real route with
   * `language`/`geo` filters, distinct from `searchKnowledge` above. Same
   * "nothing fetched until asked" reasoning: no honest default page exists
   * before a query.
   */
  const searchKnowledgeContext = useMemo(() => {
    if (!scope) return null
    return async (query, language = null, geo = null) => {
      lastKnowledgeContextQuery.current = { query, language, geo }
      setKnowledgeContext(envelope(DataState.LOADING))
      try {
        const result = await canonical.knowledgeContext({ ...scope, query, language, geo })
        setKnowledgeContext(result)
      } catch (error) {
        setKnowledgeContext(envelope(DataState.ERROR, { reason: (error && error.code) || 'knowledge_context_failed' }))
      }
    }
  }, [canonical, scope])

  /**
   * Promote one project-scoped knowledge item to reusable NICHE/GLOBAL scope
   * (owner-only server-side). `sourceProjectId` is always the current
   * project, never a typed field -- same "scope comes from the server, not
   * the form" rule every other create in this file already follows.
   *
   * Send-then-re-read: the promotion mutation itself has no read endpoint,
   * so there is nothing to optimistically merge -- the outcome shown is the
   * mutation's own authoritative response, never a locally-guessed one. If a
   * context query was already run, it is re-issued afterward so any change
   * to what `/knowledge/context` would now return is reflected rather than
   * left stale, the same discipline `setReload` applies to every other
   * mutation here.
   */
  const promoteKnowledgeLesson = useMemo(() => {
    if (!scope) return null
    return async payload => {
      if (!payload) return
      setPromoteLessonOutcome({ state: 'sending' })
      try {
        const result = await canonical.promoteKnowledgeLesson({
          ...scope,
          sourceProjectId: scope.projectId,
          ...payload,
          idempotencyKey: `knowledge-lesson-promote-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`.slice(0, 200),
        })
        if (result.state === DataState.READY) {
          setPromoteLessonOutcome({ state: 'succeeded', promotion: result.data })
        } else if (result.state === DataState.PARTIAL) {
          setPromoteLessonOutcome({ state: 'conflict', reason: result.reason || 'knowledge_lesson_conflict' })
        } else if (result.state === DataState.UNAVAILABLE) {
          setPromoteLessonOutcome({ state: 'denied', reason: result.reason || 'knowledge_lesson_promotion_denied' })
        } else {
          setPromoteLessonOutcome({ state: 'failed', reason: result.reason || 'knowledge_lesson_promote_failed' })
        }
      } catch (error) {
        setPromoteLessonOutcome({
          state: 'failed',
          reason: (error && error.code) || 'knowledge_lesson_promote_failed',
        })
      }
      if (lastKnowledgeContextQuery.current && searchKnowledgeContext) {
        const { query, language, geo } = lastKnowledgeContextQuery.current
        searchKnowledgeContext(query, language, geo)
      }
    }
  }, [canonical, scope, searchKnowledgeContext])

  /**
   * Open one account's real Account Fleet detail (`get_account`, PR #166).
   * Read-only, on demand -- nothing here is derived from the list row the
   * operator clicked; the detail endpoint is queried fresh every time, the
   * same "never a locally-guessed value" discipline every other read in
   * this file already follows.
   */
  const selectAccount = useMemo(() => {
    if (!scope) return null
    return async accountId => {
      if (!accountId) return
      selectedAccountIdRef.current = accountId
      setAccountFleetDetail(envelope(DataState.LOADING))
      setAccountEditionBindingState(envelope(DataState.LOADING))
      try {
        const result = await canonical.accountFleetDetail({ ...scope, accountId })
        setAccountFleetDetail(result)
      } catch (error) {
        setAccountFleetDetail(envelope(DataState.ERROR, { reason: (error && error.code) || 'account_fleet_detail_failed' }))
      }
      try {
        const bindingResult = await canonical.accountEditionBinding({ ...scope, accountId })
        setAccountEditionBindingState(bindingResult)
      } catch (error) {
        setAccountEditionBindingState(
          envelope(DataState.ERROR, { reason: (error && error.code) || 'account_edition_binding_failed' }),
        )
      }
    }
  }, [canonical, scope])

  /**
   * Re-read the Account Edition binding for whichever account is currently
   * selected -- the one read both `bindAccountEdition`/`unbindAccountEdition`
   * below use for their own send-then-re-read, and the same read
   * `selectAccount` above already performs on first selection.
   */
  const rereadAccountEditionBinding = useMemo(() => {
    if (!scope) return null
    return async () => {
      const accountId = selectedAccountIdRef.current
      if (!accountId) return
      try {
        const result = await canonical.accountEditionBinding({ ...scope, accountId })
        setAccountEditionBindingState(result)
      } catch (error) {
        setAccountEditionBindingState(
          envelope(DataState.ERROR, { reason: (error && error.code) || 'account_edition_binding_failed' }),
        )
      }
    }
  }, [canonical, scope])

  /**
   * Bind an Account Edition to the currently-selected fleet account
   * (`bind`, PR #172). Owner-only server-side -- the actual gate is the
   * server's own 403, this form is only ever rendered when the real
   * workspace role already says owner (same discipline as the Project
   * Brain lesson-promotion form). Send-then-re-read: the mutation's own
   * response is shown as the outcome, and the binding is re-read
   * afterward regardless of outcome, never patched locally.
   */
  const bindAccountEdition = useMemo(() => {
    if (!scope) return null
    return async (accountEditionId, expectedVersion = null) => {
      const accountId = selectedAccountIdRef.current
      if (!accountId || !accountEditionId) return
      setBindAccountEditionOutcome({ state: 'sending' })
      try {
        const result = await canonical.bindAccountEdition({
          ...scope,
          accountId,
          accountEditionId,
          expectedVersion,
          idempotencyKey: `account-edition-bind-${accountId}-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`.slice(0, 200),
        })
        if (result.state === DataState.READY) {
          setBindAccountEditionOutcome({ state: 'succeeded', item: result.data && result.data.item })
        } else if (result.state === DataState.PARTIAL) {
          setBindAccountEditionOutcome({ state: 'conflict', reason: result.reason || 'account_edition_bind_conflict' })
        } else if (result.state === DataState.UNAVAILABLE) {
          setBindAccountEditionOutcome({ state: 'denied', reason: result.reason || 'account_edition_bind_denied' })
        } else {
          setBindAccountEditionOutcome({ state: 'failed', reason: result.reason || 'account_edition_bind_failed' })
        }
      } catch (error) {
        setBindAccountEditionOutcome({
          state: 'failed',
          reason: (error && error.code) || 'account_edition_bind_failed',
        })
      }
      if (rereadAccountEditionBinding) await rereadAccountEditionBinding()
    }
  }, [canonical, scope, rereadAccountEditionBinding])

  /**
   * Unbind the currently-selected account's Account Edition (`unbind`, PR
   * #172). Same owner-only gate and send-then-re-read discipline as
   * `bindAccountEdition` above. `accountEditionId`/`expectedVersion` are
   * always the caller's own last-read values (`AccountFleet.jsx` reads them
   * off the current binding item), never guessed here.
   */
  const unbindAccountEdition = useMemo(() => {
    if (!scope) return null
    return async (accountEditionId, expectedVersion = null) => {
      const accountId = selectedAccountIdRef.current
      if (!accountId || !accountEditionId) return
      setUnbindAccountEditionOutcome({ state: 'sending' })
      try {
        const result = await canonical.unbindAccountEdition({
          ...scope,
          accountId,
          accountEditionId,
          expectedVersion,
          idempotencyKey: `account-edition-unbind-${accountId}-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`.slice(0, 200),
        })
        if (result.state === DataState.READY || result.state === DataState.EMPTY) {
          setUnbindAccountEditionOutcome({ state: 'succeeded' })
        } else if (result.state === DataState.PARTIAL) {
          setUnbindAccountEditionOutcome({ state: 'conflict', reason: result.reason || 'account_edition_unbind_conflict' })
        } else if (result.state === DataState.UNAVAILABLE) {
          setUnbindAccountEditionOutcome({ state: 'denied', reason: result.reason || 'account_edition_unbind_denied' })
        } else {
          setUnbindAccountEditionOutcome({ state: 'failed', reason: result.reason || 'account_edition_unbind_failed' })
        }
      } catch (error) {
        setUnbindAccountEditionOutcome({
          state: 'failed',
          reason: (error && error.code) || 'account_edition_unbind_failed',
        })
      }
      if (rereadAccountEditionBinding) await rereadAccountEditionBinding()
    }
  }, [canonical, scope, rereadAccountEditionBinding])

  /**
   * Re-read the Project Profit Center canonical model for an operator-
   * chosen period, on demand. The auto-fetch above already covers the
   * default 30-day window on mount/scope-change/reload; this is the same
   * read, just with a caller-supplied period instead of the default one --
   * `lastProfitCenterPeriod` is updated so the next `reload` (e.g. after an
   * unrelated mutation elsewhere) keeps the operator's chosen window rather
   * than silently reverting to "now".
   */
  const setProjectProfitCenterPeriod = useMemo(() => {
    if (!scope) return null
    return async (periodStart, periodEnd) => {
      if (!periodStart || !periodEnd) return
      lastProfitCenterPeriod.current = { periodStart, periodEnd }
      setProjectProfitCenter(envelope(DataState.LOADING))
      try {
        const result = await canonical.projectProfitCenter({ ...scope, periodStart, periodEnd })
        setProjectProfitCenter(result)
      } catch (error) {
        setProjectProfitCenter(envelope(DataState.ERROR, { reason: (error && error.code) || 'project_profit_center_failed' }))
      }
    }
  }, [canonical, scope])

  /**
   * Re-read whichever Profit Center period is currently on screen -- the
   * operator's own last-chosen window if one exists, otherwise the same
   * default the initial auto-fetch used. Every economics-input create
   * handler below calls this unconditionally after its own mutation
   * settles (succeeded or not): the input's own embedded `profit_center`
   * block in the response is a separate, honestly-labelled reading for the
   * *input's own* period (shown alongside the outcome, never instead of
   * this), and this is the real second read that keeps the section's main
   * Profit Center view live.
   */
  const rereadProjectProfitCenter = useMemo(() => {
    if (!scope || !setProjectProfitCenterPeriod) return null
    return async () => {
      const period = lastProfitCenterPeriod.current || defaultProfitCenterPeriod()
      await setProjectProfitCenterPeriod(period.periodStart, period.periodEnd)
    }
  }, [scope, setProjectProfitCenterPeriod])

  /**
   * Enter a manual conversion event (`createManualConversion`, PR #174).
   * Owner-only server-side -- the form is only ever rendered when the real
   * workspace role already says owner (same discipline as Account Edition
   * bind/unbind); the server's own 403 `owner_required` remains the actual
   * gate. Send-then-re-read: the mutation's own response drives the outcome
   * banner, and the currently-selected Profit Center period is
   * unconditionally re-read afterward, regardless of the outcome.
   *
   * `fields` (built entirely by the form component) is spread before
   * `...scope` below, not after -- workspace/project scope always comes
   * from the authenticated route, never from anything a form could supply,
   * so it must be the one that wins if a key ever collided.
   */
  const createManualConversion = useMemo(() => {
    if (!scope) return null
    return async fields => {
      setCreateConversionOutcome({ state: 'sending' })
      try {
        const result = await canonical.createManualConversion({
          ...fields,
          ...scope,
          idempotencyKey: economicsInputIdempotencyKey('conversion', scope.projectId),
        })
        setCreateConversionOutcome(economicsInputOutcomeFromResult(result))
      } catch (error) {
        setCreateConversionOutcome({ state: 'failed', reason: (error && error.code) || 'economics_input_failed' })
      }
      if (rereadProjectProfitCenter) await rereadProjectProfitCenter()
    }
  }, [canonical, scope, rereadProjectProfitCenter])

  /**
   * Enter a manual payout event (`createManualPayout`, PR #174). Same
   * owner-only gate and send-then-re-read discipline as
   * `createManualConversion` above. Correction/reversal is this same
   * handler with `eventKind`/`supersedesId`/`correctionReason` set by the
   * form -- there is no separate route to call.
   */
  const createManualPayout = useMemo(() => {
    if (!scope) return null
    return async fields => {
      setCreatePayoutOutcome({ state: 'sending' })
      try {
        const result = await canonical.createManualPayout({
          ...fields,
          ...scope,
          idempotencyKey: economicsInputIdempotencyKey('payout', scope.projectId),
        })
        setCreatePayoutOutcome(economicsInputOutcomeFromResult(result))
      } catch (error) {
        setCreatePayoutOutcome({ state: 'failed', reason: (error && error.code) || 'economics_input_failed' })
      }
      if (rereadProjectProfitCenter) await rereadProjectProfitCenter()
    }
  }, [canonical, scope, rereadProjectProfitCenter])

  /**
   * Enter a manual regular cost event (`createManualCost`, PR #174). Same
   * owner-only gate and send-then-re-read discipline as the two handlers
   * above.
   */
  const createManualCost = useMemo(() => {
    if (!scope) return null
    return async fields => {
      setCreateCostOutcome({ state: 'sending' })
      try {
        const result = await canonical.createManualCost({
          ...fields,
          ...scope,
          idempotencyKey: economicsInputIdempotencyKey('cost', scope.projectId),
        })
        setCreateCostOutcome(economicsInputOutcomeFromResult(result))
      } catch (error) {
        setCreateCostOutcome({ state: 'failed', reason: (error && error.code) || 'economics_input_failed' })
      }
      if (rereadProjectProfitCenter) await rereadProjectProfitCenter()
    }
  }, [canonical, scope, rereadProjectProfitCenter])

  /**
   * Enter a manual content cost event (`createManualContentCost`, PR #174).
   * Same owner-only gate and send-then-re-read discipline as the three
   * handlers above.
   */
  const createManualContentCost = useMemo(() => {
    if (!scope) return null
    return async fields => {
      setCreateContentCostOutcome({ state: 'sending' })
      try {
        const result = await canonical.createManualContentCost({
          ...fields,
          ...scope,
          idempotencyKey: economicsInputIdempotencyKey('content-cost', scope.projectId),
        })
        setCreateContentCostOutcome(economicsInputOutcomeFromResult(result))
      } catch (error) {
        setCreateContentCostOutcome({ state: 'failed', reason: (error && error.code) || 'economics_input_failed' })
      }
      if (rereadProjectProfitCenter) await rereadProjectProfitCenter()
    }
  }, [canonical, scope, rereadProjectProfitCenter])

  // A Project Thread requires exactly one project (thread_id_for raises
  // without it); Strategy Lab requires none. This dashboard's session model
  // resolves at most one active project per user, so which kind applies is
  // never a user choice to make here -- it falls out of whether `scope`
  // (the project) has resolved yet, same as every other project-scoped
  // section already keys off `scope` instead of `workspaceId` alone.
  const threadKind = scope ? 'project_thread' : 'strategy_lab'
  const threadProjectId = scope ? scope.projectId : null

  /**
   * Post one thread message, then re-read rather than appending it locally
   * -- the server assigns sequence and decides whether the message was
   * accepted at all, the same reasoning `decide` already applies to a
   * decision.
   */
  const sendMessage = useMemo(() => {
    if (!workspaceId) return null
    return async text => {
      try {
        await canonical.postThreadMessage({
          workspaceId,
          kind: threadKind,
          projectId: threadProjectId,
          text,
          idempotencyKey: `thread-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`,
          traceId: `v4-thread-${Date.now()}`,
        })
      } catch {
        // The re-read below reports the current state either way; a thrown
        // network error here does not need its own separate surface.
      }
      setThreadReload(value => value + 1)
    }
  }, [canonical, workspaceId, threadKind, threadProjectId])

  useEffect(() => {
    if (!workspaceId) {
      setThread(envelope(DataState.UNAVAILABLE, { reason: 'no_active_workspace' }))
      return undefined
    }
    const controller = new AbortController()
    let active = true
    canonical
      .thread({ workspaceId, kind: threadKind, projectId: threadProjectId, signal: controller.signal })
      .then(result => {
        if (active) setThread(result)
      })
      .catch(error => {
        if (error && error.name === 'AbortError') return
        if (active) setThread(envelope(DataState.ERROR, { reason: 'thread_failed' }))
      })
    return () => {
      active = false
      controller.abort()
    }
  }, [canonical, workspaceId, threadKind, threadProjectId, threadReload])

  useEffect(() => {
    const controller = new AbortController()
    let active = true

    canonical
      .session({ signal: controller.signal })
      .then(result => {
        if (active) setSession(result)
      })
      .catch(error => {
        if (error && error.name === 'AbortError') return
        if (active) setSession(envelope(DataState.ERROR, { reason: 'session_failed' }))
      })

    canonical
      .health({ signal: controller.signal })
      .then(result => {
        if (!active) return
        if (result.state !== DataState.READY) {
          setDependencies(result)
          return
        }
        const reported = (result.data && result.data.dependencies) || {}
        setDependencies(
          envelope(DataState.READY, {
            traceId: result.traceId,
            data: { items: Object.entries(reported).map(([name, state]) => ({ name, state })) },
          }),
        )
      })
      .catch(error => {
        if (error && error.name === 'AbortError') return
        if (active) setDependencies(envelope(DataState.ERROR, { reason: 'health_failed' }))
      })

    canonical
      .integrations({ signal: controller.signal })
      .then(result => {
        if (active) setIntegrations(result)
      })
      .catch(error => {
        if (error && error.name === 'AbortError') return
        if (active) setIntegrations(envelope(DataState.ERROR, { reason: 'integrations_failed' }))
      })

    canonical
      .capabilities({ signal: controller.signal })
      .then(result => {
        if (active) setCapabilities(result)
      })
      .catch(error => {
        if (error && error.name === 'AbortError') return
        if (active) setCapabilities(envelope(DataState.ERROR, { reason: 'capabilities_failed' }))
      })

    return () => {
      active = false
      controller.abort()
    }
  }, [canonical])

  const data = useMemo(() => {
    const unserved = Object.fromEntries(UNSERVED_KEYS.map(key => [key, NOT_YET_SERVED]))
    const user = session && session.state === DataState.READY ? session.data.user || session.data : null
    const view = projection && projection.state === DataState.READY ? projection.data : null
    return {
      ...unserved,
      context: user
        ? envelope(DataState.READY, {
            data: {
              workspace_id: user.workspace_id || '—',
              project_id: user.project_id || '—',
              subproject_id: null,
              period: '—',
              goal: '—',
              // The pause is only ever reported by the server. Defaulting it
              // to false would tell an operator the workspace is running at
              // exactly the moment we cannot confirm that it is.
              paused: view ? view.paused === true : null,
            },
          })
        : session || NOT_YET_SERVED,
      attention:
        projection && projection.state === DataState.READY
          ? envelope(DataState.READY, {
              traceId: projection.traceId,
              data: { items: view.awaiting_decision || [] },
            })
          : projection || NOT_YET_SERVED,
      // Advisory only. It stops the UI offering a decision the server would
      // refuse; the server still decides. An unread projection yields no
      // permissions, which leaves the controls untouched rather than
      // greying out a screen for a reason we cannot state.
      permissions: view ? view.permissions || [] : null,
      fleet:
        fleet && fleet.state === DataState.READY
          ? envelope(DataState.READY, { traceId: fleet.traceId, data: { accounts: fleet.data.accounts || [] } })
          : fleet || NOT_YET_SERVED,
      fleetSummary:
        fleet && fleet.state === DataState.READY
          ? envelope(DataState.READY, { traceId: fleet.traceId, data: fleet.data.summary || {} })
          : fleet || NOT_YET_SERVED,
      // Account Fleet canonical read model (PR #166) -- a distinct route
      // family from `fleet`/`fleetSummary` above (the legacy `control-
      // surfaces/fleet` binding, untouched). `accountFleet`'s own `data`
      // shape (`{items, summary, freshness}`) already matches what
      // `AccountFleet.jsx`'s new table/summary cards read, so the list is
      // passed through unchanged; only the summary sub-object is projected
      // into its own key, the same split `fleet`/`fleetSummary` already
      // apply to one underlying read.
      accountFleetAccounts: accountFleet || NOT_YET_SERVED,
      accountFleetSummary:
        accountFleet && accountFleet.data
          ? envelope(accountFleet.state, {
              traceId: accountFleet.traceId,
              uncertainty: accountFleet.uncertainty,
              data: accountFleet.data.summary || null,
            })
          : accountFleet || NOT_YET_SERVED,
      // Plain value, not `pick()`-defaulted to a pending envelope: `null`
      // honestly means "no account selected yet", not "still loading".
      accountFleetDetail,
      // Same reasoning: `null` means "no account selected yet", not
      // "loading" or "unavailable" -- both real states of their own once a
      // selection exists.
      accountEditionBinding: accountEditionBindingState,
      // Plain value, not an envelope -- the real workspace role, reused
      // from the same read `knowledgeRole` below already performs. Only a
      // UI hint: the server's own 403 `owner_required` on bind/unbind is
      // still the actual gate.
      accountEditionRole: workspaceInfo && workspaceInfo.state === DataState.READY ? workspaceInfo.data.role || null : null,
      pipeline: pipeline || NOT_YET_SERVED,
      calendar: calendar || NOT_YET_SERVED,
      thread: thread || NOT_YET_SERVED,
      threadKind,
      knowledge: knowledgeSearch || NO_KNOWLEDGE_SEARCH_YET,
      knowledgeContext: knowledgeContext || NO_KNOWLEDGE_CONTEXT_YET,
      // Plain value, not an envelope -- same convention as `permissions`/
      // `recommendationAction` below: a UI hint only, `null` when the
      // workspace role has not resolved (or resolved to an error), never
      // defaulted to a permissive value.
      knowledgeRole: workspaceInfo && workspaceInfo.state === DataState.READY ? workspaceInfo.data.role || null : null,
      economics:
        profitCenter && profitCenter.state === DataState.READY
          ? envelope(DataState.READY, {
              traceId: profitCenter.traceId,
              data: {
                revenue: (profitCenter.data.profit_by_currency || []).map(item => item.revenue),
                cost: (profitCenter.data.profit_by_currency || []).map(item => item.cost),
                profit: (profitCenter.data.profit_by_currency || []).map(item => item.profit),
              },
            })
          : profitCenter || NOT_YET_SERVED,
      attribution:
        profitCenter && profitCenter.state === DataState.READY
          ? envelope(DataState.READY, {
              traceId: profitCenter.traceId,
              data: profitCenter.data.attribution || { conversions: 0, unattributed: 0, coverage: null },
            })
          : profitCenter || NOT_YET_SERVED,
      // Already a fully-shaped envelope from `canonical.projectProfitCenter()`
      // (ready/empty/partial/unavailable already resolved there against the
      // real response's own `status` field) -- no further transform needed.
      projectProfitCenter: projectProfitCenter || NOT_YET_SERVED,
      // Plain value, not an envelope -- same real workspace role as
      // `accountEditionRole`/`knowledgeRole` above, reused rather than
      // re-fetched. Only a UI hint: the server's own 403 `owner_required`
      // on every economics-input create route is still the actual gate.
      economicsInputRole: workspaceInfo && workspaceInfo.state === DataState.READY ? workspaceInfo.data.role || null : null,
      dependencies: dependencies || NOT_YET_SERVED,
      integrations: integrations || NOT_YET_SERVED,
      capabilities: capabilities || NOT_YET_SERVED,
      reports: reports || NOT_YET_SERVED,
      recommendation:
        projectToday && projectToday.state === DataState.READY
          ? todayRecommendationEnvelope(projectToday.data.recommendation, projectToday.traceId)
          : projectToday || NOT_YET_SERVED,
      alerts:
        projectToday && projectToday.state === DataState.READY
          ? todayAlertsEnvelope(projectToday.data.risk_alerts, projectToday.traceId)
          : projectToday || NOT_YET_SERVED,
      audit:
        projectToday && projectToday.state === DataState.READY
          ? todayAuditEnvelope(projectToday.data.decision_audit, projectToday.traceId)
          : projectToday || NOT_YET_SERVED,
      kpi:
        projectToday && projectToday.state === DataState.READY
          ? todayKpiEnvelope(projectToday.data.kpi, projectToday.traceId)
          : projectToday || NOT_YET_SERVED,
      evidence:
        projectToday && projectToday.state === DataState.READY
          ? todayEvidenceEnvelope(projectToday.data.evidence, projectToday.traceId)
          : projectToday || NOT_YET_SERVED,
      // Today-only, deliberately not part of the `recommendation` envelope
      // above -- see `todayRecommendationAction`'s own comment for why.
      recommendationAction:
        projectToday && projectToday.state === DataState.READY
          ? todayRecommendationAction(projectToday.data.recommendation)
          : null,
      // Already a fully-shaped envelope from `canonical.mediaOperations()`
      // (ready/empty/partial/unavailable all resolved there against the
      // registry's own `status` field) -- no further transform needed here.
      mediaOperations: mediaOperationsResult || NOT_YET_SERVED,
      // Distinct key from `calendar` above on purpose: `calendar` is the
      // legacy `control-surfaces/calendar` read `ContentPipeline.jsx` binds
      // to, untouched by this file's Publication Calendar Core wiring.
      publicationCalendar: publicationCalendarResult || NOT_YET_SERVED,
    }
  }, [
    session,
    dependencies,
    projection,
    integrations,
    capabilities,
    reports,
    fleet,
    accountFleet,
    accountFleetDetail,
    accountEditionBindingState,
    pipeline,
    calendar,
    profitCenter,
    projectProfitCenter,
    projectToday,
    mediaOperationsResult,
    publicationCalendarResult,
    knowledgeSearch,
    knowledgeContext,
    workspaceInfo,
    thread,
    threadKind,
  ])

  const handlers = useMemo(() => {
    let base = searchKnowledge ? { onSearchKnowledge: searchKnowledge } : {}
    if (searchKnowledgeContext) base = { ...base, onSearchKnowledgeContext: searchKnowledgeContext }
    if (promoteKnowledgeLesson) base = { ...base, onPromoteKnowledgeLesson: promoteKnowledgeLesson }
    if (selectAccount) base = { ...base, onSelectAccount: selectAccount }
    if (bindAccountEdition) base = { ...base, onBindAccountEdition: bindAccountEdition }
    if (unbindAccountEdition) base = { ...base, onUnbindAccountEdition: unbindAccountEdition }
    if (setProjectProfitCenterPeriod) base = { ...base, onSetProfitCenterPeriod: setProjectProfitCenterPeriod }
    if (sendMessage) base = { ...base, onSend: sendMessage }
    if (decideRecommendation) {
      base = {
        ...base,
        onApproveRecommendation: item => decideRecommendation('approve', item && item.action_id),
        onReviseRecommendation: (item, note) => decideRecommendation('revise', item && item.action_id, note),
        onRejectRecommendation: item => decideRecommendation('reject', item && item.action_id),
      }
    }
    if (createMediaOperation) base = { ...base, onCreateMediaOperation: createMediaOperation }
    if (createProject) base = { ...base, onCreateProject: createProject }
    if (createCalendarMaster) base = { ...base, onCreateCalendarMaster: createCalendarMaster }
    if (createCalendarOverride) base = { ...base, onCreateCalendarOverride: createCalendarOverride }
    if (createCalendarTransition) base = { ...base, onCreateCalendarTransition: createCalendarTransition }
    if (createManualConversion) base = { ...base, onCreateManualConversion: createManualConversion }
    if (createManualPayout) base = { ...base, onCreateManualPayout: createManualPayout }
    if (createManualCost) base = { ...base, onCreateManualCost: createManualCost }
    if (createManualContentCost) base = { ...base, onCreateManualContentCost: createManualContentCost }
    // No scope means no decision can be addressed to a project, so the
    // controls stay disabled rather than sending a request nobody can route.
    if (!decide) return base
    return {
      ...base,
      onApprove: item => decide('approve', item),
      onRevise: (item, note) => decide('revise', item, note),
      onReject: item => decide('reject', item),
      onRequestReport: requestReport,
    }
  }, [
    createMediaOperation,
    createProject,
    createCalendarMaster,
    createCalendarOverride,
    createCalendarTransition,
    decide,
    decideRecommendation,
    requestReport,
    searchKnowledge,
    searchKnowledgeContext,
    promoteKnowledgeLesson,
    selectAccount,
    bindAccountEdition,
    unbindAccountEdition,
    createManualConversion,
    createManualPayout,
    createManualCost,
    createManualContentCost,
    setProjectProfitCenterPeriod,
    sendMessage,
  ])

  return (
    <CanonicalV4App
      data={data}
      handlers={handlers}
      decision={decision}
      recommendationDecision={recommendationDecision}
      createMediaOperationOutcome={createMediaOperationOutcome}
      createProjectOutcome={createProjectOutcome}
      createCalendarMasterOutcome={createCalendarMasterOutcome}
      createCalendarOverrideOutcome={createCalendarOverrideOutcome}
      createCalendarTransitionOutcome={createCalendarTransitionOutcome}
      promoteLessonOutcome={promoteLessonOutcome}
      bindAccountEditionOutcome={bindAccountEditionOutcome}
      unbindAccountEditionOutcome={unbindAccountEditionOutcome}
      createConversionOutcome={createConversionOutcome}
      createPayoutOutcome={createPayoutOutcome}
      createCostOutcome={createCostOutcome}
      createContentCostOutcome={createContentCostOutcome}
      initialSection={initialSection}
    />
  )
}
