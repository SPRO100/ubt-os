import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import CanonicalV4App, { screenFromHash } from './CanonicalV4App'
import { DataState, envelope } from './contracts'
import {
  testOnlyCabinetEnvelope,
  testOnlyCapabilityEnvelope,
  testOnlyOrchestratorEnvelope,
  testOnlyProfitEnvelope,
} from './testOnlyFixtures'

describe('Dashboard V4 shell', () => {
  it('renders the three canonical screens', () => {
    render(<CanonicalV4App orchestrator={testOnlyOrchestratorEnvelope()} />)
    for (const label of ['Orchestrator First', 'Profit Center', 'Personal Cabinet']) {
      expect(screen.getByRole('button', { name: label })).toBeTruthy()
    }
    expect(screen.getByRole('heading', { level: 2, name: 'Orchestrator First' })).toBeTruthy()
  })

  it('falls back to the orchestrator screen for an unknown hash', () => {
    expect(screenFromHash('#/profit')).toBe('profit')
    expect(screenFromHash('#/nonsense')).toBe('orchestrator')
    expect(screenFromHash(undefined)).toBe('orchestrator')
  })

  it('shows a loading state instead of an empty panel when data is missing', () => {
    render(<CanonicalV4App />)
    expect(screen.getByRole('status').textContent).toContain('Загружаем')
  })

  it('exposes a skip link and a focusable main region', () => {
    const { container } = render(<CanonicalV4App orchestrator={testOnlyOrchestratorEnvelope()} />)
    expect(container.querySelector('.v4-skip-link')).toBeTruthy()
    expect(container.querySelector('main#v4-main')).toBeTruthy()
  })

  it('marks the active nav item for assistive technology', () => {
    const { container } = render(<CanonicalV4App orchestrator={testOnlyOrchestratorEnvelope()} />)
    const current = container.querySelectorAll('[aria-current="page"]')
    expect(current).toHaveLength(1)
    expect(current[0].textContent).toBe('Orchestrator First')
  })
})

describe('Orchestrator First screen', () => {
  it('shows context, recommendation, approvals, risk, KPI, evidence and audit together', () => {
    render(<CanonicalV4App orchestrator={testOnlyOrchestratorEnvelope()} />)
    for (const heading of ['Активный контекст', 'Рекомендация', 'Ожидают решения', 'Риски', 'KPI', 'Доказательства', 'Аудит решений']) {
      expect(screen.getByRole('heading', { level: 3, name: heading })).toBeTruthy()
    }
  })

  it('labels seeded data so it cannot be read as a live result', () => {
    const { container } = render(<CanonicalV4App orchestrator={testOnlyOrchestratorEnvelope()} />)
    const marker = container.querySelector('[data-test-only="true"]')
    expect(marker).toBeTruthy()
    expect(marker.textContent).toContain('Тестовые данные')
  })

  it('surfaces the action lifecycle and risk of every pending approval', () => {
    const { container } = render(<CanonicalV4App orchestrator={testOnlyOrchestratorEnvelope()} />)
    const approval = container.querySelector('.v4-approval')
    expect(approval.getAttribute('data-risk')).toBe('high')
    expect(within(approval).getByText('Предложено')).toBeTruthy()
  })

  it('disables the approval control when no handler was supplied', () => {
    const { container } = render(<CanonicalV4App orchestrator={testOnlyOrchestratorEnvelope()} />)
    expect(container.querySelector('.v4-approval__action').disabled).toBe(true)
  })

  it('reports an outage with its reason rather than an empty screen', () => {
    render(<CanonicalV4App orchestrator={envelope(DataState.UNAVAILABLE, { reason: 'network_unreachable' })} />)
    expect(screen.getByText('Источник недоступен')).toBeTruthy()
    expect(screen.getByText('network_unreachable')).toBeTruthy()
  })
})

describe('Profit Center screen', () => {
  it('keeps currencies apart and states the mixed-currency uncertainty', () => {
    const { container } = render(<CanonicalV4App profit={testOnlyProfitEnvelope()} initialScreen="profit" />)
    expect(screen.getByText('500 USDT')).toBeTruthy()
    expect(screen.getByText('9.99 RUB')).toBeTruthy()
    expect(screen.getByText('10 USD')).toBeTruthy()
    expect(container.querySelector('[data-uncertainty="mixed_currency_requires_exchange_rate"]')).toBeTruthy()
  })

  it('never prints a combined cross-currency total', () => {
    const { container } = render(<CanonicalV4App profit={testOnlyProfitEnvelope()} initialScreen="profit" />)
    expect(container.textContent).not.toContain('Итого:')
    expect(container.textContent).toContain('Полнота данных: 50%')
  })
})

describe('Personal Cabinet screen', () => {
  it('shows identity, activity and shortcuts', () => {
    render(<CanonicalV4App cabinet={testOnlyCabinetEnvelope()} initialScreen="cabinet" />)
    expect(screen.getByText('Тестовый пользователь')).toBeTruthy()
    expect(screen.getByRole('navigation', { name: 'Быстрые переходы' })).toBeTruthy()
  })

  it('labels every capability, including the ones the server never mentioned', () => {
    const { container } = render(
      <CanonicalV4App cabinet={testOnlyCabinetEnvelope()} capabilities={testOnlyCapabilityEnvelope()} initialScreen="cabinet" />,
    )
    expect(container.querySelector('[data-capability="publication"]').getAttribute('data-maturity')).toBe(
      'pending_external',
    )
    expect(container.querySelector('[data-capability="messaging"]').getAttribute('data-maturity')).toBe('unavailable')
    expect(container.querySelector('[data-capability="research"]').getAttribute('data-maturity')).toBe('unknown')
    expect(container.querySelector('[data-capability="storage"]').getAttribute('data-maturity')).toBe('partial')
  })
})
