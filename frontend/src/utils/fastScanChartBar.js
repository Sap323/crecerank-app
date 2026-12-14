export const FAST_SCAN_CHART_BAR_MS = 45000

export function fastScanChartBarPct(startedAtIso, now = Date.now(), durationMs = FAST_SCAN_CHART_BAR_MS) {
  const started = startedAtIso ? new Date(startedAtIso).getTime() : NaN
  if (Number.isNaN(started)) return 0
  return Math.min(100, Math.max(0, ((now - started) / durationMs) * 100))
}

export function fastScanChartRemainingSec(startedAtIso, now = Date.now(), durationMs = FAST_SCAN_CHART_BAR_MS) {
  const started = startedAtIso ? new Date(startedAtIso).getTime() : NaN
  if (Number.isNaN(started)) return Math.max(0, Math.ceil(durationMs / 1000))
  return Math.max(0, Math.ceil((started + durationMs - now) / 1000))
}

export function fastScanChartBarActive(scanLive, startedAtIso, now = Date.now(), durationMs = FAST_SCAN_CHART_BAR_MS) {
  if (!scanLive) return false
  return fastScanChartBarPct(startedAtIso, now, durationMs) < 100
}
