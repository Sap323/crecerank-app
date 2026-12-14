/**
 * Compras de la App Store. Los product IDs tienen que coincidir con
 * app/billing/apple_iap.py y con la shell nativa (CreceRankIAP.swift).
 */
import { useEffect, useState } from 'react'
import { confirmAppleTransactions } from '../api.js'

export const APPLE_PRODUCT_IDS = {
  inicial: {
    month: 'com.crecerank.app.inicial.month',
    year: 'com.crecerank.app.inicial.year',
  },
  profesional: {
    month: 'com.crecerank.app.profesional.month',
    year: 'com.crecerank.app.profesional.year',
  },
  agencia: {
    month: 'com.crecerank.app.agencia.month',
    year: 'com.crecerank.app.agencia.year',
  },
}

const PRODUCT_META = Object.fromEntries(
  Object.entries(APPLE_PRODUCT_IDS).flatMap(([plan, intervals]) =>
    Object.entries(intervals).map(([interval, productId]) => [productId, { plan, interval }]),
  ),
)

export function appleProductId(plan, interval) {
  const row = APPLE_PRODUCT_IDS[plan]
  if (!row) return ''
  return interval === 'year' ? row.year : row.month
}

export function normalizeAppleProducts(products) {
  return (products || []).map((product) => {
    const known = PRODUCT_META[product?.productId] || {}
    return {
      ...product,
      plan: product?.plan || known.plan || '',
      interval: product?.interval || known.interval || '',
    }
  })
}

export function offersByPlanInterval(products) {
  const offers = {}
  for (const product of normalizeAppleProducts(products)) {
    if (!product.plan || !product.interval) continue
    offers[`${product.plan}:${product.interval}`] = product
  }
  return offers
}

function callNative(action, extra = {}, timeoutMs = 120000) {
  return new Promise((resolve, reject) => {
    const bridge = typeof window !== 'undefined' ? window.ReactNativeWebView : null
    if (!bridge?.postMessage) {
      reject(new Error('iap_unavailable'))
      return
    }
    const requestId = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
    const timer = window.setTimeout(() => {
      window.removeEventListener('crece-iap', onEvent)
      reject(new Error('iap_timeout'))
    }, timeoutMs)
    function onEvent(event) {
      const detail = event?.detail || {}
      if (detail.requestId !== requestId) return
      window.clearTimeout(timer)
      window.removeEventListener('crece-iap', onEvent)
      if (detail.ok === false) {
        reject(new Error(detail.message || detail.code || 'iap_failed'))
        return
      }
      resolve(detail)
    }
    window.addEventListener('crece-iap', onEvent)
    bridge.postMessage(JSON.stringify({ type: 'iap', action, requestId, ...extra }))
  })
}

export function loadAppleProducts() {
  return callNative('products', {}, 20000).then((detail) => normalizeAppleProducts(detail.products))
}

export function purchaseAppleProduct(productId, appAccountToken) {
  return callNative('purchase', {
    productId,
    appAccountToken: appAccountToken || '',
  })
}

export function restoreApplePurchases() {
  return callNative('restore')
}

export function currentAppleEntitlements() {
  return callNative('entitlements', {}, 20000)
}

export function manageAppleSubscription() {
  return callNative('manage', {}, 30000)
}

export async function activateAppleSignedTransactions(signedTransactions) {
  const signed = (signedTransactions || []).map((item) => String(item || '').trim()).filter(Boolean)
  if (!signed.length) return { applied: false, detail: 'empty' }
  return confirmAppleTransactions(signed)
}

export async function runApplePlanPurchase(plan, interval, appAccountToken) {
  const productId = appleProductId(plan, interval)
  if (!productId) return { status: 'unavailable' }
  const result = await purchaseAppleProduct(productId, appAccountToken)
  const status = result?.status || 'failed'
  if (status === 'cancelled' || status === 'pending' || status === 'unavailable') {
    return { status }
  }
  if (status !== 'purchased' || !result.signedTransaction) {
    return { status: 'failed', message: result?.message }
  }
  const sync = await activateAppleSignedTransactions([result.signedTransaction])
  return { status: 'purchased', sync }
}

export async function syncCurrentAppleEntitlements() {
  const result = await currentAppleEntitlements()
  const signed = result?.signedTransactions || []
  if (!signed.length) return { applied: false, detail: 'empty' }
  return activateAppleSignedTransactions(signed)
}

/** StoreKit a veces responde vacío en el primer intento; se reintenta una vez antes de avisar. */
async function loadAppleOffers(retryDelayMs) {
  let lastError = null
  for (let attempt = 0; attempt < 2; attempt += 1) {
    if (attempt > 0) await new Promise((resolve) => setTimeout(resolve, retryDelayMs))
    try {
      const offers = offersByPlanInterval(await loadAppleProducts())
      if (Object.keys(offers).length) return offers
      lastError = new Error('iap_no_products')
    } catch (err) {
      lastError = err
    }
  }
  throw lastError || new Error('iap_failed')
}

export function useAppleStoreProducts(enabled, { retryDelayMs = 1500 } = {}) {
  const [offers, setOffers] = useState({})
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(Boolean(enabled))
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    if (!enabled) {
      setLoading(false)
      return undefined
    }
    let cancel = false
    setLoading(true)
    setError('')
    loadAppleOffers(retryDelayMs)
      .then((next) => {
        if (!cancel) setOffers(next)
      })
      .catch((err) => {
        if (!cancel) setError(err?.message || 'iap_failed')
      })
      .finally(() => {
        if (!cancel) setLoading(false)
      })
    return () => {
      cancel = true
    }
  }, [enabled, attempt, retryDelayMs])

  return { offers, error, loading, reload: () => setAttempt((n) => n + 1) }
}
