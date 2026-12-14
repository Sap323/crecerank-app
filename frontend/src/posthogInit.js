/**
 * PostHog:
 * 1) Build: VITE_PUBLIC_POSTHOG_KEY (Vite embebe en el bundle).
 * 2) Runtime: GET /public/posthog-config → PUBLIC_POSTHOG_KEY en el servidor (mismo servicio Render que el API).
 *
 * El snippet HTML de PostHog y posthog.init() hacen lo mismo que posthog-js; la diferencia es cuándo entra la clave
 * (build vs fetch). El endpoint público evita depender solo del build de Vite.
 */

function stripQuotes(s) {
  if (s == null || s === '') return ''
  let t = String(s).trim()
  if (
    t.length >= 2 &&
    ((t[0] === '"' && t[t.length - 1] === '"') || (t[0] === "'" && t[t.length - 1] === "'"))
  ) {
    t = t.slice(1, -1).trim()
  }
  return t
}

const HOST_FIXES = {
  'https://app.posthog.com': 'https://us.i.posthog.com',
  'https://eu.posthog.com': 'https://eu.i.posthog.com',
  'https://us.posthog.com': 'https://us.i.posthog.com',
}

export function normalizePosthogApiHost(h) {
  let x = stripQuotes(h || '') || 'https://us.i.posthog.com'
  x = x.replace(/\/$/, '')
  return HOST_FIXES[x] || x
}

/** Alias: wizard / docs a veces usan otro nombre. */
export function getPosthogKey() {
  return (
    stripQuotes(import.meta.env.VITE_PUBLIC_POSTHOG_KEY) ||
    stripQuotes(import.meta.env.VITE_POSTHOG_KEY) ||
    ''
  )
}

export function getPosthogHost() {
  return normalizePosthogApiHost(
    stripQuotes(import.meta.env.VITE_PUBLIC_POSTHOG_HOST) ||
      stripQuotes(import.meta.env.VITE_POSTHOG_HOST) ||
      'https://us.i.posthog.com',
  )
}

function makePosthogLoadedCallback(source, apiHost) {
  return () => {
    if (import.meta.env.DEV) {
      console.debug('[CreceRank] PostHog listo', { source, apiHost })
    } else {
      const extra = source === 'runtime' ? ' (clave desde servidor)' : ''
      console.info(
        `[CreceRank] PostHog inicializado${extra}; si no ves eventos, revisá bloqueadores y Live events en PostHog.`,
      )
    }
  }
}

/**
 * @param {import('posthog-js').PostHog} posthog
 * @param {string} key
 * @param {string} [host]
 * @param {'build' | 'runtime'} source
 */
export function initPosthogClient(posthog, key, host, source = 'build') {
  if (!key || typeof key !== 'string') return false
  const apiHost = normalizePosthogApiHost(host)
  posthog.init(key.trim(), {
    api_host: apiHost,
    capture_pageview: false,
    capture_pageleave: true,
    persistence: 'localStorage+cookie',
    person_profiles: 'always',
    autocapture: true,
    transport: 'fetch',
    loaded: makePosthogLoadedCallback(source, apiHost),
  })
  return true
}

/**
 * @param {import('posthog-js').PostHog} posthog
 * @returns {boolean}
 */
export function initPosthog(posthog) {
  const key = getPosthogKey()
  if (!key) {
    if (import.meta.env.DEV) {
      console.info(
        '[CreceRank] PostHog: sin VITE_PUBLIC_POSTHOG_KEY en build; se intentará /public/posthog-config en producción.',
      )
    }
    return false
  }
  return initPosthogClient(posthog, key, getPosthogHost(), 'build')
}

/**
 * Misma clave phc_ que en el snippet de PostHog, servida por el backend (PUBLIC_POSTHOG_KEY en Render).
 * @param {import('posthog-js').PostHog} posthog
 * @returns {Promise<boolean>}
 */
export async function tryInitPosthogFromServer(posthog) {
  try {
    const r = await fetch('/public/posthog-config', { credentials: 'same-origin' })
    if (!r.ok) return false
    const j = await r.json()
    const key = typeof j.key === 'string' ? j.key.trim() : ''
    if (!key) return false
    const host = typeof j.host === 'string' ? j.host.trim() : ''
    return initPosthogClient(posthog, key, host || undefined, 'runtime')
  } catch {
    return false
  }
}
