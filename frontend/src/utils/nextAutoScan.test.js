import assert from 'node:assert/strict'
import { describe, test } from 'vitest'

import {
  inventNextAutoScanIso,
  resolveNextAutoScanIso,
  userEligibleForWeeklyAutoScan,
  zonedWallTimeToUtc,
} from './nextAutoScan.js'

describe('next auto scan countdown', () => {
  test('treats starter, pro, admin and trial as eligible', () => {
    assert.equal(userEligibleForWeeklyAutoScan({ plan: 'inicial' }), true)
    assert.equal(userEligibleForWeeklyAutoScan({ plan: 'profesional' }), true)
    assert.equal(userEligibleForWeeklyAutoScan({ plan: 'agencia' }), true)
    assert.equal(userEligibleForWeeklyAutoScan({ plan: 'admin' }), true)
    assert.equal(userEligibleForWeeklyAutoScan({ plan: 'prueba' }), true)
    assert.equal(userEligibleForWeeklyAutoScan({ plan: 'equipo' }), false)
    assert.equal(userEligibleForWeeklyAutoScan({ plan: 'cortesia' }), false)
  })

  test('invents the next Saturday 01:00 Uruguay window after a Friday afternoon', () => {
    const fridayUy = zonedWallTimeToUtc(2026, 10, 16, 15, 0)
    const iso = inventNextAutoScanIso(fridayUy)
    assert.equal(iso, zonedWallTimeToUtc(2026, 10, 17, 1, 0).toISOString())
  })

  test('invents Sunday 01:00 Uruguay after Saturday night has passed', () => {
    const saturdayAfterCron = zonedWallTimeToUtc(2026, 10, 17, 23, 30)
    const iso = inventNextAutoScanIso(saturdayAfterCron)
    assert.equal(iso, zonedWallTimeToUtc(2026, 10, 18, 1, 0).toISOString())
  })

  test('uses the API ISO when present and invents for eligible users otherwise', () => {
    assert.equal(
      resolveNextAutoScanIso('2026-09-01T05:00:00.000Z', { plan: 'profesional' }),
      '2026-09-01T05:00:00.000Z',
    )
    assert.equal(resolveNextAutoScanIso(null, { plan: 'equipo' }), null)
    const invented = resolveNextAutoScanIso(null, { plan: 'inicial' }, zonedWallTimeToUtc(2026, 10, 16, 15, 0))
    assert.equal(invented, zonedWallTimeToUtc(2026, 10, 17, 1, 0).toISOString())
  })
})
