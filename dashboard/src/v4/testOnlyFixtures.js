/**
 * TEST-ONLY seed data for Dashboard V4.
 *
 * Every value here is fabricated. It exists so ten canonical screens can be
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

/**
 * Shaped exactly like V4Root's `todayKpiEnvelope()` output -- the same
 * per-currency lanes and scalar metrics the real `/today` KPI block carries,
 * not the pre-#145 shape. There is no trend/time-series field on the server
 * contract (`TodayKpiContract`), so none is fabricated here either.
 */
export function testOnlyKpi() {
  return testOnlyEnvelope(DataState.READY, {
    data: {
      periodStart: '2026-01-01T00:00:00Z',
      periodEnd: '2026-01-02T00:00:00Z',
      timezone: 'UTC',
      metrics: {
        clicks: 420,
        conversions: 36,
        attributed_conversions: 30,
        attribution_unknown: 6,
        pending_conversions: 2,
        reversed_conversions: 1,
        attribution_coverage: 0.83,
      },
      moneyByCurrency: [
        { currency: 'USDT', revenue_minor: 12_000_000, cost_minor: 3_000_000, net_minor: 9_000_000, scale: 6, source_count: 1 },
      ],
      capturedAt: '2026-01-01T08:00:00Z',
      latestSourceAt: '2026-01-01T08:00:00Z',
      freshness: 'fresh',
      completeness: 'complete',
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

/**
 * Shaped exactly like V4Root's `todayEvidenceEnvelope()` output -- real
 * `source_kind`/`provenance`/`freshness`/`completeness`/`status` fields from
 * `TodayEvidenceContract`, never an invented title or service name.
 */
export function testOnlyEvidence() {
  return testOnlyEnvelope(DataState.READY, {
    data: {
      items: [
        {
          evidence_id: 'evidence-test-1',
          source_kind: 'economics_snapshot',
          source_field: 'economics_snapshot',
          provenance: { source_reference: 'economics-worker', created_by_type: 'system' },
          occurred_at: '2026-01-01T08:00:00Z',
          captured_at: '2026-01-01T08:15:00Z',
          freshness: 'fresh',
          completeness: 'partial',
          status: 'unverified',
          reason: 'derived_snapshot_provenance_missing',
        },
        {
          evidence_id: 'evidence-test-2',
          source_kind: 'claim_evidence',
          source_field: 'evidence_summary',
          provenance: { source_reference: 'report://project/1', content_hash: 'a'.repeat(64) },
          occurred_at: '2025-12-31T21:00:00Z',
          captured_at: '2025-12-31T21:10:00Z',
          freshness: 'stale',
          completeness: 'complete',
          status: 'verified',
          reason: null,
        },
        {
          evidence_id: 'evidence-test-3',
          source_kind: 'brain_document',
          source_field: 'document',
          provenance: { source_reference: 'brain://document/1', content_hash: 'c'.repeat(64) },
          occurred_at: null,
          captured_at: '2025-12-31T18:00:00Z',
          freshness: 'stale',
          completeness: 'complete',
          status: 'verified',
          reason: null,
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

/**
 * Shaped like the real `mediaOperations()` client method's own output
 * (`{items, freshness}`, PR #151's `MediaOperationsResponse`/
 * `MediaOperationItem` untouched) -- one operation with a real attempt
 * history, not a fabricated video/preview.
 */
export function testOnlyMediaOperations() {
  return testOnlyEnvelope(DataState.READY, {
    data: {
      items: [
        {
          operation_id: 'media-op-test-1',
          operation_type: 'caption',
          status: 'succeeded',
          workspace_id: TEST_ONLY_WORKSPACE,
          project_id: TEST_ONLY_PROJECT,
          subproject_id: 'subproject-test-only',
          idempotency_key: 'media-caption-test-1',
          provider: null,
          result: { text_ref: 'test-only://caption/1' },
          error: null,
          lineage: null,
          audit: { actor_id: 'test-only-owner', occurred_at: '2026-01-01T08:00:00Z', source: 'media_operations.created_by', security_event_linked: false },
          attempts_count: 1,
          attempts: [
            { attempt_id: 'attempt-test-1', attempt_no: 1, status: 'succeeded', started_at: '2026-01-01T08:00:00Z', ended_at: '2026-01-01T08:00:05Z', error_code: null, error_summary: null },
          ],
          created_at: '2026-01-01T08:00:00Z',
          updated_at: '2026-01-01T08:00:05Z',
          completed_at: '2026-01-01T08:00:05Z',
        },
        {
          operation_id: 'media-op-test-2',
          operation_type: 'video_stock',
          status: 'failed',
          workspace_id: TEST_ONLY_WORKSPACE,
          project_id: TEST_ONLY_PROJECT,
          subproject_id: 'subproject-test-only',
          idempotency_key: 'media-video-stock-test-2',
          provider: null,
          result: null,
          error: { code: 'provider_unavailable', summary: 'Media provider is unavailable', retryable: true },
          lineage: null,
          audit: { actor_id: 'test-only-owner', occurred_at: '2026-01-01T09:00:00Z', source: 'media_operations.created_by', security_event_linked: false },
          attempts_count: 1,
          attempts: [
            { attempt_id: 'attempt-test-2', attempt_no: 1, status: 'unavailable', started_at: '2026-01-01T09:00:00Z', ended_at: '2026-01-01T09:00:03Z', error_code: 'provider_unavailable', error_summary: 'Media provider is unavailable' },
          ],
          created_at: '2026-01-01T09:00:00Z',
          updated_at: '2026-01-01T09:00:03Z',
          completed_at: '2026-01-01T09:00:03Z',
        },
      ],
      freshness: { complete: true, limit: 100 },
    },
  })
}

/**
 * Shaped like the real `publicationCalendar()` client method's own output
 * (`{items, freshness}`, Publication Calendar Core, PR #155) -- each item is
 * `{entry_id, entry_kind, data}`, the actual shape `read_publication_
 * calendar_v7` returns, not a flattened guess. One master (approved, with a
 * real approval reference) and one Account Edition override under it
 * (scheduled, its own effective time) -- distinct entry kinds, distinct
 * states, no fabricated publication: neither item carries a
 * `publication.platform_post_id`, so neither renders as published.
 */
export function testOnlyPublicationCalendar() {
  return testOnlyEnvelope(DataState.READY, {
    data: {
      items: [
        {
          entry_id: 'calendar-master-test-1',
          entry_kind: 'master',
          version: 2,
          data: {
            master_entry_id: null,
            account_id: null,
            version: 2,
            content_lineage: { ref: 'platform_variant:test-only-1' },
            state: 'approved',
            scheduled_at_utc: '2026-01-02T09:00:00+00:00',
            timezone: 'Europe/Moscow',
            local_datetime: '2026-01-02T12:00:00',
            owner_moscow_datetime: '2026-01-02T12:00:00',
            dst_resolution: 'not_applicable',
            approval: { approval_id: 'approval-test-1', actor: 'test-only-owner', occurred_at: '2026-01-01T10:00:00Z', policy_version: 'policy-test-1' },
            publication: { platform_post_id: null, published_at: null },
            audit: { created_at: '2026-01-01T08:00:00Z', updated_at: '2026-01-01T10:00:00Z', last_actor: 'test-only-owner' },
            media_operation: null,
            error_code: null,
          },
        },
        {
          entry_id: 'calendar-edition-test-1',
          entry_kind: 'edition',
          version: 1,
          data: {
            master_entry_id: 'calendar-master-test-1',
            account_id: 'account-test-1',
            version: 1,
            account_edition_ref: 'account-edition-test-1',
            content_lineage: { ref: 'platform_variant:test-only-1' },
            state: 'scheduled',
            scheduled_at_utc: '2026-01-02T09:30:00+00:00',
            timezone: 'America/New_York',
            local_datetime: '2026-01-02T04:30:00',
            owner_moscow_datetime: '2026-01-02T12:30:00',
            dst_resolution: 'fold_0',
            approval: { approval_id: 'approval-test-1', actor: 'test-only-owner', occurred_at: '2026-01-01T10:00:00Z', policy_version: null },
            publication: { platform_post_id: null, published_at: null },
            audit: { created_at: '2026-01-01T08:05:00Z', updated_at: '2026-01-01T10:05:00Z', last_actor: 'test-only-owner' },
            media_operation: null,
            error_code: null,
          },
        },
      ],
      freshness: { as_of: '2026-01-01T10:05:00Z', complete: true },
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

/**
 * Account Fleet canonical read model (`list_accounts`, PR #166) -- a
 * distinct route family from `testOnlyFleet()`/`testOnlyFleetSummary()`
 * above, which fixture the legacy `control-surfaces/fleet` binding.
 */
export function testOnlyAccountFleetAccounts() {
  return testOnlyEnvelope(DataState.READY, {
    data: {
      items: [
        {
          account_id: 'canonical-account-test-1',
          workspace_id: 'workspace-test-1',
          project_id: TEST_ONLY_PROJECT,
          display_name: 'Тестовый аккаунт (canonical)',
          platform: 'tiktok',
          status: 'active',
          risk_class: 'white',
          health: 'healthy',
          safety: 'normal',
          health_score: 95,
          publishable: true,
          health_reasons: [],
          version: 2,
          created_at: '2026-08-01T00:00:00Z',
          updated_at: '2026-08-12T08:00:00Z',
          freshness: 'fresh',
          provenance: 'mixed',
          availability: 'ready',
          edition_binding: { status: 'unavailable', edition_ids: [], reason: 'account_edition_identifier_not_persisted' },
          audit: { actor_id: 'health-worker', occurred_at: '2026-08-12T08:00:00Z', source: 'account_health_events' },
        },
      ],
    },
  })
}

export function testOnlyAccountFleetSummary() {
  return testOnlyEnvelope(DataState.READY, {
    data: { total: 1, ready: 1, partial: 0, unavailable: 0 },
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

/** `/knowledge/context`'s own shape -- distinct from `testOnlyKnowledge()` above, which fixtures `/knowledge/search`. */
export function testOnlyKnowledgeContext() {
  return testOnlyEnvelope(DataState.READY, {
    data: {
      items: [
        {
          // A real `KnowledgeContextItem.id` is a UUID (`project_brain_
          // contracts.py`) -- this fixture uses one so it exercises the
          // same UUID-shape validation the promotion form applies to a real
          // response, unlike `account_id` fixtures elsewhere (`accounts.id`
          // really is human-readable TEXT in this codebase).
          id: '5b1e6b0a-2f3d-4a7a-9c1a-0f2b6b0e8f31',
          role: 'lesson',
          scope: 'PROJECT',
          project_id: 'project-test-1',
          title: 'Тестовый урок для продвижения',
          content: 'Обобщённое содержание тестового урока.',
          confidence: 0.7,
          status: 'active',
          language: 'ru',
          geo: 'RU',
          captured_at: '2026-01-01T00:00:00Z',
          freshness: 'fresh',
          provenance_source: 'test-only://context/1',
          provenance_timestamp: '2026-01-01T00:00:00Z',
          source_project_id: 'project-test-1',
          owner_approved: false,
        },
      ],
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

/**
 * Project Profit Center canonical read model (`project_profit_center`, PR
 * #169) -- a distinct route family from `testOnlyEconomics()`/
 * `testOnlyAttribution()` above, which fixture the legacy
 * `control-surfaces/profit-center` binding. Mixed-currency payouts (USD +
 * RUB) with no confirmed FX, matching the real service's own uncertainty
 * vocabulary, so tests can assert on real codes rather than invented ones.
 */
export function testOnlyProjectProfitCenter() {
  return testOnlyEnvelope(DataState.PARTIAL, {
    uncertainty: ['mixed_currency_requires_exchange_rate'],
    data: {
      periodStart: '2026-07-01T00:00:00Z',
      periodEnd: '2026-08-01T00:00:00Z',
      revenue: {
        status: 'ready',
        amounts: [{ amount: 10_000_000, scale: 6, currency: 'USD', source_count: 1 }],
        provenance: [],
        uncertainty: ['conversion_value_not_settled_payout'],
      },
      payouts: {
        status: 'ready',
        amounts: [
          { amount: 5_000_000, scale: 6, currency: 'USD', source_count: 1 },
          { amount: 500_000_000, scale: 6, currency: 'RUB', source_count: 1 },
        ],
        provenance: [],
        uncertainty: [],
      },
      costs: {
        status: 'ready',
        amounts: [{ amount: 2_000_000, scale: 6, currency: 'USD', source_count: 1 }],
        provenance: [],
        uncertainty: [],
      },
      contentCosts: {
        status: 'empty',
        amounts: [],
        provenance: [],
        uncertainty: [],
      },
      profit: {
        status: 'partial',
        amounts: [],
        provenance: [],
        uncertainty: ['mixed_currency_requires_exchange_rate'],
      },
      conversions: {
        status: 'ready',
        total: 4,
        attributed: 3,
        attribution_unknown: 1,
        pending: 0,
        reversed: 0,
        coverage: 0.75,
        provenance: [],
        uncertainty: [],
      },
      roi: { status: 'unavailable', uncertainty: ['mixed_currency_requires_exchange_rate'] },
      roas: { status: 'unavailable', uncertainty: ['mixed_currency_requires_exchange_rate'] },
      provenance: [
        {
          source_table: 'payout_events',
          source_count: 2,
          freshness: 'fresh',
          completeness: 'complete',
          reason: null,
        },
        {
          source_table: 'exchange_rates',
          source_count: 0,
          freshness: 'unknown',
          completeness: 'unavailable',
          reason: null,
        },
      ],
      availability: {
        conversion_events: 'available',
        attribution_results: 'available',
        payout_events: 'available',
        cost_events: 'available',
        content_cost_events: 'available',
        exchange_rates: 'available',
        project_economics_snapshots: 'available',
      },
      generatedAt: '2026-08-12T00:00:00Z',
    },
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
    mediaOperations: testOnlyMediaOperations(),
    publicationCalendar: testOnlyPublicationCalendar(),
    fleet: testOnlyFleet(),
    fleetSummary: testOnlyFleetSummary(),
    accountFleetAccounts: testOnlyAccountFleetAccounts(),
    accountFleetSummary: testOnlyAccountFleetSummary(),
    knowledge: testOnlyKnowledge(),
    knowledgeContext: testOnlyKnowledgeContext(),
    knowledgeRole: 'owner',
    gaps: testOnlyGaps(),
    conflicts: testOnlyConflicts(),
    brainRuns: testOnlyBrainRuns(),
    economics: testOnlyEconomics(),
    attribution: testOnlyAttribution(),
    rounding: testOnlyRounding(),
    projectProfitCenter: testOnlyProjectProfitCenter(),
    reports: testOnlyReports(),
    dependencies: testOnlyDependencies(),
    integrations: testOnlyIntegrations(),
    capabilities: testOnlyCapabilities(),
  }
}
