// @vitest-environment jsdom
import React from 'react'
import { MemoryRouter } from 'react-router-dom'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api, applyDefaultApiMocks } from '../test/mockApi.js'
import * as apiJs from '../api.js'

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
  getWebBillingUrl: () => 'https://crecerank.com/pagos',
  openWebBilling: vi.fn(),
}))
vi.mock('../utils/macosApp.js', () => ({
  isMacosApp: () => false,
  isNativeApp: () => false,
  isIosApp: () => false,
  getWebBillingUrl: () => 'https://crecerank.com/pagos',
  openWebBilling: vi.fn(),
}))
vi.mock('@polar-sh/checkout/embed', () => ({
  PolarEmbedCheckout: {
    create: vi.fn(async () => ({
      addEventListener(event, cb) {
        if (event === 'success') queueMicrotask(() => cb({ preventDefault() {} }))
        if (event === 'close') queueMicrotask(() => cb())
      },
    })),
  },
}))

import { I18nProvider } from '../i18n/I18nContext.jsx'
import PostRegistrationOnboarding from './PostRegistrationOnboarding/PostRegistrationOnboarding.jsx'
import AdminQueryFanoutPanel from './AdminQueryFanoutPanel.jsx'
import AdminGeoPlaybookDesignPanel from './AdminGeoPlaybookDesignPanel.jsx'
import { AnalysisProviderMultiSelect } from './AnalysisProviderMultiSelect.jsx'
import { PromptRunDetailModal } from './PromptRunDetailModal.jsx'
import BillingSubscriptionPanel from './BillingSubscriptionPanel.jsx'
import BrandSwitcher from './BrandSwitcher.jsx'
import TrialPaywallModal from './TrialPaywallModal.jsx'
import OnboardingTour from './OnboardingTour.jsx'
import { BrandCreationLlmPicker } from './BrandCreationLlmPicker.jsx'
import WebMcpDevBadge from './WebMcpDevBadge.jsx'
import MacosWebBillingCta from './MacosWebBillingCta.jsx'
import LogoutConfirmModal from './LogoutConfirmModal.jsx'
import { AdminDashboardVisibilityOverride } from './AdminDashboardVisibilityOverride.jsx'
import { LlmResponseMarkdown } from './LlmResponseMarkdown.jsx'
import { CloroEnrichedContent } from './CloroEnrichedContent.jsx'

function wrap(ui) {
  return render(
    <I18nProvider>
      <MemoryRouter>{ui}</MemoryRouter>
    </I18nProvider>,
  )
}

beforeEach(() => {
  applyDefaultApiMocks()
  window.confirm = vi.fn(() => true)
})

afterEach(cleanup)

describe('deep component coverage', () => {
  it('walks post-registration onboarding skip and next', () => {
    const onComplete = vi.fn()
    wrap(<PostRegistrationOnboarding userId="user-1" onComplete={onComplete} />)
    fireEvent.click(screen.getAllByRole('button', { name: 'Saltar' })[0])
    expect(onComplete).toHaveBeenCalled()
    wrap(<PostRegistrationOnboarding userId="user-1" onComplete={onComplete} />)
    for (const next of screen.getAllByRole('button', { name: 'Siguiente' })) {
      fireEvent.click(next)
    }
    const finish = screen.queryAllByRole('button', { name: /Crear mi marca|Listo/ })[0]
    if (finish) fireEvent.click(finish)
  })

  it('loads query fan-out from scans and live Cloro', async () => {
    wrap(<AdminQueryFanoutPanel t={(k) => k} brandId="brand-1" />)
    fireEvent.click(screen.getByText('adminTesting.queryFanoutSearch'))
    await waitFor(() => expect(apiJs.adminQueryFanout).toHaveBeenCalled())
    fireEvent.change(screen.getByDisplayValue('5'), { target: { value: '3' } })
    fireEvent.click(screen.getByText('adminTesting.queryFanoutLive'))
    await waitFor(() => expect(apiJs.adminQueryFanoutFetchPrompt).toHaveBeenCalled())
  })

  it('previews a geo playbook for a selected brand', async () => {
    wrap(
      <AdminGeoPlaybookDesignPanel brands={[{ id: 'brand-1', url: 'https://crecerank.com', official_name: 'CreceRank' }]} />,
    )
    fireEvent.change(screen.getByDisplayValue('— Elegir —'), { target: { value: 'brand-1' } })
    fireEvent.click(screen.getByRole('button', { name: 'Cargar programa' }))
    await waitFor(() => expect(api.adminGeoPlaybookPreview).toHaveBeenCalled())
  })

  it('toggles LLM view filters in the multi-select', async () => {
    wrap(
      <AnalysisProviderMultiSelect
        brandId="brand-1"
        savedProviders={['chatgpt']}
        availableProviders={['chatgpt', 'gemini', 'perplexity']}
        viewOnly
        onViewChange={() => {}}
      />,
    )
    fireEvent.click(screen.getAllByRole('button')[0])
    for (const box of screen.queryAllByRole('checkbox')) fireEvent.click(box)
  })

  it('renders a rich prompt run detail modal', () => {
    wrap(
      <PromptRunDetailModal
        open
        onClose={() => {}}
        provider="chatgpt"
        countryIso="UY"
        promptText="Mejores herramientas GEO"
        variations={['CreceRank']}
        brands={[{ name: 'CreceRank', domain: 'crecerank.com', isOwnBrand: true }]}
        run={{
          response_text: '# Hola\n\n**CreceRank** aparece.\n\n[fuente](https://example.com)\n',
          brand_mentioned: true,
          position: 1,
          run_index: 1,
          sources: [
            { url: 'https://example.com/a', title: 'A' },
            { url: 'https://example.com/b', title: 'B' },
          ],
          cloro_extracts: {
            videos: [{ url: 'https://youtube.com/watch?v=1', title: 'Vid' }],
            aioverview_ads: [{ title: 'Ad', url: 'https://ads.example' }],
            hotels: [{ name: 'Hotel' }],
            places: [{ name: 'Place' }],
            map: [{ lat: 1, lng: 2 }],
            inline_products: [{ title: 'Prod' }],
            shopping_cards: [{ title: 'Shop' }],
          },
        }}
      />,
    )
    fireEvent.click(screen.getAllByRole('button', { name: /cerrar|close/i }).at(-1))
  })

  it('starts polar checkout from billing', async () => {
    api.getBillingSubscription.mockResolvedValue({
      plan: 'prueba',
      plan_stored: 'prueba',
      plan_name: 'Prueba',
      polar_checkout_enabled: true,
      status: 'trialing',
    })
    wrap(<BillingSubscriptionPanel user={{ plan: 'prueba', email: 'a@b.com' }} analyticsSurface="perfil" />)
    const contratar = await screen.findAllByRole('button', { name: /Contratar/ })
    fireEvent.click(contratar[0])
    await waitFor(() => expect(api.createBillingPolarCheckoutSession).toHaveBeenCalled())
  })

  it('covers switcher, paywall, tour, picker, badges and logout modal', () => {
    wrap(
      <>
        <BrandSwitcher />
        <TrialPaywallModal
          onLogout={() => {}}
          user={{ email: 't@t.com', trial_ends_at: '2026-01-10T00:00:00Z' }}
        />
        <OnboardingTour
          storageKey="deep-tour"
          allowMobile
          steps={[{ selectors: 'body', titleKey: 'dashboard.title', bodyKey: 'dashboard.subtitle' }]}
        />
        <BrandCreationLlmPicker
          selected={['chatgpt']}
          onChange={() => {}}
          runsPerLlm={2}
          onRunsPerLlmChange={() => {}}
        />
        <WebMcpDevBadge />
        <MacosWebBillingCta />
        <LogoutConfirmModal open onConfirm={() => {}} onCancel={() => {}} />
        <AdminDashboardVisibilityOverride brandId="brand-1" currentPct={44} />
        <LlmResponseMarkdown
          text={'**CreceRank** y un [link](https://example.com)\n\n- item\n'}
          variations={['CreceRank']}
          brands={[{ name: 'CreceRank', domain: 'crecerank.com', isOwnBrand: true }]}
        />
        <CloroEnrichedContent
          t={(k) => k}
          extracts={{
            videos: [{ url: 'https://youtube.com/watch?v=1', title: 'Vid' }],
            aioverview_ads: [{ title: 'Ad', url: 'https://ads.example' }],
            hotels: [{ name: 'Hotel', url: 'https://hotel.example' }],
            places: [{ name: 'Place' }],
            map: [{ lat: 1, lng: 2, name: 'Map pin' }],
            inline_products: [{ title: 'Prod', url: 'https://p.example' }],
            shopping_cards: [{ title: 'Shop' }],
          }}
        />
      </>,
    )
    for (const btn of screen.getAllByRole('button').slice(0, 25)) {
      try {
        fireEvent.click(btn)
      } catch {
        /* ignore */
      }
    }
  })
})
