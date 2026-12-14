import { listBrands, setActiveBrand } from '../../api.js'
import { isAdminPath, normalizeAppPath } from '../constants.js'
import { getWebMcpDeps } from '../depsStore.js'
import { webmcpCreateBrandProject } from '../services/brandSetup.js'
import { registerWebMcpTool } from '../registry.js'

const AFTER_PATHS = ['/dashboard', '/setup']

export function registerListBrandsTool() {
  return registerWebMcpTool({
    name: 'crecerank_list_brands',
    description:
      'Lista las marcas del usuario (id, url, país, si está activa). Solo lectura; no incluye panel admin.',
    inputSchema: { type: 'object', properties: {} },
    annotations: { readOnlyHint: true },
    execute: async () => {
      const user = getWebMcpDeps().getUser()
      if (!user) return 'Error: iniciá sesión primero.'
      const data = await listBrands()
      const brands = (data?.brands || []).map((b) => ({
        id: b.id,
        url: b.url,
        country_iso: b.country_iso,
        is_active: Boolean(b.is_active),
        is_shared: Boolean(b.is_shared),
        official_name: b.official_name || null,
      }))
      return JSON.stringify({ max_brands: data?.max_brands, brands }, null, 2)
    },
  })
}

export function registerSwitchBrandTool() {
  return registerWebMcpTool({
    name: 'crecerank_switch_brand',
    description:
      'Activa otra marca del usuario y recarga la app. after_path puede ser /dashboard o /setup (no rutas /admin).',
    inputSchema: {
      type: 'object',
      properties: {
        brand_id: { type: 'string', description: 'UUID de la marca (ver crecerank_list_brands)' },
        after_path: {
          type: 'string',
          enum: ['/dashboard', '/setup'],
          description: 'Ruta tras el cambio (default /dashboard)',
        },
      },
      required: ['brand_id'],
    },
    execute: async (input) => {
      const args = input && typeof input === 'object' ? input : {}
      const brandId = String(args.brand_id || '').trim()
      if (!brandId) return 'Error: brand_id requerido.'
      const user = getWebMcpDeps().getUser()
      if (!user) return 'Error: iniciá sesión primero.'

      let after = normalizeAppPath(args.after_path || '/dashboard')
      if (isAdminPath(after) || !AFTER_PATHS.includes(after)) {
        after = '/dashboard'
      }

      await setActiveBrand(brandId)
      if (typeof window !== 'undefined') {
        window.location.assign(after)
      }
      return `Marca activada. Recargando en ${after}…`
    },
  })
}

export function registerCreateBrandTool() {
  return registerWebMcpTool({
    name: 'crecerank_create_brand',
    description:
      'Crea un proyecto de marca nuevo (URL + país) y lo deja activo. Luego configurá prompts en /setup.',
    inputSchema: {
      type: 'object',
      properties: {
        url: { type: 'string', description: 'URL del sitio, ej. https://ejemplo.com' },
        country_iso: {
          type: 'string',
          description: 'Código ISO del país, ej. AR, UY, ES',
        },
      },
      required: ['url'],
    },
    execute: async (input) => {
      const args = input && typeof input === 'object' ? input : {}
      const user = getWebMcpDeps().getUser()
      if (!user) return 'Error: iniciá sesión primero.'
      try {
        const out = await webmcpCreateBrandProject({
          url: args.url,
          country_iso: args.country_iso || 'AR',
        })
        return JSON.stringify(out, null, 2)
      } catch (e) {
        return `Error: ${e?.message || String(e)}`
      }
    },
  })
}
