import { getBrand, getScanRunning } from '../../api.js'
import { buildPageContextSnapshot } from '../context.js'
import { getWebMcpDeps } from '../depsStore.js'
import { registerWebMcpTool } from '../registry.js'

export function registerGetPageContextTool() {
  registerWebMcpTool({
    name: 'crecerank_get_page_context',
    description:
      'Devuelve la ruta actual, usuario (si hay sesión), marca activa y rutas permitidas en CreceRank. No incluye panel de administración.',
    inputSchema: {
      type: 'object',
      properties: {},
      additionalProperties: false,
    },
    annotations: {
      readOnlyHint: true,
    },
    execute: async () => {
      const deps = getWebMcpDeps()
      const user = deps.getUser()
      let brand = null
      let scanRunning = null
      if (user) {
        try {
          brand = await getBrand()
        } catch {
          brand = null
        }
        try {
          scanRunning = await getScanRunning()
        } catch {
          scanRunning = null
        }
      }
      const ctx = buildPageContextSnapshot({
        user,
        location: deps.getLocation(),
        hasCompletedScan: deps.hasCompletedScan(),
        brand,
        scanRunning,
      })
      return JSON.stringify(ctx, null, 2)
    },
  })
}
