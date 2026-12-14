/** Orden cronológico por started_at. */
export function sortVisibilityHistoryPoints(points) {
  return [...(Array.isArray(points) ? points : [])].sort(
    (a, b) => new Date(a?.started_at || 0) - new Date(b?.started_at || 0),
  )
}

/**
 * Recorta el histórico al período inclusivo entre dos scan_id.
 * Si from/to no están en la serie, se ignoran.
 */
export function filterVisibilityHistoryByScanRange(points, fromScanId, toScanId) {
  const sorted = sortVisibilityHistoryPoints(points)
  if (!sorted.length) return sorted
  let fromIdx = 0
  let toIdx = sorted.length - 1
  if (fromScanId) {
    const i = sorted.findIndex((p) => p?.scan_id === fromScanId)
    if (i >= 0) fromIdx = i
  }
  if (toScanId) {
    const i = sorted.findIndex((p) => p?.scan_id === toScanId)
    if (i >= 0) toIdx = i
  }
  if (fromIdx > toIdx) {
    const tmp = fromIdx
    fromIdx = toIdx
    toIdx = tmp
  }
  return sorted.slice(fromIdx, toIdx + 1)
}

export function scanStartedMs(scan) {
  if (!scan?.started_at) return null
  const t = new Date(scan.started_at).getTime()
  return Number.isNaN(t) ? null : t
}

/** Opciones válidas como "desde": estrictamente anteriores al análisis "hasta". */
export function fromScanOptions(scanOptions, toScan) {
  const toMs = scanStartedMs(toScan)
  return (Array.isArray(scanOptions) ? scanOptions : []).filter((s) => {
    if (!s || s.live) return false
    if (toScan && s.scan_id === toScan.scan_id) return false
    const ms = scanStartedMs(s)
    if (toMs == null || ms == null) return true
    return ms < toMs
  })
}

export function latestCompletedScan(scanOptions) {
  const list = Array.isArray(scanOptions) ? scanOptions : []
  return list.find((s) => s && !s.live) || list[0] || null
}
