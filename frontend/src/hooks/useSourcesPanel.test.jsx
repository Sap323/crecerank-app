// @vitest-environment jsdom

import assert from 'node:assert/strict'
import { act, renderHook, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, it, vi } from 'vitest'

const mocks = vi.hoisted(() => ({
  getSources: vi.fn(),
  readScanBundle: vi.fn(),
  writeScanBundlePatch: vi.fn(),
  readPersistedSources: vi.fn(),
  writePersistedSources: vi.fn(),
}))

vi.mock('../api', () => ({ getSources: mocks.getSources }))
vi.mock('../utils/scanBundleCache.js', () => ({
  readScanBundle: mocks.readScanBundle,
  writeScanBundlePatch: mocks.writeScanBundlePatch,
}))
vi.mock('../utils/sourcesPanelPersist.js', () => ({
  readPersistedSources: mocks.readPersistedSources,
  writePersistedSources: mocks.writePersistedSources,
}))

import { sourcesListFromPayload, useSourcesPanel } from './useSourcesPanel.js'

describe('useSourcesPanel', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mocks.readScanBundle.mockReturnValue(null)
    mocks.readPersistedSources.mockReturnValue(null)
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('waits for a scan id before requesting sources', () => {
    const { result } = renderHook(() => useSourcesPanel(undefined))

    assert.deepEqual(result.current, { payload: null, loading: true, scanId: undefined })
    assert.equal(mocks.getSources.mock.calls.length, 0)
  })

  it('loads, caches, and persists an API payload', async () => {
    const payload = { cache_token: 'token-1', sources: [{ url: 'https://example.com' }] }
    mocks.getSources.mockResolvedValue(payload)

    const { result } = renderHook(() => useSourcesPanel(' scan-1 ', 0, 'chatgpt'))

    await waitFor(() => assert.equal(result.current.loading, false))
    assert.equal(result.current.payload, payload)
    assert.equal(result.current.scanId, ' scan-1 ')
    assert.deepEqual(mocks.getSources.mock.calls[0], [' scan-1 ', 'chatgpt'])
    assert.deepEqual(mocks.writeScanBundlePatch.mock.calls[0], [
      ' scan-1 ',
      { sources: payload },
      'chatgpt',
    ])
    assert.deepEqual(mocks.writePersistedSources.mock.calls[0], [
      ' scan-1 ',
      'token-1',
      payload,
      'chatgpt',
    ])
  })

  it('renders cached rows immediately and keeps them when revalidation fails', async () => {
    const cached = { sources: [{ url: 'https://cached.example' }] }
    mocks.readScanBundle.mockReturnValue({ sources: cached })
    mocks.getSources.mockRejectedValue(new Error('offline'))

    const { result } = renderHook(() => useSourcesPanel(null))

    assert.equal(result.current.payload, cached)
    await waitFor(() => assert.equal(result.current.loading, false))
    assert.equal(result.current.payload, cached)
    assert.deepEqual(mocks.getSources.mock.calls[0], [null, '__all__'])
  })

  it('does not poll rebuilding when the stale payload already has rows', async () => {
    vi.useFakeTimers()
    const rebuilding = {
      sources: [{ url: 'https://stale.example' }],
      sources_rebuilding: true,
    }
    mocks.getSources.mockResolvedValue(rebuilding)

    renderHook(() => useSourcesPanel('scan-stale'))
    await act(async () => {
      await Promise.resolve()
    })
    await act(async () => {
      await vi.advanceTimersByTimeAsync(8000)
    })
    assert.equal(mocks.getSources.mock.calls.length, 1)
  })

  it('polls while sources are rebuilding and applies the completed payload', async () => {
    vi.useFakeTimers()
    const rebuilding = { sources: [], sources_rebuilding: true }
    const completed = { sources: [{ id: 7 }] }
    mocks.getSources.mockResolvedValueOnce(rebuilding).mockResolvedValueOnce(completed)

    const { result } = renderHook(() => useSourcesPanel('scan-2'))
    await act(async () => {
      await Promise.resolve()
    })
    assert.equal(result.current.payload, rebuilding)

    await act(async () => {
      await vi.advanceTimersByTimeAsync(3500)
    })
    assert.equal(result.current.payload, completed)
    assert.equal(mocks.getSources.mock.calls.length, 2)
  })

  it('polls while brand mentions are pending and applies the completed payload', async () => {
    vi.useFakeTimers()
    const pending = {
      sources: [{ url: 'https://a.example' }],
      brand_mentions_pending: true,
    }
    const completed = {
      sources: [{ url: 'https://a.example', mentions_brand: true }],
      brand_mentions_pending: false,
    }
    mocks.getSources.mockResolvedValueOnce(pending).mockResolvedValueOnce(completed)

    const { result } = renderHook(() => useSourcesPanel('scan-3'))
    await act(async () => {
      await Promise.resolve()
    })
    assert.equal(result.current.payload, pending)

    await act(async () => {
      await vi.advanceTimersByTimeAsync(3500)
    })
    assert.equal(result.current.payload, completed)
    assert.equal(mocks.getSources.mock.calls.length, 2)
  })

  it('polls an empty live scan until sources appear', async () => {
    vi.useFakeTimers()
    const empty = { sources: [], brand_mentions_pending: false }
    const listed = { sources: [{ url: 'https://a.example' }] }
    mocks.getSources.mockResolvedValueOnce(empty).mockResolvedValueOnce(listed)

    const { result } = renderHook(() => useSourcesPanel('scan-4', 'scan-4:live:0'))
    await act(async () => {
      await Promise.resolve()
    })
    assert.equal(result.current.payload, empty)

    await act(async () => {
      await vi.advanceTimersByTimeAsync(3500)
    })
    assert.equal(result.current.payload, listed)
    assert.equal(mocks.getSources.mock.calls.length, 2)
  })
})

describe('sourcesListFromPayload', () => {
  it('prefers top-level sources and otherwise flattens prompt sources', () => {
    assert.deepEqual(sourcesListFromPayload({ sources: [{ id: 1 }], by_prompt: [{ sources: [{ id: 2 }] }] }), [
      { id: 1 },
    ])
    assert.deepEqual(
      sourcesListFromPayload({ by_prompt: [{ sources: [{ id: 2 }] }, {}, { sources: [{ id: 3 }] }] }),
      [{ id: 2 }, { id: 3 }],
    )
    assert.deepEqual(sourcesListFromPayload(null), [])
  })
})
