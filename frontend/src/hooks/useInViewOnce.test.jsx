// @vitest-environment jsdom

import assert from 'node:assert/strict'
import { act, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, it, vi } from 'vitest'

import { useInViewOnce } from './useInViewOnce.js'

let observerCallback
let observerOptions
let observerInstances
const observe = vi.fn()
const disconnect = vi.fn()

function Probe(props) {
  const [ref, inView, reduced] = useInViewOnce(props)
  return <div ref={ref} data-testid="target" data-in-view={inView} data-reduced={reduced} />
}

describe('useInViewOnce', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    observerInstances = 0
    window.matchMedia = vi.fn(() => ({
      matches: false,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }))
    class MockIntersectionObserver {
      constructor(callback, options) {
        observerInstances += 1
        observerCallback = callback
        observerOptions = options
      }

      observe = observe
      disconnect = disconnect
    }
    vi.stubGlobal('IntersectionObserver', MockIntersectionObserver)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('observes the element with supplied options and stays visible once intersected', () => {
    const { unmount } = render(<Probe rootMargin="20px" threshold={0.5} />)
    const target = screen.getByTestId('target')

    assert.equal(observe.mock.calls[0][0], target)
    assert.deepEqual(observerOptions, { root: null, rootMargin: '20px', threshold: 0.5 })
    assert.equal(target.dataset.inView, 'false')

    act(() => observerCallback([{ isIntersecting: false }, { isIntersecting: true }]))
    assert.equal(target.dataset.inView, 'true')

    act(() => observerCallback([{ isIntersecting: false }]))
    assert.equal(target.dataset.inView, 'true')

    unmount()
    assert.equal(disconnect.mock.calls.length, 1)
  })

  it('becomes visible immediately without an observer for reduced motion', () => {
    window.matchMedia = vi.fn(() => ({
      matches: true,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }))

    render(<Probe />)
    const target = screen.getByTestId('target')
    assert.equal(target.dataset.inView, 'true')
    assert.equal(target.dataset.reduced, 'true')
    assert.equal(observerInstances, 0)
  })
})
