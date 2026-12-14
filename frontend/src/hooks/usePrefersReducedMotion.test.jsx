// @vitest-environment jsdom

import assert from 'node:assert/strict'
import { act, renderHook } from '@testing-library/react'
import { afterEach, describe, it, vi } from 'vitest'

import { usePrefersReducedMotion } from './usePrefersReducedMotion.js'

function installMatchMedia(initialMatches) {
  let matches = initialMatches
  let listener
  const mediaQuery = {
    get matches() {
      return matches
    },
    addEventListener: vi.fn((_event, callback) => {
      listener = callback
    }),
    removeEventListener: vi.fn(),
  }
  vi.stubGlobal('matchMedia', vi.fn(() => mediaQuery))
  return {
    mediaQuery,
    change(next) {
      matches = next
      listener?.({ matches: next })
    },
  }
}

describe('usePrefersReducedMotion', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('reads the media query, reacts to changes, and removes its listener', () => {
    const query = installMatchMedia(true)
    const { result, unmount } = renderHook(() => usePrefersReducedMotion())

    assert.equal(result.current, true)
    assert.deepEqual(window.matchMedia.mock.calls[0], ['(prefers-reduced-motion: reduce)'])

    act(() => query.change(false))
    assert.equal(result.current, false)

    unmount()
    assert.equal(query.mediaQuery.removeEventListener.mock.calls.length, 1)
  })

  it('falls back to false when the initial browser query throws', () => {
    const workingQuery = installMatchMedia(false)
    window.matchMedia
      .mockImplementationOnce(() => {
        throw new Error('unsupported')
      })
      .mockImplementation(() => workingQuery.mediaQuery)

    const { result } = renderHook(() => usePrefersReducedMotion())
    assert.equal(result.current, false)
  })
})
