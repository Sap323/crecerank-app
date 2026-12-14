import { logout } from '../../api.js'
import { getWebMcpDeps } from '../depsStore.js'
import { registerWebMcpTool } from '../registry.js'

export function registerLogoutTool() {
  return registerWebMcpTool({
    name: 'crecerank_logout',
    description: 'Cierra la sesión del usuario actual en CreceRank y vuelve a la pantalla de inicio.',
    inputSchema: {
      type: 'object',
      properties: {},
    },
    execute: async () => {
      if (!getWebMcpDeps().getUser()) {
        return 'No hay sesión activa.'
      }
      await logout()
      return 'Sesión cerrada. Redirigiendo al inicio…'
    },
  })
}
