import {
  WEBMCP_NAV_AFTER_SCAN,
  WEBMCP_NAV_ROUTES,
  WEBMCP_NAV_SETUP_ONLY,
} from './constants.js'

/**
 * Contexto legible para agentes (sin flags ni rutas de administración de plataforma).
 */
export function buildNavigationHints({ authenticated, hasCompletedScan }) {
  let allowed = ['/']
  if (authenticated) {
    allowed = hasCompletedScan ? [...WEBMCP_NAV_AFTER_SCAN] : [...WEBMCP_NAV_SETUP_ONLY]
  }
  const set = new Set(allowed)
  return WEBMCP_NAV_ROUTES.filter((r) => set.has(r.path))
}

export function buildPageContextSnapshot({ user, location, hasCompletedScan, brand, scanRunning }) {
  const pathname = location?.pathname || '/'
  const search = location?.search || ''
  const params = new URLSearchParams(search)
  const scanId = params.get('scan_id') || null

  const navigation = buildNavigationHints({
    authenticated: Boolean(user),
    hasCompletedScan: Boolean(hasCompletedScan),
  })

  return {
    app: 'CreceRank',
    authenticated: Boolean(user),
    pathname,
    search,
    scan_id: scanId,
    user: user
      ? {
          email: user.email || null,
          plan: user.plan || null,
          plan_name: user.plan_name || null,
          has_completed_scan: Boolean(user.has_any_completed_scan || user.has_shared_brand_access),
        }
      : null,
    brand: brand
      ? {
          id: brand.id || brand.brand_id || null,
          url: brand.url || brand.brand_url || null,
          country_iso: brand.country_iso || brand.country || null,
          name: brand.official_name || brand.name || null,
        }
      : null,
    navigation,
    scan_running: scanRunning
      ? {
          active: Boolean(scanRunning.scan_running),
          scan_id: scanRunning.scan_running_id || null,
          prompt_recalc_busy: Boolean(scanRunning.prompt_recalc_busy),
        }
      : null,
    note: 'Formularios declarativos en login, /marcas/nueva y modal de prompts en /prompts. Sin herramientas /admin.',
  }
}
