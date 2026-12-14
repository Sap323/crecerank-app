import { describe, expect, it } from 'vitest'
import {
  FAST_SCAN_CHART_BAR_MS,
  fastScanChartBarActive,
  fastScanChartBarPct,
  fastScanChartRemainingSec,
} from './fastScanChartBar.js'

describe('fastScanChartBar', () => {
  it('fills from scan start over 45 seconds and stays hidden until then', () => {
    const started = '2026-08-20T18:00:00.000Z'
    const t0 = Date.parse(started)
    expect(fastScanChartBarPct(started, t0)).toBe(0)
    expect(fastScanChartBarPct(started, t0 + 22500)).toBe(50)
    expect(fastScanChartBarPct(started, t0 + FAST_SCAN_CHART_BAR_MS)).toBe(100)
    expect(fastScanChartRemainingSec(started, t0)).toBe(45)
    expect(fastScanChartRemainingSec(started, t0 + 20000)).toBe(25)
    expect(fastScanChartRemainingSec(started, t0 + FAST_SCAN_CHART_BAR_MS)).toBe(0)
    expect(fastScanChartBarActive(true, started, t0 + 10000)).toBe(true)
    expect(fastScanChartBarActive(true, started, t0 + FAST_SCAN_CHART_BAR_MS)).toBe(false)
    expect(fastScanChartBarActive(false, started, t0)).toBe(false)
  })
})
