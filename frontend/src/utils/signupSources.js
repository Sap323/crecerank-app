const EMPTY = new Set(['', '(none)', '(not set)', '(direct)', '(data not available)', '(other)', 'null', 'undefined'])

const INTERNAL_SOURCES = new Set(['crecerank', 'crecerank.com', 'www.crecerank.com', 'app.crecerank.com'])
const INTERNAL_HOSTS = new Set(['crecerank.com', 'app.crecerank.com', 'localhost', '127.0.0.1'])

const META_SOURCES = new Set([
  'facebook',
  'facebook.com',
  'fb',
  'fb.com',
  'ig',
  'instagram',
  'instagram.com',
  'meta',
  'an',
  'messenger',
])
const META_HOSTS = new Set([
  'facebook.com',
  'l.facebook.com',
  'm.facebook.com',
  'lm.facebook.com',
  'instagram.com',
  'l.instagram.com',
  'm.instagram.com',
])
const PAID_MEDIUMS = new Set(['cpc', 'ppc', 'paid', 'paid_social', 'paidsocial', 'paid-social', 'cpm', 'cpv'])

const GA4_CHANNEL_TO_ID = {
  'Paid Search': 'google_ads',
  'Paid Social': 'meta_ads',
  'Organic Search': 'organic_search',
  'Organic Social': 'organic_social',
  Direct: 'direct',
  Referral: 'referral',
  Email: 'email',
  Display: 'display',
  'Cross-network': 'cross_network',
  'Organic Video': 'organic_video',
  Unassigned: 'unassigned',
}

export const CHANNEL_LABELS = {
  google_ads: 'Google Ads',
  meta_ads: 'Meta Ads',
  organic_search: 'Búsqueda orgánica',
  organic_social: 'Redes orgánicas',
  email: 'Email',
  direct: 'Directo',
  referral: 'Referido',
  sitio_web: 'Sitio web',
  display: 'Display',
  cross_network: 'Demand Gen',
  organic_video: 'Video orgánico',
  unassigned: 'Sin asignar',
  other: 'Otros',
}

export function cleanAttr(value) {
  const text = String(value || '').trim()
  if (!text || EMPTY.has(text.toLowerCase())) return ''
  return text
}

export function sourceMediumKey(source, medium) {
  const s = cleanAttr(source).toLowerCase() || '(direct)'
  const m = cleanAttr(medium).toLowerCase() || (s === '(direct)' ? '(none)' : '')
  return `${s}\t${m}`
}

function hostFromReferrer(ref) {
  const raw = cleanAttr(ref)
  if (!raw) return ''
  try {
    const url = raw.includes('://') ? new URL(raw) : new URL(`https://${raw}`)
    return url.hostname.replace(/^www\./, '')
  } catch {
    return raw.replace(/^https?:\/\//i, '').replace(/^www\./, '').split('/')[0] || ''
  }
}

export function isInternalSource(source) {
  const s = cleanAttr(source).toLowerCase().replace(/^www\./, '')
  return !s ? false : INTERNAL_SOURCES.has(s)
}

export function isInternalHost(host) {
  const h = cleanAttr(host).toLowerCase().replace(/^www\./, '')
  return !h ? false : INTERNAL_HOSTS.has(h)
}

function metaSource(source, host) {
  const s = cleanAttr(source).toLowerCase().replace(/^www\./, '')
  const h = cleanAttr(host).toLowerCase().replace(/^www\./, '')
  return META_SOURCES.has(s) || META_HOSTS.has(h)
}

export function classifyChannel({ source, medium, referrer } = {}) {
  const s = cleanAttr(source).toLowerCase().replace(/^www\./, '')
  const m = cleanAttr(medium).toLowerCase()
  const host = hostFromReferrer(referrer)
  if (s === 'sitio_web') return 'sitio_web'
  if (s.includes('googleads') || s === 'google_ads' || (s.includes('google') && PAID_MEDIUMS.has(m))) return 'google_ads'
  if (metaSource(s, host) && (PAID_MEDIUMS.has(m) || m === 'social')) return 'meta_ads'
  if (host.startsWith('l.facebook.') || host.startsWith('lm.facebook.') || host.startsWith('l.instagram.')) return 'meta_ads'
  if (m === 'email' || s.includes('_mail') || s === 'mailerlite' || s.endsWith('_email')) return 'email'
  if ((s === 'google' || s === 'google.com' || host === 'google.com') && (m === 'organic' || m === 'referral' || !m)) {
    return 'organic_search'
  }
  if (metaSource(s, host)) return 'organic_social'
  if (isInternalSource(s) || isInternalHost(host)) return 'sitio_web'
  if (!s) return 'direct'
  if (m === 'referral' || host) return 'referral'
  return 'other'
}

export function mapGa4Channel(name) {
  const raw = String(name || '').trim()
  return GA4_CHANNEL_TO_ID[raw] || 'other'
}

export function prettySource(source, medium) {
  return CHANNEL_LABELS[classifyChannel({ source, medium })] || CHANNEL_LABELS.other
}

function pickAcquisition(user, posthog) {
  const db = { source: user.utm_source, medium: user.utm_medium, campaign: user.utm_campaign, from: 'bd' }
  const ph = { source: posthog?.source, medium: posthog?.medium, campaign: posthog?.campaign, from: 'posthog' }
  const external = [db, ph].find((item) => cleanAttr(item.source) && !isInternalSource(item.source))
  if (external) {
    return {
      source: cleanAttr(external.source),
      medium: cleanAttr(external.medium),
      campaign: cleanAttr(external.campaign),
      origin: external.from,
    }
  }
  const host = hostFromReferrer(user.referrer) || cleanAttr(posthog?.referring_domain)
  if (host && !isInternalHost(host)) {
    return { source: host, medium: 'referral', campaign: '', origin: cleanAttr(user.referrer) ? 'referrer' : 'posthog' }
  }
  if (cleanAttr(db.source) || cleanAttr(ph.source) || isInternalHost(host)) {
    return { source: 'sitio_web', medium: 'web', campaign: '', origin: cleanAttr(db.source) ? 'bd' : 'referrer' }
  }
  return { source: '', medium: '', campaign: '', origin: 'sin_dato' }
}

export function attributeSignup(user, posthog) {
  const picked = pickAcquisition(user, posthog)
  return {
    email: user.email,
    name: user.name,
    createdAt: user.created_at,
    source: picked.source,
    medium: picked.medium,
    campaign: picked.campaign,
    origin: picked.origin,
    channel: classifyChannel({
      source: picked.source,
      medium: picked.medium,
      referrer: picked.origin === 'referrer' ? user.referrer || posthog?.referring_domain : '',
    }),
  }
}

function addCount(counts, channel, patch) {
  const prev = counts.get(channel) || { channel, signups: 0, ga4Sessions: 0, ga4Leads: 0 }
  counts.set(channel, {
    ...prev,
    signups: prev.signups + (patch.signups || 0),
    ga4Sessions: prev.ga4Sessions + (patch.ga4Sessions || 0),
    ga4Leads: prev.ga4Leads + (patch.ga4Leads || 0),
  })
}

export function buildSignupSources(users, posthogRows = [], ga4 = [], ga4Channels = []) {
  const phByEmail = new Map((posthogRows || []).map((row) => [String(row.email || '').trim().toLowerCase(), row]))
  const rows = (users || []).map((user) =>
    attributeSignup(user, phByEmail.get(String(user.email || '').trim().toLowerCase())),
  )
  const counts = new Map()
  for (const row of rows) addCount(counts, row.channel, { signups: 1 })
  if ((ga4Channels || []).length) {
    for (const item of ga4Channels) {
      addCount(counts, mapGa4Channel(item.channel), {
        ga4Sessions: Number(item.sessions) || 0,
        ga4Leads: Number(item.leads) || 0,
      })
    }
  } else {
    for (const item of ga4 || []) {
      addCount(counts, classifyChannel(item), {
        ga4Sessions: Number(item.sessions) || 0,
        ga4Leads: Number(item.leads) || 0,
      })
    }
  }
  const summary = [...counts.values()]
    .filter((row) => row.signups || row.ga4Sessions || row.ga4Leads)
    .map((row) => ({ ...row, label: CHANNEL_LABELS[row.channel] || CHANNEL_LABELS.other }))
    .sort((a, b) => b.signups - a.signups || b.ga4Sessions - a.ga4Sessions)
  return { rows, summary }
}
