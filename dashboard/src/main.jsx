import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App.jsx'
import AuthGate from './components/AuthGate.jsx'
import CanonicalApp from './v3/CanonicalApp.jsx'
import V4Root from './v4/V4Root.jsx'
import { DASHBOARD_V3, DASHBOARD_V4 } from './api'
import './App.css'

function selectShell({ session, onLogout }) {
  if (DASHBOARD_V4) return <V4Root />
  if (DASHBOARD_V3) return <CanonicalApp session={session} onLogout={onLogout} />
  return <App session={session} onLogout={onLogout} />
}

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <AuthGate>{props => selectShell(props)}</AuthGate>
  </React.StrictMode>
)
