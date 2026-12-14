/**
 * Carga antes que main.jsx (ver index.html).
 * Registra tools lo antes posible para el Model Context Tool Inspector.
 */
import { applyWebMcpInspectorCompat } from './inspectorCompat.js'
import { bootstrapWebMcp, ensureWebMcpInstalled, getRegisteredToolNames } from './index.js'

applyWebMcpInspectorCompat()
bootstrapWebMcp()

let checks = 0
const verifyTimer = window.setInterval(() => {
  checks += 1
  void ensureWebMcpInstalled().then(() => getRegisteredToolNames()).then((names) => {
    const ours = names.filter((n) => n.startsWith('crecerank_'))
    if (ours.length > 0 || checks > 40) {
      window.clearInterval(verifyTimer)
      if (import.meta.env.DEV && ours.length > 0) {
        console.info('[WebMCP] preload OK:', ours.length, 'tools')
      }
    }
  })
}, 250)
