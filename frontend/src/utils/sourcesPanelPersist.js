/**
 * Persistencia de GET /dashboard/sources entre recargas de pestaña (sessionStorage).
 * Complementa scanBundleCache (solo memoria de la sesión SPA).
 */

const KEY_PREFIX = 'crece-sources-v1:'

function scanCacheKey(scanId) {
  const sid = scanId == null || String(scanId).trim() === '' ? '__latest__' : String(scanId).trim()
  return sid
}

function storageKey(scanId, providerCacheKey = '__all__') {
  const pk = providerCacheKey == null || String(providerCacheKey).trim() === '' ? '__all__' : String(providerCacheKey).trim()
  return `${KEY_PREFIX}${scanCacheKey(scanId)}|${pk}`
}

/**
 * @param {string|null|undefined} scanId
 * @param {string|null|undefined} cacheToken
 * @param {string} [providerCacheKey='__all__']
 * @returns {object|null}
 */
export function readPersistedSources(scanId, cacheToken = null, providerCacheKey = '__all__') {
  if (typeof window === 'undefined') return null
  try {
    const raw = sessionStorage.getItem(storageKey(scanId, providerCacheKey))
    if (!raw) return null
    const parsed = JSON.parse(raw)
    const token = cacheToken == null ? null : String(cacheToken).trim()
    if (token && parsed?.cacheToken && parsed.cacheToken !== token) return null
    return parsed?.data ?? null
  } catch {
    return null
  }
}

/**
 * @param {string|null|undefined} scanId
 * @param {string|null|undefined} cacheToken
 * @param {object} data
 * @param {string} [providerCacheKey='__all__']
 */
export function writePersistedSources(scanId, cacheToken, data, providerCacheKey = '__all__') {
  if (typeof window === 'undefined' || !data) return
  try {
    sessionStorage.setItem(
      storageKey(scanId, providerCacheKey),
      JSON.stringify({
        cacheToken: cacheToken == null ? null : String(cacheToken).trim(),
        data,
        savedAt: Date.now(),
      }),
    )
  } catch {
    /* quota / private mode */
  }
}

export function clearPersistedSources(scanId = null, providerCacheKey = null) {
  if (typeof window === 'undefined') return
  try {
    if (scanId == null && providerCacheKey == null) {
      for (let i = sessionStorage.length - 1; i >= 0; i -= 1) {
        const k = sessionStorage.key(i)
        if (k && k.startsWith(KEY_PREFIX)) sessionStorage.removeItem(k)
      }
      return
    }
    if (providerCacheKey != null) {
      sessionStorage.removeItem(storageKey(scanId, providerCacheKey))
      return
    }
    const prefix = `${KEY_PREFIX}${scanCacheKey(scanId)}|`
    for (let i = sessionStorage.length - 1; i >= 0; i -= 1) {
      const k = sessionStorage.key(i)
      if (k && k.startsWith(prefix)) sessionStorage.removeItem(k)
    }
  } catch {
    /* ignore */
  }
}

if (typeof window !== 'undefined') {
  window.addEventListener('crece-brand-config-changed', () => clearPersistedSources())
}
