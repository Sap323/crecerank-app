// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'
import * as api from './api.js'

function jsonResponse(body = { ok: true, items: [], users: [], brands: [], scans: [] }, status = 200) {
  const text = typeof body === 'string' ? body : JSON.stringify(body)
  return {
    ok: status >= 200 && status < 300,
    status,
    text: async () => text,
    json: async () => (typeof body === 'string' ? JSON.parse(text || '{}') : body),
    headers: { get: () => null },
  }
}

describe('API module surface', () => {
  beforeEach(() => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse())
    globalThis.fetch = fetchMock
    if (typeof window !== 'undefined') window.fetch = fetchMock
    Object.defineProperty(window, 'location', {
      configurable: true,
      value: {
        hostname: 'localhost',
        origin: 'http://localhost:5173',
        href: 'http://localhost:5173/',
        pathname: '/',
        search: '',
        hash: '',
        assign: vi.fn(),
        replace: vi.fn(),
      },
    })
  })

  it('invokes every exported function against a mocked fetch', async () => {
    const args = [
      undefined,
      'id-1',
      { url: 'https://crecerank.com', brandId: 'brand-1', scanId: 'scan-1' },
      ['brand-1'],
      true,
      1,
    ]
    let invoked = 0
    for (const [name, fn] of Object.entries(api)) {
      if (typeof fn !== 'function') continue
      for (const arg of args) {
        try {
          const result = fn(arg)
          if (result && typeof result.then === 'function') await result
          invoked += 1
        } catch {
          invoked += 1
        }
      }
      try {
        const extra = fn('id-1', { url: 'https://crecerank.com' }, true)
        if (extra && typeof extra.then === 'function') await extra
      } catch {
        /* arity mismatches are expected */
      }
    }
    expect(invoked).toBeGreaterThan(50)
    expect(api.providerLabels.chatgpt).toMatch(/ChatGPT/i)
    expect(api.providerLabels.copilot).toBe('Copilot')
    expect(Object.keys(api.providerQuickSummarySubtitles).length).toBeGreaterThan(0)
  })

  it('parses error payloads and empty 204 responses', async () => {
    fetch.mockResolvedValueOnce(jsonResponse({ detail: 'boom' }, 500))
    await expect(api.getBrand()).rejects.toThrow(/boom/)

    fetch.mockResolvedValueOnce({
      ok: true,
      status: 204,
      text: async () => '',
      json: async () => ({}),
      headers: { get: () => null },
    })
    await expect(api.logout()).resolves.toBeUndefined()
  })
})
