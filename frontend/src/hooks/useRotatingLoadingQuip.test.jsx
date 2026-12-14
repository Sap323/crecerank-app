// @vitest-environment jsdom

import assert from 'node:assert/strict'
import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, it, vi } from 'vitest'

import { LOADING_QUIPS } from '../data/loadingQuips.js'
import { useRotatingLoadingQuip } from './useRotatingLoadingQuip.js'

describe('useRotatingLoadingQuip', () => {
  beforeEach(() => {
    vi.useFakeTimers()
  })

  afterEach(() => {
    vi.restoreAllMocks()
    vi.useRealTimers()
  })

  it('rotates to a different random quip at the requested interval', () => {
    vi.spyOn(Math, 'random').mockReturnValueOnce(0).mockReturnValueOnce(0.5)
    const { result } = renderHook(() => useRotatingLoadingQuip(1000))

    assert.equal(result.current, LOADING_QUIPS[0])
    act(() => vi.advanceTimersByTime(1000))
    assert.equal(result.current, LOADING_QUIPS[Math.floor(LOADING_QUIPS.length * 0.5)])
  })

  it('falls back to the following quip when random selection repeatedly duplicates', () => {
    vi.spyOn(Math, 'random').mockReturnValue(0)
    const { result, unmount } = renderHook(() => useRotatingLoadingQuip(50))

    act(() => vi.advanceTimersByTime(50))
    assert.equal(result.current, LOADING_QUIPS[1])

    unmount()
    assert.equal(vi.getTimerCount(), 0)
  })
})
