/**
 * Meta Pixel (mismo ID que crecerank.com / PixelYourSite).
 * CompleteRegistration solo cuando la cuenta se crea de verdad.
 */

const DEFAULT_PIXEL_ID = '838904528468069'
const INIT_KEY = '__creceMetaPixelInit'
const FIRED_PREFIX = 'cr_meta_cr_fired:'

let resolvedPixelId = ''

function stripQuotes(s) {
  return String(s || '')
    .trim()
    .replace(/^['"]|['"]$/g, '')
}

export function getMetaPixelIdFromEnv() {
  return (
    stripQuotes(import.meta.env.VITE_PUBLIC_META_PIXEL_ID) ||
    stripQuotes(import.meta.env.VITE_META_PIXEL_ID) ||
    ''
  )
}

function ensureFbqStub() {
  if (typeof window === 'undefined') return null
  if (typeof window.fbq === 'function') return window.fbq
  const n = function () {
    // eslint-disable-next-line prefer-rest-params
    n.callMethod ? n.callMethod.apply(n, arguments) : n.queue.push(arguments)
  }
  if (!window._fbq) window._fbq = n
  n.push = n
  n.loaded = true
  n.version = '2.0'
  n.queue = []
  window.fbq = n
  return n
}

function injectFbeventsScript() {
  if (typeof document === 'undefined') return
  if (document.getElementById('facebook-jssdk')) return
  const s = document.createElement('script')
  s.id = 'facebook-jssdk'
  s.async = true
  s.src = 'https://connect.facebook.net/en_US/fbevents.js'
  const first = document.getElementsByTagName('script')[0]
  if (first?.parentNode) first.parentNode.insertBefore(s, first)
  else document.head.appendChild(s)
}

export function initMetaPixel(pixelId) {
  if (typeof window === 'undefined') return false
  const id = stripQuotes(pixelId) || getMetaPixelIdFromEnv() || DEFAULT_PIXEL_ID
  if (!id) return false
  if (window[INIT_KEY] === id) {
    resolvedPixelId = id
    return true
  }
  const fbq = ensureFbqStub()
  injectFbeventsScript()
  try {
    fbq('init', id)
    fbq('track', 'PageView')
    window[INIT_KEY] = id
    resolvedPixelId = id
    return true
  } catch {
    return false
  }
}

export async function tryInitMetaPixelFromServer() {
  if (typeof window === 'undefined') return false
  if (window[INIT_KEY]) return true
  const fromEnv = getMetaPixelIdFromEnv()
  if (fromEnv) return initMetaPixel(fromEnv)
  try {
    const r = await fetch('/public/meta-pixel-config', { credentials: 'same-origin' })
    if (!r.ok) return initMetaPixel(DEFAULT_PIXEL_ID)
    const d = await r.json()
    return initMetaPixel(d?.pixel_id || DEFAULT_PIXEL_ID)
  } catch {
    return initMetaPixel(DEFAULT_PIXEL_ID)
  }
}

export function newMetaEventId() {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return `cr_${Date.now()}_${Math.random().toString(36).slice(2, 12)}`
}

export function readMetaCookies() {
  if (typeof document === 'undefined') return { fbp: '', fbc: '' }
  const map = Object.fromEntries(
    document.cookie
      .split(';')
      .map((p) => p.trim())
      .filter(Boolean)
      .map((p) => {
        const i = p.indexOf('=')
        if (i < 0) return [p, '']
        return [decodeURIComponent(p.slice(0, i)), decodeURIComponent(p.slice(i + 1))]
      }),
  )
  return {
    fbp: map._fbp || '',
    fbc: map._fbc || '',
  }
}

function alreadyFired(eventId) {
  if (!eventId || typeof sessionStorage === 'undefined') return false
  try {
    return sessionStorage.getItem(`${FIRED_PREFIX}${eventId}`) === '1'
  } catch {
    return false
  }
}

function markFired(eventId) {
  if (!eventId || typeof sessionStorage === 'undefined') return
  try {
    sessionStorage.setItem(`${FIRED_PREFIX}${eventId}`, '1')
  } catch {
    /* ignore */
  }
}

/**
 * Dispara CompleteRegistration en el navegador (dedupe con CAPI vía eventID).
 */
export function trackCompleteRegistration({ eventId, method } = {}) {
  if (typeof window === 'undefined') return false
  const eid = (eventId || '').trim() || newMetaEventId()
  if (alreadyFired(eid)) return false
  if (!window[INIT_KEY]) {
    initMetaPixel(resolvedPixelId || getMetaPixelIdFromEnv() || DEFAULT_PIXEL_ID)
  }
  const fbq = typeof window.fbq === 'function' ? window.fbq : null
  if (!fbq) return false
  const params = { status: 'completed' }
  if (method) params.registration_method = String(method).slice(0, 64)
  try {
    fbq('track', 'CompleteRegistration', params, { eventID: eid })
    markFired(eid)
    return true
  } catch {
    return false
  }
}
