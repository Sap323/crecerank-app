import { isAdminPath, normalizeAppPath } from '../constants.js'
import { buildNavigationHints } from '../context.js'
import { getWebMcpDeps } from '../depsStore.js'
import { registerWebMcpTool } from '../registry.js'

function isPathAllowed(path, deps) {
  if (isAdminPath(path)) return false
  const hints = buildNavigationHints({
    authenticated: Boolean(deps.getUser()),
    hasCompletedScan: deps.hasCompletedScan(),
  })
  return hints.some((h) => h.path === path)
}

export function registerNavigateTool() {
  return registerWebMcpTool({
    name: 'crecerank_navigate',
    description:
      'Navega a una ruta interna de CreceRank (SPA). No admite rutas /admin. Ejemplos: /dashboard, /setup, /prompts.',
    inputSchema: {
      type: 'object',
      properties: {
        path: {
          type: 'string',
          description: 'Ruta con barra inicial, p. ej. /dashboard o /setup',
        },
        search: {
          type: 'string',
          description: 'Query opcional sin ?, p. ej. scan_id=abc-123',
        },
      },
      required: ['path'],
    },
    annotations: {
      readOnlyHint: false,
    },
    execute: async (input) => {
      const deps = getWebMcpDeps()
      const args = input && typeof input === 'object' ? input : {}
      const path = args.path
      if (!path) return 'Error: path requerido (ej. /dashboard).'

      const normalized = normalizeAppPath(path)
      if (isAdminPath(normalized)) {
        return 'Error: las rutas de administración de plataforma no están disponibles para agentes.'
      }
      if (!isPathAllowed(normalized, deps)) {
        const hints = buildNavigationHints({
          authenticated: Boolean(deps.getUser()),
          hasCompletedScan: deps.hasCompletedScan(),
        })
        const list = hints.map((h) => h.path).join(', ')
        return `Error: ruta no permitida en este estado. Rutas válidas: ${list || '/'}`
      }
      const q = String(args.search || '').trim().replace(/^\?/, '')
      const target = q ? `${normalized}?${q}` : normalized
      deps.navigate(target)
      // Tras navegar SPA, el inspector pierde tools hasta re-registrar (WebMcpBridge en pathname).
      queueMicrotask(() => {
        import('../index.js').then((m) => {
          m.installWebMcp()
        })
      })
      return `Navegando a ${target}.`
    },
  })
}
