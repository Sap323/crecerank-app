import assert from 'node:assert/strict'
import { describe, test } from 'vitest'

import { harvestStatusKey } from './corpusHarvestStatus.js'

describe('harvest status label', () => {
  test('says in progress only while the worker is live', () => {
    const open = { status: 'running', tasks_total: 100, tasks_pending: 80, tasks_submitted: 0 }
    assert.equal(harvestStatusKey({ ...open, live: false }), 'paused')
    assert.equal(harvestStatusKey({ ...open, live: true }), 'running')
  })

  test('says finished when every task is done', () => {
    assert.equal(
      harvestStatusKey({
        status: 'running',
        tasks_total: 10,
        tasks_pending: 0,
        tasks_submitted: 0,
        live: false,
      }),
      'idle',
    )
  })
})
