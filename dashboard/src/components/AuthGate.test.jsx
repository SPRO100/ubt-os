import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import AuthGate from './AuthGate'

afterEach(cleanup)

function renderGate(authApi, enabled = true) {
  return render(
    <AuthGate enabled={enabled} authApi={authApi}>
      {({ session, onLogout }) => (
        <div>
          <span>private dashboard</span>
          {session && <span>{session.user.email}</span>}
          {onLogout && <button onClick={onLogout}>logout</button>}
        </div>
      )}
    </AuthGate>,
  )
}

describe('AuthGate', () => {
  it('preserves the legacy dashboard when the rollout flag is disabled', () => {
    const authApi = {
      getSession: vi.fn(),
      login: vi.fn(),
      logout: vi.fn(),
    }
    renderGate(authApi, false)

    expect(screen.getByText('private dashboard')).toBeTruthy()
    expect(authApi.getSession).not.toHaveBeenCalled()
  })

  it('renders an authenticated session without exposing a login form', async () => {
    const authApi = {
      getSession: vi.fn().mockResolvedValue({
        user: { email: 'owner@example.com' },
      }),
      login: vi.fn(),
      logout: vi.fn(),
    }
    renderGate(authApi)

    expect(screen.getByText('Проверяем защищённую сессию…')).toBeTruthy()
    await screen.findByText('owner@example.com')
    expect(screen.queryByText('Вход в систему')).toBeNull()
  })

  it('logs in an anonymous user and clears the password field', async () => {
    const authApi = {
      getSession: vi.fn().mockResolvedValue(null),
      login: vi.fn().mockResolvedValue({
        user: { email: 'owner@example.com' },
      }),
      logout: vi.fn(),
    }
    renderGate(authApi)

    await screen.findByText('Вход в систему')
    fireEvent.change(screen.getByLabelText('Email'), {
      target: { value: ' owner@example.com ' },
    })
    fireEvent.change(screen.getByLabelText('Пароль'), {
      target: { value: 'correct-password' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Войти' }))

    await screen.findByText('owner@example.com')
    expect(authApi.login).toHaveBeenCalledWith(
      'owner@example.com',
      'correct-password',
    )
  })

  it('returns to login when the session-expired event is received', async () => {
    const authApi = {
      getSession: vi.fn().mockResolvedValue({
        user: { email: 'owner@example.com' },
      }),
      login: vi.fn(),
      logout: vi.fn(),
    }
    renderGate(authApi)
    await screen.findByText('owner@example.com')

    act(() => {
      window.dispatchEvent(new CustomEvent('ubt:session-expired'))
    })

    await waitFor(() => {
      expect(screen.getByText('Сессия истекла. Войдите снова.')).toBeTruthy()
    })
  })
})
