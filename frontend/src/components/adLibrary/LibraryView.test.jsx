// @vitest-environment jsdom
import React from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'

const api = vi.hoisted(() => ({
  adminAdLibraryAds: vi.fn(),
  adminAdLibraryAssetUrl: vi.fn((id) => `/assets/${id}`),
  adminAdLibraryCoverage: vi.fn(),
  adminAdLibraryDuplicates: vi.fn(),
  adminAdLibraryFacets: vi.fn(),
}))

vi.mock('../../api.js', () => api)
vi.mock('../../countriesData.js', () => ({
  countryFlagEmoji: (country) => `[${country}]`,
}))
vi.mock('./AdLibraryDetails.jsx', () => ({
  AdDetailModal: ({ adId, onClose, onAdvertiser }) => (
    <div data-testid="ad-modal">
      ad:{adId}
      <button onClick={() => onAdvertiser('adv-2')}>open-advertiser</button>
      <button onClick={onClose}>close-ad</button>
    </div>
  ),
  AdvertiserDetailModal: ({ advertiserId, onClose, onAd }) => (
    <div data-testid="advertiser-modal">
      advertiser:{advertiserId}
      <button onClick={() => onAd('ad-2')}>open-ad</button>
      <button onClick={onClose}>close-advertiser</button>
    </div>
  ),
}))

import LibraryView from './LibraryView.jsx'

afterEach(cleanup)

beforeEach(() => {
  vi.clearAllMocks()
  api.adminAdLibraryAds.mockResolvedValue({
    total: 1,
    ads: [{
      id: 'ad-1',
      title: 'A useful ad',
      body: 'Ad body',
      image_asset_id: 'image-1',
      dest_url_normalized: 'https://acme.test/offer',
      dest_url_raw_sample: 'https://acme.test/offer',
      first_seen_at: '2026-01-01T00:00:00Z',
      last_seen_at: '2026-02-01T00:00:00Z',
      impressions_total: 4,
      countries: ['UY'],
      advertiser: { id: 'adv-1', name: 'Acme Ads', domain: 'acme.test' },
    }],
  })
  api.adminAdLibraryFacets.mockResolvedValue({
    advertisers: [{ id: 'adv-1', name: 'Acme Ads' }],
    categories: ['Software'],
    countries: ['UY'],
    stats: {
      ads: 12,
      advertisers: 3,
      categories: 2,
      searches: 20,
      searches_with_ads: 5,
      fill_rate_pct: 25,
      prompts_analyzed: 20,
      prompts_with_ads: 5,
      chrome_fill_rate_pct: 25,
      cloro_searches: 0,
      cloro_fill_rate_pct: 0,
    },
  })
  api.adminAdLibraryCoverage.mockResolvedValue({
    countries: [{
      country: 'UY',
      ads: 12,
      advertisers: 3,
      impressions: 40,
      first_seen_at: '2026-01-01T00:00:00Z',
      last_seen_at: '2026-02-01T00:00:00Z',
    }],
  })
  api.adminAdLibraryDuplicates.mockResolvedValue({
    groups: [{
      advertiser: { id: 'adv-1', name: 'Acme Ads' },
      title: 'A useful ad',
      normalized_urls: ['https://acme.test/a', 'https://acme.test/b'],
    }],
  })
})

function renderView(entry = '/library') {
  return render(
    <MemoryRouter initialEntries={[entry]}>
      <LibraryView />
    </MemoryRouter>,
  )
}

describe('LibraryView', () => {
  it('loads cards, facets, coverage and duplicate metadata', async () => {
    renderView()

    expect(screen.getByText('Cargando anuncios…')).toBeTruthy()
    expect(await screen.findByText('A useful ad')).toBeTruthy()
    expect(screen.getAllByText('12').length).toBeGreaterThan(0)
    expect(screen.getByText('Búsquedas con anuncios')).toBeTruthy()
    expect(screen.getByText('5 de 20 búsquedas')).toBeTruthy()
    expect(screen.getByText('Acme Ads · acme.test')).toBeTruthy()
    expect(screen.getByText('https://acme.test/offer')).toBeTruthy()
    expect(screen.getAllByText('[UY] UY').length).toBeGreaterThan(0)
    expect(screen.getByText('https://acme.test/a')).toBeTruthy()
    expect(document.querySelector('img')?.getAttribute('src')).toBe('/assets/image-1')
    expect(document.querySelector('img')?.className).toMatch(/object-cover/)
    expect(document.querySelector('img')?.parentElement?.className).toMatch(/aspect-square/)
    expect(screen.queryByText('Sin imagen')).toBeNull()
  })

  it('hides creatives that have no image', async () => {
    api.adminAdLibraryAds.mockResolvedValue({
      total: 2,
      ads: [
        {
          id: 'ad-1',
          title: 'A useful ad',
          body: 'Ad body',
          image_asset_id: 'image-1',
          dest_url_normalized: 'https://acme.test/offer',
          dest_url_raw_sample: 'https://acme.test/offer',
          first_seen_at: '2026-01-01T00:00:00Z',
          last_seen_at: '2026-02-01T00:00:00Z',
          impressions_total: 4,
          countries: ['UY'],
          advertiser: { id: 'adv-1', name: 'Acme Ads', domain: 'acme.test' },
        },
        {
          id: 'ad-broken',
          title: 'Sin foto',
          body: 'Para',
          image_asset_id: null,
          first_seen_at: '2026-01-01T00:00:00Z',
          last_seen_at: '2026-02-01T00:00:00Z',
          impressions_total: 1,
          countries: ['ES'],
          advertiser: { id: 'adv-9', name: 'Roto', domain: 'roto.pending.invalid' },
        },
      ],
    })
    renderView()
    expect(await screen.findByText('A useful ad')).toBeTruthy()
    expect(screen.queryByText('Sin foto')).toBeNull()
    expect(screen.queryByText('Sin imagen')).toBeNull()
  })

  it('syncs filters to API calls and clears them', async () => {
    renderView('/library?q=old&country=UY')
    await screen.findByText('A useful ad')

    expect(api.adminAdLibraryAds).toHaveBeenCalledWith(expect.objectContaining({
      limit: 200,
      search: 'old',
      country: 'UY',
    }))
    fireEvent.change(screen.getByPlaceholderText('Título, body, anunciante o dominio'), {
      target: { value: 'new query' },
    })
    await waitFor(() => expect(api.adminAdLibraryAds).toHaveBeenLastCalledWith(expect.objectContaining({
      search: 'new query',
      country: 'UY',
    })))

    fireEvent.click(screen.getByRole('button', { name: 'Limpiar filtros' }))
    await waitFor(() => expect(api.adminAdLibraryAds).toHaveBeenLastCalledWith(expect.objectContaining({
      search: '',
      country: '',
    })))
  })

  it('moves between ad and advertiser detail modals', async () => {
    renderView()
    fireEvent.click(await screen.findByRole('button', { name: /A useful ad/ }))
    expect(screen.getByTestId('ad-modal').textContent).toContain('ad:ad-1')

    fireEvent.click(screen.getByRole('button', { name: 'open-advertiser' }))
    expect(screen.queryByTestId('ad-modal')).toBeNull()
    expect(screen.getByTestId('advertiser-modal').textContent).toContain('advertiser:adv-2')

    fireEvent.click(screen.getByRole('button', { name: 'open-ad' }))
    expect(screen.getByTestId('ad-modal').textContent).toContain('ad:ad-2')
  })

  it('shows API errors and the empty state', async () => {
    api.adminAdLibraryAds.mockRejectedValueOnce(new Error('library unavailable'))
    renderView()
    expect(await screen.findByText('library unavailable')).toBeTruthy()
    expect(screen.getByText('No hay anuncios para estos filtros.')).toBeTruthy()
  })
})
