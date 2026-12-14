const PROFILE_TABS = new Set(['cuenta', 'pagos', 'historico', 'mcp'])

/** Ruta al tab Pagos dentro de Perfil (reemplaza /pagos en la app web). */
export function profilePaymentsPath({ reason } = {}) {
  const q = new URLSearchParams()
  q.set('tab', 'pagos')
  if (reason) q.set('reason', String(reason))
  return `/perfil?${q.toString()}`
}

export function parseProfileTabFromSearchParams(searchParams) {
  const tab = (searchParams?.get('tab') || '').trim().toLowerCase()
  if (tab === 'extras') return 'cuenta'
  return PROFILE_TABS.has(tab) ? tab : null
}
