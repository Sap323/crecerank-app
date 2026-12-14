// @vitest-environment jsdom
import React from 'react'
import { MemoryRouter } from 'react-router-dom'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api, applyDefaultApiMocks, mockApiModule, panelFixture, sourcesFixture } from '../test/mockApi.js'

vi.mock('../api.js', async (importOriginal) => {
  const { mockApiModule } = await import('../test/mockApi.js')
  return mockApiModule(importOriginal)
})
vi.mock('lottie-react', () => ({ default: () => <div data-testid="lottie" /> }))
vi.mock('posthog-js/react', () => ({ usePostHog: () => ({ capture: vi.fn() }) }))
vi.mock('../utils/nativeApp.js', () => ({
  isNativeApp: () => false,
  isIosApp: () => false,
  isAppleIapApp: () => false,
}))

import { I18nProvider } from '../i18n/I18nContext.jsx'
import { CloroEnrichedContent } from './CloroEnrichedContent.jsx'
import { LlmResponseMarkdown } from './LlmResponseMarkdown.jsx'
import {
  DashboardTopRelevantSources,
  PromptTopBrandsCard,
  PromptTopSourcesCard,
  PromptVisibilityTrendCard,
} from './PromptInsightCards.jsx'
import BillingSubscriptionPanel from './BillingSubscriptionPanel.jsx'
import { AnalysisProviderMultiSelect } from './AnalysisProviderMultiSelect.jsx'
import AdminBrandOverlapPanel from './AdminBrandOverlapPanel.jsx'
import AdminRepeatPromptPanel from './AdminRepeatPromptPanel.jsx'
import GeoRecommendationsPanel from './GeoRecommendationsPanel.jsx'

function wrap(ui) {
  return render(
    <I18nProvider>
      <MemoryRouter>{ui}</MemoryRouter>
    </I18nProvider>,
  )
}

beforeEach(() => {
  applyDefaultApiMocks()
})

afterEach(cleanup)

describe('remaining UI coverage', () => {
  it('renders enriched Cloro extracts and markdown blocks', () => {
    const t = (k) => k
    wrap(
      <>
        <CloroEnrichedContent
          t={t}
          extracts={{
            map: [{ lat: -34.9, lng: -56.1, label: 'Montevideo' }],
            inline_products: [{ title: 'Plan Pro', url: 'https://crecerank.com', price: '$79' }],
            videos: [{ url: 'https://youtube.com/watch?v=abc', title: 'Video GEO' }],
            aioverview_ads: [{ title: 'Ad', url: 'https://ads.example' }],
            hotels: [{ name: 'Hotel', url: 'https://hotel.example' }],
            places: [{ name: 'Place', url: 'https://place.example' }],
          }}
        />
        <LlmResponseMarkdown
          text={'# Titulo\n\n**CreceRank** es GEO.\n\n- item uno\n- item dos\n\n> cita\n\n[fuente](https://example.com/geo)\n\n| Marca | Pos |\n| --- | --- |\n| CreceRank | 1 |\n| Rival | 2 |\n\n---\n\n```js\nconst x = 1\n```\n'}
          variations={['CreceRank']}
          brands={['CreceRank', 'Rival']}
        />
      </>,
    )
    expect(screen.getByText('Plan Pro')).toBeTruthy()
    expect(screen.getByText('Titulo')).toBeTruthy()
  })

  it('renders insight cards, billing and provider picker', async () => {
    wrap(
      <>
        <PromptVisibilityTrendCard
          points={panelFixture.visibility_history}
          currentScanId="scan-1"
          avgPct={30}
          brandDisplayName="CreceRank"
          brandDomain="crecerank.com"
        />
        <DashboardTopRelevantSources sources={sourcesFixture.sources} scanId="scan-1" compact previewRowCount={5} />
        <PromptTopSourcesCard sources={sourcesFixture.sources} />
        <PromptTopBrandsCard
          competitors={panelFixture.competitors}
          subtitle="Competidores"
        />
        <BillingSubscriptionPanel user={{ plan: 'profesional', plan_stored: 'profesional', email: 'a@b.com' }} />
        <AnalysisProviderMultiSelect
          brandId="brand-1"
          savedProviders={['chatgpt']}
          availableProviders={['chatgpt', 'gemini', 'perplexity']}
        />
        <GeoRecommendationsPanel />
        <AdminBrandOverlapPanel />
        <AdminRepeatPromptPanel />
      </>,
    )
    expect(await screen.findAllByText(/Otras marcas|Fuentes por relevancia|CreceRank/i)).toBeTruthy()
    const picker = screen.queryAllByRole('button', { name: /LLM|modelo|chatgpt|filtr/i })[0]
    if (picker) fireEvent.click(picker)
  })

  it('contracts a plan from the billing panel', async () => {
    const reload = vi.fn()
    Object.defineProperty(window, 'location', {
      configurable: true,
      value: { ...window.location, reload, origin: 'https://app.test' },
    })
    wrap(<BillingSubscriptionPanel user={{ plan: 'prueba', plan_stored: 'prueba', email: 'a@b.com', has_payment_method: false }} />)
    const contratar = await screen.findAllByRole('button', { name: /Contratar/ })
    fireEvent.click(contratar[0])
    await waitFor(() => expect(api.subscribeBilling).toHaveBeenCalled())
  })
})
