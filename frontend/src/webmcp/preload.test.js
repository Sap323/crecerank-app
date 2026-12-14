import { afterEach, describe, expect, it, vi } from 'vitest'

const applyCompat = vi.hoisted(() => vi.fn())
const bootstrap = vi.hoisted(() => vi.fn())
const ensureInstalled = vi.hoisted(() => vi.fn())
const getNames = vi.hoisted(() => vi.fn())

vi.mock('./inspectorCompat.js', () => ({ applyWebMcpInspectorCompat: applyCompat }))
vi.mock('./index.js', () => ({
  bootstrapWebMcp: bootstrap,
  ensureWebMcpInstalled: ensureInstalled,
  getRegisteredToolNames: getNames,
}))

describe('WebMCP preload verification', () => {
  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('bootstraps immediately and stops verification after finding app tools', async () => {
    vi.useFakeTimers()
    const clearInterval = vi.fn(globalThis.clearInterval)
    vi.stubGlobal('window', {
      setInterval: globalThis.setInterval,
      clearInterval,
    })
    ensureInstalled.mockResolvedValue(false)
    getNames.mockResolvedValue(['external_tool', 'crecerank_navigate'])

    await import('./preload.js')
    expect(applyCompat).toHaveBeenCalledOnce()
    expect(bootstrap).toHaveBeenCalledOnce()

    await vi.advanceTimersByTimeAsync(250)
    expect(ensureInstalled).toHaveBeenCalledOnce()
    expect(getNames).toHaveBeenCalledOnce()
    expect(clearInterval).toHaveBeenCalledOnce()
  })
})
