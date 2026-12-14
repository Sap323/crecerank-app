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
vi.mock('posthog-js/react', () => ({ usePostHog: () => ({ capture: vi.fn() }) }))

import { I18nProvider } from '../i18n/I18nContext.jsx'
import AdminDomainRelevanceHistoryPanel from './AdminDomainRelevanceHistoryPanel.jsx'

const brands = [{ id: 'brand-1', official_name: 'CreceRank', url: 'https://crecerank.com', is_active: true }]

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
})

afterEach(cleanup)

describe('AdminDomainRelevanceHistoryPanel', () => {
  it('loads last 10 scans and table shows only the selected metric', async () => {
    wrap(<AdminDomainRelevanceHistoryPanel brands={brands} />)
    expect(screen.getByText('Relevancia histórica de dominios')).toBeTruthy()
    expect(screen.getByLabelText('Modelo de IA')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Ver histórico' }))
    await waitFor(() => expect(api.adminDomainRelevanceHistory).toHaveBeenCalled())
    expect(api.adminDomainRelevanceHistory).toHaveBeenCalledWith(
      expect.objectContaining({ brandId: 'brand-1', maxScans: 10, viewProviders: [] }),
    )
    await waitFor(() => expect(screen.getAllByText('reddit.com').length).toBeGreaterThan(0))
    expect(screen.getAllByText('20').length).toBeGreaterThan(0)
    expect(screen.getAllByLabelText('Tendencia al alza').length).toBeGreaterThan(0)
    expect(screen.getAllByLabelText('Tendencia a la baja').length).toBeGreaterThan(0)
    expect(screen.queryByText(/100% · 5 URL · 20 citas/)).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Relevancia %' }))
    expect(screen.getAllByText('100%').length).toBeGreaterThan(0)
    fireEvent.click(screen.getByRole('button', { name: 'URLs' }))
    expect(screen.getAllByText('5').length).toBeGreaterThan(0)
    fireEvent.click(screen.getAllByRole('button', { name: /reddit\.com/ })[0])
    expect(screen.getByRole('img', { name: 'Gráfica de relevancia de dominios a lo largo de los análisis' })).toBeTruthy()
  })
})
