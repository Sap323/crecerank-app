// @vitest-environment jsdom
import React from 'react'
import { MemoryRouter } from 'react-router-dom'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api, applyDefaultApiMocks } from '../test/mockApi.js'

vi.mock('../api.js', async (importOriginal) => {
  const { mockApiModule } = await import('../test/mockApi.js')
  return mockApiModule(importOriginal)
})
vi.mock('lottie-react', () => ({ default: () => <div data-testid="lottie" /> }))
vi.mock('posthog-js/react', () => ({ usePostHog: () => ({ capture: vi.fn() }) }))

import { I18nProvider } from '../i18n/I18nContext.jsx'
import AdminBrandOverlapPanel from './AdminBrandOverlapPanel.jsx'
import AdminRepeatPromptPanel from './AdminRepeatPromptPanel.jsx'
import AdminEsEnExperimentPanel from './AdminEsEnExperimentPanel.jsx'
import AdminGoogleChatgptOverlapPanel from './AdminGoogleChatgptOverlapPanel.jsx'
import AdminContentPlanPanel from './AdminContentPlanPanel.jsx'

function wrap(ui) {
  return render(
    <I18nProvider>
      <MemoryRouter>{ui}</MemoryRouter>
    </I18nProvider>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  applyDefaultApiMocks()
  window.prompt = vi.fn(() => 'SERPs sucias')
  URL.createObjectURL = vi.fn(() => 'blob:test')
  URL.revokeObjectURL = vi.fn()
})

afterEach(cleanup)

describe('admin panel flows', () => {
  it('loads a saved brand-overlap job, switches tabs and exports CSVs', async () => {
    wrap(<AdminBrandOverlapPanel />)
    const saved = await screen.findByRole('button', { name: /completed/i })
    fireEvent.click(saved)
    expect(await screen.findByText('CSV marcas')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'CSV marcas' }))
    fireEvent.click(screen.getByRole('button', { name: 'CSV respuestas LLM' }))
    fireEvent.click(screen.getByRole('button', { name: 'CSV overlap' }))
    fireEvent.click(screen.getByRole('button', { name: 'Marcas extraídas' }))
    fireEvent.click(screen.getByRole('button', { name: 'Overlap' }))
    fireEvent.click(screen.getByRole('button', { name: 'Respuestas LLM' }))
    fireEvent.click(screen.getByRole('button', { name: 'Actualizar lista' }))
    const area = screen.getByPlaceholderText(/mejor crm/i)
    fireEvent.change(area, { target: { value: 'Mejores herramientas GEO para pymes' } })
    fireEvent.click(screen.getByRole('button', { name: 'Analizar overlap' }))
    await waitFor(() => expect(api.adminBrandOverlapStart).toHaveBeenCalled())
  })

  it('starts a repeat-prompt job and downloads the CSV', async () => {
    wrap(<AdminRepeatPromptPanel />)
    const saved = await screen.findByText(/completed/i)
    fireEvent.click(saved.closest('button'))
    expect(await screen.findByRole('button', { name: 'Descargar CSV' })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Ver respuesta completa' }))
    fireEvent.click(screen.getByRole('button', { name: 'Descargar CSV' }))
    fireEvent.change(screen.getByLabelText('Prompt'), {
      target: { value: 'Mejores herramientas GEO para pymes' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Correr 2 vez/ }))
    await waitFor(() => expect(api.adminRepeatPromptStart).toHaveBeenCalled())
  })

  it('previews and confirms an ES vs EN experiment, then exports', async () => {
    wrap(<AdminEsEnExperimentPanel />)
    const saved = await screen.findByText(/oleada-1|completed/i)
    fireEvent.click(saved.closest('button'))
    fireEvent.change(screen.getByLabelText(/Prompts en español/i), {
      target: { value: 'Mejores CRM para pymes en España' },
    })
    fireEvent.change(screen.getByLabelText(/Prompts en inglés/i), {
      target: { value: 'Best CRM tools for Spanish SMBs' },
    })
    fireEvent.change(screen.getByLabelText(/Etiqueta/i), { target: { value: 'oleada-test' } })
    fireEvent.click(screen.getByRole('button', { name: 'Revisar y ejecutar' }))
    expect(await screen.findByText('Confirmar experimento')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Confirmar y ejecutar' }))
    await waitFor(() => expect(api.adminEsEnExperimentStart).toHaveBeenCalled())
  })

  it('loads a Google/ChatGPT overlap job and runs post-process actions', async () => {
    wrap(<AdminGoogleChatgptOverlapPanel />)
    fireEvent.click(await screen.findByRole('button', { name: 'Cargar ejemplo' }))
    fireEvent.click(screen.getByRole('button', { name: 'Preview' }))
    await waitFor(() => expect(api.adminGcoPreview).toHaveBeenCalled())
    const saved = screen.getAllByRole('button').find((el) => /gco-1|completed|exp5/i.test(el.textContent || ''))
    if (saved) fireEvent.click(saved)
    await screen.findByRole('button', { name: 'Reintentar SERPs débiles' })
    fireEvent.click(screen.getByRole('button', { name: 'Reintentar SERPs débiles' }))
    fireEvent.click(screen.getByRole('button', { name: 'Post-proceso (marcas + SERP)' }))
    fireEvent.click(screen.getByRole('button', { name: 'Guardar diccionario' }))
    fireEvent.click(screen.getByRole('button', { name: 'Extraer marcas ChatGPT' }))
    fireEvent.click(screen.getByRole('button', { name: 'Mentions top 10 SERP' }))
    fireEvent.click(screen.getByRole('button', { name: 'Recalcular métricas' }))
    fireEvent.click(screen.getByRole('button', { name: 'Estabilidad entre oleadas' }))
    fireEvent.click(screen.getByRole('button', { name: 'Export ZIP (5 CSV)' }))
    fireEvent.click(screen.getByRole('button', { name: 'Iniciar oleada' }))
    await waitFor(() => expect(api.adminGcoStart).toHaveBeenCalled())
    fireEvent.click(screen.getByRole('button', { name: 'Descartar job' }))
    await waitFor(() => expect(api.adminGcoDiscard).toHaveBeenCalled())
  })

  it('expands content-plan ideas per channel', async () => {
    wrap(
      <AdminContentPlanPanel
        t={(k) => k}
        planResult={{
          plan: {
            ideas: [
              {
                idea_id: 'rd-1',
                channel: 'reddit',
                title: 'Hilo SEO',
                subtitle: 'Respondé',
                evidence: [{ source: 'dataforseo_serp', result_url: 'https://reddit.com/r/seo', result_title: 'GEO' }],
              },
              { idea_id: 'yt-1', channel: 'youtube', title: 'Video GEO', subtitle: 'Tutorial' },
              { idea_id: 'sm-1', channel: 'social_media', title: 'Post', subtitle: 'RRSS' },
              { idea_id: 'gmb-1', channel: 'gmb', title: 'GBP', subtitle: 'Local' },
              { idea_id: 'blog-1', channel: 'owned_blog', title: 'Blog', subtitle: 'Guía' },
            ],
          },
        }}
        onRun={vi.fn()}
      />,
    )
    fireEvent.click(screen.getByRole('button', { name: /Hilo SEO/ }))
    fireEvent.click(screen.getByRole('button', { name: /Video GEO/ }))
    fireEvent.click(screen.getByRole('button', { name: /adminTesting.contentPlanRun/ }))
  })
})
