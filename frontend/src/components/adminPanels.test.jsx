// @vitest-environment jsdom
import React from 'react'
import { MemoryRouter } from 'react-router-dom'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { applyDefaultApiMocks, mockApiModule } from '../test/mockApi.js'

vi.mock('../api.js', async (importOriginal) => {
  const { mockApiModule } = await import('../test/mockApi.js')
  return mockApiModule(importOriginal)
})
vi.mock('lottie-react', () => ({ default: () => <div data-testid="lottie" /> }))
vi.mock('posthog-js/react', () => ({ usePostHog: () => ({ capture: vi.fn() }) }))

import { I18nProvider } from '../i18n/I18nContext.jsx'
import AdminRepeatPromptPanel from './AdminRepeatPromptPanel.jsx'
import AdminBulkPromptSourcesPanel from './AdminBulkPromptSourcesPanel.jsx'
import AdminEsEnExperimentPanel from './AdminEsEnExperimentPanel.jsx'
import AdminGoogleChatgptOverlapPanel from './AdminGoogleChatgptOverlapPanel.jsx'
import AdminBrandOverlapPanel from './AdminBrandOverlapPanel.jsx'
import AdminDomainRelevanceHistoryPanel from './AdminDomainRelevanceHistoryPanel.jsx'
import AdminContentGap from '../pages/AdminContentGap.jsx'
import Ga4TrafficChart from './Ga4TrafficChart.jsx'
import PlaybookTaskIcon, { geoCheckIconVariant } from './PlaybookTaskIcon.jsx'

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

describe('admin panels and remaining visuals', () => {
  it('renders admin experiment panels and GA4 traffic', async () => {
    expect(geoCheckIconVariant({ id: 'site_speed' }, 'technical')).toBeTruthy()
    wrap(
      <>
        <AdminRepeatPromptPanel />
        <AdminBulkPromptSourcesPanel />
        <AdminEsEnExperimentPanel />
        <AdminGoogleChatgptOverlapPanel />
        <AdminBrandOverlapPanel />
        <AdminDomainRelevanceHistoryPanel
          brands={[{ id: 'brand-1', official_name: 'CreceRank', url: 'https://crecerank.com', is_active: true }]}
        />
        <AdminContentGap />
        <Ga4TrafficChart
          localeTag="es-AR"
          timeseries={[
            { date: '2026-01-01', sessions: 10 },
            { date: '2026-01-02', sessions: 18 },
            { date: '2026-01-03', sessions: 12 },
          ]}
        />
        {['reddit', 'youtube', 'linkedin', 'gmb', 'technical', 'other'].map((variant) => (
          <PlaybookTaskIcon key={variant} variant={variant} />
        ))}
      </>,
    )
    expect(document.body.textContent.length).toBeGreaterThan(10)
    fireEvent.click(screen.getAllByRole('button')[0])
  })
})
