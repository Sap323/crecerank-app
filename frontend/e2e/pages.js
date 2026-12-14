export const AUTH_PAGES = [
  {
    name: 'dashboard',
    page: 'Dashboard',
    path: '/dashboard',
    heading: /Dashboard de /,
  },
  {
    name: 'prompts',
    page: 'Prompts',
    path: '/prompts',
    heading: /Resultados por prompt/,
  },
  {
    name: 'fuentes',
    page: 'Fuentes',
    path: '/fuentes',
    heading: 'Fuentes citadas',
  },
  {
    name: 'competidores',
    page: 'Competidores',
    path: '/competidores',
    heading: 'Competidores',
  },
  {
    name: 'accionables-geo',
    page: 'Accionables GEO',
    path: '/accionables-geo',
    heading: 'Accionables GEO',
  },
  {
    name: 'guia',
    page: 'Guía',
    path: '/guia',
    heading: 'Guía',
  },
  {
    name: 'perfil',
    page: 'Perfil',
    path: '/perfil',
    heading: 'Mi perfil',
  },
  {
    name: 'pagos',
    page: 'Pagos',
    path: '/perfil?tab=pagos',
    heading: 'Suscripción y facturación',
  },
  {
    name: 'marca-nueva',
    page: 'Nueva marca',
    path: '/marcas/nueva',
    heading: /Nueva marca|No disponible en plan Prueba/,
  },
]

export const GALLERY_PAGES = [
  { name: 'login-page', page: 'Login' },
  ...AUTH_PAGES.map(({ name, page }) => ({ name, page })),
]

export const GALLERY_PROJECTS = ['desktop', 'mobile']
