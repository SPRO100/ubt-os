import { useEffect, useState } from 'react'
import {
  DASHBOARD_BFF_ENABLED,
  getDashboardSession,
  loginDashboard,
  logoutDashboard,
} from '../api'

const DEFAULT_AUTH_API = {
  getSession: getDashboardSession,
  login: loginDashboard,
  logout: logoutDashboard,
}

export default function AuthGate({
  children,
  enabled = DASHBOARD_BFF_ENABLED,
  authApi = DEFAULT_AUTH_API,
}) {
  const [status, setStatus] = useState(enabled ? 'loading' : 'legacy')
  const [session, setSession] = useState(null)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    if (!enabled) return undefined
    let active = true

    authApi.getSession()
      .then(current => {
        if (!active) return
        setSession(current)
        setStatus(current ? 'authenticated' : 'anonymous')
      })
      .catch(err => {
        if (!active) return
        setError(err.message || 'Не удалось проверить сессию')
        setStatus('error')
      })

    const onExpired = () => {
      setSession(null)
      setStatus('anonymous')
      setError('Сессия истекла. Войдите снова.')
    }
    window.addEventListener('ubt:session-expired', onExpired)
    return () => {
      active = false
      window.removeEventListener('ubt:session-expired', onExpired)
    }
  }, [authApi, enabled])

  async function handleLogin(event) {
    event.preventDefault()
    setError('')
    setStatus('submitting')
    try {
      const current = await authApi.login(email.trim(), password)
      setPassword('')
      setSession(current)
      setStatus('authenticated')
    } catch (err) {
      setError(err.message || 'Не удалось войти')
      setStatus('anonymous')
    }
  }

  async function handleLogout() {
    try {
      await authApi.logout()
    } catch {
      // Local session state is cleared even if provider revocation is unavailable.
    }
    setSession(null)
    setStatus('anonymous')
  }

  if (!enabled) {
    return children({ session: null, onLogout: null })
  }

  if (status === 'loading') {
    return (
      <main className="auth-shell" aria-live="polite">
        <div className="auth-card auth-loading">
          <div className="auth-logo" aria-hidden="true">U</div>
          <div>Проверяем защищённую сессию…</div>
        </div>
      </main>
    )
  }

  if (status === 'error') {
    return (
      <main className="auth-shell">
        <div className="auth-card">
          <div className="auth-logo" aria-hidden="true">U</div>
          <h1>Dashboard временно недоступен</h1>
          <p className="auth-copy">{error}</p>
          <button className="btn btn-primary btn-block" onClick={() => window.location.reload()}>
            Повторить
          </button>
        </div>
      </main>
    )
  }

  if (status !== 'authenticated') {
    return (
      <main className="auth-shell">
        <form className="auth-card" onSubmit={handleLogin}>
          <div className="auth-logo" aria-hidden="true">U</div>
          <div className="auth-eyebrow">UBT OS · secure dashboard</div>
          <h1>Вход в систему</h1>
          <p className="auth-copy">
            Сессия хранится в защищённой HttpOnly-cookie. API-ключи не передаются браузеру.
          </p>
          <label className="auth-field">
            <span>Email</span>
            <input
              className="form-control"
              type="email"
              value={email}
              onChange={event => setEmail(event.target.value)}
              autoComplete="username"
              required
              autoFocus
            />
          </label>
          <label className="auth-field">
            <span>Пароль</span>
            <input
              className="form-control"
              type="password"
              value={password}
              onChange={event => setPassword(event.target.value)}
              autoComplete="current-password"
              minLength={8}
              required
            />
          </label>
          {error && <div className="auth-error" role="alert">{error}</div>}
          <button
            className="btn btn-primary btn-block"
            type="submit"
            disabled={status === 'submitting'}
          >
            {status === 'submitting' ? 'Входим…' : 'Войти'}
          </button>
        </form>
      </main>
    )
  }

  return children({ session, onLogout: handleLogout })
}
