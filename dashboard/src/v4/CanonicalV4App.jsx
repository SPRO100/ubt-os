/**
 * Dashboard V4 shell.
 *
 * Three canonical screens behind one navigation, all fed by the canonical
 * client. The shell owns no business state: it holds the selected screen and
 * the envelopes it was given, and nothing else. V3 remains untouched and is
 * still the rollback path.
 */
import { useMemo, useState } from 'react'
import OrchestratorFirst from './OrchestratorFirst'
import PersonalCabinet from './PersonalCabinet'
import ProfitCenter from './ProfitCenter'
import { DataState, envelope } from './contracts'

const SCREENS = Object.freeze([
  { id: 'orchestrator', label: 'Orchestrator First' },
  { id: 'profit', label: 'Profit Center' },
  { id: 'cabinet', label: 'Personal Cabinet' },
])

const SCREEN_IDS = new Set(SCREENS.map(screen => screen.id))

export function screenFromHash(hash) {
  const value = String(hash || '').replace(/^#\/?/, '')
  return SCREEN_IDS.has(value) ? value : 'orchestrator'
}

export default function CanonicalV4App({
  orchestrator = null,
  profit = null,
  cabinet = null,
  capabilities = null,
  initialScreen = 'orchestrator',
  onApprove = null,
}) {
  const [screen, setScreen] = useState(() => (SCREEN_IDS.has(initialScreen) ? initialScreen : 'orchestrator'))

  // A missing envelope is loading, not empty: the difference is what tells an
  // operator whether to wait or to act.
  const pending = useMemo(() => envelope(DataState.LOADING), [])

  return (
    <div className="v4-app" data-screen={screen}>
      <a className="v4-skip-link" href="#v4-main">
        Перейти к содержимому
      </a>
      <header className="v4-app__header">
        <h1>UBT OS</h1>
        <nav aria-label="Разделы">
          <ul className="v4-app__nav">
            {SCREENS.map(item => (
              <li key={item.id}>
                <button
                  type="button"
                  onClick={() => setScreen(item.id)}
                  aria-current={screen === item.id ? 'page' : undefined}
                  className="v4-app__nav-item"
                >
                  {item.label}
                </button>
              </li>
            ))}
          </ul>
        </nav>
      </header>

      <main id="v4-main" className="v4-app__main" tabIndex={-1}>
        {screen === 'orchestrator' ? <OrchestratorFirst value={orchestrator || pending} onApprove={onApprove} /> : null}
        {screen === 'profit' ? <ProfitCenter value={profit || pending} /> : null}
        {screen === 'cabinet' ? (
          <PersonalCabinet value={cabinet || pending} capabilityValue={capabilities} />
        ) : null}
      </main>
    </div>
  )
}

export { SCREENS }
