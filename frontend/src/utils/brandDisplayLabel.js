import { hostnameFromBrandUrl } from './faviconUrl.js'

/** Misma prioridad que backend `brand_display_name` / `_primary_brand_name`. */
function titleCaseWords(value) {
  return String(value)
    .split(/\s+/)
    .filter(Boolean)
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1).toLowerCase())
    .join(' ')
}

function brandNameFromDomain(url) {
  const host = hostnameFromBrandUrl(url)
  if (!host) return ''
  const main = host.split('.')[0] || host
  return titleCaseWords(main.replace(/-/g, ' '))
}

/**
 * Etiqueta visible de marca: display_name (API) > oficial > variación > dominio legible > URL.
 * @param {object|null|undefined} brand
 */
export function brandDisplayLabel(brand) {
  if (!brand) return ''
  const fromApi = (brand.display_name && String(brand.display_name).trim()) || ''
  if (fromApi) return fromApi
  const official = (brand.official_name && String(brand.official_name).trim()) || ''
  if (official) return official
  const vars = Array.isArray(brand.variations) ? brand.variations : []
  for (const item of vars) {
    const v = (typeof item === 'string' ? item : item?.variation || '').trim()
    if (v) return v
  }
  const fromDomain = brandNameFromDomain(brand.url)
  if (fromDomain) return fromDomain
  return (brand.url || '').replace(/^https?:\/\//, '').replace(/\/$/, '')
}
