import { useEffect } from 'react'
import { useLocation } from 'react-router-dom'
import { ensureWebMcpInstalled, installWebMcp } from '../webmcp/index.js'

/**
 * Montado una sola vez en main.jsx.
 * Tras cada cambio de ruta (p. ej. crecerank_navigate) hay que volver a registrar tools:
 * la API WebMCP pierde el listado en navegación SPA.
 */
export default function WebMcpBridge() {
  const location = useLocation()

  useEffect(() => {
    installWebMcp()
    void ensureWebMcpInstalled()
  }, [location.pathname, location.search])

  useEffect(() => {
    const onVisible = () => {
      if (document.visibilityState === 'visible') {
        installWebMcp()
        void ensureWebMcpInstalled()
      }
    }
    document.addEventListener('visibilitychange', onVisible)
    return () => document.removeEventListener('visibilitychange', onVisible)
  }, [])

  return null
}
