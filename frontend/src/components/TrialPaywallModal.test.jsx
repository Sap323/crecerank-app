// @vitest-environment jsdom
import React from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'

const state = vi.hoisted(() => ({
  native: false,
  apple: false,
  appleStore: { offers: {}, error: '', loading: false, reload: vi.fn() },
  openLegalUrl: vi.fn(),
  runApplePlanPurchase: vi.fn(),
  posthog: { capture: vi.fn() },
  getBillingSubscription: vi.fn(),
  attachMockPaymentMethod: vi.fn(),
  subscribeBilling: vi.fn(),
  createBillingPolarCheckoutSession: vi.fn(),
  reportPolarCheckoutClosed: vi.fn(),
  syncBillingPolarSubscription: vi.fn(),
  captureBillingPageViewed: vi.fn(),
  captureBillingPurchaseClicked: vi.fn(),
}))

vi.mock('../api', () => ({
  getBillingSubscription: state.getBillingSubscription,
  attachMockPaymentMethod: state.attachMockPaymentMethod,
  subscribeBilling: state.subscribeBilling,
  createBillingPolarCheckoutSession: state.createBillingPolarCheckoutSession,
  reportPolarCheckoutClosed: state.reportPolarCheckoutClosed,
  syncBillingPolarSubscription: state.syncBillingPolarSubscription,
}))
vi.mock('posthog-js/react', () => ({ usePostHog: () => state.posthog }))
vi.mock('../utils/nativeApp.js', () => ({
  isNativeApp: () => state.native || state.apple,
  isIosApp: () => state.apple,
  isAppleIapApp: () => state.apple,
  openLegalUrl: state.openLegalUrl,
}))
vi.mock('../utils/appleIap.js', () => ({
  activateAppleSignedTransactions: vi.fn(),
  manageAppleSubscription: vi.fn(),
  restoreApplePurchases: vi.fn(),
  runApplePlanPurchase: state.runApplePlanPurchase,
  syncCurrentAppleEntitlements: () => Promise.resolve({ applied: false }),
  useAppleStoreProducts: () => state.appleStore,
}))
vi.mock('../theme', () => ({ getTheme: () => 'light' }))
vi.mock('../i18n/I18nContext.jsx', () => ({
  useI18n: () => ({
    localeTag: 'en-US',
    t: (key, values) => values?.date ? `${key}:${values.date}` : key,
  }),
}))
vi.mock('../utils/googleTag.js', () => ({
  trackPurchase: vi.fn(),
}))
vi.mock('../utils/posthogBilling.js', () => ({
  captureBillingCheckoutClosed: vi.fn(),
  captureBillingCheckoutStarted: vi.fn(),
  captureBillingCheckoutSuccess: vi.fn(),
  captureBillingPageViewed: state.captureBillingPageViewed,
  captureBillingPurchaseClicked: state.captureBillingPurchaseClicked,
  flushPosthog: vi.fn(),
}))
vi.mock('./LoadingQuipRotator.jsx', () => ({ default: () => <span>loading-quip</span> }))
vi.mock('./MacosWebBillingCta.jsx', () => ({
  default: ({ onRefresh }) => <button onClick={onRefresh}>native-refresh</button>,
}))
vi.mock('./BillingPlanCards.jsx', () => ({
  default: ({ onSelectPlan, disabled, activeStoredPlan, contractingPlan }) => (
    <button
      disabled={disabled}
      data-active={activeStoredPlan || ''}
      data-contracting={contractingPlan || ''}
      onClick={() => onSelectPlan('profesional', { interval: 'year', currency: 'eur' })}
    >
      select-professional
    </button>
  ),
}))

import TrialPaywallModal from './TrialPaywallModal.jsx'

afterEach(cleanup)

beforeEach(() => {
  vi.clearAllMocks()
  state.native = false
  state.apple = false
  state.appleStore = { offers: {}, error: '', loading: false, reload: vi.fn() }
  state.runApplePlanPurchase.mockResolvedValue({ status: 'cancelled' })
  state.getBillingSubscription.mockResolvedValue({ polar_checkout_enabled: false })
  state.attachMockPaymentMethod.mockResolvedValue({})
  state.subscribeBilling.mockResolvedValue({})
})

describe('TrialPaywallModal', () => {
  it('links a payment method and resolves the blocking paywall', async () => {
    const onResolved = vi.fn()
    render(<TrialPaywallModal user={{ id: 1, has_payment_method: false }} onResolved={onResolved} />)

    expect(screen.getByText('loading-quip')).toBeTruthy()
    const button = await screen.findByRole('button', { name: 'trialPaywall.ctaPayment' })
    fireEvent.click(button)
    await waitFor(() => expect(state.attachMockPaymentMethod).toHaveBeenCalledOnce())
    expect(onResolved).toHaveBeenCalledOnce()
    expect(state.captureBillingPageViewed).toHaveBeenCalledWith(
      state.posthog,
      expect.objectContaining({ surface: 'trial_paywall' }),
    )
  })

  it('shows API failures and allows retrying the payment link', async () => {
    state.attachMockPaymentMethod
      .mockRejectedValueOnce(new Error('card rejected'))
      .mockResolvedValueOnce({})
    const onResolved = vi.fn()
    render(<TrialPaywallModal user={{ has_payment_method: false }} onResolved={onResolved} />)

    const button = await screen.findByRole('button', { name: 'trialPaywall.ctaPayment' })
    fireEvent.click(button)
    expect(await screen.findByText('card rejected')).toBeTruthy()
    fireEvent.click(button)
    await waitFor(() => expect(onResolved).toHaveBeenCalledOnce())
  })

  it('subscribes legacy customers and tracks the selected plan', async () => {
    const onResolved = vi.fn()
    render(
      <TrialPaywallModal
        user={{ id: 2, has_payment_method: true, plan_stored: 'inicial' }}
        onResolved={onResolved}
      />,
    )

    const select = await screen.findByRole('button', { name: 'select-professional' })
    expect(select.dataset.active).toBe('inicial')
    fireEvent.click(select)
    await waitFor(() => expect(state.subscribeBilling).toHaveBeenCalledWith('profesional'))
    expect(onResolved).toHaveBeenCalledOnce()
    expect(state.captureBillingPurchaseClicked).toHaveBeenCalledWith(
      state.posthog,
      expect.objectContaining({ plan: 'profesional', polar_checkout_enabled: false }),
    )
  })

  it('surfaces malformed checkout responses and supports sign out', async () => {
    state.getBillingSubscription.mockResolvedValue({ polar_checkout_enabled: true })
    state.createBillingPolarCheckoutSession.mockResolvedValue({ checkout_id: 'co_1' })
    const onLogout = vi.fn()
    render(<TrialPaywallModal user={{ id: 3 }} onLogout={onLogout} />)

    fireEvent.click(await screen.findByRole('button', { name: 'select-professional' }))
    expect(await screen.findByText('Sin URL de checkout')).toBeTruthy()
    expect(state.createBillingPolarCheckoutSession).toHaveBeenCalledWith(
      'profesional',
      window.location.origin,
      { interval: 'year', currency: 'eur' },
    )
    fireEvent.click(screen.getByRole('button', { name: 'trialPaywall.signOut' }))
    expect(onLogout).toHaveBeenCalledOnce()
  })

  it('signs out from the blocking paywall even while polar checkout is available', async () => {
    state.getBillingSubscription.mockResolvedValue({ polar_checkout_enabled: true })
    const onLogout = vi.fn()
    render(<TrialPaywallModal user={{ id: 5, trial_ends_at: '2026-06-23T10:32:00Z' }} onLogout={onLogout} />)

    fireEvent.click(await screen.findByRole('button', { name: 'trialPaywall.signOut' }))
    expect(onLogout).toHaveBeenCalledOnce()
    expect(screen.getByText(/trialPaywall.trialEndedOn/)).toBeTruthy()
  })

  it('sells only through the App Store in the iOS app', async () => {
    state.apple = true
    render(<TrialPaywallModal user={{ id: 'user-uuid', has_payment_method: false }} />)

    const select = await screen.findByRole('button', { name: 'select-professional' })
    expect(screen.getByText('trialPaywall.appleSteps')).toBeTruthy()
    expect(screen.getByText('trialPaywall.appleBody')).toBeTruthy()
    // Nada de tarjeta ni de checkout web: sería un cobro fuera de In-App Purchase.
    expect(screen.queryByRole('button', { name: 'trialPaywall.ctaPayment' })).toBeNull()
    expect(screen.queryByText('trialPaywall.stepLegacy1')).toBeNull()
    expect(screen.queryByText('trialPaywall.stepPolar2')).toBeNull()
    expect(screen.queryByText('trialPaywall.footer')).toBeNull()
    expect(screen.getByText('perfil.billing.apple.autoRenew')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'perfil.billing.apple.restore' })).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: 'perfil.billing.apple.termsOfUse' }))
    fireEvent.click(screen.getByRole('button', { name: 'perfil.billing.apple.privacy' }))
    expect(state.openLegalUrl.mock.calls.map(([url]) => url)).toEqual([
      'https://www.apple.com/legal/internet-services/itunes/dev/stdeula/',
      'https://crecerank.com/politicas-de-privacidad/',
    ])

    fireEvent.click(select)
    await waitFor(() =>
      expect(state.runApplePlanPurchase).toHaveBeenCalledWith('profesional', 'year', 'user-uuid'),
    )
    expect(state.attachMockPaymentMethod).not.toHaveBeenCalled()
    expect(state.subscribeBilling).not.toHaveBeenCalled()
    expect(state.createBillingPolarCheckoutSession).not.toHaveBeenCalled()
  })

  it('offers a retry when the App Store products do not load', async () => {
    state.apple = true
    state.appleStore = { offers: {}, error: 'iap_no_products', loading: false, reload: vi.fn() }
    render(<TrialPaywallModal user={{ id: 'user-uuid' }} />)

    expect(await screen.findByText('perfil.billing.apple.pricesError')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'perfil.billing.apple.retry' }))
    expect(state.appleStore.reload).toHaveBeenCalledOnce()
  })

  it('uses the native billing recovery instead of purchase controls', async () => {
    state.native = true
    const onResolved = vi.fn()
    render(<TrialPaywallModal user={{ id: 4 }} onResolved={onResolved} />)

    const refresh = await screen.findByRole('button', { name: 'native-refresh' })
    expect(screen.queryByRole('button', { name: 'select-professional' })).toBeNull()
    fireEvent.click(refresh)
    expect(onResolved).toHaveBeenCalledOnce()
    expect(state.captureBillingPageViewed).not.toHaveBeenCalled()
  })
})
