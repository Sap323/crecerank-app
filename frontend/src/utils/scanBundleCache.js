import { getActivePromptSet, invalidateSourcesRecentCache } from '../api.js'

/**
 * Caché en memoria del bundle panel + fuentes + prompts raw por scan_id y filtro LLM.
 * Al cambiar de LLM, cada combinación conserva su propio snapshot para mostrar al instante.
 */

const bundles = new Map()

function scanCacheKey(scanId) {
  return scanId == null || String(scanId).trim() === '' ? '__latest__' : String(scanId).trim()
}

function bundleCacheKey(scanId, providerCacheKey = '__all__') {
  const sid = scanCacheKey(scanId)
  const pk = providerCacheKey == null || String(providerCacheKey).trim() === '' ? '__all__' : String(providerCacheKey).trim()
  return `${sid}|${pk}|${getActivePromptSet()}`
}

/**
 * @param {string|null|undefined} scanId
 * @param {string} [providerCacheKey='__all__']
 * @returns {{ panel?: unknown, sources?: unknown, promptsRaw?: unknown } | null}
 */
export function readScanBundle(scanId, providerCacheKey = '__all__') {
  return bundles.get(bundleCacheKey(scanId, providerCacheKey)) ?? null
}

/**
 * @param {string|null|undefined} scanId
 * @param {{ panel?: unknown, sources?: unknown, promptsRaw?: unknown }} patch
 * @param {string} [providerCacheKey='__all__']
 */
export function writeScanBundlePatch(scanId, patch, providerCacheKey = '__all__') {
  const k = bundleCacheKey(scanId, providerCacheKey)
  const prev = bundles.get(k) || {}
  bundles.set(k, { ...prev, ...patch })
}

export function invalidateScanBundle() {
  bundles.clear()
}

if (typeof window !== 'undefined') {
  window.addEventListener('crece-brand-config-changed', () => {
    invalidateScanBundle()
    invalidateSourcesRecentCache()
  })
}
