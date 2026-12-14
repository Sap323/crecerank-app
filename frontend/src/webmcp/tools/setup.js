import { getWebMcpDeps } from '../depsStore.js'
import { webmcpSetupBrand, webmcpStartScan } from '../services/brandSetup.js'
import { registerWebMcpTool } from '../registry.js'

export function registerSetupBrandTool() {
  return registerWebMcpTool({
    name: 'crecerank_setup_brand',
    description:
      'Configura la marca activa: URL, país, keywords opcionales, variaciones y prompts de análisis. Si use_suggest=true y está vacío, pide sugerencias al servidor.',
    inputSchema: {
      type: 'object',
      properties: {
        url: { type: 'string', description: 'URL del sitio web de la marca' },
        country_iso: { type: 'string', description: 'ISO país (AR, UY, ES, …)' },
        keywords: {
          type: 'array',
          items: { type: 'string' },
          description: 'Palabras clave opcionales (máx. 10)',
        },
        variations: {
          type: 'array',
          items: { type: 'string' },
          description: 'Variaciones del nombre de marca para detectar menciones',
        },
        prompts: {
          type: 'array',
          items: {
            type: 'object',
            properties: {
              text: { type: 'string' },
              included_in_scan: { type: 'boolean' },
            },
            required: ['text'],
          },
          description: 'Prompts de análisis (10–300 caracteres c/u)',
        },
        use_suggest: {
          type: 'boolean',
          description: 'Si true y no hay variaciones/prompts, llama al endpoint suggest del servidor',
        },
      },
      required: ['url'],
    },
    execute: async (input) => {
      const args = input && typeof input === 'object' ? input : {}
      if (!getWebMcpDeps().getUser()) return 'Error: iniciá sesión primero.'
      try {
        const out = await webmcpSetupBrand({
          url: args.url,
          country_iso: args.country_iso,
          keywords: args.keywords,
          variations: args.variations,
          prompts: args.prompts,
          use_suggest: Boolean(args.use_suggest),
        })
        return JSON.stringify(out, null, 2)
      } catch (e) {
        return `Error: ${e?.message || String(e)}`
      }
    },
  })
}

export function registerStartScanTool() {
  return registerWebMcpTool({
    name: 'crecerank_start_scan',
    description:
      'Inicia un análisis GEO para la marca activa. Opcionalmente guarda variaciones y prompts antes de encolar. Devuelve scan_id.',
    inputSchema: {
      type: 'object',
      properties: {
        brand_id: { type: 'string', description: 'UUID marca; default = activa' },
        variations: { type: 'array', items: { type: 'string' } },
        prompts: {
          type: 'array',
          items: {
            type: 'object',
            properties: {
              text: { type: 'string' },
              included_in_scan: { type: 'boolean' },
            },
          },
        },
      },
    },
    execute: async (input) => {
      const args = input && typeof input === 'object' ? input : {}
      if (!getWebMcpDeps().getUser()) return 'Error: iniciá sesión primero.'
      try {
        const out = await webmcpStartScan({
          brand_id: args.brand_id,
          variations: args.variations,
          prompts: args.prompts,
        })
        return JSON.stringify(out, null, 2)
      } catch (e) {
        const msg = e?.message || String(e)
        if (e?.code === 'TRIAL_ONE_SCAN_LIMIT') {
          return 'Error: límite de prueba (un análisis). Navegá a /pagos para ampliar el plan.'
        }
        return `Error: ${msg}`
      }
    },
  })
}
