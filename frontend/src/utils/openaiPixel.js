/**
 * OpenAI Ads Measurement Pixel (mismo Pixel ID que crecerank.com / PixelYourSite).
 *
 * Solo hace dos cosas: inicializar el SDK una vez (sdk_init automático) y disparar
 * `registration_completed` cuando el backend confirmó que la cuenta se creó. El
 * `event_id` lo decide el servidor (`signup_<user_id>`), que manda el mismo evento
 * por Conversions API: OpenAI deduplica por Pixel ID + evento + event_id.
 *
 * Docs: https://developers.openai.com/ads/measurement-pixel
 */

const DEFAULT_PIXEL_ID = 'NqrsnGQP2iuqYiCjzFcBP1'
const SDK_SRC = 'https://bzrcdn.openai.com/sdk/oaiq.min.js'
const SCRIPT_ID = 'crece-oaiq-js'
const INIT_KEY = '__creceOpenAiPixelInit'
const FIRED_PREFIX = 'cr_oai_reg_fired:'
const OPPREF_COOKIE = '__oppref'
const OBREF_COOKIE = '__obref'

let resolvedPixelId = ''
const firedThisLoad = new Set()

function stripQuotes(s) {
  return String(s || '')
    .trim()
    .replace(/^['"]|['"]$/g, '')
}

export function getOpenAiPixelIdFromEnv() {
  return stripQuotes(import.meta.env.VITE_PUBLIC_OPENAI_ADS_PIXEL_ID) || ''
}

/** Cola oficial del snippet de OpenAI: `oaiq(...)` encola hasta que carga el SDK. */
function ensureOaiqStub() {
  if (typeof window === 'undefined') return null
  if (typeof window.oaiq === 'function') return window.oaiq
  const q = function () {
    q.q.push(arguments)
  }
  q.q = []
  window.oaiq = q
  return q
}

function injectSdkScript() {
  if (typeof document === 'undefined') return
  if (document.getElementById(SCRIPT_ID)) return
  const js = document.createElement('script')
  js.id = SCRIPT_ID
  js.async = true
  js.src = SDK_SRC
  const first = document.getElementsByTagName('script')[0]
  if (first?.parentNode) first.parentNode.insertBefore(js, first)
  else document.head.appendChild(js)
}

/** Inicializa el pixel una sola vez por página (no duplica `init` ni el script). */
export function initOpenAiPixel(pixelId) {
  if (typeof window === 'undefined') return false
  const id = stripQuotes(pixelId) || getOpenAiPixelIdFromEnv() || DEFAULT_PIXEL_ID
  if (!id) return false
  if (window[INIT_KEY]) {
    // Ya hay un pixel inicializado en esta página: no se duplica el init (ni con otro id).
    resolvedPixelId = window[INIT_KEY]
    return true
  }
  const oaiq = ensureOaiqStub()
  injectSdkScript()
  try {
    oaiq('init', { pixelId: id })
    window[INIT_KEY] = id
    resolvedPixelId = id
    return true
  } catch {
    return false
  }
}

function readCookieMap() {
  if (typeof document === 'undefined') return {}
  return Object.fromEntries(
    document.cookie
      .split(';')
      .map((p) => p.trim())
      .filter(Boolean)
      .map((p) => {
        const i = p.indexOf('=')
        if (i < 0) return [p, '']
        try {
          return [decodeURIComponent(p.slice(0, i)), decodeURIComponent(p.slice(i + 1))]
        } catch {
          return [p.slice(0, i), p.slice(i + 1)]
        }
      }),
  )
}

/** Cookies que escribe el pixel: `oppref` (click del anuncio) y `obref` (navegador). */
export function readOpenAiCookies() {
  const map = readCookieMap()
  return {
    oppref: String(map[OPPREF_COOKIE] || '').trim(),
    obref: String(map[OBREF_COOKIE] || '').trim(),
  }
}

function alreadyFired(eventId) {
  if (firedThisLoad.has(eventId)) return true
  if (typeof sessionStorage === 'undefined') return false
  try {
    return sessionStorage.getItem(`${FIRED_PREFIX}${eventId}`) === '1'
  } catch {
    return false
  }
}

function markFired(eventId) {
  firedThisLoad.add(eventId)
  if (typeof sessionStorage === 'undefined') return
  try {
    sessionStorage.setItem(`${FIRED_PREFIX}${eventId}`, '1')
  } catch {
    /* modo privado */
  }
}

/**
 * Dispara `registration_completed` (type `customer_action`) en el navegador.
 * Requiere el `eventId` que devolvió el backend: sin él no se dispara, porque un id
 * inventado acá no deduplicaría con el evento del servidor.
 */
export function trackRegistrationCompleted({ eventId } = {}) {
  if (typeof window === 'undefined') return false
  const eid = String(eventId || '').trim()
  if (!eid) return false
  if (alreadyFired(eid)) return false
  if (!window[INIT_KEY]) {
    initOpenAiPixel(resolvedPixelId || getOpenAiPixelIdFromEnv() || DEFAULT_PIXEL_ID)
  }
  const oaiq = typeof window.oaiq === 'function' ? window.oaiq : null
  if (!oaiq) return false
  try {
    oaiq('measure', 'registration_completed', { type: 'customer_action' }, { event_id: eid })
    markFired(eid)
    return true
  } catch {
    return false
  }
}

/** Solo para tests: limpia el estado en memoria. */
export function __resetOpenAiPixelForTests() {
  resolvedPixelId = ''
  firedThisLoad.clear()
}
