// @vitest-environment jsdom
import React from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'

const api = vi.hoisted(() => ({
  adminAdLibraryAd: vi.fn(),
  adminAdLibraryAdvertiser: vi.fn(),
  adminAdLibraryAssetUrl: vi.fn((id) => `/asset/${id}`),
}))

vi.mock('../../api.js', () => api)

import { AdDetailModal, AdvertiserDetailModal } from './AdLibraryDetails.jsx'

afterEach(cleanup)

beforeEach(() => {
  vi.clearAllMocks()
  api.adminAdLibraryAd.mockResolvedValue({
    title: 'Summer campaign',
    body: 'Save today',
    category: 'Retail',
    image_asset_id: 'img-1',
    advertiser: { id: 'adv-1', name: 'Acme', domain: 'acme.test' },
    dest_url_raw_sample: 'https://acme.test/deal?ref=ad',
    dest_url_normalized: 'https://acme.test/deal',
    first_seen_at: '2026-01-01T00:00:00Z',
    last_seen_at: '2026-01-02T00:00:00Z',
    impressions_total: 2,
    countries: ['UY'],
    prompts: [{ prompt_id: 'p1', prompt_text: 'best deals', countries: ['UY'], impressions: 1 }],
    impressions: [{
      id: 'imp-1',
      captured_at: '2026-01-02T00:00:00Z',
      country: 'UY',
      rendered: true,
      ads_response_index: 0,
      prompt_text: 'best deals',
      prompt_id: 'p1',
      prompt_category: 'Shopping',
      visibility: 'public',
      raw_json: { ok: true },
    }],
  })
  api.adminAdLibraryAdvertiser.mockResolvedValue({
    name: 'Acme',
    domain: 'acme.test',
    countries: ['UY'],
    ads_count: 1,
    first_seen_at: '2026-01-01T00:00:00Z',
    last_seen_at: '2026-01-02T00:00:00Z',
    timeline: [{ category: 'Retail', country: 'UY', impressions: 2 }],
    ads: [{ id: 'ad-1', title: 'Summer campaign', impressions_total: 2, countries: ['UY'] }],
  })
})

describe('ad library detail modals', () => {
  it('loads full ad evidence and links to the advertiser', async () => {
    const onAdvertiser = vi.fn()
    const onClose = vi.fn()
    render(<AdDetailModal adId="ad-1" onAdvertiser={onAdvertiser} onClose={onClose} />)

    expect(screen.getByText('Cargando…')).toBeTruthy()
    expect(await screen.findByRole('dialog', { name: 'Summer campaign' })).toBeTruthy()
    expect(screen.getAllByText('best deals').length).toBeGreaterThan(0)
    expect(screen.getByText(/rendered · posición 0/)).toBeTruthy()
    expect((await screen.findByRole('dialog', { name: 'Summer campaign' })).querySelector('img')?.getAttribute('src')).toBe('/asset/img-1')
    fireEvent.click(screen.getByRole('button', { name: /Acme · acme\.test/ }))
    expect(onAdvertiser).toHaveBeenCalledWith('adv-1')
    fireEvent.click(screen.getByRole('button', { name: 'Cerrar' }))
    expect(onClose).toHaveBeenCalledOnce()
  })

  it('loads advertiser cards and opens a selected ad', async () => {
    const onAd = vi.fn()
    render(<AdvertiserDetailModal advertiserId="adv-1" onAd={onAd} onClose={() => {}} />)

    expect(await screen.findByRole('dialog', { name: 'Acme' })).toBeTruthy()
    expect(screen.getByText('Retail · UY: 2')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /Summer campaign/ }))
    expect(onAd).toHaveBeenCalledWith('ad-1')
  })

  it('renders request failures without dismissing the modal', async () => {
    api.adminAdLibraryAd.mockRejectedValueOnce(new Error('ad missing'))
    render(<AdDetailModal adId="missing" onAdvertiser={() => {}} onClose={() => {}} />)
    expect(await screen.findByText('ad missing')).toBeTruthy()
    expect(screen.getByRole('dialog', { name: 'Ficha del anuncio' })).toBeTruthy()
  })
})
