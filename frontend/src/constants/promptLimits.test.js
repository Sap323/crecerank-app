import assert from 'node:assert/strict'
import { describe, it } from 'vitest'

import { ANALYSIS_PROMPT_MAX_LEN, ANALYSIS_PROMPT_MIN_LEN } from './promptLimits.js'

describe('analysis prompt limits', () => {
  it('exports the backend-compatible inclusive boundaries', () => {
    assert.equal(ANALYSIS_PROMPT_MIN_LEN, 10)
    assert.equal(ANALYSIS_PROMPT_MAX_LEN, 300)
    assert.ok(ANALYSIS_PROMPT_MIN_LEN < ANALYSIS_PROMPT_MAX_LEN)
  })
})
