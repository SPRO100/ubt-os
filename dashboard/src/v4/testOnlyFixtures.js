/**
 * TEST-ONLY seed data for Dashboard V4.
 *
 * Every value here is fabricated. It exists so nine canonical screens can be
 * rendered and asserted without a server. Each envelope is built with
 * `testOnlyEnvelope`, which stamps `isTestOnly` so the UI labels it as test
 * data; nothing here may be presented as a live result, and no production
 * module imports this file.
 *
 * The figures deliberately describe UBT-OS's own domain — projects, accounts,
 * leads, USDT/USD/RUB — rather than the metrics that happened to appear in
 * the visual reference. The reference supplied a look, not a business.
 */
import { ActionLifecycle, DataState, testOnlyEnvelope } from './contracts'

export const TEST_ONLY_WORKSPACE = 'workspace-test-only'
export const TEST_ONLY_PROJECT = 'project-test-only'

export function testOnlyContext() {
  return testOnlyEnvelope(DataState.READY, {
    data: {
      workspace_id: TEST_ONLY_WORKSPACE,
      project_id: TEST_ONLY_PROJECT,
      subproject_id: null,
      period: '13–19 мая',
      goal: 'Тестовая цель проекта',
      paused: false,
      version: 2,
    },
  })
}

export function testOnlyProjects() {
  return testOnlyEnvelope(DataState.READY, {
    data: {
      projects: [{ id: TEST_ONLY_PROJECT, name: 'Тестовый проект' }],
      subprojects: [{ id: 'subproject-test-only', name: 'Тестовый подпроект' }],
    },
  })
}

export function testOnlyAttention() {
  return testOnlyEnvelope(DataState.READY, {
    data: {
      items: [
        {
          action_id: 'action-test-1',
          action_type: 'publication.publish',
          title: 'Опубликовать тестовый материал',
          state: ActionLifecycle.PROPOSED,
          risk: 'high',
        },
        {
          action_id: 'action-test-2',
          action_type: 'policy.activate',
          title: 'Активировать тестовую политику',
          state: ActionLifecycle.REVISION_REQUESTED,
          risk: 'standard',
          revision_note: 'Уточнить границы бюджета',
        },
      ],
    },
  })
}

export function testOnlyKpi() {
  return testOnlyEnvelope(DataState.READY, {
    data: {
      items: [
        { label: 'Лиды', value: 42, delta: 6, delta_label: 'к прошл. неделе', trend: [30, 33, 31, 36, 39, 42] },
        { label: 'Конверсия', value: '4,1%', delta: -0.3, delta_label: 'п.п.', trend: [4.4, 4.3, 4.2, 4.1] },
        { label: 'Публикаций', value: 18, delta: 0, trend: [16, 17, 18, 18] },
      ],
    },
  })
}

export function testOnlyThread() {
  return testOnlyEnvelope(DataState.READY, {
    data: {
      messages: [
        { sequence: 0, author: 'user', text: 'Что произошло за ночь?', occurred_at: '08:31' },
        {
          sequence: 1,
          author: 'orchestrator',
          text: 'Ночью проверено 12 источников. Одно изменение и одна рекомендация.',
          occurred_at: '08:31',
        },
      ],
    },
  })
}

export function testOnlyRecommendation() {
  return testOnlyEnvelope(DataState.READY, {
    data: {
      headline: 'Тестовая рекомендация по распределению публикаций',
      why: ['Тестовое основание один', 'Тестовое основание два'],
      expected_effect: ['Лиды: +10…+15%', 'Затраты: без изменений'],
      estimated_cost: '≈ 0 USDT (перераспределение)',
      risk: 'Средний',
      risk_reason: 'Тестовое пояснение риска.',
      confidence: '0.72',
      evidence: [
        { label: 'Метрики публикаций', reference: 'test-only://evidence/1' },
        { label: 'Знания проекта', reference: 'test-only://evidence/2' },
      ],
    },
  })
}

/**
 * Today-exclusive, mirroring V4Root's own `todayRecommendationAction()` --
 * deliberately NOT nested inside `testOnlyRecommendation()`'s envelope,
 * since production never puts `action` there either (see V4Root.jsx's
 * comment on why the decision-only contract's action must stay out of the
 * envelope Strategy Lab also reads).
 */
export function testOnlyRecommendationAction() {
  return {
    action_id: 'action-test-1',
    action_type: 'publication.publish',
    state: ActionLifecycle.PROPOSED,
  }
}

export function testOnlyAlerts() {
  return testOnlyEnvelope(DataState.READY, {
    data: {
      items: [
        {
          kind: 'auth_failure',
          severity: 'critical',
          reason: 'Тестовый сбой аутентификации аккаунта',
          delivery: 'immediate',
          occurrence: 1,
        },
        {
          kind: 'budget_threshold',
          severity: 'warning',
          reason: 'Тестовое превышение порога бюджета',
          delivery: 'digest',
          occurrence: 3,
        },
      ],
    },
  })
}

export function testOnlyEvidence() {
  return testOnlyEnvelope(DataState.READY, {
    data: {
      items: [
        {
          id: 'evidence-test-1',
          title: 'Отчёт: публикации по дням',
          source: 'Метрики публикаций',
          updated_at: '2026-01-01T08:15:00Z',
        },
        {
          id: 'evidence-test-2',
          title: 'Таблица: доход по источникам',
          source: 'Атрибуция',
          updated_at: '2026-01-01T07:50:00Z',
        },
        {
          id: 'evidence-test-3',
          title: 'Знания проекта: гипотезы квартала',
          source: 'Project Brain',
          updated_at: '2025-12-31T21:10:00Z',
        },
      ],
    },
  })
}

export function testOnlyAudit() {
  return testOnlyEnvelope(DataState.READY, {
    data: {
      items: [
        { occurred_at: '2026-01-01T08:31:00Z', actor: 'test-only-owner', event: 'action.proposed' },
        { occurred_at: '2026-01-01T09:02:00Z', actor: 'test-only-owner', event: 'action.revision_requested' },
      ],
    },
  })
}

export function testOnlyPipeline() {
  return testOnlyEnvelope(DataState.READY, {
    data: {
      by_stage: { blueprint: 3, master: 2, revision: 1, platform_variant: 4, account_edition: 6 },
      items: [
        {
          artifact_id: 'artifact-test-1',
          title: 'Тестовый мастер-ролик',
          stage: 'master',
          moderation: 'passed',
          project_id: TEST_ONLY_PROJECT,
        },
        {
          artifact_id: 'artifact-test-2',
          title: 'Тестовое издание под аккаунт',
          stage: 'account_edition',
          moderation: 'needs_review',
          project_id: TEST_ONLY_PROJECT,
        },
      ],
    },
  })
}

export function testOnlyCalendar() {
  return testOnlyEnvelope(DataState.READY, {
    data: {
      slots: [
        {
          slot_id: 'slot-test-1',
          scheduled_at: '2026-01-02T10:00:00Z',
          account_id: 'account-test-1',
          platform: 'fake_platform',
          artifact_id: 'artifact-test-2',
          state: 'запланировано',
        },
      ],
    },
  })
}

export function testOnlyFleet() {
  return testOnlyEnvelope(DataState.READY, {
    data: {
      accounts: [
        {
          account_id: 'account-test-1',
          project_id: TEST_ONLY_PROJECT,
          health: 'healthy',
          safety: 'normal',
          publishable: true,
          reasons: ['all_signals_ok'],
        },
        {
          account_id: 'account-test-2',
          project_id: TEST_ONLY_PROJECT,
          health: 'degraded',
          safety: 'manual_review',
          publishable: false,
          reasons: ['engagement_collapsed', 'unknown:proxy'],
        },
        {
          account_id: 'account-test-3',
          project_id: TEST_ONLY_PROJECT,
          health: 'blocked',
          safety: 'paused',
          publishable: false,
          reasons: ['deliberate_state_preserved'],
        },
      ],
    },
  })
}

export function testOnlyFleetSummary() {
  return testOnlyEnvelope(DataState.READY, {
    data: { total: 3, publishable: 1, needs_attention: 2, warming: 0 },
  })
}

export function testOnlyKnowledge() {
  return testOnlyEnvelope(DataState.READY, {
    data: {
      items: [
        {
          id: 'knowledge-test-1',
          title: 'Тестовое утверждение о нише',
          status: 'verified',
          confidence: 0.8,
          source_title: 'test-only://source/1',
          captured_at: '2026-01-01',
        },
      ],
    },
  })
}

export function testOnlyGaps() {
  return testOnlyEnvelope(DataState.READY, {
    data: {
      items: [
        { id: 'gap-test-1', question: 'Нет данных о сезонности спроса', severity: 'medium', blocks: 'план на квартал' },
      ],
    },
  })
}

export function testOnlyConflicts() {
  return testOnlyEnvelope(DataState.READY, {
    data: {
      items: [
        {
          id: 'conflict-test-1',
          subject: 'Средний срок сделки',
          left: 'Источник A: 5 дней',
          right: 'Источник B: 12 дней',
        },
      ],
    },
  })
}

export function testOnlyBrainRuns() {
  return testOnlyEnvelope(DataState.READY, {
    data: {
      items: [{ run_id: 'run-test-1', started_at: '2026-01-01T03:00:00Z', state: 'завершён', documents: 12, accepted: 4 }],
    },
  })
}

export function testOnlyEconomics() {
  return testOnlyEnvelope(DataState.PARTIAL, {
    uncertainty: ['mixed_currency_requires_exchange_rate'],
    data: {
      revenue: [
        { currency: 'USDT', scale: 0, amount: 500 },
        { currency: 'RUB', scale: 2, amount: 999 },
      ],
      cost: [{ currency: 'USD', scale: 0, amount: 10 }],
      profit: [{ currency: 'USDT', scale: 0, amount: 490 }],
    },
  })
}

export function testOnlyAttribution() {
  return testOnlyEnvelope(DataState.READY, {
    data: { coverage: 0.5, conversions: 12, unattributed: 6, pending: 2, conversions_trend: [8, 9, 11, 12] },
  })
}

export function testOnlyRounding() {
  return testOnlyEnvelope(DataState.READY, {
    data: { items: [{ source_event_id: 'event-test-1', note: 'rounded_down_by_33/100_minor_units' }] },
  })
}

export function testOnlyReports() {
  return testOnlyEnvelope(DataState.READY, {
    data: {
      items: [
        {
          report_id: 'report-test-1',
          period: 'daily',
          framing: 'operational',
          headline: '12 конверсий, записей 30. Данные неполные.',
          lines: ['Выручка: 500 USDT', 'Затраты: 10 USD', 'Неполнота: incomplete_record'],
          explained_lines: [
            'Выручка: 500 USDT',
            'Затраты: 10 USD',
            'Неполнота: incomplete_record',
            'Достоверность: средняя',
            'Полнота данных: 50%',
          ],
          uncertainty: ['mixed_currency_requires_exchange_rate'],
        },
      ],
    },
  })
}

export function testOnlyDependencies() {
  return testOnlyEnvelope(DataState.READY, {
    data: {
      items: [
        { name: 'database', state: 'healthy' },
        { name: 'queue', state: 'unknown' },
      ],
    },
  })
}

export function testOnlyIntegrations() {
  return testOnlyEnvelope(DataState.READY, {
    data: {
      items: [
        { integration: 'publication', maturity: 'experimental', reason: 'not_declared' },
        { integration: 'storage', maturity: 'canary', reason: null },
      ],
    },
  })
}

export function testOnlyCapabilities() {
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

/** Everything at once, for rendering the whole shell in a test. */
export function testOnlyDashboard() {
  return {
    context: testOnlyContext(),
    projects: testOnlyProjects(),
    kpi: testOnlyKpi(),
    attention: testOnlyAttention(),
    thread: testOnlyThread(),
    recommendation: testOnlyRecommendation(),
    recommendationAction: testOnlyRecommendationAction(),
    alerts: testOnlyAlerts(),
    audit: testOnlyAudit(),
    evidence: testOnlyEvidence(),
    pipeline: testOnlyPipeline(),
    calendar: testOnlyCalendar(),
    fleet: testOnlyFleet(),
    fleetSummary: testOnlyFleetSummary(),
    knowledge: testOnlyKnowledge(),
    gaps: testOnlyGaps(),
    conflicts: testOnlyConflicts(),
    brainRuns: testOnlyBrainRuns(),
    economics: testOnlyEconomics(),
    attribution: testOnlyAttribution(),
    rounding: testOnlyRounding(),
    reports: testOnlyReports(),
    dependencies: testOnlyDependencies(),
    integrations: testOnlyIntegrations(),
    capabilities: testOnlyCapabilities(),
  }
}
