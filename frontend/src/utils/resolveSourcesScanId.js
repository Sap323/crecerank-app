import { readScanBundle } from './scanBundleCache.js'

/**
 * scan_id para GET /dashboard/sources sin esperar a que termine GET /dashboard/panel.
 * Evita undefined → null → id (varias peticiones duplicadas al mismo payload).
 */
export function resolveSourcesScanId(selectedScanId, panelData, panelLoading, providerCacheKey = '__all__') {
  if (selectedScanId) return selectedScanId
  const fromLivePanel = panelData?.scan_id
  if (fromLivePanel) return fromLivePanel

  const bundle =
    readScanBundle(selectedScanId, providerCacheKey) ?? readScanBundle(null, providerCacheKey)
  const fromCachedSources = bundle?.sources?.scan_id
  if (fromCachedSources) return fromCachedSources

  // No usar panel cacheado mientras el panel refresca: puede ser el scan anterior.
  if (!panelLoading) {
    const fromCachedPanel = bundle?.panel?.scan_id
    if (fromCachedPanel) return fromCachedPanel
  }

  return panelLoading ? undefined : null
}
