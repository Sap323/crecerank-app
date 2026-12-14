const PREFIX = 'crece.geoActionables.v1'

function key(kind, brandId) {
  return `${PREFIX}.${kind}.${String(brandId || '').trim()}`
}

export function readGeoActionablesCache(kind, brandId) {
  if (!brandId || typeof sessionStorage === 'undefined') return null
  try {
    const raw = sessionStorage.getItem(key(kind, brandId))
    if (!raw) return null
    const parsed = JSON.parse(raw)
    return parsed && typeof parsed === 'object' ? parsed : null
  } catch {
    return null
  }
}

export function writeGeoActionablesCache(kind, brandId, value) {
  if (!brandId || value == null || typeof sessionStorage === 'undefined') return
  try {
    sessionStorage.setItem(key(kind, brandId), JSON.stringify(value))
  } catch {
    /* quota / private mode */
  }
}

export function clearGeoActionablesCache(kind, brandId) {
  if (!brandId || typeof sessionStorage === 'undefined') return
  try {
    sessionStorage.removeItem(key(kind, brandId))
  } catch {
    /* ignore */
  }
}
