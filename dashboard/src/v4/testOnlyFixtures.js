/**
 * TEST-ONLY seed data for Dashboard V4.
 *
 * Every value here is fabricated. It exists so the canonical screens can be
 * rendered and asserted without a server, and each envelope is built with
 * `testOnlyEnvelope`, which stamps `isTestOnly` so the UI labels it as test
 * data. Nothing in this module may be presented as a live result (R6-AC-08),
 * and no production code path imports it.
 */
import { ActionLifecycle, DataState, testOnlyEnvelope } from './contracts'

export const TEST_ONLY_WORKSPACE = 'workspace-test-only'
export const TEST_ONLY_PROJECT = 'project-test-only'

export function testOnlyOrchestratorEnvelope() {
  return testOnlyEnvelope(DataState.READY, {
    data: {
      active_context: {
        workspace_id: TEST_ONLY_WORKSPACE,
        project_id: TEST_ONLY_PROJECT,
        subproject_id: null,
        version: 2,
      },
      recommendation: {
        headline: 'Тестовая рекомендация',
        rationale: 'Демонстрационный текст для проверки вёрстки.',
        confidence: 'medium',
      },
      approvals: [
        {
          action_id: 'action-test-1',
          action_type: 'publication.publish',
          state: ActionLifecycle.PROPOSED,
          risk: 'high',
          approval_required: true,
        },
      ],
      risk_alerts: [{ code: 'budget', severity: 'medium', message: 'Тестовое предупреждение о бюджете' }],
      kpi: [{ label: 'Конверсии', value: 12 }],
      evidence: [{ label: 'Источник', reference: 'test-only://evidence/1' }],
      decision_audit: [
        { occurred_at: '2026-01-01T00:00:00Z', actor: 'test-only-owner', event: 'proposal.created' },
      ],
    },
  })
}

export function testOnlyProfitEnvelope() {
  return testOnlyEnvelope(DataState.PARTIAL, {
    uncertainty: ['mixed_currency_requires_exchange_rate'],
    data: {
      revenue: [
        { currency: 'USDT', scale: 0, amount: 500 },
        { currency: 'RUB', scale: 2, amount: 999 },
      ],
      cost: [{ currency: 'USD', scale: 0, amount: 10 }],
      coverage: 0.5,
    },
  })
}

export function testOnlyCabinetEnvelope() {
  return testOnlyEnvelope(DataState.READY, {
    data: {
      display_name: 'Тестовый пользователь',
      role: 'owner',
      status: 'active',
      activity: [{ occurred_at: '2026-01-01T00:00:00Z', summary: 'Тестовое действие' }],
      shortcuts: [{ id: 'reports', label: 'Отчёты' }],
    },
  })
}

export function testOnlyCapabilityEnvelope() {
  return testOnlyEnvelope(DataState.READY, {
    data: {
      capabilities: {
        language: { available: true, allowed_roles: ['owner'] },
        storage: { available: true, blocking: ['quota_unverified'] },
        publication: { available: false, requires_external: true, reason: 'no_registered_adapter' },
        messaging: { available: false, reason: 'disabled_by_flag' },
      },
    },
  })
}
