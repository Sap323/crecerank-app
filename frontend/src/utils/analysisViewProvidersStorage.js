import { normalizeAnalysisProviders } from './analysisProviderCacheKey.js'

const STORAGE_KEY = 'crece-analysis-view-providers-v1'

function scanStorageKey(scanId) {
  const sid = scanId == null ? '' : String(scanId).trim()
  return sid || '__latest__'
}

function entryKey(brandId, scanId) {
  return `${String(brandId).trim()}|${scanStorageKey(scanId)}`
}

function readMap() {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY)
    if (!raw) return {}
    const parsed = JSON.parse(raw)
    return parsed && typeof parsed === 'object' ? parsed : {}
  } catch {
    return {}
  }
}

function writeMap(map) {
  try {
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(map))
  } catch {
    /* quota / private mode */
  }
}

/** Filtro de vista del dashboard guardado para marca + scan. */
export function readStoredViewProviders(brandId, scanId) {
  if (!brandId) return []
  const list = readMap()[entryKey(brandId, scanId)]
  return normalizeAnalysisProviders(list)
}

export function writeStoredViewProviders(brandId, scanId, providers) {
  if (!brandId) return
  const map = readMap()
  const key = entryKey(brandId, scanId)
  const list = normalizeAnalysisProviders(providers)
  if (list.length === 0) {
    delete map[key]
  } else {
    map[key] = list
  }
  writeMap(map)
}

/** Ajusta el filtro guardado a los LLM presentes en el scan. */
export function clampViewProvidersToScan(viewProviders, scanProviders) {
  const scan = normalizeAnalysisProviders(scanProviders)
  if (scan.length === 0) return []
  const scanSet = new Set(scan)
  const picked = normalizeAnalysisProviders(viewProviders).filter((p) => scanSet.has(p))
  if (picked.length === 0 || picked.length >= scan.length) return []
  return picked
}
