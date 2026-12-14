/**
 * Enlaces a fuentes externas con UTM para atribución CreceRank.
 */
const UTM_SOURCE_VALUE = 'crecerank.com'

/**
 * Devuelve la URL con `utm_source=crecerank.com` (no duplica si ya existe igual).
 */
export function sourceUrlWithUtm(rawUrl) {
  const u = (rawUrl || '').trim()
  if (!u || u.startsWith('javascript:') || u.startsWith('#')) return u || '#'
  try {
    const url = new URL(u.startsWith('http') ? u : `https://${u}`)
    const existing = (url.searchParams.get('utm_source') || '').toLowerCase()
    if (existing === UTM_SOURCE_VALUE.toLowerCase()) {
      return url.toString()
    }
    url.searchParams.set('utm_source', UTM_SOURCE_VALUE)
    return url.toString()
  } catch {
    return u
  }
}
