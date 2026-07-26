import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App.jsx'
import AuthGate from './components/AuthGate.jsx'
import CanonicalApp from './v3/CanonicalApp.jsx'
import { DASHBOARD_V3 } from './api'
import './App.css'

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <AuthGate>
      {({ session, onLogout }) => (
        DASHBOARD_V3
          ? <CanonicalApp session={session} onLogout={onLogout} />
          : <App session={session} onLogout={onLogout} />
      )}
    </AuthGate>
  </React.StrictMode>
)
