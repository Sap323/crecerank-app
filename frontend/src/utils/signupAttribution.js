/**
 * First-touch de adquisición. El CTA del sitio (utm_source=crecerank) y el
 * referrer de app.crecerank.com no cuentan como origen: gclid/fbclid o un UTM
 * de ads sí, y pisan el salto interno.
 */

const STORAGE_KEY = 'crece.signup.attribution.v1'
const SITE_SOURCES = new Set(['crecerank', 'crecerank.com', 'www.crecerank.com', 'app.crecerank.com'])
const SITE_HOSTS = new Set(['crecerank.com', 'app.crecerank.com', 'localhost'])

function clip(value, n) {
  const t = String(value || '').trim()
  return t ? t.slice(0, n) : ''
}

export function emptyAttribution() {
  return { source: '', medium: '', campaign: '', content: '', referrer: '' }
}

function normalize(raw) {
  const r = raw && typeof raw === 'object' ? raw : {}
  return {
    source: clip(r.source, 120),
    medium: clip(r.medium, 120),
    campaign: clip(r.campaign, 120),
    content: clip(r.content, 120),
    referrer: clip(r.referrer, 500),
  }
}

function isSiteSource(source) {
  return SITE_SOURCES.has(String(source || '').trim().toLowerCase())
}

export function mergeAttribution(existing, incoming) {
  const cur = normalize(existing)
  const next = normalize(incoming)
  const curSrc = cur.source.toLowerCase()
  const newSrc = next.source.toLowerCase()
  if (curSrc && isSiteSource(curSrc) && newSrc && !isSiteSource(newSrc)) {
    return {
      source: next.source,
      medium: next.medium || cur.medium,
      campaign: next.campaign || cur.campaign,
      content: next.content || cur.content,
      referrer: cur.referrer || next.referrer,
    }
  }
  const siteOverwrite = Boolean(curSrc) && isSiteSource(newSrc) && !isSiteSource(curSrc)
  const out = { ...cur }
  for (const key of Object.keys(out)) {
    if (out[key]) continue
    if (siteOverwrite && key !== 'referrer') continue
    if (next[key]) out[key] = next[key]
  }
  return out
}

function readStored() {
  if (typeof sessionStorage === 'undefined') return emptyAttribution()
  try {
    return normalize(JSON.parse(sessionStorage.getItem(STORAGE_KEY) || 'null'))
  } catch {
    return emptyAttribution()
  }
}

function writeStored(attrs) {
  if (typeof sessionStorage === 'undefined') return
  try {
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(normalize(attrs)))
  } catch {
    /* private mode */
  }
}

function hostFromReferrer(ref) {
  const raw = String(ref || '').trim()
  if (!raw) return ''
  try {
    const url = raw.includes('://') ? new URL(raw) : new URL(`https://${raw}`)
    return url.hostname.replace(/^www\./, '').toLowerCase()
  } catch {
    return ''
  }
}

export function attributionFromLocation(loc = typeof window !== 'undefined' ? window.location : null, referrer) {
  const params = new URLSearchParams(loc?.search || '')
  const ref =
    referrer !== undefined
      ? referrer
      : typeof document !== 'undefined'
        ? document.referrer
        : ''
  let source = params.get('utm_source') || params.get('source') || ''
  let medium = params.get('utm_medium') || params.get('medium') || ''
  const campaign = params.get('utm_campaign') || params.get('campaign') || ''
  const content = params.get('utm_content') || params.get('content') || ''
  const siteHop = !source || isSiteSource(source)
  if (siteHop && params.get('gclid')) {
    source = 'google'
    medium = 'cpc'
  } else if (siteHop && params.get('fbclid')) {
    source = 'facebook'
    medium = 'paid'
  } else if (siteHop) {
    const host = hostFromReferrer(ref)
    if (host && !SITE_HOSTS.has(host)) {
      source = host
      medium = host.endsWith('google.com') ? 'organic' : 'referral'
    }
  }
  return normalize({ source, medium, campaign, content, referrer: ref })
}

/** Captura first-touch al cargar la app. */
export function captureSignupAttribution() {
  const merged = mergeAttribution(readStored(), attributionFromLocation())
  writeStored(merged)
  return merged
}

export function getSignupAttribution() {
  return mergeAttribution(readStored(), attributionFromLocation())
}

export function attributionQuery(attrs) {
  const a = normalize(attrs)
  const params = new URLSearchParams()
  if (a.source) params.set('utm_source', a.source)
  if (a.medium) params.set('utm_medium', a.medium)
  if (a.campaign) params.set('utm_campaign', a.campaign)
  if (a.content) params.set('utm_content', a.content)
  if (a.referrer) params.set('utm_referrer', a.referrer)
  return params
}
