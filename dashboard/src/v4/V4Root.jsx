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
  'attention',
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
              paused: false,
            },
          })
        : session || NOT_YET_SERVED,
      dependencies: dependencies || NOT_YET_SERVED,
    }
  }, [session, dependencies])

  return <CanonicalV4App data={data} handlers={{}} initialSection={initialSection} />
}
