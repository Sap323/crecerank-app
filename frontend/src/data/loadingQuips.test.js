import assert from 'node:assert/strict'
import { describe, it } from 'vitest'

import { LOADING_QUIPS } from './loadingQuips.js'

describe('LOADING_QUIPS', () => {
  it('provides a varied, non-empty set suitable for rotation', () => {
    assert.ok(LOADING_QUIPS.length >= 20)
    assert.equal(new Set(LOADING_QUIPS).size, LOADING_QUIPS.length)
    assert.ok(LOADING_QUIPS.every((quip) => typeof quip === 'string' && quip.trim().length > 10))
  })
})
