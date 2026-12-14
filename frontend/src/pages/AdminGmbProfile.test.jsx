// @vitest-environment jsdom
import React from 'react'
import { MemoryRouter } from 'react-router-dom'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { applyDefaultApiMocks } from '../test/mockApi.js'

vi.mock('../api.js', async (importOriginal) => {
  const { mockApiModule } = await import('../test/mockApi.js')
  return mockApiModule(importOriginal)
})

vi.mock('lottie-react', () => ({ default: () => <div data-testid="lottie" /> }))

import { I18nProvider } from '../i18n/I18nContext.jsx'
import * as api from '../api.js'
import AdminGmbProfile from './AdminGmbProfile.jsx'

function wrap(ui) {
  return render(
    <I18nProvider>
      <MemoryRouter>{ui}</MemoryRouter>
    </I18nProvider>,
  )
}

afterEach(cleanup)

beforeEach(() => {
  vi.clearAllMocks()
  applyDefaultApiMocks()
})

const profileFixture = {
    found: true,
    brand_id: 'brand-1',
  keyword: 'CreceRank',
  profile: {
    title: 'CreceRank',
    category: 'Software company',
    address: 'Montevideo',
    phone: '+598 99 000 000',
    url: 'https://crecerank.com',
    domain: 'crecerank.com',
    maps_url: 'https://www.google.com/maps?cid=1',
    review_url: 'https://search.google.com/local/writereview?placeid=ChIJ123',
    place_id: 'ChIJ123',
    is_claimed: true,
    current_status: 'opened',
    rating: 4.7,
    votes_count: 49,
    total_photos: 12,
    description: 'GEO para marcas.',
    completeness: {
      score: 89,
      done: 8,
      total: 9,
      checks: [
        { id: 'claimed', ok: true },
        { id: 'phone', ok: true },
        { id: 'website', ok: true },
        { id: 'address', ok: true },
        { id: 'hours', ok: true },
        { id: 'category', ok: true },
        { id: 'description', ok: true },
        { id: 'photos', ok: true },
        { id: 'logo', ok: false },
      ],
    },
    rating_distribution: { 1: 1, 2: 0, 3: 2, 4: 6, 5: 40 },
    recommendations: [{ id: 'missing_logo', severity: 'low', params: {} }],
    place_topics: [{ topic: 'SEO', count: 4 }],
    people_also_search: [{ title: 'Otra marca', rating: 5, votes_count: 2 }],
    sentiment: {
      positive: 'La gente destaca que tu marca es clara y fácil de usar.',
      negative: 'Critican que el soporte tarda demasiado.',
      review_sample: 2,
      source: 'heuristic',
    },
  },
}

describe('AdminGmbProfile', () => {
  function mockAnalyzeResult(result) {
    api.adminGoogleMapsAnalyze.mockImplementation(async (args = {}) => {
      api.adminGoogleMapsLatest.mockResolvedValue({ brand_id: args.brandId || 'brand-1', result })
      return result
    })
  }

  it('analyzes the selected brand and shows Maps metrics', async () => {
    mockAnalyzeResult(profileFixture)
    wrap(<AdminGmbProfile />)
    expect(await screen.findByRole('button', { name: /analizar perfil/i })).toBeTruthy()
    await waitFor(() => expect(api.adminGoogleMapsLatest).toHaveBeenCalled())
    fireEvent.click(screen.getByRole('button', { name: /analizar perfil/i }))
    await waitFor(() => expect(api.adminGoogleMapsAnalyze).toHaveBeenCalled())
    expect(api.adminGoogleMapsAnalyze.mock.calls[0][0].brandId).toBe('brand-1')
    expect(await screen.findByRole('heading', { name: 'CreceRank' })).toBeTruthy()
    expect(screen.getByText('49')).toBeTruthy()
    expect(screen.getByText('12')).toBeTruthy()
    expect(screen.getByText('89%')).toBeTruthy()
    expect(screen.getAllByText(/Reclamado/i).length).toBeGreaterThan(0)
    expect(screen.getByText(/Falta tu logo/i)).toBeTruthy()
    expect(screen.getByRole('button', { name: /copiar link para pedir comentarios/i })).toBeTruthy()
    expect(screen.getByRole('button', { name: /este no es mi negocio/i })).toBeTruthy()
    expect(screen.queryByText(/Abrir en Maps/i)).toBeNull()
    expect(screen.queryByText(/GEO para marcas/i)).toBeNull()
    expect(screen.getByRole('heading', { name: 'Sentimiento de marca' })).toBeTruthy()
    expect(screen.getByText(/clara y fácil de usar/i)).toBeTruthy()
    expect(screen.getByText(/soporte tarda demasiado/i)).toBeTruthy()
    expect(screen.queryByText(/Temas en reseñas/i)).toBeNull()
  })

  it('sends an optional keyword override', async () => {
    mockAnalyzeResult(profileFixture)
    wrap(<AdminGmbProfile />)
    await screen.findByRole('button', { name: /analizar perfil/i })
    await waitFor(() => expect(api.adminGoogleMapsLatest).toHaveBeenCalled())
    fireEvent.change(screen.getByPlaceholderText(/place_id/i), { target: { value: 'place_id:ChIJ123' } })
    fireEvent.click(screen.getByRole('button', { name: /analizar perfil/i }))
    await waitFor(() => expect(api.adminGoogleMapsAnalyze).toHaveBeenCalled())
    expect(api.adminGoogleMapsAnalyze.mock.calls[0][0].keyword).toBe('place_id:ChIJ123')
  })

  it('shows a not-found state when Maps has no listing', async () => {
    const missing = {
      found: false,
      keyword: 'CreceRank',
      queries_tried: ['places:CreceRank@UY', 'dfs:CreceRank@2858'],
      recommendations: [{ id: 'no_listing', severity: 'high', params: {} }],
      profile: null,
    }
    mockAnalyzeResult(missing)
    wrap(<AdminGmbProfile />)
    await waitFor(() => expect(api.adminGoogleMapsLatest).toHaveBeenCalled())
    fireEvent.click(await screen.findByRole('button', { name: /analizar perfil/i }))
    expect(await screen.findByText(/No encontramos una ficha/i)).toBeTruthy()
    expect(screen.getByText(/Crea tu perfil de empresa/i)).toBeTruthy()
  })

  it('restores a saved analysis without clicking analyze', async () => {
    api.adminGoogleMapsLatest.mockResolvedValue({ brand_id: 'brand-1', result: profileFixture })
    wrap(<AdminGmbProfile />)
    expect(await screen.findByRole('heading', { name: 'CreceRank' })).toBeTruthy()
    expect(api.adminGoogleMapsAnalyze).not.toHaveBeenCalled()
    expect(screen.getByText('49')).toBeTruthy()
  })

  it('copies the review link and shows a confirmation', async () => {
    const writeText = vi.fn().mockResolvedValue()
    Object.assign(navigator, { clipboard: { writeText } })
    api.adminGoogleMapsLatest.mockResolvedValue({ brand_id: 'brand-1', result: profileFixture })
    wrap(<AdminGmbProfile />)
    fireEvent.click(await screen.findByRole('button', { name: /copiar link para pedir comentarios/i }))
    await waitFor(() => expect(writeText).toHaveBeenCalledWith(profileFixture.profile.review_url))
    expect(screen.getByText(/link copiado/i)).toBeTruthy()
  })

  it('rejects the current listing as the wrong business', async () => {
    api.adminGoogleMapsLatest.mockResolvedValue({ brand_id: 'brand-1', result: profileFixture })
    api.adminGoogleMapsReject.mockResolvedValue({
      found: false,
      keyword: 'CreceRank',
      recommendations: [{ id: 'no_listing', severity: 'high', params: {} }],
      profile: null,
    })
    wrap(<AdminGmbProfile />)
    fireEvent.click(await screen.findByRole('button', { name: /este no es mi negocio/i }))
    await waitFor(() => expect(api.adminGoogleMapsReject).toHaveBeenCalled())
    expect(api.adminGoogleMapsReject.mock.calls[0][0].placeId).toBe('ChIJ123')
    expect(await screen.findByText(/No encontramos una ficha/i)).toBeTruthy()
  })
})
