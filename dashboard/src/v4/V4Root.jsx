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
import { useEffect, useMemo, useState } from 'react'
import CanonicalV4App from './CanonicalV4App'
import { createCanonicalClient } from './canonicalClient'
import { DataState, envelope } from './contracts'
import './v4.css'

/** Sections whose canonical endpoint is not part of the repository gateway. */
const NOT_YET_SERVED = envelope(DataState.UNAVAILABLE, { reason: 'no_canonical_endpoint' })

const UNSERVED_KEYS = [
  'projects',
  'health',
  'kpi',
  'risks',
  'thread',
  'recommendation',
  'alerts',
  'audit',
  'pipeline',
  'calendar',
  'fleet',
  'fleetSummary',
  'knowledge',
  'gaps',
  'conflicts',
  'brainRuns',
  'economics',
  'attribution',
  'rounding',
  'reports',
  'integrations',
  'capabilities',
]

export default function V4Root({ client = null, initialSection = 'today' }) {
  const canonical = useMemo(() => client || createCanonicalClient(), [client])
  const [session, setSession] = useState(null)
  const [dependencies, setDependencies] = useState(null)
  const [projection, setProjection] = useState(null)

  const scope = useMemo(() => {
    if (!session || session.state !== DataState.READY) return null
    const user = session.data.user || session.data
    // Both identifiers must come from the server. Guessing either one would
    // read a project the operator was never scoped to.
    if (!user.workspace_id || !user.project_id) return null
    return { workspaceId: user.workspace_id, projectId: user.project_id }
  }, [session])

  useEffect(() => {
    if (!scope) {
      // No server-supplied scope is not the same as an empty project: say
      // which, rather than showing a queue that looks reassuringly clear.
      setProjection(envelope(DataState.UNAVAILABLE, { reason: 'no_active_project' }))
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
    return () => {
      active = false
      controller.abort()
    }
  }, [canonical, scope])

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
      dependencies: dependencies || NOT_YET_SERVED,
    }
  }, [session, dependencies, projection])

  return <CanonicalV4App data={data} handlers={{}} initialSection={initialSection} />
}
