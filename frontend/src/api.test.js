// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('./utils/nativeApp.js', () => ({
  getNativeClientHeader: () => 'macos-app',
}))

import {
  adminStopImpersonating,
  createBrand,
  disconnectGa4,
  getAccessToken,
  getApiBase,
  getBackendOriginForNavigation,
  getGa4Summary,
  getPanel,
  getSources,
  listAdminUsers,
  login,
  loginEmail,
  logout,
  me,
  reportClientErrorReport,
  setAccessToken,
  startGa4OAuth,
} from './api.js'

function jsonResponse(body, status = 200) {
  const text = typeof body === 'string' ? body : JSON.stringify(body)
  return {
    ok: status >= 200 && status < 300,
    status,
    text: async () => text,
    json: async () => (typeof body === 'string' ? JSON.parse(body) : body),
  }
}

describe('API client', () => {
  const originalLocation = window.location

  beforeEach(() => {
    vi.unstubAllEnvs()
    const fetchMock = vi.fn()
    globalThis.fetch = fetchMock
    if (typeof window !== 'undefined') window.fetch = fetchMock
  })

  afterEach(() => {
    Object.defineProperty(window, 'location', {
      configurable: true,
      value: originalLocation,
    })
  })

  function stubLocation({ hostname, origin = 'http://localhost:5173', assign = vi.fn() }) {
    Object.defineProperty(window, 'location', {
      configurable: true,
      value: { hostname, origin, assign, replace: vi.fn(), href: origin, pathname: '/', search: '', hash: '' },
    })
    return { assign }
  }

  it('chooses API bases and navigation origins for local, split and unified deploys', () => {
    vi.stubEnv('VITE_API_URL', 'https://api.example.com/')
    expect(getApiBase()).toBe('https://api.example.com')

    vi.stubEnv('VITE_API_URL', '')
    stubLocation({ hostname: 'crecerank-frontend.onrender.com', origin: 'https://front.test' })
    expect(getApiBase()).toBe('https://crecerank.onrender.com')

    stubLocation({ hostname: 'app.crecerank.com', origin: 'https://app.crecerank.com' })
    expect(getApiBase()).toBe('')

    stubLocation({ hostname: 'localhost', origin: 'http://localhost:5173' })
    vi.stubEnv('VITE_BACKEND_URL', 'https://crecerank.onrender.com')
    expect(getBackendOriginForNavigation()).toBe('http://localhost:5173')
  })

  it('stores JWT fallbacks and sends native plus auth headers', async () => {
    setAccessToken('jwt-1')
    expect(getAccessToken()).toBe('jwt-1')
    fetch.mockResolvedValueOnce(jsonResponse({ email: 'owner@example.com' }))
    await expect(me()).resolves.toEqual({ email: 'owner@example.com' })
    expect(fetch.mock.calls[0][1].headers.Authorization).toBe('Bearer jwt-1')
    expect(fetch.mock.calls[0][1].headers['X-Crece-Client']).toBe('macos-app')
    setAccessToken('')
    expect(getAccessToken()).toBe('')
  })

  it('treats 401 as a signed-out session and surfaces FastAPI validation errors', async () => {
    fetch.mockResolvedValueOnce({ ok: false, status: 401, text: async () => 'nope', json: async () => ({}) })
    await expect(me()).resolves.toBeNull()

    fetch.mockResolvedValueOnce(jsonResponse({ detail: [{ msg: 'password too short' }] }, 400))
    await expect(loginEmail('a@b.com', 'x')).rejects.toThrow('password too short')
  })

  it('retries dashboard and admin routes through the /api alias after a 404', async () => {
    fetch.mockImplementation(async (url) => {
      if (String(url).includes('/api/dashboard/')) return jsonResponse({ visibility_pct: 42 })
      return jsonResponse({ detail: 'Not Found' }, 404)
    })
    await expect(getPanel('scan-1')).resolves.toEqual({ visibility_pct: 42 })
    expect(fetch.mock.calls.some(([url]) => String(url).includes('/dashboard/panel'))).toBe(true)
    expect(fetch.mock.calls.some(([url]) => String(url).includes('/api/dashboard/panel'))).toBe(true)

    fetch.mockImplementation(async (url) => jsonResponse({ users: [String(url)] }))
    await expect(listAdminUsers('ana')).resolves.toEqual({ users: ['/auth/admin/users?q=ana'] })
  })

  it('covers auth, billing-adjacent and source helpers used by the SPA', async () => {
    stubLocation({ hostname: 'localhost', origin: 'http://localhost:5173' })
    await login()
    expect(window.location.href).toBe('http://localhost:5173/auth/login')

    fetch
      .mockResolvedValueOnce(jsonResponse({ sources: [] }))
    await expect(getSources('scan-7')).resolves.toEqual({ sources: [] })

    fetch.mockResolvedValueOnce(jsonResponse({ ok: true }))
    await expect(createBrand({ url: 'https://crecerank.com' })).resolves.toEqual({ ok: true })

    fetch
      .mockResolvedValueOnce(jsonResponse({ detail: 'Not Found' }, 404))
      .mockResolvedValueOnce(jsonResponse({ sessions: 10 }))
    await expect(getGa4Summary({ startDate: '2026-01-01' })).resolves.toEqual({ sessions: 10 })

    fetch.mockResolvedValueOnce(jsonResponse({ disconnected: true }))
    await expect(disconnectGa4()).resolves.toEqual({ disconnected: true })

    fetch.mockResolvedValueOnce(jsonResponse({}))
    await expect(adminStopImpersonating()).resolves.toEqual({})

    fetch.mockResolvedValueOnce(jsonResponse({ ok: true }))
    await expect(reportClientErrorReport({ kind: 'client_error', message: 'boom' })).resolves.toEqual({ ok: true })

    fetch.mockResolvedValueOnce({
      ok: true,
      status: 204,
      text: async () => '',
      json: async () => ({}),
    })
    await logout()
  })

  it('starts GA4 OAuth with a POST that carries the access token', () => {
    stubLocation({ hostname: 'localhost', origin: 'http://localhost:5173' })
    setAccessToken('jwt-ga4')
    const submit = vi.fn()
    const originalSubmit = HTMLFormElement.prototype.submit
    HTMLFormElement.prototype.submit = submit
    try {
      startGa4OAuth()
      expect(submit).toHaveBeenCalled()
      const form = document.querySelector('form')
      expect(form).toBeTruthy()
      expect(String(form.action)).toContain('/dashboard/ga4/oauth/start')
      expect(form.querySelector('input[name="access_token"]').value).toBe('jwt-ga4')
    } finally {
      HTMLFormElement.prototype.submit = originalSubmit
      document.querySelector('form')?.remove()
      setAccessToken('')
    }
  })

  it('maps FastAPI error payloads and retries after a network drop', async () => {
    fetch.mockRejectedValueOnce(new TypeError('Failed to fetch'))
    fetch.mockRejectedValueOnce(new TypeError('Failed to fetch'))
    await expect(getPanel()).rejects.toThrow(/Sin respuesta del servidor/)

    fetch
      .mockResolvedValueOnce({
        ok: false,
        status: 500,
        text: async () => JSON.stringify({ detail: 'servidor caído' }),
      })
      .mockResolvedValueOnce({
        ok: false,
        status: 500,
        text: async () => JSON.stringify({ detail: 'servidor caído' }),
      })
    await expect(getPanel()).rejects.toThrow(/servidor caído/)

    fetch
      .mockResolvedValueOnce({
        ok: false,
        status: 422,
        text: async () => JSON.stringify({ detail: { code: 'nested' } }),
      })
      .mockResolvedValueOnce({
        ok: false,
        status: 422,
        text: async () => JSON.stringify({ detail: { code: 'nested' } }),
      })
    await expect(getPanel('scan-1', ['chatgpt'])).rejects.toThrow()
  })
})
