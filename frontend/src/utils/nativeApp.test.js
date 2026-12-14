import assert from 'node:assert/strict'
import { afterEach, beforeEach, describe, it, vi } from 'vitest'

const STORAGE_KEY = 'cr_native_app_v1'
const MACOS_KEY = 'cr_macos_app_v1'

function mockBrowser({ ua = 'Mozilla/5.0', search = '', storage = {}, maxTouchPoints = 0 } = {}) {
  const store = { ...storage }
  globalThis.window = {
    location: { search, pathname: '/', hash: '' },
    history: { replaceState() {} },
    __CRECE_NATIVE_APP__: undefined,
    __CRECE_MACOS_APP__: undefined,
    ReactNativeWebView: undefined,
  }
  globalThis.navigator = { userAgent: ua, maxTouchPoints }
  const storageApi = {
    getItem(k) {
      return store[k] ?? null
    },
    setItem(k, v) {
      store[k] = String(v)
    },
    removeItem(k) {
      delete store[k]
    },
  }
  globalThis.sessionStorage = storageApi
  globalThis.localStorage = storageApi
  globalThis.document = { documentElement: { classList: { add() {} } } }
  return store
}

async function loadNativeApp() {
  vi.resetModules()
  return import('./nativeApp.js')
}

describe('nativeApp detection', () => {
  beforeEach(() => {
    delete globalThis.window
    delete globalThis.navigator
    delete globalThis.sessionStorage
    delete globalThis.localStorage
    delete globalThis.document
  })

  afterEach(() => {
    delete globalThis.window
    delete globalThis.navigator
    delete globalThis.sessionStorage
    delete globalThis.localStorage
    delete globalThis.document
  })

  it('detects macOS from User-Agent CreceRankNative/1.0', async () => {
    mockBrowser({ ua: 'Mozilla/5.0 CreceRankNative/1.0' })
    const { isMacosApp, isNativeApp, getNativeClientHeader } = await loadNativeApp()
    assert.equal(isMacosApp(), true)
    assert.equal(isNativeApp(), true)
    assert.equal(getNativeClientHeader(), 'macos-app')
  })

  it('detects iOS from User-Agent CreceRankNative-iOS/1.0', async () => {
    mockBrowser({ ua: 'Mozilla/5.0 CreceRankNative-iOS/1.0' })
    const { isIosApp, isMacosApp, getNativeClientHeader } = await loadNativeApp()
    assert.equal(isIosApp(), true)
    assert.equal(isMacosApp(), false)
    assert.equal(getNativeClientHeader(), 'ios-app')
  })

  it('persists ?crece_native=macos and clears query from URL', async () => {
    const store = mockBrowser({ search: '?crece_native=macos' })
    const mod = await loadNativeApp()
    mod.initNativeAppDetection()
    assert.equal(store[STORAGE_KEY], 'macos')
    assert.equal(store[MACOS_KEY], '1')
    assert.equal(globalThis.window.__CRECE_NATIVE_APP__, 'macos')
    assert.equal(mod.isMacosApp(), true)
    assert.equal(mod.getNativeClientHeader(), 'macos-app')
  })

  it('web browser without flag is not native', async () => {
    mockBrowser({ ua: 'Mozilla/5.0 Chrome/120.0' })
    const { isNativeApp, getNativeClientHeader } = await loadNativeApp()
    assert.equal(isNativeApp(), false)
    assert.equal(getNativeClientHeader(), null)
  })

  it('detects android and opens billing through the native bridge', async () => {
    const store = mockBrowser({ ua: 'Mozilla/5.0 CreceRankNative-Android/1.0' })
    globalThis.window.ReactNativeWebView = { postMessage: vi.fn() }
    const mod = await loadNativeApp()
    assert.equal(mod.isAndroidApp(), true)
    assert.equal(mod.getNativeClientHeader(), 'android-app')
    assert.equal(mod.getWebBillingUrl().includes('/perfil?tab=pagos'), true)
    mod.openWebBilling()
    assert.equal(globalThis.window.ReactNativeWebView.postMessage.mock.calls.length, 1)
    const store2 = mockBrowser({ search: '?crece_native=android' })
    const mod2 = await loadNativeApp()
    mod2.initNativeAppDetection()
    assert.equal(store2[STORAGE_KEY], 'android')
  })

  it('treats iPad desktop UA with CreceRankNative-iOS as iOS, not macOS', async () => {
    mockBrowser({
      ua: 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) CreceRankNative-iOS/1.0',
      maxTouchPoints: 5,
    })
    const { isIosApp, isMacosApp, getNativeClientHeader } = await loadNativeApp()
    assert.equal(isIosApp(), true)
    assert.equal(isMacosApp(), false)
    assert.equal(getNativeClientHeader(), 'ios-app')
  })

  it('treats iPad Macintosh + CreceRankNative without -iOS suffix as iOS', async () => {
    mockBrowser({
      ua: 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 CreceRankNative/1.0',
      maxTouchPoints: 5,
    })
    const { isIosApp, isMacosApp, getNativeClientHeader } = await loadNativeApp()
    assert.equal(isIosApp(), true)
    assert.equal(isMacosApp(), false)
    assert.equal(getNativeClientHeader(), 'ios-app')
  })

  it('treats iPad WKWebView bridge without UA suffix as iOS', async () => {
    mockBrowser({
      ua: 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15',
      maxTouchPoints: 5,
    })
    globalThis.window.ReactNativeWebView = { postMessage: vi.fn() }
    const { isIosApp, getNativeClientHeader, openWebBilling } = await loadNativeApp()
    assert.equal(isIosApp(), true)
    assert.equal(getNativeClientHeader(), 'ios-app')
    openWebBilling()
    assert.equal(globalThis.window.ReactNativeWebView.postMessage.mock.calls.length, 0)
  })

  it('opens Terms and Privacy in the system browser from the iOS shell', async () => {
    mockBrowser({ ua: 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) CreceRankNative-iOS/1.0' })
    globalThis.window.ReactNativeWebView = { postMessage: vi.fn() }
    globalThis.window.open = vi.fn()
    const { openLegalUrl } = await loadNativeApp()
    openLegalUrl('https://crecerank.com/terminos-de-servicio/')
    const sent = globalThis.window.ReactNativeWebView.postMessage.mock.calls
    assert.equal(sent.length, 1)
    assert.deepEqual(JSON.parse(sent[0][0]), {
      type: 'openExternal',
      url: 'https://crecerank.com/terminos-de-servicio/',
    })
    assert.equal(globalThis.window.open.mock.calls.length, 0)
  })

  it('opens Terms and Privacy in a new tab on the web', async () => {
    mockBrowser()
    globalThis.window.open = vi.fn()
    const { openLegalUrl } = await loadNativeApp()
    openLegalUrl('https://crecerank.com/politicas-de-privacidad/')
    assert.equal(globalThis.window.open.mock.calls[0][0], 'https://crecerank.com/politicas-de-privacidad/')
  })

  it('does not treat iPad Safari (no native shell) as the iOS app', async () => {
    mockBrowser({
      ua: 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15',
      maxTouchPoints: 5,
    })
    const { isIosApp, isNativeApp, getNativeClientHeader } = await loadNativeApp()
    assert.equal(isIosApp(), false)
    assert.equal(isNativeApp(), false)
    assert.equal(getNativeClientHeader(), null)
  })
})
