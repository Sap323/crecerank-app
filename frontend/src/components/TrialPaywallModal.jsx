import { useState, useEffect } from 'react'
import { usePostHog } from 'posthog-js/react'
import {
  attachMockPaymentMethod,
  subscribeBilling,
  createBillingPolarCheckoutSession,
  reportPolarCheckoutClosed,
  syncBillingPolarSubscription,
  getBillingSubscription,
} from '../api'
import { getTheme } from '../theme'
import { useI18n } from '../i18n/I18nContext.jsx'
import AppleSubscriptionTerms, { AppleLegalLinks } from './AppleSubscriptionTerms.jsx'
import BillingPlanCards from './BillingPlanCards.jsx'
import LoadingQuipRotator from './LoadingQuipRotator.jsx'
import MacosWebBillingCta from './MacosWebBillingCta.jsx'
import { isAppleIapApp, isIosApp, isNativeApp } from '../utils/nativeApp.js'
import {
  activateAppleSignedTransactions,
  manageAppleSubscription,
  restoreApplePurchases,
  runApplePlanPurchase,
  syncCurrentAppleEntitlements,
  useAppleStoreProducts,
} from '../utils/appleIap.js'
import {
  captureBillingCheckoutClosed,
  captureBillingCheckoutStarted,
  captureBillingCheckoutSuccess,
  captureBillingPageViewed,
  captureBillingPurchaseClicked,
  flushPosthog,
} from '../utils/posthogBilling.js'
import { trackPurchase } from '../utils/googleTag.js'

/**
 * Pantalla bloqueante: prueba vencida sin plan de pago. Sin cerrar ni omitir.
 */
export default function TrialPaywallModal({ user, onResolved, onLogout }) {
  const { t, localeTag } = useI18n()
  const posthog = usePostHog()
  const nativeApp = isNativeApp()
  const iosApp = isIosApp()
  const appleIap = isAppleIapApp()
  const showWebBillingCta = nativeApp && !iosApp
  const appleStore = useAppleStoreProducts(appleIap)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [contractingPlan, setContractingPlan] = useState(null)
  const [sub, setSub] = useState(null)
  const [billLoading, setBillLoading] = useState(true)

  const polarEnabled = Boolean(sub?.polar_checkout_enabled)

  useEffect(() => {
    if (iosApp && !appleIap) {
      setBillLoading(false)
      return undefined
    }
    let cancelled = false
    getBillingSubscription()
      .then((s) => {
        if (!cancelled) setSub(s)
      })
      .catch(() => {
        if (!cancelled) setSub(null)
      })
      .finally(() => {
        if (!cancelled) setBillLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [iosApp, appleIap])

  useEffect(() => {
    if (!appleIap) return undefined
    let cancel = false
    syncCurrentAppleEntitlements()
      .then((out) => {
        if (!cancel && out?.applied) window.location.reload()
      })
      .catch(() => {})
    return () => {
      cancel = true
    }
  }, [appleIap])

  useEffect(() => {
    if (nativeApp) return
    captureBillingPageViewed(posthog, {
      surface: 'trial_paywall',
      user,
      current_plan: user?.plan_stored || user?.plan,
    })
  }, [posthog, user?.id, nativeApp])

  const trialEndLabel = user?.trial_ends_at
    ? new Date(user.trial_ends_at).toLocaleString(localeTag, { dateStyle: 'medium', timeStyle: 'short' })
    : null

  const linkPayment = async () => {
    setBusy(true)
    setErr('')
    try {
      await attachMockPaymentMethod()
      await onResolved?.()
    } catch (e) {
      setErr(e?.message || t('trialPaywall.errorGeneric'))
    } finally {
      setBusy(false)
    }
  }

  const subscribe = async (plan, checkoutOpts = {}) => {
    const interval = checkoutOpts.interval === 'year' ? 'year' : 'month'
    const currency = checkoutOpts.currency === 'eur' ? 'eur' : 'usd'
    setBusy(true)
    setContractingPlan(plan)
    setErr('')
    try {
      await subscribeBilling(plan)
      trackPurchase({
        plan,
        interval,
        currency,
        email: user?.email,
      })
      await onResolved?.()
    } catch (e) {
      setErr(e?.message || t('trialPaywall.errorGeneric'))
    } finally {
      setBusy(false)
      setContractingPlan(null)
    }
  }

  const openPolarCheckout = async (plan, checkoutOpts = {}) => {
    const interval = checkoutOpts.interval === 'year' ? 'year' : 'month'
    const currency = checkoutOpts.currency === 'eur' ? 'eur' : 'usd'
    setContractingPlan(plan)
    setErr('')
    try {
      const origin = typeof window !== 'undefined' ? window.location.origin : ''
      const { checkout_url: checkoutUrl, checkout_id: checkoutId } =
        await createBillingPolarCheckoutSession(plan, origin, { interval, currency })
      if (!checkoutUrl) throw new Error('Sin URL de checkout')
      const { PolarEmbedCheckout } = await import('@polar-sh/checkout/embed')
      const theme = getTheme() === 'dark' ? 'dark' : 'light'
      let paid = false
      let successCaptured = false
      const markPaidSuccess = async (source) => {
        if (successCaptured) return
        successCaptured = true
        paid = true
        captureBillingCheckoutSuccess(posthog, {
          surface: 'trial_paywall',
          plan,
          user,
          checkout_id: checkoutId,
          source,
        })
        trackPurchase({
          plan,
          interval,
          currency,
          transactionId: checkoutId,
          email: user?.email,
        })
        await flushPosthog(posthog)
      }
      captureBillingCheckoutStarted(posthog, {
        surface: 'trial_paywall',
        plan,
        user,
        checkout_id: checkoutId,
      })
      const checkout = await PolarEmbedCheckout.create(checkoutUrl, { theme })
      checkout.addEventListener('confirmed', () => {
        void markPaidSuccess('polar_confirmed')
      })
      checkout.addEventListener('success', async (event) => {
        try {
          event?.preventDefault?.()
        } catch {
          /* ignore */
        }
        await markPaidSuccess('polar_success')
        const waitsMs = [700, 1500, 2500, 4000]
        for (const w of waitsMs) {
          await new Promise((r) => setTimeout(r, w))
          try {
            const out = await syncBillingPolarSubscription()
            if (out?.applied) break
          } catch {
            /* seguir */
          }
        }
        window.location.reload()
      })
      checkout.addEventListener('close', () => {
        if (paid) {
          void markPaidSuccess('polar_close_paid')
        }
        captureBillingCheckoutClosed(posthog, {
          surface: 'trial_paywall',
          plan,
          user,
          paid,
          checkout_id: checkoutId,
        })
        void flushPosthog(posthog)
        if (!paid && checkoutId) {
          void reportPolarCheckoutClosed(checkoutId).catch(() => {})
        }
        setContractingPlan(null)
      })
    } catch (e) {
      setErr(e?.message || t('trialPaywall.errorGeneric'))
      setContractingPlan(null)
    }
  }

  const handleSelectPlan = (plan, checkoutOpts = {}) => {
    captureBillingPurchaseClicked(posthog, {
      surface: 'trial_paywall',
      plan,
      user,
      polar_checkout_enabled: polarEnabled,
      current_plan: user?.plan_stored || user?.plan,
    })
    if (appleIap) {
      const interval = checkoutOpts.interval === 'year' ? 'year' : 'month'
      setBusy(true)
      setContractingPlan(plan)
      setErr('')
      void runApplePlanPurchase(plan, interval, user?.id)
        .then((result) => {
          if (result.status === 'purchased') {
            window.location.reload()
            return
          }
          if (result.status === 'pending') setErr(t('perfil.billing.apple.pending'))
          else if (result.status === 'unavailable') setErr(t('perfil.billing.apple.unavailable'))
          else if (result.status !== 'cancelled') setErr(t('perfil.billing.apple.failed'))
          setBusy(false)
          setContractingPlan(null)
        })
        .catch((e) => {
          setErr(e?.message || t('perfil.billing.apple.failed'))
          setBusy(false)
          setContractingPlan(null)
        })
      return
    }
    if (polarEnabled) {
      void openPolarCheckout(plan, checkoutOpts)
      return
    }
    void subscribe(plan, checkoutOpts)
  }

  const showPlanCards = appleIap || (!nativeApp && (polarEnabled || user?.has_payment_method))
  const wideCard = showPlanCards

  return (
    <div
      className="fixed inset-0 z-[200] flex items-start justify-center overflow-y-auto bg-zinc-950/80 px-4 pb-10 pt-[max(1.25rem,env(safe-area-inset-top))] backdrop-blur-sm sm:px-6 sm:pb-12 sm:pt-10"
      role="alertdialog"
      aria-modal="true"
      aria-labelledby="trial-paywall-title"
      aria-describedby="trial-paywall-desc"
    >
      <div
        className={`flex max-h-[min(calc(100dvh-env(safe-area-inset-top)-2.5rem),900px)] w-full flex-col rounded-2xl border border-white/10 bg-white shadow-2xl dark:bg-zinc-900 dark:text-zinc-100 ${
          wideCard ? 'max-w-4xl' : 'max-w-lg'
        }`}
      >
        <div className="shrink-0 border-b border-black/5 px-5 pb-4 pt-5 dark:border-white/10 sm:px-6 sm:pb-5 sm:pt-6">
          <h2 id="trial-paywall-title" className="text-xl font-bold tracking-tight text-zinc-900 dark:text-white">
            {t('trialPaywall.title')}
          </h2>
          <p id="trial-paywall-desc" className="mt-3 text-sm leading-relaxed text-zinc-600 dark:text-zinc-300">
            {t(appleIap ? 'trialPaywall.appleBody' : 'trialPaywall.body')}
          </p>
          {trialEndLabel ? (
            <p className="mt-2 text-xs text-zinc-500 dark:text-zinc-400">
              {t('trialPaywall.trialEndedOn', { date: trialEndLabel })}
            </p>
          ) : null}
          {billLoading ? (
            <p className="mt-4 text-sm text-zinc-500 dark:text-zinc-400">{t('trialPaywall.loadingPlans')}</p>
          ) : appleIap ? (
            // En iOS solo existe la compra de App Store: sin pasos de tarjeta ni de checkout web.
            <p className="mt-4 text-sm font-medium text-zinc-800 dark:text-zinc-200">{t('trialPaywall.appleSteps')}</p>
          ) : nativeApp ? (
            <p className="mt-4 text-sm font-medium text-zinc-800 dark:text-zinc-200">{t('nativeApp.billing.paywallSteps')}</p>
          ) : (
            <>
              <p className="mt-4 text-sm font-medium text-zinc-800 dark:text-zinc-200">{t('trialPaywall.steps')}</p>
              <ol className="mt-2 list-decimal space-y-1 pl-5 text-sm text-zinc-600 dark:text-zinc-300">
                {polarEnabled ? (
                  <>
                    <li>{t('trialPaywall.stepPolar1')}</li>
                    <li>{t('trialPaywall.stepPolar2')}</li>
                  </>
                ) : (
                  <>
                    <li>{t('trialPaywall.stepLegacy1')}</li>
                    <li>{t('trialPaywall.stepLegacy2')}</li>
                  </>
                )}
              </ol>
            </>
          )}
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4 sm:px-6 sm:py-5">
          {err ? (
            <p className="mb-4 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800 dark:bg-red-950/50 dark:text-red-200">
              {err}
            </p>
          ) : null}
          {appleIap && appleStore.error ? (
            <div className="mb-4 flex flex-wrap items-center gap-3" role="alert">
              <p className="text-sm text-red-700 dark:text-red-300">{t('perfil.billing.apple.pricesError')}</p>
              <button
                type="button"
                onClick={appleStore.reload}
                className="rounded-xl border border-zinc-200 bg-white px-4 py-2 text-sm font-semibold text-zinc-800 dark:border-white/15 dark:bg-zinc-900 dark:text-zinc-100"
              >
                {t('perfil.billing.apple.retry')}
              </button>
            </div>
          ) : null}

          {billLoading ? (
            <LoadingQuipRotator className="text-sm text-zinc-500 dark:text-zinc-400" intervalMs={3000} />
          ) : showWebBillingCta ? (
            <MacosWebBillingCta variant="paywall" onRefresh={() => onResolved?.()} />
          ) : iosApp && !appleIap ? null : (
            <div className="flex flex-col gap-3">
              {!appleIap && !polarEnabled && !user?.has_payment_method ? (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void linkPayment()}
                  className="w-full rounded-xl bg-zinc-900 px-4 py-3 text-sm font-semibold text-white transition hover:bg-zinc-800 disabled:opacity-50 dark:bg-crece-mint dark:text-zinc-950 dark:hover:bg-crece-mint-hover"
                >
                  {busy ? t('trialPaywall.linking') : t('trialPaywall.ctaPayment')}
                </button>
              ) : null}

              {showPlanCards ? (
                <>
                  {!appleIap && !polarEnabled && user?.has_payment_method ? (
                    <p className="text-center text-xs text-emerald-700 dark:text-emerald-400">{t('trialPaywall.paymentLinked')}</p>
                  ) : null}
                  <div className={!appleIap && !polarEnabled && user?.has_payment_method ? 'mt-2' : ''}>
                    <BillingPlanCards
                      appleMode={appleIap}
                      appleOffers={appleIap ? appleStore.offers : null}
                      activeStoredPlan={
                        ['inicial', 'profesional', 'agencia'].includes((user?.plan_stored || '').toLowerCase())
                          ? (user.plan_stored || '').toLowerCase()
                          : null
                      }
                      contractingPlan={contractingPlan}
                      disabled={busy || billLoading || (appleIap && appleStore.loading)}
                      onSelectPlan={(plan, opts) => void handleSelectPlan(plan, opts)}
                    />
                    {appleIap ? (
                      <div className="mt-4 flex flex-wrap justify-center gap-3">
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => {
                            setBusy(true)
                            setErr('')
                            void restoreApplePurchases()
                              .then(async (result) => {
                                const signed = result?.signedTransactions || []
                                if (!signed.length) {
                                  setErr(t('perfil.billing.apple.restoreEmpty'))
                                  return
                                }
                                const out = await activateAppleSignedTransactions(signed)
                                if (out?.applied) window.location.reload()
                                else setErr(t('perfil.billing.apple.restoreEmpty'))
                              })
                              .catch((e) => setErr(e?.message || t('perfil.billing.apple.failed')))
                              .finally(() => setBusy(false))
                          }}
                          className="rounded-xl border border-zinc-200 bg-white px-4 py-2.5 text-sm font-semibold text-zinc-800 disabled:opacity-50 dark:border-white/15 dark:bg-zinc-900 dark:text-zinc-100"
                        >
                          {t('perfil.billing.apple.restore')}
                        </button>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void manageAppleSubscription().catch(() => {})}
                          className="rounded-xl border border-zinc-200 bg-white px-4 py-2.5 text-sm font-semibold text-zinc-800 disabled:opacity-50 dark:border-white/15 dark:bg-zinc-900 dark:text-zinc-100"
                        >
                          {t('perfil.billing.apple.manage')}
                        </button>
                      </div>
                    ) : null}
                    {appleIap ? <AppleSubscriptionTerms className="mt-4 text-[11px]" showLinks={false} /> : null}
                  </div>
                </>
              ) : null}
            </div>
          )}
        </div>

        <div className="shrink-0 border-t border-black/5 px-5 pb-5 pt-4 dark:border-white/10 sm:px-6">
          {appleIap ? (
            // Los enlaces legales quedan siempre a la vista; el texto largo va con las tarjetas.
            <AppleLegalLinks className="justify-center text-[11px]" />
          ) : (
            <p className="text-[11px] leading-relaxed text-zinc-500 dark:text-zinc-400">
              {nativeApp ? t('nativeApp.billing.paywallFooter') : t('trialPaywall.footer')}
            </p>
          )}
          <div className="mt-4 border-t border-black/10 pt-4 text-center dark:border-white/10">
            <button
              type="button"
              disabled={busy}
              onClick={() => onLogout?.()}
              className="text-xs font-medium text-zinc-500 underline-offset-2 hover:text-zinc-800 hover:underline dark:text-zinc-400 dark:hover:text-zinc-200"
            >
              {t('trialPaywall.signOut')}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
