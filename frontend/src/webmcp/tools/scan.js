import { getScanRunning, getScanStatus } from '../../api.js'
import { getWebMcpDeps } from '../depsStore.js'
import { registerWebMcpTool } from '../registry.js'

const SCAN_PAGES = ['/dashboard', '/prompts', '/fuentes', '/competidores', '/accionables-geo']

export function registerSelectScanTool() {
  return registerWebMcpTool({
    name: 'crecerank_select_scan',
    description:
      'Abre una página de resultados filtrando por scan_id (query ?scan_id=). Páginas: dashboard, prompts, fuentes, competidores, accionables-geo.',
    inputSchema: {
      type: 'object',
      properties: {
        scan_id: { type: 'string', description: 'UUID del análisis completado' },
        page: {
          type: 'string',
          enum: SCAN_PAGES,
          description: 'Ruta destino (default /dashboard)',
        },
      },
      required: ['scan_id'],
    },
    execute: async (input) => {
      const args = input && typeof input === 'object' ? input : {}
      const scanId = String(args.scan_id || '').trim()
      if (!scanId) return 'Error: scan_id requerido.'
      if (!getWebMcpDeps().getUser()) return 'Error: iniciá sesión primero.'

      let page = String(args.page || '/dashboard').trim()
      if (!SCAN_PAGES.includes(page)) page = '/dashboard'

      const deps = getWebMcpDeps()
      deps.navigate(`${page}?scan_id=${encodeURIComponent(scanId)}`)
      return `Navegando a ${page} con scan_id=${scanId}`
    },
  })
}

export function registerGetScanStatusTool() {
  return registerWebMcpTool({
    name: 'crecerank_get_scan_status',
    description:
      'Estado del análisis en curso o de un scan_id concreto (queued, running, completed, failed).',
    inputSchema: {
      type: 'object',
      properties: {
        scan_id: {
          type: 'string',
          description: 'Opcional; si se omite devuelve el scan en ejecución (si hay)',
        },
      },
    },
    annotations: { readOnlyHint: true },
    execute: async (input) => {
      const args = input && typeof input === 'object' ? input : {}
      if (!getWebMcpDeps().getUser()) return 'Error: iniciá sesión primero.'

      const scanId = String(args.scan_id || '').trim()
      if (scanId) {
        const s = await getScanStatus(scanId)
        return JSON.stringify(s, null, 2)
      }

      const running = await getScanRunning()
      return JSON.stringify(running, null, 2)
    },
  })
}
