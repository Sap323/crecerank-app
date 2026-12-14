import { useEffect, useState } from 'react'
import { isWebMcpDevBadgeEnabled, isWebMcpEnabled } from '../webmcp/constants.js'
import {
  getRegisteredToolNames,
  hasModelContextApi,
  hasModelContextTestingApi,
} from '../webmcp/registry.js'
import { installWebMcp } from '../webmcp/index.js'
import {
  applyWebMcpInspectorCompat,
  isWebMcpInspectorCompatApplied,
  usesModelContextExecuteTool,
} from '../webmcp/inspectorCompat.js'

/**
 * Solo desarrollo + VITE_WEBMCP=1: muestra si las tools están visibles para el inspector.
 */
export default function WebMcpDevBadge() {
  const [status, setStatus] = useState({
    tools: [],
    api: false,
    testing: false,
    compat: false,
    brokenPath: false,
  })

  const refreshStatus = () => {
    void getRegisteredToolNames().then((names) => {
      setStatus({
        tools: names.filter((n) => n.startsWith('crecerank_')),
        api: hasModelContextApi(),
        testing: hasModelContextTestingApi(),
        compat: isWebMcpInspectorCompatApplied(),
        brokenPath: usesModelContextExecuteTool(),
      })
    })
  }

  useEffect(() => {
    if (!import.meta.env.DEV || !isWebMcpEnabled() || !isWebMcpDevBadgeEnabled()) return undefined

    refreshStatus()
    const t = window.setInterval(refreshStatus, 2000)
    return () => window.clearInterval(t)
  }, [])

  if (!import.meta.env.DEV || !isWebMcpEnabled() || !isWebMcpDevBadgeEnabled()) return null

  const ok = status.testing && status.tools.length >= 5 && !status.brokenPath

  return (
    <div
      className="fixed bottom-3 left-3 z-[9999] max-w-xs rounded-lg border border-black/15 bg-white/95 px-3 py-2 text-xs shadow-lg dark:border-white/20 dark:bg-zinc-900/95"
      role="status"
    >
      <p className="font-semibold text-crece-ink dark:text-zinc-100">WebMCP (dev)</p>
      <p className="text-crece-muted mt-0.5">
        API: {status.api ? 'sí' : 'no'} · Testing: {status.testing ? 'sí' : 'no'}
      </p>
      <p className="text-crece-muted mt-0.5">
        Inspector: {status.compat ? 'parche OK' : 'sin parche'}
        {status.brokenPath ? ' · ruta rota (recargá Cmd+Shift+R)' : ''}
      </p>
      <p
        className={`mt-0.5 font-medium ${ok ? 'text-emerald-700 dark:text-emerald-400' : 'text-amber-700 dark:text-amber-400'}`}
      >
        Tools en página: {status.tools.length}
        {!ok ? ' — revisá flag WebMCP o hard refresh' : ''}
      </p>
      <button
        type="button"
        className="mt-2 rounded-md bg-crece-mint px-2 py-1 text-[11px] font-semibold text-zinc-950"
        onClick={() => {
          applyWebMcpInspectorCompat()
          window.__crecerankWebMcp?.reinstall?.() ?? installWebMcp({ force: true })
          refreshStatus()
        }}
      >
        Re-registrar tools
      </button>
    </div>
  )
}
