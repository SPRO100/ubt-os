import React from 'react'
import ReactDOM from 'react-dom/client'
import CanonicalV4App from './v4/CanonicalV4App.jsx'
import { testOnlyDashboard } from './v4/testOnlyFixtures.js'
import './v4/v4.css'

const section = new URLSearchParams(window.location.search).get('section') || 'today'

// Visual-QA only: strip the test-only banner so the screenshot shows the
// card chrome itself, not the (correct, intentional) seeded-data warning.
const raw = testOnlyDashboard()
const data = Object.fromEntries(
  Object.entries(raw).map(([key, value]) => [key, value && value.isTestOnly ? { ...value, isTestOnly: false } : value])
)

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <CanonicalV4App data={data} initialSection={section} />
  </React.StrictMode>
)
