import assert from 'node:assert/strict'
import { describe, test } from 'vitest'

import {
  filterVisibilityHistoryByScanRange,
  fromScanOptions,
  latestCompletedScan,
} from './visibilityHistoryRange.js'

const points = [
  { scan_id: 'a', started_at: '2026-01-01T10:00:00Z', visibility_pct: 10 },
  { scan_id: 'b', started_at: '2026-02-01T10:00:00Z', visibility_pct: 20 },
  { scan_id: 'c', started_at: '2026-03-01T10:00:00Z', visibility_pct: 30 },
]

describe('visibility history range', () => {
  test('keeps the inclusive slice between two scans', () => {
    const sliced = filterVisibilityHistoryByScanRange(points, 'a', 'b')
    assert.deepEqual(
      sliced.map((p) => p.scan_id),
      ['a', 'b'],
    )
  })

  test('swaps from/to when the range is reversed', () => {
    const sliced = filterVisibilityHistoryByScanRange(points, 'c', 'a')
    assert.deepEqual(
      sliced.map((p) => p.scan_id),
      ['a', 'b', 'c'],
    )
  })

  test('from options are strictly older than the current scan', () => {
    const opts = fromScanOptions(
      [
        { scan_id: 'c', started_at: '2026-03-01T10:00:00Z', visibility_pct: 30 },
        { scan_id: 'b', started_at: '2026-02-01T10:00:00Z', visibility_pct: 20 },
        { scan_id: 'a', started_at: '2026-01-01T10:00:00Z', visibility_pct: 10 },
        { scan_id: 'live', started_at: '2026-03-02T10:00:00Z', live: true },
      ],
      { scan_id: 'c', started_at: '2026-03-01T10:00:00Z' },
    )
    assert.deepEqual(
      opts.map((p) => p.scan_id),
      ['b', 'a'],
    )
  })

  test('latest completed scan skips the live row', () => {
    const latest = latestCompletedScan([
      { scan_id: 'live', live: true, started_at: '2026-03-02T10:00:00Z' },
      { scan_id: 'c', started_at: '2026-03-01T10:00:00Z' },
    ])
    assert.equal(latest.scan_id, 'c')
  })
})
