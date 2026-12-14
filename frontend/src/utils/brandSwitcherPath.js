/**
 * Tras cambiar de marca en el sidebar: destino post-recarga.
 * En detalle de un prompt → lista /prompts (no dashboard).
 */
export function brandSwitcherAfterPickPath(pathname) {
  const p = pathname || ''
  if (/^\/prompts\/p\/[^/]+/.test(p)) return '/prompts'
  if (p === '/prompts' || p.startsWith('/prompts/')) return '/prompts'
  return '/dashboard'
}
