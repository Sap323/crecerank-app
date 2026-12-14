import { getPanel } from '../../api.js'
import { getWebMcpDeps } from '../depsStore.js'
import { registerWebMcpTool } from '../registry.js'

function panelSummary(panel) {
  return {
    brand_name: panel.brand_name || panel.brand_url || null,
    brand_url: panel.brand_url || null,
    scan_id: panel.scan_id || null,
    visibility_pct: panel.visibility_pct ?? null,
    visibility_pct_scan: panel.visibility_pct_scan ?? null,
    visibility_override_active: Boolean(panel.visibility_override_active),
    visibility_change: panel.visibility_change ?? null,
    visibility_change_label: panel.visibility_change_label || null,
    avg_position: panel.avg_position ?? null,
    started_at: panel.started_at || null,
    prompt_set: panel.prompt_set || null,
  }
}

/** Visibilidad + opcionalmente ir al dashboard (leer datos ANTES de navegar). */
export function registerDashboardSummaryTool() {
  registerWebMcpTool({
    name: 'crecerank_dashboard_summary',
    description:
      'Ideal para "ir al dashboard y ver visibilidad": devuelve el % de visibilidad general y métricas. Si go_to_dashboard=true, navega después de leer (así no se pierden las demás tools).',
    inputSchema: {
      type: 'object',
      properties: {
        scan_id: { type: 'string', description: 'Opcional: UUID del análisis' },
        go_to_dashboard: {
          type: 'boolean',
          description: 'Si true, abre /dashboard después de obtener los datos (default false)',
        },
      },
      additionalProperties: false,
    },
    annotations: { readOnlyHint: true },
    execute: async (input) => {
      const args = input && typeof input === 'object' ? input : {}
      const deps = getWebMcpDeps()
      if (!deps.getUser()) return 'Error: iniciá sesión primero.'
      if (!deps.hasCompletedScan()) {
        return 'Error: aún no hay análisis completado. Completá /setup primero.'
      }
      try {
        const scanId = args.scan_id ? String(args.scan_id).trim() : null
        const panel = await getPanel(scanId || null)
        if (!panel) return 'Error: no hay datos de panel.'
        const summary = {
          ...panelSummary(panel),
          pathname: deps.getLocation()?.pathname || null,
        }
        if (args.go_to_dashboard === true) {
          deps.navigate('/dashboard')
          summary.navigated_to = '/dashboard'
          queueMicrotask(() => {
            import('../index.js').then((m) => m.installWebMcp())
          })
        }
        return JSON.stringify(summary, null, 2)
      } catch (e) {
        return `Error: ${e?.message || String(e)}`
      }
    },
  })
}

export function registerDashboardVisibilityTool() {
  registerWebMcpTool({
    name: 'crecerank_get_dashboard_visibility',
    description:
      'Devuelve la visibilidad general de la marca en IAs (porcentaje, cambio vs análisis anterior, scan_id). Funciona desde cualquier ruta; no hace falta estar en /dashboard.',
    inputSchema: {
      type: 'object',
      properties: {
        scan_id: {
          type: 'string',
          description: 'Opcional: UUID de un análisis concreto. Si se omite, usa el último.',
        },
      },
      additionalProperties: false,
    },
    annotations: {
      readOnlyHint: true,
    },
    execute: async (input) => {
      const args = input && typeof input === 'object' ? input : {}
      if (!getWebMcpDeps().getUser()) {
        return 'Error: iniciá sesión primero.'
      }
      if (!getWebMcpDeps().hasCompletedScan()) {
        return 'Error: aún no hay un análisis completado. Completá /setup primero.'
      }

      try {
        const scanId = args.scan_id ? String(args.scan_id).trim() : null
        const panel = await getPanel(scanId || null)
        if (!panel) {
          return 'Error: no hay datos de panel (¿marca o análisis configurado?).'
        }

        const summary = {
          ...panelSummary(panel),
          pathname: getWebMcpDeps().getLocation()?.pathname || null,
        }

        return JSON.stringify(summary, null, 2)
      } catch (e) {
        return `Error: ${e?.message || String(e)}`
      }
    },
  })
}
