// @vitest-environment jsdom
import assert from 'node:assert/strict'
import { act, renderHook, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest'

const native = vi.hoisted(() => ({ ios: false, native: false }))
const api = vi.hoisted(() => ({
  invalidateSourcesRecentCache: vi.fn(),
  validateBrandUrl: vi.fn(),
  getActivePromptSet: vi.fn(() => 'primary'),
}))

vi.mock('./nativeApp.js', () => ({
  MACOS_APP_STORAGE_KEY: 'cr_macos_app_v1',
  isIosApp: () => native.ios,
  isNativeApp: () => native.native,
  isMacosApp: () => false,
  isAppleIapApp: () => false,
}))
vi.mock('../api.js', () => api)

import {
  MACOS_APP_STORAGE_KEY,
  isMacosApp,
} from './macosApp.js'
import {
  instantBlockedBrandUrlMessage,
  normalizeBrandUrl,
  useBrandUrlValidation,
} from './brandUrlValidation.js'
import { isTrialPlanRestricted } from './planAccess.js'
import {
  invalidateScanBundle,
  readScanBundle,
  writeScanBundlePatch,
} from './scanBundleCache.js'
import { resolveSourcesScanId } from './resolveSourcesScanId.js'
import {
  celebrateScanComplete,
  clearWatchingScanId,
  CRECE_SCAN_COMPLETED_EVENT,
  dispatchScanCompletedEvent,
  persistWatchingScanId,
  readWatchingScanId,
  resetScanCompleteCelebration,
} from './scanCompleteCelebration.js'
import { startScanCompleteTabTitle, stopScanCompleteTabTitle } from './scanCompleteTabTitle.js'
import {
  faviconCandidateUrlsForHost,
  faviconCdnUrlsForHost,
  faviconUrlForHostname,
  hostnameFromBrandUrl,
  normalizeHostnameForFavicon,
} from './faviconUrl.js'
import {
  getMetaPixelIdFromEnv,
  initMetaPixel,
  newMetaEventId,
  readMetaCookies,
  trackCompleteRegistration,
  tryInitMetaPixelFromServer,
} from './metaPixel.js'

afterEach(() => {
  native.ios = false
  native.native = false
  vi.unstubAllEnvs()
  vi.restoreAllMocks()
  invalidateScanBundle()
})

describe('brand URL validation', () => {
  test('normalizes typed domains and blocks social or hosted profiles instantly', () => {
    assert.equal(normalizeBrandUrl('crecerank.com'), 'https://crecerank.com')
    assert.equal(normalizeBrandUrl('https://crecerank.com'), 'https://crecerank.com')
    assert.equal(normalizeBrandUrl(''), '')
    assert.match(instantBlockedBrandUrlMessage('https://instagram.com/marca'), /Instagram/)
    assert.match(instantBlockedBrandUrlMessage('https://youtu.be/abc'), /YouTube/)
    assert.match(instantBlockedBrandUrlMessage('https://acme.netlify.app'), /Netlify/)
    assert.equal(instantBlockedBrandUrlMessage('https://crecerank.com'), null)
  })

  test('debounces remote validation and lets ensureValid wait for the in-flight request', async () => {
    api.validateBrandUrl.mockResolvedValue({ ok: true })
    const { result } = renderHook(() => useBrandUrlValidation('crecerank.com', { debounceMs: 10 }))
    await waitFor(() => assert.equal(result.current.status, 'ok'))
    await expect(result.current.ensureValid()).resolves.toBe('https://crecerank.com')
  })

  test('rejects empty, blocked and invalid URLs when the user continues', async () => {
    const empty = renderHook(() => useBrandUrlValidation('', { debounceMs: 1 }))
    await expect(empty.result.current.ensureValid()).rejects.toThrow(/URL/)

    const blocked = renderHook(() => useBrandUrlValidation('https://youtube.com/@marca', { debounceMs: 1 }))
    await expect(blocked.result.current.ensureValid()).rejects.toThrow(/YouTube/)

    api.validateBrandUrl.mockResolvedValue({ ok: false, detail: 'Sitio no alcanzable' })
    const invalid = renderHook(() => useBrandUrlValidation('https://missing.example', { debounceMs: 5 }))
    await waitFor(() => assert.equal(invalid.result.current.status, 'error'))
    await expect(invalid.result.current.ensureValid()).rejects.toThrow('Sitio no alcanzable')
  })
})

describe('plan and scan helpers', () => {
  test('restricts unpaid web trials but not native or admin accounts', () => {
    const trial = { plan: 'prueba', plan_stored: 'prueba', is_platform_admin: false }
    assert.equal(isTrialPlanRestricted(trial), true)
    assert.equal(isTrialPlanRestricted({ ...trial, impersonating: true }), true)
    assert.equal(isTrialPlanRestricted({ ...trial, is_platform_admin: true }), false)
    native.native = true
    assert.equal(isTrialPlanRestricted(trial), false)
    native.native = false
    native.ios = true
    assert.equal(isTrialPlanRestricted(trial), false)
  })

  test('caches panel/source bundles per scan and provider, then resolves sources without waiting', () => {
    writeScanBundlePatch('scan-1', { sources: { scan_id: 'scan-1' } }, 'chatgpt')
    writeScanBundlePatch(null, { sources: { scan_id: 'cached-sources' } }, 'chatgpt')
    writeScanBundlePatch(null, { panel: { scan_id: 'latest-scan' } })
    assert.equal(readScanBundle('scan-1', 'chatgpt').sources.scan_id, 'scan-1')
    assert.equal(resolveSourcesScanId('explicit', null, true), 'explicit')
    assert.equal(resolveSourcesScanId(null, { scan_id: 'live' }, true), 'live')
    assert.equal(resolveSourcesScanId(null, null, true, 'chatgpt'), 'cached-sources')
    assert.equal(resolveSourcesScanId(null, null, false), 'latest-scan')
    invalidateScanBundle()
    assert.equal(resolveSourcesScanId(null, null, true), undefined)
    assert.equal(resolveSourcesScanId(null, null, false), null)
  })

  test('celebrates a finished scan with tab-title animation and watching persistence', () => {
    vi.useFakeTimers()
    document.title = 'Dashboard · CreceRank'
    persistWatchingScanId(' scan-9 ')
    assert.equal(readWatchingScanId(), 'scan-9')
    celebrateScanComplete({ scanId: 'scan-9' })
    assert.match(document.title, /Análisis terminado/)
    act(() => {
      vi.advanceTimersByTime(1100)
    })
    assert.match(document.title, /Análisis terminado/)
    resetScanCompleteCelebration()
    startScanCompleteTabTitle()
    stopScanCompleteTabTitle()
    assert.equal(document.title, 'Dashboard · CreceRank')
    clearWatchingScanId()
    assert.equal(readWatchingScanId(), null)

    const seen = []
    window.addEventListener(CRECE_SCAN_COMPLETED_EVENT, (event) => seen.push(event.detail))
    dispatchScanCompletedEvent({ scanId: 'scan-9' })
    assert.deepEqual(seen, [{ scanId: 'scan-9' }])
    vi.useRealTimers()
  })
})

describe('favicon and Meta Pixel helpers', () => {
  test('builds public favicon fallbacks from messy hostnames', () => {
    assert.equal(normalizeHostnameForFavicon('https://www.CreceRank.com/path'), 'crecerank.com')
    assert.equal(hostnameFromBrandUrl('crecerank.com/es'), 'crecerank.com')
    const urls = faviconCandidateUrlsForHost('https://www.crecerank.com', 64)
    assert.ok(urls[0].includes('s2/favicons'))
    assert.ok(urls.at(-2).endsWith('/favicon.ico'))
    assert.ok(urls.at(-1).includes('apple-touch-icon.png'))
    assert.equal(faviconUrlForHostname('crecerank.com', 32).includes('crecerank.com'), true)
    assert.deepEqual(faviconCandidateUrlsForHost('not a host'), [])
    const cdn = faviconCdnUrlsForHost('https://www.crecerank.com', 32)
    assert.ok(cdn[0].includes('s2/favicons'))
    assert.ok(cdn.every((url) => !url.includes('apple-touch-icon') && !url.endsWith('/favicon.ico')))
  })

  test('initializes Meta Pixel, reads cookies and de-duplicates CompleteRegistration', async () => {
    vi.stubEnv('VITE_PUBLIC_META_PIXEL_ID', ' "12345" ')
    assert.equal(getMetaPixelIdFromEnv(), '12345')
    assert.equal(initMetaPixel('12345'), true)
    assert.equal(initMetaPixel('12345'), true)
    document.cookie = '_fbp=fb.1.pixel'
    document.cookie = '_fbc=fb.1.click'
    assert.deepEqual(readMetaCookies(), { fbp: 'fb.1.pixel', fbc: 'fb.1.click' })
    const eventId = newMetaEventId()
    assert.equal(trackCompleteRegistration({ eventId, method: 'google' }), true)
    assert.equal(trackCompleteRegistration({ eventId, method: 'google' }), false)

    window.__creceMetaPixelInit = undefined
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ pixel_id: 'server-pixel' }),
    })
    await expect(tryInitMetaPixelFromServer()).resolves.toBe(true)
    assert.equal(typeof MACOS_APP_STORAGE_KEY, 'string')
    assert.equal(typeof isMacosApp, 'function')
  })
})
