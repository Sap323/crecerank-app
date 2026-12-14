import assert from 'node:assert/strict'
import { describe, it } from 'vitest'
import { estimatedScanMinutes, scanLlmCountForBrand, scanLlmCountForPlan } from './scanEstimates.js'

describe('scanEstimates', () => {
  it('counts LLMs by plan', () => {
    assert.equal(scanLlmCountForPlan({ plan: 'inicial' }), 3)
    assert.equal(scanLlmCountForPlan({ plan: 'profesional' }), 5)
    assert.equal(scanLlmCountForPlan({ plan: 'agencia' }), 5)
    assert.equal(scanLlmCountForPlan({ plan: 'admin', is_admin_plan: true }), 7)
  })

  it('uses configured analysis_providers when set', () => {
    assert.equal(scanLlmCountForBrand({ plan: 'admin', analysis_providers: ['chatgpt'] }), 1)
    assert.equal(
      scanLlmCountForBrand({ plan: 'admin', analysis_providers: ['chatgpt', 'claude'] }),
      2,
    )
  })

  it('returns 0 for admin without scan_llm_configured', () => {
    assert.equal(
      scanLlmCountForBrand({ plan: 'admin', is_admin_plan: true, scan_llm_configured: false }),
      0,
    )
  })

  it('estimates minutes from prompt count', () => {
    assert.equal(estimatedScanMinutes(1), 5)
    assert.equal(estimatedScanMinutes(2), 10)
    assert.equal(estimatedScanMinutes(3), 15)
    assert.equal(estimatedScanMinutes(20), 100)
    assert.equal(estimatedScanMinutes(25), 100)
  })
})
