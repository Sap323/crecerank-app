/**
 * Google Analytics 4 + Google Ads (gtag.js).
 * Pageviews manuales: el config de GA4 usa send_page_view: false.
 */

const DEFAULT_GA4_ID = 'G-V33GPVPK1D'
const DEFAULT_GOOGLE_ADS_ID = 'AW-18174206217'
const INIT_KEY = '__creceGoogleTagInit'
const SCRIPT_ID = 'crece-gtag-js'
const PURCHASE_FIRED_PREFIX = 'cr_ga_purchase_fired:'
const CROSS_DOMAIN_HOSTS = ['crecerank.com', 'www.crecerank.com', 'app.crecerank.com']

/** Alineado con BillingPlanCards / app/plans.py. Anual = 9 meses. */
const PLAN_PRICES = {
  inicial: { usd: { month: 49, year: 441 }, eur: { month: 44, year: 396 } },
  profesional: { usd: { month: 89, year: 801 }, eur: { month: 78, year: 702 } },
  agencia: { usd: { month: 299, year: 2691 }, eur: { month: 261, year: 2349 } },
}

const PLAN_ITEM_NAMES = {
  inicial: 'Inicial',
  profesional: 'Profesional',
  agencia: 'Agencia',
}

function stripQuotes(s) {
  return String(s || '')
    .trim()
    .replace(/^['"]|['"]$/g, '')
}

export function getGa4IdFromEnv() {
  return stripQuotes(import.meta.env.VITE_PUBLIC_GA4_ID) || DEFAULT_GA4_ID
}

export function getGoogleAdsIdFromEnv() {
  return stripQuotes(import.meta.env.VITE_PUBLIC_GOOGLE_ADS_ID) || DEFAULT_GOOGLE_ADS_ID
}

export function getGoogleAdsPurchaseLabelFromEnv() {
  return stripQuotes(import.meta.env.VITE_PUBLIC_GOOGLE_ADS_PURCHASE_LABEL)
}

export function isCreceMeasurementHost(hostname) {
  const host = String(hostname || '')
    .trim()
    .toLowerCase()
    .replace(/\.$/, '')
  return host === 'crecerank.com' || host.endsWith('.crecerank.com')
}

export function measurementLinkerConfig(hostname) {
  const host =
    hostname || (typeof window !== 'undefined' ? window.location.hostname : '')
  if (!isCreceMeasurementHost(host)) return {}
  return {
    cookie_domain: 'crecerank.com',
    linker: {
      domains: CROSS_DOMAIN_HOSTS,
      accept_incoming: true,
    },
  }
}

export function resolvePlanPurchaseValue({ plan, currency = 'usd', interval = 'month' } = {}) {
  const planKey = String(plan || '')
    .trim()
    .toLowerCase()
  const cur = String(currency || 'usd').toLowerCase() === 'eur' ? 'eur' : 'usd'
  const iv = String(interval || 'month').toLowerCase() === 'year' ? 'year' : 'month'
  return PLAN_PRICES[planKey]?.[cur]?.[iv] ?? null
}

function ensureGtagStub() {
  if (typeof window === 'undefined') return null
  window.dataLayer = window.dataLayer || []
  if (typeof window.gtag === 'function') return window.gtag
  function gtag() {
    window.dataLayer.push(arguments)
  }
  window.gtag = gtag
  return gtag
}

function injectGtagScript(ga4Id) {
  if (typeof document === 'undefined') return
  if (document.getElementById(SCRIPT_ID)) return
  const s = document.createElement('script')
  s.id = SCRIPT_ID
  s.async = true
  s.src = `https://www.googletagmanager.com/gtag/js?id=${encodeURIComponent(ga4Id)}`
  const first = document.getElementsByTagName('script')[0]
  if (first?.parentNode) first.parentNode.insertBefore(s, first)
  else document.head.appendChild(s)
}

export function initGoogleTag() {
  if (typeof window === 'undefined') return false
  const ga4Id = getGa4IdFromEnv()
  const adsId = getGoogleAdsIdFromEnv()
  if (!ga4Id) return false
  const token = `${ga4Id}|${adsId}`
  if (window[INIT_KEY] === token) return true
  const gtag = ensureGtagStub()
  if (!gtag) return false
  injectGtagScript(ga4Id)
  try {
    gtag('js', new Date())
    const cross = measurementLinkerConfig()
    gtag('config', ga4Id, { send_page_view: false, ...cross })
    if (adsId) gtag('config', adsId, { allow_enhanced_conversions: true, ...cross })
    window[INIT_KEY] = token
    return true
  } catch {
    return false
  }
}

function getGtag() {
  if (typeof window === 'undefined') return null
  return typeof window.gtag === 'function' ? window.gtag : null
}

export function trackGaPageView(path) {
  const gtag = getGtag()
  if (!gtag) return false
  try {
    const pagePath =
      path ||
      (typeof window !== 'undefined'
        ? `${window.location.pathname}${window.location.search || ''}`
        : '')
    gtag('event', 'page_view', {
      page_path: pagePath,
      page_location: typeof window !== 'undefined' ? window.location.href : '',
      page_title: typeof document !== 'undefined' ? document.title : '',
    })
    return true
  } catch {
    return false
  }
}

export function trackGaEvent(name, params) {
  const gtag = getGtag()
  if (!gtag || !name) return false
  try {
    gtag('event', name, params && typeof params === 'object' ? params : {})
    return true
  } catch {
    return false
  }
}

export function trackMetaCustom(eventName) {
  if (typeof window === 'undefined' || !eventName) return false
  try {
    if (typeof window.fbq === 'function') {
      window.fbq('trackCustom', eventName)
      return true
    }
  } catch {
    /* Meta no debe romper la app */
  }
  return false
}

function purchaseAlreadyFired(transactionId) {
  if (!transactionId || typeof sessionStorage === 'undefined') return false
  try {
    return sessionStorage.getItem(`${PURCHASE_FIRED_PREFIX}${transactionId}`) === '1'
  } catch {
    return false
  }
}

function markPurchaseFired(transactionId) {
  if (!transactionId || typeof sessionStorage === 'undefined') return
  try {
    sessionStorage.setItem(`${PURCHASE_FIRED_PREFIX}${transactionId}`, '1')
  } catch {
    /* ignore */
  }
}

function planItemName(planKey) {
  return PLAN_ITEM_NAMES[planKey] || planKey
}

/**
 * Conversión de suscripción paga: un solo `purchase` (no un evento por plan).
 * GA4/Ads miden ingreso con value+currency; el plan va en items / params.
 * Email solo por Enhanced Conversions (`user_data`), nunca en el evento.
 */
export function trackPurchase({
  plan,
  value,
  currency = 'usd',
  interval = 'month',
  transactionId,
  email,
} = {}) {
  const planKey = String(plan || '')
    .trim()
    .toLowerCase()
  if (!planKey) return false
  const billingInterval = String(interval || 'month').toLowerCase() === 'year' ? 'year' : 'month'
  const cur = String(currency || 'usd').toLowerCase() === 'eur' ? 'EUR' : 'USD'
  const amount =
    typeof value === 'number' && Number.isFinite(value)
      ? value
      : resolvePlanPurchaseValue({ plan: planKey, currency: cur, interval: billingInterval })
  if (amount == null) return false

  const eid = String(transactionId || '').trim()
  if (eid && purchaseAlreadyFired(eid)) return false

  if (email) setGaUserData({ email })

  const itemName = planItemName(planKey)
  const item = {
    item_id: `plan_${planKey}_${billingInterval}`,
    item_name: itemName,
    item_brand: 'CreceRank',
    item_category: 'subscription',
    item_variant: billingInterval,
    price: amount,
    quantity: 1,
  }
  const purchaseParams = {
    transaction_id: eid || undefined,
    value: amount,
    currency: cur,
    affiliation: 'CreceRank',
    items: [item],
    plan: planKey,
    interval: billingInterval,
  }

  try {
    const gtag = getGtag()
    if (gtag) {
      gtag('event', 'purchase', purchaseParams)
      const adsId = getGoogleAdsIdFromEnv()
      const adsLabel = getGoogleAdsPurchaseLabelFromEnv()
      if (adsId && adsLabel) {
        gtag('event', 'conversion', {
          send_to: `${adsId}/${adsLabel}`,
          value: amount,
          currency: cur,
          transaction_id: eid || undefined,
        })
      }
    }
  } catch {
    /* gtag no debe romper la app */
  }

  try {
    if (typeof window !== 'undefined' && typeof window.fbq === 'function') {
      const metaPayload = {
        value: amount,
        currency: cur,
        content_ids: [item.item_id],
        content_name: itemName,
        content_type: 'product',
        contents: [{ id: item.item_id, quantity: 1, item_price: amount }],
        num_items: 1,
      }
      window.fbq('track', 'Purchase', metaPayload)
      window.fbq('track', 'Subscribe', metaPayload)
    }
  } catch {
    /* Meta no debe romper la app */
  }

  if (eid) markPurchaseFired(eid)
  return true
}

export function setGaUserData({ email } = {}) {
  const trimmed = String(email || '').trim()
  if (!trimmed) return false
  const gtag = getGtag()
  if (!gtag) return false
  try {
    gtag('set', 'user_data', { email: trimmed })
    return true
  } catch {
    return false
  }
}
