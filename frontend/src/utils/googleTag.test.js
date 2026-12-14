// @vitest-environment jsdom
import assert from 'node:assert/strict'
import { afterEach, describe, test, vi } from 'vitest'

import {
  getGa4IdFromEnv,
  getGoogleAdsIdFromEnv,
  initGoogleTag,
  isCreceMeasurementHost,
  measurementLinkerConfig,
  resolvePlanPurchaseValue,
  setGaUserData,
  trackGaEvent,
  trackGaPageView,
  trackMetaCustom,
  trackPurchase,
} from './googleTag.js'

const INIT_KEY = '__creceGoogleTagInit'

function resetGoogleTagDom() {
  window[INIT_KEY] = undefined
  delete window.gtag
  delete window.dataLayer
  document.getElementById('crece-gtag-js')?.remove()
}

afterEach(() => {
  resetGoogleTagDom()
  delete window.fbq
  sessionStorage.clear()
  vi.unstubAllEnvs()
})

describe('googleTag', () => {
  test('uses hardcoded defaults and allows VITE_PUBLIC_* overrides', () => {
    vi.stubEnv('VITE_PUBLIC_GA4_ID', '')
    vi.stubEnv('VITE_PUBLIC_GOOGLE_ADS_ID', '')
    assert.equal(getGa4IdFromEnv(), 'G-V33GPVPK1D')
    assert.equal(getGoogleAdsIdFromEnv(), 'AW-18174206217')
    vi.stubEnv('VITE_PUBLIC_GA4_ID', ' "G-OVERRIDE" ')
    vi.stubEnv('VITE_PUBLIC_GOOGLE_ADS_ID', "'AW-999'")
    assert.equal(getGa4IdFromEnv(), 'G-OVERRIDE')
    assert.equal(getGoogleAdsIdFromEnv(), 'AW-999')
  })

  test('init injects gtag once and is idempotent', () => {
    assert.equal(initGoogleTag(), true)
    assert.equal(initGoogleTag(), true)
    assert.equal(document.querySelectorAll('#crece-gtag-js').length, 1)
    assert.equal(typeof window.gtag, 'function')
    assert.ok(Array.isArray(window.dataLayer))
    assert.equal(window[INIT_KEY], 'G-V33GPVPK1D|AW-18174206217')
    const script = document.getElementById('crece-gtag-js')
    assert.match(script.src, /googletagmanager\.com\/gtag\/js\?id=G-V33GPVPK1D/)
  })

  test('shares cookies between crecerank.com and app.crecerank.com', () => {
    assert.equal(isCreceMeasurementHost('app.crecerank.com'), true)
    assert.equal(isCreceMeasurementHost('www.crecerank.com'), true)
    assert.equal(isCreceMeasurementHost('localhost'), false)
    const linker = measurementLinkerConfig('app.crecerank.com')
    assert.equal(linker.cookie_domain, 'crecerank.com')
    assert.deepEqual(linker.linker.domains, ['crecerank.com', 'www.crecerank.com', 'app.crecerank.com'])
    assert.equal(linker.linker.accept_incoming, true)
    assert.deepEqual(measurementLinkerConfig('localhost'), {})
  })

  test('trackGaEvent does not throw when gtag is missing or throws', () => {
    assert.equal(trackGaEvent('sign_up', { method: 'email' }), false)
    window.gtag = () => {
      throw new Error('gtag failed')
    }
    assert.equal(trackGaEvent('ver_pagos'), false)
    assert.equal(trackGaPageView('/perfil'), false)
    assert.equal(setGaUserData({ email: 'a@b.com' }), false)
    assert.equal(trackMetaCustom('EntraSetup'), false)
  })

  test('pageview, event and user_data call gtag without extra PII params', () => {
    initGoogleTag()
    const calls = []
    window.gtag = (...args) => {
      calls.push(args)
    }
    assert.equal(trackGaPageView('/perfil?tab=pagos'), true)
    assert.equal(trackGaEvent('sign_up', { method: 'google' }), true)
    assert.equal(setGaUserData({ email: '  owner@example.com  ' }), true)
    assert.equal(setGaUserData({ email: '' }), false)
    assert.equal(setGaUserData({}), false)

    assert.equal(calls[0][0], 'event')
    assert.equal(calls[0][1], 'page_view')
    assert.equal(calls[0][2].page_path, '/perfil?tab=pagos')
    assert.ok('page_location' in calls[0][2])
    assert.ok('page_title' in calls[0][2])
    assert.deepEqual(calls[1], ['event', 'sign_up', { method: 'google' }])
    assert.deepEqual(calls[2], ['set', 'user_data', { email: 'owner@example.com' }])

    const fbq = vi.fn()
    window.fbq = fbq
    assert.equal(trackMetaCustom('CreaMarcaNueva'), true)
    assert.deepEqual(fbq.mock.calls[0], ['trackCustom', 'CreaMarcaNueva'])
    delete window.fbq
  })

  test('resolves list prices and fires one purchase for GA, Ads and Meta', () => {
    assert.equal(resolvePlanPurchaseValue({ plan: 'profesional' }), 89)
    assert.equal(resolvePlanPurchaseValue({ plan: 'inicial', currency: 'eur', interval: 'year' }), 396)
    assert.equal(resolvePlanPurchaseValue({ plan: 'unknown' }), null)

    initGoogleTag()
    const calls = []
    window.gtag = (...args) => {
      calls.push(args)
    }
    const fbq = vi.fn()
    window.fbq = fbq
    vi.stubEnv('VITE_PUBLIC_GOOGLE_ADS_PURCHASE_LABEL', 'AbC123')

    assert.equal(
      trackPurchase({
        plan: 'profesional',
        interval: 'month',
        currency: 'usd',
        transactionId: 'co_1',
        email: 'buyer@example.com',
      }),
      true,
    )
    assert.equal(
      trackPurchase({
        plan: 'profesional',
        transactionId: 'co_1',
        email: 'buyer@example.com',
      }),
      false,
    )

    const purchase = calls.find((c) => c[0] === 'event' && c[1] === 'purchase')
    assert.ok(purchase)
    assert.equal(purchase[2].value, 89)
    assert.equal(purchase[2].currency, 'USD')
    assert.equal(purchase[2].affiliation, 'CreceRank')
    assert.equal(purchase[2].plan, 'profesional')
    assert.equal(purchase[2].interval, 'month')
    assert.equal(purchase[2].transaction_id, 'co_1')
    assert.equal('email' in purchase[2], false)
    assert.deepEqual(purchase[2].items, [
      {
        item_id: 'plan_profesional_month',
        item_name: 'Profesional',
        item_brand: 'CreceRank',
        item_category: 'subscription',
        item_variant: 'month',
        price: 89,
        quantity: 1,
      },
    ])
    const userData = calls.find((c) => c[0] === 'set' && c[1] === 'user_data')
    assert.deepEqual(userData[2], { email: 'buyer@example.com' })
    const adsConv = calls.find((c) => c[0] === 'event' && c[1] === 'conversion')
    assert.equal(adsConv[2].send_to, 'AW-18174206217/AbC123')
    assert.equal(fbq.mock.calls[0][1], 'Purchase')
    assert.equal(fbq.mock.calls[1][1], 'Subscribe')
    assert.equal(fbq.mock.calls[0][2].value, 89)
    assert.equal(fbq.mock.calls[0][2].content_name, 'Profesional')
    assert.equal(fbq.mock.calls[0][2].num_items, 1)
  })

  test('trackPurchase does not throw without gtag or fbq', () => {
    assert.equal(trackPurchase({ plan: 'agencia' }), true)
    assert.equal(trackPurchase({ plan: '' }), false)
  })
})
