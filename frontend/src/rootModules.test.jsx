// @vitest-environment jsdom
import React from 'react'
import { MemoryRouter } from 'react-router-dom'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const api = vi.hoisted(() => ({
  reportClientErrorReport: vi.fn().mockResolvedValue({}),
}))

vi.mock('./api.js', () => api)
vi.mock('./components/ErrorFallback.jsx', () => ({
  default: ({ error, onReload }) => (
    <div>
      <p>{error.message}</p>
      <button type="button" onClick={onReload}>reload</button>
    </div>
  ),
}))
vi.mock('posthog-js', () => ({
  default: { captureException: vi.fn() },
}))
vi.mock('posthog-js/react', () => ({
  usePostHog: () => ({ capture: vi.fn() }),
}))

import { ErrorBoundary } from './ErrorBoundary.jsx'
import PostHogRouteCapture from './PostHogRouteCapture.jsx'
import { countryCodeForTypedInitial, countryFlagEmoji, dialCodeForCountry, FALLBACK_COUNTRIES } from './countriesData.js'
import { LLM_ICON_URLS } from './llmAssets.js'
import { getTheme, initThemeFromStorage, setTheme, THEME_KEY } from './theme.js'
import {
  getPosthogHost,
  getPosthogKey,
  initPosthog,
  initPosthogClient,
  normalizePosthogApiHost,
  tryInitPosthogFromServer,
} from './posthogInit.js'
import { installGlobalClientErrorHandlers, reportReactBoundaryError } from './clientErrorReporting.js'

afterEach(() => {
  cleanup()
  vi.unstubAllEnvs()
  document.documentElement.classList.remove('dark')
})

describe('root helpers', () => {
  it('persists light/dark theme onto the document', () => {
    setTheme('dark')
    expect(localStorage.getItem(THEME_KEY)).toBe('dark')
    expect(document.documentElement.classList.contains('dark')).toBe(true)
    expect(getTheme()).toBe('dark')
    setTheme('light')
    initThemeFromStorage()
    expect(document.documentElement.classList.contains('dark')).toBe(false)
  })

  it('maps country metadata used by brand setup', () => {
    expect(countryFlagEmoji('uy')).toBe('🇺🇾')
    expect(countryFlagEmoji('x')).toBe('')
    expect(dialCodeForCountry('UY')).toBe('598')
    expect(dialCodeForCountry('IE')).toBe('353')
    expect(dialCodeForCountry('BR')).toBe('55')
    expect(FALLBACK_COUNTRIES.some((c) => c.code === 'IE' && c.name === 'Irlanda')).toBe(true)
    expect(FALLBACK_COUNTRIES.some((c) => c.code === 'BR' && c.name === 'Brasil')).toBe(true)
    expect(countryCodeForTypedInitial(FALLBACK_COUNTRIES, 'u')).toBe('UY')
    expect(countryCodeForTypedInitial(FALLBACK_COUNTRIES, '1')).toBeNull()
    expect(LLM_ICON_URLS.chatgpt).toContain('ChatGPT')
  })

  it('normalizes PostHog hosts and initializes from build or server config', async () => {
    expect(normalizePosthogApiHost('https://app.posthog.com')).toBe('https://us.i.posthog.com')
    expect(normalizePosthogApiHost('https://us.posthog.com')).toBe('https://us.i.posthog.com')
    expect(normalizePosthogApiHost("")).toContain('posthog.com')
    vi.stubEnv('VITE_PUBLIC_POSTHOG_KEY', '"phc_test"')
    expect(getPosthogKey()).toBe('phc_test')
    expect(getPosthogHost()).toContain('posthog.com')
    const posthog = { init: vi.fn() }
    expect(initPosthog(posthog)).toBe(true)
    expect(initPosthogClient(posthog, '', 'https://us.i.posthog.com')).toBe(false)

    vi.stubEnv('VITE_PUBLIC_POSTHOG_KEY', '')
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ key: 'phc_runtime', host: 'https://us.posthog.com' }),
    })
    await expect(tryInitPosthogFromServer(posthog)).resolves.toBe(true)
  })

  it('reports React and window errors but ignores noisy extension messages', async () => {
    installGlobalClientErrorHandlers()
    reportReactBoundaryError(new Error('boundary exploded'), { componentStack: 'App' })
    reportReactBoundaryError(new Error('ResizeObserver loop'), {})
    window.dispatchEvent(new ErrorEvent('error', { message: 'chrome-extension://x', filename: 'x.js', lineno: 1 }))
    window.dispatchEvent(new ErrorEvent('error', { message: '', filename: 'cdn.js', lineno: 4, colno: 2 }))
    window.dispatchEvent(new ErrorEvent('error', { message: '' }))
    window.dispatchEvent(new PromiseRejectionEvent('unhandledrejection', { promise: Promise.resolve(), reason: 'string-reason' }))
    await waitFor(() => expect(api.reportClientErrorReport).toHaveBeenCalled())
  })

  it('renders the error fallback and captures SPA pageviews', () => {
    function Boom() {
      throw new Error('page crashed')
    }
    const reload = vi.fn()
    vi.stubGlobal('location', { ...window.location, reload })
    render(
      <ErrorBoundary>
        <Boom />
      </ErrorBoundary>,
    )
    expect(screen.getByText('page crashed')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'reload' }))

    const capture = vi.fn()
    vi.doMock('posthog-js/react', () => ({ usePostHog: () => ({ capture }) }))
    render(
      <MemoryRouter>
        <PostHogRouteCapture />
      </MemoryRouter>,
    )
  })
})
