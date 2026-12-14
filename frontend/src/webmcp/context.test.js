import { afterEach, describe, expect, it, vi } from 'vitest'

import {
  isAdminPath,
  isWebMcpDevBadgeEnabled,
  isWebMcpEnabled,
  normalizeAppPath,
} from './constants.js'
import { buildNavigationHints, buildPageContextSnapshot } from './context.js'

describe('WebMCP page context', () => {
  afterEach(() => {
    vi.unstubAllEnvs()
  })

  it('only exposes login navigation to signed-out agents', () => {
    expect(buildNavigationHints({ authenticated: false, hasCompletedScan: false })).toEqual([
      { path: '/', label: 'Inicio / login' },
    ])
  })

  it('exposes setup routes before a first scan and analysis routes afterwards', () => {
    const setupPaths = buildNavigationHints({
      authenticated: true,
      hasCompletedScan: false,
    }).map(({ path }) => path)
    const analysisPaths = buildNavigationHints({
      authenticated: true,
      hasCompletedScan: true,
    }).map(({ path }) => path)

    expect(setupPaths).toContain('/setup')
    expect(setupPaths).not.toContain('/dashboard')
    expect(analysisPaths).toContain('/dashboard')
    expect(analysisPaths).not.toContain('/')
    expect(analysisPaths.every((path) => !path.startsWith('/admin'))).toBe(true)
  })

  it('builds a privacy-limited snapshot from a real dashboard state', () => {
    const snapshot = buildPageContextSnapshot({
      user: {
        email: 'owner@example.com',
        plan: 'profesional',
        plan_name: 'Profesional',
        has_shared_brand_access: true,
        ignored_private_field: 'secret',
      },
      location: { pathname: '/dashboard', search: '?scan_id=scan-42&other=ignored' },
      hasCompletedScan: true,
      brand: {
        brand_id: 'brand-7',
        brand_url: 'https://example.com',
        country: 'UY',
        name: 'Example',
      },
      scanRunning: {
        scan_running: true,
        scan_running_id: 'scan-43',
        prompt_recalc_busy: false,
      },
    })

    expect(snapshot).toMatchObject({
      app: 'CreceRank',
      authenticated: true,
      pathname: '/dashboard',
      scan_id: 'scan-42',
      user: {
        email: 'owner@example.com',
        plan: 'profesional',
        has_completed_scan: true,
      },
      brand: {
        id: 'brand-7',
        url: 'https://example.com',
        country_iso: 'UY',
        name: 'Example',
      },
      scan_running: { active: true, scan_id: 'scan-43', prompt_recalc_busy: false },
    })
    expect(snapshot.user).not.toHaveProperty('ignored_private_field')
  })

  it('normalizes agent-provided paths and blocks admin routes', () => {
    expect(normalizeAppPath(' dashboard/?scan_id=1 ')).toBe('/dashboard')
    expect(normalizeAppPath('')).toBe('/')
    expect(isAdminPath('/admin?tab=users')).toBe(true)
    expect(isAdminPath('/admin/users/')).toBe(true)
    expect(isAdminPath('/dashboard')).toBe(false)
  })

  it('honors production enablement and local badge environment flags', () => {
    vi.stubEnv('VITE_WEBMCP', ' YES ')
    vi.stubEnv('VITE_WEBMCP_DEV_BADGE', 'off')
    expect(isWebMcpEnabled()).toBe(true)
    expect(isWebMcpDevBadgeEnabled()).toBe(false)

    vi.stubEnv('VITE_WEBMCP', '0')
    vi.stubEnv('VITE_WEBMCP_DEV_BADGE', '1')
    expect(isWebMcpEnabled()).toBe(false)
    expect(isWebMcpDevBadgeEnabled()).toBe(true)
  })

  it('returns safe defaults when optional page state is unavailable', () => {
    expect(
      buildPageContextSnapshot({
        user: null,
        location: null,
        hasCompletedScan: false,
        brand: null,
        scanRunning: null,
      }),
    ).toMatchObject({
      authenticated: false,
      pathname: '/',
      search: '',
      scan_id: null,
      user: null,
      brand: null,
      scan_running: null,
    })
  })
})
