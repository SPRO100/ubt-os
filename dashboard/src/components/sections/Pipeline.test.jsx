import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import Pipeline from './Pipeline'

const apiMocks = vi.hoisted(() => ({
  fetchN8nWorkflows: vi.fn().mockResolvedValue({
    error: null,
    workflows: [{ id: 'wf-1', name: 'health-monitor', active: true }],
  }),
  toggleN8nWorkflow: vi.fn().mockResolvedValue({ status: 'ok' }),
}))

vi.mock('../../api', () => ({
  DASHBOARD_BFF_ENABLED: true,
  N8N_URL: '',
  getN8nApiKey: vi.fn(() => ''),
  fetchN8nWorkflows: apiMocks.fetchN8nWorkflows,
  toggleN8nWorkflow: apiMocks.toggleN8nWorkflow,
}))

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

describe('Pipeline in dashboard BFF mode', () => {
  it('loads server-managed workflows without a key prompt or admin link', async () => {
    render(<Pipeline />)

    await screen.findByText(/credential хранится на сервере/)
    expect(apiMocks.fetchN8nWorkflows).toHaveBeenCalled()
    expect(screen.queryByPlaceholderText('n8n_api_......')).toBeNull()
    expect(screen.queryByRole('link', { name: 'Открыть n8n →' })).toBeNull()
    expect(screen.getByText('● активен')).toBeTruthy()
  })

  it('toggles a workflow through the shared BFF client', async () => {
    render(<Pipeline />)

    const stop = await screen.findByRole('button', { name: 'Стоп' })
    fireEvent.click(stop)

    await waitFor(() => {
      expect(apiMocks.toggleN8nWorkflow).toHaveBeenCalledWith('wf-1', false)
    })
  })
})
