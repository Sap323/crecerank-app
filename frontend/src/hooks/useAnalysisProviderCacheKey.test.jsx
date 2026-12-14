// @vitest-environment jsdom

import assert from 'node:assert/strict'
import { renderHook } from '@testing-library/react'
import { beforeEach, describe, it, vi } from 'vitest'

const mocks = vi.hoisted(() => ({
  context: { viewProviders: [], activeBrandId: null },
  readStoredViewProviders: vi.fn(),
}))

vi.mock('../context/AnalysisProviderContext.jsx', () => ({
  useAnalysisProvider: () => mocks.context,
}))
vi.mock('../utils/analysisViewProvidersStorage.js', () => ({
  readStoredViewProviders: mocks.readStoredViewProviders,
}))

import {
  useAnalysisProviderCacheKey,
  useEffectiveViewProviders,
} from './useAnalysisProviderCacheKey.js'

describe('analysis provider view hooks', () => {
  beforeEach(() => {
    mocks.context = { viewProviders: [], activeBrandId: null }
    mocks.readStoredViewProviders.mockReset()
  })

  it('uses the current view selection without consulting storage', () => {
    mocks.context = { viewProviders: ['gemini', 'chatgpt'], activeBrandId: 'brand-1' }

    const effective = renderHook(() => useEffectiveViewProviders('scan-1'))
    const cacheKey = renderHook(() => useAnalysisProviderCacheKey('scan-1'))

    assert.deepEqual(effective.result.current, ['gemini', 'chatgpt'])
    assert.equal(cacheKey.result.current, 'chatgpt+gemini')
    assert.equal(mocks.readStoredViewProviders.mock.calls.length, 0)
  })

  it('restores a scan selection for the active brand', () => {
    mocks.context = { viewProviders: [], activeBrandId: 'brand-2' }
    mocks.readStoredViewProviders.mockReturnValue(['claude'])

    const { result } = renderHook(() => useAnalysisProviderCacheKey('scan-9'))

    assert.equal(result.current, 'claude')
    assert.deepEqual(mocks.readStoredViewProviders.mock.calls[0], ['brand-2', 'scan-9'])
  })

  it('uses the all-providers key when there is no active brand', () => {
    const { result } = renderHook(() => useAnalysisProviderCacheKey())

    assert.equal(result.current, '__all__')
    assert.equal(mocks.readStoredViewProviders.mock.calls.length, 0)
  })
})
