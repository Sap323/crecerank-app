// @vitest-environment jsdom
import React from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'

const api = vi.hoisted(() => ({
  adminBulkPromptSourcesList: vi.fn(),
  adminBulkPromptSourcesStart: vi.fn(),
  adminBulkPromptSourcesStatus: vi.fn(),
}))

vi.mock('../api', () => ({
  ...api,
  providerLabels: { chatgpt: 'ChatGPT', aioverview: 'AI Overview', gemini: 'Gemini', perplexity: 'Perplexity' },
}))
vi.mock('../countriesData', () => ({
  FALLBACK_COUNTRIES: [{ code: 'AR', name: 'Argentina' }, { code: 'UY', name: 'Uruguay' }],
  countryFlagEmoji: (code) => `[${code}]`,
}))
vi.mock('../i18n/I18nContext.jsx', () => ({
  useI18n: () => ({ t: (key) => key }),
}))
vi.mock('./LlmProviderIcon.jsx', () => ({
  LlmProviderIcon: ({ provider }) => <span>{provider}-icon</span>,
}))
vi.mock('./SourcesCategoryDonut.jsx', () => ({
  default: ({ categoryCounts }) => <div data-testid="donut">{JSON.stringify(categoryCounts)}</div>,
}))

import AdminBulkPromptSourcesPanel from './AdminBulkPromptSourcesPanel.jsx'

afterEach(cleanup)

const completedJob = {
  job_id: 'job-complete',
  country_iso: 'UY',
  prompt_count: 2,
  prompts: ['long saved prompt one', 'long saved prompt two'],
  status: 'completed',
  summary: {
    prompt_count: 2,
    stats: { tasks_success: 8, tasks_total: 8, tasks_failed: 0, elapsed_sec: 12, unique_domains_total: 1 },
    category_by_provider: { chatgpt: { editorial: 2 } },
    by_provider: {
      chatgpt: [{
        rank: 1,
        domain: 'example.com',
        url_category: 'editorial',
        url_count: 2,
        citation_count: 3,
        prompt_count: 2,
        avg_relevance: 0.8,
        score: 9.5,
        urls: [
          { url: 'https://example.com/one', count: 2 },
          { url: 'https://example.com/two', count: 1 },
        ],
      }],
    },
    insights: { by_provider: { chatgpt: ['Strong source mix'] }, global: ['Diversify sources'] },
  },
}

beforeEach(() => {
  vi.clearAllMocks()
  api.adminBulkPromptSourcesList.mockResolvedValue({
    jobs: [{
      job_id: 'job-complete',
      country_iso: 'UY',
      prompt_count: 2,
      status: 'completed',
      preview_prompt: 'saved prompt',
      created_at: '2026-08-19T12:00:00Z',
    }],
  })
  api.adminBulkPromptSourcesStatus.mockResolvedValue(completedJob)
  api.adminBulkPromptSourcesStart.mockResolvedValue({
    job_id: 'job-running',
    status: 'queued',
    task_count: 8,
  })
})

describe('AdminBulkPromptSourcesPanel', () => {
  it('deduplicates prompt lines and starts the selected-country analysis', async () => {
    render(<AdminBulkPromptSourcesPanel />)
    await screen.findByText('2 prompts')

    const textarea = screen.getByPlaceholderText(/mejor crédito hipotecario/)
    fireEvent.change(textarea, {
      target: { value: 'a sufficiently long prompt\n\na sufficiently long prompt\nanother sufficiently long prompt' },
    })
    expect(screen.getByText(/2 prompts · ~8 tareas/)).toBeTruthy()
    fireEvent.change(screen.getByRole('combobox'), { target: { value: 'UY' } })
    fireEvent.click(screen.getByRole('button', { name: 'Analizar fuentes' }))

    await waitFor(() => expect(api.adminBulkPromptSourcesStart).toHaveBeenCalledWith({
      countryIso: 'UY',
      prompts: ['a sufficiently long prompt', 'another sufficiently long prompt'],
    }))
    expect(screen.getByText('queued')).toBeTruthy()
  })

  it('reopens completed jobs, renders source metrics, and expands URLs', async () => {
    render(<AdminBulkPromptSourcesPanel />)
    const historyJob = await screen.findByRole('button', { name: /2 prompts.*completed/s })
    fireEvent.click(historyJob)

    expect(await screen.findByText('example.com')).toBeTruthy()
    expect(screen.getByText(/OK 8\/8/)).toBeTruthy()
    expect(screen.getByText('Strong source mix')).toBeTruthy()
    expect(screen.getByText('Diversify sources')).toBeTruthy()
    expect(screen.queryByText('https://example.com/one')).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: /example\.com/ }))
    expect(screen.getByText('https://example.com/one').getAttribute('href')).toBe('https://example.com/one')
    expect(screen.getByText('2 citas')).toBeTruthy()
  })

  it('shows history and saved-job request failures', async () => {
    api.adminBulkPromptSourcesList.mockRejectedValueOnce(new Error('history offline'))
    render(<AdminBulkPromptSourcesPanel />)
    expect(await screen.findByText('history offline')).toBeTruthy()

    api.adminBulkPromptSourcesStatus.mockRejectedValueOnce(new Error('job missing'))
    api.adminBulkPromptSourcesList.mockResolvedValueOnce({
      jobs: [{ job_id: 'bad', country_iso: 'AR', prompt_count: 1, status: 'failed' }],
    })
    fireEvent.click(screen.getByRole('button', { name: 'Actualizar lista' }))
    const badJob = await screen.findByRole('button', { name: /1 prompts.*failed/s })
    fireEvent.click(badJob)
    expect(await screen.findByText('job missing')).toBeTruthy()
  })
})
