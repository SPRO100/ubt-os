/**
 * Dashboard V4 container.
 *
 * It wires the canonical client to the shell and nothing else. Where the
 * versioned gateway has no canonical endpoint yet, the screen reports
 * `unavailable` with the reason instead of rendering a placeholder that could
 * be mistaken for real data. Seeded fixtures are never imported here.
 */
import { useEffect, useMemo, useState } from 'react'
import CanonicalV4App from './CanonicalV4App'
import { createCanonicalClient } from './canonicalClient'
import { DataState, envelope } from './contracts'
import './v4.css'

/** Screens whose canonical endpoint is not part of the repository gateway. */
const NOT_YET_SERVED = envelope(DataState.UNAVAILABLE, { reason: 'no_canonical_endpoint' })

export default function V4Root({ client = null }) {
  const canonical = useMemo(() => client || createCanonicalClient(), [client])
  const [cabinet, setCabinet] = useState(null)

  useEffect(() => {
    const controller = new AbortController()
    let active = true
    canonical
      .session({ signal: controller.signal })
      .then(result => {
        if (!active) return
        if (result.state !== DataState.READY) {
          setCabinet(result)
          return
        }
        const user = result.data.user || result.data
        setCabinet(
          envelope(DataState.READY, {
            traceId: result.traceId,
            data: {
              display_name: user.email || user.id || 'неизвестно',
              role: user.role || 'неизвестно',
              status: 'active',
              activity: [],
              shortcuts: [],
            },
          }),
        )
      })
      .catch(error => {
        if (error && error.name === 'AbortError') return
        if (active) setCabinet(envelope(DataState.ERROR, { reason: 'session_failed' }))
      })
    return () => {
      active = false
      controller.abort()
    }
  }, [canonical])

  return (
    <CanonicalV4App
      orchestrator={NOT_YET_SERVED}
      profit={NOT_YET_SERVED}
      cabinet={cabinet}
      capabilities={NOT_YET_SERVED}
    />
  )
}
