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

import { I18nProvider } from '../i18n/I18nContext.jsx'
import * as api from '../api.js'
import AdminCompetitorIntel, { IntelReport } from './AdminCompetitorIntel.jsx'

afterEach(cleanup)

beforeEach(() => {
  vi.clearAllMocks()
  applyDefaultApiMocks()
  api.adminCompetitorIntelLatest.mockResolvedValue({ run: null })
})

function wrap(ui) {
  return render(
    <I18nProvider>
      <MemoryRouter>{ui}</MemoryRouter>
    </I18nProvider>,
  )
}

const result = {
  competitors: [{ name: 'Rival', domain: 'rival.com', visibility_pct: 40 }],
  shared_backlinks: [
    {
      domain: 'dos.com',
      dr: 99,
      overlap: 2,
      dr_source: 'ahrefs',
      competitors: [{ name: 'Rival' }, { name: 'Otro' }],
      example_url: 'https://dos.com/nota',
      example_title: 'Nota de dos',
    },
    {
      domain: 'forbes.com',
      dr: 40,
      overlap: 3,
      dr_source: 'ahrefs',
      competitors: [{ name: 'Rival' }, { name: 'Otro' }, { name: 'Tercero' }],
      example_url: 'https://www.forbes.com/sites/ejemplo',
      example_title: 'Ejemplo en Forbes',
    },
  ],
  sitemap: {
    sites: [{
      domain: 'rival.com',
      name: 'Rival',
      url_count: 12,
      sitemap_url: 'https://rival.com/sitemap.xml',
      types: { product: 4, blog: 6, comparison: 2 },
    }],
    common_types: [{ type: 'blog', sites: 3, urls: 40 }],
    repeated_keywords: [{ keyword: 'crm para pymes', competitors: ['rival.com', 'otro.com'] }],
    clusters: [{ label: 'crm para pymes', keywords: [{ keyword: 'crm para pymes', competitors: ['rival.com'] }] }],
    long_tail_gaps: [
      {
        label: 'crm para pymes en uruguay',
        keywords: [{ keyword: 'crm para pymes en uruguay', search_volume: 90 }],
      },
    ],
  },
  content_gap_reads: [
    {
      keyword: 'crm para pymes',
      opportunity_status: 'easy',
      combined_volume: 500,
      pages_read: 3,
      why: ['direct_answer'],
      missing: ['original_data', 'thin'],
    },
  ],
  listings: [
    {
      title: 'Los mejores CRM para pymes',
      url: 'https://revista.test/mejores-crm',
      domain: 'revista.test',
      dr: 62,
      links_competitors: true,
      email_subject: 'CreceRank en «Los mejores CRM para pymes»',
      email_body: 'Hola, vi el listado.',
    },
  ],
  warnings: [],
}

describe('competitor intel page', () => {
  it('starts an analysis for the selected brand and category', async () => {
    api.adminCompetitorIntelAnalyze.mockResolvedValue({
      id: 'run-1',
      running: true,
      status: 'running',
      progress: { phase: 'backlinks' },
      result: { competitors: [], warnings: [] },
    })
    wrap(<AdminCompetitorIntel />)
    await waitFor(() => {
      expect(screen.getAllByRole('combobox')[1].value).toBe('UY')
    })
    fireEvent.change(screen.getByPlaceholderText('crm para pymes'), { target: { value: 'crm para pymes' } })
    fireEvent.click(screen.getByRole('button', { name: 'Analizar competencia' }))
    await waitFor(() => {
      expect(api.adminCompetitorIntelAnalyze).toHaveBeenCalledWith({
        brandId: 'brand-1',
        countryIso: 'UY',
        category: 'crm para pymes',
      })
    })
    expect(await screen.findByText('Cruzando backlinks')).toBeTruthy()
  })
})

describe('competitor intel report', () => {
  it('shows shared backlinks, long-tail gaps, Jev gaps and a copyable roundup', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText } })
    const report = {
      ...result,
      shared_backlinks: [
        { ...result.shared_backlinks[0], dr_source: 'dataforseo' },
        result.shared_backlinks[1],
        ...Array.from({ length: 12 }, (_, i) => ({
          domain: `extra${i}.com`,
          dr: 35,
          overlap: 2,
          dr_source: 'dataforseo',
          competitors: [{ name: 'Rival' }],
        })),
      ],
    }
    render(
      <I18nProvider>
        <IntelReport result={report} ci={(k) => k} />
      </I18nProvider>,
    )
    const text = document.body.textContent || ''
    expect(text.indexOf('forbes.com')).toBeGreaterThan(-1)
    expect(text.indexOf('forbes.com')).toBeLessThan(text.indexOf('dos.com'))
    expect(text.includes('DFS')).toBe(false)
    expect(screen.getByText('extra0.com')).toBeTruthy()
    expect(screen.queryByText('extra11.com')).toBeNull()
    expect(screen.getByRole('link', { name: 'Ejemplo en Forbes' }).getAttribute('href')).toBe(
      'https://www.forbes.com/sites/ejemplo',
    )
    expect(screen.getByText('typeSentence')).toBeTruthy()
    expect(screen.getByText(/Rival, otro.com/)).toBeTruthy()
    expect(screen.getByText('crm para pymes en uruguay')).toBeTruthy()
    expect(screen.getByText('Hola, vi el listado.')).toBeTruthy()
    expect(screen.getByText('suggestedEmail')).toBeTruthy()
    expect(screen.getByText('missingData')).toBeTruthy()
    expect(screen.getByText('reasonThin')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'copyEmail' }))
    expect(writeText).toHaveBeenCalledWith(
      'CreceRank en «Los mejores CRM para pymes»\n\nHola, vi el listado.',
    )
    expect(await screen.findByRole('button', { name: 'copied' })).toBeTruthy()
  })
})
