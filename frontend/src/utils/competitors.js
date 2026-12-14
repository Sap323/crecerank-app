import { normalizeHostnameForFavicon } from './faviconUrl.js'

/** Dominio desde URL de marca (favicon competidores). */
export function domainFromBrandUrl(url) {
  if (!url || typeof url !== 'string') return null
  try {
    const u = new URL(url.startsWith('http') ? url : `https://${url}`)
    return u.hostname.replace(/^www\./i, '') || null
  } catch {
    return null
  }
}

/** Si el nombre del competidor ya es un dominio (p. ej. academia.com.ar). */
function domainFromCompetitorName(name) {
  const raw = (name || '').trim()
  if (!raw || /\s/.test(raw)) return null
  if (/^[a-z0-9][a-z0-9.-]*\.[a-z]{2,}(?:\.[a-z]{2,})?$/i.test(raw)) {
    return normalizeHostnameForFavicon(raw) || null
  }
  return null
}

/**
 * Filas de tabla competidores (misma lógica que Dashboard).
 * @param {'visibility'} sortBy
 */
export function buildCompetitorRows(data, sortBy, sortDesc) {
  const raw = data?.competitors
  const ownDomain = domainFromBrandUrl(data?.brand_url || data?.summary?.brand_url)
  const ownLabel = data?.brand_display_name || 'Tu marca'
  if (!raw?.length && data?.visibility_pct == null) return []
  const list = (
    raw?.length
      ? raw
      : [
          {
            name: ownLabel,
            visibility_pct: data?.visibility_pct ?? null,
            avg_position: null,
            is_own_brand: true,
          },
        ]
  ).map((c) => ({
    name: c.name,
    visibility_pct: c.visibility_pct ?? null,
    avg_position: c.avg_position ?? null,
    domain_rating: c.domain_rating != null && !Number.isNaN(Number(c.domain_rating)) ? Number(c.domain_rating) : null,
    is_own_brand: Boolean(c.is_own_brand),
    domain:
      normalizeHostnameForFavicon(
        c.domain ||
          domainFromCompetitorName(c.name) ||
          (c.is_own_brand ? ownDomain : null) ||
          (c.name === 'Tu marca' ? ownDomain : null),
      ) || null,
  }))
  const seenDomains = new Set()
  const deduped = list.map((row) => {
    if (!row.domain || row.is_own_brand) return row
    if (seenDomains.has(row.domain)) return { ...row, domain: null }
    seenDomains.add(row.domain)
    return row
  })
  const sorted = [...deduped].sort((a, b) => {
    const va = a.visibility_pct != null ? a.visibility_pct : -1
    const vb = b.visibility_pct != null ? b.visibility_pct : -1
    if (sortBy !== 'visibility') return 0
    return sortDesc ? vb - va : va - vb
  })
  return sorted.map((r, i) => ({ ...r, rank: i + 1, key: `${r.name}-${i}` }))
}
