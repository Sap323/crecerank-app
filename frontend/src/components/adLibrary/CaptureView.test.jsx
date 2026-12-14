// @vitest-environment jsdom
import React from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'

const api = vi.hoisted(() => ({
  adminAdLibraryCaptureDelete: vi.fn(),
  adminAdLibraryCaptureList: vi.fn(),
  adminAdLibraryCapturePreview: vi.fn(),
  adminAdLibraryCaptureStart: vi.fn(),
  adminAdLibraryCaptureStatus: vi.fn(),
  adminAdLibraryPrompts: vi.fn(),
}))

vi.mock('../../api.js', () => api)
vi.mock('../../countriesData.js', () => ({
  countryFlagEmoji: (country) => `[${country}]`,
}))

import CaptureView from './CaptureView.jsx'

afterEach(cleanup)

beforeEach(() => {
  vi.clearAllMocks()
  api.adminAdLibraryPrompts.mockResolvedValue({
    prompts: [
      { prompt_id: 'p1', prompt_text: 'Buy a laptop', country: 'UY', categoria: 'Tech', activo: true },
      { prompt_id: 'p2', prompt_text: 'Choose insurance', country: 'UY', categoria: 'Finance', activo: true },
      { prompt_id: 'p3', prompt_text: 'Inactive', country: 'UY', categoria: 'Tech', activo: false },
    ],
  })
  api.adminAdLibraryCaptureList.mockResolvedValue({
    jobs: [{
      job_id: 'job-old',
      country_iso: 'UY',
      prompt_count: 2,
      repetitions: 1,
      status: 'completed',
      fill_rate_pct: 50,
      created_at: '2026-08-18T12:00:00Z',
    }],
  })
  api.adminAdLibraryCapturePreview.mockResolvedValue({
    prompt_count: 2,
    repetitions: 1,
    task_count: 2,
    estimated_credits: 14,
    categories: ['Tech', 'Finance'],
  })
  api.adminAdLibraryCaptureStart.mockResolvedValue({ job_id: 'job-new', status: 'running' })
  api.adminAdLibraryCaptureDelete.mockResolvedValue({ ok: true, job_id: 'job-old' })
  api.adminAdLibraryCaptureStatus.mockResolvedValue({
    job_id: 'job-old',
    status: 'completed',
    summary: {
      fill_rate_pct: 50,
      runs_ok: 1,
      runs_failed: 1,
      ads_new: 2,
      fill_rate_by_category: {
        Tech: { fill_rate_pct: 50, runs_with_ads: 1, runs_ok: 1, runs_failed: 1, cards: 2 },
      },
    },
  })
})

describe('CaptureView', () => {
  it('previews and starts a capture with the current request', async () => {
    render(<CaptureView />)
    expect(screen.getByText('Cargando capturas…')).toBeTruthy()
    expect(await screen.findByText('Nueva captura')).toBeTruthy()

    expect(await screen.findByText(/2 prompts × 1 = 2 tareas · 14 créditos/)).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Repeticiones'), { target: { value: '3' } })
    await waitFor(() => expect(api.adminAdLibraryCapturePreview).toHaveBeenLastCalledWith(expect.objectContaining({
      countryIso: 'UY',
      engine: 'cloro',
      repetitions: 3,
      setMode: 'all',
      sampleSize: 50,
    })))

    fireEvent.click(screen.getByRole('button', { name: 'Lanzar captura' }))
    await waitFor(() => expect(api.adminAdLibraryCaptureStart).toHaveBeenCalledWith(expect.objectContaining({
      repetitions: 3,
      engine: 'cloro',
    })))
    expect(screen.getByRole('button', { name: 'Ejecutando…' }).disabled).toBe(true)
    expect(screen.getByText(/Corrida job-new · running/)).toBeTruthy()
  })

  it('supports manual selection and reopens completed history summaries', async () => {
    render(<CaptureView />)
    await screen.findByText('Nueva captura')

    fireEvent.change(screen.getByLabelText('Set'), { target: { value: 'manual' } })
    expect(screen.getByRole('button', { name: 'Lanzar captura' }).disabled).toBe(true)
    fireEvent.click(screen.getByText(/p1/).closest('label').querySelector('input'))
    await waitFor(() => expect(api.adminAdLibraryCapturePreview).toHaveBeenLastCalledWith(expect.objectContaining({
      setMode: 'manual',
      promptIds: ['p1'],
    })))

    fireEvent.click(screen.getByRole('button', { name: /UY · 2 prompts × 1/ }))
    expect(await screen.findByText(/Corrida job-old · completed/)).toBeTruthy()
    expect(screen.getAllByText('Fill rate').length).toBeGreaterThan(0)
    expect(screen.getByText('Tech')).toBeTruthy()
    expect(screen.getAllByText('50%').length).toBeGreaterThan(0)
  })

  it('shows live progress for a running capture', async () => {
    api.adminAdLibraryCaptureList.mockResolvedValue({
      jobs: [{
        job_id: 'job-run',
        country_iso: 'MX',
        prompt_count: 300,
        repetitions: 1,
        status: 'running',
        progress_done: 42,
        progress_total: 300,
        progress_pct: 14,
        created_at: '2026-08-21T11:08:00Z',
      }],
    })
    api.adminAdLibraryCaptureStatus.mockResolvedValue({
      job_id: 'job-run',
      status: 'running',
      task_count: 300,
      started_at: '2026-08-21T11:08:00Z',
      progress: { done: 42, total: 300, ok: 40, failed: 2, with_ads: 18, pct: 14 },
    })
    render(<CaptureView />)
    expect(await screen.findByRole('button', { name: /MX · 300 prompts × 1/ })).toBeTruthy()
    expect(screen.getByText(/running · 42\/300 \(14%\)/)).toBeTruthy()
    expect(screen.getByText('42 / 300 tareas')).toBeTruthy()
    expect(screen.getByText(/faltan 258/)).toBeTruthy()
  })

  it('lets the admin choose 200 rotating prompts and delete a finished capture', async () => {
    window.confirm = vi.fn(() => true)
    render(<CaptureView />)
    await screen.findByText('Nueva captura')
    fireEvent.change(screen.getByLabelText('Cuántos prompts'), { target: { value: '200' } })
    await waitFor(() => expect(api.adminAdLibraryCapturePreview).toHaveBeenLastCalledWith(expect.objectContaining({
      sampleSize: 200,
      promptsPerConversation: 1,
    })))
    fireEvent.change(screen.getByLabelText('Conversación'), { target: { value: '3' } })
    await waitFor(() => expect(api.adminAdLibraryCapturePreview).toHaveBeenLastCalledWith(expect.objectContaining({
      sampleSize: 200,
      promptsPerConversation: 3,
    })))
    fireEvent.click(screen.getByRole('button', { name: 'Borrar' }))
    await waitFor(() => expect(api.adminAdLibraryCaptureDelete).toHaveBeenCalledWith('job-old'))
  })

  it('labels a capture completed when fewer than 10% of runs failed', async () => {
    api.adminAdLibraryCaptureList.mockResolvedValue({
      jobs: [{
        job_id: 'job-ar',
        country_iso: 'AR',
        prompt_count: 50,
        repetitions: 1,
        status: 'completed',
        error: '1 corrida falló tras el reintento',
        ads_new: 6,
        ads_known: 0,
        runs_ok: 49,
        runs_failed: 1,
        fill_rate_pct: 12,
        created_at: '2026-10-24T11:55:00Z',
      }],
    })
    render(<CaptureView />)
    expect(await screen.findByText(/completed · 6 anuncios capturados · fill 12% · 1 corrida falló tras el reintento/)).toBeTruthy()
    expect(screen.queryByText(/^failed/)).toBeNull()
  })

  it('shows captured ads next to a failed capture, including zero', async () => {
    api.adminAdLibraryCaptureList.mockResolvedValue({
      jobs: [{
        job_id: 'job-uy',
        country_iso: 'UY',
        prompt_count: 50,
        repetitions: 2,
        status: 'failed',
        error: '57 corridas fallaron tras el reintento',
        ads_new: 0,
        ads_known: 0,
        runs_ok: 43,
        runs_failed: 57,
        runs_with_ads: 0,
        created_at: '2026-10-24T10:16:00Z',
      }],
    })
    api.adminAdLibraryCaptureStatus.mockResolvedValue({
      job_id: 'job-uy',
      status: 'failed',
      error: '57 corridas fallaron tras el reintento',
      summary: {
        fill_rate_pct: 0,
        runs_ok: 43,
        runs_failed: 57,
        runs_with_ads: 0,
        ads_new: 0,
        ads_known: 0,
        runs: [
          { success: false, error: "{'code': 'INTERNAL_SERVER_ERROR', 'message': 'Task failed after max retries'}" },
          { success: true, error: null },
        ],
      },
    })
    render(<CaptureView />)
    expect(await screen.findByText(/failed · 0 anuncios capturados · 57 corridas fallaron tras el reintento/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /UY · 50 prompts × 2/ }))
    expect(await screen.findByText(/Corrida job-uy · failed · 0 anuncios capturados · 57 corridas fallaron/)).toBeTruthy()
    expect(screen.getByText('0 anuncios capturados. 0 de 43 corridas ok devolvieron anuncios. 57 corridas fallaron.')).toBeTruthy()
    expect(screen.getByText(/1 · Cloro no pudo completar la tarea/)).toBeTruthy()
  })

  it('labels completed fill rate and stuck running jobs without progress', async () => {
    api.adminAdLibraryCaptureList.mockResolvedValue({
      jobs: [
        {
          job_id: 'job-done',
          country_iso: 'MX',
          prompt_count: 142,
          repetitions: 2,
          status: 'completed',
          fill_rate_pct: 54.93,
          created_at: '2026-08-21T12:32:00Z',
        },
        {
          job_id: 'job-ghost',
          country_iso: 'MX',
          prompt_count: 300,
          repetitions: 1,
          status: 'running',
          created_at: '2026-08-21T11:08:00Z',
        },
      ],
    })
    render(<CaptureView />)
    expect(await screen.findByText(/completed · fill 54.93%/)).toBeTruthy()
    expect(screen.getByText(/running · sin avance/)).toBeTruthy()
  })

  it('labels Captura v2 with DataForSEO cost instead of Cloro credits', async () => {
    api.adminAdLibraryCapturePreview.mockResolvedValue({
      prompt_count: 2,
      repetitions: 1,
      task_count: 2,
      estimated_credits: 0,
      estimated_usd: 0.008,
      engine: 'dataforseo',
      categories: ['Tech', 'Finance'],
    })
    render(<CaptureView engine="dataforseo" />)
    expect(await screen.findByText('Captura v2 (DataForSEO)')).toBeTruthy()
    expect(await screen.findByText(/2 prompts × 1 = 2 tareas · ~USD 0.008/)).toBeTruthy()
    expect(api.adminAdLibraryCaptureList).toHaveBeenCalledWith({ limit: 40, engine: 'dataforseo' })
  })

  it('reports initialization failures', async () => {
    api.adminAdLibraryPrompts.mockRejectedValueOnce(new Error('capture unavailable'))
    render(<CaptureView />)
    expect(await screen.findByText('capture unavailable')).toBeTruthy()
    expect(screen.getByText('Todavía no hay corridas.')).toBeTruthy()
  })
})
