/** Rutas que el agente puede abrir (nunca /admin/*). */
export const WEBMCP_NAV_ROUTES = [
  { path: '/', label: 'Inicio / login' },
  { path: '/setup', label: 'Configurar marca y análisis' },
  { path: '/marcas/nueva', label: 'Crear marca nueva' },
  { path: '/dashboard', label: 'Dashboard visibilidad IA' },
  { path: '/prompts', label: 'Prompts del análisis' },
  { path: '/fuentes', label: 'Fuentes citadas' },
  { path: '/competidores', label: 'Competidores' },
  { path: '/accionables-geo', label: 'Accionables GEO' },
  { path: '/perfil', label: 'Perfil y cuenta' },
  { path: '/pagos', label: 'Planes y pagos' },
  { path: '/guia', label: 'Guía de uso' },
  { path: '/invitacion-marca', label: 'Invitación a marca compartida' },
]

/** Tras el primer scan completado. */
export const WEBMCP_NAV_AFTER_SCAN = [
  '/dashboard',
  '/prompts',
  '/fuentes',
  '/competidores',
  '/accionables-geo',
  '/perfil',
  '/pagos',
  '/guia',
  '/setup',
  '/marcas/nueva',
  '/invitacion-marca',
]

/** Usuario autenticado sin scan terminado. */
export const WEBMCP_NAV_SETUP_ONLY = ['/setup', '/marcas/nueva', '/pagos', '/guia', '/invitacion-marca']

export function isWebMcpEnabled() {
  const v = (import.meta.env.VITE_WEBMCP || '').trim().toLowerCase()
  return v === '1' || v === 'true' || v === 'yes'
}

/** Panel flotante “WebMCP (dev)” en local. Poné VITE_WEBMCP_DEV_BADGE=0 para ocultarlo. */
export function isWebMcpDevBadgeEnabled() {
  const v = (import.meta.env.VITE_WEBMCP_DEV_BADGE || '').trim().toLowerCase()
  if (v === '0' || v === 'false' || v === 'no' || v === 'off') return false
  return true
}

export function isAdminPath(path) {
  const p = (path || '').split('?')[0].replace(/\/+$/, '') || '/'
  return p === '/admin' || p.startsWith('/admin/')
}

export function normalizeAppPath(path) {
  const raw = (path || '').trim()
  if (!raw) return '/'
  const withSlash = raw.startsWith('/') ? raw : `/${raw}`
  const [pathname] = withSlash.split('?')
  return pathname.replace(/\/+$/, '') || '/'
}
