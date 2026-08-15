import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
  createOrchestratorThread,
  fetchOrchestratorThread,
  fetchOrchestratorThreads,
  sendOrchestratorTurn,
} from '../api'
import OrchestratorPanel from './OrchestratorPanel'

vi.mock('../api', () => ({
  createOrchestratorThread: vi.fn(),
  decideOrchestratorAction: vi.fn(),
  fetchOrchestratorThread: vi.fn(),
  fetchOrchestratorThreads: vi.fn(),
  sendOrchestratorTurn: vi.fn(),
}))

const WORKSPACE_ID = '11111111-1111-4111-8111-111111111111'
const PROJECT = {
  id: '22222222-2222-4222-8222-222222222222',
  name: 'Project',
}

describe('OrchestratorPanel C1 contracts', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    fetchOrchestratorThreads.mockResolvedValue([])
    createOrchestratorThread.mockResolvedValue({
      id: '33333333-3333-4333-8333-333333333333',
    })
    fetchOrchestratorThread.mockResolvedValue({
      thread: { id: '33333333-3333-4333-8333-333333333333' },
      messages: [],
      actions: [],
    })
    sendOrchestratorTurn.mockResolvedValue({})
  })

  it('lets the owner edit every required project input before approval', async () => {
    render(
      <OrchestratorPanel
        workspaceId={WORKSPACE_ID}
        project={PROJECT}
        role="owner"
      />,
    )
    fireEvent.click(await screen.findByRole('button', { name: 'Новый проект' }))

    const changes = [
      [/Название проекта/, 'New project'],
      [/Slug проекта/, 'new-project'],
      [/^Цель$/, 'Reach qualified buyers'],
      [/Основной KPI/, 'qualified_buyers'],
      [/^Рынок$/, 'B2B software'],
      [/^Источник$/, 'Owned newsletter'],
      [/^Оффер$/, 'Annual plan'],
      [/^Кампания$/, 'Pilot campaign'],
      [/Основная conversion/, 'PURCHASE'],
      [/Часовой пояс/, 'Europe/Berlin'],
      [/Расписание отчётов/, 'weekly Monday 09:00'],
      [/^GEO$/, 'DE'],
      [/^Язык$/, 'de'],
      [/Бюджет/, '250000'],
      [/^Валюта$/, 'USDT'],
      [/Prohibited actions/, 'external.publish,external.spend,account.delete'],
    ]
    for (const [label, value] of changes) {
      fireEvent.change(screen.getByLabelText(label), { target: { value } })
    }
    fireEvent.change(screen.getByLabelText(/Monetization model/), {
      target: { value: 'SUBSCRIPTION' },
    })
    fireEvent.change(screen.getByLabelText(/Тип источника/), {
      target: { value: 'content_rewards' },
    })
    fireEvent.change(screen.getByLabelText(/Risk class/), {
      target: { value: 'high' },
    })
    fireEvent.change(screen.getByLabelText(/^Autonomy$/), {
      target: { value: 'L2_BOUNDED_AUTONOMY' },
    })
    fireEvent.click(screen.getByRole('button', {
      name: 'Подготовить на подтверждение',
    }))

    await waitFor(() => expect(sendOrchestratorTurn).toHaveBeenCalledOnce())
    const intake = sendOrchestratorTurn.mock.calls[0][2].project_intake
    expect(intake.initial_policy).toMatchObject({
      goal: 'Reach qualified buyers',
      primary_kpi: 'qualified_buyers',
      conversion_events: ['PURCHASE'],
      risk_class: 'high',
      autonomy_levels: { project: 'L2_BOUNDED_AUTONOMY' },
      reporting_schedule: 'weekly Monday 09:00',
      prohibited_actions: [
        'external.publish',
        'external.spend',
        'account.delete',
      ],
    })
    expect(intake.market).toMatchObject({
      name: 'B2B software',
      geo_country_codes: ['DE'],
      languages: ['de'],
      timezone: 'Europe/Berlin',
    })
    expect(intake.source).toMatchObject({
      source_type: 'content_rewards',
      name: 'Owned newsletter',
    })
    expect(intake.offer.name).toBe('Annual plan')
    expect(intake.campaign).toMatchObject({
      monetization_model_key: 'SUBSCRIPTION',
      primary_conversion_key: 'PURCHASE',
      budget_minor: 250000,
      budget_currency: 'USDT',
    })
    expect(intake.initial_policy.budget_envelope.currency).toBe('USDT')
  })

  it('shows the complete action lifecycle and role-bounds approval', async () => {
    fetchOrchestratorThreads.mockResolvedValue([{ id: 'thread-1' }])
    fetchOrchestratorThread.mockResolvedValue({
      thread: { id: 'thread-1' },
      messages: [],
      actions: [{
        id: 'action-1',
        project_id: PROJECT.id,
        policy_version_id: 'policy-v1',
        action_type: 'project.resume',
        intent: 'Resume project',
        rationale: 'Incident is resolved',
        expected_effect: 'Processing resumes',
        estimated_cost_minor: 500,
        currency: 'USDT',
        risk_score: 85,
        autonomy_level: 'L3_EMERGENCY_CONTROL',
        evidence: { incident: 'INC-1' },
        status: 'needs_approval',
        policy_decision: { reason: 'explicit_approval_required' },
        latest_result: { resumed: false },
        latest_error_summary: 'Waiting for owner',
        rollback_plan: 'Pause again',
      }],
    })
    render(
      <OrchestratorPanel
        workspaceId={WORKSPACE_ID}
        project={PROJECT}
        role="editor"
      />,
    )
    for (const label of [
      'Что предлагается',
      'Почему',
      'Project',
      'Policy version',
      'Expected effect',
      'Estimated cost',
      'Risk',
      'Evidence',
      'Требуется approval',
      'Current state',
      'Execution result',
      'Error',
      'Rollback plan',
    ]) {
      expect(await screen.findByText(label)).toBeTruthy()
    }
    expect(screen.getByText('Waiting for owner')).toBeTruthy()
    expect(screen.getByText('500 minor units (USDT)')).toBeTruthy()
    expect(screen.queryByText('500 USDT')).toBeNull()
    expect(screen.getByRole('button', { name: 'Подтвердить' }).disabled).toBe(true)
    expect(screen.getByText(/роль editor недостаточна/)).toBeTruthy()
  })
})
