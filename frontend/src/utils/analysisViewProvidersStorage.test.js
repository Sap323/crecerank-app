import assert from 'node:assert/strict'
import { test } from 'vitest'
import {
  clampViewProvidersToScan,
  readStoredViewProviders,
  writeStoredViewProviders,
} from './analysisViewProvidersStorage.js'

const STORAGE_KEY = 'crece-analysis-view-providers-v1'

test('persists and restores view providers per brand and scan', () => {
  sessionStorage.removeItem(STORAGE_KEY)
  writeStoredViewProviders('brand-1', null, ['chatgpt', 'gemini'])
  assert.deepEqual(readStoredViewProviders('brand-1', null), ['chatgpt', 'gemini'])
  assert.deepEqual(readStoredViewProviders('brand-1', 'scan-a'), [])
  writeStoredViewProviders('brand-1', 'scan-a', ['claude'])
  assert.deepEqual(readStoredViewProviders('brand-1', 'scan-a'), ['claude'])
  writeStoredViewProviders('brand-1', 'scan-a', [])
  assert.deepEqual(readStoredViewProviders('brand-1', 'scan-a'), [])
})

test('clampViewProvidersToScan drops invalid and full selections', () => {
  assert.deepEqual(clampViewProvidersToScan(['chatgpt', 'claude'], ['chatgpt', 'gemini']), ['chatgpt'])
  assert.deepEqual(clampViewProvidersToScan(['chatgpt', 'gemini'], ['chatgpt', 'gemini']), [])
  assert.deepEqual(clampViewProvidersToScan([], ['chatgpt']), [])
})
