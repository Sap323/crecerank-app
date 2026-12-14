/** Rutas del onboarding inicial: en móvil se simplifica el header / drawer. */
export function isFirstTimeSetupPath(pathname) {
  if (!pathname) return false
  return (
    pathname === '/setup' ||
    pathname.startsWith('/setup/') ||
    pathname === '/marcas/nueva' ||
    pathname === '/invitacion-marca'
  )
}
