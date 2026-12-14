import { useState, useEffect } from 'react'
import { usePostHog } from 'posthog-js/react'
import {
  attachMockPaymentMethod,
  createBillingPolarCheckoutSession,
  reportPolarCheckoutClosed,
  syncBillingPolarSubscription,
  getBillingSubscription,
  getBillingInvoices,
  subscribeBilling,
} from '../api'
import { getTheme } from '../theme'
import { useI18n } from '../i18n/I18nContext.jsx'
import AppleSubscriptionTerms from './AppleSubscriptionTerms.jsx'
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
  captureBillingPurchaseClicked,
  flushPosthog,
} from '../utils/posthogBilling.js'
import { trackPurchase } from '../utils/googleTag.js'
import { referralDiscountSentence } from '../utils/referralCapture.js'

const MANAGED_PLAN_CONTACT_URL = 'http://crecerank.com/contacto'
const CANCEL_SUBSCRIPTION_EMAIL = 'hola@crecerank.com'
/** Mismo E.164 que WhatsAppFloatButton (Uruguay). */
const MANAGED_PLAN_WA_E164 = '59898579157'

function IconWhatsApp({ className }) {
  return (
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="currentColor" className={className} aria-hidden>
      <path d="M17.472 14.382c-.297-.149-1.758-.867-2.03-.967-.273-.099-.471-.148-.67.15-.197.297-.767.966-.94 1.164-.173.199-.347.223-.644.075-.297-.15-1.255-.463-2.39-1.475-.883-.788-1.48-1.761-1.653-2.059-.173-.297-.018-.458.13-.606.134-.133.298-.347.446-.52.149-.174.198-.298.298-.497.099-.198.05-.371-.025-.52-.075-.149-.669-1.612-.916-2.207-.242-.579-.487-.5-.669-.51-.173-.008-.371-.01-.57-.01-.198 0-.52.074-.792.372-.272.297-1.04 1.016-1.04 2.479 0 1.462 1.065 2.875 1.213 3.074.149.198 2.096 3.2 5.077 4.487.709.306 1.262.489 1.694.625.712.227 1.36.195 1.871.118.571-.085 1.758-.719 2.006-1.413.248-.694.248-1.289.173-1.413-.074-.124-.272-.198-.57-.347m-5.421 7.403h-.004a9.87 9.87 0 01-5.031-1.378l-.361-.214-3.741.982.998-3.648-.235-.374a9.86 9.86 0 01-1.51-5.26c.001-5.45 4.436-9.884 9.888-9.884 2.64 0 5.122 1.03 6.988 2.898a9.825 9.825 0 012.893 6.994c-.003 5.45-4.435 9.884-9.883 9.884m8.413-18.297A11.815 11.815 0 0012.05 0C5.495 0 .16 5.335.157 11.892c0 2.096.547 4.142 1.588 5.945L.057 24l6.305-1.654a11.882 11.882 0 005.683 1.448h.005c6.554 0 11.89-5.335 11.893-11.893a11.821 11.821 0 00-3.48-8.413z" />
    </svg>
  )
}

function ManagedServicePlanCta({ t }) {
  const waHref = `https://wa.me/${MANAGED_PLAN_WA_E164}?text=${encodeURIComponent(t('pagos.managedPlan.whatsappMessage'))}`
  return (
    <div className="mt-8 rounded-2xl border border-violet-200/90 bg-gradient-to-br from-violet-50/95 via-white to-zinc-50/80 p-5 shadow-sm dark:border-violet-500/25 dark:from-violet-950/40 dark:via-zinc-900/80 dark:to-zinc-950/90 sm:p-6">
      <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between md:gap-6">
        <div className="min-w-0 flex-1 space-y-2">
          <p className="text-[11px] font-bold uppercase tracking-wider text-violet-700 dark:text-violet-300">
            {t('pagos.managedPlan.badge')}
          </p>
          <h3 className="text-lg font-bold tracking-tight text-crece-ink dark:text-zinc-100">{t('pagos.managedPlan.title')}</h3>
          <p className="text-sm leading-relaxed text-crece-muted">{t('pagos.managedPlan.body')}</p>
          <ul className="mt-3 grid gap-2 text-sm text-crece-ink/90 dark:text-zinc-200 sm:grid-cols-2">
            <li className="flex gap-2">
              <span className="text-violet-600 dark:text-violet-400" aria-hidden>
                ✓
              </span>
              <span>{t('pagos.managedPlan.point1')}</span>
            </li>
            <li className="flex gap-2">
              <span className="text-violet-600 dark:text-violet-400" aria-hidden>
                ✓
              </span>
              <span>{t('pagos.managedPlan.point2')}</span>
            </li>
            <li className="flex gap-2">
              <span className="text-violet-600 dark:text-violet-400" aria-hidden>
                ✓
              </span>
              <span>{t('pagos.managedPlan.point3')}</span>
            </li>
            <li className="flex gap-2">
              <span className="text-violet-600 dark:text-violet-400" aria-hidden>
                ✓
              </span>
              <span>{t('pagos.managedPlan.point4')}</span>
            </li>
          </ul>
        </div>
        <div className="flex w-full shrink-0 flex-col items-stretch gap-2 sm:max-w-xs md:w-auto md:items-end">
          <a
            href={MANAGED_PLAN_CONTACT_URL}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center justify-center rounded-xl bg-violet-600 px-5 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-violet-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-violet-500 focus-visible:ring-offset-2 dark:focus-visible:ring-offset-zinc-900"
          >
            {t('pagos.managedPlan.cta')}
          </a>
          <a
            href={waHref}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center justify-center gap-2 rounded-xl bg-[#25D366] px-5 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-[#20bd5a] focus:outline-none focus-visible:ring-2 focus-visible:ring-[#25D366] focus-visible:ring-offset-2 dark:focus-visible:ring-offset-zinc-900"
          >
            <IconWhatsApp className="h-5 w-5 shrink-0" />
            {t('pagos.managedPlan.whatsappCta')}
          </a>
        </div>
      </div>
    </div>
  )
}

/**
 * Suscripción, tarjetas de planes, facturas y CTA servicio gestionado (reutilizable en /pagos y Perfil).
 */
export default function BillingSubscriptionPanel({ user, analyticsSurface = null }) {
  const { t, localeTag } = useI18n()
  const posthog = usePostHog()
  const nativeApp = isNativeApp()
  const iosApp = isIosApp()
  const appleIap = isAppleIapApp()
  const showWebBillingCta = nativeApp && !iosApp
  const appleStore = useAppleStoreProducts(appleIap)
  const [restoring, setRestoring] = useState(false)
  const [sub, setSub] = useState(null)
  const [invoices, setInvoices] = useState([])
  const [billLoading, setBillLoading] = useState(true)
  const [contractingPlan, setContractingPlan] = useState(null)
  const [contractError, setContractError] = useState('')

  const formatDate = (iso) => {
    if (!iso) return '—'
    const d = new Date(iso)
    return d.toLocaleDateString(localeTag, {
      day: '2-digit',
      month: 'short',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    })
  }

  const money = (cents, currency) => {
    if (cents == null) return '—'
    const n = Number(cents) / 100
    return new Intl.NumberFormat(localeTag, { style: 'currency', currency: currency || 'USD' }).format(n)
  }

  useEffect(() => {
    if (iosApp && !appleIap) {
      setBillLoading(false)
      return undefined
    }
    let cancelled = false
    Promise.all([getBillingSubscription().catch(() => null), getBillingInvoices().catch(() => ({ invoices: [] }))])
      .then(([s, inv]) => {
        if (cancelled) return
        setSub(s)
        setInvoices(inv?.invoices || [])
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

  const appleStatusMessage = (status) => {
    if (status === 'pending') return t('perfil.billing.apple.pending')
    if (status === 'unavailable') return t('perfil.billing.apple.unavailable')
    if (status === 'cancelled') return ''
    return t('perfil.billing.apple.failed')
  }

  const handleApplePlan = async (plan, checkoutOpts = {}) => {
    const interval = checkoutOpts.interval === 'year' ? 'year' : 'month'
    setContractError('')
    setContractingPlan(plan)
    try {
      const result = await runApplePlanPurchase(plan, interval, user?.id)
      if (result.status === 'purchased') {
        window.location.reload()
        return
      }
      const message = appleStatusMessage(result.status)
      if (message) setContractError(message)
      setContractingPlan(null)
    } catch (e) {
      setContractError(e?.message || t('perfil.billing.apple.failed'))
      setContractingPlan(null)
    }
  }

  const handleRestoreApple = async () => {
    setContractError('')
    setRestoring(true)
    try {
      const result = await restoreApplePurchases()
      const signed = result?.signedTransactions || []
      if (!signed.length) {
        setContractError(t('perfil.billing.apple.restoreEmpty'))
        return
      }
      const out = await activateAppleSignedTransactions(signed)
      if (out?.applied) window.location.reload()
      else setContractError(t('perfil.billing.apple.restoreEmpty'))
    } catch (e) {
      setContractError(e?.message || t('perfil.billing.apple.failed'))
    } finally {
      setRestoring(false)
    }
  }

  const handleContratarPlan = async (plan, checkoutOpts = {}) => {
    if (appleIap) {
      await handleApplePlan(plan, checkoutOpts)
      return
    }
    const interval = checkoutOpts.interval === 'year' ? 'year' : 'month'
    const currency = checkoutOpts.currency === 'eur' ? 'eur' : 'usd'
    setContractError('')
    setContractingPlan(plan)
    const activePlan = (sub?.plan_stored || user?.plan_stored || '').toLowerCase()
    const polarEnabled = Boolean(sub?.polar_checkout_enabled)
    // Siempre trackear (antes se saltaba si faltaba analyticsSurface).
    const surface = analyticsSurface || 'perfil'
    captureBillingPurchaseClicked(posthog, {
      surface,
      plan,
      user,
      polar_checkout_enabled: polarEnabled,
      current_plan: activePlan || null,
    })
    try {
      if (sub === null) throw new Error(t('perfil.billing.billingLoadFailed'))
      if (sub?.polar_checkout_enabled) {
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
            surface,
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
          surface,
          plan,
          user,
          checkout_id: checkoutId,
        })
        const checkout = await PolarEmbedCheckout.create(checkoutUrl, { theme })
        // Polar emite confirmed (pago en proceso) y success (completado). Algunos
        // flujos redirigen/cierran antes de que success llegue al listener.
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
            surface,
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
        return
      }
      if (!user?.has_payment_method) {
        await attachMockPaymentMethod()
      }
      await subscribeBilling(plan)
      trackPurchase({
        plan,
        interval,
        currency,
        email: user?.email,
      })
      window.location.reload()
    } catch (e) {
      setContractError(e?.message || t('perfil.billing.contractError'))
      setContractingPlan(null)
    }
  }

  const activeStoredPlan = (sub?.plan_stored || '').toLowerCase()
  const showPaidCancelEmailCta =
    !billLoading && sub && ['inicial', 'profesional', 'agencia'].includes(activeStoredPlan)
  const cancelSubscriptionMailto = `mailto:${CANCEL_SUBSCRIPTION_EMAIL}?subject=${encodeURIComponent(t('pagos.cancelViaEmail.mailSubject'))}`

  if (iosApp && !appleIap) return null

  return (
    <div className="crece-card p-6 sm:p-8 mb-6">
      <h2 className="text-xs font-semibold uppercase tracking-wide text-crece-muted mb-1">{t('perfil.billing.title')}</h2>
      {!appleIap && user?.referral_discount ? (
        <p className="mb-4 text-sm text-crece-ink">
          {t('referrals.checkoutNote', { detail: referralDiscountSentence(t, user.referral_discount) })}
        </p>
      ) : null}
      {billLoading ? (
        <LoadingQuipRotator className="text-sm text-crece-muted" intervalMs={3000} />
      ) : (
        <>
          {sub ? (
            <div className="mb-4 text-sm">
              <p className="text-crece-ink font-medium">{sub.plan_name}</p>
              {/* En iOS el precio es el de App Store, no la referencia web en USD. */}
              {activeStoredPlan === 'cortesia' ? (
                <p className="text-crece-muted mt-1">{t('pagos.cortesiaNote')}</p>
              ) : null}
              {sub.monthly_price_usd != null && !appleIap ? (
                <p className="text-crece-muted mt-1">
                  {t('perfil.billing.monthlyRef')}{' '}
                  <strong className="text-crece-ink">
                    {new Intl.NumberFormat(localeTag, { style: 'currency', currency: sub.currency || 'USD' }).format(
                      sub.monthly_price_usd,
                    )}
                  </strong>
                </p>
              ) : null}
            </div>
          ) : null}
        </>
      )}
      <div
        className={billLoading ? 'mt-4' : sub ? 'mt-6 pt-6 border-t border-gray-100 dark:border-white/10' : 'mt-2'}
      >
        {contractError && !showWebBillingCta ? (
          <p
            className="mb-4 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800 dark:bg-red-950/50 dark:text-red-200"
            role="alert"
          >
            {contractError}
          </p>
        ) : null}
        {appleIap ? (
          <>
            {appleStore.error ? (
              <div className="mb-4 flex flex-wrap items-center gap-3" role="alert">
                <p className="text-sm text-red-700 dark:text-red-300">{t('perfil.billing.apple.pricesError')}</p>
                <button
                  type="button"
                  onClick={appleStore.reload}
                  className="rounded-xl border border-zinc-200 bg-white px-4 py-2 text-sm font-semibold text-zinc-800 hover:bg-zinc-50 dark:border-white/15 dark:bg-zinc-900 dark:text-zinc-100"
                >
                  {t('perfil.billing.apple.retry')}
                </button>
              </div>
            ) : null}
            <BillingPlanCards
              appleMode
              appleOffers={appleStore.offers}
              activeStoredPlan={['inicial', 'profesional', 'agencia'].includes(activeStoredPlan) ? activeStoredPlan : null}
              contractingPlan={contractingPlan}
              disabled={billLoading || appleStore.loading || restoring}
              onSelectPlan={(plan, opts) => void handleContratarPlan(plan, opts)}
            />
            <div className="mt-4 flex flex-wrap gap-3">
              <button
                type="button"
                disabled={restoring || !!contractingPlan}
                onClick={() => void handleRestoreApple()}
                className="rounded-xl border border-zinc-200 bg-white px-4 py-2.5 text-sm font-semibold text-zinc-800 hover:bg-zinc-50 disabled:opacity-50 dark:border-white/15 dark:bg-zinc-900 dark:text-zinc-100"
              >
                {restoring ? t('perfil.billing.apple.restoreBusy') : t('perfil.billing.apple.restore')}
              </button>
              <button
                type="button"
                disabled={!!contractingPlan}
                onClick={() => void manageAppleSubscription().catch(() => {})}
                className="rounded-xl border border-zinc-200 bg-white px-4 py-2.5 text-sm font-semibold text-zinc-800 hover:bg-zinc-50 disabled:opacity-50 dark:border-white/15 dark:bg-zinc-900 dark:text-zinc-100"
              >
                {t('perfil.billing.apple.manage')}
              </button>
            </div>
            <AppleSubscriptionTerms className="mt-3 text-xs" />
          </>
        ) : showWebBillingCta ? (
          <MacosWebBillingCta variant="panel" onRefresh={() => window.location.reload()} />
        ) : (
          <>
            <BillingPlanCards
              activeStoredPlan={['inicial', 'profesional', 'agencia'].includes(activeStoredPlan) ? activeStoredPlan : null}
              contractingPlan={contractingPlan}
              disabled={billLoading}
              onSelectPlan={(plan, opts) => void handleContratarPlan(plan, opts)}
            />
            <ManagedServicePlanCta t={t} />
          </>
        )}
      </div>
      {!billLoading && !appleIap ? (
        <>
          <h3 className="text-[11px] font-semibold uppercase tracking-wide text-crece-muted mb-2 mt-6">
            {t('perfil.billing.invoices')}
          </h3>
          {!invoices.length ? (
            <p className="text-sm text-crece-muted">{t('perfil.billing.noInvoices')}</p>
          ) : (
            <ul className="space-y-3">
              {invoices.map((inv) => (
                <li
                  key={inv.id}
                  className="rounded-xl border border-gray-100 dark:border-white/10 px-3 py-2.5 text-sm"
                >
                  <div className="flex flex-wrap justify-between gap-2">
                    <span className="font-mono text-xs text-crece-muted">{inv.invoice_number}</span>
                    <span className="font-semibold text-crece-ink">{money(inv.amount_cents, inv.currency)}</span>
                  </div>
                  <p className="text-xs text-crece-muted mt-1">
                    {inv.status === 'paid' ? t('common.paid') : inv.status}
                    {inv.paid_at
                      ? ` · ${formatDate(inv.paid_at)}`
                      : inv.issued_at
                        ? ` · ${t('perfil.billing.issuedOn', { date: formatDate(inv.issued_at) })}`
                        : ''}
                  </p>
                  {inv.description ? <p className="text-xs mt-1 text-crece-ink/90">{inv.description}</p> : null}
                </li>
              ))}
            </ul>
          )}
          {showPaidCancelEmailCta ? (
            <div className="mt-5 max-w-md rounded-lg border border-black/[0.08] bg-zinc-50/90 px-3 py-2.5 dark:border-white/10 dark:bg-zinc-900/40">
              <p className="text-[11px] font-semibold uppercase tracking-wide text-crece-muted">
                {t('pagos.cancelViaEmail.title')}
              </p>
              <p className="mt-1 text-xs leading-snug text-crece-muted">{t('pagos.cancelViaEmail.body')}</p>
              <a
                href={cancelSubscriptionMailto}
                className="mt-2 inline-flex text-xs font-semibold text-crece-ink underline decoration-crece-mint/80 underline-offset-2 hover:text-crece-mint dark:text-zinc-100 dark:hover:text-crece-mint"
              >
                {t('pagos.cancelViaEmail.cta')} — {CANCEL_SUBSCRIPTION_EMAIL}
              </a>
            </div>
          ) : null}
        </>
      ) : null}
    </div>
  )
}
