/** App nativa macOS / iOS / Android: gratis, sin cobro in-app (ASO). */
export const NATIVE_APP_STORAGE_KEY = 'cr_native_app_v1'
export const MACOS_APP_STORAGE_KEY = 'cr_macos_app_v1'

export const WEB_BILLING_ORIGIN = 'https://app.crecerank.com'

function readStorage(key) {
  try {
    const sessionVal = sessionStorage.getItem(key)
    if (sessionVal != null && sessionVal !== '') return sessionVal
  } catch {
    /* ignore */
  }
  try {
    return localStorage.getItem(key)
  } catch {
    return null
  }
}

function writeStorage(key, value) {
  try {
    sessionStorage.setItem(key, value)
  } catch {
    /* ignore */
  }
  try {
    localStorage.setItem(key, value)
  } catch {
    /* ignore */
  }
}

function removeStorage(key) {
  try {
    sessionStorage.removeItem(key)
  } catch {
    /* ignore */
  }
  try {
    localStorage.removeItem(key)
  } catch {
    /* ignore */
  }
}

/** iPadOS 13+ Safari/WKWebView usa UA de Macintosh; maxTouchPoints distingue iPad de Mac. */
export function isIpadOsDevice() {
  if (typeof navigator === 'undefined') return false
  const ua = navigator.userAgent || ''
  if (/iPad/i.test(ua)) return true
  return /Macintosh/i.test(ua) && Number(navigator.maxTouchPoints || 0) > 1
}

/** Misma heurística que app/auth/native_client.py (UA de fetch en el WebView). */
function nativeKindFromUserAgent() {
  if (typeof navigator === 'undefined') return null
  const ua = navigator.userAgent || ''
  if (!/CreceRankNative/i.test(ua)) return null
  if (/CreceRankNative-iOS/i.test(ua) || /iPhone|iPad|iPod/i.test(ua) || isIpadOsDevice()) return 'ios'
  if (/CreceRankNative-Android/i.test(ua) || /Android/i.test(ua)) return 'android'
  return 'macos'
}

function hasNativeWebViewBridge() {
  return typeof window !== 'undefined' && Boolean(window.ReactNativeWebView)
}

/** @returns {'macos-app'|'ios-app'|'android-app'|null} */
export function getNativeClientHeader() {
  if (typeof window === 'undefined') return null
  if (isIosApp()) return 'ios-app'
  const fromUa = nativeKindFromUserAgent()
  if (fromUa === 'ios') return 'ios-app'
  if (fromUa === 'android') return 'android-app'
  if (fromUa === 'macos') return 'macos-app'
  if (isAndroidApp()) return 'android-app'
  if (isMacosApp()) return 'macos-app'
  return null
}

/**
 * Arranque SPA. La shell nativa puede marcar el entorno con:
 * - query ?crece_native=macos|ios|android (persistido y limpiado de la URL)
 * - userAgent CreceRankNative / CreceRankNative-iOS / CreceRankNative-Android
 * - window.__CRECE_NATIVE_APP__ = 'macos'|'ios'|'android'
 */
export function initNativeAppDetection() {
  if (typeof window === 'undefined') return
  try {
    const params = new URLSearchParams(window.location.search)
    const native = params.get('crece_native')
    if (native === 'macos' || native === 'ios' || native === 'android') {
      writeStorage(NATIVE_APP_STORAGE_KEY, native)
      if (native === 'macos') writeStorage(MACOS_APP_STORAGE_KEY, '1')
      else removeStorage(MACOS_APP_STORAGE_KEY)
      window.__CRECE_NATIVE_APP__ = native
      if (native === 'macos') window.__CRECE_MACOS_APP__ = true
      params.delete('crece_native')
      const qs = params.toString()
      window.history.replaceState(null, '', `${window.location.pathname}${qs ? `?${qs}` : ''}${window.location.hash}`)
    }
  } catch {
    /* sessionStorage / history no disponible */
  }
  applyNativeDocumentClasses()
}

/** Clases en <html> para estilos solo en app nativa (p. ej. safe area iOS). */
function applyNativeDocumentClasses() {
  const root = document.documentElement
  if (isIosApp()) root.classList.add('cr-native-ios')
  if (isNativeApp()) root.classList.add('cr-native-app')
}

/** @deprecated use initNativeAppDetection */
export const initMacosAppDetection = initNativeAppDetection

function readStoredNativeKind() {
  const v = readStorage(NATIVE_APP_STORAGE_KEY)
  if (v === 'macos' || v === 'ios' || v === 'android') return v
  if (readStorage(MACOS_APP_STORAGE_KEY) === '1') return 'macos'
  const params = new URLSearchParams(typeof window !== 'undefined' ? window.location.search : '')
  const q = params.get('crece_native')
  if (q === 'macos' || q === 'ios' || q === 'android') return q
  return null
}

export function isMacosApp() {
  if (typeof window === 'undefined') return false
  if (isIosApp()) return false
  const injected = window.__CRECE_NATIVE_APP__ || window.__CRECE_MACOS_APP__
  if (injected === 'macos' || injected === true) return true
  if (readStoredNativeKind() === 'macos') return true
  return nativeKindFromUserAgent() === 'macos'
}

export function isAndroidApp() {
  if (typeof window === 'undefined') return false
  if (window.__CRECE_NATIVE_APP__ === 'android') return true
  if (readStoredNativeKind() === 'android') return true
  return nativeKindFromUserAgent() === 'android'
}

/** Shell iOS con StoreKit. Los builds viejos no marcan esta bandera y siguen gratis. */
export function isAppleIapApp() {
  if (typeof window === 'undefined') return false
  if (window.__CRECE_APPLE_IAP__ !== true) return false
  return isIosApp()
}

export function isIosApp() {
  if (typeof window === 'undefined') return false
  if (window.__CRECE_NATIVE_APP__ === 'ios') return true
  if (readStoredNativeKind() === 'ios') return true
  if (nativeKindFromUserAgent() === 'ios') return true
  if (hasNativeWebViewBridge() && (isIpadOsDevice() || /iPhone|iPod/i.test(navigator.userAgent || ''))) {
    return true
  }
  return false
}

export function isNativeApp() {
  return isMacosApp() || isIosApp() || isAndroidApp()
}

export function getWebBillingUrl() {
  return `${WEB_BILLING_ORIGIN}/perfil?tab=pagos`
}

export function openExternalUrl(url) {
  if (typeof window === 'undefined' || !url) return
  if (isIosApp()) return
  const bridge = window.ReactNativeWebView
  if (isNativeApp() && bridge?.postMessage) {
    bridge.postMessage(JSON.stringify({ type: 'openExternal', url }))
    return
  }
  window.open(url, '_blank', 'noopener,noreferrer')
}

/**
 * Términos y privacidad. En la shell nativa (también iOS) se abren en el navegador del sistema:
 * cargarlos dentro del WebView deja al usuario sin forma de volver.
 */
export function openLegalUrl(url) {
  if (typeof window === 'undefined' || !url) return
  const bridge = window.ReactNativeWebView
  if (bridge?.postMessage) {
    bridge.postMessage(JSON.stringify({ type: 'openExternal', url }))
    return
  }
  window.open(url, '_blank', 'noopener,noreferrer')
}

export function openWebBilling() {
  if (isIosApp()) return
  openExternalUrl(getWebBillingUrl())
}
